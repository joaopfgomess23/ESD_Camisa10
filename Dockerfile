# Imagem única dos serviços Python: integração (cron e subscritor MQTT), simulador e painéis
FROM python:3.13-slim
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 TZ=UTC
RUN apt-get update && apt-get install -y --no-install-recommends cron postgresql-client && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-sentimento.txt ./
RUN pip install -r requirements.txt
# modelo de sentimento (RF10): pode ser desligado com --build-arg SENTIMENTO=0
ARG SENTIMENTO=1
RUN if [ "$SENTIMENTO" = "1" ]; then pip install -r requirements-sentimento.txt; fi
COPY . .
RUN chmod +x docker/*.sh
