"""Sistema visual dos painéis: folha de estilos e componentes HTML desenhados à mão.

Os componentes recebem dados já calculados no app.py e só tratam da apresentação: não fazem
consultas nem calculam indicadores. Os cartões são contentores do Streamlit com uma chave que
começa por "cartao" (o Streamlit acrescenta a classe st-key-<chave>, usada no CSS).
"""
from html import escape

import altair as alt
import streamlit as st

# ---------------------------------------------------------------- tokens
FONTE = 'Geist'
TINTA, TINTA_2, TINTA_3 = '#15171B', '#5E6573', '#8A909C'
LINHA, PLANO = '#E6E8ED', '#ECEEF2'
AZUL, AZUL_CLARO = '#2456E6', '#7FA0FF'          # subida, positivo, série principal
VERMELHO = '#D93D48'                              # queda, negativo
NEUTRO = '#B9C0CC'
LARANJA = '#F47230'                               # Google Trends
BOM, CRITICO = '#0A8A1F', '#C9303B'               # estados dos alertas (sempre com ícone e texto)

MESES = ['jan.', 'fev.', 'mar.', 'abr.', 'mai.', 'jun.', 'jul.', 'ago.', 'set.', 'out.', 'nov.', 'dez.']

CSS = """
<style>
:root {
  --tinta: %(TINTA)s; --tinta-2: %(TINTA_2)s; --tinta-3: %(TINTA_3)s; --linha: %(LINHA)s; --plano: %(PLANO)s;
  --azul: %(AZUL)s; --azul-claro: %(AZUL_CLARO)s; --vermelho: %(VERMELHO)s; --neutro: %(NEUTRO)s;
  --laranja: %(LARANJA)s; --bom: %(BOM)s; --critico: %(CRITICO)s;
  --riscas: repeating-linear-gradient(135deg, rgba(255,255,255,.62) 0 2px, transparent 2px 7px);
}

/* ---------- moldura da página ---------- */
[data-testid="stHeader"] { background: transparent; }
[data-testid="stDecoration"] { display: none; }
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] { display: none; }
.stMainBlockContainer { max-width: 1480px; padding: 1.4rem 2.5rem 3rem; }
[data-testid="stHeading"] h1 {
  font-size: clamp(2.3rem, 3.6vw, 3.4rem); font-weight: 500; letter-spacing: -0.04em; line-height: 1.02;
  padding: 0.2rem 0 0.35rem;
}
[data-testid="stHeading"] h1 a, [data-testid="stHeading"] h3 a { display: none; }
[data-testid="stWidgetLabel"] p { font-size: 0.8rem; color: var(--tinta-2); }

/* ---------- barra de topo ---------- */
.marca { display: flex; align-items: center; gap: 10px; font-size: 1.3rem; font-weight: 600; letter-spacing: -0.03em; }
.marca-icone {
  width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center;
  background: linear-gradient(145deg, #3D6BFF, var(--azul) 55%%, #1739A8); color: #fff;
  font-size: 0.9rem; font-weight: 700; letter-spacing: -0.04em;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.35), 0 6px 14px -6px rgba(36,86,230,.7);
}
.pessoa { text-align: right; line-height: 1.25; }
.pessoa b { display: block; font-weight: 600; font-size: 0.92rem; }
.pessoa span { font-size: 0.8rem; color: var(--tinta-2); }
.st-key-topo { padding-bottom: 0.4rem; }
.st-key-topo button { border-radius: 999px; padding: 0.3rem 1.05rem; background: #fff; }

/* ---------- filtros ---------- */
.st-key-filtros, .st-key-filtro-clube { gap: 1.1rem; }
[data-testid="stButtonGroup"] button { border-radius: 999px !important; padding: 0.3rem 0.95rem; min-height: 2.1rem; background: #fff; }
[data-testid="stButtonGroup"] { gap: 0.25rem; }
[data-testid="stButtonGroup"] [role="radiogroup"] { flex-wrap: wrap; row-gap: 0.4rem; }
[data-testid="stButtonGroup"] button[aria-checked="true"][data-selected],
[data-testid="stButtonGroup"] button[aria-checked="true"][data-selected]:hover {
  background: var(--tinta); border-color: var(--tinta); color: #fff;
  box-shadow: 0 6px 14px -8px rgba(21,23,27,.8);
}
[data-testid="stButtonGroup"] button[aria-checked="true"][data-selected] p { color: #fff; }
.secao { display: flex; align-items: baseline; gap: 0.75rem; margin: 0.6rem 0 -0.2rem; }
.secao b { font-size: 1.05rem; font-weight: 600; letter-spacing: -0.01em; }
.secao span { font-size: 0.85rem; color: var(--tinta-2); }

/* ---------- cartões ---------- */
[class*="st-key-cartao"] {
  background: #fff; border-radius: 24px; padding: 20px 22px 18px;
  border: 1px solid rgba(21,23,27,.05);
  box-shadow: 0 1px 2px rgba(21,23,27,.04), 0 22px 40px -32px rgba(30,50,110,.35);
}
[class*="st-key-cartao-destaque"] { border-radius: 30px; padding: 20px 26px 18px; }
[class*="st-key-cartao"] h3 { font-size: 1.22rem; font-weight: 500; letter-spacing: -0.02em; padding: 0 0 0.15rem; }
[class*="st-key-cartao"] [data-testid="stCaptionContainer"] p { font-size: 0.78rem; color: var(--tinta-3); line-height: 1.45; }
.vazio { color: var(--tinta-2); font-size: 0.9rem; padding: 1.5rem 0; }

/* barras com riscas, como no funil do protótipo */
.barra {
  width: 100%%; border-radius: 10px 10px 3px 3px; min-height: 3px;
  background: var(--riscas), linear-gradient(180deg, var(--azul) 0%%, var(--azul-claro) 70%%, #DCE6FF 100%%);
  transform-origin: bottom; animation: crescer .55s cubic-bezier(.2,.7,.2,1) both;
}
.neg .barra {
  border-radius: 3px 3px 10px 10px; transform-origin: top;
  background: var(--riscas), linear-gradient(0deg, var(--vermelho) 0%%, #EE8A90 70%%, #FBE1E3 100%%);
}
.perda .barra { background: var(--riscas), linear-gradient(180deg, var(--vermelho) 0%%, #EE8A90 70%%, #FBE1E3 100%%); }
.destaque .barra { background: linear-gradient(180deg, #2F63FF 0%%, var(--azul) 60%%, #4F7BFF 100%%); }
@keyframes crescer { from { transform: scaleY(0); } to { transform: scaleY(1); } }
@media (prefers-reduced-motion: reduce) { .barra { animation: none; } }

/* dica que aparece ao passar o rato ou com o foco do teclado */
.dica {
  position: absolute; left: 50%%; top: 46%%; transform: translate(-50%%, 4px); z-index: 3; pointer-events: none;
  background: rgba(255,255,255,.96); border: 1px solid var(--linha); border-radius: 12px; padding: 7px 10px;
  font-size: 0.74rem; line-height: 1.5; color: var(--tinta-2); white-space: nowrap;
  box-shadow: 0 10px 24px -12px rgba(21,23,27,.35); opacity: 0; transition: opacity .15s, transform .15s;
}
.dica b { color: var(--tinta); font-weight: 600; }
.col:hover .dica, .col:focus-visible .dica { opacity: 1; transform: translate(-50%%, 0); }
.col:focus-visible { outline: 2px solid var(--azul); outline-offset: -2px; border-radius: 14px; }

/* ---------- maior aceleração ---------- */
.acel { display: grid; grid-template-columns: repeat(var(--n), minmax(96px, 1fr)); overflow-x: auto; margin-top: 4px; }
.acel .col { position: relative; display: flex; flex-direction: column; padding: 0 10px; border-left: 1px solid var(--linha); }
.acel .col:first-child { border-left: 0; padding-left: 0; }
.acel-cab { min-height: 2.6em; }
.acel.com-sub .acel-cab { min-height: 3.6em; }
.acel-nome { font-size: 0.8rem; color: var(--tinta-2); line-height: 1.25;
             display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.acel-cab small { display: block; color: var(--tinta-3); font-size: 0.7rem; line-height: 1.3; white-space: nowrap;
                  overflow: hidden; text-overflow: ellipsis; }
.acel-valor { font-size: 1.75rem; font-weight: 500; letter-spacing: -0.04em; color: var(--tinta-3); margin: 2px 0 10px; }
.acel .destaque .acel-valor, .acel .col:hover .acel-valor { color: var(--tinta); }
.acel-plot { display: flex; flex-direction: column; height: 190px; }
.acel-pos { display: flex; align-items: flex-end; }
.acel-neg { display: flex; align-items: flex-start; }
.acel-zero { height: 1px; background: #C9CED6; }
.acel-pe { margin-top: 10px; font-size: 0.8rem; color: var(--tinta); min-height: 3.6em; line-height: 1.3; }
.acel-pe small { display: block; font-size: 0.7rem; color: var(--tinta-3); }
.selo { display: inline-flex; align-items: center; gap: 4px; margin-top: 4px; padding: 1px 8px 1px 6px;
        border-radius: 999px; font-size: 0.7rem; font-weight: 600; }
.selo.bom { color: var(--bom); background: #E3F5E6; }
.selo.critico { color: var(--critico); background: #FBE6E8; }

/* ---------- sentimento ---------- */
.sent-topo { display: flex; align-items: baseline; gap: 10px; margin: 2px 0 12px; }
.sent-num { font-size: 2.9rem; font-weight: 500; letter-spacing: -0.05em; line-height: 1; }
.sent-topo span { font-size: 0.82rem; color: var(--tinta-2); max-width: 22ch; line-height: 1.35; }
.legenda { display: flex; gap: 14px; font-size: 0.75rem; color: var(--tinta-2); margin-bottom: 10px; flex-wrap: wrap; }
.legenda i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.legenda .linha-leg { width: 16px; height: 3px; border-radius: 2px; vertical-align: 3px; }
.sent-lista { max-height: 330px; overflow-y: auto; padding-right: 6px; scrollbar-width: thin; }
.sent-lista.rolar { mask-image: linear-gradient(to bottom, #000 82%%, transparent); padding-bottom: 28px; }
.sent-linha { display: grid; grid-template-columns: minmax(0, 1fr) 2.6em; gap: 2px 10px; padding: 7px 0;
              border-top: 1px solid #F1F2F5; align-items: center; }
.sent-nome { font-size: 0.82rem; grid-column: 1 / -1; display: flex; justify-content: space-between; color: var(--tinta); }
.sent-nome small { color: var(--tinta-3); font-size: 0.72rem; }
.sent-barra { display: flex; gap: 2px; height: 10px; }
.sent-barra i { border-radius: 3px; min-width: 2px; }
.sent-pct { font-size: 0.78rem; text-align: right; color: var(--tinta-2); font-variant-numeric: tabular-nums; }
.pos { background: var(--riscas), var(--azul); }
.neu { background: var(--neutro); }
.negs { background: var(--riscas), var(--vermelho); }

/* ---------- funil ---------- */
.funil { display: grid; grid-template-columns: repeat(3, 1fr); margin-top: 6px; }
.funil .col { position: relative; padding: 0 8px; border-left: 1px solid var(--linha); outline: none; }
.funil .col:first-child { border-left: 0; padding-left: 0; }
.funil-et { font-size: 0.78rem; color: var(--tinta-2); min-height: 2.5em; line-height: 1.25; }
.funil-num { font-size: 1.6rem; font-weight: 500; letter-spacing: -0.04em; margin: 2px 0 2px; }
.funil-taxa { font-size: 0.74rem; color: var(--tinta-3); min-height: 1.3em; margin-bottom: 10px; }
.funil-plot { position: relative; height: 150px; display: flex; align-items: flex-end; }
.funil-plot .barra { width: 64%%; }
.ligacao { position: absolute; left: 64%%; right: -8px; bottom: 0; top: 0;
           background: linear-gradient(90deg, rgba(36,86,230,.16), rgba(36,86,230,.05)); }

/* ---------- antecedência (cartão em gradiente) ---------- */
.st-key-cartao-antecedencia {
  color: #fff; border: 0; position: relative; overflow: hidden;
  background:
    url("data:image/svg+xml,%%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%%3E%%3Cfilter id='g'%%3E%%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2'/%%3E%%3C/filter%%3E%%3Crect width='100%%25' height='100%%25' filter='url(%%23g)' opacity='.22'/%%3E%%3C/svg%%3E"),
    radial-gradient(120%% 85%% at 100%% 100%%, #FF9A5C 0%%, rgba(255,154,92,0) 58%%),
    radial-gradient(90%% 70%% at 0%% 0%%, #1638B5 0%%, rgba(22,56,181,0) 70%%),
    linear-gradient(165deg, #2152E0 0%%, #5B7FF5 55%%, #E7A487 100%%);
}
.ant-titulo { font-size: 1.22rem; font-weight: 500; letter-spacing: -0.02em; }
.ant-sub { font-size: 0.8rem; opacity: .85; margin-top: 2px; }
.ant-num { font-size: 4.6rem; font-weight: 500; letter-spacing: -0.06em; line-height: 1; margin: 18px 0 4px; }
.ant-num small { font-size: 1.4rem; letter-spacing: -0.02em; margin-left: 6px; }
.ant-frase { font-size: 0.86rem; line-height: 1.45; max-width: 30ch; }
.ant-lista { margin-top: 18px; background: rgba(255,255,255,.9); color: var(--tinta); border-radius: 16px; padding: 6px 12px;
             backdrop-filter: blur(6px); }
.ant-lista div { display: flex; justify-content: space-between; gap: 10px; padding: 7px 0; font-size: 0.8rem; }
.ant-lista div + div { border-top: 1px solid var(--linha); }
.ant-lista span { color: var(--tinta-2); text-align: right; }

/* ---------- rodapé ---------- */
.st-key-rodape p { font-size: 0.75rem; color: var(--tinta-3); }

/* ---------- entrada ---------- */
[data-testid="stForm"] { max-width: 420px; margin: 8vh auto 0; background: #fff; border-radius: 24px; padding: 28px;
                         border: 1px solid rgba(21,23,27,.06); box-shadow: 0 22px 40px -30px rgba(30,50,110,.35); }
[data-testid="stForm"] button { background: var(--tinta); border-color: var(--tinta); color: #fff; border-radius: 999px;
                                padding: 0.35rem 1.4rem; }
[data-testid="stForm"] button p { color: #fff; }

@media (max-width: 640px) {
  .stMainBlockContainer { padding: 1rem 1rem 2rem; }
  .ant-num { font-size: 3.6rem; }
}
</style>
""" % dict(TINTA=TINTA, TINTA_2=TINTA_2, TINTA_3=TINTA_3, LINHA=LINHA, PLANO=PLANO, AZUL=AZUL, AZUL_CLARO=AZUL_CLARO,
           VERMELHO=VERMELHO, NEUTRO=NEUTRO, LARANJA=LARANJA, BOM=BOM, CRITICO=CRITICO)


def estilo():
    st.html(CSS)


# ---------------------------------------------------------------- formatação
def inteiro(n):
    if n is None or n != n:          # None ou NaN
        n = 0
    return f'{int(round(n)):,}'.replace(',', ' ')


def pct(x, sinal=False):
    return f'{x:+.0%}' if sinal else f'{x:.0%}'


def decimal(x, casas=2):
    return f'{x:.{casas}f}'.replace('.', ',')


def data_hora(ts):
    return f'{ts.day} {MESES[ts.month - 1]}, {ts:%H:%M}'


# ---------------------------------------------------------------- barra de topo
def marca():
    return '<div class="marca"><div class="marca-icone">10</div>Camisa10</div>'


def pessoa(nome, descricao):
    return f'<div class="pessoa"><b>{escape(nome)}</b><span>{escape(descricao)}</span></div>'


def secao(titulo, texto=''):
    return f'<div class="secao"><b>{escape(titulo)}</b><span>{escape(texto)}</span></div>'


# ---------------------------------------------------------------- componentes
def colunas_aceleracao(linhas):
    """linhas: dicionários com nome, sub, indice (%), sinal, alerta, dica (lista de pares)."""
    if not linhas:
        return '<div class="vazio">Sem atividade suficiente no período escolhido.</div>'
    maxp = max([l['indice'] for l in linhas if l['indice'] > 0], default=0)
    maxn = max([-l['indice'] for l in linhas if l['indice'] < 0], default=0)
    alertas = {'oportunidade': ('bom', '▲', 'Oportunidade'), 'interesse_negativo': ('critico', '▼', 'Interesse negativo')}
    cols = []
    for i, l in enumerate(linhas):
        v = l['indice']
        neg = v < 0
        classes = 'col' + (' destaque' if i == 0 and v > 0 else '') + (' neg' if neg else '')
        alto = (abs(v) / (maxn if neg else maxp) * 100) if (maxn if neg else maxp) else 0
        barra = f'<div class="barra" style="height:{alto:.1f}%;animation-delay:{i * 45}ms"></div>'
        pos_html = barra if not neg else ''
        neg_html = barra if neg else ''
        selo = ''
        if l['alerta'] in alertas:
            c, ic, txt = alertas[l['alerta']]
            selo = f'<div class="selo {c}"><span aria-hidden="true">{ic}</span>{txt}</div>'
        dica = '<br>'.join(f'{escape(k)} <b>{escape(val)}</b>' for k, val in l['dica'])
        sub = f'<small>{escape(l["sub"])}</small>' if l.get('sub') else ''
        rotulo = f'{l["nome"]}: índice {v:+.0f}%, sinal principal {l["sinal"]}'
        cols.append(
            f'<div class="{classes}" tabindex="0" aria-label="{escape(rotulo)}">'
            f'<div class="acel-cab"><div class="acel-nome">{escape(l["nome"])}</div>{sub}</div>'
            f'<div class="acel-valor">{v:+.0f}%</div>'
            f'<div class="acel-plot">'
            f'<div class="acel-pos" style="flex:{maxp or 0.0001}">{pos_html}</div>'
            f'<div class="acel-zero"></div>'
            f'<div class="acel-neg" style="flex:{maxn}">{neg_html}</div></div>'
            f'<div class="acel-pe"><small>Sinal principal</small>{escape(l["sinal"])}{selo}</div>'
            f'<div class="dica">{dica}</div></div>')
    sub = ' com-sub' if any(l.get('sub') for l in linhas) else ''
    return f'<div class="acel{sub}" style="--n:{len(linhas)}">{"".join(cols)}</div>'


def barras_sentimento(linhas):
    """linhas: dicionários com nome, sub, positivo, neutro, negativo (contagens)."""
    tot = sum(l['positivo'] + l['neutro'] + l['negativo'] for l in linhas)
    if not tot:
        return '<div class="vazio">Sem menções nem opiniões nos últimos 7 dias.</div>'
    pos = sum(l['positivo'] for l in linhas)
    topo = (f'<div class="sent-topo"><div class="sent-num">{pct(pos / tot)}</div>'
            f'<span>das {inteiro(tot)} menções e opiniões são positivas</span></div>'
            '<div class="legenda"><span><i class="pos"></i>positivo</span><span><i class="neu"></i>neutro</span>'
            '<span><i class="negs"></i>negativo</span></div>')
    corpo = []
    for l in sorted(linhas, key=lambda l: -l['positivo'] / max(l['positivo'] + l['neutro'] + l['negativo'], 1)):
        n = l['positivo'] + l['neutro'] + l['negativo']
        if not n:
            continue
        segs = ''.join(f'<i class="{c}" style="flex:{l[k]}" title="{k} {pct(l[k] / n)} ({l[k]})"></i>'
                       for k, c in (('positivo', 'pos'), ('neutro', 'neu'), ('negativo', 'negs')) if l[k])
        sub = f' <small>{escape(l["sub"])}</small>' if l.get('sub') else ''
        corpo.append(f'<div class="sent-linha"><div class="sent-nome"><span>{escape(l["nome"])}{sub}</span>'
                     f'<small>{inteiro(n)}</small></div><div class="sent-barra">{segs}</div>'
                     f'<div class="sent-pct">{pct(l["positivo"] / n)}</div></div>')
    rolar = ' rolar' if len(corpo) > 6 else ''
    return topo + f'<div class="sent-lista{rolar}">{"".join(corpo)}</div>'


def funil(v, a, b):
    etapas = [('Visualizações de produto', v, ''),
              ('Adições ao carrinho', a, f'{pct(a / max(v, 1))} das visualizações'),
              ('Abandonos do carrinho', b, f'{pct(b / max(a, 1))} das adições')]
    topo = max(v, 1)
    cols = []
    for i, (nome, n, taxa) in enumerate(etapas):
        alto = 100 * n / topo
        lig = ''
        if i < len(etapas) - 1:
            prox = 100 * etapas[i + 1][1] / topo
            lig = (f'<div class="ligacao" style="clip-path:polygon(0 {100 - alto:.2f}%,100% {100 - prox:.2f}%,'
                   f'100% 100%,0 100%)"></div>')
        neg = ' perda' if i == 2 else ''
        cols.append(f'<div class="col{neg}" tabindex="0" aria-label="{escape(nome)}: {n} {escape(taxa)}">'
                    f'<div class="funil-et">{escape(nome)}</div><div class="funil-num">{inteiro(n)}</div>'
                    f'<div class="funil-taxa">{escape(taxa)}</div><div class="funil-plot">{lig}'
                    f'<div class="barra" style="height:{alto:.2f}%;animation-delay:{i * 60}ms"></div></div></div>')
    return f'<div class="funil">{"".join(cols)}</div>'


SINAIS = {'pesquisas na loja online': 'Pesquisas no site', 'google trends': 'Google Trends', 'redes sociais': 'Redes sociais'}
DOS_SINAIS = {'pesquisas na loja online': 'das pesquisas no site', 'google trends': 'do Google Trends',
              'redes sociais': 'das redes sociais'}


def cartao_antecedencia(clube, linhas):
    """linhas: dicionários com sinal, dias (None se não significativa) e correlacao."""
    cab = (f'<div class="ant-titulo">Antecedência face às vendas</div>'
           f'<div class="ant-sub">{escape(clube)}, desfasamentos de 0 a 21 dias (RF16)</div>')
    sig = [l for l in linhas if l['dias'] is not None]
    if sig:
        m = max(sig, key=lambda l: l['correlacao'])
        d = int(m['dias'])
        nome = SINAIS.get(m['sinal'], m['sinal'])
        destaque = (f'<div class="ant-num">{d}<small>{"dia" if d == 1 else "dias"}</small></div>'
                    f'<div class="ant-frase">de antecedência {DOS_SINAIS.get(m["sinal"], escape(nome))}, '
                    f'o sinal com maior correlação com as vendas ({decimal(m["correlacao"])}).</div>')
    else:
        destaque = ('<div class="ant-num">—</div><div class="ant-frase">Nenhum sinal antecipa as vendas de forma '
                    'significativa (correlação abaixo de 0,3).</div>')
    lista = ''.join(
        f'<div><b>{escape(SINAIS.get(l["sinal"], l["sinal"]))}</b><span>'
        + (f'{int(l["dias"])} {"dia" if int(l["dias"]) == 1 else "dias"}, correlação {decimal(l["correlacao"])}'
           if l['dias'] is not None else
           ('sem antecedência significativa' if l['correlacao'] is None else
            f'sem antecedência significativa ({decimal(l["correlacao"])})'))
        + '</span></div>' for l in linhas)
    return cab + destaque + (f'<div class="ant-lista">{lista}</div>' if lista else '')


def legenda_linhas(series, nota=''):
    itens = ''.join(f'<span><i class="linha-leg" style="background:{cor}"></i>{escape(n)}</span>' for n, cor in series)
    nota = f'<span style="margin-left:auto">{escape(nota)}</span>' if nota else ''
    return f'<div class="legenda">{itens}{nota}</div>'


def grafico(ch, altura=230):
    """Aplica o aspeto comum aos gráficos Altair."""
    return (ch.properties(height=altura, background='transparent')
            .configure(font=FONTE)
            .configure_view(stroke=None)
            .configure_axis(gridColor='#EEF0F3', domain=False, ticks=False, labelColor=TINTA_3, labelFontSize=11,
                            labelPadding=8, titleColor=TINTA_3, titleFontSize=11, titleFontWeight='normal')
            .configure_axisX(grid=False, domain=True, domainColor='#C9CED6')
            .configure_legend(disable=True))
