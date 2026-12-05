SET client_min_messages = warning;
-- Base de dados analítica (camisa10_dw): schemas controlo, bronze, silver e gold (RNF12)
-- Figuras 4, 5, 6 e 10 do relatório.

CREATE SCHEMA IF NOT EXISTS controlo;
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- ---------------------------------------------------------------- controlo
CREATE TABLE IF NOT EXISTS controlo.execucoes (
    execucao_id         BIGSERIAL PRIMARY KEY,
    processo            VARCHAR(60) NOT NULL,
    inicio              TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    fim                 TIMESTAMPTZ,
    registos_lidos      INT DEFAULT 0,
    registos_corrigidos INT DEFAULT 0,
    registos_rejeitados INT DEFAULT 0,
    marca_agua          VARCHAR(60),
    estado              VARCHAR(10) DEFAULT 'a correr',   -- a correr | sucesso | aviso | erro
    detalhe             TEXT
);
CREATE INDEX IF NOT EXISTS ix_exec_proc ON controlo.execucoes (processo, execucao_id);

-- ---------------------------------------------------------------- bronze (dados tal como chegam)
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['vendas_cdc','inventario_cdc','produtos_cdc'] LOOP
        EXECUTE format('CREATE TABLE IF NOT EXISTS bronze.%I (
            id BIGSERIAL PRIMARY KEY, auditoria_id BIGINT UNIQUE, tabela VARCHAR(40),
            operacao CHAR(1), registo JSONB, data_alteracao TIMESTAMPTZ,
            data_ingestao TIMESTAMPTZ DEFAULT now(),
            execucao_id BIGINT REFERENCES controlo.execucoes)', t);
        EXECUTE format('CREATE INDEX IF NOT EXISTS %I ON bronze.%I (execucao_id)', 'ix_' || t || '_exec', t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['eventos_navegacao','mencoes','opinioes','google_trends','catalogo_oficial'] LOOP
        EXECUTE format('CREATE TABLE IF NOT EXISTS bronze.%I (
            id BIGSERIAL PRIMARY KEY, payload JSONB NOT NULL,
            data_ingestao TIMESTAMPTZ DEFAULT now(),
            execucao_id BIGINT REFERENCES controlo.execucoes)', t);
        EXECUTE format('CREATE INDEX IF NOT EXISTS %I ON bronze.%I (execucao_id)', 'ix_' || t || '_exec', t);
    END LOOP;
END $$;

-- ---------------------------------------------------------------- silver: referência e correspondência
CREATE TABLE IF NOT EXISTS silver.clubes (
    clube_id INT PRIMARY KEY, nome VARCHAR(80), liga VARCHAR(60), pais VARCHAR(60), execucao_id BIGINT);
CREATE TABLE IF NOT EXISTS silver.jogadores (
    jogador_id VARCHAR(10) PRIMARY KEY, nome VARCHAR(80), numero SMALLINT, posicao VARCHAR(30),
    clube_id INT, execucao_id BIGINT);
CREATE TABLE IF NOT EXISTS silver.lojas (
    loja_id INT PRIMARY KEY, nome VARCHAR(80), canal VARCHAR(20), cidade VARCHAR(60), pais VARCHAR(60), execucao_id BIGINT);
CREATE TABLE IF NOT EXISTS silver.produtos (
    sku VARCHAR(30) PRIMARY KEY, clube_id INT, jogador_id VARCHAR(10), equipamento VARCHAR(20),
    modalidade VARCHAR(20), tamanho VARCHAR(5), tipo VARCHAR(20), epoca VARCHAR(7),
    custo NUMERIC(10,2), preco NUMERIC(10,2), execucao_id BIGINT);
CREATE TABLE IF NOT EXISTS silver.map_clubes (grafia VARCHAR(80) PRIMARY KEY, clube_id INT NOT NULL);
CREATE TABLE IF NOT EXISTS silver.map_jogadores (grafia VARCHAR(80) PRIMARY KEY, jogador_id VARCHAR(10) NOT NULL);
CREATE TABLE IF NOT EXISTS silver.map_tamanhos (grafia VARCHAR(20) PRIMARY KEY, tamanho VARCHAR(5) NOT NULL);
-- padrão de expressão regular para encontrar uma grafia como palavra inteira (ou hashtag) num texto
CREATE OR REPLACE FUNCTION silver.re_palavra(g TEXT) RETURNS TEXT IMMUTABLE LANGUAGE sql AS $$
    SELECT '(^|[^[:alnum:]_])#?' || regexp_replace(g, '([.^$*+?()\[\]{}|\\])', '\\\1', 'g') || '($|[^[:alnum:]_])'
$$;
-- termos reais do Google Trends -> clube ou jogador do catálogo (ver comum/catalogo.py)
CREATE TABLE IF NOT EXISTS silver.map_termos_trends (termo VARCHAR(80) PRIMARY KEY, clube_id INT, jogador_id VARCHAR(10));

CREATE TABLE IF NOT EXISTS silver.quarentena (
    quarentena_id BIGSERIAL PRIMARY KEY, fonte VARCHAR(40), registo JSONB, motivo VARCHAR(120),
    data_hora TIMESTAMPTZ DEFAULT now(), execucao_id BIGINT);

-- ---------------------------------------------------------------- silver: eventos
CREATE TABLE IF NOT EXISTS silver.vendas (
    encomenda_id BIGINT, linha SMALLINT, data_hora TIMESTAMPTZ, canal VARCHAR(20), sku VARCHAR(30), loja_id INT,
    cidade_entrega VARCHAR(60), pais_entrega VARCHAR(60), quantidade INT, valor_bruto NUMERIC(12,2),
    desconto NUMERIC(12,2), jogador_estampado_id VARCHAR(10), personalizada BOOLEAN,
    cliente_pseudo VARCHAR(64), execucao_id BIGINT, PRIMARY KEY (encomenda_id, linha));
CREATE INDEX IF NOT EXISTS ix_svendas_dh ON silver.vendas (data_hora);

CREATE TABLE IF NOT EXISTS silver.stock_historico (
    sku VARCHAR(30), loja_id INT, valido_de TIMESTAMPTZ, valido_ate TIMESTAMPTZ, quantidade INT,
    execucao_id BIGINT, PRIMARY KEY (sku, loja_id, valido_de));
CREATE INDEX IF NOT EXISTS ix_stock_aberto ON silver.stock_historico (sku, loja_id) WHERE valido_ate IS NULL;

CREATE TABLE IF NOT EXISTS silver.ajustes_inventario (
    ajuste_id BIGINT PRIMARY KEY, sku VARCHAR(30), loja_id INT, data_hora TIMESTAMPTZ, quantidade INT,
    motivo VARCHAR(30), execucao_id BIGINT);

CREATE TABLE IF NOT EXISTS silver.eventos_navegacao (
    evento_id VARCHAR(40) PRIMARY KEY, data_hora TIMESTAMPTZ, tipo VARCHAR(20), sessao VARCHAR(20),
    sku VARCHAR(30), termo_pesquisa VARCHAR(80), clube_id INT, jogador_id VARCHAR(10),
    cidade VARCHAR(60), pais VARCHAR(60), execucao_id BIGINT);
CREATE INDEX IF NOT EXISTS ix_snav_dh ON silver.eventos_navegacao (data_hora);

CREATE TABLE IF NOT EXISTS silver.mencoes (
    mencao_id VARCHAR(40) PRIMARY KEY, data_hora TIMESTAMPTZ, plataforma VARCHAR(20), lingua VARCHAR(5),
    texto TEXT, sentimento VARCHAR(10), origem_sentimento VARCHAR(15), execucao_id BIGINT);
CREATE INDEX IF NOT EXISTS ix_smen_dh ON silver.mencoes (data_hora);
CREATE INDEX IF NOT EXISTS ix_smen_pend ON silver.mencoes (mencao_id) WHERE sentimento IS NULL;
CREATE TABLE IF NOT EXISTS silver.mencoes_entidades (
    mencao_id VARCHAR(40), ordem SMALLINT, clube_id INT, jogador_id VARCHAR(10),
    PRIMARY KEY (mencao_id, ordem));

CREATE TABLE IF NOT EXISTS silver.opinioes (
    opiniao_id VARCHAR(40) PRIMARY KEY, data_hora TIMESTAMPTZ, sku VARCHAR(30), classificacao SMALLINT,
    lingua VARCHAR(5), texto TEXT, sentimento VARCHAR(10), origem_sentimento VARCHAR(15), execucao_id BIGINT);

CREATE TABLE IF NOT EXISTS silver.google_trends (
    termo VARCHAR(80), data_hora TIMESTAMPTZ, indice SMALLINT, clube_id INT, jogador_id VARCHAR(10),
    execucao_id BIGINT, PRIMARY KEY (termo, data_hora));

-- ---------------------------------------------------------------- gold: dimensões
CREATE TABLE IF NOT EXISTS gold.dim_data (
    data_sk INT PRIMARY KEY, data DATE UNIQUE, dia_semana SMALLINT, nome_dia VARCHAR(15),
    semana SMALLINT,            -- semana da época (1 = semana de 1 de julho)
    mes SMALLINT, nome_mes VARCHAR(15), ano SMALLINT, epoca VARCHAR(7));
CREATE TABLE IF NOT EXISTS gold.dim_hora (hora_sk SMALLINT PRIMARY KEY, hora SMALLINT, periodo VARCHAR(15));
CREATE TABLE IF NOT EXISTS gold.dim_produto (
    produto_sk SERIAL PRIMARY KEY, sku VARCHAR(30) UNIQUE, equipamento VARCHAR(20), modalidade VARCHAR(20),
    tamanho VARCHAR(5), tipo VARCHAR(20), epoca VARCHAR(7), custo NUMERIC(10,2), preco NUMERIC(10,2));
CREATE TABLE IF NOT EXISTS gold.dim_clube (
    clube_sk SERIAL PRIMARY KEY, clube_id INT UNIQUE, nome VARCHAR(80), liga VARCHAR(60), pais VARCHAR(60));
CREATE TABLE IF NOT EXISTS gold.dim_jogador (
    jogador_sk SERIAL PRIMARY KEY, jogador_id VARCHAR(10), nome VARCHAR(80), numero SMALLINT,
    posicao VARCHAR(30), clube VARCHAR(80), data_inicio DATE, data_fim DATE, atual BOOLEAN);
CREATE INDEX IF NOT EXISTS ix_djog ON gold.dim_jogador (jogador_id, data_inicio);
CREATE TABLE IF NOT EXISTS gold.dim_loja (
    loja_sk SERIAL PRIMARY KEY, loja_id INT, nome VARCHAR(80), canal VARCHAR(20), cidade VARCHAR(60),
    pais VARCHAR(60), UNIQUE (loja_id, canal, cidade));

-- ---------------------------------------------------------------- gold: factos
CREATE TABLE IF NOT EXISTS gold.fact_vendas (
    numero_encomenda BIGINT, linha SMALLINT,
    data_sk INT, hora_sk SMALLINT, produto_sk INT, loja_sk INT, clube_sk INT, jogador_sk INT,
    personalizada BOOLEAN, quantidade INT, valor_bruto NUMERIC(12,2), desconto NUMERIC(12,2),
    valor_liquido NUMERIC(12,2), custo NUMERIC(12,2), execucao_id BIGINT,
    PRIMARY KEY (numero_encomenda, linha));
CREATE INDEX IF NOT EXISTS ix_fv_data ON gold.fact_vendas (data_sk);

CREATE TABLE IF NOT EXISTS gold.fact_inventario (
    data_sk INT, produto_sk INT, loja_sk INT, clube_sk INT, jogador_sk INT,
    stock_disponivel INT, quantidade_ajustada INT, horas_sem_stock NUMERIC(4,1), execucao_id BIGINT,
    PRIMARY KEY (data_sk, produto_sk, loja_sk));

CREATE TABLE IF NOT EXISTS gold.fact_interesse_procura (
    data_sk INT, hora_sk SMALLINT, clube_sk INT, jogador_sk INT,
    pesquisas INT DEFAULT 0, visualizacoes INT DEFAULT 0, adicoes_carrinho INT DEFAULT 0, abandonos_carrinho INT DEFAULT 0,
    mencoes_positivas INT DEFAULT 0, mencoes_neutras INT DEFAULT 0, mencoes_negativas INT DEFAULT 0,
    opinioes_positivas INT DEFAULT 0, opinioes_neutras INT DEFAULT 0, opinioes_negativas INT DEFAULT 0,
    indice_google_trends NUMERIC(5,1), execucao_id BIGINT,
    PRIMARY KEY (data_sk, hora_sk, clube_sk, jogador_sk));

-- ---------------------------------------------------------------- gold: resultados analíticos (5.3.5)
CREATE TABLE IF NOT EXISTS gold.analise_previsoes_compras (
    previsao_id BIGSERIAL PRIMARY KEY, data_previsao DATE, clube_sk INT, modalidade VARCHAR(20),
    semana_inicio DATE, horizonte SMALLINT, modelo VARCHAR(20), quantidade_prevista NUMERIC(10,1),
    ic_inferior NUMERIC(10,1), ic_superior NUMERIC(10,1), execucao_id BIGINT,
    UNIQUE (data_previsao, clube_sk, modalidade, semana_inicio));

CREATE TABLE IF NOT EXISTS gold.analise_alertas_tendencias (
    alerta_id BIGSERIAL PRIMARY KEY, tipo VARCHAR(30), estado VARCHAR(10),       -- aberto | fechado
    aberto_em TIMESTAMPTZ, atualizado_em TIMESTAMPTZ, fechado_em TIMESTAMPTZ,
    clube_sk INT, jogador_sk INT, produto_sk INT, loja_sk INT,
    valor NUMERIC(12,2), limiar NUMERIC(12,2), sinal_origem VARCHAR(30), acao VARCHAR(40),
    detalhe JSONB, execucao_id BIGINT);
CREATE INDEX IF NOT EXISTS ix_alertas_abertos ON gold.analise_alertas_tendencias (tipo, estado);

CREATE TABLE IF NOT EXISTS gold.analise_avaliacao_modelos (
    avaliacao_id BIGSERIAL PRIMARY KEY, data_avaliacao DATE, clube_sk INT, modalidade VARCHAR(20),
    modelo VARCHAR(20), horizonte SMALLINT, inicio_validacao DATE, fim_validacao DATE,
    mae NUMERIC(10,2), rmse NUMERIC(10,2), wape NUMERIC(6,4), escolhido BOOLEAN, ordens VARCHAR(40),
    execucao_id BIGINT);

-- índices de apoio à transformação
CREATE INDEX IF NOT EXISTS ix_vcdc_enc ON bronze.vendas_cdc (tabela, (registo->>'encomenda_id'));
CREATE INDEX IF NOT EXISTS ix_sjog_clube ON silver.jogadores (clube_id);
