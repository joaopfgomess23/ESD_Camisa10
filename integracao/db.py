"""Ligações às bases de dados e registo das execuções (controlo.execucoes, RNF11)."""
import contextlib
import logging
import time
import zlib

import psycopg2

from comum import config

log = logging.getLogger('integracao')
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')


def dw():
    con = psycopg2.connect(config.dsn_dw())
    con.autocommit = False
    return con


def oltp_leitura():
    """Ligação só de leitura à base transacional (RNF04)."""
    con = psycopg2.connect(config.dsn_oltp('extracao_leitura', 'extracao'))
    con.set_session(readonly=True, autocommit=True)
    return con


def marca_agua(cur, processo, defeito='0'):
    """Última marca de água de uma execução bem-sucedida (ou aviso) do processo."""
    cur.execute("""SELECT marca_agua FROM controlo.execucoes
                   WHERE processo = %s AND estado IN ('sucesso', 'aviso') AND marca_agua IS NOT NULL
                   ORDER BY execucao_id DESC LIMIT 1""", (processo,))
    r = cur.fetchone()
    return r[0] if r else defeito


class Execucao:
    """Regista uma execução: abre a linha em controlo.execucoes e fecha-a com o estado final.

    O trabalho e a nova marca de água ficam na mesma transação: se o processo falhar,
    nenhum dos dois é guardado e a execução seguinte retoma do mesmo ponto (RNF05).
    """

    def __init__(self, con, processo):
        self.con, self.processo = con, processo
        self.lidos = self.corrigidos = self.rejeitados = 0
        self.marca = None
        self.detalhe = None

    def __enter__(self):
        with psycopg2.connect(config.dsn_dw()) as c2, c2.cursor() as cur:   # fica visível mesmo se falhar
            cur.execute("INSERT INTO controlo.execucoes (processo) VALUES (%s) RETURNING execucao_id", (self.processo,))
            self.id = cur.fetchone()[0]
        self.t0 = time.time()
        self.cur = self.con.cursor()
        return self

    def __exit__(self, tipo, valor, tb):
        if tipo is None:
            rej = self.rejeitados / self.lidos if self.lidos else 0
            estado = 'aviso' if rej > 0.05 else 'sucesso'        # RNF10: quarentena acima de 5%
            if estado == 'aviso':
                log.warning('%s: %.1f%% dos registos em quarentena (limite 5%%)', self.processo, rej * 100)
            self.cur.execute("""UPDATE controlo.execucoes SET fim = clock_timestamp(), registos_lidos = %s,
                                registos_corrigidos = %s, registos_rejeitados = %s, marca_agua = %s, estado = %s,
                                detalhe = %s WHERE execucao_id = %s""",
                             (self.lidos, self.corrigidos, self.rejeitados, self.marca, estado, self.detalhe, self.id))
            self.con.commit()
            log.info('%s: %s lidos, %s corrigidos, %s rejeitados (%.1f s)', self.processo, self.lidos,
                     self.corrigidos, self.rejeitados, time.time() - self.t0)
        else:
            self.con.rollback()
            with psycopg2.connect(config.dsn_dw()) as c2, c2.cursor() as cur:
                cur.execute("""UPDATE controlo.execucoes SET fim = clock_timestamp(), estado = 'erro', detalhe = %s
                               WHERE execucao_id = %s""", (f'{tipo.__name__}: {valor}'[:900], self.id))
            log.error('%s falhou: %s', self.processo, valor)
        return False


@contextlib.contextmanager
def bloqueio(con, ciclo):
    """Cada ciclo tem o seu próprio bloqueio: o mesmo ciclo nunca corre duas vezes em simultâneo."""
    chave = zlib.crc32(ciclo.encode()) % (2 ** 31)
    cur = con.cursor()
    cur.execute("SELECT pg_advisory_lock(%s)", (chave,))
    con.commit()
    try:
        yield
    finally:
        con.rollback()
        cur.execute("SELECT pg_advisory_unlock(%s)", (chave,))
        con.commit()
