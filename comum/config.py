"""Configuração comum, lida das variáveis de ambiente (definidas no docker-compose.yml)."""
import os

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PASTA_DADOS = os.environ.get('PASTA_DADOS', os.path.join(RAIZ, 'dados'))
PASTA_FONTES = os.path.join(PASTA_DADOS, 'fontes')

PG_HOST = os.environ.get('PG_HOST', 'localhost')
PG_PORT = os.environ.get('PG_PORT', '5432')
PG_USER = os.environ.get('PG_USER', 'postgres')
PG_PASSWORD = os.environ.get('PG_PASSWORD', 'postgres')
DB_OLTP = os.environ.get('DB_OLTP', 'camisa10_oltp')
DB_DW = os.environ.get('DB_DW', 'camisa10_dw')

MQTT_HOST = os.environ.get('MQTT_HOST', 'localhost')
MQTT_PORT = int(os.environ.get('MQTT_PORT', '1883'))
TOPICO_NAVEGACAO = 'camisa10/navegacao'
TOPICO_MENCOES = 'camisa10/mencoes'

# chave secreta da pseudonimização (RNF07): em produção viria de um cofre de segredos
CHAVE_HMAC = os.environ.get('CHAVE_HMAC', 'chave-de-demonstracao-trocar-em-producao')

# menções classificadas pelo modelo de sentimento (as restantes usam a etiqueta do gerador)
DIAS_SENTIMENTO_MODELO = int(os.environ.get('DIAS_SENTIMENTO_MODELO', '30'))
MODELO_SENTIMENTO = os.environ.get('MODELO_SENTIMENTO', 'cardiffnlp/twitter-xlm-roberta-base-sentiment')


def dsn(base, user=None, password=None):
    return (f"host={PG_HOST} port={PG_PORT} dbname={base} user={user or PG_USER} "
            f"password={password or PG_PASSWORD}")


def dsn_oltp(user=None, password=None):
    return dsn(DB_OLTP, user, password)


def dsn_dw(user=None, password=None):
    return dsn(DB_DW, user, password)
