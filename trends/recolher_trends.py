"""Recolha do Google Trends real (pytrends) para calibrar o protótipo.

Corre na vossa máquina, fora do Docker ou dentro do contentor de integração:
    pip install pytrends pandas
    python trends/recolher_trends.py

Gera dois ficheiros em dados/trends/:
  - semanal.csv : índice semanal de cada termo desde 2023-06-25 (três épocas e a corrente)
  - horario_7d.csv : índice horário dos últimos 7 dias (o único período em que a API dá horas)

Cada pedido aceita no máximo 5 termos e o Google dá a cada pedido uma escala própria (0-100).
Por isso, todos os pedidos incluem o termo de referência e os valores são reescalados para a
escala desse termo (ponto 6.2 do relatório). No fim, tudo é normalizado para 0-100.
Se a API bloquear (HTTP 429), o script espera e tenta outra vez; se falhar de vez, o gerador
usa séries sintéticas (trends/sintetico.py) e isso deve ser dito no relatório.
"""
import os
import sys
import time
import random
from datetime import date

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from comum.catalogo import CLUBES, JOGADORES, TERMO_REFERENCIA  # noqa: E402

SAIDA = os.path.join(os.path.dirname(__file__), '..', 'dados', 'trends')
INICIO = '2023-06-25'


def termos():
    t = [c[5] for c in CLUBES] + [j[5] for j in JOGADORES]
    return [x for x in dict.fromkeys(t) if x != TERMO_REFERENCIA]


def pedir(py, grupo, timeframe, tentativas=6):
    for k in range(tentativas):
        try:
            py.build_payload([TERMO_REFERENCIA] + grupo, timeframe=timeframe, geo='')
            df = py.interest_over_time()
            if df.empty:
                raise RuntimeError('resposta vazia')
            return df.drop(columns=['isPartial'], errors='ignore')
        except Exception as e:  # 429 ou falha de rede
            espera = 30 * (k + 1) + random.uniform(0, 10)
            print(f'  falhou ({e}); nova tentativa em {espera:.0f} s')
            time.sleep(espera)
    raise RuntimeError(f'não foi possível obter {grupo}')


def recolher(timeframe, nome):
    from pytrends.request import TrendReq
    py = TrendReq(hl='pt-PT', tz=0, timeout=(10, 30))
    lista = termos()
    partes = []
    for i in range(0, len(lista), 4):
        grupo = lista[i:i + 4]
        print(f'{nome}: pedido {i // 4 + 1} com {grupo}')
        df = pedir(py, grupo, timeframe)
        ref = df[TERMO_REFERENCIA].replace(0, pd.NA)
        if not partes:
            base = df[TERMO_REFERENCIA]
            partes.append(base.rename(TERMO_REFERENCIA))
        # reescala para a escala do termo de referência do primeiro pedido
        fator = (partes[0] / ref).median()
        for t in grupo:
            partes.append((df[t] * fator).rename(t))
        time.sleep(random.uniform(8, 15))
    tab = pd.concat(partes, axis=1)
    tab = (tab / tab.max().max() * 100).round(1)
    longo = tab.reset_index().melt(id_vars=tab.index.name or 'date', var_name='termo', value_name='indice')
    longo.columns = ['data_hora', 'termo', 'indice']
    os.makedirs(SAIDA, exist_ok=True)
    caminho = os.path.join(SAIDA, nome)
    longo.to_csv(caminho, index=False)
    print(f'gravado {caminho} ({len(longo)} linhas)')


if __name__ == '__main__':
    recolher(f'{INICIO} {date.today().isoformat()}', 'semanal.csv')
    recolher('now 7-d', 'horario_7d.csv')
