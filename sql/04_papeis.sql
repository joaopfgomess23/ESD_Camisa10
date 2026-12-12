-- Um utilizador do PostgreSQL por perfil de negócio, com acesso apenas ao seu data mart (RNF08)
SET client_min_messages = warning;

ALTER FUNCTION gold.data_ref() SECURITY DEFINER;   -- usada dentro das vistas pelos perfis

DO $$
DECLARE p TEXT;
BEGIN
    FOREACH p IN ARRAY ARRAY['perfil_inventario', 'perfil_marketing', 'perfil_executivo', 'perfil_loja'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = p) THEN
            EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', p, p);
        END IF;
        EXECUTE format('GRANT CONNECT ON DATABASE camisa10_dw TO %I', p);
        EXECUTE format('GRANT USAGE ON SCHEMA gold TO %I', p);
    END LOOP;
END $$;

GRANT SELECT ON gold.vw_mart_inventario, gold.vw_mart_inventario_previsoes, gold.vw_mart_inventario_vendas_semanais,
                gold.vw_mart_inventario_modelos, gold.vw_mart_inventario_alertas, gold.vw_mart_inventario_recomendacoes,
                gold.vw_mart_inventario_estampagem
      TO perfil_inventario;
GRANT SELECT ON gold.vw_mart_marketing, gold.vw_mart_marketing_alertas, gold.vw_mart_marketing_antecedencia
      TO perfil_marketing;
GRANT SELECT ON gold.vw_mart_executivo, gold.vw_mart_executivo_modelos, gold.vw_mart_executivo_deadstock,
                gold.vw_mart_executivo_rutura_diaria
      TO perfil_executivo;
GRANT SELECT ON gold.vw_mart_loja, gold.vw_mart_loja_estampagem TO perfil_loja;
