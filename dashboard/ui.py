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
.acel { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); margin-top: 4px; }
.acel .col:first-child .dica { left: 0; transform: translate(0, 4px); }
.acel .col:last-child .dica { left: auto; right: 0; transform: translate(0, 4px); }
.acel .col:first-child:hover .dica, .acel .col:first-child:focus-visible .dica,
.acel .col:last-child:hover .dica, .acel .col:last-child:focus-visible .dica { transform: translate(0, 0); }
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
.funil .col { position: relative; padding: 0 8px; border-left: 1px solid var(--linha); outline: none;
              display: flex; flex-direction: column; }
.funil .col:first-child { border-left: 0; padding-left: 0; }
.funil-et { font-size: 0.78rem; color: var(--tinta-2); min-height: 2.5em; line-height: 1.25; }
.funil-num { font-size: 1.6rem; font-weight: 500; letter-spacing: -0.04em; margin: 2px 0 2px; }
.funil-taxa { font-size: 0.74rem; color: var(--tinta-3); min-height: 1.3em; margin-bottom: 10px; }
.funil-plot { position: relative; height: 150px; display: flex; align-items: flex-end; margin-top: auto;
              box-shadow: 0 1px 0 #C9CED6; }
.funil-plot .barra { width: 64%%; }
.ligacao { position: absolute; left: 64%%; right: -8px; bottom: 0; top: 0;
           background: linear-gradient(90deg, rgba(36,86,230,.16), rgba(36,86,230,.05)); }

/* ---------- antecedência (cartão em gradiente) ---------- */
.st-key-cartao-antecedencia {
  color: #fff; border: 0; position: relative; overflow: hidden;
  background:
    url("data:image/svg+xml,%%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%%3E%%3Cfilter id='g'%%3E%%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2'/%%3E%%3C/filter%%3E%%3Crect width='100%%25' height='100%%25' filter='url(%%23g)' opacity='.14'/%%3E%%3C/svg%%3E"),
    linear-gradient(180deg, rgba(10,22,92,.55) 0%%, rgba(10,22,92,.22) 50%%, rgba(10,22,92,0) 72%%),
    radial-gradient(120%% 85%% at 100%% 100%%, #FF9A5C 0%%, rgba(255,154,92,0) 58%%),
    radial-gradient(90%% 70%% at 0%% 0%%, #1638B5 0%%, rgba(22,56,181,0) 70%%),
    linear-gradient(165deg, #2152E0 0%%, #5B7FF5 55%%, #E7A487 100%%);
}
.ant-titulo { font-size: 1.22rem; font-weight: 500; letter-spacing: -0.02em; }
.ant-sub { font-size: 0.82rem; color: rgba(255,255,255,.88); margin-top: 2px; }
.ant-num { font-size: 4.6rem; font-weight: 500; letter-spacing: -0.06em; line-height: 1; margin: 18px 0 2px;
           text-shadow: 0 2px 18px rgba(10,22,92,.35); }
.ant-num small { font-size: 1.4rem; letter-spacing: -0.02em; margin-left: 6px; }
.ant-num span { display: block; font-size: 0.9rem; letter-spacing: 0; font-weight: 400; margin-top: 4px;
                color: rgba(255,255,255,.9); text-shadow: none; }
.ant-sinal { font-size: 1.08rem; font-weight: 600; margin-top: 14px; letter-spacing: -0.01em; }
.ant-frase { font-size: 0.86rem; line-height: 1.45; max-width: 32ch; color: rgba(255,255,255,.92); }
.ant-lista { margin-top: 18px; background: rgba(255,255,255,.9); color: var(--tinta); border-radius: 16px; padding: 6px 12px;
             backdrop-filter: blur(6px); }
.ant-lista div { display: flex; justify-content: space-between; gap: 10px; padding: 8px 0; font-size: 0.82rem; }
.ant-lista b { font-weight: 500; }
.ant-lista .melhor b { font-weight: 650; }
.ant-lista .melhor b::before { content: ''; display: inline-block; width: 7px; height: 7px; border-radius: 50%%;
                               background: var(--azul); margin-right: 7px; vertical-align: 1px; }
.ant-lista .melhor span { color: var(--tinta); font-weight: 500; }
.ant-lista div + div { border-top: 1px solid var(--linha); }
.ant-lista span { color: var(--tinta-2); text-align: right; }


/* ---------- indicadores dentro de um cartão ---------- */
.kpis { display: flex; flex-wrap: wrap; gap: 8px 28px; margin: 2px 0 6px; }
.kpi small { display: block; font-size: 0.72rem; color: var(--tinta-3); }
.kpi b { font-size: 1.15rem; font-weight: 550; letter-spacing: -0.02em; }
.kpi span { font-size: 0.74rem; color: var(--tinta-2); margin-left: 6px; }

/* ---------- etiquetas de estado (sempre com ícone e texto) ---------- */
.etq { display: inline-flex; align-items: center; gap: 5px; padding: 1px 8px 1px 7px; border-radius: 999px;
       font-size: 0.7rem; font-weight: 600; white-space: nowrap; }
.etq i { font-style: normal; font-size: 0.7rem; }
.etq.critico { color: var(--critico); background: #FBE6E8; }
.etq.aviso { color: #8A5A00; background: #FDF1D6; }
.etq.serio { color: #A34A12; background: #FCE9DD; }
.etq.info { color: var(--azul); background: #E6EDFD; }
.etq.ok { color: var(--bom); background: #E3F5E6; }
.etq.neutro { color: var(--tinta-2); background: #EEF0F3; }

/* ---------- lista de alertas ---------- */
.contagens { display: flex; flex-wrap: wrap; gap: 6px; margin: 2px 0 10px; }
.alertas { max-height: 420px; overflow-y: auto; padding-right: 6px; scrollbar-width: thin; }
.alertas.rolar { mask-image: linear-gradient(to bottom, #000 85%%, transparent); padding-bottom: 24px; }
.alerta { padding: 10px 0; border-top: 1px solid #F1F2F5; display: grid; grid-template-columns: 1fr auto; gap: 3px 10px; }
.alerta:first-child { border-top: 0; }
.alerta-art { font-size: 0.84rem; font-weight: 550; letter-spacing: -0.01em; }
.alerta-meta { font-size: 0.76rem; color: var(--tinta-2); grid-column: 1 / -1; }
.alerta-acao { font-size: 0.76rem; color: var(--tinta); grid-column: 1 / -1; }
.alerta-acao::before { content: '→ '; color: var(--tinta-3); }

/* ---------- tabela simples ---------- */
.tabela { width: 100%%; border-collapse: collapse; font-size: 0.82rem; }
.tabela th { text-align: left; font-weight: 400; font-size: 0.72rem; color: var(--tinta-3); padding: 0 8px 8px 0;
             border-bottom: 1px solid var(--linha); position: sticky; top: 0; background: #fff; }
.tabela td { padding: 9px 8px 9px 0; border-bottom: 1px solid #F1F2F5; vertical-align: middle; }
.tabela .num { text-align: right; font-variant-numeric: tabular-nums; }
.tabela tr.zero td { color: var(--tinta-3); }
.tabela-caixa { max-height: 380px; overflow-y: auto; scrollbar-width: thin; }
.lotes { display: inline-flex; gap: 3px; vertical-align: middle; margin-left: 8px; }
.lotes i { width: 7px; height: 12px; border-radius: 2px; background: var(--riscas), var(--azul); }
.lotes em { font-style: normal; font-size: 0.7rem; color: var(--tinta-3); margin-left: 2px; }
.aviso-banda { background: #FDF1D6; color: #6B4600; border-radius: 12px; padding: 8px 12px; font-size: 0.8rem; margin-bottom: 10px; }

/* ---------- barras horizontais por local ---------- */
.locais { display: grid; gap: 4px; }
.local { display: grid; grid-template-columns: 9.5rem 1fr 3.2rem; align-items: center; gap: 10px; padding: 5px 0; }
.local-nome { font-size: 0.8rem; color: var(--tinta); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.local-nome small { display: block; font-size: 0.72rem; color: var(--tinta-3); }
.local-nome small.mau { color: var(--critico); }
.local-nome small { white-space: normal; line-height: 1.3; }
.local-pista { height: 12px; background: #F2F4F7; border-radius: 4px; overflow: hidden; }
.local-barra { height: 100%%; border-radius: 4px; background: var(--riscas), var(--azul); }
.local.armazem .local-barra { background: var(--tinta); }
.local-valor { font-size: 0.82rem; text-align: right; font-variant-numeric: tabular-nums; }


/* ---------- mosaicos de indicadores (painel executivo) ---------- */
.tile small { font-size: 0.8rem; color: var(--tinta-2); }
.tile-valor { font-size: 2.3rem; font-weight: 500; letter-spacing: -0.045em; line-height: 1.1; margin: 6px 0 8px; }
.tile-nota { font-size: 0.76rem; color: var(--tinta-3); margin-top: 6px; line-height: 1.4; }

/* ---------- barras empilhadas por país ---------- */
.pais { display: grid; grid-template-columns: 7.5rem 1fr 4.6rem; align-items: center; gap: 10px; padding: 6px 0; }
.pais-nome { font-size: 0.82rem; }
.pais-pista { display: flex; gap: 2px; height: 14px; }
.pais-pista i { border-radius: 4px; min-width: 2px; }
.pais-pista .fis { background: var(--azul); }
.pais-pista .onl { background: var(--riscas), var(--azul-claro); }
.pais-valor { font-size: 0.82rem; text-align: right; font-variant-numeric: tabular-nums; }

/* ---------- metas ---------- */
.meta { padding: 12px 0; border-top: 1px solid #F1F2F5; }
.meta:first-child { border-top: 0; padding-top: 4px; }
.meta-cab { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.meta-nome { font-size: 0.84rem; font-weight: 550; }
.meta-valor { font-size: 0.82rem; color: var(--tinta-2); margin-top: 3px; }
.meta-alvo { font-size: 0.74rem; color: var(--tinta-3); margin-top: 2px; }
.mini-titulo { font-size: 0.84rem; font-weight: 550; margin: 14px 0 0; }


/* ---------- loja ---------- */
.st-key-pesquisa input { font-size: 1.15rem; padding: 0.9rem 1.1rem; }
.st-key-pesquisa [data-testid="stTextInputRootElement"], .st-key-pesquisa [data-baseweb="input"] { border-radius: 999px; background: #fff; border: 1px solid var(--linha);
                                          box-shadow: 0 12px 30px -24px rgba(30,50,110,.45); }
.st-key-pesquisa [data-testid="stWidgetLabel"] p { font-size: 0.85rem; }
/* a lista de camisolas ocupa a altura que sobra no cartão (o cartão acompanha o do material de estampagem) */
.st-key-cartao-destaque-camisolas [data-testid="stElementContainer"]:has(.tabela-caixa) { flex: 1 1 0; min-height: 320px; }
.st-key-cartao-destaque-camisolas [data-testid="stHtml"]:has(.tabela-caixa) { height: 100%%; }
.st-key-cartao-destaque-camisolas .tabela-caixa { max-height: none; height: 100%%; }
.disp { display: inline-flex; min-width: 2.2rem; justify-content: center; padding: 2px 8px; border-radius: 999px;
        font-weight: 600; font-variant-numeric: tabular-nums; }
.disp.sim { background: #E3F5E6; color: var(--bom); }
.disp.nao { background: #FBE6E8; color: var(--critico); }
.outras { font-size: 0.78rem; color: var(--tinta-2); }
.mat { display: grid; grid-template-columns: 8rem 1fr auto; gap: 4px 14px; align-items: center; padding: 10px 0;
       border-top: 1px solid #F1F2F5; }
.mat:first-child { border-top: 0; }
.mat-nome { font-size: 0.84rem; font-weight: 550; }
.mat-nome small { display: block; font-size: 0.7rem; color: var(--tinta-3); font-weight: 400; }
.mat-pista { position: relative; height: 12px; background: #F2F4F7; border-radius: 4px; }
.mat-barra { height: 100%%; border-radius: 4px; background: var(--riscas), var(--azul); }
.mat.baixo .mat-barra { background: var(--riscas), var(--vermelho); }
.mat-ponto { position: absolute; top: -4px; bottom: -4px; width: 2px; background: var(--tinta); border-radius: 1px; }
.mat-info { grid-column: 2 / -1; font-size: 0.74rem; color: var(--tinta-2); }

/* ---------- rodapé ---------- */
.st-key-rodape p { font-size: 0.75rem; color: var(--tinta-3); }

/* ---------- entrada ---------- */
[data-testid="stForm"] { max-width: 420px; margin: 8vh auto 0; background: #fff; border-radius: 24px; padding: 28px;
                         border: 1px solid rgba(21,23,27,.06); box-shadow: 0 22px 40px -30px rgba(30,50,110,.35); }
[data-testid="stForm"] button { background: var(--tinta); border-color: var(--tinta); color: #fff; border-radius: 999px;
                                padding: 0.35rem 1.4rem; }
[data-testid="stForm"] button p { color: #fff; }

/* indicadores do painel executivo: 4 numa linha em ecrãs largos, 2 × 2 em ecrãs médios */
@media (min-width: 641px) and (max-width: 1100px) {
  .st-key-kpis [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
  .st-key-kpis [data-testid="stColumn"] { flex: 1 1 calc(50%% - 1rem) !important; min-width: calc(50%% - 1rem) !important; }
}
@media (max-width: 760px) {
  .acel { grid-template-columns: repeat(var(--n), minmax(96px, 1fr)); overflow-x: auto; padding-bottom: 6px; }
}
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


def cartao_antecedencia(clube, linhas):
    """linhas: dicionários com sinal, dias (None se não significativa) e correlacao."""
    cab = (f'<div class="ant-titulo">Antecedência face às vendas</div>'
           f'<div class="ant-sub">{escape(clube)}, desfasamentos de 0 a 21 dias (RF16)</div>')
    sig = [l for l in linhas if l['dias'] is not None]
    if sig:
        m = max(sig, key=lambda l: l['correlacao'])
        d = int(m['dias'])
        nome = SINAIS.get(m['sinal'], m['sinal'])
        destaque = (f'<div class="ant-num">{d}<small>{"dia" if d == 1 else "dias"}</small>'
                    f'<span>de antecedência face às vendas</span></div>'
                    f'<div class="ant-sinal">{escape(nome)}</div>'
                    f'<div class="ant-frase">é o sinal com maior correlação com as vendas '
                    f'({decimal(m["correlacao"])})</div>')
    else:
        destaque = ('<div class="ant-num">—</div><div class="ant-frase">Nenhum sinal antecipa as vendas de forma '
                    'significativa (correlação abaixo de 0,3).</div>')
    melhor = m['sinal'] if sig else None
    lista = ''.join(
        f'<div class="{"melhor" if l["sinal"] == melhor else ""}"><b>{escape(SINAIS.get(l["sinal"], l["sinal"]))}</b><span>'
        + (f'{int(l["dias"])} {"dia" if int(l["dias"]) == 1 else "dias"}, correlação {decimal(l["correlacao"])}'
           if l['dias'] is not None else
           ('sem antecedência significativa' if l['correlacao'] is None else
            f'sem antecedência significativa ({decimal(l["correlacao"])})'))
        + '</span></div>' for l in linhas)
    return cab + destaque + (f'<div class="ant-lista">{lista}</div>' if lista else '')


# ---------------------------------------------------------------- inventário
MODELOS = {'sarima': 'SARIMA', 'sarimax': 'SARIMAX', 'holt_winters': 'Holt-Winters', 'referencia': 'Referência sazonal'}
TIPOS_ALERTA = {'risco_rutura': ('critico', '!', 'Rutura'), 'risco_deadstock': ('aviso', '◆', 'Deadstock'),
                'reposicao_estampagem': ('serio', '✚', 'Estampagem'),
                'situacao_extraordinaria': ('info', '↯', 'Situação extraordinária'),
                'oportunidade': ('ok', '▲', 'Oportunidade'), 'interesse_negativo': ('critico', '▼', 'Interesse negativo')}


def etiqueta(classe, icone, texto):
    return f'<span class="etq {classe}"><i aria-hidden="true">{icone}</i>{escape(texto)}</span>'


def kpis(itens):
    """itens: (rótulo, valor, nota opcional)."""
    html = ''.join(f'<div class="kpi"><small>{escape(r)}</small><b>{escape(v)}</b>'
                   + (f'<span>{escape(n)}</span>' if n else '') + '</div>' for r, v, n in itens)
    return f'<div class="kpis">{html}</div>'


def lista_alertas(linhas):
    """linhas: dicionários com tipo, artigo, local, cobertura, acao, desde."""
    if not linhas:
        return '<div class="vazio">Sem alertas ativos para este clube.</div>'
    cont = {}
    for l in linhas:
        cont[l['tipo']] = cont.get(l['tipo'], 0) + 1
    topo = ''.join(etiqueta(*TIPOS_ALERTA.get(t, ('neutro', '•', t))[:2], f'{TIPOS_ALERTA.get(t, (0, 0, t))[2]}: {n}')
                   for t, n in cont.items())
    itens = []
    for l in linhas:
        c, ic, txt = TIPOS_ALERTA.get(l['tipo'], ('neutro', '•', l['tipo']))
        meta = ', '.join(x for x in (l.get('local'), l.get('cobertura') and (l['cobertura'] if l['cobertura'] == 'esgotado' else f'cobertura {l["cobertura"]}'),
                                       l.get('desde') and f'desde {l["desde"]}') if x)
        itens.append(f'<div class="alerta"><div class="alerta-art">{escape(l["artigo"] or "—")}</div>{etiqueta(c, ic, txt)}'
                     f'<div class="alerta-meta">{escape(meta)}</div>'
                     + (f'<div class="alerta-acao">{escape(l["acao"])}</div>' if l.get('acao') else '') + '</div>')
    rolar = ' rolar' if len(itens) > 6 else ''
    return f'<div class="contagens">{topo}</div><div class="alertas{rolar}">{"".join(itens)}</div>'


def tabela_recomendacoes(linhas):
    """linhas: dicionários com artigo, previsto, stock, recomendado, lotes, bloqueado."""
    if not linhas:
        return '<div class="vazio">Sem recomendações para esta combinação.</div>'
    corpo = []
    for l in linhas:
        n = int(l['lotes'] or 0)
        lotes = (f'<span class="lotes" title="{n} lotes de 50">{"<i></i>" * min(n, 6)}'
                 + (f'<em>+{n - 6}</em>' if n > 6 else '') + '</span>') if n else ''
        rec = etiqueta('neutro', '⏸', 'Bloqueada (RF23)') if l['bloqueado'] else f'<b>{inteiro(l["recomendado"])}</b>{lotes}'
        zero = ' class="zero"' if not l['recomendado'] and not l['bloqueado'] else ''
        corpo.append(f'<tr{zero}><td>{escape(l["artigo"])}</td><td class="num">{inteiro(l["previsto"])}</td>'
                     f'<td class="num">{inteiro(l["stock"])}</td><td>{rec}</td></tr>')
    return ('<div class="tabela-caixa"><table class="tabela"><thead><tr><th>Artigo</th><th class="num">Previsto</th>'
            '<th class="num">Stock</th><th>Recomendado (lotes de 50)</th></tr></thead><tbody>'
            + ''.join(corpo) + '</tbody></table></div>')


def barras_locais(linhas):
    """linhas: dicionários com local, unidades, armazem (bool), nota (texto curto) e mau (nota a vermelho)."""
    if not linhas:
        return '<div class="vazio">Sem stock registado para estes filtros.</div>'
    topo = max([l['unidades'] or 0 for l in linhas] + [1])
    itens = []
    for l in linhas:
        u = l['unidades'] or 0
        arm = ' armazem' if l.get('armazem') else ''
        nome = escape(l['local']).replace('Loja de ', '').replace('Loja do ', '')
        nota = (f'<small class="{"mau" if l.get("mau") else ""}">{escape(l["nota"])}</small>' if l.get('nota') else '')
        itens.append(f'<div class="local{arm}"><div class="local-nome">{nome}{nota}</div>'
                     f'<div class="local-pista"><div class="local-barra" style="width:{100 * u / topo:.1f}%"></div></div>'
                     f'<div class="local-valor">{inteiro(u)}</div></div>')
    return f'<div class="locais">{"".join(itens)}</div>'


# ---------------------------------------------------------------- executivo
def euros(v):
    return f'{inteiro(v)} €'


def tile(rotulo, valor, etiqueta_html='', nota=''):
    return (f'<div class="tile"><small>{escape(rotulo)}</small><div class="tile-valor">{escape(valor)}</div>'
            f'{etiqueta_html}' + (f'<div class="tile-nota">{escape(nota)}</div>' if nota else '') + '</div>')


def variacao(x, subir_e_bom=True, texto=''):
    """Etiqueta com seta e cor conforme a variação seja boa ou má."""
    if x is None or x != x:
        return ''
    bom = (x >= 0) == subir_e_bom
    return etiqueta('ok' if bom else 'critico', '▲' if x >= 0 else '▼', f'{pct(x, sinal=True)} {texto}'.strip())


def barras_paises(linhas):
    """linhas: dicionários com pais, fisica e online (euros)."""
    if not linhas:
        return '<div class="vazio">Sem vendas na semana.</div>'
    topo = max(l['fisica'] + l['online'] for l in linhas) or 1
    leg = ('<div class="legenda"><span><i style="background:var(--azul)"></i>lojas físicas</span>'
           '<span><i class="onl" style="background:var(--riscas), var(--azul-claro)"></i>online</span></div>')
    itens = []
    for l in sorted(linhas, key=lambda l: -(l['fisica'] + l['online'])):
        tot = l['fisica'] + l['online']
        segs = ''.join(f'<i class="{c}" style="width:{100 * l[k] / topo:.2f}%" title="{n}: {euros(l[k])}"></i>'
                       for k, c, n in (('fisica', 'fis', 'Lojas físicas'), ('online', 'onl', 'Online')) if l[k])
        itens.append(f'<div class="pais"><div class="pais-nome">{escape(l["pais"])}</div>'
                     f'<div class="pais-pista">{segs}</div><div class="pais-valor">{euros(tot)}</div></div>')
    return leg + ''.join(itens)


def metas(itens):
    """itens: dicionários com nome, valor, alvo e etiqueta (html)."""
    return ''.join(f'<div class="meta"><div class="meta-cab"><div class="meta-nome">{escape(m["nome"])}</div>'
                   f'{m.get("etiqueta", "")}</div><div class="meta-valor">{escape(m["valor"])}</div>'
                   + (f'<div class="meta-alvo">{escape(m["alvo"])}</div>' if m.get('alvo') else '') + '</div>'
                   for m in itens)


# ---------------------------------------------------------------- loja
def tabela_disponibilidade(linhas):
    """linhas: dicionários com artigo, tamanho, aqui, outras (texto), armazem."""
    if not linhas:
        return '<div class="vazio">Nenhuma camisola encontrada. Experimente o nome do clube, do jogador ou parte do SKU.</div>'
    corpo = ''.join(
        f'<tr><td>{escape(l["artigo"])}</td><td>{escape(l["tamanho"])}</td>'
        f'<td class="num"><span class="disp {"sim" if l["aqui"] else "nao"}">{l["aqui"]}</span></td>'
        f'<td class="outras">{escape(l["outras"])}</td><td class="num">{inteiro(l["armazem"])}</td></tr>' for l in linhas)
    return ('<div class="tabela-caixa"><table class="tabela"><thead><tr><th>Artigo</th><th>Tamanho</th>'
            '<th class="num">Esta loja</th><th>Outras lojas</th><th class="num">Armazém</th></tr></thead><tbody>'
            + corpo + '</tbody></table></div>')


def material_estampagem(linhas):
    """linhas: dicionários com sku, aqui, armazem, ponto."""
    if not linhas:
        return '<div class="vazio">Sem material de estampagem registado nesta loja.</div>'
    topo = max([max(l['aqui'], l['ponto']) for l in linhas] + [1])      # escala comum a todos os materiais
    itens = []
    for l in linhas:
        cod = l['sku']
        nome = 'Letras' if 'LETRAS' in cod else 'Números' if 'NUMEROS' in cod else 'Películas' if 'PEL' in cod else cod
        baixo = l['aqui'] < l['ponto']
        est = etiqueta('critico', '!', 'Abaixo do ponto') if baixo else etiqueta('ok', '✓', 'OK')
        itens.append(f'<div class="mat{" baixo" if baixo else ""}"><div class="mat-nome">{nome}<small>{escape(cod)}</small></div>'
                     f'<div class="mat-pista"><div class="mat-barra" style="width:{100 * l["aqui"] / topo:.1f}%"></div>'
                     f'<div class="mat-ponto" style="left:{100 * l["ponto"] / topo:.1f}%" title="Ponto de encomenda: {l["ponto"]}"></div></div>'
                     f'{est}<div class="mat-info">{inteiro(l["aqui"])} na loja, ponto de encomenda {inteiro(l["ponto"])}, '
                     f'{inteiro(l["armazem"])} no armazém</div></div>')
    return ('<div class="legenda"><span><i style="background:var(--azul)"></i>stock na loja</span>'
            '<span><i style="background:var(--tinta);width:2px"></i>ponto de encomenda</span></div>' + ''.join(itens))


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
