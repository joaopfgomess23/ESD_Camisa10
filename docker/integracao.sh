#!/bin/bash
# Arranque do contentor de integração: gera o histórico e faz a carga inicial (só da primeira vez),
# depois inicia o subscritor MQTT e o cron.
set -e
mkdir -p /var/log/camisa10 /app/dados
until pg_isready -h "$PG_HOST" -U "$PG_USER" >/dev/null 2>&1; do echo "à espera do PostgreSQL..."; sleep 2; done
export PGPASSWORD="$PG_PASSWORD"
feito=$(psql -h "$PG_HOST" -U "$PG_USER" -d camisa10_dw -tAc \
  "SELECT count(*) FROM controlo.execucoes WHERE processo = 'carga_inicial' AND estado = 'sucesso'")
if [ "$feito" = "0" ]; then
    if [ ! -f /app/dados/estado_simulador.pkl ]; then
        echo "== a gerar o histórico (três épocas e a época corrente) =="
        python -m gerador.historico
    fi
    echo "== carga inicial =="
    python -m integracao.ciclos carga_inicial | tee /var/log/camisa10/carga_inicial.log
fi
# variáveis de ambiente para o cron e lançamento do subscritor contínuo
printenv | grep -E '^(PG_|DB_|MQTT_|PASTA_|CHAVE_|DIAS_|MODELO_|HF_|TZ|PYTHONWARNINGS)' | sed 's/^/export /' > /etc/camisa10.env 
python -m integracao.subscritor >> /var/log/camisa10/subscritor.log 2>&1 &
crontab /app/docker/crontab
echo "== cron ativo; registos em /var/log/camisa10 =="
cron -f
