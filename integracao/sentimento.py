"""Classificação de sentimento das menções e opiniões (RF10), com um modelo multilingue
pré-treinado da biblioteca transformers (cardiffnlp/twitter-xlm-roberta-base-sentiment).

Classifica, em lotes, os registos da camada Silver ainda sem sentimento. Se a biblioteca ou o
modelo não estiverem disponíveis, usa uma alternativa simples e regista-o na execução:
nas opiniões, a classificação de 1 a 5 estrelas; nas menções, a etiqueta do gerador.
"""
from integracao.db import Execucao, log

ETIQUETAS = {'negative': 'negativo', 'neutral': 'neutro', 'positive': 'positivo',
             'LABEL_0': 'negativo', 'LABEL_1': 'neutro', 'LABEL_2': 'positivo'}
_modelo = None


def _classificador():
    global _modelo
    if _modelo is None:
        try:
            from transformers import pipeline
            from comum import config
            _modelo = pipeline('sentiment-analysis', model=config.MODELO_SENTIMENTO, tokenizer=config.MODELO_SENTIMENTO,
                               truncation=True, max_length=128)
        except Exception as e:     # biblioteca ou modelo indisponível
            log.warning('modelo de sentimento indisponível (%s): é usada a alternativa simples', e)
            _modelo = False
    return _modelo


def classificar(con, limite=50_000, lote=64):
    with Execucao(con, 'transformacao:sentimento') as ex:
        c = ex.cur
        modelo = _classificador()
        origem = 'modelo' if modelo else 'alternativa'
        for tabela, chave in (('opinioes', 'opiniao_id'), ('mencoes', 'mencao_id')):
            c.execute(f"SELECT {chave}, texto FROM silver.{tabela} WHERE sentimento IS NULL ORDER BY data_hora DESC LIMIT %s",
                      (limite,))
            pendentes = c.fetchall()
            ex.lidos += len(pendentes)
            if modelo:
                for i in range(0, len(pendentes), lote):
                    bloco = pendentes[i:i + lote]
                    res = modelo([t or '' for _, t in bloco], batch_size=lote)
                    c.executemany(f"UPDATE silver.{tabela} SET sentimento = %s, origem_sentimento = 'modelo' WHERE {chave} = %s",
                                  [(ETIQUETAS.get(r['label'], 'neutro'), k) for (k, _), r in zip(bloco, res)])
            elif tabela == 'opinioes':
                c.execute("""UPDATE silver.opinioes SET origem_sentimento = 'classificacao',
                             sentimento = CASE WHEN classificacao >= 4 THEN 'positivo' WHEN classificacao = 3 THEN 'neutro'
                                               ELSE 'negativo' END WHERE sentimento IS NULL""")
            else:
                c.execute("""UPDATE silver.mencoes m SET origem_sentimento = 'gerador', sentimento = b.payload->>'_sentimento_gerado'
                             FROM bronze.mencoes b WHERE b.payload->>'mencao_id' = m.mencao_id AND m.sentimento IS NULL""")
        ex.detalhe = f'origem: {origem}'
