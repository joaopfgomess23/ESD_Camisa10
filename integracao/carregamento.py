"""Carregamento: da camada Silver para o Data Warehouse (ponto 6.4 do relatório).

Primeiro as dimensões, depois os factos. Cada tabela de factos é carregada por período:
o período é apagado e calculado de novo numa só transação, pelo que repetir um carregamento
nunca duplica dados (RNF05).
"""
from datetime import timedelta, timezone

from integracao.db import Execucao, marca_agua

UTC = timezone.utc

DESC, NA = -1, -2


def _especiais(c):
    c.execute("""INSERT INTO gold.dim_produto (produto_sk, sku, tipo) VALUES (-1, 'Desconhecido', 'Desconhecido'),
                 (-2, 'Não aplicável', 'Não aplicável') ON CONFLICT DO NOTHING""")
    c.execute("""INSERT INTO gold.dim_clube (clube_sk, clube_id, nome) VALUES (-1, -1, 'Desconhecido'),
                 (-2, -2, 'Não aplicável') ON CONFLICT DO NOTHING""")
    c.execute("""INSERT INTO gold.dim_jogador (jogador_sk, jogador_id, nome, atual) VALUES (-1, '?', 'Desconhecido', true),
                 (-2, '-', 'Não aplicável', true) ON CONFLICT DO NOTHING""")
    c.execute("""INSERT INTO gold.dim_loja (loja_sk, loja_id, nome, canal) VALUES (-1, -1, 'Desconhecido', '?')
                 ON CONFLICT DO NOTHING""")


def calendario(con):
    """dim_data (1 de julho de 2023 a 30 de junho de 2028) e dim_hora; geradas uma única vez."""
    c = con.cursor()
    c.execute("""INSERT INTO gold.dim_data
        SELECT to_char(d, 'YYYYMMDD')::int, d, extract(isodow FROM d), to_char(d, 'TMDay'),
               ((d - make_date(CASE WHEN extract(month FROM d) >= 7 THEN extract(year FROM d)::int
                                    ELSE extract(year FROM d)::int - 1 END, 7, 1)) / 7 + 1),
               extract(month FROM d), to_char(d, 'TMMonth'), extract(year FROM d),
               CASE WHEN extract(month FROM d) >= 7
                    THEN extract(year FROM d)::int || '/' || right((extract(year FROM d)::int + 1)::text, 2)
                    ELSE (extract(year FROM d)::int - 1) || '/' || right(extract(year FROM d)::int::text, 2) END
        FROM (SELECT g::date AS d FROM generate_series('2023-07-01'::date, '2028-06-30'::date, '1 day') g) x
        ON CONFLICT DO NOTHING""")
    c.execute("""INSERT INTO gold.dim_hora SELECT h, h, CASE WHEN h < 7 THEN 'madrugada' WHEN h < 13 THEN 'manhã'
                 WHEN h < 20 THEN 'tarde' ELSE 'noite' END FROM generate_series(0, 23) h ON CONFLICT DO NOTHING""")
    _especiais(c)
    con.commit()


def dimensoes(con):
    with Execucao(con, 'carregamento:dimensoes') as ex:
        c = ex.cur
        # SCD tipo 1: insere os novos e atualiza os alterados
        c.execute("""INSERT INTO gold.dim_produto (sku, equipamento, modalidade, tamanho, tipo, epoca, custo, preco)
            SELECT sku, equipamento, modalidade, tamanho, tipo, epoca, custo, preco FROM silver.produtos
            ON CONFLICT (sku) DO UPDATE SET equipamento = EXCLUDED.equipamento, modalidade = EXCLUDED.modalidade,
            tamanho = EXCLUDED.tamanho, tipo = EXCLUDED.tipo, epoca = EXCLUDED.epoca, custo = EXCLUDED.custo,
            preco = EXCLUDED.preco""")
        ex.lidos += c.rowcount
        c.execute("""INSERT INTO gold.dim_clube (clube_id, nome, liga, pais) SELECT clube_id, nome, liga, pais FROM silver.clubes
            ON CONFLICT (clube_id) DO UPDATE SET nome = EXCLUDED.nome, liga = EXCLUDED.liga, pais = EXCLUDED.pais""")
        c.execute("""INSERT INTO gold.dim_loja (loja_id, nome, canal, cidade, pais)
            SELECT loja_id, nome, canal, cidade, pais FROM silver.lojas
            UNION SELECT DISTINCT loja_id, 'Online ' || cidade_entrega, 'online', cidade_entrega, pais_entrega
            FROM silver.vendas WHERE canal = 'online'
            ON CONFLICT (loja_id, canal, cidade) DO UPDATE SET nome = EXCLUDED.nome, pais = EXCLUDED.pais""")
        # SCD tipo 2 na dim_jogador, pela ordem das alterações capturadas na base transacional
        a = int(marca_agua(c, 'carregamento:dimensoes'))
        c.execute("SELECT coalesce(max(id), %s) FROM bronze.produtos_cdc", (a,))
        b = c.fetchone()[0]
        c.execute(f"""SELECT b.registo->>'jogador_id', b.registo->>'nome', (b.registo->>'numero')::smallint,
                             b.registo->>'posicao', cl.nome, b.data_alteracao::date
                      FROM bronze.produtos_cdc b LEFT JOIN silver.clubes cl ON cl.clube_id = (b.registo->>'clube_id')::int
                      WHERE b.id > {a} AND b.id <= {b} AND b.tabela = 'jogador' AND b.operacao <> 'D' ORDER BY b.id""")
        for jid, nome, num, pos, clube, data in c.fetchall():
            c.execute("SELECT jogador_sk, clube FROM gold.dim_jogador WHERE jogador_id = %s AND atual", (jid,))
            r = c.fetchone()
            if r and r[1] == clube:
                c.execute("UPDATE gold.dim_jogador SET nome = %s, numero = %s, posicao = %s WHERE jogador_sk = %s",
                          (nome, num, pos, r[0]))          # atributos sem histórico
                continue
            if r:   # mudou de clube: fecha a versão atual e abre uma nova (RF12)
                c.execute("UPDATE gold.dim_jogador SET data_fim = %s::date - 1, atual = false WHERE jogador_sk = %s",
                          (data, r[0]))
            inicio = data if r else '2023-07-01'
            c.execute("""INSERT INTO gold.dim_jogador (jogador_id, nome, numero, posicao, clube, data_inicio, atual)
                         VALUES (%s, %s, %s, %s, %s, %s, true)""", (jid, nome, num, pos, clube, inicio))
            ex.corrigidos += 1 if r else 0
        ex.marca = str(b)
        ex.detalhe = f'{ex.corrigidos} novas versões SCD tipo 2 na dim_jogador'


# chave do jogador em vigor numa data (SCD tipo 2)
JOGADOR_SK = """coalesce((SELECT dj.jogador_sk FROM gold.dim_jogador dj WHERE dj.jogador_id = {jid}
                 AND {data} >= dj.data_inicio AND (dj.data_fim IS NULL OR {data} <= dj.data_fim)
                 ORDER BY dj.data_inicio DESC LIMIT 1), {defeito})"""


def vendas(con, ini, fim):
    with Execucao(con, 'carregamento:fact_vendas') as ex:
        c = ex.cur
        # apaga o período inteiro (e não só as linhas ainda na Silver): as encomendas canceladas
        # entretanto também têm de sair do Data Warehouse
        c.execute("""DELETE FROM gold.fact_vendas
                     WHERE data_sk * 100 + hora_sk >= %s AND data_sk * 100 + hora_sk < %s""",
                  (int(ini.astimezone(UTC).strftime('%Y%m%d%H')), int(fim.astimezone(UTC).strftime('%Y%m%d%H'))))
        jsk = JOGADOR_SK.format(jid='coalesce(p.jogador_id, s.jogador_estampado_id)', data='s.data_hora::date',
                                defeito=NA)
        c.execute(f"""INSERT INTO gold.fact_vendas
            SELECT s.encomenda_id, s.linha, to_char(s.data_hora AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
                   extract(hour FROM s.data_hora AT TIME ZONE 'UTC')::smallint,
                   coalesce(dp.produto_sk, {DESC}),
                   coalesce(CASE WHEN s.canal = 'online'
                                 THEN (SELECT loja_sk FROM gold.dim_loja WHERE canal = 'online' AND cidade = s.cidade_entrega LIMIT 1)
                                 ELSE (SELECT loja_sk FROM gold.dim_loja WHERE loja_id = s.loja_id AND canal <> 'online' LIMIT 1) END, {DESC}),
                   coalesce(dc.clube_sk, {DESC}),
                   CASE WHEN coalesce(p.jogador_id, s.jogador_estampado_id) IS NULL THEN {NA} ELSE {jsk} END,
                   s.personalizada, s.quantidade, s.valor_bruto, s.desconto, s.valor_bruto - s.desconto,
                   p.custo * s.quantidade, {ex.id}
            FROM silver.vendas s
            LEFT JOIN silver.produtos p ON p.sku = s.sku
            LEFT JOIN gold.dim_produto dp ON dp.sku = s.sku
            LEFT JOIN gold.dim_clube dc ON dc.clube_id = p.clube_id
            WHERE s.data_hora >= %s AND s.data_hora < %s""", (ini, fim))
        ex.lidos = c.rowcount
        ex.marca = fim.isoformat()


def inventario(con, dia_ini, dia_fim):
    """Fotografia do fim de cada dia em [dia_ini, dia_fim), com ajustes e horas sem stock."""
    with Execucao(con, 'carregamento:fact_inventario') as ex:
        c = ex.cur
        c.execute("DELETE FROM gold.fact_inventario WHERE data_sk >= %s AND data_sk < %s",
                  (int(dia_ini.strftime('%Y%m%d')), int(dia_fim.strftime('%Y%m%d'))))
        c.execute(f"""INSERT INTO gold.fact_inventario
            WITH dias AS (SELECT d::date AS dia FROM generate_series(%(a)s::date, %(b)s::date - 1, '1 day') d),
            partes AS (   -- cada intervalo de stock, partido pelos dias que atravessa
              SELECT s.sku, s.loja_id, d.dia, s.quantidade, s.valido_de, s.valido_ate,
                     greatest(s.valido_de, d.dia::timestamptz) AS ini,
                     least(coalesce(s.valido_ate, 'infinity'), (d.dia + 1)::timestamptz) AS fim
              FROM silver.stock_historico s JOIN dias d
                ON s.valido_de < (d.dia + 1)::timestamptz AND coalesce(s.valido_ate, 'infinity') > d.dia::timestamptz),
            agg AS (
              SELECT sku, loja_id, dia,
                     (array_agg(quantidade ORDER BY valido_de DESC))[1] AS stock_fim,
                     round(sum(CASE WHEN quantidade <= 0 THEN extract(epoch FROM fim - ini) / 3600 ELSE 0 END)::numeric, 1) AS horas0
              FROM partes GROUP BY 1, 2, 3),
            aj AS (SELECT sku, loja_id, data_hora::date AS dia, sum(quantidade) AS q FROM silver.ajustes_inventario
                   WHERE data_hora >= %(a)s AND data_hora < %(b)s GROUP BY 1, 2, 3)
            SELECT to_char(g.dia, 'YYYYMMDD')::int, coalesce(dp.produto_sk, {DESC}),
                   coalesce((SELECT loja_sk FROM gold.dim_loja WHERE loja_id = g.loja_id AND canal <> 'online' LIMIT 1), {DESC}),
                   coalesce(dc.clube_sk, {NA}),
                   CASE WHEN p.jogador_id IS NULL THEN {NA} ELSE {JOGADOR_SK.format(jid='p.jogador_id', data='g.dia', defeito=DESC)} END,
                   greatest(g.stock_fim, 0), coalesce(aj.q, 0), least(g.horas0, 24), {ex.id}
            FROM agg g LEFT JOIN aj USING (sku, loja_id, dia)
            LEFT JOIN silver.produtos p ON p.sku = g.sku
            LEFT JOIN gold.dim_produto dp ON dp.sku = g.sku
            LEFT JOIN gold.dim_clube dc ON dc.clube_id = p.clube_id""", {'a': dia_ini, 'b': dia_fim})
        ex.lidos = c.rowcount
        ex.marca = dia_fim.isoformat()


def interesse(con, ini, fim):
    """Agregado horário por clube e jogador de todos os sinais que antecedem a compra."""
    with Execucao(con, 'carregamento:fact_interesse_procura') as ex:
        c = ex.cur
        c.execute("""DELETE FROM gold.fact_interesse_procura
                     WHERE data_sk * 100 + hora_sk >= %s AND data_sk * 100 + hora_sk < %s""",
                  (int(ini.strftime('%Y%m%d%H')), int(fim.strftime('%Y%m%d%H'))))
        c.execute(f"""INSERT INTO gold.fact_interesse_procura
            WITH sinais AS (
              SELECT date_trunc('hour', data_hora) AS h, clube_id, jogador_id,
                     (tipo = 'pesquisa')::int AS pes, (tipo = 'visualizacao')::int AS vis,
                     (tipo = 'adicao_carrinho')::int AS adi, (tipo = 'abandono_carrinho')::int AS aba,
                     0 AS mp, 0 AS mn, 0 AS mg, 0 AS op, 0 AS onn, 0 AS ong, NULL::numeric AS gt
              FROM silver.eventos_navegacao WHERE data_hora >= %(a)s AND data_hora < %(b)s AND clube_id IS NOT NULL
              UNION ALL
              SELECT date_trunc('hour', m.data_hora), e.clube_id, e.jogador_id, 0, 0, 0, 0,
                     (m.sentimento = 'positivo')::int, (m.sentimento = 'neutro')::int, (m.sentimento = 'negativo')::int,
                     0, 0, 0, NULL
              FROM silver.mencoes m JOIN silver.mencoes_entidades e USING (mencao_id)
              WHERE m.data_hora >= %(a)s AND m.data_hora < %(b)s
              UNION ALL
              SELECT date_trunc('hour', o.data_hora), p.clube_id, p.jogador_id, 0, 0, 0, 0, 0, 0, 0,
                     (o.sentimento = 'positivo')::int, (o.sentimento = 'neutro')::int, (o.sentimento = 'negativo')::int, NULL
              FROM silver.opinioes o JOIN silver.produtos p USING (sku)
              WHERE o.data_hora >= %(a)s AND o.data_hora < %(b)s
              UNION ALL
              SELECT data_hora, clube_id, jogador_id, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, indice
              FROM silver.google_trends WHERE data_hora >= %(a)s AND data_hora < %(b)s),
            agg AS (
              SELECT h, clube_id, jogador_id, sum(pes) pes, sum(vis) vis, sum(adi) adi, sum(aba) aba,
                     sum(mp) mp, sum(mn) mn, sum(mg) mg, sum(op) op, sum(onn) onn, sum(ong) ong, max(gt) gt
              FROM sinais GROUP BY 1, 2, 3)
            SELECT to_char(a.h AT TIME ZONE 'UTC', 'YYYYMMDD')::int, extract(hour FROM a.h AT TIME ZONE 'UTC')::smallint,
                   coalesce(CASE WHEN a.jogador_id IS NULL THEN dc.clube_sk
                                 ELSE (SELECT c2.clube_sk FROM gold.dim_clube c2 WHERE c2.nome =
                                        (SELECT dj.clube FROM gold.dim_jogador dj WHERE dj.jogador_id = a.jogador_id
                                         AND a.h::date >= dj.data_inicio AND (dj.data_fim IS NULL OR a.h::date <= dj.data_fim)
                                         ORDER BY dj.data_inicio DESC LIMIT 1)) END, dc.clube_sk, {DESC}),
                   CASE WHEN a.jogador_id IS NULL THEN {NA}
                        ELSE {JOGADOR_SK.format(jid='a.jogador_id', data='a.h::date', defeito=DESC)} END,
                   sum(pes), sum(vis), sum(adi), sum(aba), sum(mp), sum(mn), sum(mg), sum(op), sum(onn), sum(ong), max(gt), {ex.id}
            FROM agg a LEFT JOIN gold.dim_clube dc ON dc.clube_id = a.clube_id
            GROUP BY 1, 2, 3, 4""", {'a': ini, 'b': fim})
        ex.lidos = c.rowcount
        ex.marca = fim.isoformat()


def factos(con, ini, fim):
    """Carrega o período [ini, fim) nas três tabelas de factos."""
    vendas(con, ini, fim)
    interesse(con, ini, fim)
    d0 = ini.date()
    d1 = (fim - timedelta(seconds=1)).date()
    if fim.hour == 0 and fim.minute == 0:     # só dias completos entram na fotografia diária
        inventario(con, d0, d1 + timedelta(days=1))
