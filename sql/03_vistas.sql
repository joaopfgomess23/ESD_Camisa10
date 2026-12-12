-- Vistas, vistas materializadas e data marts do Data Warehouse (ponto 5.3.6 do relatório)
SET client_min_messages = warning;

CREATE TABLE IF NOT EXISTS controlo.ordens_sarima (
    clube_sk INT, modalidade VARCHAR(20), ordem VARCHAR(20), ordem_sazonal VARCHAR(20), aic NUMERIC(12,2),
    escolhida_em DATE, PRIMARY KEY (clube_sk, modalidade));

-- data de referência da análise: o último dia completo carregado no Data Warehouse
CREATE OR REPLACE FUNCTION gold.data_ref() RETURNS DATE STABLE LANGUAGE sql AS $$
    SELECT coalesce(nullif(current_setting('analise.data_ref', true), '')::date,
                    (SELECT d.data FROM gold.dim_data d WHERE d.data_sk = (SELECT max(data_sk) FROM gold.fact_inventario)),
                    current_date - 1)
$$;

-- ---------------------------------------------------------------- RF13: crescimento e aceleração
-- Vendas diárias face à média móvel dos 7 dias anteriores, nos últimos 90 dias,
-- por clube e modalidade, por clube, modalidade e jogador, e por artigo.
CREATE OR REPLACE VIEW gold.vw_crescimento_procura AS
WITH dias AS (
    SELECT data_sk, data FROM gold.dim_data WHERE data BETWEEN gold.data_ref() - 97 AND gold.data_ref()),
v AS (
    SELECT f.data_sk, f.clube_sk, p.modalidade, coalesce(j.jogador_id, '-') AS jogador_id, f.produto_sk,
           sum(f.quantidade) AS unidades
    FROM gold.fact_vendas f JOIN gold.dim_produto p USING (produto_sk) JOIN gold.dim_jogador j USING (jogador_sk)
    WHERE p.tipo = 'camisola' AND f.data_sk >= (SELECT min(data_sk) FROM dias)
    GROUP BY 1, 2, 3, 4, 5),
agg AS (
    SELECT 'clube_modalidade'::text AS nivel, data_sk, clube_sk, modalidade, '-'::varchar AS jogador_id, -2 AS produto_sk,
           sum(unidades) AS unidades FROM v GROUP BY 2, 3, 4
    UNION ALL
    SELECT 'clube_modalidade_jogador', data_sk, clube_sk, modalidade, jogador_id, -2, sum(unidades)
    FROM v WHERE jogador_id <> '-' GROUP BY 2, 3, 4, 5
    UNION ALL
    SELECT 'artigo', data_sk, clube_sk, modalidade, '-', produto_sk, sum(unidades) FROM v GROUP BY 2, 3, 4, 6),
grupos AS (SELECT DISTINCT nivel, clube_sk, modalidade, jogador_id, produto_sk FROM agg),
serie AS (
    SELECT g.nivel, g.clube_sk, g.modalidade, g.jogador_id, g.produto_sk, d.data, coalesce(x.unidades, 0) AS unidades
    FROM grupos g CROSS JOIN dias d
    LEFT JOIN agg x ON x.nivel = g.nivel AND x.data_sk = d.data_sk AND x.clube_sk = g.clube_sk
     AND x.modalidade = g.modalidade AND x.jogador_id = g.jogador_id AND x.produto_sk = g.produto_sk),
m AS (
    SELECT *, avg(unidades) OVER w7 AS media_7d, sum(unidades) OVER w7a AS ult7, sum(unidades) OVER w7b AS ant7
    FROM serie
    WINDOW w7 AS (PARTITION BY nivel, clube_sk, modalidade, jogador_id, produto_sk ORDER BY data ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING),
           w7a AS (PARTITION BY nivel, clube_sk, modalidade, jogador_id, produto_sk ORDER BY data ROWS BETWEEN 6 PRECEDING AND CURRENT ROW),
           w7b AS (PARTITION BY nivel, clube_sk, modalidade, jogador_id, produto_sk ORDER BY data ROWS BETWEEN 13 PRECEDING AND 7 PRECEDING)),
c AS (
    SELECT *, round(unidades / nullif(media_7d, 0) - 1, 3) AS crescimento,
           -- crescimento semanal (últimos 7 dias face aos 7 anteriores): menos ruidoso para artigos
           round(ult7::numeric / nullif(ant7, 0) - 1, 3) AS crescimento_7d
    FROM m)
SELECT nivel, clube_sk, modalidade, jogador_id, produto_sk, data, unidades, round(media_7d, 2) AS media_7d,
       crescimento, crescimento - lag(crescimento) OVER p AS aceleracao,
       crescimento_7d, crescimento_7d - lag(crescimento_7d, 7) OVER p AS aceleracao_7d
FROM c WINDOW p AS (PARTITION BY nivel, clube_sk, modalidade, jogador_id, produto_sk ORDER BY data);

-- ---------------------------------------------------------------- RF16: antecedência dos sinais
-- Séries diárias suavizadas (somas de 7 dias, para retirar o ciclo semanal) e diferenciadas
-- face à semana anterior (para retirar a tendência). A antecedência é o desfasamento, de 0 a
-- 21 dias, com maior correlação entre o sinal e as vendas; abaixo de 0,3 não é significativa.
DROP MATERIALIZED VIEW IF EXISTS gold.mv_antecedencia_sinais CASCADE;
CREATE MATERIALIZED VIEW gold.mv_antecedencia_sinais AS
WITH dias AS (
    SELECT data_sk, data FROM gold.dim_data WHERE data BETWEEN gold.data_ref() - 400 AND gold.data_ref()),
clubes AS (SELECT clube_sk, nome FROM gold.dim_clube WHERE clube_sk > 0),
vendas AS (SELECT data_sk, clube_sk, sum(quantidade) AS v FROM gold.fact_vendas
           WHERE data_sk >= (SELECT min(data_sk) FROM dias) GROUP BY 1, 2),
inter AS (
    SELECT data_sk, clube_sk, sum(pesquisas + visualizacoes) AS pesquisas,
           sum(mencoes_positivas + mencoes_neutras + mencoes_negativas) AS mencoes,
           avg(indice_google_trends) FILTER (WHERE jogador_sk = -2) AS trends
    FROM gold.fact_interesse_procura WHERE data_sk >= (SELECT min(data_sk) FROM dias) GROUP BY 1, 2),
base AS (
    SELECT c.clube_sk, c.nome, d.data, coalesce(v.v, 0) AS vendas, coalesce(i.pesquisas, 0) AS pesquisas,
           coalesce(i.mencoes, 0) AS mencoes, coalesce(i.trends, 0) AS trends
    FROM clubes c CROSS JOIN dias d LEFT JOIN vendas v ON v.data_sk = d.data_sk AND v.clube_sk = c.clube_sk
    LEFT JOIN inter i ON i.data_sk = d.data_sk AND i.clube_sk = c.clube_sk),
s7 AS (
    SELECT clube_sk, nome, data,
           sum(vendas) OVER w AS vendas, sum(pesquisas) OVER w AS pesquisas, sum(mencoes) OVER w AS mencoes,
           sum(trends) OVER w AS trends
    FROM base WINDOW w AS (PARTITION BY clube_sk ORDER BY data ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)),
dif AS (
    SELECT clube_sk, nome, data,
           vendas - lag(vendas, 7) OVER w AS vendas, pesquisas - lag(pesquisas, 7) OVER w AS pesquisas,
           mencoes - lag(mencoes, 7) OVER w AS mencoes, trends - lag(trends, 7) OVER w AS trends
    FROM s7 WINDOW w AS (PARTITION BY clube_sk ORDER BY data)),
sinais AS (
    SELECT clube_sk, nome, data, 'pesquisas na loja online' AS sinal, pesquisas AS valor, vendas FROM dif
    UNION ALL SELECT clube_sk, nome, data, 'google trends', trends, vendas FROM dif
    UNION ALL SELECT clube_sk, nome, data, 'redes sociais', mencoes, vendas FROM dif),
desf AS (   -- vendas l dias depois de cada valor do sinal
    SELECT s.clube_sk, s.nome, s.sinal, l.lag, s.valor,
           lead(s.vendas, l.lag) OVER (PARTITION BY s.clube_sk, s.sinal, l.lag ORDER BY s.data) AS vendas_depois
    FROM sinais s CROSS JOIN generate_series(0, 21) l(lag)),
corr_lag AS (
    SELECT clube_sk, nome, sinal, lag, corr(valor, vendas_depois) AS correlacao
    FROM desf WHERE valor IS NOT NULL AND vendas_depois IS NOT NULL GROUP BY 1, 2, 3, 4)
SELECT DISTINCT ON (clube_sk, sinal) clube_sk, nome AS clube, sinal,
       CASE WHEN correlacao >= 0.3 THEN lag END AS antecedencia_dias, round(correlacao::numeric, 3) AS correlacao,
       correlacao >= 0.3 AS significativa, gold.data_ref() AS calculado_ate
FROM corr_lag ORDER BY clube_sk, sinal, correlacao DESC NULLS LAST;

-- ---------------------------------------------------------------- RF27: stock atual (aproximação)
-- Stock do fim do dia anterior menos as vendas do dia; não conta as entradas do próprio dia.
CREATE OR REPLACE VIEW gold.vw_stock_atual AS
WITH ontem AS (
    SELECT f.produto_sk, f.loja_sk, f.clube_sk, f.jogador_sk, f.stock_disponivel FROM gold.fact_inventario f
    WHERE f.data_sk = (SELECT max(data_sk) FROM gold.fact_inventario)),
hoje AS (   -- as vendas online saem do armazém central
    SELECT f.produto_sk,
           CASE WHEN l.canal = 'online' THEN (SELECT loja_sk FROM gold.dim_loja WHERE canal = 'armazem' LIMIT 1)
                ELSE f.loja_sk END AS loja_sk, sum(f.quantidade) AS vendidas
    FROM gold.fact_vendas f JOIN gold.dim_loja l USING (loja_sk)
    WHERE f.data_sk > (SELECT max(data_sk) FROM gold.fact_inventario) GROUP BY 1, 2)
SELECT o.produto_sk, o.loja_sk, o.clube_sk, o.jogador_sk, greatest(o.stock_disponivel - coalesce(h.vendidas, 0), 0) AS stock
FROM ontem o LEFT JOIN hoje h USING (produto_sk, loja_sk);

-- ---------------------------------------------------------------- RF22: ponto de encomenda do material
-- consumo médio diário (8 semanas) × prazo de entrega (5 dias) + stock de segurança (95%)
DROP MATERIALIZED VIEW IF EXISTS gold.mv_ponto_encomenda CASCADE;
CREATE MATERIALIZED VIEW gold.mv_ponto_encomenda AS
WITH dias AS (SELECT data_sk FROM gold.dim_data WHERE data BETWEEN gold.data_ref() - 55 AND gold.data_ref()),
mat AS (SELECT produto_sk, sku FROM gold.dim_produto WHERE tipo = 'material'),
consumo AS (   -- cada personalização gasta uma película do clube, letras e números
    SELECT f.data_sk, f.loja_sk, m.produto_sk, sum(f.quantidade) AS q
    FROM gold.fact_vendas f JOIN gold.dim_produto p USING (produto_sk) JOIN gold.dim_clube c USING (clube_sk)
    JOIN mat m ON m.sku IN ('MAT-LETRAS', 'MAT-NUMEROS') OR m.sku = split_part(p.sku, '-', 1) || '-' || split_part(p.sku, '-', 2) || '-MAT-PEL'
    WHERE f.personalizada AND f.data_sk IN (SELECT data_sk FROM dias) GROUP BY 1, 2, 3),
lojas AS (SELECT loja_sk, nome FROM gold.dim_loja WHERE canal = 'fisica'),
serie AS (
    SELECT m.produto_sk, m.sku, l.loja_sk, l.nome, d.data_sk, coalesce(c.q, 0) AS q
    FROM mat m CROSS JOIN lojas l CROSS JOIN dias d
    LEFT JOIN consumo c ON c.produto_sk = m.produto_sk AND c.loja_sk = l.loja_sk AND c.data_sk = d.data_sk),
est AS (
    SELECT produto_sk, sku, loja_sk, nome AS loja, avg(q) AS media, stddev_samp(q) AS dp FROM serie GROUP BY 1, 2, 3, 4)
SELECT e.produto_sk, e.sku, e.loja_sk, e.loja, round(e.media, 2) AS consumo_medio_dia,
       ceil(e.media * 5 + 1.65 * coalesce(e.dp, 0) * sqrt(5))::int AS ponto_encomenda,
       ceil(1.65 * coalesce(e.dp, 0) * sqrt(5))::int AS stock_seguranca,
       coalesce(s.stock_disponivel, 0) AS stock_atual, gold.data_ref() AS calculado_ate
FROM est e LEFT JOIN gold.fact_inventario s
  ON s.produto_sk = e.produto_sk AND s.loja_sk = e.loja_sk AND s.data_sk = to_char(gold.data_ref(), 'YYYYMMDD')::int
JOIN gold.dim_produto dp ON dp.produto_sk = e.produto_sk
WHERE dp.epoca IS NULL OR dp.epoca = (SELECT epoca FROM gold.dim_data WHERE data = gold.data_ref());

-- ---------------------------------------------------------------- RF21, RF23, RF28: recomendações de compra
-- Previsão mais recente (2 a 4 semanas) repartida pelos artigos da época corrente segundo o peso
-- do artigo equivalente nas vendas das épocas anteriores, menos o stock na rede, arredondada a 50.
CREATE OR REPLACE VIEW gold.vw_recomendacoes_compra AS
WITH ep AS (SELECT epoca FROM gold.dim_data WHERE data = gold.data_ref()),
prev AS (
    SELECT clube_sk, modalidade, sum(quantidade_prevista) FILTER (WHERE horizonte BETWEEN 1 AND 4) AS prevista
    FROM gold.analise_previsoes_compras
    WHERE data_previsao = (SELECT max(data_previsao) FROM gold.analise_previsoes_compras) GROUP BY 1, 2),
artigos AS (
    SELECT DISTINCT p.produto_sk, p.sku, f.clube_sk, p.modalidade, split_part(p.sku, '-', 1) AS cod,
           substr(p.sku, 8) AS sufixo
    FROM gold.dim_produto p JOIN gold.fact_inventario f USING (produto_sk)
    WHERE p.tipo = 'camisola' AND p.epoca = (SELECT epoca FROM ep)
      AND f.data_sk = (SELECT max(data_sk) FROM gold.fact_inventario)),
historico AS (   -- vendas do artigo equivalente (mesmo equipamento, modalidade, número e tamanho) nas épocas anteriores
    SELECT split_part(p.sku, '-', 1) AS cod, substr(p.sku, 8) AS sufixo, sum(f.quantidade) AS q
    FROM gold.fact_vendas f JOIN gold.dim_produto p USING (produto_sk)
    WHERE p.tipo = 'camisola' AND p.epoca < (SELECT epoca FROM ep) GROUP BY 1, 2),
pesos AS (
    SELECT a.*, coalesce(h.q, 0) + 1 AS q,
           (coalesce(h.q, 0) + 1)::numeric / sum(coalesce(h.q, 0) + 1) OVER (PARTITION BY a.clube_sk, a.modalidade) AS peso
    FROM artigos a LEFT JOIN historico h USING (cod, sufixo)),
stock AS (
    SELECT produto_sk, sum(stock_disponivel) AS stock FROM gold.fact_inventario
    WHERE data_sk = (SELECT max(data_sk) FROM gold.fact_inventario) GROUP BY 1)
SELECT w.produto_sk, w.sku, w.clube_sk, w.modalidade, round(pr.prevista * w.peso, 1) AS prevista,
       coalesce(s.stock, 0) AS stock_rede,
       greatest(round(pr.prevista * w.peso) - coalesce(s.stock, 0), 0) AS necessidade,
       CASE WHEN extract(month FROM gold.data_ref()) BETWEEN 4 AND 6 THEN 0      -- bloqueio a partir de 1 de abril (RF23)
            ELSE ceil(greatest(round(pr.prevista * w.peso) - coalesce(s.stock, 0), 0) / 50.0)::int * 50 END AS recomendado,
       extract(month FROM gold.data_ref()) BETWEEN 4 AND 6 AS bloqueado
FROM pesos w JOIN prev pr USING (clube_sk, modalidade) LEFT JOIN stock s USING (produto_sk);

-- ---------------------------------------------------------------- data marts (um conjunto de vistas por perfil)
CREATE OR REPLACE VIEW gold.vw_mart_inventario AS          -- stock e horas sem stock por artigo, local e dia
SELECT d.data, d.epoca, c.nome AS clube, p.sku, p.equipamento, p.modalidade, p.tamanho, p.tipo,
       j.nome AS jogador, l.nome AS local, l.canal, l.cidade, f.stock_disponivel, f.horas_sem_stock, f.quantidade_ajustada
FROM gold.fact_inventario f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
JOIN gold.dim_loja l USING (loja_sk) JOIN gold.dim_clube c USING (clube_sk) JOIN gold.dim_jogador j USING (jogador_sk)
WHERE d.data >= gold.data_ref() - 30;

CREATE OR REPLACE VIEW gold.vw_mart_inventario_previsoes AS
SELECT pr.data_previsao, c.nome AS clube, pr.modalidade, pr.semana_inicio, pr.horizonte, pr.modelo,
       pr.quantidade_prevista, pr.ic_inferior, pr.ic_superior
FROM gold.analise_previsoes_compras pr JOIN gold.dim_clube c USING (clube_sk);

CREATE OR REPLACE VIEW gold.vw_mart_inventario_vendas_semanais AS
SELECT date_trunc('week', d.data)::date AS semana_inicio, c.nome AS clube, p.modalidade, sum(f.quantidade) AS unidades
FROM gold.fact_vendas f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
JOIN gold.dim_clube c USING (clube_sk) WHERE p.tipo = 'camisola' GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW gold.vw_mart_inventario_modelos AS
SELECT a.data_avaliacao, c.nome AS clube, a.modalidade, a.modelo, a.horizonte, a.mae, a.rmse, a.wape, a.escolhido, a.ordens
FROM gold.analise_avaliacao_modelos a JOIN gold.dim_clube c USING (clube_sk);

CREATE OR REPLACE VIEW gold.vw_alertas AS
SELECT a.alerta_id, a.tipo, a.estado, a.aberto_em, a.atualizado_em, a.fechado_em, c.nome AS clube,
       CASE WHEN a.jogador_sk > 0 THEN j.nome END AS jogador, p.sku, l.nome AS local,
       a.valor, a.limiar, a.sinal_origem, a.acao, a.detalhe
FROM gold.analise_alertas_tendencias a LEFT JOIN gold.dim_clube c USING (clube_sk)
LEFT JOIN gold.dim_jogador j USING (jogador_sk) LEFT JOIN gold.dim_produto p USING (produto_sk)
LEFT JOIN gold.dim_loja l USING (loja_sk);

CREATE OR REPLACE VIEW gold.vw_mart_inventario_alertas AS
SELECT * FROM gold.vw_alertas WHERE tipo IN ('risco_rutura', 'risco_deadstock', 'reposicao_estampagem', 'situacao_extraordinaria');

CREATE OR REPLACE VIEW gold.vw_mart_inventario_recomendacoes AS
SELECT r.sku, c.nome AS clube, r.modalidade, r.prevista, r.stock_rede, r.necessidade, r.recomendado,
       r.recomendado / 50 AS lotes, r.bloqueado
FROM gold.vw_recomendacoes_compra r JOIN gold.dim_clube c USING (clube_sk);

CREATE OR REPLACE VIEW gold.vw_mart_inventario_estampagem AS SELECT * FROM gold.mv_ponto_encomenda;

CREATE OR REPLACE VIEW gold.vw_mart_marketing AS           -- interesse horário por clube e jogador
SELECT d.data, h.hora, (d.data + make_interval(hours => h.hora))::timestamp AS data_hora, c.nome AS clube,
       CASE WHEN f.jogador_sk > 0 THEN j.nome END AS jogador, j.jogador_id, f.pesquisas, f.visualizacoes,
       f.adicoes_carrinho, f.abandonos_carrinho, f.mencoes_positivas, f.mencoes_neutras, f.mencoes_negativas,
       f.opinioes_positivas, f.opinioes_neutras, f.opinioes_negativas, f.indice_google_trends,
       c.liga                                                -- filtro por liga do painel (7.4.2)
FROM gold.fact_interesse_procura f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_hora h USING (hora_sk)
JOIN gold.dim_clube c USING (clube_sk) JOIN gold.dim_jogador j USING (jogador_sk)
WHERE d.data >= gold.data_ref() - 30;

CREATE OR REPLACE VIEW gold.vw_mart_marketing_alertas AS
SELECT * FROM gold.vw_alertas WHERE tipo IN ('oportunidade', 'interesse_negativo', 'situacao_extraordinaria');

CREATE OR REPLACE VIEW gold.vw_mart_marketing_antecedencia AS SELECT * FROM gold.mv_antecedencia_sinais;

CREATE OR REPLACE VIEW gold.vw_mart_executivo AS            -- semanal: volume de negócios, margem e rutura
WITH v AS (
    SELECT date_trunc('week', d.data)::date AS semana_inicio, d.epoca, l.canal, l.pais,
           sum(f.valor_liquido) AS volume_negocios, sum(f.valor_liquido - f.custo) AS margem, sum(f.quantidade) AS unidades
    FROM gold.fact_vendas f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_loja l USING (loja_sk)
    GROUP BY 1, 2, 3, 4),
r AS (
    SELECT date_trunc('week', d.data)::date AS semana_inicio,
           sum(f.horas_sem_stock) / nullif(count(*) * 24.0, 0) AS taxa_rutura
    FROM gold.fact_inventario f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
    JOIN gold.dim_loja l USING (loja_sk)
    WHERE p.tipo = 'camisola' AND p.epoca = d.epoca AND l.canal = 'fisica' GROUP BY 1)
SELECT v.*, r.taxa_rutura FROM v LEFT JOIN r USING (semana_inicio);

CREATE OR REPLACE VIEW gold.vw_mart_executivo_modelos AS
SELECT a.data_avaliacao, c.nome AS clube, a.modalidade, a.modelo, avg(a.wape) AS wape, bool_or(a.escolhido) AS escolhido
FROM gold.analise_avaliacao_modelos a JOIN gold.dim_clube c USING (clube_sk)
WHERE a.data_avaliacao = (SELECT max(data_avaliacao) FROM gold.analise_avaliacao_modelos)
GROUP BY 1, 2, 3, 4;

CREATE OR REPLACE VIEW gold.vw_mart_executivo_deadstock AS  -- camisolas por vender no fecho de cada época
SELECT p.epoca, sum(f.stock_disponivel) AS por_vender
FROM gold.fact_inventario f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
WHERE p.tipo = 'camisola' AND d.data = (left(p.epoca, 4)::int + 1 || '-05-31')::date GROUP BY 1;

CREATE OR REPLACE VIEW gold.vw_mart_executivo_rutura_diaria AS  -- rutura por dia, para comparar períodos homólogos
SELECT d.data, d.epoca, sum(f.horas_sem_stock) AS horas_sem_stock, count(*) AS pares  -- pares artigo-loja
FROM gold.fact_inventario f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
JOIN gold.dim_loja l USING (loja_sk)
WHERE p.tipo = 'camisola' AND p.epoca = d.epoca AND l.canal = 'fisica' GROUP BY 1, 2;

CREATE OR REPLACE VIEW gold.vw_mart_loja AS                 -- disponibilidade ao balcão
SELECT p.sku, c.nome AS clube, p.equipamento, p.modalidade, p.tamanho, p.tipo,
       CASE WHEN s.jogador_sk > 0 THEN j.nome END AS jogador, p.epoca, l.loja_id, l.nome AS local, l.canal, s.stock
FROM gold.vw_stock_atual s JOIN gold.dim_produto p USING (produto_sk) JOIN gold.dim_loja l USING (loja_sk)
JOIN gold.dim_clube c USING (clube_sk) JOIN gold.dim_jogador j USING (jogador_sk);

CREATE OR REPLACE VIEW gold.vw_mart_loja_estampagem AS      -- material de estampagem na loja e no armazém
SELECT m.sku, m.loja_sk, m.loja, m.stock_atual, m.ponto_encomenda,
       (SELECT f.stock_disponivel FROM gold.fact_inventario f JOIN gold.dim_loja l USING (loja_sk)
        WHERE l.canal = 'armazem' AND f.produto_sk = m.produto_sk ORDER BY f.data_sk DESC LIMIT 1) AS stock_armazem
FROM gold.mv_ponto_encomenda m;
