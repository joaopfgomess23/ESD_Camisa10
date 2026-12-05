"""Ciclos de integração lançados pelo cron (ponto 6.5 do relatório).

    python -m integracao.ciclos carga_inicial | horario | diario | semanal | epoca

Cada ciclo corre os seus passos por ordem e pára no primeiro que falhar; a execução seguinte
retoma a partir do último ponto bem-sucedido (marcas de água em controlo.execucoes).
"""
import glob
import os
import sys
from datetime import date, datetime, timedelta, timezone

from comum import config
from integracao import alertas, carregamento, extracao, previsao, sentimento, transformacao
from integracao.db import Execucao, bloqueio, dw, log, marca_agua

UTC = timezone.utc


def _agora():
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def _ultima_hora_carregada(con):
    m = marca_agua(con.cursor(), 'carregamento:fact_interesse_procura', None)
    return datetime.fromisoformat(m) if m else None


def _ultimo_dia_inventario(con):
    m = marca_agua(con.cursor(), 'carregamento:fact_inventario', None)
    return date.fromisoformat(m[:10]) if m else None


def _refrescar(con):
    c = con.cursor()
    for mv in ('mv_antecedencia_sinais', 'mv_ponto_encomenda'):
        c.execute(f'REFRESH MATERIALIZED VIEW gold.{mv}')
    con.commit()
    log.info('vistas materializadas atualizadas')


def horario(con, ate=None):
    """Extrai, transforma e carrega as horas completas desde a última carregada; alertas de interesse."""
    fim = ate or _agora()
    ini = _ultima_hora_carregada(con) or fim - timedelta(hours=1)
    if ini >= fim:
        log.info('nada a processar até %s', fim)
        return
    extracao.cdc(con)
    m = marca_agua(con.cursor(), 'extracao:google_trends', None)
    gt_ini = datetime.strptime(m, '%Y-%m-%dT%H').replace(tzinfo=UTC) if m else ini
    if gt_ini < fim:
        extracao.google_trends(con, gt_ini, fim)
    transformacao.tudo(con)
    sentimento.classificar(con)
    carregamento.dimensoes(con)
    carregamento.vendas(con, ini, fim)
    carregamento.interesse(con, ini, fim)
    h = ini
    while h < fim:                       # avalia cada hora completa (em recuperação, podem ser várias)
        alertas.interesse_horario(con, h)
        h += timedelta(hours=1)


def diario(con, dia=None):
    """Opiniões do dia anterior, recarregamento do dia anterior, inventário, previsões e alertas diários."""
    dia = dia or (datetime.now(UTC).date() - timedelta(days=1))
    ultimo = _ultimo_dia_inventario(con) or dia
    dias = []
    d = min(ultimo, dia)
    while d <= dia:
        dias.append(d)
        d += timedelta(days=1)
    extracao.opinioes(con, [x.isoformat() for x in dias])
    transformacao.opinioes(con)
    sentimento.classificar(con)
    ini = datetime.combine(dias[0], datetime.min.time(), UTC)
    fim = datetime.combine(dia + timedelta(days=1), datetime.min.time(), UTC)
    carregamento.dimensoes(con)
    carregamento.vendas(con, ini, fim)          # recarrega o dia anterior (dados que chegaram tarde)
    carregamento.interesse(con, ini, fim)
    carregamento.inventario(con, dias[0], dia + timedelta(days=1))
    c = con.cursor()
    c.execute("REFRESH MATERIALIZED VIEW gold.mv_ponto_encomenda")
    con.commit()
    previsao.prever(con, dia + timedelta(days=1))
    for d in dias:
        alertas.diarios(con, d)
    c.execute("DELETE FROM silver.quarentena WHERE data_hora < now() - interval '90 days'")   # retenção (5.2.4)
    con.commit()


def semanal(con, ate=None):
    ate = ate or datetime.now(UTC).date()
    _refrescar(con)
    previsao.avaliar(con, ate)


def epoca(con, ate=None):
    ate = ate or datetime.now(UTC).date()
    extracao.catalogo(con)
    transformacao.catalogo(con)
    previsao.escolher_ordens(con, ate)
    retencao(con, ate)


def retencao(con, ate):
    """Políticas de retenção: a camada Bronze guarda a época corrente e a anterior (5.2.4)."""
    inicio_anterior = date(ate.year - 1 if ate.month >= 7 else ate.year - 2, 7, 1)
    c = con.cursor()
    n = 0
    for t, col in (('vendas_cdc', 'data_alteracao'), ('inventario_cdc', 'data_alteracao'), ('produtos_cdc', 'data_alteracao'),
                   ('eventos_navegacao', "(payload->>'timestamp')::timestamptz"), ('mencoes', "(payload->>'timestamp')::timestamptz"),
                   ('opinioes', "(payload->>'timestamp')::timestamptz"), ('google_trends', "(payload->>'data_hora')::timestamptz")):
        c.execute(f"DELETE FROM bronze.{t} WHERE {col} < %s", (inicio_anterior,))
        n += c.rowcount
    con.commit()
    log.info('retenção: %s registos da camada Bronze anteriores a %s apagados', n, inicio_anterior)


def carga_inicial(con):
    """Primeira carga: histórico completo das fontes até à hora atual."""
    agora = _agora()
    transformacao.referencia_inicial(con)
    carregamento.calendario(con)
    extracao.cdc(con)
    cur = con.cursor()
    if marca_agua(cur, 'extracao:historico_mencoes', None) is None:      # cargas únicas: não se repetem
        extracao.historico_mensagens(con)
    if marca_agua(cur, 'extracao:opinioes', None) is None:
        dias = sorted(os.path.basename(f)[:10] for f in glob.glob(os.path.join(config.PASTA_FONTES, 'opinioes', '*.jsonl')))
        extracao.opinioes(con, dias)
    if marca_agua(cur, 'extracao:google_trends', None) is None:
        extracao.google_trends(con, datetime(2023, 7, 1, tzinfo=UTC), agora)
    extracao.catalogo(con)
    transformacao.tudo(con)
    transformacao.catalogo(con)
    sentimento.classificar(con)
    carregamento.dimensoes(con)
    # factos por época, para limitar a memória usada
    ini = datetime(2023, 7, 1, tzinfo=UTC)
    hoje = datetime.combine(agora.date(), datetime.min.time(), UTC)
    while ini < hoje:
        fim = min(datetime(ini.year + 1, 7, 1, tzinfo=UTC), hoje)
        carregamento.factos(con, ini, fim)
        ini = fim
    # as horas de hoje ficam para o primeiro ciclo horário: o simulador ao vivo só as gera depois
    _refrescar(con)
    previsao.escolher_ordens(con, hoje.date())
    previsao.avaliar(con, hoje.date())
    previsao.prever(con, hoje.date())
    # histórico recente de alertas, para os painéis terem conteúdo desde o primeiro dia
    for k in range(14, 0, -1):
        alertas.diarios(con, hoje.date() - timedelta(days=k))
    h = hoje - timedelta(days=3)
    while h < hoje:
        alertas.interesse_horario(con, h)
        h += timedelta(hours=1)
    with Execucao(con, 'carga_inicial') as ex:
        ex.marca = hoje.isoformat()
    log.info('carga inicial concluída (dados até %s)', hoje)


def main():
    ciclo = sys.argv[1] if len(sys.argv) > 1 else 'horario'
    con = dw()
    with bloqueio(con, ciclo):
        # execuções que ficaram "a correr" há mais de 6 horas foram interrompidas (falha ou paragem)
        c = con.cursor()
        c.execute("""UPDATE controlo.execucoes SET estado = 'erro', detalhe = 'interrompida'
                     WHERE estado = 'a correr' AND processo <> 'extracao:mqtt' AND inicio < now() - interval '6 hours'""")
        con.commit()
        {'carga_inicial': carga_inicial, 'horario': horario, 'diario': diario, 'semanal': semanal,
         'epoca': epoca}[ciclo](con)


if __name__ == '__main__':
    main()
