"""Subscritor MQTT: recebe os eventos de navegação e as menções e grava-os na camada Bronze
(RF03, RF04, RNF06). Corre continuamente.

QoS 1 e sessão persistente: se o subscritor parar, o broker guarda as mensagens até ele voltar.
Uma mensagem pode chegar duas vezes; os duplicados são eliminados na transformação.
As mensagens são gravadas em pequenos lotes (1 000 mensagens ou 10 segundos).
"""
import json
import threading
import time

import paho.mqtt.client as mqtt
from psycopg2.extras import Json, execute_values

from comum import config
from integracao.db import dw, log

TABELAS = {config.TOPICO_NAVEGACAO: 'eventos_navegacao', config.TOPICO_MENCOES: 'mencoes'}


class Subscritor:
    def __init__(self):
        self.con = dw()
        self.buffer = {t: [] for t in TABELAS.values()}
        self.lock = threading.Lock()
        self.ultimo = time.time()
        cur = self.con.cursor()
        cur.execute("INSERT INTO controlo.execucoes (processo, estado, detalhe) VALUES ('extracao:mqtt', 'a correr', "
                    "'subscritor contínuo') RETURNING execucao_id")
        self.exec_id = cur.fetchone()[0]
        self.con.commit()
        self.total = 0

    def ao_ligar(self, cliente, userdata, flags, rc, props=None):
        log.info('ligado ao broker (rc=%s); a subscrever', rc)
        for t in TABELAS:
            cliente.subscribe(t, qos=1)

    def ao_receber(self, cliente, userdata, msg):
        try:
            payload = json.loads(msg.payload)
        except ValueError:
            payload = {'_invalido': msg.payload.decode('utf-8', 'replace')}
        with self.lock:
            self.buffer[TABELAS[msg.topic]].append(payload)
            if sum(len(b) for b in self.buffer.values()) >= 1000:
                self.gravar()

    def gravar(self):
        cur = self.con.cursor()
        n = 0
        for tabela, regs in self.buffer.items():
            if regs:
                execute_values(cur, f"INSERT INTO bronze.{tabela} (payload, execucao_id) VALUES %s",
                               [(Json(r), self.exec_id) for r in regs])
                n += len(regs)
                self.buffer[tabela] = []
        self.total += n
        cur.execute("UPDATE controlo.execucoes SET registos_lidos = %s, fim = clock_timestamp() WHERE execucao_id = %s",
                    (self.total, self.exec_id))
        self.con.commit()
        self.ultimo = time.time()

    def correr(self):
        cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='camisa10-integracao', clean_session=False)
        cliente.on_connect = self.ao_ligar
        cliente.on_message = self.ao_receber
        while True:
            try:
                cliente.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
                break
            except OSError:
                log.info('à espera do broker MQTT...')
                time.sleep(3)
        cliente.loop_start()
        while True:
            time.sleep(1)
            with self.lock:
                if time.time() - self.ultimo >= 10:
                    self.gravar()


if __name__ == '__main__':
    Subscritor().correr()
