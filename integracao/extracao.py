"""Extração: das fontes para a camada Bronze (ponto 6.2 do relatório)."""
import csv
import glob
import hashlib
import hmac
import io
import json
import os

from psycopg2.extras import Json, execute_values

from comum import config
from integracao.db import Execucao, log, marca_agua, oltp_leitura

TABELA_CDC = {'encomenda': 'vendas_cdc', 'linha_encomenda': 'vendas_cdc',
              'inventario': 'inventario_cdc', 'ajuste_inventario': 'inventario_cdc',
              'produto': 'produtos_cdc', 'jogador': 'produtos_cdc', 'clube': 'produtos_cdc', 'loja': 'produtos_cdc'}
BLOCO = 10_000


def pseudo(valor):
    """Pseudonimização com HMAC-SHA256 (RNF07): o mesmo valor dá sempre o mesmo código."""
    if valor is None:
        return None
    return hmac.new(config.CHAVE_HMAC.encode(), str(valor).encode(), hashlib.sha256).hexdigest()[:32]


def cdc(con, limite=None):
    """Lê a auditoria_alteracoes a partir da marca de água, em blocos de 10 000 linhas (RF01, RF02)."""
    with Execucao(con, 'extracao:cdc') as ex:
        ultima = int(marca_agua(ex.cur, 'extracao:cdc'))
        src = oltp_leitura()
        sc = src.cursor()
        total = 0
        while True:
            sc.execute("""SELECT auditoria_id, tabela, operacao, chave, dados, data_hora FROM auditoria_alteracoes
                          WHERE auditoria_id > %s ORDER BY auditoria_id LIMIT %s""", (ultima, BLOCO))
            linhas = sc.fetchall()
            if not linhas:
                break
            por_tabela = {}
            for aid, tabela, op, chave, dados, dh in linhas:
                if tabela == 'encomenda':
                    dados['cliente_id'] = pseudo(dados.get('cliente_id'))
                elif tabela == 'linha_encomenda':
                    dados['texto_estampagem'] = pseudo(dados.get('texto_estampagem'))
                destino = TABELA_CDC.get(tabela)
                if destino:
                    por_tabela.setdefault(destino, []).append((aid, tabela, op, Json(dados), dh, ex.id))
            for destino, regs in por_tabela.items():
                execute_values(ex.cur, f"""INSERT INTO bronze.{destino} (auditoria_id, tabela, operacao, registo,
                                          data_alteracao, execucao_id) VALUES %s
                                          ON CONFLICT (auditoria_id) DO NOTHING""", regs, page_size=2000)
            total += len(linhas)
            ultima = linhas[-1][0]
            if limite and total >= limite:
                break
        src.close()
        ex.lidos = total
        ex.marca = str(ultima)
    return total


def _carregar_jsonl(cur, tabela, caminhos, execucao_id):
    """Copia ficheiros JSON Lines para uma tabela da Bronze com COPY (sem alterações)."""
    n = 0
    for caminho in caminhos:
        buf = io.StringIO()
        with open(caminho, encoding='utf-8') as f:
            for linha in f:
                linha = linha.strip()
                if linha:
                    buf.write(linha.replace('\\', '\\\\') + '\t' + str(execucao_id) + '\n')
                    n += 1
        buf.seek(0)
        cur.copy_expert(f"COPY bronze.{tabela} (payload, execucao_id) FROM STDIN", buf)
    return n


def historico_mensagens(con):
    """Carga inicial: o atraso acumulado de mensagens (navegação e menções) vai direto para a Bronze."""
    for fonte, tabela in (('navegacao', 'eventos_navegacao'), ('mencoes', 'mencoes')):
        with Execucao(con, f'extracao:historico_{fonte}') as ex:
            ficheiros = sorted(glob.glob(os.path.join(config.PASTA_FONTES, fonte, '*.jsonl')))
            ex.lidos = _carregar_jsonl(ex.cur, tabela, ficheiros, ex.id)
            ex.marca = os.path.basename(ficheiros[-1]) if ficheiros else None


def opinioes(con, dias):
    """Ficheiros diários de opiniões (RF05). `dias` é uma lista de datas (AAAA-MM-DD)."""
    with Execucao(con, 'extracao:opinioes') as ex:
        ficheiros = [os.path.join(config.PASTA_FONTES, 'opinioes', f'{d}.jsonl') for d in dias]
        ficheiros = [f for f in ficheiros if os.path.exists(f)]
        ex.lidos = _carregar_jsonl(ex.cur, 'opinioes', ficheiros, ex.id)
        ex.marca = dias[-1] if dias else None


def google_trends(con, inicio, fim):
    """Índice horário de cada termo entre `inicio` e `fim` (RF06).

    No protótipo, a 'API' é a série horária preparada a partir da recolha real
    (dados/fontes/google_trends/horario.csv, ver trends/recolher_trends.py). Cada resposta é
    guardada na Bronze tal como chega, com o termo de pesquisa original.
    """
    with Execucao(con, 'extracao:google_trends') as ex:
        caminho = os.path.join(config.PASTA_FONTES, 'google_trends', 'horario.csv')
        ini, fi = inicio.strftime('%Y-%m-%dT%H'), fim.strftime('%Y-%m-%dT%H')
        regs = []
        with open(caminho, encoding='utf-8') as f:
            for r in csv.DictReader(f):
                if ini <= r['data_hora'][:13] < fi:
                    regs.append((Json({'termo': r['termo'], 'data_hora': r['data_hora'],
                                       'indice': float(r['indice'])}), ex.id))
        execute_values(ex.cur, "INSERT INTO bronze.google_trends (payload, execucao_id) VALUES %s", regs, page_size=5000)
        ex.lidos = len(regs)
        ex.marca = fi
    return len(regs)


def catalogo(con):
    """Catálogo oficial do fornecedor (RF07), importado no início de cada época."""
    with Execucao(con, 'extracao:catalogo') as ex:
        regs = []
        for caminho in sorted(glob.glob(os.path.join(config.PASTA_FONTES, 'catalogo', '*.csv'))):
            with open(caminho, encoding='utf-8') as f:
                for r in csv.DictReader(f):
                    r['ficheiro'] = os.path.basename(caminho)
                    regs.append((Json(r), ex.id))
        ex.cur.execute("DELETE FROM bronze.catalogo_oficial")      # substituído a cada época
        execute_values(ex.cur, "INSERT INTO bronze.catalogo_oficial (payload, execucao_id) VALUES %s", regs)
        ex.lidos = len(regs)
        log.info('catálogo: %s artigos', len(regs))
