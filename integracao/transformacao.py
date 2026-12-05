"""Transformação: da camada Bronze para a camada Silver (ponto 6.3 do relatório).

Cada fonte é processada a partir da marca de água (o último id da Bronze já transformado).
Os registos válidos são corrigidos e gravados com INSERT ... ON CONFLICT (um registo repetido
é ignorado); os que não têm correção possível vão para silver.quarentena (RF08).
"""
from datetime import datetime, timedelta, timezone

from psycopg2.extras import execute_values

from comum import config
from comum.catalogo import CLUBES, GRAFIAS_TAMANHO, JOGADORES, TAMANHOS, grafias_clube, grafias_jogador
from integracao.db import Execucao, marca_agua


def _norm(s):
    return ' '.join(s.lower().replace('#', '').split())


def referencia_inicial(con):
    """Tabelas de correspondência (RF09) e termos do Google Trends."""
    cur = con.cursor()
    mc = {}
    for c in CLUBES:
        for g in grafias_clube(c[2]):
            mc[_norm(g)] = c[0]
    # apelidos ambíguos (iguais a um nome de outro jogador ou partilhados) e muito curtos ficam de fora
    tokens = {}
    for j in JOGADORES:
        for t in j[1].lower().split():
            tokens.setdefault(t, set()).add(j[0])
    mj = {}
    contagem = {}
    for j in JOGADORES:
        for g in grafias_jogador(j[1]):
            contagem.setdefault(_norm(g), set()).add(j[0])
    for j in JOGADORES:
        for g in grafias_jogador(j[1]):
            n = _norm(g)
            if len(contagem[n]) > 1:
                continue
            if ' ' not in n and n in tokens and (len(tokens[n]) > 1 or len(n) <= 4 or n in mc):
                continue
            mj[n] = j[0]
    cur.execute("TRUNCATE silver.map_clubes, silver.map_jogadores, silver.map_tamanhos, silver.map_termos_trends")
    execute_values(cur, "INSERT INTO silver.map_clubes VALUES %s", list(mc.items()))
    execute_values(cur, "INSERT INTO silver.map_jogadores VALUES %s", list(mj.items()))
    tam = {**{t.lower(): t for t in TAMANHOS}, **{k.lower(): v for k, v in GRAFIAS_TAMANHO.items()}}
    execute_values(cur, "INSERT INTO silver.map_tamanhos VALUES %s", list(tam.items()))
    execute_values(cur, "INSERT INTO silver.map_termos_trends VALUES %s",
                   [(c[5], c[0], None) for c in CLUBES] + [(j[5], None, j[0]) for j in JOGADORES])
    con.commit()


def _janela(ex, fonte, tabela):
    ini = int(marca_agua(ex.cur, f'transformacao:{fonte}'))
    ex.cur.execute(f"SELECT coalesce(max(id), %s) FROM bronze.{tabela}", (ini,))
    fim = ex.cur.fetchone()[0]
    ex.marca = str(fim)
    return ini, fim


def referencia(con):
    """Produtos, jogadores, clubes e lojas: a versão mais recente de cada registo alterado."""
    with Execucao(con, 'transformacao:referencia') as ex:
        a, b = _janela(ex, 'referencia', 'produtos_cdc')
        c = ex.cur
        base = f"FROM bronze.produtos_cdc WHERE id > {a} AND id <= {b}"
        c.execute(f"SELECT count(*) {base}")
        ex.lidos = c.fetchone()[0]
        c.execute(f"""INSERT INTO silver.clubes
            SELECT DISTINCT ON ((registo->>'clube_id')::int) (registo->>'clube_id')::int, registo->>'nome',
                   registo->>'liga', registo->>'pais', {ex.id}
            {base} AND tabela = 'clube' AND operacao <> 'D' ORDER BY (registo->>'clube_id')::int, id DESC
            ON CONFLICT (clube_id) DO UPDATE SET nome = EXCLUDED.nome, liga = EXCLUDED.liga, pais = EXCLUDED.pais,
            execucao_id = EXCLUDED.execucao_id""")
        c.execute(f"""INSERT INTO silver.lojas
            SELECT DISTINCT ON ((registo->>'loja_id')::int) (registo->>'loja_id')::int, registo->>'nome',
                   registo->>'canal', registo->>'cidade', registo->>'pais', {ex.id}
            {base} AND tabela = 'loja' AND operacao <> 'D' ORDER BY (registo->>'loja_id')::int, id DESC
            ON CONFLICT (loja_id) DO UPDATE SET nome = EXCLUDED.nome, canal = EXCLUDED.canal,
            cidade = EXCLUDED.cidade, pais = EXCLUDED.pais, execucao_id = EXCLUDED.execucao_id""")
        c.execute(f"""INSERT INTO silver.jogadores
            SELECT DISTINCT ON (registo->>'jogador_id') registo->>'jogador_id', registo->>'nome',
                   (registo->>'numero')::smallint, registo->>'posicao', (registo->>'clube_id')::int, {ex.id}
            {base} AND tabela = 'jogador' AND operacao <> 'D' ORDER BY registo->>'jogador_id', id DESC
            ON CONFLICT (jogador_id) DO UPDATE SET nome = EXCLUDED.nome, numero = EXCLUDED.numero,
            posicao = EXCLUDED.posicao, clube_id = EXCLUDED.clube_id, execucao_id = EXCLUDED.execucao_id""")
        c.execute(f"""INSERT INTO silver.produtos
            SELECT DISTINCT ON (registo->>'sku') registo->>'sku', (registo->>'clube_id')::int,
                   registo->>'jogador_id', registo->>'equipamento', registo->>'modalidade',
                   coalesce(t.tamanho, registo->>'tamanho'), registo->>'tipo', registo->>'epoca',
                   (registo->>'custo')::numeric, (registo->>'preco')::numeric, {ex.id}
            {base.replace('FROM bronze.produtos_cdc', 'FROM bronze.produtos_cdc b LEFT JOIN silver.map_tamanhos t ON t.grafia = lower(b.registo->>' + "'tamanho')")}
              AND tabela = 'produto' AND operacao <> 'D' ORDER BY registo->>'sku', id DESC
            ON CONFLICT (sku) DO UPDATE SET clube_id = EXCLUDED.clube_id, jogador_id = EXCLUDED.jogador_id,
            equipamento = EXCLUDED.equipamento, modalidade = EXCLUDED.modalidade, tamanho = EXCLUDED.tamanho,
            tipo = EXCLUDED.tipo, epoca = EXCLUDED.epoca, custo = EXCLUDED.custo, preco = EXCLUDED.preco,
            execucao_id = EXCLUDED.execucao_id""")


def catalogo(con):
    """Catálogo do fornecedor: normaliza os tamanhos e confirma os artigos (RF07)."""
    with Execucao(con, 'transformacao:catalogo') as ex:
        c = ex.cur
        c.execute("SELECT count(*), count(*) FILTER (WHERE length(payload->>'tamanho') > 2) FROM bronze.catalogo_oficial")
        ex.lidos, ex.corrigidos = c.fetchone()
        c.execute(f"""INSERT INTO silver.quarentena (fonte, registo, motivo, execucao_id)
            SELECT 'catalogo', b.payload, 'tamanho desconhecido', {ex.id} FROM bronze.catalogo_oficial b
            LEFT JOIN silver.map_tamanhos t ON t.grafia = lower(b.payload->>'tamanho') WHERE t.grafia IS NULL""")
        ex.rejeitados = c.rowcount
        c.execute("""UPDATE silver.produtos p SET tamanho = t.tamanho FROM bronze.catalogo_oficial b
                     JOIN silver.map_tamanhos t ON t.grafia = lower(b.payload->>'tamanho')
                     WHERE p.sku = b.payload->>'sku' AND p.tamanho IS DISTINCT FROM t.tamanho""")


def vendas(con):
    """Encomendas e linhas: validação, preço em falta, conversão para euros e quarentena."""
    with Execucao(con, 'transformacao:vendas') as ex:
        a, b = _janela(ex, 'vendas', 'vendas_cdc')
        c = ex.cur
        c.execute(f"""CREATE TEMP TABLE t_linhas ON COMMIT DROP AS
            SELECT DISTINCT ON (l.registo->>'encomenda_id', l.registo->>'linha') l.id, l.operacao, l.registo AS lin
            FROM bronze.vendas_cdc l WHERE l.id > {a} AND l.id <= {b} AND l.tabela = 'linha_encomenda'
            ORDER BY l.registo->>'encomenda_id', l.registo->>'linha', l.id DESC""")
        c.execute("""CREATE TEMP TABLE t_enc ON COMMIT DROP AS
            SELECT DISTINCT ON (e.registo->>'encomenda_id') e.registo->>'encomenda_id' AS eid, e.registo AS enc
            FROM bronze.vendas_cdc e
            WHERE e.tabela = 'encomenda' AND e.registo->>'encomenda_id' IN (SELECT lin->>'encomenda_id' FROM t_linhas)
            ORDER BY e.registo->>'encomenda_id', e.id DESC""")
        c.execute("SELECT count(*) FROM t_linhas")
        ex.lidos = c.fetchone()[0]
        # eliminações capturadas (RF02)
        c.execute("""DELETE FROM silver.vendas v USING t_linhas t WHERE t.operacao = 'D'
                     AND v.encomenda_id = (t.lin->>'encomenda_id')::bigint AND v.linha = (t.lin->>'linha')::smallint""")
        c.execute("""CREATE TEMP TABLE t_val ON COMMIT DROP AS
            SELECT t.lin, e.enc, p.sku AS sku_ok, p.preco AS preco_cat,
                   CASE WHEN e.enc IS NULL THEN 'encomenda em falta'
                        WHEN (e.enc->>'data_hora') IS NULL THEN 'data em falta'
                        WHEN p.sku IS NULL THEN 'SKU inexistente'
                        WHEN coalesce((t.lin->>'quantidade')::int, 0) <= 0 THEN 'quantidade inválida' END AS motivo
            FROM t_linhas t LEFT JOIN t_enc e ON e.eid = t.lin->>'encomenda_id'
            LEFT JOIN silver.produtos p ON p.sku = t.lin->>'sku' WHERE t.operacao <> 'D'""")
        c.execute(f"""INSERT INTO silver.quarentena (fonte, registo, motivo, execucao_id)
                      SELECT 'vendas', lin || jsonb_build_object('encomenda', enc), motivo, {ex.id}
                      FROM t_val WHERE motivo IS NOT NULL""")
        ex.rejeitados = c.rowcount
        c.execute("SELECT count(*) FROM t_val WHERE motivo IS NULL AND (lin->>'preco_unitario') IS NULL")
        ex.corrigidos = c.fetchone()[0]
        c.execute(f"""INSERT INTO silver.vendas
            SELECT (lin->>'encomenda_id')::bigint, (lin->>'linha')::smallint, (enc->>'data_hora')::timestamptz,
                   enc->>'canal', sku_ok, (enc->>'loja_id')::int, enc->>'cidade_entrega', enc->>'pais_entrega',
                   (lin->>'quantidade')::int,
                   -- preço em falta: preço do catálogo, já em euros; caso contrário, converte com a taxa da encomenda
                   CASE WHEN lin->>'preco_unitario' IS NULL THEN preco_cat
                        ELSE (lin->>'preco_unitario')::numeric * coalesce((enc->>'taxa_cambio')::numeric, 1) END
                     * (lin->>'quantidade')::int,
                   coalesce((lin->>'desconto')::numeric, 0) * coalesce((enc->>'taxa_cambio')::numeric, 1),
                   lin->>'jogador_estampado_id',
                   (lin->>'jogador_estampado_id') IS NOT NULL OR (lin->>'texto_estampagem') IS NOT NULL,
                   enc->>'cliente_id', {ex.id}
            FROM t_val WHERE motivo IS NULL
            ON CONFLICT (encomenda_id, linha) DO UPDATE SET data_hora = EXCLUDED.data_hora, sku = EXCLUDED.sku,
              quantidade = EXCLUDED.quantidade, valor_bruto = EXCLUDED.valor_bruto, desconto = EXCLUDED.desconto,
              execucao_id = EXCLUDED.execucao_id""")


def inventario(con):
    """Histórico de stock (intervalos de validade) e ajustes de inventário (RF11)."""
    with Execucao(con, 'transformacao:inventario') as ex:
        a, b = _janela(ex, 'inventario', 'inventario_cdc')
        c = ex.cur
        c.execute(f"""CREATE TEMP TABLE t_mov ON COMMIT DROP AS
            SELECT DISTINCT ON (sku, loja_id, desde) * FROM (
              SELECT id, registo->>'sku' AS sku, (registo->>'loja_id')::int AS loja_id,
                     data_alteracao AS desde, CASE WHEN operacao = 'D' THEN 0 ELSE (registo->>'quantidade')::int END AS q
              FROM bronze.inventario_cdc WHERE id > {a} AND id <= {b} AND tabela = 'inventario') x
            ORDER BY sku, loja_id, desde, id DESC""")
        c.execute("SELECT count(*) FROM t_mov")
        ex.lidos = c.fetchone()[0]
        # fecha os intervalos em aberto com a primeira alteração nova de cada artigo e local
        c.execute("""UPDATE silver.stock_historico s SET valido_ate = m.primeira
            FROM (SELECT sku, loja_id, min(desde) AS primeira FROM t_mov GROUP BY 1, 2) m
            WHERE s.sku = m.sku AND s.loja_id = m.loja_id AND s.valido_ate IS NULL AND s.valido_de < m.primeira""")
        c.execute(f"""INSERT INTO silver.stock_historico
            SELECT sku, loja_id, desde, lead(desde) OVER (PARTITION BY sku, loja_id ORDER BY desde), q, {ex.id}
            FROM t_mov ON CONFLICT (sku, loja_id, valido_de) DO UPDATE SET quantidade = EXCLUDED.quantidade""")
        c.execute(f"""INSERT INTO silver.ajustes_inventario
            SELECT (registo->>'ajuste_id')::bigint, registo->>'sku', (registo->>'loja_id')::int,
                   (registo->>'data_hora')::timestamptz, (registo->>'quantidade')::int, registo->>'motivo', {ex.id}
            FROM bronze.inventario_cdc WHERE id > {a} AND id <= {b} AND tabela = 'ajuste_inventario' AND operacao <> 'D'
            ON CONFLICT (ajuste_id) DO NOTHING""")


def navegacao(con):
    """Eventos da loja online: UTC, duplicados, SKU válido e clube/jogador do artigo ou da pesquisa."""
    with Execucao(con, 'transformacao:navegacao') as ex:
        a, b = _janela(ex, 'navegacao', 'eventos_navegacao')
        c = ex.cur
        c.execute(f"""CREATE TEMP TABLE t_nav ON COMMIT DROP AS
            SELECT b.payload AS p, p.sku AS sku_ok, p.clube_id AS c_sku, p.jogador_id AS j_sku,
                   mj.jogador_id AS j_pesq, mc.clube_id AS c_pesq,
                   CASE WHEN (b.payload->>'timestamp') IS NULL THEN 'data em falta'
                        WHEN (b.payload->>'sku') IS NOT NULL AND p.sku IS NULL THEN 'SKU inexistente' END AS motivo
            FROM bronze.eventos_navegacao b
            LEFT JOIN silver.produtos p ON p.sku = b.payload->>'sku'
            LEFT JOIN silver.map_jogadores mj ON mj.grafia = lower(trim(b.payload->>'pesquisa'))
            LEFT JOIN silver.map_clubes mc ON mc.grafia = lower(trim(b.payload->>'pesquisa'))
            WHERE b.id > {a} AND b.id <= {b}""")
        c.execute("SELECT count(*), count(*) FILTER (WHERE p->>'timestamp' NOT LIKE '%%Z') FROM t_nav")
        ex.lidos, fusos = c.fetchone()
        c.execute(f"""INSERT INTO silver.quarentena (fonte, registo, motivo, execucao_id)
                      SELECT 'navegacao', p, motivo, {ex.id} FROM t_nav WHERE motivo IS NOT NULL""")
        ex.rejeitados = c.rowcount
        c.execute(f"""INSERT INTO silver.eventos_navegacao
            SELECT p->>'evento_id', (p->>'timestamp')::timestamptz, p->>'tipo', p->>'sessao', sku_ok,
                   lower(trim(p->>'pesquisa')), coalesce(c_sku, c_pesq, j.clube_id), coalesce(j_sku, j_pesq),
                   p->>'cidade', p->>'pais', {ex.id}
            FROM t_nav LEFT JOIN silver.jogadores j ON j.jogador_id = j_pesq
            WHERE motivo IS NULL ON CONFLICT (evento_id) DO NOTHING""")
        duplicados = ex.lidos - ex.rejeitados - c.rowcount
        ex.corrigidos = fusos + duplicados
        ex.detalhe = f'{duplicados} duplicados eliminados; {fusos} datas convertidas para UTC'


def mencoes(con):
    """Menções: datas em UTC, entidades no texto e nas hashtags (RF04, RF09).

    O sentimento das menções recentes é classificado pelo modelo (integracao/sentimento.py);
    as mais antigas, do histórico simulado, ficam com a etiqueta do gerador (ver capítulo 8).
    """
    with Execucao(con, 'transformacao:mencoes') as ex:
        a, b = _janela(ex, 'mencoes', 'mencoes')
        c = ex.cur
        corte = datetime.now(timezone.utc) - timedelta(days=config.DIAS_SENTIMENTO_MODELO)
        c.execute(f"""CREATE TEMP TABLE t_men ON COMMIT DROP AS
            SELECT payload AS p, CASE WHEN (payload->>'timestamp') IS NULL THEN 'data em falta' END AS motivo
            FROM bronze.mencoes WHERE id > {a} AND id <= {b}""")
        c.execute("SELECT count(*) FROM t_men")
        ex.lidos = c.fetchone()[0]
        c.execute(f"""INSERT INTO silver.quarentena (fonte, registo, motivo, execucao_id)
                      SELECT 'mencoes', p, motivo, {ex.id} FROM t_men WHERE motivo IS NOT NULL""")
        ex.rejeitados = c.rowcount
        c.execute(f"""INSERT INTO silver.mencoes
            SELECT p->>'mencao_id', (p->>'timestamp')::timestamptz, p->>'plataforma', p->>'lingua', p->>'texto',
                   CASE WHEN (p->>'timestamp')::timestamptz < %s THEN p->>'_sentimento_gerado' END,
                   CASE WHEN (p->>'timestamp')::timestamptz < %s THEN 'gerador' END, {ex.id}
            FROM t_men WHERE motivo IS NULL ON CONFLICT (mencao_id) DO NOTHING""", (corte, corte))
        novas = c.rowcount
        ex.corrigidos = ex.lidos - ex.rejeitados - novas
        # entidades: cada clube ou jogador encontrado no texto (com limites de palavra) ou nas hashtags
        c.execute(f"""INSERT INTO silver.mencoes_entidades
            SELECT mencao_id, row_number() OVER (PARTITION BY mencao_id ORDER BY jogador_id NULLS FIRST, clube_id),
                   clube_id, jogador_id FROM (
              SELECT DISTINCT m.mencao_id, mc.clube_id, NULL::varchar AS jogador_id
              FROM silver.mencoes m JOIN silver.map_clubes mc
                ON strpos(lower(m.texto), mc.grafia) > 0 AND lower(m.texto) ~ silver.re_palavra(mc.grafia)
              WHERE m.execucao_id = {ex.id}
              UNION
              SELECT DISTINCT m.mencao_id, j.clube_id, mj.jogador_id
              FROM silver.mencoes m JOIN silver.map_jogadores mj
                ON strpos(lower(m.texto), mj.grafia) > 0 AND lower(m.texto) ~ silver.re_palavra(mj.grafia)
              JOIN silver.jogadores j ON j.jogador_id = mj.jogador_id
              WHERE m.execucao_id = {ex.id}) e
            ON CONFLICT DO NOTHING""")
        ex.detalhe = f'{novas} menções novas; {c.rowcount} entidades identificadas'


def opinioes(con):
    with Execucao(con, 'transformacao:opinioes') as ex:
        a, b = _janela(ex, 'opinioes', 'opinioes')
        c = ex.cur
        c.execute(f"""CREATE TEMP TABLE t_op ON COMMIT DROP AS
            SELECT b.payload AS p, CASE WHEN p.sku IS NULL THEN 'SKU inexistente'
                                        WHEN (b.payload->>'timestamp') IS NULL THEN 'data em falta' END AS motivo
            FROM bronze.opinioes b LEFT JOIN silver.produtos p ON p.sku = b.payload->>'sku'
            WHERE b.id > {a} AND b.id <= {b}""")
        c.execute("SELECT count(*) FROM t_op")
        ex.lidos = c.fetchone()[0]
        c.execute(f"""INSERT INTO silver.quarentena (fonte, registo, motivo, execucao_id)
                      SELECT 'opinioes', p, motivo, {ex.id} FROM t_op WHERE motivo IS NOT NULL""")
        ex.rejeitados = c.rowcount
        c.execute(f"""INSERT INTO silver.opinioes
            SELECT p->>'opiniao_id', (p->>'timestamp')::timestamptz, p->>'sku', (p->>'classificacao')::smallint,
                   p->>'lingua', p->>'texto', NULL, NULL, {ex.id}
            FROM t_op WHERE motivo IS NULL ON CONFLICT (opiniao_id) DO NOTHING""")


def google_trends(con):
    with Execucao(con, 'transformacao:google_trends') as ex:
        a, b = _janela(ex, 'google_trends', 'google_trends')
        c = ex.cur
        c.execute(f"""INSERT INTO silver.google_trends
            SELECT DISTINCT ON (m.termo, (b.payload->>'data_hora')::timestamptz)
                   m.termo, (b.payload->>'data_hora')::timestamptz, round((b.payload->>'indice')::numeric)::smallint,
                   coalesce(m.clube_id, j.clube_id), m.jogador_id, {ex.id}
            FROM bronze.google_trends b JOIN silver.map_termos_trends m ON m.termo = b.payload->>'termo'
            LEFT JOIN silver.jogadores j ON j.jogador_id = m.jogador_id
            WHERE b.id > {a} AND b.id <= {b}
            ORDER BY m.termo, (b.payload->>'data_hora')::timestamptz, b.id DESC
            ON CONFLICT (termo, data_hora) DO UPDATE SET indice = EXCLUDED.indice""")
        ex.lidos = c.rowcount


def tudo(con):
    referencia(con)
    vendas(con)
    inventario(con)
    navegacao(con)
    mencoes(con)
    opinioes(con)
    google_trends(con)
