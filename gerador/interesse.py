"""Séries horárias de interesse por termo, a partir do Google Trends real (ou sintético).

O Google Trends só dá dados horários para os últimos 7 dias. Para o histórico, o valor
semanal real é repartido pelos dias e pelas horas com um perfil típico (mais interesse ao
fim de semana e à noite) e algum ruído. Os últimos 7 dias usam os valores horários reais.
Estas séries são a fonte do Google Trends (RF06) e calibram os restantes geradores.
"""
import os

import numpy as np
import pandas as pd

from comum.catalogo import CLUBES, JOGADORES, TRANSFERENCIAS

PASTA = os.path.join(os.path.dirname(__file__), '..', 'dados', 'trends')
INICIO = pd.Timestamp('2023-07-01', tz='UTC')

PERFIL_DIA = np.array([0.80, 0.80, 0.85, 0.85, 1.00, 1.35, 1.35])          # seg..dom
PERFIL_HORA = np.array([0.55, 0.40, 0.30, 0.25, 0.25, 0.30, 0.45, 0.65, 0.80, 0.90, 0.95, 1.00,
                        1.05, 1.05, 1.00, 1.00, 1.05, 1.15, 1.30, 1.45, 1.60, 1.65, 1.45, 1.00])
PERFIL_HORA = PERFIL_HORA / PERFIL_HORA.mean()


def origem():
    """'real' se existir a recolha do Google Trends, 'sintetico' caso contrário."""
    return 'real' if os.path.exists(os.path.join(PASTA, 'semanal.csv')) else 'sintetico'


def _semanal():
    caminho = os.path.join(PASTA, 'semanal.csv')
    if os.path.exists(caminho):
        df = pd.read_csv(caminho, parse_dates=['data_hora'])
    else:
        from trends.sintetico import semanal
        df = semanal()
    df['data_hora'] = pd.to_datetime(df['data_hora'], utc=True)
    return df.pivot_table(index='data_hora', columns='termo', values='indice')


def series_horarias(fim, seed=11):
    """DataFrame horário (UTC) entre 2023-07-01 e `fim`, uma coluna por termo real."""
    rng = np.random.default_rng(seed)
    sem = _semanal()
    horas = pd.date_range(INICIO, fim, freq='h', inclusive='left')
    # interpolação linear entre semanas, depois perfis de dia e de hora
    base = sem.reindex(sem.index.union(horas)).interpolate('time').ffill().bfill().reindex(horas)
    fator = PERFIL_DIA[horas.dayofweek] * PERFIL_HORA[horas.hour]
    ruido = rng.lognormal(0, 0.15, size=base.shape)
    h = base.mul(fator, axis=0) * ruido

    real7 = os.path.join(PASTA, 'horario_7d.csv')
    if os.path.exists(real7):
        r = pd.read_csv(real7, parse_dates=['data_hora'])
        r['data_hora'] = pd.to_datetime(r['data_hora'], utc=True)
        r = r.pivot_table(index='data_hora', columns='termo', values='indice')
        comuns = r.index.intersection(h.index)
        if len(comuns):
            # ajusta o nível dos dados horários reais ao da série reconstruída
            escala = h.loc[comuns].mean() / r.loc[comuns].mean().replace(0, np.nan)
            h.loc[comuns, r.columns] = (r.loc[comuns] * escala).fillna(h.loc[comuns, r.columns])

    # acontecimentos diários (jogos decisivos, golos, notícias): picos curtos sobre a série semanal,
    # que o Google Trends semanal não mostra mas que existem no interesse real
    for col in h.columns:
        n = rng.poisson(len(h) / 24 / 12)                    # cerca de um a cada 12 dias
        for _ in range(n):
            k = int(rng.integers(0, len(h)))
            altura = rng.lognormal(0.3, 0.5)
            dur = np.arange(0, 72)
            fim_k = min(len(h), k + 72)
            h.iloc[k:fim_k, h.columns.get_loc(col)] *= 1 + altura * np.exp(-dur[:fim_k - k] / 20)
    # acontecimento simulado: transferência do Dinis Machado para o FC Lagares (1 set 2026)
    termo_dinis = next(j[5] for j in JOGADORES if j[0] == TRANSFERENCIAS[0][0])
    t0 = pd.Timestamp(TRANSFERENCIAS[0][3], tz='UTC') - pd.Timedelta(days=6)
    for d in range(0, 20 * 24):
        t = t0 + pd.Timedelta(hours=d)
        if t in h.index:
            h.loc[t, termo_dinis] *= 1 + 3.0 * np.exp(-abs(d - 6 * 24) / 60)
    return (h / h.max().max() * 100).clip(0, 100).round(1)


def por_entidade(h):
    """Converte as colunas de termos reais em séries por clube_id e por jogador_id."""
    clubes = {c[0]: h[c[5]].to_numpy() for c in CLUBES if c[5] in h}
    jogadores = {j[0]: h[j[5]].to_numpy() for j in JOGADORES if j[5] in h}
    return clubes, jogadores
