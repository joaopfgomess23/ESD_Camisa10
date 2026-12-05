"""Gera o histórico do protótipo: três épocas (2023/24 a 2025/26) e a época corrente até hoje.

    python -m gerador.historico [--fim AAAA-MM-DD]

- Base transacional (camisa10_oltp): catálogo, encomendas, inventário e ajustes. Os triggers
  registam cada alteração na auditoria_alteracoes, de onde a integração extrai por CDC.
- Ficheiros em dados/fontes/: eventos de navegação e menções (o atraso acumulado do broker,
  carregado diretamente na camada Bronze pela carga inicial), opiniões diárias em JSON Lines,
  série horária do Google Trends e catálogo oficial do fornecedor por época.
"""
import argparse
import csv
import json
import os
import pickle
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pandas as pd
import psycopg2
from psycopg2.extras import execute_batch, execute_values

from comum import config
from comum.catalogo import (CLUBES, GRAFIAS_TAMANHO, JOGADORES, LOJAS, TRANSFERENCIAS, epoca_de)
from gerador import interesse
from gerador.simulacao import INICIO, Simulador

UTC = timezone.utc
FONTES = config.PASTA_FONTES


def abrir_oltp():
    con = psycopg2.connect(config.dsn_oltp())
    con.autocommit = False
    return con


def limpar(cur):
    cur.execute("""TRUNCATE auditoria_alteracoes, ajuste_inventario, inventario, linha_encomenda, encomenda,
                   produto, cliente, jogador, loja, clube RESTART IDENTITY CASCADE""")


def semear(cur, sim):
    cur.execute("SET app.agora = %s", (INICIO.isoformat(),))
    execute_values(cur, "INSERT INTO clube VALUES %s", [(c[0], c[2], c[3], c[4]) for c in CLUBES])
    execute_values(cur, "INSERT INTO loja VALUES %s", [(l[0], l[1], l[2], l[3], l[4]) for l in LOJAS])
    execute_values(cur, "INSERT INTO jogador VALUES %s",
                   [(j[0], j[1], j[2], j[3], sim.clube_jog[j[0]]) for j in JOGADORES])
    nomes = ['Ana', 'Rui', 'Marta', 'Tiago', 'Inês', 'Pedro', 'Sofia', 'Hugo', 'Rita', 'Nuno', 'Laura', 'Pablo', 'Emma', 'Luca']
    apelidos = ['Silva', 'Costa', 'Santos', 'García', 'Smith', 'Rossi', 'Müller', 'Ferreira', 'López', 'Brown']
    linhas = []
    for i, cid in enumerate(sim.clientes):
        n = f'{nomes[i % len(nomes)]} {apelidos[(i * 7) % len(apelidos)]}'
        linhas.append((cid, n, f'cliente{i}@exemplo.pt', f'+351 9{i:08d}', 'Lisboa', 'Portugal'))
    execute_values(cur, "INSERT INTO cliente VALUES %s", linhas)
    cur.execute("RESET app.agora")


def inserir_produtos(cur, novos, t):
    cur.execute("SET app.agora = %s", (t.isoformat(),))
    execute_values(cur, """INSERT INTO produto (sku, clube_id, jogador_id, equipamento, modalidade, tamanho, tipo,
                           epoca, custo, preco) VALUES %s ON CONFLICT (sku) DO NOTHING""",
                   [(p['sku'], p['clube_id'], p['jogador_id'], p['equipamento'], p['modalidade'], p['tamanho'],
                     p['tipo'], p['epoca'], p['custo'], p['preco']) for p in novos])
    cur.execute("RESET app.agora")


def gravar_stock(cur, mov):
    """Cada movimento é uma atualização própria, para a auditoria registar todas as alterações."""
    if not mov:
        return
    mov = sorted(mov, key=lambda m: m[3])
    execute_batch(cur, """INSERT INTO inventario (sku, loja_id, quantidade, atualizado_em) VALUES (%s, %s, %s, %s)
                          ON CONFLICT (sku, loja_id) DO UPDATE SET quantidade = EXCLUDED.quantidade,
                          atualizado_em = EXCLUDED.atualizado_em""", mov, page_size=500)


def gravar_vendas(cur, enc, lin):
    if not enc:
        return
    execute_values(cur, """INSERT INTO encomenda (encomenda_id, data_hora, canal, loja_id, cliente_id, cidade_entrega,
                           pais_entrega, moeda, taxa_cambio) VALUES %s""",
                   [(e['encomenda_id'], e['data_hora'], e['canal'], e['loja_id'], e['cliente_id'], e['cidade_entrega'],
                     e['pais_entrega'], e['moeda'], e['taxa_cambio']) for e in enc], page_size=1000)
    execute_values(cur, """INSERT INTO linha_encomenda (encomenda_id, linha, sku, quantidade, preco_unitario, desconto,
                           jogador_estampado_id, numero_estampado, texto_estampagem) VALUES %s""",
                   [(l['encomenda_id'], l['linha'], l['sku'], l['quantidade'], l['preco_unitario'], l['desconto'],
                     l['jogador_estampado_id'], l['numero_estampado'], l['texto_estampagem']) for l in lin], page_size=1000)


def cancelar(cur, enc, rng, ao_vivo=False, prob=0.01):
    """Cerca de 1% das encomendas online é cancelada umas horas depois, no próprio dia (RF02: registos apagados)."""
    for e in enc:
        if e['canal'] != 'online' or rng.random() >= prob:
            continue
        if not ao_vivo:
            t = e['data_hora'] + timedelta(hours=rng.randint(1, 4))
            if t.date() != e['data_hora'].date():
                continue
            cur.execute("SET app.agora = %s", (t.isoformat(),))
        cur.execute("DELETE FROM linha_encomenda WHERE encomenda_id = %s", (e['encomenda_id'],))
        cur.execute("DELETE FROM encomenda WHERE encomenda_id = %s", (e['encomenda_id'],))
    cur.execute("RESET app.agora")


def gravar_ajustes(cur, ajustes):
    for a in ajustes:
        cur.execute("""INSERT INTO ajuste_inventario (ajuste_id, sku, loja_id, data_hora, quantidade, motivo)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (a['ajuste_id'], a['sku'], a['loja_id'], a['data_hora'], a['quantidade'], a['motivo']))
        cur.execute("""UPDATE inventario SET quantidade = %s, atualizado_em = %s WHERE sku = %s AND loja_id = %s""",
                    (a['nova'], a['data_hora'], a['sku'], a['loja_id']))


def catalogo_oficial(novos, epoca):
    """Ficheiro do fornecedor: códigos e tamanhos, com as grafias do fornecedor (p. ex. 'Medium')."""
    os.makedirs(os.path.join(FONTES, 'catalogo'), exist_ok=True)
    inv = {v: k for k, v in GRAFIAS_TAMANHO.items() if len(k) > 2}
    with open(os.path.join(FONTES, 'catalogo', f'catalogo_{epoca.replace("/", "-")}.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['sku', 'clube', 'equipamento', 'modalidade', 'tamanho', 'preco_recomendado'])
        for p in novos:
            if p['tipo'] == 'camisola':
                nome = next(c[2] for c in CLUBES if c[0] == p['clube_id'])
                w.writerow([p['sku'], nome, p['equipamento'], p['modalidade'], inv.get(p['tamanho'], p['tamanho']), p['preco']])


class Escritor:
    """Escreve JSON Lines mensais (navegação e menções) e diários (opiniões)."""
    def __init__(self):
        self.ficheiros = {}

    def escrever(self, pasta, nome, registos):
        if not registos:
            return
        chave = (pasta, nome)
        if chave not in self.ficheiros:
            os.makedirs(os.path.join(FONTES, pasta), exist_ok=True)
            self.ficheiros[chave] = open(os.path.join(FONTES, pasta, nome), 'a', encoding='utf-8')
        f = self.ficheiros[chave]
        for r in registos:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')

    def fechar(self):
        for f in self.ficheiros.values():
            f.close()
        self.ficheiros = {}


def inicio_do_dia(cur, sim, dia, epoca):
    """Lançamento de uma nova época (catálogo e stock inicial) e transferências agendadas."""
    if epoca_de(dia) != epoca:
        epoca = epoca_de(dia)
        novos = sim.produtos_epoca(epoca)
        inserir_produtos(cur, novos, dia)
        gravar_stock(cur, sim.stock_inicial(novos, dia))
        catalogo_oficial(novos, epoca)
    if dia.month == 1 and dia.day == 1:     # saldos: camisolas de épocas anteriores com menos 30% (RF02: preços)
        cur.execute("SET app.agora = %s", (dia.isoformat(),))
        for sku, p in sim.produtos.items():
            if p['tipo'] == 'camisola' and p['epoca'] != epoca and p['preco']:
                p['preco'] = round(p['preco'] * 0.7, 2)
                cur.execute("UPDATE produto SET preco = %s WHERE sku = %s", (p['preco'], sku))
        cur.execute("RESET app.agora")
    if dia.date() in sim.transf:
        jid, destino = sim.transf[dia.date()]
        sim.clube_jog[jid] = destino
        cur.execute("SET app.agora = %s", (dia.isoformat(),))
        cur.execute("UPDATE jogador SET clube_id = %s WHERE jogador_id = %s", (destino, jid))
        cur.execute("RESET app.agora")
        novos = sim.produtos_epoca(epoca, clube_id=destino, jogador_id=jid)
        inserir_produtos(cur, novos, dia)
        gravar_stock(cur, sim.stock_inicial(novos, dia))
    return epoca


def gravar_trends(h):
    os.makedirs(os.path.join(FONTES, 'google_trends'), exist_ok=True)
    longo = h.reset_index().melt(id_vars='index', var_name='termo', value_name='indice')
    longo.columns = ['data_hora', 'termo', 'indice']
    longo['data_hora'] = longo['data_hora'].dt.strftime('%Y-%m-%dT%H:00:00Z')
    longo.to_csv(os.path.join(FONTES, 'google_trends', 'horario.csv'), index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fim', help='data de corte do histórico (por omissão, hoje)')
    a = ap.parse_args()
    fim = datetime.fromisoformat(a.fim).replace(tzinfo=UTC) if a.fim else \
        datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    t_ini = time.time()
    print(f'Google Trends: origem {interesse.origem()}')
    h = interesse.series_horarias(fim + timedelta(days=60))       # 60 dias para o modo ao vivo
    gravar_trends(h[h.index < fim])
    ic, ij = interesse.por_entidade(h)
    sim = Simulador(ic, ij, h.index)
    extra = [(2, fim - timedelta(days=7), fim - timedelta(days=4))]  # polémica recente no Maximinense
    sim.planear_episodios(INICIO, fim, extra)

    for pasta in ('navegacao', 'mencoes', 'opinioes', 'catalogo'):
        d = os.path.join(FONTES, pasta)
        if os.path.isdir(d):
            for x in os.listdir(d):
                os.remove(os.path.join(d, x))
    con = abrir_oltp()
    cur = con.cursor()
    limpar(cur)
    semear(cur, sim)
    con.commit()

    esc = Escritor()
    dia = INICIO
    epoca = None
    while dia < fim:
        epoca = inicio_do_dia(cur, sim, dia, epoca)
        mov = sim.reposicao(dia + timedelta(hours=6), epoca)
        enc, lin, nav, men = [], [], [], []
        for hh in range(24):
            out = sim.hora(dia + timedelta(hours=hh), epoca)
            enc += out['encomendas']
            lin += out['linhas']
            mov += out['mov_stock']
            nav += out['navegacao']
            men += out['mencoes']
        gravar_vendas(cur, enc, lin)
        cancelar(cur, enc, sim.rng)
        gravar_stock(cur, mov)
        if dia.day == 15:
            gravar_ajustes(cur, sim.ajustes(dia + timedelta(hours=21)))
        mes = f'{dia:%Y-%m}'
        esc.escrever('navegacao', f'{mes}.jsonl', nav)
        esc.escrever('mencoes', f'{mes}.jsonl', men)
        esc.escrever('opinioes', f'{dia:%Y-%m-%d}.jsonl', sim.opinioes_agendadas.pop(dia.date(), []))
        con.commit()
        if dia.day == 1:
            print(f'{dia:%Y-%m}: {sim.prox_encomenda - 1_000_001} encomendas, {sim.prox_evento} eventos, '
                  f'{sim.prox_mencao} menções ({time.time() - t_ini:.0f} s)', flush=True)
            esc.fechar()
        dia += timedelta(days=1)
    esc.fechar()
    sim.fim_historico = fim
    sim.epoca = epoca
    with open(os.path.join(config.PASTA_DADOS, 'estado_simulador.pkl'), 'wb') as f:
        pickle.dump(sim, f)
    con.close()
    print(f'Histórico gerado até {fim:%Y-%m-%d} em {time.time() - t_ini:.0f} s')


if __name__ == '__main__':
    main()
