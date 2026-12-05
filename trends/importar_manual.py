"""Importa o Google Trends descarregado à mão em trends.google.com (alternativa ao pytrends).

Cada termo é pesquisado sozinho, por isso cada série tem a sua própria escala de 0 a 100.
O gerador só usa a evolução de cada série ao longo do tempo (divide-a pela sua média), não o
nível relativo entre termos, por isso não é preciso pô-las na mesma escala.

Pôr os ficheiros exportados (multiTimeline.csv) em:
    dados/trends/manual/semanal/   período personalizado de 25/06/2023 até hoje
    dados/trends/manual/horario/   "Últimos 7 dias"
O nome dos ficheiros não importa: o termo é lido do cabeçalho de cada ficheiro.

    python trends/importar_manual.py

Gera os mesmos ficheiros que recolher_trends.py (dados/trends/semanal.csv e horario_7d.csv).
Usa só a biblioteca padrão do Python.
"""
import csv
import glob
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, RAIZ)
from comum.catalogo import CLUBES, JOGADORES  # noqa: E402

SAIDA = os.path.join(RAIZ, 'dados', 'trends')
PASTA = os.path.join(SAIDA, 'manual')
DATA = re.compile(r'^\d{4}-\d{2}-\d{2}')

# termo real -> (região onde pesquisar, clube real do jogador)
TERMO_CLUBE = {c[0]: c[5] for c in CLUBES}
MUNDO = {1, 4}                                     # clubes das ligas espanhola e inglesa
TERMOS = {c[5]: ('Todo o mundo' if c[0] in MUNDO else 'Portugal', None) for c in CLUBES}
TERMOS |= {j[5]: ('Todo o mundo' if j[4] in MUNDO else 'Portugal', TERMO_CLUBE[j[4]]) for j in JOGADORES}


def chave(t):
    """Compara nomes sem acentos nem maiúsculas ("Vinicius Junior" = "Vinícius Júnior")."""
    t = unicodedata.normalize('NFKD', t.split(':')[0]).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]', '', t.lower())


CHAVES = {chave(t): t for t in TERMOS}


def ler(caminho):
    """Devolve (termo, {data: valor}) de um ficheiro exportado com um só termo."""
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        linhas = list(csv.reader(f))
    i = next((k for k, l in enumerate(linhas) if l and DATA.match(l[0].strip())), None)
    if not i:
        raise SystemExit(f'{caminho}: sem dados (só o cabeçalho?). Voltar a descarregar com o gráfico já carregado.')
    cab = linhas[i - 1]
    if len(cab) != 2:
        raise SystemExit(f'{caminho}: tem {len(cab) - 1} termos; cada ficheiro deve ter só um')
    termo = CHAVES.get(chave(cab[1]))
    if not termo:
        raise SystemExit(f'{caminho}: termo "{cab[1]}" não está no catálogo ({", ".join(TERMOS)})')
    serie = {}
    for l in linhas[i:]:
        if l and DATA.match(l[0].strip()):
            d = l[0].strip().replace('T', ' ')
            if len(d) == 13:                       # "2026-11-27 17" -> hora completa
                d += ':00'
            v = l[1].strip()
            serie[datetime.fromisoformat(d[:19]).replace(tzinfo=None)] = 0.5 if v == '<1' else float(v or 0)
    return termo, serie


def por_hora(serie):
    """Interpola para horas certas (o Google dá os últimos 7 dias de 4 em 4 horas, à meia hora)."""
    pts = sorted(serie.items())
    h = pts[0][0].replace(minute=0, second=0) + timedelta(hours=1)
    res, k = {}, 0
    while h <= pts[-1][0]:
        while pts[k + 1][0] < h:
            k += 1
        (t0, v0), (t1, v1) = pts[k], pts[k + 1]
        res[h] = v0 + (v1 - v0) * (h - t0).total_seconds() / (t1 - t0).total_seconds()
        h += timedelta(hours=1)
    return res


def importar(sub, nome, linhas_min, horario=False):
    tabela = {}
    for caminho in sorted(glob.glob(os.path.join(PASTA, sub, '*.csv'))):
        termo, serie = ler(caminho)
        if termo in tabela:
            raise SystemExit(f'{caminho}: o termo {termo} aparece em mais de um ficheiro')
        if len(serie) < linhas_min:
            print(f'  aviso: {os.path.basename(caminho)} ({termo}) tem só {len(serie)} valores; confirmar o período')
        tabela[termo] = por_hora(serie) if horario else serie
    faltam = [t for t in TERMOS if t not in tabela]
    if faltam:
        raise SystemExit(f'{sub}: faltam ' + '; '.join(f'{t} ({TERMOS[t][0]})' for t in faltam))
    # jogadores com poucas pesquisas (mais de metade dos valores a 0): usa-se a forma da série do clube
    for t, serie in tabela.items():
        if sum(x > 0 for x in serie.values()) < len(serie) / 2:
            clube = TERMOS[t][1]
            if clube:
                tabela[t] = {d: max(serie.get(d, 0), x) for d, x in tabela[clube].items()}
                print(f'  {t}: poucas pesquisas; usada a forma da série de {clube}')
            else:
                tabela[t] = {d: x + 1 for d, x in serie.items()}
                print(f'  aviso: {t} tem poucas pesquisas')
    os.makedirs(SAIDA, exist_ok=True)
    caminho = os.path.join(SAIDA, nome)
    with open(caminho, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['data_hora', 'termo', 'indice'])
        for t, serie in tabela.items():
            for d in sorted(serie):
                w.writerow([d.strftime('%Y-%m-%d %H:%M:%S'), t, round(serie[d], 1)])
    print(f'{sub}: {len(tabela)} termos -> {caminho}')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'lista':
        for t, (regiao, _) in TERMOS.items():
            print(f'{t:22} {regiao}')
        sys.exit()
    importar('semanal', 'semanal.csv', 30)
    importar('horario', 'horario_7d.csv', 40, horario=True)