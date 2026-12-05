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

import altair as alt
import pandas as pd
import psycopg2
import streamlit as st
import streamlit_authenticator as stauth
import yaml

from comum import config

st.set_page_config(page_title='Camisa10', page_icon='⚽', layout='wide')
# eixos de datas em português (o Vega-Lite usa os nomes dos meses em inglês)
EIXO_MES = alt.Axis(tickCount="month",labelExpr="['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'][month(datum.value)]"
                              " + (month(datum.value) == 0 ? ' ' + year(datum.value) : '')")
AZUL, CINZA, VERMELHO, VERDE, LARANJA = '#2F5D8C', '#9DB7D5', '#C0392B', '#3E8E5B', '#E08E0B'

with open(os.path.join(os.path.dirname(__file__), 'utilizadores.yaml'), encoding='utf-8') as f:
    CONF = yaml.safe_load(f)


@st.cache_resource
def ligacao(perfil):
    p = CONF['perfis'][perfil]
    return psycopg2.connect(config.dsn_dw(p['utilizador_bd'], p['palavra_passe_bd']))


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


def tabela_alertas(df):
    if df.empty:
        st.info('Sem alertas ativos.')
        return
    nomes = {'risco_rutura': 'Rutura', 'risco_deadstock': 'Deadstock', 'reposicao_estampagem': 'Estampagem',
             'oportunidade': 'Oportunidade', 'interesse_negativo': 'Interesse negativo',
             'situacao_extraordinaria': 'Situação extraordinária'}
    for col in ('Tipo', 'tipo'):
        if col in df:
            df[col] = df[col].map(lambda t: nomes.get(t, t))
    st.dataframe(df, hide_index=True, width='stretch')


# ---------------------------------------------------------------- inventário e compras
def painel_inventario():
    P = 'inventario'
    st.title('Inventário e Compras')
    clubes = consulta(P, "SELECT DISTINCT clube FROM gold.vw_mart_inventario_previsoes ORDER BY 1")['clube'].tolist()
    c1, c2, c3, c4 = st.columns(4)
    clube = c1.selectbox('Clube', clubes)
    modalidade = c2.selectbox('Modalidade', ['neutra', 'pre-estampada'])
    locais = consulta(P, "SELECT DISTINCT local FROM gold.vw_mart_inventario WHERE canal <> 'online' AND data = gold.data_ref() ORDER BY 1")['local'].tolist()
    local = c3.selectbox('Local', ['Todos'] + locais)
    tamanho = c4.selectbox('Tamanho', ['Todos', 'S', 'M', 'L', 'XL'])

    esq, dir_ = st.columns(2)
    with esq:
        st.subheader('Previsão semanal')
        hist = consulta(P, """SELECT semana_inicio, unidades FROM gold.vw_mart_inventario_vendas_semanais
                              WHERE clube = %s AND modalidade = %s AND semana_inicio >= current_date - 7 * 30
                                AND semana_inicio < date_trunc('week', current_date) ORDER BY 1""", (clube, modalidade))
        prev = consulta(P, """SELECT semana_inicio, quantidade_prevista, ic_inferior, ic_superior, modelo
                              FROM gold.vw_mart_inventario_previsoes WHERE clube = %s AND modalidade = %s
                              AND data_previsao = (SELECT max(data_previsao) FROM gold.vw_mart_inventario_previsoes)
                              ORDER BY 1""", (clube, modalidade))
        aval = consulta(P, """SELECT modelo, avg(wape) AS wape FROM gold.vw_mart_inventario_modelos WHERE clube = %s
                              AND modalidade = %s AND data_avaliacao = (SELECT max(data_avaliacao) FROM gold.vw_mart_inventario_modelos)
                              GROUP BY 1""", (clube, modalidade))
        base = alt.Chart(hist).mark_line(color='#1A1A1A').encode(
            x=alt.X('semana_inicio:T', title=None, axis=EIXO_MES), y=alt.Y('unidades:Q', title='Camisolas por semana'))
        if not prev.empty:
            banda = alt.Chart(prev).mark_area(opacity=0.25, color=CINZA).encode(x='semana_inicio:T', y='ic_inferior:Q', y2='ic_superior:Q')
            linha = alt.Chart(prev).mark_line(color=AZUL, strokeDash=[6, 4], point=True).encode(
                x='semana_inicio:T', y='quantidade_prevista:Q')
            st.altair_chart(base + banda + linha, width='stretch')
            mod = prev['modelo'].iloc[0]
            w = aval.set_index('modelo')['wape'] if not aval.empty else {}
            st.caption(f'Linha contínua: vendas reais · linha tracejada: previsão · área: intervalo de confiança a 95%. '
                       f'Modelo escolhido: **{mod}** (WAPE {float(w.get(mod, 0)):.0%}; referência sazonal '
                       f'{float(w.get("referencia", 0)):.0%}).')
        else:
            st.altair_chart(base, width='stretch')
    with dir_:
        st.subheader('Alertas ativos')
        al = consulta(P, """SELECT tipo AS "Tipo", sku AS "Artigo", coalesce(detalhe->>'local', local) AS "Local",
                                   CASE WHEN tipo = 'risco_rutura' THEN CASE WHEN (detalhe->>'stock')::int = 0 THEN 'Esgotado'
                                        ELSE round(valor) || ' dias' END END AS "Cobertura",
                                   acao AS "Ação", to_char(aberto_em, 'DD/MM HH24:MI') AS "Desde"
                            FROM gold.vw_mart_inventario_alertas WHERE estado = 'aberto' AND (clube = %s OR clube = 'Não aplicável')
                            ORDER BY tipo, aberto_em DESC""", (clube,))
        tabela_alertas(al)

    esq, dir_ = st.columns(2)
    with esq:
        st.subheader('Recomendações de compra (2 a 4 semanas)')
        rec = consulta(P, """SELECT sku AS "Artigo", prevista AS "Previsto", stock_rede AS "Stock", recomendado AS "Recomendado",
                                    lotes AS "Lotes", bloqueado FROM gold.vw_mart_inventario_recomendacoes
                             WHERE clube = %s AND modalidade = %s ORDER BY recomendado DESC, sku""", (clube, modalidade))
        if not rec.empty and rec['bloqueado'].any():
            st.warning('A partir de 1 de abril, as recomendações de camisolas da época corrente ficam bloqueadas (RF23).')
        st.dataframe(rec.drop(columns='bloqueado'), hide_index=True, width='stretch')
        # RF28: exportação das necessidades para o fornecedor
        todas = consulta(P, """SELECT sku, clube, modalidade, recomendado AS quantidade, lotes FROM gold.vw_mart_inventario_recomendacoes
                               WHERE recomendado > 0 ORDER BY clube, sku""")
        e1, e2 = st.columns(2)
        e1.download_button('Exportar necessidades (CSV)', todas.to_csv(index=False).encode('utf-8'),
                           'necessidades_camisa10.csv', 'text/csv')
        e2.download_button('Exportar necessidades (JSON)', todas.to_json(orient='records', force_ascii=False).encode('utf-8'),
                           'necessidades_camisa10.json', 'application/json')
    with dir_:
        st.subheader('Stock por local')
        artigos = consulta(P, """SELECT DISTINCT sku FROM gold.vw_mart_inventario WHERE clube = %s AND modalidade = %s
                                 AND tipo = 'camisola' AND epoca = (SELECT epoca FROM gold.vw_mart_inventario WHERE data = gold.data_ref() LIMIT 1)
                                 AND (%s = 'Todos' OR tamanho = %s) ORDER BY 1""", (clube, modalidade, tamanho, tamanho))
        sku = st.selectbox('Artigo', ['Todos'] + artigos['sku'].tolist())
        if sku == 'Todos':
            df = consulta(P, """SELECT local AS "Local", sum(stock_disponivel) AS "Unidades",
                                       count(*) FILTER (WHERE stock_disponivel = 0) || ' de ' || count(*) AS "Esgotados agora"
                                FROM gold.vw_mart_inventario WHERE clube = %s AND modalidade = %s AND tipo = 'camisola'
                                AND data = gold.data_ref()
                                AND epoca = (SELECT epoca FROM gold.vw_mart_inventario WHERE data = gold.data_ref() LIMIT 1)
                                AND (%s = 'Todos' OR tamanho = %s) AND (%s = 'Todos' OR local = %s)
                                GROUP BY 1 ORDER BY 1""", (clube, modalidade, tamanho, tamanho, local, local))
        else:
            df = consulta(P, """SELECT local AS "Local", max(stock_disponivel) FILTER (WHERE data = gold.data_ref()) AS "Unidades",
                                       CASE WHEN max(stock_disponivel) FILTER (WHERE data = gold.data_ref()) = 0
                                            THEN 'Sim' ELSE 'Não' END AS "Esgotado agora",
                                       sum(horas_sem_stock) FILTER (WHERE data > gold.data_ref() - 7) AS "Horas sem stock (7 dias)"
                                FROM gold.vw_mart_inventario WHERE sku = %s AND data > gold.data_ref() - 7 GROUP BY 1 ORDER BY 1""", (sku,))
        if not df.empty:
            graf = alt.Chart(df).mark_bar(color=AZUL).encode(x=alt.X('Unidades:Q'), y=alt.Y('Local:N', sort=None, title=None))
            st.altair_chart(graf, width='stretch')
        st.dataframe(df, hide_index=True, width='stretch')


# ---------------------------------------------------------------- marketing
def painel_marketing():
    P = 'marketing'
    st.title('Marketing e Tendências')
    c1, c2 = st.columns(2)
    horas = c1.radio('Período', [24, 48], horizontal=True, format_func=lambda h: f'últimas {h} h')
    nivel = c2.radio('Nível', ['Clubes', 'Jogadores'], horizontal=True)
    esq, dir_ = st.columns(2)
    with esq:
        st.subheader(f'Maior aceleração (últimas {horas} h)')
        rank = consulta(P, f"""
            WITH ref AS (SELECT max(data_hora) AS fim FROM gold.vw_mart_marketing WHERE indice_google_trends IS NOT NULL),
            x AS (SELECT {'clube' if nivel == 'Clubes' else "jogador || ' (' || clube || ')'"} AS nome,
                         data_hora >= (SELECT fim FROM ref) - interval '{horas - 1} hours' AS atual,
                         pesquisas, visualizacoes + adicoes_carrinho AS navegacao, mencoes_positivas
                  FROM gold.vw_mart_marketing WHERE data_hora > (SELECT fim FROM ref) - interval '{horas} hours' - interval '7 days'
                  AND data_hora <= (SELECT fim FROM ref) {'' if nivel == 'Clubes' else 'AND jogador IS NOT NULL'}),
            a AS (SELECT nome, sum(pesquisas) FILTER (WHERE atual) p1, sum(pesquisas) FILTER (WHERE NOT atual) / 7.0 p0,
                         sum(navegacao) FILTER (WHERE atual) n1, sum(navegacao) FILTER (WHERE NOT atual) / 7.0 n0,
                         sum(mencoes_positivas) FILTER (WHERE atual) m1, sum(mencoes_positivas) FILTER (WHERE NOT atual) / 7.0 m0
                  FROM x GROUP BY 1)
            SELECT nome AS "Clube ou jogador",
                   round(100 * (0.5 * (p1 / greatest(p0, 1) - 1) + 0.3 * (n1 / greatest(n0, 1) - 1) + 0.2 * (m1 / greatest(m0, 1) - 1))) AS "Índice (%)",
                   CASE greatest(0.5 * (p1 / greatest(p0, 1) - 1), 0.3 * (n1 / greatest(n0, 1) - 1), 0.2 * (m1 / greatest(m0, 1) - 1))
                        WHEN 0.5 * (p1 / greatest(p0, 1) - 1) THEN 'Pesquisas' WHEN 0.3 * (n1 / greatest(n0, 1) - 1) THEN 'Visualizações'
                        ELSE 'Menções' END AS "Sinal principal"
            FROM a ORDER BY 2 DESC NULLS LAST LIMIT 8""")
        al = consulta(P, """SELECT coalesce(jogador || ' (' || clube || ')', clube) AS nome, tipo FROM gold.vw_mart_marketing_alertas
                            WHERE estado = 'aberto' AND tipo IN ('oportunidade', 'interesse_negativo')""")
        rank['Alerta'] = rank['Clube ou jogador'].map(dict(zip(al['nome'], al['tipo']))).fillna('—')
        st.dataframe(rank, hide_index=True, width='stretch')
        st.caption('Índice = 50% pesquisas + 30% visualizações e carrinho + 20% menções positivas, face à média dos 7 dias '
                   'anteriores. Os alertas usam a mesma hora dos 7 dias anteriores e um mínimo de 20 eventos na hora.')
    with dir_:
        st.subheader('Sentimento das menções e opiniões (7 dias)')
        sent = consulta(P, f"""SELECT {'clube' if nivel == 'Clubes' else 'jogador'} AS nome,
                                      sum(mencoes_positivas + opinioes_positivas) AS positivo,
                                      sum(mencoes_neutras + opinioes_neutras) AS neutro,
                                      sum(mencoes_negativas + opinioes_negativas) AS negativo
                               FROM gold.vw_mart_marketing WHERE data_hora > (SELECT max(data_hora) FROM gold.vw_mart_marketing) - interval '7 days'
                               {'' if nivel == 'Clubes' else 'AND jogador IS NOT NULL'} GROUP BY 1""")
        longo = sent.melt('nome', var_name='sentimento', value_name='n')
        graf = alt.Chart(longo).mark_bar().encode(
            y=alt.Y('nome:N', title=None), x=alt.X('n:Q', stack='normalize', title='Proporção', axis=alt.Axis(format='%')),
            color=alt.Color('sentimento:N', scale=alt.Scale(domain=['positivo', 'neutro', 'negativo'],
                                                            range=[VERDE, '#B8C0CC', VERMELHO])))
        st.altair_chart(graf, width='stretch')

    esq, dir_ = st.columns(2)
    clubes = consulta(P, "SELECT DISTINCT clube FROM gold.vw_mart_marketing WHERE clube NOT IN ('Desconhecido', 'Não aplicável') ORDER BY 1")['clube'].tolist()
    with esq:
        st.subheader('Google Trends e pesquisas no site')
        clube = st.selectbox('Clube', clubes)
        gt = consulta(P, """SELECT data AS dia, avg(indice_google_trends) FILTER (WHERE jogador IS NULL) AS "Google Trends",
                                   sum(pesquisas) AS "Pesquisas no site"
                            FROM gold.vw_mart_marketing WHERE clube = %s GROUP BY 1 ORDER BY 1""", (clube,))
        longo = gt.melt('dia', var_name='sinal', value_name='valor')
        longo['valor'] = longo.groupby('sinal')['valor'].transform(lambda v: 100 * v / max(v.max(), 1))
        st.altair_chart(alt.Chart(longo).mark_line().encode(
            x=alt.X('dia:T', title=None, axis=alt.Axis(format='%d/%m')), y=alt.Y('valor:Q', title='Índice (máximo = 100)'),
            color=alt.Color('sinal:N', scale=alt.Scale(range=[LARANJA, AZUL]))), width='stretch')
        ant = consulta(P, """SELECT sinal AS "Sinal", coalesce(antecedencia_dias || CASE WHEN antecedencia_dias = 1 THEN ' dia' ELSE ' dias' END, 'sem antecedência significativa') AS "Antecedência (RF16)",
                                    correlacao AS "Correlação" FROM gold.vw_mart_marketing_antecedencia WHERE clube = %s""", (clube,))
        st.dataframe(ant, hide_index=True, width='stretch')
    with dir_:
        st.subheader('Funil de conversão (últimos 7 dias)')
        fun = consulta(P, """SELECT sum(visualizacoes) AS v, sum(adicoes_carrinho) AS a, sum(abandonos_carrinho) AS b
                             FROM gold.vw_mart_marketing WHERE clube = %s
                             AND data_hora > (SELECT max(data_hora) FROM gold.vw_mart_marketing) - interval '7 days'""", (clube,))
        v, a, b = [int(x or 0) for x in fun.iloc[0]]
        df = pd.DataFrame({'Etapa': ['Visualizações', 'Adições ao carrinho', 'Abandonos'], 'Eventos': [v, a, b],
                           'Taxa': ['', f'{a / max(v, 1):.0%} das visualizações', f'{b / max(a, 1):.0%} das adições']})
        st.altair_chart(alt.Chart(df).mark_bar(color=AZUL).encode(x='Eventos:Q', y=alt.Y('Etapa:N', sort=None, title=None)),
                        width='stretch')
        st.dataframe(df, hide_index=True, width='stretch')


# ---------------------------------------------------------------- executivo
def painel_executivo():
    P = 'executivo'
    st.title('Painel Executivo (semanal)')
    ex = consulta(P, "SELECT * FROM gold.vw_mart_executivo")
    semanas = sorted(ex['semana_inicio'].unique())
    ultima = semanas[-2] if len(semanas) > 1 else semanas[-1]      # última semana completa
    sem = ex[ex['semana_inicio'] == ultima]
    hom = ex[ex['semana_inicio'] == ultima - pd.Timedelta(days=364)]
    vn, vn0 = sem['volume_negocios'].sum(), hom['volume_negocios'].sum()
    margem = sem['margem'].sum() / max(sem['volume_negocios'].sum(), 1)
    rut = float(sem['taxa_rutura'].dropna().iloc[0]) if sem['taxa_rutura'].notna().any() else 0
    mod = consulta(P, "SELECT modelo, escolhido, avg(wape) AS wape FROM gold.vw_mart_executivo_modelos GROUP BY 1, 2")
    w_esc = mod[mod['escolhido']]['wape'].mean()
    w_ref = mod[mod['modelo'] == 'referencia']['wape'].mean()
    k = st.columns(4)
    k[0].metric('Volume de negócios', f'{vn:,.0f} €'.replace(',', ' '), f'{(vn / vn0 - 1):+.0%} face à semana homóloga' if vn0 else None)
    k[1].metric('Margem bruta', f'{margem:.1%}')
    k[2].metric('Taxa de rutura', f'{rut:.1%}', help='Percentagem das horas em que os artigos estiveram esgotados nas lojas físicas')
    k[3].metric('WAPE das previsões', f'{w_esc:.0%}', f'referência sazonal: {w_ref:.0%}', delta_color='off')
    st.caption(f'Semana de {pd.Timestamp(ultima):%d/%m/%Y}.')
    esq, dir_ = st.columns(2)
    with esq:
        st.subheader('Volume de negócios por canal e país (última semana)')
        g = sem.groupby(['pais', 'canal'], as_index=False)['volume_negocios'].sum()
        g['canal'] = g['canal'].map({'online': 'online', 'fisica': 'lojas físicas'}).fillna(g['canal'])
        st.altair_chart(alt.Chart(g).mark_bar().encode(
            y=alt.Y('pais:N', sort='-x', title=None), x=alt.X('volume_negocios:Q', title='€'),
            color=alt.Color('canal:N', scale=alt.Scale(domain=['online', 'lojas físicas'], range=[AZUL, CINZA]))),
            width='stretch')
    with dir_:
        st.subheader('Progresso das metas do projeto')
        epocas = ex.groupby('epoca')['taxa_rutura'].mean()
        if len(epocas) >= 2:
            atual, ant = epocas.iloc[-1], epocas.iloc[-2]
            st.write(f'**Taxa de rutura face à época anterior:** {atual:.1%} contra {ant:.1%} ({(atual / ant - 1):+.0%})')
        dead = consulta(P, "SELECT * FROM gold.vw_mart_executivo_deadstock ORDER BY epoca")
        if len(dead) >= 2:
            st.write(f'**Camisolas por vender no fecho da época:** {int(dead["por_vender"].iloc[-1])} em '
                     f'{dead["epoca"].iloc[-1]}, contra {int(dead["por_vender"].iloc[-2])} em {dead["epoca"].iloc[-2]} (meta: −35%)')
        st.write(f'**WAPE das previsões:** {w_esc:.0%} contra {w_ref:.0%} do modelo de referência '
                 f'({"cumprido" if w_esc < w_ref else "não cumprido"})')
        st.caption('O retorno do investimento em publicidade (meta: +20%) é acompanhado nas plataformas de anúncios.')
        tr = ex.groupby('semana_inicio', as_index=False)['taxa_rutura'].mean().tail(52)
        st.altair_chart(alt.Chart(tr, title='Taxa de rutura semanal (últimas 52 semanas)').mark_line(color=AZUL).encode(
            x=alt.X('semana_inicio:T', title=None, axis=EIXO_MES),
            y=alt.Y('taxa_rutura:Q', title=None, axis=alt.Axis(format='%'))).properties(height=200), width='stretch')


# ---------------------------------------------------------------- loja
def painel_loja(loja_id):
    P = 'loja'
    nome = consulta(P, "SELECT DISTINCT local FROM gold.vw_mart_loja WHERE loja_id = %s", (loja_id,))['local'].iloc[0]
    st.title(nome)
    termo = st.text_input('Pesquisar por clube, jogador ou SKU', 'Machado')
    t0 = time.perf_counter()
    df = consulta(P, """SELECT clube, equipamento, modalidade, jogador, sku, tamanho, loja_id, local, canal, stock
                        FROM gold.vw_mart_loja WHERE tipo = 'camisola' AND epoca = (SELECT max(epoca) FROM gold.vw_mart_loja)
                        AND (clube ILIKE %(t)s OR jogador ILIKE %(t)s OR sku ILIKE %(t)s)""", {'t': f'%{termo}%'})
    dt = time.perf_counter() - t0
    if df.empty:
        st.info('Nenhuma camisola encontrada.')
    else:
        aqui = df[df['loja_id'] == loja_id].set_index('sku')['stock']
        arm = df[df['canal'] == 'armazem'].set_index('sku')['stock']
        outras = df[(df['loja_id'] != loja_id) & (df['canal'] == 'fisica') & (df['stock'] > 0)]
        outras = outras.assign(t=outras['local'].str.replace('Loja de ', '').str.replace('Loja do ', '') + ' ' + outras['stock'].astype(str))
        outras = outras.groupby('sku')['t'].apply(lambda s: ' · '.join(s.head(2)) + (f' · +{len(s) - 2} lojas' if len(s) > 2 else ''))
        base = df.drop_duplicates('sku').set_index('sku')
        res = pd.DataFrame({'Artigo': base['clube'] + ' · ' + base['equipamento'] + ' · ' +
                                      base['jogador'].fillna('neutra'),
                            'Tamanho': base['tamanho'], 'Esta loja': aqui, 'Outras lojas': outras, 'Armazém': arm})
        res = res.fillna({'Outras lojas': '—', 'Esta loja': 0, 'Armazém': 0}).astype({'Esta loja': int, 'Armazém': int}).sort_values(['Artigo', 'Tamanho'])
        st.dataframe(res, hide_index=True, width='stretch')
    st.caption(f'Consulta em {dt * 1000:.0f} ms. Stock do fim do dia anterior menos as vendas de hoje; não inclui as entradas '
               'de mercadoria do próprio dia.')
    st.subheader('Material de estampagem')
    mat = consulta(P, """SELECT sku AS "Material", stock_atual AS "Esta loja", stock_armazem AS "Armazém",
                                ponto_encomenda AS "Ponto de encomenda",
                                CASE WHEN stock_atual < ponto_encomenda THEN 'Abaixo do ponto' ELSE 'OK' END AS "Estado"
                         FROM gold.vw_mart_loja_estampagem WHERE loja = %s ORDER BY 1""", (nome,))
    st.dataframe(mat, hide_index=True, width='stretch')


# ---------------------------------------------------------------- login e navegação
auth = stauth.Authenticate(CONF['credentials'], 'camisa10', CONF['cookie_key'], 1)
auth.login(location='main', fields={'Form name': 'Camisa10 · Entrar', 'Username': 'Utilizador',
                                    'Password': 'Palavra-passe', 'Login': 'Entrar'})
if st.session_state.get('authentication_status'):
    utilizador = st.session_state['username']
    perfil = CONF['credentials']['usernames'][utilizador]['perfil']
    with st.sidebar:
        st.write(f"**{st.session_state['name']}**")
        st.caption(CONF['perfis'][perfil]['descricao'])
        auth.logout('Sair', 'sidebar')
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
    with st.sidebar:
        st.caption(f'Painel carregado em {time.perf_counter() - t0:.2f} s ({len(st.session_state["tempos"])} consultas)')
elif st.session_state.get('authentication_status') is False:
    st.error('Utilizador ou palavra-passe incorretos.')
