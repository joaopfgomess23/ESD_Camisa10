"""Alertas (ponto 7.3 do relatório), gravados em gold.analise_alertas_tendencias.

Os alertas funcionam por episódio (RNF14): abrem quando a condição se cumpre, mantêm-se
abertos (atualizados com o valor mais alto) enquanto ela se mantiver e fecham quando deixa de
se verificar. Cada alerta guarda o valor, o limiar e o sinal que o originou (RNF15).
"""
from datetime import date, datetime, timedelta, timezone

from psycopg2.extras import Json

from integracao.db import Execucao

LIMIAR_INDICE = 0.40
VOLUME_MINIMO = 20
LIMIAR_NEGATIVO = 0.50
LIMIAR_Z = 3.0
COBERTURA_DIAS = 10
RITMO_MINIMO = 0.5      # un./dia: abaixo disto, uma ou duas unidades na loja chegam (RNF14)
LOTE_CAMISOLAS, LOTE_MATERIAL = 50, 100


def _episodio(c, tipo, chave, ativo, momento, valor, limiar, sinal, acao, detalhe, execucao_id):
    """Abre, atualiza ou fecha o alerta de um tipo para uma entidade (clube, jogador, artigo, local)."""
    cl, jo, pr, lo = chave
    c.execute("""SELECT alerta_id, valor FROM gold.analise_alertas_tendencias WHERE tipo = %s AND estado = 'aberto'
                 AND clube_sk IS NOT DISTINCT FROM %s AND jogador_sk IS NOT DISTINCT FROM %s
                 AND produto_sk IS NOT DISTINCT FROM %s AND loja_sk IS NOT DISTINCT FROM %s""", (tipo, cl, jo, pr, lo))
    r = c.fetchone()
    if ativo and not r:
        c.execute("""INSERT INTO gold.analise_alertas_tendencias (tipo, estado, aberto_em, atualizado_em, clube_sk,
                     jogador_sk, produto_sk, loja_sk, valor, limiar, sinal_origem, acao, detalhe, execucao_id)
                     VALUES (%s, 'aberto', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                  (tipo, momento, momento, cl, jo, pr, lo, valor, limiar, sinal, acao, Json(detalhe), execucao_id))
        return 'aberto'
    if ativo and r:
        c.execute("""UPDATE gold.analise_alertas_tendencias SET atualizado_em = %s, valor = greatest(valor, %s),
                     acao = %s, detalhe = %s WHERE alerta_id = %s""", (momento, valor, acao, Json(detalhe), r[0]))
        return 'atualizado'
    if not ativo and r:
        c.execute("""UPDATE gold.analise_alertas_tendencias SET estado = 'fechado', fechado_em = %s
                     WHERE alerta_id = %s""", (momento, r[0]))
        return 'fechado'
    return None


def interesse_horario(con, hora):
    """Índice composto da hora que terminou (RF14), por clube e por jogador.

    I = 0,50 × Δ pesquisas + 0,30 × Δ navegação + 0,20 × Δ menções positivas, em que cada Δ
    compara a hora com a média da mesma hora nos 7 dias anteriores.
    """
    with Execucao(con, 'analise:alertas_interesse') as ex:
        c = ex.cur
        c.execute("""
            WITH f AS (
              SELECT (d.data + make_interval(hours => f.hora_sk)) AS h, f.clube_sk,
                     CASE WHEN f.jogador_sk > 0 THEN j.jogador_id ELSE '-' END AS jogador_id, f.pesquisas,
                     f.visualizacoes + f.adicoes_carrinho AS navegacao, f.mencoes_positivas,
                     f.mencoes_positivas + f.mencoes_neutras + f.mencoes_negativas AS mencoes, f.mencoes_negativas,
                     f.pesquisas + f.visualizacoes + f.adicoes_carrinho + f.abandonos_carrinho
                       + f.mencoes_positivas + f.mencoes_neutras + f.mencoes_negativas AS volume
              FROM gold.fact_interesse_procura f JOIN gold.dim_data d USING (data_sk)
              JOIN gold.dim_jogador j USING (jogador_sk)
              WHERE d.data BETWEEN %(h)s::date - 7 AND %(h)s::date AND f.hora_sk = extract(hour FROM %(h)s::timestamp)),
            ent AS (   -- clubes (todos os sinais do clube) e jogadores (agregados pela chave da fonte)
              SELECT h, clube_sk, -2 AS jsk, '-' AS jogador_id, sum(pesquisas) p, sum(navegacao) n, sum(mencoes_positivas) mp,
                     sum(mencoes) m, sum(mencoes_negativas) mn, sum(volume) vol FROM f GROUP BY 1, 2
              UNION ALL
              SELECT h, NULL, NULL, jogador_id, sum(pesquisas), sum(navegacao), sum(mencoes_positivas), sum(mencoes),
                     sum(mencoes_negativas), sum(volume) FROM f WHERE jogador_id <> '-' GROUP BY 1, 4),
            cmp AS (
              SELECT a.*, b.bp, b.bn, b.bmp FROM ent a
              JOIN (SELECT clube_sk, jogador_id, avg(p) bp, avg(n) bn, avg(mp) bmp FROM ent
                    WHERE h < %(h)s::timestamp GROUP BY 1, 2) b
                ON b.jogador_id = a.jogador_id AND b.clube_sk IS NOT DISTINCT FROM a.clube_sk
              WHERE a.h = %(h)s::timestamp)
            SELECT clube_sk, jogador_id, vol, m, mn,
                   p / greatest(bp, 1) - 1, n / greatest(bn, 1) - 1, mp / greatest(bmp, 1) - 1
            FROM cmp""", {'h': hora.replace(tzinfo=None)})
        linhas = c.fetchall()
        ex.lidos = len(linhas)
        eventos = {}
        for clube_sk, jid, vol, m, mn, dp, dn, dm in linhas:
            dp, dn, dm = float(dp), float(dn), float(dm)
            indice = 0.5 * dp + 0.3 * dn + 0.2 * dm
            contrib = {'pesquisas': 0.5 * dp, 'navegação': 0.3 * dn, 'redes sociais': 0.2 * dm}
            sinal = max(contrib, key=contrib.get)
            neg = (mn / m) if m else 0
            ativo = indice >= LIMIAR_INDICE and vol >= VOLUME_MINIMO
            if jid != '-':
                c.execute("""SELECT dj.jogador_sk, dc.clube_sk FROM gold.dim_jogador dj JOIN gold.dim_clube dc ON dc.nome = dj.clube
                             WHERE dj.jogador_id = %s AND dj.atual""", (jid,))
                jsk, clube_sk = c.fetchone()
            else:
                jsk = -2
            det = {'indice': round(indice, 3), 'volume': int(vol), 'perc_negativas': round(float(neg), 3),
                   'variacoes': {k: round(v, 3) for k, v in contrib.items()}, 'hora': hora.isoformat()}
            for tipo, cond in (('oportunidade', ativo and neg < LIMIAR_NEGATIVO),
                               ('interesse_negativo', ativo and neg >= LIMIAR_NEGATIVO)):
                r = _episodio(c, tipo, (clube_sk, jsk, None, None), cond, hora, round(indice, 3), LIMIAR_INDICE,
                              sinal, 'Reforçar campanha' if tipo == 'oportunidade' else 'Avaliar sentimento',
                              det, ex.id)
                if r:
                    eventos[r] = eventos.get(r, 0) + 1
        ex.detalhe = str(eventos)


def extraordinarias(con, dia):
    """Vendas ou interesse de um dia face ao mesmo dia da semana nas 8 semanas anteriores (RF15)."""
    with Execucao(con, 'analise:alertas_extraordinarias') as ex:
        c = ex.cur
        c.execute("""
            WITH dias AS (SELECT data_sk, data FROM gold.dim_data
                          WHERE data = %(d)s OR (data < %(d)s AND data >= %(d)s::date - 56 AND extract(isodow FROM data) = extract(isodow FROM %(d)s::date))),
            v AS (SELECT dd.data, c.clube_sk, coalesce(sum(f.quantidade), 0) AS x FROM dias dd CROSS JOIN gold.dim_clube c
                  LEFT JOIN gold.fact_vendas f ON f.data_sk = dd.data_sk AND f.clube_sk = c.clube_sk
                  WHERE c.clube_sk > 0 GROUP BY 1, 2),
            i AS (SELECT dd.data, c.clube_sk, coalesce(sum(f.pesquisas + f.visualizacoes + f.mencoes_positivas + f.mencoes_neutras + f.mencoes_negativas), 0) AS x
                  FROM dias dd CROSS JOIN gold.dim_clube c
                  LEFT JOIN gold.fact_interesse_procura f ON f.data_sk = dd.data_sk AND f.clube_sk = c.clube_sk
                  WHERE c.clube_sk > 0 GROUP BY 1, 2),
            s AS (SELECT 'vendas' AS sinal, * FROM v UNION ALL SELECT 'interesse', * FROM i)
            SELECT sinal, clube_sk, max(x) FILTER (WHERE data = %(d)s) AS hoje,
                   avg(x) FILTER (WHERE data < %(d)s) AS media, stddev_samp(x) FILTER (WHERE data < %(d)s) AS dp
            FROM s GROUP BY 1, 2""", {'d': dia})
        n = 0
        for sinal, clube_sk, hoje, media, dp in c.fetchall():
            ex.lidos += 1
            if dp is None or hoje is None:
                continue
            z = (float(hoje) - float(media)) / max(float(dp), 1.0)
            ativo = abs(z) > LIMIAR_Z
            momento = datetime.combine(dia, datetime.min.time(), timezone.utc) + timedelta(days=1)
            r = _episodio(c, 'situacao_extraordinaria', (clube_sk, -2, None, None), ativo, momento, round(z, 2),
                          LIMIAR_Z, sinal, 'Investigar causa' if z > 0 else 'Investigar quebra',
                          {'dia': dia.isoformat(), 'valor': float(hoje), 'media': round(float(media), 1),
                           'desvio_padrao': round(float(dp), 1), 'z': round(z, 2), 'sentido': 'pico' if z > 0 else 'queda'},
                          ex.id)
            n += r == 'aberto'
        ex.detalhe = f'{n} alertas novos'


def rutura(con, dia):
    """Risco de rutura por artigo e local (RF19): aceleração positiva e cobertura inferior a 10 dias."""
    with Execucao(con, 'analise:alertas_rutura') as ex:
        c = ex.cur
        c.execute("SET LOCAL analise.data_ref = %s", (dia.isoformat(),))
        c.execute("""
            WITH stock AS (
              SELECT f.produto_sk, f.loja_sk, f.clube_sk, f.jogador_sk, f.stock_disponivel, l.canal
              FROM gold.fact_inventario f JOIN gold.dim_loja l USING (loja_sk) JOIN gold.dim_produto p USING (produto_sk)
              JOIN gold.dim_data d USING (data_sk)
              WHERE d.data = %(d)s AND p.tipo = 'camisola' AND p.epoca = d.epoca),
            ritmo AS (   -- vendas diárias (7 dias) no local; as online contam no armazém
              SELECT f.produto_sk, CASE WHEN l.canal = 'online' THEN (SELECT loja_sk FROM gold.dim_loja WHERE canal = 'armazem' LIMIT 1)
                                        ELSE f.loja_sk END AS loja_sk, sum(f.quantidade) / 7.0 AS media
              FROM gold.fact_vendas f JOIN gold.dim_loja l USING (loja_sk) JOIN gold.dim_data d USING (data_sk)
              WHERE d.data BETWEEN %(d)s::date - 6 AND %(d)s GROUP BY 1, 2),
            grupo AS (   -- crescimento e aceleração do clube, modalidade e jogador do artigo
              SELECT DISTINCT ON (p.produto_sk) p.produto_sk, g.crescimento_7d, g.aceleracao_7d
              FROM gold.dim_produto p JOIN gold.vw_crescimento_procura g ON g.produto_sk = p.produto_sk AND g.nivel = 'artigo'
              WHERE g.data = %(d)s ORDER BY p.produto_sk)
            SELECT s.produto_sk, s.loja_sk, s.clube_sk, s.jogador_sk, s.canal, s.stock_disponivel, r.media,
                   coalesce(gc.crescimento_7d, 0), coalesce(gc.aceleracao_7d, 0),
                   (SELECT stock_disponivel FROM stock a WHERE a.produto_sk = s.produto_sk AND a.canal = 'armazem') AS armazem
            FROM stock s JOIN ritmo r USING (produto_sk, loja_sk) LEFT JOIN grupo gc USING (produto_sk)
            WHERE r.media > 0""", {'d': dia})
        momento = datetime.combine(dia, datetime.min.time(), timezone.utc) + timedelta(days=1)
        n = 0
        for prod, loja, clube, jog, canal, stock, media, cresc, acel, armazem in c.fetchall():
            ex.lidos += 1
            ritmo = float(media) * (1 + max(0.0, float(cresc)))
            cobertura = stock / ritmo
            ativo = float(acel) > 0 and cobertura < COBERTURA_DIAS and ritmo >= RITMO_MINIMO
            if canal == 'armazem':
                acao = 'Comprar'                      # loja online: o stock já é o do armazém
            else:
                acao = 'Repor (armazém)' if (armazem or 0) >= ritmo * COBERTURA_DIAS else 'Comprar'
            r = _episodio(c, 'risco_rutura', (clube, jog, prod, loja), ativo, momento, round(cobertura, 1),
                          COBERTURA_DIAS, 'vendas', acao,
                          {'stock': stock, 'ritmo_dia': round(ritmo, 2), 'crescimento': round(float(cresc), 3),
                           'aceleracao': round(float(acel), 3), 'local': 'Online' if canal == 'armazem' else None},
                          ex.id)
            n += r == 'aberto'
        ex.detalhe = f'{n} alertas novos'


def deadstock(con, dia):
    """Risco de deadstock (RF20), a partir de 1 de abril: stock acima da procura estimada até 31 de maio."""
    with Execucao(con, 'analise:alertas_deadstock') as ex:
        if not (4 <= dia.month <= 5):
            ex.detalhe = 'fora do período (abril e maio)'
            return
        c = ex.cur
        fim_epoca = date(dia.year, 5, 31)
        c.execute("SET LOCAL analise.data_ref = %s", (dia.isoformat(),))
        c.execute("""
            WITH dias_validos AS (   -- exclui os dias em que o artigo esteve mais de 12 horas esgotado no armazém
              SELECT f.produto_sk, d.data_sk FROM gold.fact_inventario f JOIN gold.dim_data d USING (data_sk)
              JOIN gold.dim_loja l USING (loja_sk)
              WHERE l.canal = 'armazem' AND d.data BETWEEN %(d)s::date - 27 AND %(d)s AND f.horas_sem_stock <= 12),
            ritmo AS (
              SELECT v.produto_sk, sum(f.quantidade)::numeric / count(DISTINCT v.data_sk) AS media
              FROM dias_validos v LEFT JOIN gold.fact_vendas f ON f.produto_sk = v.produto_sk AND f.data_sk = v.data_sk
              GROUP BY 1),
            stock AS (
              SELECT f.produto_sk, max(f.clube_sk) AS clube_sk, max(f.jogador_sk) AS jogador_sk, sum(f.stock_disponivel) AS s
              FROM gold.fact_inventario f JOIN gold.dim_data d USING (data_sk) JOIN gold.dim_produto p USING (produto_sk)
              WHERE d.data = %(d)s AND p.tipo = 'camisola' AND p.epoca = d.epoca GROUP BY 1),
            cresc AS (SELECT produto_sk, crescimento_7d FROM gold.vw_crescimento_procura
                      WHERE nivel = 'artigo' AND data = %(d)s)
            SELECT s.produto_sk, s.clube_sk, s.jogador_sk, s.s, coalesce(r.media, 0), coalesce(c.crescimento_7d, 0)
            FROM stock s LEFT JOIN ritmo r USING (produto_sk) LEFT JOIN cresc c USING (produto_sk)""", {'d': dia})
        momento = datetime.combine(dia, datetime.min.time(), timezone.utc) + timedelta(days=1)
        restantes = (fim_epoca - dia).days
        n = 0
        for prod, clube, jog, stock, media, cresc in c.fetchall():
            ex.lidos += 1
            procura = float(media) * restantes
            excesso = stock - procura
            ativo = excesso > 0 and float(cresc) < 0 and stock >= 10
            r = _episodio(c, 'risco_deadstock', (clube, jog, prod, None), ativo, momento, round(excesso, 0), 0,
                          'vendas', 'Promoção ou transferência entre lojas',
                          {'stock_rede': stock, 'ritmo_dia': round(float(media), 2), 'dias_ate_fim': restantes,
                           'procura_estimada': round(procura, 0), 'crescimento': round(float(cresc), 3)}, ex.id)
            n += r == 'aberto'
        ex.detalhe = f'{n} alertas novos'


def estampagem(con, dia):
    """Material de estampagem abaixo do ponto de encomenda (RF22)."""
    with Execucao(con, 'analise:alertas_estampagem') as ex:
        c = ex.cur
        c.execute("""SELECT m.produto_sk, m.loja_sk, m.stock_atual, m.ponto_encomenda,
                            (SELECT f.stock_disponivel FROM gold.fact_inventario f JOIN gold.dim_loja l USING (loja_sk)
                             WHERE l.canal = 'armazem' AND f.produto_sk = m.produto_sk
                             ORDER BY f.data_sk DESC LIMIT 1) AS armazem,
                            (SELECT avg(ponto_encomenda) FROM gold.mv_ponto_encomenda x WHERE x.produto_sk = m.produto_sk) * 8 AS ponto_armazem
                     FROM gold.mv_ponto_encomenda m""")
        momento = datetime.combine(dia, datetime.min.time(), timezone.utc) + timedelta(days=1)
        n = 0
        for prod, loja, stock, ponto, armazem, ponto_arm in c.fetchall():
            ex.lidos += 1
            ativo = ponto > 0 and stock < ponto
            acao = 'Repor (armazém)' if (armazem or 0) > (ponto_arm or 0) else f'Comprar (lote de {LOTE_MATERIAL})'
            r = _episodio(c, 'reposicao_estampagem', (-2, -2, prod, loja), ativo, momento, stock, ponto, 'consumo', acao,
                          {'stock': stock, 'ponto_encomenda': ponto, 'stock_armazem': armazem}, ex.id)
            n += r == 'aberto'
        ex.detalhe = f'{n} alertas novos'


def diarios(con, dia):
    extraordinarias(con, dia)
    rutura(con, dia)
    deadstock(con, dia)
    estampagem(con, dia)
