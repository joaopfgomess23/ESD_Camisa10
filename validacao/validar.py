"""Validação do protótipo (Capítulo 8 do relatório): verifica os requisitos por cenários.

    python -m validacao.validar            # todos os cenários
    python -m validacao.validar --rapido   # sem os testes demorados (ciclo diário, interrupção, MQTT)

Escreve os resultados em validacao/resultados.md e no ecrã. Os testes que alteram dados
(repetição de cargas, deadstock com data de abril) deixam o Data Warehouse como estava.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone

import psycopg2

from comum import config
from comum.catalogo import TAMANHOS
from integracao import alertas, carregamento, ciclos, extracao
from integracao.db import dw, marca_agua

UTC = timezone.utc
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTADOS = []
CENARIO = ['']


def cenario(titulo):
    CENARIO[0] = titulo
    print(f'\n=== {titulo}')


def registar(req, verificacao, resultado, ok):
    RESULTADOS.append((CENARIO[0], req, verificacao, str(resultado), ok))
    marca = {True: 'OK', False: 'FALHA', None: 'INFO'}[ok]
    print(f'[{marca:5}] {req:12} {verificacao}: {resultado}')


def um(c, sql, p=None):
    c.execute(sql, p)
    return c.fetchone()[0]


def todos(c, sql, p=None):
    c.execute(sql, p)
    return c.fetchall()


def cronometro(f, *a, **k):
    t = time.perf_counter()
    r = f(*a, **k)
    return r, time.perf_counter() - t


def hora_carregada(c):
    return datetime.fromisoformat(marca_agua(c, 'carregamento:fact_vendas', None))


# ---------------------------------------------------------------- cenário 1
def cenario_dados(con, oltp):
    cenario('Cenário 1 · Recolha, qualidade e integração dos dados')
    c, o = con.cursor(), oltp.cursor()
    limite = hora_carregada(c)

    # RF01: reconciliação das linhas de venda até à última hora carregada
    n_oltp = um(o, """SELECT count(*) FROM linha_encomenda l JOIN encomenda e USING (encomenda_id)
                      WHERE e.data_hora < %s""", (limite,))
    n_dw = um(c, """SELECT count(*) FROM gold.fact_vendas
                    WHERE data_sk * 100 + hora_sk < %s""", (int(limite.strftime('%Y%m%d%H')),))
    n_q = um(c, """SELECT count(DISTINCT (registo->>'encomenda_id', registo->>'linha')) FROM silver.quarentena
                   WHERE fonte = 'vendas'""")
    registar('RF01', 'linhas de venda na base transacional = Data Warehouse + quarentena',
             f'{n_oltp} = {n_dw} + {n_q}', n_oltp == n_dw + n_q)
    tipos = todos(c, """SELECT p.modalidade || CASE WHEN f.personalizada THEN ' (personalizada)' ELSE '' END, sum(f.quantidade)
                        FROM gold.fact_vendas f JOIN gold.dim_produto p USING (produto_sk)
                        WHERE p.tipo = 'camisola' GROUP BY 1 ORDER BY 1""")
    registar('RF01', 'unidades vendidas por modalidade', ', '.join(f'{a}: {b}' for a, b in tipos), None)

    # RF02: alterações, preços e registos apagados
    ops = todos(c, """SELECT tabela, operacao, count(*) FROM (
                        SELECT tabela, operacao FROM bronze.vendas_cdc UNION ALL
                        SELECT tabela, operacao FROM bronze.inventario_cdc UNION ALL
                        SELECT tabela, operacao FROM bronze.produtos_cdc) x GROUP BY 1, 2 ORDER BY 1, 2""")
    registar('RF02', 'alterações capturadas (tabela/operação)', ', '.join(f'{t}/{op}: {n}' for t, op, n in ops), None)
    apagadas = um(c, """SELECT count(*) FROM bronze.vendas_cdc b JOIN gold.fact_vendas f
                          ON f.numero_encomenda = (b.registo->>'encomenda_id')::bigint AND f.linha = (b.registo->>'linha')::int
                        WHERE b.tabela = 'linha_encomenda' AND b.operacao = 'D'
                          AND f.data_sk * 100 + f.hora_sk < %s""", (int(limite.strftime('%Y%m%d%H')),))
    n_d = sum(n for t, op, n in ops if t == 'linha_encomenda' and op == 'D')
    registar('RF02', 'linhas de encomendas canceladas que continuam no Data Warehouse', f'{apagadas} de {n_d}',
             n_d > 0 and apagadas == 0)
    precos_oltp = dict(todos(o, "SELECT sku, preco FROM produto WHERE preco IS NOT NULL"))
    precos_dw = dict(todos(c, "SELECT sku, preco FROM gold.dim_produto WHERE preco IS NOT NULL"))
    dif = sum(1 for k, v in precos_oltp.items() if precos_dw.get(k) != v)
    registar('RF02', 'preços diferentes entre a base transacional e a dim_produto', f'{dif} de {len(precos_oltp)}', dif == 0)

    # RF03 e RF04: eventos e menções recebidos (Bronze -> Silver + quarentena + duplicados)
    for fonte, b, s, rf in (('navegacao', 'eventos_navegacao', 'eventos_navegacao', 'RF03'),
                            ('mencoes', 'mencoes', 'mencoes', 'RF04')):
        nb = um(c, f'SELECT count(*) FROM bronze.{b}')
        ns = um(c, f'SELECT count(*) FROM silver.{s}')
        nq = um(c, 'SELECT count(*) FROM silver.quarentena WHERE fonte = %s', (fonte,))
        ultimo = um(c, f'SELECT max(data_hora) FROM silver.{s}')
        registar(rf, f'{fonte}: Bronze = Silver + quarentena + duplicados',
                 f'{nb} = {ns} + {nq} + {nb - ns - nq}; último registo {ultimo:%Y-%m-%d %H:%M} UTC', nb - ns - nq >= 0)
    lig = um(c, """SELECT round(100.0 * count(DISTINCT e.mencao_id) / count(DISTINCT m.mencao_id), 1)
                   FROM silver.mencoes m LEFT JOIN silver.mencoes_entidades e USING (mencao_id)""")
    registar('RF04', 'menções associadas a pelo menos um clube ou jogador', f'{lig}%', None)

    # RF05 a RF07
    op = todos(c, """SELECT data_hora::date, count(*) FROM silver.opinioes
                     WHERE data_hora >= (SELECT max(data_hora) FROM silver.opinioes) - interval '6 days' GROUP BY 1 ORDER BY 1""")
    registar('RF05', 'opiniões recolhidas por dia (últimos 7 dias)', ', '.join(f'{d:%d/%m}: {n}' for d, n in op), len(op) >= 6)
    gt = todos(c, """SELECT count(DISTINCT termo), count(DISTINCT data_hora), max(data_hora) FROM silver.google_trends""")[0]
    registar('RF06', 'Google Trends: termos, horas e última hora', f'{gt[0]} termos, {gt[1]} horas, até {gt[2]:%Y-%m-%d %H:%M}',
             gt[0] >= 20)
    cat = todos(c, """SELECT epoca, count(*) FROM silver.produtos WHERE epoca IS NOT NULL GROUP BY 1 ORDER BY 1""")
    registar('RF07', 'artigos do catálogo oficial por época', ', '.join(f'{e}: {n}' for e, n in cat), len(cat) >= 3)

    # RF08 e RNF10: correções e quarentena
    q = todos(c, "SELECT fonte, motivo, count(*) FROM silver.quarentena GROUP BY 1, 2 ORDER BY 1, 3 DESC")
    registar('RF08', 'registos em quarentena por motivo', '; '.join(f'{f} / {m}: {n}' for f, m, n in q), len(q) > 0)
    taxas = todos(c, """SELECT processo, sum(registos_lidos), sum(registos_corrigidos), sum(registos_rejeitados)
                        FROM controlo.execucoes WHERE processo IN ('transformacao:vendas', 'transformacao:navegacao',
                        'transformacao:mencoes') GROUP BY 1 ORDER BY 1""")
    registar('RNF10', 'corrigidos e quarentena por fonte (limite de aviso: 5%)',
             '; '.join(f'{p.split(":")[1]}: {100 * k / max(l, 1):.2f}% corrigidos, {100 * r / max(l, 1):.2f}% quarentena'
                       for p, l, k, r in taxas), all(r / max(l, 1) < 0.05 for p, l, k, r in taxas))
    avisos = um(c, "SELECT count(*) FROM controlo.execucoes WHERE estado = 'aviso'")
    registar('RNF10', 'execuções com aviso de quarentena acima de 5%', avisos, None)

    # RF09: normalização
    mp = todos(c, """SELECT 'clubes', count(*) FROM silver.map_clubes UNION ALL SELECT 'jogadores', count(*) FROM silver.map_jogadores
                     UNION ALL SELECT 'tamanhos', count(*) FROM silver.map_tamanhos UNION ALL
                     SELECT 'termos Google Trends', count(*) FROM silver.map_termos_trends""")
    registar('RF09', 'grafias nas tabelas de correspondência', ', '.join(f'{a}: {b}' for a, b in mp), None)
    tam = um(c, "SELECT count(DISTINCT tamanho) FROM silver.produtos WHERE tamanho IS NOT NULL")
    registar('RF09', 'tamanhos distintos depois da normalização', tam, tam == len(TAMANHOS))

    # RF11
    aj = todos(c, "SELECT motivo, count(*), sum(quantidade) FROM silver.ajustes_inventario GROUP BY 1 ORDER BY 2 DESC")
    registar('RF11', 'ajustes de inventário por motivo (n.º, unidades)', ', '.join(f'{m}: {n} ({u:+d})' for m, n, u in aj), len(aj) > 0)

    # RF12 e RNF12
    tab = todos(c, """SELECT 'dim_' || x, n FROM (VALUES
                        ('data', (SELECT count(*) FROM gold.dim_data)), ('hora', (SELECT count(*) FROM gold.dim_hora)),
                        ('produto', (SELECT count(*) FROM gold.dim_produto)), ('loja', (SELECT count(*) FROM gold.dim_loja)),
                        ('clube', (SELECT count(*) FROM gold.dim_clube)), ('jogador', (SELECT count(*) FROM gold.dim_jogador))) v(x, n)
                      UNION ALL SELECT 'fact_vendas', count(*) FROM gold.fact_vendas
                      UNION ALL SELECT 'fact_inventario', count(*) FROM gold.fact_inventario
                      UNION ALL SELECT 'fact_interesse_procura', count(*) FROM gold.fact_interesse_procura""")
    registar('RF12', 'linhas das dimensões e factos', ', '.join(f'{a}: {b}' for a, b in tab), None)
    scd = todos(c, """SELECT j.nome, j.clube, j.data_inicio, j.data_fim FROM gold.dim_jogador j
                      WHERE j.jogador_id = 'J-0107' ORDER BY j.data_inicio""")
    registar('RF12', 'histórico (SCD2) do Dinis Machado',
             '; '.join(f'{c_} de {a} a {b or "hoje"}' for n, c_, a, b in scd), len(scd) == 2)
    camadas = todos(c, """SELECT table_schema, count(*) FROM information_schema.tables
                          WHERE table_schema IN ('controlo', 'bronze', 'silver', 'gold') GROUP BY 1 ORDER BY 1""")
    registar('RNF12', 'tabelas e vistas por camada', ', '.join(f'{a}: {b}' for a, b in camadas), len(camadas) == 4)

    # RNF07: pseudonimização
    nao_pseudo = um(c, """SELECT count(*) FROM bronze.vendas_cdc WHERE
                            (registo ? 'texto_estampagem' AND registo->>'texto_estampagem' !~ '^[0-9a-f]{32}$')
                         OR (registo ? 'cliente_id' AND registo->>'cliente_id' !~ '^[0-9a-f]{32}$')""")
    clientes = um(c, "SELECT count(*) FROM bronze.vendas_cdc WHERE tabela = 'cliente'")
    registar('RNF07', 'nomes estampados e clientes por pseudonimizar na Bronze; dados da tabela cliente copiados',
             f'{nao_pseudo}; {clientes}', nao_pseudo == 0 and clientes == 0)

    # RNF09 e RNF11: rastreabilidade e registo das execuções
    sem = []
    for t in ('silver.vendas', 'silver.eventos_navegacao', 'silver.mencoes', 'silver.opinioes', 'gold.fact_vendas',
              'gold.fact_inventario', 'gold.fact_interesse_procura', 'gold.analise_alertas_tendencias',
              'gold.analise_previsoes_compras'):
        n = um(c, f"""SELECT count(*) FROM {t} x WHERE x.execucao_id IS NULL
                      OR NOT EXISTS (SELECT 1 FROM controlo.execucoes e WHERE e.execucao_id = x.execucao_id)""")
        sem.append((t, n))
    registar('RNF09', 'registos sem execução de origem válida', sum(n for _, n in sem), all(n == 0 for _, n in sem))
    ex = todos(c, "SELECT estado, count(*) FROM controlo.execucoes GROUP BY 1 ORDER BY 1")
    abertas = um(c, "SELECT count(*) FROM controlo.execucoes WHERE fim IS NULL AND estado <> 'a correr'")
    registar('RNF11', 'execuções registadas por estado', ', '.join(f'{a}: {b}' for a, b in ex), abertas == 0)


# ---------------------------------------------------------------- cenário 2
def cenario_hora(con):
    cenario('Cenário 2 · Acompanhamento hora a hora do interesse')
    c = con.cursor()
    antes = hora_carregada(c)
    _, t = cronometro(ciclos.horario, con)
    depois = hora_carregada(c)
    horas = int((depois - antes).total_seconds() // 3600)
    registar('RNF01', 'duração do ciclo horário (corre ao minuto 5; limite de 60 minutos)',
             f'{t:.1f} s para {horas} hora(s); alertas disponíveis cerca de {5 + t / 60:.0f} min após o fim da hora',
             5 + t / 60 < 60)

    # RF10: sentimento
    s = todos(c, """SELECT 'menções', origem_sentimento, sentimento, count(*) FROM silver.mencoes GROUP BY 2, 3
                    UNION ALL SELECT 'opiniões', origem_sentimento, sentimento, count(*) FROM silver.opinioes GROUP BY 2, 3
                    ORDER BY 1, 2, 3""")
    registar('RF10', 'sentimento por origem', '; '.join(f'{a} / {b} / {x}: {n}' for a, b, x, n in s), None)
    ac = todos(c, """SELECT count(*), count(*) FILTER (WHERE m.sentimento = b.payload->>'_sentimento_gerado')
                     FROM silver.mencoes m JOIN bronze.mencoes b ON b.payload->>'mencao_id' = m.mencao_id
                     WHERE m.origem_sentimento = 'modelo'""")[0]
    if ac[0]:
        registar('RF10', 'menções: acordo entre o modelo e a etiqueta do gerador', f'{100 * ac[1] / ac[0]:.1f}% de {ac[0]}', None)
    ao = todos(c, """SELECT count(*), count(*) FILTER (WHERE o.sentimento = CASE WHEN (b.payload->>'classificacao')::int >= 4
                        THEN 'positivo' WHEN (b.payload->>'classificacao')::int = 3 THEN 'neutro' ELSE 'negativo' END)
                     FROM silver.opinioes o JOIN bronze.opinioes b ON b.payload->>'opiniao_id' = o.opiniao_id
                     WHERE o.origem_sentimento = 'modelo'""")[0]
    if ao[0]:
        registar('RF10', 'opiniões: acordo entre o modelo e as estrelas', f'{100 * ao[1] / ao[0]:.1f}% de {ao[0]}', None)
    if not ac[0] and not ao[0]:
        registar('RF10', 'modelo de sentimento', 'não instalado: usada a alternativa simples', None)

    # RF13
    cr = todos(c, """SELECT c.nome, g.modalidade, round(100 * g.crescimento_7d, 1), round(100 * g.aceleracao_7d, 1)
                     FROM gold.vw_crescimento_procura g JOIN gold.dim_clube c USING (clube_sk)
                     WHERE g.nivel = 'clube_modalidade' AND g.data = (SELECT max(data) FROM gold.vw_crescimento_procura)
                     ORDER BY g.aceleracao_7d DESC NULLS LAST LIMIT 3""")
    registar('RF13', 'maior aceleração no último dia (crescimento; aceleração, em p.p.)',
             '; '.join(f'{a} {b}: {x:+}%, {y:+}' for a, b, x, y in cr), len(cr) > 0)

    # RF14, RF15, RNF14 e RNF15
    ind = um(c, """SELECT count(*) FROM controlo.execucoes WHERE processo = 'analise:alertas_interesse'
                   AND inicio > now() - interval '1 day'""")
    registar('RF14', 'avaliações do índice composto nas últimas 24 h', ind, ind > 0)
    al = todos(c, """SELECT tipo, count(*) FILTER (WHERE estado = 'aberto'), count(*),
                            round(count(*) / 14.0, 1)
                     FROM gold.analise_alertas_tendencias WHERE aberto_em >= (SELECT max(aberto_em) FROM gold.analise_alertas_tendencias) - interval '14 days'
                     GROUP BY 1 ORDER BY 1""")
    registar('RF14/RF15', 'alertas por tipo nos últimos 14 dias (abertos / total)',
             ', '.join(f'{t}: {a}/{n}' for t, a, n, _ in al), any(t == 'oportunidade' for t, *_ in al))
    exemplo = todos(c, """SELECT c.nome, a.valor, a.limiar, a.sinal_origem, a.detalhe->>'esperado'
                          FROM gold.analise_alertas_tendencias a JOIN gold.dim_clube c USING (clube_sk)
                          WHERE a.tipo = 'situacao_extraordinaria' ORDER BY a.aberto_em DESC LIMIT 1""")
    if exemplo:
        n, v, l, s, e = exemplo[0]
        registar('RF15', 'situação extraordinária mais recente', f'{n}: valor {v} (z ≥ {l}), sinal {s}', True)
    por_dia = um(c, """SELECT round(count(*) / 14.0, 1) FROM gold.analise_alertas_tendencias
                       WHERE tipo IN ('oportunidade', 'interesse_negativo', 'situacao_extraordinaria')
                       AND aberto_em >= (SELECT max(aberto_em) FROM gold.analise_alertas_tendencias) - interval '14 days'""")
    registar('RNF14', 'alertas de marketing novos por dia (média de 14 dias)', por_dia, float(por_dia) <= 10)
    sem = um(c, "SELECT count(*) FROM gold.analise_alertas_tendencias WHERE sinal_origem IS NULL OR limiar IS NULL OR valor IS NULL")
    registar('RNF15', 'alertas sem valor, limiar ou sinal de origem', sem, sem == 0)


# ---------------------------------------------------------------- cenário 3
def cenario_compras(con, rapido):
    cenario('Cenário 3 · Planeamento de compras e de estampagem')
    c = con.cursor()
    if not rapido:
        ontem = datetime.now(UTC).date() - timedelta(days=1)
        _, t = cronometro(ciclos.diario, con, ontem)
        registar('RNF02', 'duração do ciclo diário (começa à 01h00; limite 06h00)', f'{t / 60:.1f} min', t < 5 * 3600)

    ant = todos(c, "SELECT clube, sinal, antecedencia_dias, correlacao FROM gold.mv_antecedencia_sinais ORDER BY 1, 2")
    registar('RF16', 'antecedência (dias) e correlação de cada sinal',
             '; '.join(f'{a} / {s}: {d if d is not None else "—"} ({r})' for a, s, d, r in ant), len(ant) == 15)

    pv = todos(c, """SELECT count(DISTINCT (clube_sk, modalidade)), count(*), min(horizonte), max(horizonte),
                            count(*) FILTER (WHERE ic_inferior IS NULL OR ic_superior IS NULL)
                     FROM gold.analise_previsoes_compras
                     WHERE data_previsao = (SELECT max(data_previsao) FROM gold.analise_previsoes_compras)""")[0]
    registar('RF17/RNF15', 'previsões: séries, valores, horizontes, sem intervalo de confiança',
             f'{pv[0]} séries, {pv[1]} valores, horizontes {pv[2]} a {pv[3]}, {pv[4]} sem intervalo',
             pv[0] == 10 and pv[3] == 4 and pv[4] == 0)
    m = todos(c, """SELECT modelo, round(avg(wape), 3), round(avg(mae), 1), round(avg(rmse), 1), count(DISTINCT (clube_sk, modalidade)) FILTER (WHERE escolhido)
                    FROM gold.analise_avaliacao_modelos
                    WHERE data_avaliacao = (SELECT max(data_avaliacao) FROM gold.analise_avaliacao_modelos)
                    GROUP BY 1 ORDER BY 2""")
    registar('RF18', 'modelos (WAPE, MAE, RMSE médios; n.º de séries em que foi escolhido)',
             '; '.join(f'{a}: {w}, {ma}, {r}, {n}' for a, w, ma, r, n in m), len(m) == 4)
    ganho = todos(c, """WITH x AS (SELECT clube_sk, modalidade, avg(wape) FILTER (WHERE escolhido) e,
                                          avg(wape) FILTER (WHERE modelo = 'referencia') r
                                   FROM gold.analise_avaliacao_modelos
                                   WHERE data_avaliacao = (SELECT max(data_avaliacao) FROM gold.analise_avaliacao_modelos)
                                   GROUP BY 1, 2)
                        SELECT round(avg(e), 3), round(avg(r), 3) FROM x""")[0]
    registar('RF18', 'WAPE médio do modelo escolhido face à referência sazonal', f'{ganho[0]} vs {ganho[1]}', ganho[0] <= ganho[1])

    ru = todos(c, """SELECT acao, count(*) FROM gold.analise_alertas_tendencias WHERE tipo = 'risco_rutura' AND estado = 'aberto'
                     GROUP BY 1 ORDER BY 1""")
    registar('RF19', 'alertas de rutura abertos por ação', ', '.join(f'{a}: {n}' for a, n in ru), None)

    # RF20: deadstock simulado a 15 de abril (os alertas criados são apagados no fim)
    abril = date(datetime.now(UTC).year if datetime.now(UTC).month > 5 else datetime.now(UTC).year - 1, 4, 15)
    alertas.deadstock(con, abril)
    ds = todos(c, """SELECT count(*), coalesce(sum(valor), 0), max(execucao_id) FROM gold.analise_alertas_tendencias
                     WHERE tipo = 'risco_deadstock' AND aberto_em = %s""",
               (datetime.combine(abril + timedelta(days=1), datetime.min.time(), UTC),))[0]
    registar('RF20', f'deadstock com a data de {abril:%d/%m/%Y} (alertas; unidades em excesso)', f'{ds[0]}; {ds[1]:.0f}', ds[0] > 0)
    c.execute("DELETE FROM gold.analise_alertas_tendencias WHERE tipo = 'risco_deadstock' AND execucao_id = %s", (ds[2],))
    con.commit()

    rc = todos(c, """SELECT count(*), coalesce(sum(recomendado), 0), count(*) FILTER (WHERE recomendado % 50 <> 0)
                     FROM gold.vw_recomendacoes_compra WHERE recomendado > 0""")[0]
    registar('RF21', 'recomendações de compra (artigos; unidades; fora dos lotes de 50)', f'{rc[0]}; {rc[1]}; {rc[2]}', rc[2] == 0)
    pe = todos(c, """SELECT count(*), count(*) FILTER (WHERE stock_atual < ponto_encomenda) FROM gold.mv_ponto_encomenda""")[0]
    registar('RF22', 'material de estampagem: pontos de encomenda calculados; abaixo do ponto', f'{pe[0]}; {pe[1]}', pe[0] > 0)

    c.execute("BEGIN")
    c.execute("SET LOCAL analise.data_ref = %s", (abril.isoformat(),))
    bl = todos(c, "SELECT count(*), count(*) FILTER (WHERE bloqueado AND recomendado = 0) FROM gold.vw_recomendacoes_compra")[0]
    con.rollback()
    registar('RF23', f'recomendações bloqueadas com a data de {abril:%d/%m/%Y}', f'{bl[1]} de {bl[0]}', bl[0] > 0 and bl[0] == bl[1])


# ---------------------------------------------------------------- cenário 4
def cenario_paineis(con):
    cenario('Cenário 4 · Painéis e perfis de acesso')
    from streamlit.testing.v1 import AppTest
    app = os.path.join(RAIZ, 'dashboard', 'app.py')
    for u, pw, rf in (('cristiano', 'inventario123', 'RF24/RF28'), ('bernardo', 'marketing123', 'RF25'),
                      ('claudio', 'executivo123', 'RF26'), ('diogo', 'loja123', 'RF27')):
        at = AppTest.from_file(app, default_timeout=120)
        at.run()
        at.text_input[0].input(u)
        at.text_input[1].input(pw)
        at.button[0].click()
        t = time.perf_counter()
        at.run()
        t = time.perf_counter() - t
        erros = len(at.exception) + len(at.error)
        secoes = [s.value for s in at.subheader][1:]
        extra = ''
        if u == 'cristiano':
            n_bot = len(at.get('download_button'))
            extra = f'; {n_bot} botões de exportação'
        registar(rf, f'painel de {u}: secções{extra}', ', '.join(secoes), erros == 0)
        registar('RNF03', f'painel de {u}: tempo de carregamento (limite 3 s)', f'{t:.2f} s', t < 3)

    lj = psycopg2.connect(config.dsn_dw('perfil_loja', 'perfil_loja'))
    cl = lj.cursor()
    t = time.perf_counter()
    cl.execute("""SELECT local, stock FROM gold.vw_mart_loja WHERE sku = 'FCL-26-P-PRE-10-M' """)
    cl.fetchall()
    t = time.perf_counter() - t
    registar('RNF03', 'consulta de disponibilidade de um artigo (limite 1 s)', f'{t * 1000:.0f} ms', t < 1)
    lj.close()

    # RNF08: cada perfil só lê o seu data mart
    marts = {'inventario': 'gold.vw_mart_inventario', 'marketing': 'gold.vw_mart_marketing',
             'executivo': 'gold.vw_mart_executivo', 'loja': 'gold.vw_mart_loja'}
    outros = ['silver.vendas', 'gold.fact_vendas', 'bronze.mencoes']
    certos, total = 0, 0
    for perfil in marts:
        p = psycopg2.connect(config.dsn_dw(f'perfil_{perfil}', f'perfil_{perfil}'))
        p.autocommit = True
        for alvo in list(marts.values()) + outros:
            esperado = alvo == marts[perfil]
            try:
                p.cursor().execute(f'SELECT 1 FROM {alvo} LIMIT 1')
                permitido = True
            except psycopg2.errors.InsufficientPrivilege:
                permitido = False
            total += 1
            certos += permitido == esperado
        p.close()
    registar('RNF08', 'acessos (perfil × tabela) com a permissão esperada', f'{certos} de {total}', certos == total)


# ---------------------------------------------------------------- cenário 5
def soma_factos(c, ini, fim):
    a, b = int(ini.strftime('%Y%m%d%H')), int(fim.strftime('%Y%m%d%H'))
    return todos(c, """SELECT (SELECT count(*) || '/' || coalesce(sum(quantidade), 0) FROM gold.fact_vendas
                               WHERE data_sk * 100 + hora_sk >= %(a)s AND data_sk * 100 + hora_sk < %(b)s),
                              (SELECT count(*) || '/' || coalesce(sum(pesquisas + mencoes_positivas), 0) FROM gold.fact_interesse_procura
                               WHERE data_sk * 100 + hora_sk >= %(a)s AND data_sk * 100 + hora_sk < %(b)s),
                              (SELECT count(*) || '/' || coalesce(sum(stock_disponivel), 0) FROM gold.fact_inventario
                               WHERE data_sk >= %(a)s / 100 AND data_sk < %(b)s / 100)""", {'a': a, 'b': b})[0]


def cenario_falhas(con, rapido):
    cenario('Cenário 5 · Falhas, repetição e volume')
    c = con.cursor()
    o = psycopg2.connect(config.dsn_oltp()).cursor()
    privs = todos(o, """SELECT table_name, string_agg(privilege_type, ', ') FROM information_schema.role_table_grants
                        WHERE grantee = 'extracao_leitura' GROUP BY 1""")
    registar('RNF04', 'privilégios do utilizador de extração na base transacional',
             '; '.join(f'{t}: {p}' for t, p in privs), privs == [('auditoria_alteracoes', 'SELECT')])
    dur = todos(c, """SELECT round(avg(extract(epoch FROM fim - inicio))::numeric, 2), round(max(extract(epoch FROM fim - inicio))::numeric, 2)
                      FROM controlo.execucoes WHERE processo = 'extracao:cdc' AND registos_lidos < 10000""")[0]
    registar('RNF04', 'duração da extração incremental (média; máximo)', f'{dur[0]} s; {dur[1]} s', None)

    # RNF05: repetir a extração e as cargas não duplica nada
    nb = um(c, "SELECT count(*) FROM bronze.vendas_cdc")
    # uma execução com a marca de água a zero faz a extração seguinte voltar a ler toda a auditoria
    c.execute("""INSERT INTO controlo.execucoes (processo, fim, marca_agua, estado, detalhe)
                 VALUES ('extracao:cdc', now(), '0', 'sucesso', 'validação: repetição da extração')""")
    con.commit()
    extracao.cdc(con)
    nb2 = um(c, "SELECT count(*) FROM bronze.vendas_cdc")
    registar('RNF05', 'Bronze antes e depois de repetir a extração desde o início', f'{nb} -> {nb2}', nb == nb2)

    fim = hora_carregada(c)
    ini = datetime.combine(fim.date() - timedelta(days=2), datetime.min.time(), UTC)
    fim_dia = datetime.combine(fim.date(), datetime.min.time(), UTC)
    antes = soma_factos(c, ini, fim_dia)
    carregamento.factos(con, ini, fim_dia)
    depois = soma_factos(c, ini, fim_dia)
    registar('RNF05', 'factos de dois dias antes e depois de os recarregar (linhas/soma)', f'{antes} -> {depois}', antes == depois)

    if not rapido:
        # interrompe a carga a meio (como uma falha de ligação) e volta a corrê-la
        cod = (f"from datetime import datetime; from integracao import carregamento; from integracao.db import dw; "
               f"carregamento.factos(dw(), datetime.fromisoformat('{ini.isoformat()}'), datetime.fromisoformat('{fim_dia.isoformat()}'))")
        p = subprocess.Popen([sys.executable, '-c', cod], cwd=RAIZ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)
        p.kill()
        p.wait()
        meio = soma_factos(c, ini, fim_dia)
        carregamento.factos(con, ini, fim_dia)
        depois2 = soma_factos(c, ini, fim_dia)
        registar('RNF05', 'factos depois de interromper a carga e de a repetir', f'{meio} -> {depois2}', depois2 == antes)

        # RNF06: débito do broker MQTT e da transformação
        try:
            import paho.mqtt.client as mqtt
            n, recebidas, pronto = 20000, [0], threading.Event()

            def ao_receber(cl, u, m):
                recebidas[0] += 1
                if recebidas[0] >= n:
                    pronto.set()
            ligado = threading.Event()
            sub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='camisa10-teste-sub')
            sub.on_message = ao_receber
            sub.on_connect = lambda cl, u, f, rc, p: (cl.subscribe('camisa10-teste/carga', qos=1), ligado.set())
            sub.connect(config.MQTT_HOST, config.MQTT_PORT)
            sub.loop_start()
            ligado.wait(10)
            pub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='camisa10-teste-pub')
            pub.max_inflight_messages_set(1000)
            pub.max_queued_messages_set(0)
            pub.connect(config.MQTT_HOST, config.MQTT_PORT)
            pub.loop_start()
            msg = json.dumps({'evento_id': 'teste', 'tipo': 'visualizacao', 'sku': 'FCL-26-P-NEU-M',
                              'timestamp': '2026-01-01T00:00:00Z', 'sessao': 'x' * 32})
            time.sleep(0.5)
            t = time.perf_counter()
            for _ in range(n):
                pub.publish('camisa10-teste/carga', msg, qos=1)
            pronto.wait(120)
            t = time.perf_counter() - t
            pub.loop_stop()
            sub.loop_stop()
            taxa = recebidas[0] / t
            registar('RNF06', 'débito do broker MQTT (QoS 1)', f'{recebidas[0]} de {n} mensagens, {taxa:,.0f} msg/s '
                     f'(pico exigido: 2 M/dia ≈ {2e6 / 86400 * 5:,.0f} msg/s com um pico de 5× a média)',
                     recebidas[0] == n and taxa > 2e6 / 86400 * 5)
        except Exception as e:  # broker indisponível
            registar('RNF06', 'débito do broker MQTT', f'não medido ({e})', None)
    tr = todos(c, """SELECT processo, sum(registos_lidos), sum(extract(epoch FROM fim - inicio)) FROM controlo.execucoes
                     WHERE processo IN ('transformacao:navegacao', 'transformacao:mencoes') AND registos_lidos > 100000
                     GROUP BY 1 ORDER BY 1""")
    registar('RNF06', 'débito da transformação na carga inicial',
             '; '.join(f'{p.split(":")[1]}: {l / s:,.0f} registos/s' for p, l, s in tr), all(l / s > 2e6 / 86400 * 5 for p, l, s in tr))


def escrever_md():
    linhas = ['# Resultados da validação do protótipo', '', f'Executada em {datetime.now(UTC):%Y-%m-%d %H:%M} UTC.', '']
    atual = None
    for cen, req, ver, res, ok in RESULTADOS:
        if cen != atual:
            linhas += ['', f'## {cen}', '', '| Requisito | Verificação | Resultado | Estado |', '|---|---|---|---|']
            atual = cen
        estado = {True: 'cumprido', False: 'não cumprido', None: 'informativo'}[ok]
        linhas.append(f'| {req} | {ver} | {res.replace("|", "/")} | {estado} |')
    ok = sum(1 for *_, x in RESULTADOS if x is True)
    nok = sum(1 for *_, x in RESULTADOS if x is False)
    linhas += ['', f'**{ok} verificações cumpridas, {nok} não cumpridas.**', '']
    with open(os.path.join(RAIZ, 'validacao', 'resultados.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(linhas))
    print(f'\n{ok} verificações cumpridas, {nok} não cumpridas (validacao/resultados.md)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rapido', action='store_true')
    ap.add_argument('--cenarios', default='12345')
    a = ap.parse_args()
    con = dw()
    oltp = psycopg2.connect(config.dsn_oltp())
    oltp.set_session(readonly=True, autocommit=True)
    if '1' in a.cenarios:
        cenario_dados(con, oltp)
    if '2' in a.cenarios:
        cenario_hora(con)
    if '3' in a.cenarios:
        cenario_compras(con, a.rapido)
    if '4' in a.cenarios:
        cenario_paineis(con)
    if '5' in a.cenarios:
        cenario_falhas(con, a.rapido)
    escrever_md()


if __name__ == '__main__':
    main()
