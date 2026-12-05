"""Séries semanais sintéticas do Google Trends, usadas só se a recolha real falhar.

Reproduzem os padrões típicos do interesse por clubes e jogadores: picos ao fim de semana de
jogo, subida no início da época e na janela de transferências, e acontecimentos pontuais.
"""
import numpy as np
import pandas as pd

from comum.catalogo import CLUBES, JOGADORES

POPULARIDADE = {  # nível médio relativo de cada termo real
    'Real Madrid': 60, 'Manchester City': 40, 'Benfica': 25, 'FC Porto': 22, 'SC Braga': 6,
    'Kylian Mbappé': 35, 'Vinícius Júnior': 22, 'Jude Bellingham': 20, 'Erling Haaland': 30,
    'Phil Foden': 10, 'Rodri': 8, 'Ricardo Horta': 2, 'Víctor Gómez': 1, 'João Moutinho': 3,
    'Gianluca Prestianni': 2, 'Leandro Barreiro': 2, 'Nicolás Otamendi': 4, 'Francisco Moura': 2,
    'Diogo Costa': 6, 'Zaidu Sanusi': 1,
}


def semanal(inicio='2023-06-25', fim=None, seed=7):
    rng = np.random.default_rng(seed)
    fim = fim or pd.Timestamp.today().normalize()
    semanas = pd.date_range(inicio, fim, freq='W-SUN')
    termos = [c[5] for c in CLUBES] + [j[5] for j in JOGADORES]
    linhas = []
    for t in dict.fromkeys(termos):
        base = POPULARIDADE.get(t, 5)
        mes = semanas.month
        sazonal = np.where(np.isin(mes, [7, 8]), 1.35, 1.0) * np.where(np.isin(mes, [6]), 0.75, 1.0)
        sazonal *= np.where((mes == 5), 1.2, 1.0)            # decisões de campeonato
        serie = base * sazonal * rng.lognormal(0, 0.12, len(semanas))
        # acontecimentos pontuais (golos decisivos, transferências, lesões) com decaimento
        for _ in range(rng.poisson(len(semanas) / 26)):
            k = rng.integers(0, len(semanas))
            altura = base * rng.uniform(0.6, 2.5)
            for d in range(0, 4):
                if k + d < len(semanas):
                    serie[k + d] += altura * (0.45 ** d)
        if t == 'Kylian Mbappé':                               # transferência mediática (julho 2024)
            k = np.searchsorted(semanas, pd.Timestamp('2024-07-14'))
            for d in range(6):
                if k + d < len(semanas):
                    serie[k + d] += base * 2.5 * (0.6 ** d)
        for s, v in zip(semanas, serie):
            linhas.append((s, t, v))
    df = pd.DataFrame(linhas, columns=['data_hora', 'termo', 'indice'])
    df['indice'] = (df['indice'] / df['indice'].max() * 100).round(1)
    return df
