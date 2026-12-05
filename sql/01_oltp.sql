SET client_min_messages = warning;
-- Base de dados transacional simulada (camisa10_oltp) - Figura 3 do relatório
-- Lojas físicas, loja online e inventário. A tabela auditoria_alteracoes, preenchida por
-- triggers, permite a extração incremental (CDC, RF01 e RF02).

CREATE TABLE IF NOT EXISTS clube (
    clube_id   INT PRIMARY KEY,
    nome       VARCHAR(80) NOT NULL,
    liga       VARCHAR(60),
    pais       VARCHAR(60)
);

CREATE TABLE IF NOT EXISTS jogador (
    jogador_id VARCHAR(10) PRIMARY KEY,
    nome       VARCHAR(80) NOT NULL,
    numero     SMALLINT,
    posicao    VARCHAR(30),
    clube_id   INT REFERENCES clube
);

CREATE TABLE IF NOT EXISTS loja (
    loja_id    INT PRIMARY KEY,
    nome       VARCHAR(80) NOT NULL,
    canal      VARCHAR(20) NOT NULL,          -- fisica | armazem
    cidade     VARCHAR(60),
    pais       VARCHAR(60)
);

CREATE TABLE IF NOT EXISTS produto (
    sku         VARCHAR(30) PRIMARY KEY,
    clube_id    INT REFERENCES clube,
    jogador_id  VARCHAR(10) REFERENCES jogador,
    equipamento VARCHAR(20),                  -- Principal | Alternativo
    modalidade  VARCHAR(20),                  -- neutra | pre-estampada
    tamanho     VARCHAR(5),
    tipo        VARCHAR(20) NOT NULL,         -- camisola | material
    epoca       VARCHAR(7),
    custo       NUMERIC(10,2),
    preco       NUMERIC(10,2)
);

CREATE TABLE IF NOT EXISTS cliente (
    cliente_id UUID PRIMARY KEY,
    nome       VARCHAR(120),
    email      VARCHAR(120),
    telefone   VARCHAR(30),
    cidade     VARCHAR(60),
    pais       VARCHAR(60)
);

CREATE TABLE IF NOT EXISTS encomenda (
    encomenda_id   BIGINT PRIMARY KEY,
    data_hora      TIMESTAMPTZ NOT NULL,
    canal          VARCHAR(20) NOT NULL,      -- fisica | online
    loja_id        INT REFERENCES loja,
    cliente_id     UUID REFERENCES cliente,
    cidade_entrega VARCHAR(60),
    pais_entrega   VARCHAR(60),
    moeda          VARCHAR(3) DEFAULT 'EUR',
    taxa_cambio    NUMERIC(10,4) DEFAULT 1
);

CREATE TABLE IF NOT EXISTS linha_encomenda (
    encomenda_id         BIGINT REFERENCES encomenda,
    linha                SMALLINT,
    sku                  VARCHAR(30),         -- sem FK: a fonte pode trazer SKU inválidos (RF08)
    quantidade           INT,
    preco_unitario       NUMERIC(10,2),
    desconto             NUMERIC(10,2) DEFAULT 0,
    jogador_estampado_id VARCHAR(10) REFERENCES jogador,
    numero_estampado     SMALLINT,
    texto_estampagem     VARCHAR(40),
    PRIMARY KEY (encomenda_id, linha)
);

CREATE TABLE IF NOT EXISTS inventario (
    sku           VARCHAR(30) REFERENCES produto,
    loja_id       INT REFERENCES loja,
    quantidade    INT NOT NULL,
    atualizado_em TIMESTAMPTZ,
    PRIMARY KEY (sku, loja_id)
);

CREATE TABLE IF NOT EXISTS ajuste_inventario (
    ajuste_id  BIGSERIAL PRIMARY KEY,
    sku        VARCHAR(30) REFERENCES produto,
    loja_id    INT REFERENCES loja,
    data_hora  TIMESTAMPTZ NOT NULL,
    quantidade INT NOT NULL,
    motivo     VARCHAR(30)
);

CREATE TABLE IF NOT EXISTS auditoria_alteracoes (
    auditoria_id BIGSERIAL PRIMARY KEY,
    tabela       VARCHAR(40) NOT NULL,
    operacao     CHAR(1) NOT NULL,             -- I | U | D
    chave        VARCHAR(80) NOT NULL,
    dados        JSONB NOT NULL,
    data_hora    TIMESTAMPTZ NOT NULL
);

-- O gerador do histórico define app.agora para que a auditoria registe a data simulada;
-- em funcionamento normal usa-se a hora atual.
CREATE OR REPLACE FUNCTION fn_auditoria() RETURNS trigger AS $$
DECLARE
    reg   RECORD;
    k     TEXT;
    agora TIMESTAMPTZ;
BEGIN
    IF TG_OP = 'DELETE' THEN reg := OLD; ELSE reg := NEW; END IF;
    -- data da alteração: a do próprio registo quando existe (o gerador do histórico usa datas
    -- simuladas); nas linhas de encomenda, a da encomenda; caso contrário, a hora atual
    IF TG_OP = 'DELETE' THEN          -- num registo apagado, a data é a da operação
        agora := COALESCE(NULLIF(current_setting('app.agora', true), '')::timestamptz, now());
    ELSE agora := COALESCE(
        (to_jsonb(reg) ->> 'atualizado_em')::timestamptz,
        (to_jsonb(reg) ->> 'data_hora')::timestamptz,
        CASE WHEN TG_TABLE_NAME = 'linha_encomenda'
             THEN (SELECT e.data_hora FROM encomenda e WHERE e.encomenda_id = (to_jsonb(reg) ->> 'encomenda_id')::bigint) END,
        NULLIF(current_setting('app.agora', true), '')::timestamptz,
        now());
    END IF;
    k := CASE TG_TABLE_NAME
        WHEN 'linha_encomenda' THEN (to_jsonb(reg) ->> 'encomenda_id') || '|' || (to_jsonb(reg) ->> 'linha')
        WHEN 'inventario'      THEN (to_jsonb(reg) ->> 'sku') || '|' || (to_jsonb(reg) ->> 'loja_id')
        ELSE (to_jsonb(reg) ->> TG_ARGV[0]) END;
    INSERT INTO auditoria_alteracoes (tabela, operacao, chave, dados, data_hora)
    VALUES (TG_TABLE_NAME, left(TG_OP, 1), k, to_jsonb(reg), agora);
    RETURN NULL;
END $$ LANGUAGE plpgsql;

DO $$
DECLARE t TEXT[];
BEGIN
    FOREACH t SLICE 1 IN ARRAY ARRAY[
        ['clube','clube_id'], ['jogador','jogador_id'], ['loja','loja_id'], ['produto','sku'],
        ['encomenda','encomenda_id'], ['linha_encomenda','-'], ['inventario','-'],
        ['ajuste_inventario','ajuste_id']]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_auditoria ON %I', t[1]);
        EXECUTE format('CREATE TRIGGER trg_auditoria AFTER INSERT OR UPDATE OR DELETE ON %I '
                       'FOR EACH ROW EXECUTE FUNCTION fn_auditoria(%L)', t[1], t[2]);
    END LOOP;
END $$;

-- Utilizador só de leitura usado pela extração (RNF04)
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'extracao_leitura') THEN
        CREATE ROLE extracao_leitura LOGIN PASSWORD 'extracao';
    END IF;
END $$;
GRANT SELECT ON auditoria_alteracoes TO extracao_leitura;
