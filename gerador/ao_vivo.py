"""Simulador em tempo real: continua o histórico a partir do fim da geração.

    python -m gerador.ao_vivo

- Escreve as encomendas e o stock na base transacional, à hora a que acontecem.
- Publica os eventos de navegação e as menções no broker MQTT (QoS 1).
- Escreve as opiniões de cada dia em JSON Lines e o Google Trends de cada hora.
Se o sistema esteve parado, gera primeiro as horas em falta (recuperação), de uma vez.
"""
import csv
import json
import os
import pickle
import time
from datetime import datetime, timedelta, timezone

import paho.mqtt.client as mqtt
import psycopg2

from comum import config
from comum.catalogo import CLUBES, JOGADORES
from gerador.historico import Escritor, cancelar, gravar_ajustes, gravar_stock, gravar_vendas, inicio_do_dia

UTC = timezone.utc
ESTADO = os.path.join(config.PASTA_DADOS, 'estado_simulador.pkl')


def esperar_carga_inicial():
    while True:
        try:
            with psycopg2.connect(config.dsn_dw()) as c, c.cursor() as cur:
                cur.execute("""SELECT count(*) FILTER (WHERE processo = 'carga_inicial' AND estado = 'sucesso'),
                                      count(*) FILTER (WHERE processo = 'extracao:mqtt') FROM controlo.execucoes""")
                carga, subscritor = cur.fetchone()
                if carga and subscritor:      # o subscritor já está ligado: nenhuma mensagem se perde
                    time.sleep(5)
                    return
        except psycopg2.Error:
            pass
        print('à espera da carga inicial...', flush=True)
        time.sleep(20)


def ligar_mqtt():
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='camisa10-simulador')
    while True:
        try:
            cli.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
            break
        except OSError:
            time.sleep(3)
    cli.loop_start()
    return cli


def trends_hora(sim, h):
    """Valores do Google Trends de uma hora (a 'API' simulada), com os termos reais."""
    i = sim._idx_h(h)
    linhas = []
    for c in CLUBES:
        s = sim.ic[c[0]]
        linhas.append((h.strftime('%Y-%m-%dT%H:00:00Z'), c[5], round(float(s[min(i, len(s) - 1)]), 1)))
    for j in JOGADORES:
        s = sim.ij[j[0]]
        linhas.append((h.strftime('%Y-%m-%dT%H:00:00Z'), j[5], round(float(s[min(i, len(s) - 1)]), 1)))
    with open(os.path.join(config.PASTA_FONTES, 'google_trends', 'horario.csv'), 'a', newline='') as f:
        csv.writer(f).writerows(linhas)


def main():
    esperar_carga_inicial()
    with open(ESTADO, 'rb') as f:
        sim = pickle.load(f)
    h = getattr(sim, 'proxima_hora', sim.fim_historico)
    epoca = sim.epoca
    con = psycopg2.connect(config.dsn_oltp())
    cur = con.cursor()
    cli = ligar_mqtt()
    esc = Escritor()
    print(f'simulação ao vivo a partir de {h:%Y-%m-%d %H:%M}', flush=True)
    while True:
        agora = datetime.now(UTC)
        if h >= agora:
            time.sleep(min(30, (h - agora).total_seconds() + 1))
            continue
        if h.hour == 0:
            epoca = inicio_do_dia(cur, sim, h, epoca)
            ontem = (h - timedelta(days=1)).date()
            esc.escrever('opinioes', f'{ontem:%Y-%m-%d}.jsonl', sim.opinioes_agendadas.pop(ontem, []))
            esc.fechar()
        mov = sim.reposicao(h, epoca) if h.hour == 6 else []
        out = sim.hora(h, epoca)
        if h.day == 15 and h.hour == 21:
            gravar_ajustes(cur, sim.ajustes(h))
        recuperacao = h + timedelta(hours=1) <= agora
        # cada registo é escrito quando chega a sua hora (em recuperação, tudo de uma vez)
        itens = [(e['data_hora'], 'enc', e) for e in out['encomendas']]
        itens += [(m[3], 'mov', m) for m in out['mov_stock']]
        itens += [(datetime.fromisoformat(m['timestamp'].replace('Z', '+00:00')), 'nav', m) for m in out['navegacao']]
        itens += [(datetime.fromisoformat(m['timestamp'].replace('Z', '+00:00')) if m['timestamp'] else h, 'men', m)
                  for m in out['mencoes']]
        itens.sort(key=lambda x: (x[0], x[1] != 'enc'))
        linhas = {}
        for l in out['linhas']:
            linhas.setdefault(l['encomenda_id'], []).append(l)
        gravar_stock(cur, mov)
        con.commit()
        for t, tipo, r in itens:
            if not recuperacao:
                while datetime.now(UTC) < t:
                    time.sleep(1)
            if tipo == 'enc':
                gravar_vendas(cur, [r], linhas.get(r['encomenda_id'], []))
                con.commit()
            elif tipo == 'mov':
                gravar_stock(cur, [r])
                con.commit()
            else:
                topico = config.TOPICO_NAVEGACAO if tipo == 'nav' else config.TOPICO_MENCOES
                cli.publish(topico, json.dumps(r, ensure_ascii=False), qos=1)
        cancelar(cur, out['encomendas'], sim.rng, ao_vivo=True)
        con.commit()
        trends_hora(sim, h)
        h += timedelta(hours=1)
        sim.proxima_hora, sim.epoca = h, epoca
        with open(ESTADO + '.tmp', 'wb') as f:
            pickle.dump(sim, f)
        os.replace(ESTADO + '.tmp', ESTADO)
        print(f'{h:%Y-%m-%d %H:%M}: {len(out["encomendas"])} encomendas, {len(out["navegacao"])} eventos, '
              f'{len(out["mencoes"])} menções{" (recuperação)" if recuperacao else ""}', flush=True)


if __name__ == '__main__':
    main()
