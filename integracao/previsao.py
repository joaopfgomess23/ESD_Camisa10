"""Previsão da procura semanal por clube e modalidade (RF17 e RF18, ponto 7.1 do relatório).

Quatro modelos: referência sazonal, Holt-Winters, SARIMA e SARIMAX (com o Google Trends da
semana anterior). A validação usa origem móvel nas últimas 26 semanas, horizontes de 1 a 4
semanas, e as métricas MAE, RMSE e WAPE. Para cada série escolhe-se o modelo com menor WAPE;
se nenhum bater o modelo de referência, usa-se o modelo de referência.
"""
import itertools
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd
from psycopg2.extras import execute_values

from integracao.db import Execucao, log

warnings.filterwarnings('ignore')
S = 52
ORIGENS = 26
H = 4


def series(con, ate):
    """Vendas semanais (segunda a domingo) e Google Trends médio do clube, até à semana completa anterior a `ate`."""
    q = """
        WITH sem AS (SELECT generate_series(date_trunc('week', '2023-07-03'::date), date_trunc('week', %(ate)s::date) - interval '7 days', '7 days')::date AS s),
        cm AS (SELECT DISTINCT c.clube_sk, p.modalidade FROM gold.fact_vendas f JOIN gold.dim_clube c USING (clube_sk)
               JOIN gold.dim_produto p USING (produto_sk) WHERE p.tipo = 'camisola' AND c.clube_sk > 0),
        v AS (SELECT date_trunc('week', d.data)::date AS s, f.clube_sk, p.modalidade, sum(f.quantidade) AS q
              FROM gold.fact_vendas f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
              WHERE p.tipo = 'camisola' AND d.data < date_trunc('week', %(ate)s::date) GROUP BY 1, 2, 3),
        t AS (SELECT date_trunc('week', d.data)::date AS s, f.clube_sk, avg(f.indice_google_trends) AS gt
              FROM gold.fact_interesse_procura f JOIN gold.dim_data d USING (data_sk)
              WHERE f.jogador_sk = -2 AND f.indice_google_trends IS NOT NULL GROUP BY 1, 2)
        SELECT cm.clube_sk, cm.modalidade, sem.s, coalesce(v.q, 0) AS q, t.gt
        FROM cm CROSS JOIN sem LEFT JOIN v ON v.s = sem.s AND v.clube_sk = cm.clube_sk AND v.modalidade = cm.modalidade
        LEFT JOIN t ON t.s = sem.s AND t.clube_sk = cm.clube_sk ORDER BY 1, 2, 3"""
    df = pd.read_sql(q, con, params={'ate': ate})
    out = {}
    for (c, m), g in df.groupby(['clube_sk', 'modalidade']):
        g = g.set_index(pd.DatetimeIndex(g['s'], freq='W-MON'))
        gt = g['gt'].astype(float).interpolate().bfill().ffill().fillna(0)
        out[(int(c), m)] = (g['q'].astype(float), gt.shift(1).bfill())     # Google Trends da semana anterior
    return out


# ---------------------------------------------------------------- modelos
def prev_referencia(y, h):
    return np.array([y.iloc[len(y) - S + k] if len(y) >= S - k else y.iloc[-1] for k in range(h)])


def prev_holt_winters(y, h):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        m = ExponentialSmoothing(y.clip(lower=0) + 1, trend='add', damped_trend=True, seasonal='add',
                                 seasonal_periods=S, initialization_method='estimated').fit()
    return np.clip(m.forecast(h).to_numpy() - 1, 0, None)


def ajustar_sarima(y, ordem, sazonal, exog=None):
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    with warnings.catch_warnings():         # avisos de convergência do statsmodels, esperados com 52 semanas
        warnings.simplefilter('ignore')
        return SARIMAX(y, exog=exog, order=ordem, seasonal_order=sazonal + (S,), enforce_stationarity=False,
                       enforce_invertibility=False).fit(disp=False, maxiter=60)


def escolher_ordens(con, ate):
    """Ciclo de época: ordens do SARIMA pelo menor AIC, com D = 1 e P e Q até 1."""
    with Execucao(con, 'analise:ordens_sarima') as ex:
        grelha = [((p, 0, q), (P, 1, Q)) for p, q in ((1, 0), (0, 1), (1, 1)) for P, Q in ((0, 1), (1, 0))]
        for (c, m), (y, _) in series(con, ate).items():
            melhor = None
            for ordem, saz in grelha:
                try:
                    aic = ajustar_sarima(y, ordem, saz).aic
                except Exception:
                    continue
                if melhor is None or aic < melhor[0]:
                    melhor = (aic, ordem, saz)
            ex.lidos += 1
            if melhor:
                ex.cur.execute("""INSERT INTO controlo.ordens_sarima VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (clube_sk, modalidade) DO UPDATE SET ordem = EXCLUDED.ordem,
                    ordem_sazonal = EXCLUDED.ordem_sazonal, aic = EXCLUDED.aic, escolhida_em = EXCLUDED.escolhida_em""",
                               (c, m, str(melhor[1]), str(melhor[2]), round(float(melhor[0]), 2), ate))
                log.info('ordens SARIMA %s/%s: %s x %s (AIC %.1f)', c, m, melhor[1], melhor[2], melhor[0])


def _ordens(cur, c, m):
    cur.execute("SELECT ordem, ordem_sazonal FROM controlo.ordens_sarima WHERE clube_sk = %s AND modalidade = %s", (c, m))
    r = cur.fetchone()
    return (eval(r[0]), eval(r[1])) if r else ((1, 0, 1), (0, 1, 1))


def metricas(reais, prev):
    e = np.array(reais) - np.array(prev)
    return float(np.mean(np.abs(e))), float(np.sqrt(np.mean(e ** 2))), float(np.sum(np.abs(e)) / max(np.sum(reais), 1))


def avaliar(con, ate):
    """Ciclo semanal: validação com origem móvel e escolha do modelo de cada série (RF18)."""
    with Execucao(con, 'analise:avaliacao_modelos') as ex:
        cur = ex.cur
        cur.execute("DELETE FROM gold.analise_avaliacao_modelos WHERE data_avaliacao = %s", (ate,))
        linhas = []
        for (c, m), (y, gt) in series(con, ate).items():
            n = len(y)
            ordem, saz = _ordens(cur, c, m)
            erros = {mod: {h: ([], []) for h in range(1, H + 1)} for mod in ('referencia', 'holt_winters', 'sarima', 'sarimax')}
            # SARIMA(X): parâmetros estimados na primeira origem e aplicados às seguintes (sem reestimar)
            o0 = n - ORIGENS - H + 1
            fit_s = ajustar_sarima(y.iloc[:o0], ordem, saz)
            fit_x = ajustar_sarima(y.iloc[:o0], ordem, saz, exog=gt.iloc[:o0])
            for o in range(o0, n - H + 1):
                treino, reais = y.iloc[:o], y.iloc[o:o + H].to_numpy()
                prevs = {'referencia': prev_referencia(treino, H), 'holt_winters': prev_holt_winters(treino, H)}
                rs = fit_s.apply(treino)
                prevs['sarima'] = np.clip(rs.forecast(H).to_numpy(), 0, None)
                rx = fit_x.apply(treino, exog=gt.iloc[:o])
                ex_fut = np.repeat(gt.iloc[o - 1], H).reshape(-1, 1)            # último valor observado
                prevs['sarimax'] = np.clip(rx.forecast(H, exog=ex_fut).to_numpy(), 0, None)
                for mod, p in prevs.items():
                    for h in range(1, H + 1):
                        erros[mod][h][0].append(reais[h - 1])
                        erros[mod][h][1].append(p[h - 1])
            wape_medio = {mod: np.mean([metricas(*erros[mod][h])[2] for h in range(1, H + 1)]) for mod in erros}
            candidatos = {k: v for k, v in wape_medio.items() if k != 'referencia' and v < wape_medio['referencia']}
            escolhido = min(candidatos, key=candidatos.get) if candidatos else 'referencia'
            ini, fim = y.index[o0].date(), y.index[-1].date()
            for mod in erros:
                for h in range(1, H + 1):
                    mae, rmse, wape = metricas(*erros[mod][h])
                    linhas.append((ate, c, m, mod, h, ini, fim, round(mae, 2), round(rmse, 2), round(wape, 4),
                                   mod == escolhido, f'{ordem}x{saz}' if mod.startswith('sarima') else None, ex.id))
            ex.lidos += 1
            log.info('%s/%s: WAPE %s -> %s', c, m, {k: round(v, 3) for k, v in wape_medio.items()}, escolhido)
        execute_values(cur, """INSERT INTO gold.analise_avaliacao_modelos (data_avaliacao, clube_sk, modalidade, modelo,
            horizonte, inicio_validacao, fim_validacao, mae, rmse, wape, escolhido, ordens, execucao_id) VALUES %s""", linhas)


def prever(con, ate):
    """Ciclo diário: previsões das 4 semanas seguintes com o modelo escolhido e intervalo a 95% (RF17)."""
    with Execucao(con, 'analise:previsoes') as ex:
        cur = ex.cur
        cur.execute("""SELECT clube_sk, modalidade, modelo FROM gold.analise_avaliacao_modelos WHERE escolhido
                       AND data_avaliacao = (SELECT max(data_avaliacao) FROM gold.analise_avaliacao_modelos)
                       GROUP BY 1, 2, 3""")
        escolhas = {(c, m): mod for c, m, mod in cur.fetchall()}
        linhas = []
        for (c, m), (y, gt) in series(con, ate).items():
            mod = escolhas.get((c, m), 'referencia')
            ordem, saz = _ordens(cur, c, m)
            ic = None
            if mod == 'referencia':
                p = prev_referencia(y, H)
            elif mod == 'holt_winters':
                p = prev_holt_winters(y, H)
            else:
                exog = gt if mod == 'sarimax' else None
                r = ajustar_sarima(y, ordem, saz, exog=exog)
                fut = np.repeat(gt.iloc[-1], H).reshape(-1, 1) if exog is not None else None
                f = r.get_forecast(H, exog=fut)
                p = np.clip(f.predicted_mean.to_numpy(), 0, None)
                ic = np.clip(f.conf_int(alpha=0.05).to_numpy(), 0, None)
            if ic is None:   # intervalo a partir da distribuição dos erros da validação
                cur.execute("""SELECT horizonte, rmse FROM gold.analise_avaliacao_modelos WHERE clube_sk = %s AND modalidade = %s
                               AND modelo = %s AND data_avaliacao = (SELECT max(data_avaliacao) FROM gold.analise_avaliacao_modelos)""",
                            (c, m, mod))
                rmse = dict(cur.fetchall())
                ic = np.array([[max(0, p[k] - 1.96 * float(rmse.get(k + 1, 0))), p[k] + 1.96 * float(rmse.get(k + 1, 0))]
                               for k in range(H)])
            inicio = y.index[-1].date() + timedelta(days=7)
            for k in range(H):
                linhas.append((ate, c, m, inicio + timedelta(days=7 * k), k + 1, mod, round(float(p[k]), 1),
                               round(float(ic[k][0]), 1), round(float(ic[k][1]), 1), ex.id))
            ex.lidos += 1
        cur.execute("DELETE FROM gold.analise_previsoes_compras WHERE data_previsao = %s", (ate,))
        execute_values(cur, """INSERT INTO gold.analise_previsoes_compras (data_previsao, clube_sk, modalidade, semana_inicio,
            horizonte, modelo, quantidade_prevista, ic_inferior, ic_superior, execucao_id) VALUES %s""", linhas)
