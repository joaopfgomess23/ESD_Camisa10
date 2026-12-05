# Camisa10 · Protótipo do sistema de análise de dados

Protótipo do trabalho prático de Engenharia de Sistemas de Dados (MIA, Universidade do Minho, 2026/27, Grupo 03). Implementa a arquitetura do Capítulo 6 e a análise e os painéis do Capítulo 7 do relatório, com dados simulados de três épocas e da época corrente.

Clubes e jogadores são fictícios. O interesse de pesquisa vem do Google Trends real de clubes e jogadores verdadeiros, recolhido com `trends/recolher_trends.py` e associado aos fictícios em `comum/catalogo.py` (por exemplo, FC Lagares ↔ Real Madrid, Dinis Machado ↔ Mbappé).

## O que é preciso

- Docker Desktop (ou Docker Engine com o plugin Compose).
- Cerca de 4 GB de memória livre e 6 GB de disco. O modelo de sentimento ocupa cerca de 2 GB de imagem e 1 GB de memória.
- Python 3 na máquina, só para recolher o Google Trends (passo 1).

## Arranque

### 1. Recolher o Google Trends (opcional, recomendado)

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install pytrends==4.9.2 pandas==2.2.3
python trends/recolher_trends.py
```

O script grava `dados/trends/semanal.csv` e `dados/trends/horario_7d.csv`. Demora alguns minutos, porque espera entre pedidos para o Google não os bloquear. Se a recolha falhar, o gerador usa séries sintéticas e diz isso no arranque (`Google Trends: origem sintetico`).

### 2. Construir e arrancar

```bash
docker compose up -d --build
docker compose logs -f integracao
```

Da primeira vez, o contentor `integracao`:

1. gera o histórico desde 1 de julho de 2023 até à meia-noite de hoje (cerca de 2 minutos);
2. faz a carga inicial: extração, transformação, sentimento, Data Warehouse, modelos de previsão e alertas (10 a 15 minutos; mais 5 a 10 minutos com o modelo de sentimento);
3. inicia o subscritor MQTT e o cron com os ciclos horário (minuto 5), diário (01h00), semanal (segunda, 03h00) e de época (1 de julho, 04h00).

Depois da carga inicial, o contentor `simulador` gera as horas em falta de hoje e continua a gerar vendas, eventos de navegação, menções e opiniões em tempo real.

Para construir sem o modelo de sentimento (imagem mais pequena; as opiniões são classificadas pelas estrelas e as menções pela etiqueta do gerador):

```bash
docker compose build --build-arg SENTIMENTO=0
```

### 3. Painéis

Abrir <http://localhost:8501> e entrar com um dos utilizadores:

| Utilizador | Palavra-passe | Perfil | Painel |
|---|---|---|---|
| cristiano | inventario123 | Gestor de Inventário e Compras | Inventário e compras (RF24, RF28) |
| bernardo | marketing123 | Gestor de Marketing | Marketing (RF25) |
| claudio | executivo123 | Diretor de Operações | Executivo (RF26) |
| diogo | loja123 | Responsável de Loja (Lisboa) | Consulta de stock (RF27) |

Cada perfil liga-se ao Data Warehouse com o seu próprio utilizador do PostgreSQL, que só pode ler o seu data mart (RNF08).

## Validação

```bash
docker compose exec integracao python -m validacao.validar
docker compose cp integracao:/app/validacao/resultados.md .
```

Verifica os requisitos em cinco cenários (dados, hora a hora, compras, painéis e falhas) e escreve `resultados.md`. Demora cerca de 10 minutos; `--rapido` salta o ciclo diário, a interrupção da carga e o teste ao MQTT. Os testes que mexem nos dados deixam o Data Warehouse como estava.

## Operação

| Tarefa | Comando |
|---|---|
| Ver os registos dos ciclos | `docker compose exec integracao tail -f /var/log/camisa10/horario.log` (ou `diario.log`, `semanal.log`, `subscritor.log`) |
| Correr um ciclo à mão | `docker compose exec integracao python -m integracao.ciclos diario` |
| Ver as execuções | `docker compose exec postgres psql -U postgres -d camisa10_dw -c "SELECT * FROM controlo.execucoes ORDER BY 1 DESC LIMIT 20"` |
| Ligar ao PostgreSQL | `localhost:5432`, utilizador `postgres`, palavra-passe `postgres` |
| Parar | `docker compose stop` (o simulador recupera as horas em falta quando voltar a arrancar) |
| Recomeçar do zero | `docker compose down -v` e apagar `dados/estado_simulador.pkl` e `dados/fontes/` |

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `comum/` | Catálogo fictício (clubes, jogadores, lojas, transferência) e configuração |
| `trends/` | Recolha do Google Trends real e séries sintéticas de recurso |
| `gerador/` | Simulador das fontes: histórico (`historico.py`) e tempo real (`ao_vivo.py`), com erros injetados |
| `sql/` | Base transacional com auditoria (`01`), camadas Bronze, Silver e Gold (`02`), vistas de análise e data marts (`03`) e perfis (`04`) |
| `integracao/` | Extração, transformação, sentimento, carregamento, previsão, alertas, ciclos e subscritor MQTT |
| `dashboard/` | Painéis Streamlit e utilizadores |
| `validacao/` | Validação dos requisitos |
| `docker/` | Arranque dos contentores, cron e configuração do Mosquitto |

## Limitações conhecidas

- As palavras-passe e a chave da pseudonimização estão no código, para a demonstração. Em produção viriam de um cofre de segredos (variável `CHAVE_HMAC`).
- O Google Trends só dá valores horários dos últimos 7 dias. As horas anteriores são interpoladas a partir dos valores semanais, com o perfil diário de cada dia da semana.
- O modelo de sentimento só classifica as menções dos últimos 30 dias (`DIAS_SENTIMENTO_MODELO`). As mais antigas ficam com a etiqueta do gerador.
