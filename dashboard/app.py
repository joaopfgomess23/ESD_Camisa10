"""Painéis da Camisa10 (ponto 7.4 do relatório), em Streamlit.

Cada perfil entra com o seu utilizador (streamlit-authenticator) e a aplicação liga-se ao
Data Warehouse com o utilizador do PostgreSQL desse perfil, que só pode ler o seu data mart
(RNF08). Os tempos de cada consulta são registados para o RNF03.
"""
import json
import os
import sys
import time

# o `streamlit run dashboard/app.py` só põe a pasta dashboard/ no sys.path; junta a raiz do
# projeto para se poder importar o pacote `comum`
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))     # ui.py (estilos e componentes)

import altair as alt
import pandas as pd
import psycopg2
import streamlit as st
import streamlit_authenticator as stauth
import yaml

from comum import config
import ui

st.set_page_config(page_title='Camisa10', page_icon='⚽', layout='wide', initial_sidebar_state='collapsed')
ui.estilo()
# eixos de datas em português (o Vega-Lite usa os nomes dos meses em inglês)
EIXO_MES = alt.Axis(tickCount="month",labelExpr="['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'][month(datum.value)]"
                              " + (month(datum.value) == 0 ? ' ' + year(datum.value) : '')")
AZUL, CINZA, VERMELHO, VERDE, LARANJA = '#2F5D8C', '#9DB7D5', '#C0392B', '#3E8E5B', '#E08E0B'

with open(os.path.join(os.path.dirname(__file__), 'utilizadores.yaml'), encoding='utf-8') as f:
    CONF = yaml.safe_load(f)


@st.cache_resource
def ligacao(perfil):
    p = CONF['perfis'][perfil]
    con = psycopg2.connect(config.dsn_dw(p['utilizador_bd'], p['palavra_passe_bd']))
    # sem autocommit, cada SELECT deixava a ligação "idle in transaction" e os bloqueios de leitura
    # impediam o REFRESH MATERIALIZED VIEW do ciclo horário (e as consultas seguintes ficavam em espera)
    con.set_session(readonly=True, autocommit=True)
    return con


def consulta(perfil, sql, params=None):
    t0 = time.perf_counter()
    con = ligacao(perfil)
    try:
        df = pd.read_sql(sql, con, params=params)
    except Exception:
        con.rollback()
        raise
    st.session_state.setdefault('tempos', []).append(time.perf_counter() - t0)
    return df


# ---------------------------------------------------------------- inventário e compras
def painel_inventario():
    P = 'inventario'
    clubes = consulta(P, "SELECT DISTINCT clube FROM gold.vw_mart_inventario_previsoes ORDER BY 1")['clube'].tolist()
    locais = consulta(P, "SELECT DISTINCT local FROM gold.vw_mart_inventario WHERE canal <> 'online' AND data = gold.data_ref() ORDER BY 1")['local'].tolist()
    cab, ref = st.columns([1, 1], vertical_alignment='bottom')
    cab.title('Inventário e Compras')
    sub = ref.empty()
    if not clubes:
        st.info('Ainda não há previsões calculadas. Aparecem depois da carga inicial ou do primeiro ciclo diário.')
        return
    with st.container(horizontal=True, key='filtros-inventario'):
        clube = st.segmented_control('Clube', clubes, default=clubes[0], required=True)
        modalidade = st.segmented_control('Modalidade', ['neutra', 'pre-estampada'], default='neutra', required=True,
                                          format_func=lambda m: {'neutra': 'Neutra', 'pre-estampada': 'Pré-estampada'}[m])
        tamanho = st.segmented_control('Tamanho', ['Todos', 'S', 'M', 'L', 'XL'], default='Todos', required=True)
        local = st.selectbox('Local', ['Todos'] + locais, width=220)

    esq, dir_ = st.columns([1.75, 1])
    with esq, st.container(key='cartao-destaque-previsao', height='stretch'):
        st.subheader('Previsão semanal', anchor=False)
        hist = consulta(P, """SELECT semana_inicio, unidades FROM gold.vw_mart_inventario_vendas_semanais
                              WHERE clube = %s AND modalidade = %s AND semana_inicio >= current_date - 7 * 30
                                AND semana_inicio < date_trunc('week', current_date) ORDER BY 1""", (clube, modalidade))
        prev = consulta(P, """SELECT semana_inicio, quantidade_prevista, ic_inferior, ic_superior, modelo, data_previsao
                              FROM gold.vw_mart_inventario_previsoes WHERE clube = %s AND modalidade = %s
                              AND data_previsao = (SELECT max(data_previsao) FROM gold.vw_mart_inventario_previsoes)
                              ORDER BY 1""", (clube, modalidade))
        aval = consulta(P, """SELECT modelo, avg(wape) AS wape FROM gold.vw_mart_inventario_modelos WHERE clube = %s
                              AND modalidade = %s AND data_avaliacao = (SELECT max(data_avaliacao) FROM gold.vw_mart_inventario_modelos)
                              GROUP BY 1""", (clube, modalidade))
        hist['semana_inicio'] = pd.to_datetime(hist['semana_inicio'])
        series = [('Vendas reais', ui.TINTA), ('Previsão', ui.AZUL)]
        if not prev.empty:
            prev['semana_inicio'] = pd.to_datetime(prev['semana_inicio'])
            mod = prev['modelo'].iloc[0]
            w = aval.set_index('modelo')['wape'] if not aval.empty else {}
            st.html(ui.kpis([('Modelo escolhido', ui.MODELOS.get(mod, mod), ''),
                             ('WAPE na validação', ui.pct(float(w.get(mod, 0))), f'referência sazonal {ui.pct(float(w.get("referencia", 0)))}'),
                             ('Próximas 4 semanas', f'{ui.inteiro(prev["quantidade_prevista"].sum())} camisolas',
                              f'entre {ui.inteiro(prev["ic_inferior"].sum())} e {ui.inteiro(prev["ic_superior"].sum())}')]))
            sub.html(f'<div class="secao" style="justify-content:flex-end"><span>Previsões calculadas a '
                     f'{ui.data_hora(pd.Timestamp(prev["data_previsao"].iloc[0])).split(",")[0]}</span></div>')
            st.html(ui.legenda_linhas(series + [('Intervalo de confiança a 95%', '#C9D6FB')]))
        else:
            st.html(ui.legenda_linhas(series[:1]))
        perto = alt.selection_point(nearest=True, on='pointerover', fields=['semana_inicio'], empty=False, clear='pointerout')
        y = alt.Y('unidades:Q', title=None)
        camadas = [alt.Chart(hist).mark_line(color=ui.TINTA, strokeWidth=2, interpolate='monotone').encode(
            x=alt.X('semana_inicio:T', title=None, axis=EIXO_MES), y=y)]
        if not prev.empty:
            camadas.insert(0, alt.Chart(prev).mark_area(color=ui.AZUL, opacity=0.14).encode(
                x='semana_inicio:T', y='ic_inferior:Q', y2='ic_superior:Q'))
            camadas.append(alt.Chart(prev).mark_line(color=ui.AZUL, strokeWidth=2, strokeDash=[5, 4]).encode(
                x='semana_inicio:T', y='quantidade_prevista:Q'))
            camadas.append(alt.Chart(prev).mark_point(color=ui.AZUL, filled=True, size=50, stroke='white', strokeWidth=2).encode(
                x='semana_inicio:T', y='quantidade_prevista:Q',
                tooltip=[alt.Tooltip('semana_inicio:T', title='Semana de', format='%d/%m/%Y'),
                         alt.Tooltip('quantidade_prevista:Q', title='Previsão', format='.0f'),
                         alt.Tooltip('ic_inferior:Q', title='Mínimo (95%)', format='.0f'),
                         alt.Tooltip('ic_superior:Q', title='Máximo (95%)', format='.0f')]))
        camadas.append(alt.Chart(hist).mark_point(color=ui.TINTA, filled=True, size=50, stroke='white', strokeWidth=2).encode(
            x='semana_inicio:T', y='unidades:Q', opacity=alt.condition(perto, alt.value(1), alt.value(0)),
            tooltip=[alt.Tooltip('semana_inicio:T', title='Semana de', format='%d/%m/%Y'),
                     alt.Tooltip('unidades:Q', title='Vendidas')]).add_params(perto))
        st.altair_chart(ui.grafico(alt.layer(*camadas), 260), width='stretch')
    with dir_, st.container(key='cartao-alertas', height='stretch'):
        st.subheader('Alertas ativos', anchor=False)
        al = consulta(P, """SELECT tipo, sku AS artigo, coalesce(detalhe->>'local', local) AS local,
                                   CASE WHEN tipo = 'risco_rutura' THEN CASE WHEN (detalhe->>'stock')::int = 0 THEN 'esgotado'
                                        ELSE round(valor) || ' dias' END END AS cobertura,
                                   acao, to_char(aberto_em, 'DD/MM HH24:MI') AS desde
                            FROM gold.vw_mart_inventario_alertas a
                            -- modalidade e tamanho do artigo do alerta; os alertas sem artigo (material de estampagem,
                            -- situação extraordinária do clube) não têm modalidade e aparecem sempre
                            LEFT JOIN (SELECT DISTINCT sku, modalidade, tamanho FROM gold.vw_mart_inventario
                                       WHERE data = gold.data_ref()) p USING (sku)
                            WHERE estado = 'aberto' AND (clube = %s OR clube = 'Não aplicável')
                              AND (p.modalidade IS NULL OR p.modalidade = %s)
                              AND (%s = 'Todos' OR p.tamanho IS NULL OR p.tamanho = %s)
                              AND (%s = 'Todos' OR coalesce(detalhe->>'local', local) IS NULL OR coalesce(detalhe->>'local', local) = %s)
                            ORDER BY tipo, aberto_em DESC""", (clube, modalidade, tamanho, tamanho, local, local))
        st.html(ui.lista_alertas(al.to_dict('records')))

    esq, dir_ = st.columns([1.35, 1])
    with esq, st.container(key='cartao-recomendacoes', height='stretch'):
        st.subheader('Recomendações de compra (2 a 4 semanas)', anchor=False)
        rec = consulta(P, """SELECT sku AS artigo, prevista AS previsto, stock_rede AS stock, recomendado, lotes, bloqueado
                             FROM gold.vw_mart_inventario_recomendacoes
                             WHERE clube = %s AND modalidade = %s ORDER BY recomendado DESC, sku""", (clube, modalidade))
        if not rec.empty and rec['bloqueado'].any():
            st.html('<div class="aviso-banda">A partir de 1 de abril, as recomendações de camisolas da época corrente '
                    'ficam bloqueadas (RF23).</div>')
        st.html(ui.tabela_recomendacoes(rec.to_dict('records')))
        # RF28: exportação das necessidades para o fornecedor
        todas = consulta(P, """SELECT sku, clube, modalidade, recomendado AS quantidade, lotes FROM gold.vw_mart_inventario_recomendacoes
                               WHERE recomendado > 0 ORDER BY clube, sku""")
        with st.container(horizontal=True, key='exportar'):
            st.download_button('Exportar necessidades (CSV)', todas.to_csv(index=False).encode('utf-8'),
                               'necessidades_camisa10.csv', 'text/csv', icon=':material/download:')
            st.download_button('Exportar necessidades (JSON)', todas.to_json(orient='records', force_ascii=False).encode('utf-8'),
                               'necessidades_camisa10.json', 'application/json', icon=':material/download:')
            st.caption(f'{len(todas)} artigos com compra recomendada, todos os clubes')
    with dir_, st.container(key='cartao-stock', height='stretch'):
        st.subheader('Stock por local', anchor=False)
        # só os artigos da época corrente: a coluna epoca da vista é a época do dia, não a do artigo, por
        # isso a época do artigo lê-se no SKU (FCL-27-P-PRE-10-M é da época 2026/27)
        artigos = consulta(P, """SELECT DISTINCT sku FROM gold.vw_mart_inventario WHERE clube = %s AND modalidade = %s
                                 AND tipo = 'camisola' AND data = gold.data_ref() AND split_part(sku, '-', 2) = right(epoca, 2)
                                 AND (%s = 'Todos' OR tamanho = %s) ORDER BY 1""", (clube, modalidade, tamanho, tamanho))
        sku = st.selectbox('Artigo', ['Todos'] + artigos['sku'].tolist())
        # todos os locais com todos os artigos (LEFT JOIN): um artigo que nunca chegou a uma loja não tem linha
        # de stock e conta como esgotado, para todas as lojas terem o mesmo total
        locais_sql = """SELECT DISTINCT local, canal FROM gold.vw_mart_inventario
                        WHERE data = gold.data_ref() AND canal <> 'online'"""
        if sku == 'Todos':
            df = consulta(P, f"""WITH art AS (SELECT DISTINCT sku FROM gold.vw_mart_inventario WHERE clube = %s AND modalidade = %s
                                              AND tipo = 'camisola' AND data = gold.data_ref()
                                              AND split_part(sku, '-', 2) = right(epoca, 2) AND (%s = 'Todos' OR tamanho = %s)),
                                      loc AS ({locais_sql} AND (%s = 'Todos' OR local = %s)),
                                      hoje AS (SELECT local, sku, stock_disponivel FROM gold.vw_mart_inventario WHERE data = gold.data_ref())
                                 SELECT loc.local, loc.canal = 'armazem' AS armazem, coalesce(sum(hoje.stock_disponivel), 0) AS unidades,
                                        count(*) FILTER (WHERE coalesce(hoje.stock_disponivel, 0) = 0) AS esgotados,
                                        count(*) FILTER (WHERE hoje.sku IS NULL) AS sem_registo, count(*) AS artigos
                                 FROM loc CROSS JOIN art LEFT JOIN hoje ON hoje.local = loc.local AND hoje.sku = art.sku
                                 GROUP BY 1, 2 ORDER BY 2 DESC, 1""", (clube, modalidade, tamanho, tamanho, local, local))
            linhas = []
            for r in df.itertuples():
                nunca = f' ({r.sem_registo} nunca recebido{"s" if r.sem_registo > 1 else ""})' if r.sem_registo else ''
                linhas.append({'local': r.local, 'armazem': r.armazem, 'unidades': int(r.unidades or 0),
                               'nota': f'{r.esgotados} de {r.artigos} artigos esgotados{nunca}' if r.esgotados else 'nenhum artigo esgotado',
                               'mau': bool(r.esgotados)})
        else:
            df = consulta(P, f"""WITH loc AS ({locais_sql}),
                                      s AS (SELECT local, max(stock_disponivel) FILTER (WHERE data = gold.data_ref()) AS unidades,
                                                   sum(horas_sem_stock) AS horas
                                            FROM gold.vw_mart_inventario WHERE sku = %s AND data > gold.data_ref() - 7 GROUP BY 1)
                                 SELECT loc.local, loc.canal = 'armazem' AS armazem, s.unidades, s.horas, s.local IS NULL AS sem_registo
                                 FROM loc LEFT JOIN s USING (local) ORDER BY 2 DESC, 1""", (sku,))
            linhas = []
            for r in df.itertuples():
                u, h = int(r.unidades or 0), int(r.horas or 0)
                if r.sem_registo:
                    nota = 'nunca recebido nesta loja'
                else:
                    nota = ', '.join(x for x in ('esgotado agora' if u == 0 else '', f'{h} h sem stock em 7 dias' if h else '') if x)
                linhas.append({'local': r.local, 'armazem': r.armazem, 'unidades': u, 'nota': nota, 'mau': u == 0})
        st.html(ui.barras_locais(linhas))


# ---------------------------------------------------------------- marketing
def ligas_marketing(P):
    """Ligas disponíveis na vw_mart_marketing; None se a vista ainda não tiver a coluna liga."""
    tem = consulta(P, """SELECT 1 FROM information_schema.columns WHERE table_schema = 'gold'
                         AND table_name = 'vw_mart_marketing' AND column_name = 'liga'""")
    if tem.empty:
        return None
    return consulta(P, "SELECT DISTINCT liga FROM gold.vw_mart_marketing WHERE liga IS NOT NULL ORDER BY 1")['liga'].tolist()


def painel_marketing():
    P = 'marketing'
    ligas = ligas_marketing(P)
    cab, filtros = st.columns([1, 1.15], vertical_alignment='bottom')
    with cab:
        st.title('Marketing e Tendências')
        ref = cab.empty()
    with filtros.container(horizontal=True, horizontal_alignment='right', key='filtros'):
        horas = st.segmented_control('Período', [24, 48], default=24, required=True, format_func=lambda h: f'{h} h')
        liga = st.selectbox('Liga', ['Todas'] + ligas, width=190) if ligas is not None else 'Todas'
        nivel = st.segmented_control('Nível', ['Clubes', 'Jogadores'], default='Clubes', required=True)
    jogadores = nivel == 'Jogadores'
    f_liga = '' if liga == 'Todas' else 'AND liga = %(liga)s'
    f_nivel = 'AND jogador IS NOT NULL' if jogadores else ''
    prm = {'liga': liga}

    esq, dir_ = st.columns([1.75, 1])
    with esq, st.container(key='cartao-destaque-aceleracao', height='stretch'):
        st.subheader(f'Maior aceleração (últimas {horas} h)', anchor=False)
        # índice composto face à média dos 7 dias anteriores, para uma janela com a mesma duração
        rank = consulta(P, f"""
            WITH ref AS (SELECT max(data_hora) AS fim FROM gold.vw_mart_marketing WHERE indice_google_trends IS NOT NULL),
            x AS (SELECT clube, {'jogador' if jogadores else 'NULL::text'} AS jogador,
                         data_hora >= (SELECT fim FROM ref) - interval '{horas - 1} hours' AS atual,
                         pesquisas, visualizacoes + adicoes_carrinho AS navegacao, mencoes_positivas
                  FROM gold.vw_mart_marketing WHERE data_hora > (SELECT fim FROM ref) - interval '{horas} hours' - interval '7 days'
                  AND data_hora <= (SELECT fim FROM ref) {f_nivel} {f_liga}),
            a AS (SELECT clube, jogador, sum(pesquisas) FILTER (WHERE atual) p1, sum(pesquisas) FILTER (WHERE NOT atual) / {7 * 24 / horas} p0,
                         sum(navegacao) FILTER (WHERE atual) n1, sum(navegacao) FILTER (WHERE NOT atual) / {7 * 24 / horas} n0,
                         sum(mencoes_positivas) FILTER (WHERE atual) m1, sum(mencoes_positivas) FILTER (WHERE NOT atual) / {7 * 24 / horas} m0
                  FROM x GROUP BY 1, 2),
            c AS (SELECT *, 0.5 * (p1 / greatest(p0, 1) - 1) AS cp, 0.3 * (n1 / greatest(n0, 1) - 1) AS cn,
                         0.2 * (m1 / greatest(m0, 1) - 1) AS cm FROM a)
            SELECT clube, jogador, round(100 * (cp + cn + cm)) AS indice,
                   CASE greatest(cp, cn, cm) WHEN cp THEN 'Pesquisas' WHEN cn THEN 'Visualizações' ELSE 'Menções' END AS sinal,
                   p1, p0, n1, n0, m1, m0, (SELECT fim FROM ref) AS fim
            FROM c ORDER BY indice DESC NULLS LAST LIMIT 8""", prm)
        al = consulta(P, """SELECT coalesce(jogador || ' (' || clube || ')', clube) AS nome, tipo FROM gold.vw_mart_marketing_alertas
                            WHERE estado = 'aberto' AND tipo IN ('oportunidade', 'interesse_negativo')""")
        alertas = dict(zip(al['nome'], al['tipo']))
        linhas = []
        for r in rank.dropna(subset=['indice']).itertuples():
            chave = f'{r.jogador} ({r.clube})' if jogadores else r.clube
            linhas.append({'nome': r.jogador if jogadores else r.clube, 'sub': r.clube if jogadores else '',
                           'indice': float(r.indice), 'sinal': r.sinal, 'alerta': alertas.get(chave),
                           'dica': [('Pesquisas', f'{ui.inteiro(r.p1 or 0)} (média {ui.inteiro(r.p0 or 0)})'),
                                    ('Visualizações e carrinho', f'{ui.inteiro(r.n1 or 0)} (média {ui.inteiro(r.n0 or 0)})'),
                                    ('Menções positivas', f'{ui.inteiro(r.m1 or 0)} (média {ui.inteiro(r.m0 or 0)})')]})
        st.html(ui.colunas_aceleracao(linhas))
        st.caption('Índice = 50% pesquisas + 30% visualizações e carrinho + 20% menções positivas, face à média dos 7 dias '
                   'anteriores. Os alertas usam a mesma hora dos 7 dias anteriores e um mínimo de 20 eventos na hora.')
        if not rank.empty and pd.notna(rank['fim'].iloc[0]):
            ref.html(f'<div class="secao"><span>Dados até {ui.data_hora(pd.Timestamp(rank["fim"].iloc[0]))}, '
                     f'atualizados de hora a hora</span></div>')
    with dir_, st.container(key='cartao-sentimento', height='stretch'):
        st.subheader('Sentimento das menções e opiniões (7 dias)', anchor=False)
        sent = consulta(P, f"""SELECT {'jogador' if jogadores else 'clube'} AS nome,
                                      {"string_agg(DISTINCT clube, ', ')" if jogadores else "''"} AS sub,
                                      sum(mencoes_positivas + opinioes_positivas) AS positivo,
                                      sum(mencoes_neutras + opinioes_neutras) AS neutro,
                                      sum(mencoes_negativas + opinioes_negativas) AS negativo
                               FROM gold.vw_mart_marketing WHERE data_hora > (SELECT max(data_hora) FROM gold.vw_mart_marketing) - interval '7 days'
                               {f_nivel} {f_liga} GROUP BY 1""", prm)
        st.html(ui.barras_sentimento([{'nome': r.nome, 'sub': r.sub, 'positivo': int(r.positivo or 0),
                                       'neutro': int(r.neutro or 0), 'negativo': int(r.negativo or 0)}
                                      for r in sent.itertuples()]))

    clubes = consulta(P, f"""SELECT DISTINCT clube FROM gold.vw_mart_marketing
                             WHERE clube NOT IN ('Desconhecido', 'Não aplicável') {f_liga} ORDER BY 1""", prm)['clube'].tolist()
    if not clubes:
        st.info('Não há clubes com dados nesta liga.')
        return
    with st.container(horizontal=True, vertical_alignment='bottom', key='filtro-clube'):
        st.html(ui.secao('Por clube', 'conversão, pesquisas e antecedência dos sinais'), width='content')
        clube = st.segmented_control('Clube', clubes, default=clubes[0], required=True, label_visibility='collapsed')

    c1, c2, c3 = st.columns([1, 1.35, 0.9])
    with c1, st.container(key='cartao-funil', height='stretch'):
        st.subheader('Funil de conversão (últimos 7 dias)', anchor=False)
        fun = consulta(P, """SELECT sum(visualizacoes) AS v, sum(adicoes_carrinho) AS a, sum(abandonos_carrinho) AS b
                             FROM gold.vw_mart_marketing WHERE clube = %s
                             AND data_hora > (SELECT max(data_hora) FROM gold.vw_mart_marketing) - interval '7 days'""", (clube,))
        v, a, b = [int(x or 0) for x in fun.iloc[0]]
        st.html(ui.funil(v, a, b))
    with c2, st.container(key='cartao-trends', height='stretch'):
        st.subheader('Google Trends e pesquisas no site', anchor=False)
        gt = consulta(P, """SELECT data AS dia, avg(indice_google_trends) FILTER (WHERE jogador IS NULL) AS "Google Trends",
                                   sum(pesquisas) AS "Pesquisas no site"
                            FROM gold.vw_mart_marketing WHERE clube = %s GROUP BY 1 ORDER BY 1""", (clube,))
        gt['dia'] = pd.to_datetime(gt['dia'])
        series = [('Google Trends', ui.LARANJA), ('Pesquisas no site', ui.AZUL)]
        st.html(ui.legenda_linhas(series, 'cada série com o seu máximo = 100'))
        longo = gt.melt('dia', var_name='sinal', value_name='valor')
        longo['indice'] = longo.groupby('sinal')['valor'].transform(lambda s: 100 * s / max(s.max(), 1))
        largo = gt.assign(**{'Google Trends': gt['Google Trends'].round(0)})
        perto = alt.selection_point(nearest=True, on='pointerover', fields=['dia'], empty=False, clear='pointerout')
        base = alt.Chart(longo).encode(
            x=alt.X('dia:T', title=None, axis=alt.Axis(format='%d/%m', tickCount=6)),
            y=alt.Y('indice:Q', title=None, scale=alt.Scale(domain=[0, 100])),
            color=alt.Color('sinal:N', scale=alt.Scale(domain=[n for n, _ in series], range=[c for _, c in series])))
        linhas_g = base.mark_line(strokeWidth=2, interpolate='monotone')
        pontos = base.mark_point(filled=True, size=60, stroke='white', strokeWidth=2, opacity=1).encode(
            opacity=alt.condition(perto, alt.value(1), alt.value(0)))
        regua = alt.Chart(largo).mark_rule(color='#C9CED6').encode(
            x='dia:T', tooltip=[alt.Tooltip('dia:T', title='Dia', format='%d/%m/%Y'),
                                alt.Tooltip('Google Trends:Q', title='Google Trends (0 a 100)'),
                                alt.Tooltip('Pesquisas no site:Q', title='Pesquisas no site')],
            opacity=alt.condition(perto, alt.value(1), alt.value(0))).add_params(perto)
        st.altair_chart(ui.grafico(regua + linhas_g + pontos, 230), width='stretch')
    with c3, st.container(key='cartao-antecedencia', height='stretch'):
        ant = consulta(P, "SELECT sinal, antecedencia_dias, correlacao FROM gold.vw_mart_marketing_antecedencia WHERE clube = %s",
                       (clube,))
        st.html(ui.cartao_antecedencia(clube, [
            {'sinal': r.sinal, 'dias': None if pd.isna(r.antecedencia_dias) else int(r.antecedencia_dias),
             'correlacao': None if pd.isna(r.correlacao) else float(r.correlacao)} for r in ant.itertuples()]))


# ---------------------------------------------------------------- executivo
def pct1(x):
    """Percentagem com uma casa decimal e vírgula (24,2%), como no validacao/resultados.md."""
    return f'{x:.1%}'.replace('.', ',')


def rutura_homologa(P, fim):
    """Taxa de rutura de 1 de julho até `fim` (domingo da última semana completa), na época corrente e no
    mesmo período um ano antes. Devolve (taxa atual, taxa anterior, época atual, época anterior, fim) ou None."""
    tem = consulta(P, """SELECT 1 FROM information_schema.views WHERE table_schema = 'gold'
                         AND table_name = 'vw_mart_executivo_rutura_diaria'""")
    if tem.empty:           # vista acrescentada em dezembro de 2026: sem ela, a meta não é mostrada
        return None
    ini = pd.Timestamp(fim.year if fim.month >= 7 else fim.year - 1, 7, 1)
    um_ano = pd.DateOffset(years=1)
    df = consulta(P, """SELECT (data >= %s) AS atual, min(epoca) AS epoca,
                               sum(horas_sem_stock) / nullif(sum(pares) * 24.0, 0) AS taxa
                        FROM gold.vw_mart_executivo_rutura_diaria
                        WHERE data BETWEEN %s AND %s OR data BETWEEN %s AND %s GROUP BY 1""",
                  (ini.date(), ini.date(), fim.date(), (ini - um_ano).date(), (fim - um_ano).date()))
    if len(df) < 2 or df['taxa'].isna().any():
        return None
    a, b = df[df['atual']].iloc[0], df[~df['atual']].iloc[0]
    return float(a['taxa']), float(b['taxa']), a['epoca'], b['epoca'], fim


def painel_executivo():
    P = 'executivo'
    cab, ref = st.columns([1, 1], vertical_alignment='bottom')
    cab.title('Painel Executivo')
    ex = consulta(P, "SELECT * FROM gold.vw_mart_executivo")
    if ex.empty:
        st.info('Ainda não há vendas carregadas no Data Warehouse.')
        return
    ex['semana_inicio'] = pd.to_datetime(ex['semana_inicio'])
    # semana em curso: a da data de referência do DW (último dia com inventário carregado)
    semana_atual = pd.Timestamp(consulta(P, "SELECT date_trunc('week', gold.data_ref())::date AS s")['s'].iloc[0])
    ultima = semana_atual - pd.Timedelta(days=7)                    # última semana completa (segunda a domingo)
    sem = ex[ex['semana_inicio'] == ultima]
    hom = ex[ex['semana_inicio'] == ultima - pd.Timedelta(days=364)]
    vn, vn0 = sem['volume_negocios'].sum(), hom['volume_negocios'].sum()
    margem = sem['margem'].sum() / max(sem['volume_negocios'].sum(), 1)
    rut = float(sem['taxa_rutura'].dropna().iloc[0]) if sem['taxa_rutura'].notna().any() else 0
    # WAPE como no validacao/validar.py: por série (clube e modalidade), média dos 4 horizontes do modelo
    # escolhido e da referência sazonal; depois média simples das séries, sem ponderar pelas vendas
    mod = consulta(P, """SELECT avg(escolhido) AS escolhido, avg(referencia) AS referencia FROM (
                             SELECT clube, modalidade, avg(wape) FILTER (WHERE escolhido) AS escolhido,
                                    avg(wape) FILTER (WHERE modelo = 'referencia') AS referencia
                             FROM gold.vw_mart_executivo_modelos GROUP BY 1, 2) s""")
    w_esc, w_ref = (None if pd.isna(v) else float(v) for v in (mod['escolhido'].iloc[0], mod['referencia'].iloc[0]))
    fim = pd.Timestamp(ultima) + pd.Timedelta(days=6)
    ref.html(f'<div class="secao" style="justify-content:flex-end"><span>Semana de {pd.Timestamp(ultima):%d/%m} a '
             f'{fim:%d/%m/%Y}, a última completa</span></div>')

    with st.container(key='kpis'):        # em ecrãs médios os 4 indicadores passam a 2 × 2 (ui.py)
        k = st.columns(4)
    with k[0], st.container(key='cartao-kpi-vn', height='stretch'):
        st.html(ui.tile('Volume de negócios', ui.euros(vn),
                        ui.variacao(vn / vn0 - 1, True, 'face à semana homóloga') if vn0 else '',
                        '' if vn0 else 'Sem dados da semana homóloga.'))
    with k[1], st.container(key='cartao-kpi-margem', height='stretch'):
        st.html(ui.tile('Margem bruta', f'{margem:.1%}'.replace('.', ','), '',
                        f'{ui.euros(sem["margem"].sum())} sobre o volume de negócios'))
    with k[2], st.container(key='cartao-kpi-rutura', height='stretch'):
        st.html(ui.tile('Taxa de rutura', f'{rut:.1%}'.replace('.', ','), '',
                        'Percentagem das horas em que os artigos estiveram esgotados nas lojas físicas'))
    with k[3], st.container(key='cartao-kpi-wape', height='stretch'):
        if w_esc is None or w_ref is None:
            st.html(ui.tile('WAPE das previsões', '—', '', 'A avaliação dos modelos ainda não correu.'))
        else:
            st.html(ui.tile('WAPE das previsões', pct1(w_esc),
                            ui.etiqueta('ok', '✓', 'abaixo da referência') if w_esc < w_ref else
                            ui.etiqueta('critico', '!', 'acima da referência'),
                            f'Modelo de referência sazonal: {pct1(w_ref)}'))

    esq, dir_ = st.columns([1.3, 1])
    with esq, st.container(key='cartao-destaque-paises', height='stretch'):
        st.subheader('Volume de negócios por canal e país (última semana)', anchor=False)
        g = sem.groupby(['pais', 'canal'])['volume_negocios'].sum().unstack(fill_value=0)
        st.html(ui.barras_paises([{'pais': p, 'fisica': float(r.get('fisica', 0)), 'online': float(r.get('online', 0))}
                                  for p, r in g.iterrows()]))
        st.caption('Online: encomendas entregues nesse país. Lojas físicas: vendas nas lojas desse país.')
    with dir_, st.container(key='cartao-metas', height='stretch'):
        st.subheader('Progresso das metas do projeto', anchor=False)
        itens = []
        rut_hom = rutura_homologa(P, ultima + pd.Timedelta(days=6))
        if rut_hom:
            atual, ant, ep_atual, ep_ant, ate = rut_hom
            itens.append({'nome': 'Taxa de rutura face ao mesmo período da época anterior',
                          'valor': f'{atual:.1%} em {ep_atual} contra {ant:.1%} no mesmo período de {ep_ant} '
                                   f'(1 de julho a {ate:%d/%m})'.replace('.', ','),
                          'alvo': 'Meta: recuperar 30% da procura perdida por rutura (medida pela descida da taxa)',
                          'etiqueta': ui.variacao(atual / ant - 1, False)})
        dead = consulta(P, "SELECT * FROM gold.vw_mart_executivo_deadstock ORDER BY epoca")
        if len(dead) >= 2:
            d1, d0 = int(dead['por_vender'].iloc[-1]), int(dead['por_vender'].iloc[-2])
            var = d1 / d0 - 1
            itens.append({'nome': 'Camisolas por vender no fecho da época',
                          'valor': f'{ui.inteiro(d1)} em {dead["epoca"].iloc[-1]} contra {ui.inteiro(d0)} em {dead["epoca"].iloc[-2]} ({ui.pct(var, sinal=True)})',
                          'alvo': 'Meta: −35% face à época anterior',
                          'etiqueta': ui.etiqueta('ok', '✓', 'cumprida') if var <= -0.35 else ui.etiqueta('critico', '!', 'por cumprir')})
        if w_esc is not None and w_ref is not None:
            itens.append({'nome': 'WAPE das previsões',
                          'valor': f'{pct1(w_esc)} contra {pct1(w_ref)} do modelo de referência',
                          'alvo': 'Meta: WAPE inferior ao do modelo de referência sazonal',
                          'etiqueta': ui.etiqueta('ok', '✓', 'cumprida') if w_esc < w_ref else ui.etiqueta('critico', '!', 'por cumprir')})
        st.html(ui.metas(itens))
        st.caption('O retorno do investimento em publicidade (meta: +20%) é acompanhado nas plataformas de anúncios.')
        # só semanas completas: a semana em curso ainda não acabou e puxava o último ponto para baixo
        tr = ex[ex['semana_inicio'] < semana_atual].groupby('semana_inicio', as_index=False)['taxa_rutura'].mean().tail(52)
        tr['semana_inicio'] = pd.to_datetime(tr['semana_inicio'])
        st.html('<div class="mini-titulo">Taxa de rutura semanal (últimas 52 semanas)</div>')
        perto = alt.selection_point(nearest=True, on='pointerover', fields=['semana_inicio'], empty=False, clear='pointerout')
        # um traço no início de cada mês, exceto no primeiro ponto (se calhar no dia 1, o rótulo desse mês
        # sobrepunha-se ao seguinte e o Vega-Lite escondia metade dos meses)
        meses = pd.date_range(tr['semana_inicio'].min() + pd.Timedelta(days=1), tr['semana_inicio'].max(), freq='MS')
        eixo = alt.Axis(values=[alt.DateTime(year=m.year, month=m.month, date=1) for m in meses], labelExpr=EIXO_MES.labelExpr)
        base = alt.Chart(tr).encode(x=alt.X('semana_inicio:T', title=None, axis=eixo),
                                    y=alt.Y('taxa_rutura:Q', title=None, axis=alt.Axis(format='%')))
        st.altair_chart(ui.grafico(
            base.mark_area(color=ui.AZUL, opacity=0.08, interpolate='monotone')
            + base.mark_line(color=ui.AZUL, strokeWidth=2, interpolate='monotone')
            + base.mark_point(color=ui.AZUL, filled=True, size=50, stroke='white', strokeWidth=2).encode(
                opacity=alt.condition(perto, alt.value(1), alt.value(0)),
                tooltip=[alt.Tooltip('semana_inicio:T', title='Semana de', format='%d/%m/%Y'),
                         alt.Tooltip('taxa_rutura:Q', title='Taxa de rutura', format='.1%')]).add_params(perto), 170),
            width='stretch')


# ---------------------------------------------------------------- loja
def painel_loja(loja_id):
    P = 'loja'
    nome = consulta(P, "SELECT DISTINCT local FROM gold.vw_mart_loja WHERE loja_id = %s", (loja_id,))['local'].iloc[0]
    cab, ref = st.columns([1, 1], vertical_alignment='bottom')
    cab.title(nome)
    ref.html('<div class="secao" style="justify-content:flex-end"><span>Stock do fim do dia anterior menos as vendas de hoje</span></div>')
    with st.container(key='pesquisa'):
        termo = st.text_input('Pesquisar por clube, jogador ou SKU', 'Machado', placeholder='Ex.: Machado, FC Lagares, FCL-27-P')
    esq, dir_ = st.columns([1.6, 1])
    with esq, st.container(key='cartao-destaque-camisolas', height='stretch'):
        st.subheader('Camisolas disponíveis', anchor=False)
        t0 = time.perf_counter()
        df = consulta(P, """SELECT clube, equipamento, modalidade, jogador, sku, tamanho, loja_id, local, canal, stock
                            FROM gold.vw_mart_loja WHERE tipo = 'camisola' AND epoca = (SELECT max(epoca) FROM gold.vw_mart_loja)
                            AND (clube ILIKE %(t)s OR jogador ILIKE %(t)s OR sku ILIKE %(t)s)""", {'t': f'%{termo}%'})
        dt = time.perf_counter() - t0
        linhas = []
        if not df.empty:
            aqui = df[df['loja_id'] == loja_id].set_index('sku')['stock']
            arm = df[df['canal'] == 'armazem'].set_index('sku')['stock']
            outras = df[(df['loja_id'] != loja_id) & (df['canal'] == 'fisica') & (df['stock'] > 0)]
            outras = outras.assign(t=outras['local'].str.replace('Loja de ', '').str.replace('Loja do ', '') + ' ' + outras['stock'].astype(str))
            outras = outras.groupby('sku')['t'].apply(lambda s: ', '.join(s.head(2)) + (f' e mais {len(s) - 2} lojas' if len(s) > 2 else ''))
            base = df.drop_duplicates('sku').set_index('sku')
            ordem = {'S': 0, 'M': 1, 'L': 2, 'XL': 3}
            for sku, b in sorted(base.iterrows(), key=lambda x: (x[1]['clube'], x[1]['equipamento'], str(x[1]['jogador']),
                                                                  ordem.get(x[1]['tamanho'], 9))):
                linhas.append({'artigo': f"{b['clube']}, {b['equipamento']}, {b['jogador'] if pd.notna(b['jogador']) else 'neutra'}",
                               'tamanho': b['tamanho'], 'aqui': int(aqui.get(sku, 0) or 0),
                               'outras': outras.get(sku, '—'), 'armazem': int(arm.get(sku, 0) or 0)})
        st.html(ui.tabela_disponibilidade(linhas))
        st.caption(f'Consulta em {dt * 1000:.0f} ms. Não inclui as entradas de mercadoria do próprio dia.')
    with dir_, st.container(key='cartao-estampagem', height='stretch'):
        st.subheader('Material de estampagem', anchor=False)
        mat = consulta(P, """SELECT sku, stock_atual AS aqui, stock_armazem AS armazem, ponto_encomenda AS ponto
                             FROM gold.vw_mart_loja_estampagem WHERE loja = %s ORDER BY 1""", (nome,))
        st.html(ui.material_estampagem([{k: (int(v) if k != 'sku' else v) for k, v in r.items()} for r in mat.to_dict('records')]))


# ---------------------------------------------------------------- login e navegação
auth = stauth.Authenticate(CONF['credentials'], 'camisa10', CONF['cookie_key'], 1)
auth.login(location='main', fields={'Form name': 'Camisa10 · Entrar', 'Username': 'Utilizador',
                                    'Password': 'Palavra-passe', 'Login': 'Entrar'})
if st.session_state.get('authentication_status'):
    utilizador = st.session_state['username']
    perfil = CONF['credentials']['usernames'][utilizador]['perfil']
    with st.container(horizontal=True, vertical_alignment='center', key='topo'):
        st.html(ui.marca(), width='content')
        st.space('stretch')
        st.html(ui.pessoa(st.session_state['name'], CONF['perfis'][perfil]['descricao']), width='content')
        auth.logout('Sair', 'main')
    st.session_state['tempos'] = []
    t0 = time.perf_counter()
    if perfil == 'inventario':
        painel_inventario()
    elif perfil == 'marketing':
        painel_marketing()
    elif perfil == 'executivo':
        painel_executivo()
    else:
        painel_loja(CONF['credentials']['usernames'][utilizador].get('loja_id', 1))
    with st.container(key='rodape'):
        st.caption(f'Painel carregado em {time.perf_counter() - t0:.2f} s ({len(st.session_state["tempos"])} consultas)')
elif st.session_state.get('authentication_status') is False:
    st.error('Utilizador ou palavra-passe incorretos.')
