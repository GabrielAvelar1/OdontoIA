"""Identidade visual e componentes de interface do OdontoMind."""
import html
import math
import re
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st

import references

from evidence import LEVELS, is_abstract, normalize_doi
from exam import has_conflict
from citation_check import check_quotes, summarize as summarize_checks

# Paleta "porcelana clínica": marfim de esmalte, verde-petróleo e um acento âmbar para alertas.
CSS = """
<style>
:root {
  --om-ink: #E4ECE9;
  --om-muted: #9DB1AB;
  --om-surface: #15201E;
  --om-canvas: #0D1513;
  --om-line: #263431;
  --om-teal: #4FD1BC;
  --om-teal-soft: rgba(79, 209, 188, 0.10);
  --om-amber: #F2C46B;
  --om-amber-soft: rgba(242, 196, 107, 0.10);
  --om-red: #F4978A;
  --om-red-soft: rgba(244, 151, 138, 0.10);
}

#MainMenu, footer { visibility: hidden; }
[data-testid="InputInstructions"] { display: none; }  /* dica do Streamlit em inglês */
/* Esconde Share, estrela, editar, Fork e GitHub (Streamlit Cloud). Não esconda stToolbar nem
   stHeader inteiros: o botão » que abre a barra lateral fica dentro deles. */
[data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"] { display: none !important; }
/* A barra superior tem 60px: o espaço acima evita que ela corte o logo */
.block-container { max-width: 860px; padding-top: 4.5rem; padding-bottom: 6rem; }
[data-testid="stBottomBlockContainer"] { max-width: 860px; padding-bottom: 1.25rem; }

/* ---------- Cabeçalho ---------- */
.om-brand { display: flex; align-items: center; gap: 0.75rem; margin-bottom: 0.25rem; }
.om-brand svg { flex: none; }
.om-wordmark {
  font-family: 'Fraunces', Georgia, serif; font-weight: 600; font-size: 1.75rem;
  color: var(--om-ink); letter-spacing: -0.01em; line-height: 1;
}
.om-wordmark span { color: var(--om-teal); }
.om-tagline { color: var(--om-muted); font-size: 0.9rem; margin: 0 0 1.25rem 0; }

/* ---------- Boas-vindas ---------- */
.om-hero { display: grid; grid-template-columns: 1fr 250px; gap: 2rem; align-items: center; padding: 1.5rem 0 1rem 0; }
.om-hero h2 {
  font-family: 'Fraunces', Georgia, serif; font-weight: 500; font-size: 2.1rem;
  line-height: 1.2; margin: 0 0 0.75rem 0; padding: 0; color: var(--om-ink); text-wrap: balance;
}
.om-hero p { color: var(--om-muted); font-size: 1rem; line-height: 1.6; margin: 0; max-width: 34rem; }
.om-arch { display: block; width: 100%; height: auto; }
.om-arch rect { fill: var(--om-surface); stroke: #5B7A73; stroke-width: 1.5; }
.om-arch path { fill: none; stroke: #5B7A73; stroke-width: 1.2; stroke-linecap: round; opacity: 0.7; }
.om-hero .om-arch rect.om-on { fill: var(--om-teal-soft); stroke: var(--om-teal); }

/* ---------- Espera: a arcada acende enquanto a busca anda ---------- */
.om-wait { display: flex; gap: 1.25rem; align-items: center; padding: 0.5rem 0 1rem 0; }
.om-wait .om-arch { width: 92px; flex: none; }
.om-wait .om-arch rect { animation: om-light 2.1s ease-in-out infinite; }
.om-wait .om-arch rect.om-on { animation: none; fill: var(--om-teal); stroke: var(--om-teal); }
@keyframes om-light { 0%, 55%, 100% { fill: var(--om-surface); stroke: #5B7A73; } 20% { fill: var(--om-teal); stroke: var(--om-teal); } }
.om-wait ol { list-style: none; margin: 0; padding: 0; }
.om-wait li { font-size: 0.9rem; color: var(--om-muted); margin: 0.15rem 0; padding: 0; }
.om-wait li.om-done { color: var(--om-teal); }
.om-wait li.om-now { color: var(--om-ink); font-weight: 600; }
.om-found { font-size: 0.85rem; color: var(--om-muted); margin: 0 0 0.75rem 0; }
@media (prefers-reduced-motion: reduce) { .om-wait .om-arch rect { animation: none; } }

/* ---------- Mensagens ---------- */
[data-testid="stChatMessage"] { background: transparent; padding: 0.5rem 0; }
[data-testid="stChatMessage"]:has([class*="st-key-umsg_"]) {
  background: var(--om-surface); border: 1px solid var(--om-line); border-radius: 8px; padding: 0.75rem 1rem;
}
[data-testid="stChatMessage"] h3 {
  font-family: 'Inter', sans-serif; font-size: 1rem; font-weight: 600; color: var(--om-ink);
  margin: 1.5rem 0 0.5rem 0; padding-bottom: 0.25rem; border-bottom: 1px solid var(--om-line);
}

/* Resposta direta: a primeira coisa que se lê */
[class*="st-key-direct_"] {
  background: var(--om-surface); border: 1px solid var(--om-line); border-top: 3px solid var(--om-teal);
  border-radius: 12px; padding: 1.1rem 1.35rem 1.2rem 1.35rem; gap: 0.6rem;
}
.om-direct-head { display: flex; justify-content: space-between; align-items: center; gap: 0.5rem 1rem; flex-wrap: wrap; margin-bottom: 1.1rem; }
.om-direct-label { font-size: 0.85rem; font-weight: 600; color: var(--om-teal); }
[class*="st-key-direct_"] [data-testid="stMarkdownContainer"] > p { font-size: 1.1rem; line-height: 1.65; margin-bottom: 0.5rem; }
[class*="st-key-direct_"] [data-testid="stMarkdownContainer"] li { font-size: 1.05rem; line-height: 1.6; }

/* Certeza, origem e conferência */
.om-pill {
  display: inline-flex; align-items: center; gap: 0.5rem; font-size: 0.82rem; font-weight: 600;
  border-radius: 999px; padding: 0.2rem 0.75rem; border: 1px solid var(--om-line); color: var(--om-ink);
}
.om-lvl-alta { border-color: rgba(79, 209, 188, 0.45); background: var(--om-teal-soft); color: var(--om-teal); }
.om-lvl-moderada { border-color: rgba(242, 196, 107, 0.45); background: var(--om-amber-soft); color: var(--om-amber); }
.om-lvl-baixa { border-color: rgba(244, 151, 138, 0.45); background: var(--om-red-soft); color: var(--om-red); }
.om-meter { display: inline-flex; gap: 3px; }
.om-meter i { width: 12px; height: 6px; border-radius: 2px; background: var(--om-line); display: block; }
.om-lvl-alta .om-meter i { background: var(--om-teal); }
.om-lvl-moderada .om-meter i:nth-child(-n+2) { background: var(--om-amber); }
.om-lvl-baixa .om-meter i:first-child { background: var(--om-red); }
.om-facts { margin: 0.25rem 0 0.5rem 0; padding: 0; display: grid; gap: 0.35rem; }
.om-facts > div { display: grid; grid-template-columns: 7.5rem 1fr; gap: 0.75rem; font-size: 0.87rem; line-height: 1.5; }
.om-facts dt { color: var(--om-muted); font-weight: 400; }
.om-facts dd { margin: 0; color: var(--om-ink); }
.om-facts .om-bad { color: var(--om-red); }
.om-facts .om-warn { color: var(--om-amber); }
.om-note { font-size: 0.87rem; line-height: 1.5; color: var(--om-muted); margin: 0 0 0.4rem 0; }
.om-note-warn {
  color: var(--om-ink); background: var(--om-amber-soft); border: 1px solid rgba(242, 196, 107, 0.35);
  border-radius: 8px; padding: 0.5rem 0.8rem;
}
.om-verdict-help { font-size: 0.82rem; color: var(--om-muted); margin: 0 0 0.75rem 0; }
.om-verdict-help summary { cursor: pointer; }
.om-verdict-help p, .om-verdict-help li { font-size: 0.82rem; }
.om-nosource { font-size: 0.72rem; font-weight: 600; border-radius: 4px; padding: 0 0.35rem; color: var(--om-amber); background: var(--om-amber-soft); font-style: normal; white-space: nowrap; }
.om-check { display: inline-block; font-size: 0.72rem; font-weight: 600; border-radius: 4px; padding: 0 0.35rem; margin-left: 0.3rem; font-style: normal; }
.om-check-ok { color: var(--om-teal); background: var(--om-teal-soft); }
.om-check-warn { color: var(--om-amber); background: var(--om-amber-soft); }
.om-check-bad { color: var(--om-red); background: var(--om-red-soft); }

/* Citações [F1] no texto */
.om-cites { white-space: nowrap; }
a.om-cite:hover { background: var(--om-teal); color: var(--om-canvas) !important; }
a.om-cite:focus-visible { outline: 2px solid var(--om-teal); outline-offset: 2px; }
a.om-cite { text-decoration: none !important; }
.om-cite {
  display: inline-block; font-size: 0.72rem; font-weight: 600; color: var(--om-teal);
  background: var(--om-teal-soft); border-radius: 4px; padding: 0 0.3rem; margin: 0 0.1rem;
  vertical-align: 0.1em; white-space: nowrap;
}

/* Aviso de conhecimento consolidado */
[data-testid="stChatMessage"] em { color: inherit; }

/* ---------- Trechos literais ---------- */
.om-quote { margin: 0 0 0.6rem 0; padding: 0.8rem 1rem; background: var(--om-surface); border-radius: 10px; }
.om-quote q { display: block; quotes: none; font-family: 'Fraunces', Georgia, serif; font-size: 1.02rem; line-height: 1.55; color: var(--om-ink); }
.om-quote-pt { font-size: 0.9rem; line-height: 1.55; color: var(--om-muted); margin-top: 0.4rem; }
.om-quote-foot { font-size: 0.8rem; color: var(--om-muted); margin-top: 0.5rem; display: flex; gap: 0.35rem 0.5rem; flex-wrap: wrap; align-items: center; }

/* ---------- Artigos e fontes ---------- */
.om-h { font-family: 'Fraunces', Georgia, serif; font-size: 1.3rem; font-weight: 500; color: var(--om-ink); margin: 1.75rem 0 0.75rem 0; }
.om-source {
  background: var(--om-surface); border: 1px solid var(--om-line); border-radius: 12px;
  padding: 1rem 1.2rem; margin-bottom: 0.75rem; scroll-margin-top: 5rem;
}
.om-source:target { border-color: var(--om-teal); }
.om-source-head { display: flex; gap: 0.35rem 0.6rem; align-items: center; flex-wrap: wrap; font-size: 0.8rem; color: var(--om-muted); }
.om-source-id {
  font-size: 0.75rem; font-weight: 700; color: var(--om-canvas); background: var(--om-teal);
  border-radius: 4px; padding: 0.05rem 0.4rem;
}
.om-rest .om-source-id { background: var(--om-line); color: var(--om-ink); }
.om-evid { display: inline-flex; align-items: center; gap: 0.45rem; font-weight: 600; color: var(--om-ink); }
.om-evid i { width: 4px; border-radius: 1px; background: var(--om-line); display: inline-block; }
.om-evid span { display: inline-flex; align-items: flex-end; gap: 2px; height: 14px; }
.om-evid i.om-on { background: var(--om-teal); }
.om-source-title { font-weight: 600; font-size: 1.02rem; color: var(--om-ink); margin: 0.45rem 0 0.25rem 0; line-height: 1.4; }
.om-source-title a { color: var(--om-ink) !important; text-decoration: none; }
.om-source-title a:hover { text-decoration: underline; text-decoration-color: var(--om-teal); }
.om-source-cite { font-size: 0.85rem; color: var(--om-muted); line-height: 1.5; }
.om-source-access { font-size: 0.85rem; color: var(--om-ink); margin-top: 0.55rem; line-height: 1.5; }
.om-free { color: var(--om-teal); font-weight: 600; }
.om-source-links { display: flex; gap: 0.5rem; flex-wrap: wrap; margin-top: 0.65rem; }
.om-source-links a {
  font-size: 0.82rem; font-weight: 500; color: var(--om-ink) !important; text-decoration: none;
  border: 1px solid var(--om-line); border-radius: 8px; padding: 0.3rem 0.75rem;
}
.om-source-links a:hover { border-color: var(--om-teal); }
.om-source-links a.om-main { background: var(--om-teal); border-color: var(--om-teal); color: var(--om-canvas) !important; font-weight: 600; }
.om-source-links a:focus-visible, .om-source summary:focus-visible, .om-rest > summary:focus-visible { outline: 2px solid var(--om-teal); outline-offset: 2px; }
.om-source details { margin-top: 0.55rem; }
.om-source summary { font-size: 0.82rem; color: var(--om-muted); cursor: pointer; }
.om-source summary:hover { color: var(--om-teal); }
.om-source blockquote {
  margin: 0.5rem 0 0 0; padding: 0.7rem 0.9rem; border: 0; border-radius: 8px;
  font-size: 0.87rem; line-height: 1.6; color: var(--om-ink); background: var(--om-canvas); white-space: pre-wrap;
}
.om-rest > summary { cursor: pointer; font-size: 0.9rem; color: var(--om-muted); margin-bottom: 0.75rem; }
.om-how { font-size: 0.82rem; color: var(--om-muted); margin-top: 0.75rem; }
.om-how summary { cursor: pointer; }
.om-how p { font-size: 0.82rem; margin: 0.35rem 0 0 0; line-height: 1.6; }

/* ---------- Barra lateral ---------- */
[class*="st-key-conv_"] button { justify-content: flex-start; text-align: left; padding: 0.3rem 0.6rem; min-height: 2rem; }
[class*="st-key-conv_"] button > div { justify-content: flex-start; min-width: 0; width: 100%; }
[class*="st-key-conv_"] button p { font-size: 0.87rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: left; }
.st-key-conv_open button { background: var(--om-teal-soft); }
.om-side { margin-bottom: 1.25rem; font-size: 0.87rem; line-height: 1.7; color: var(--om-muted); }
.om-side b { color: var(--om-ink); font-weight: 600; font-variant-numeric: tabular-nums; }

/* ---------- Controles junto da caixa de pergunta ---------- */
.st-key-composer_tools { gap: 0.5rem; }
.st-key-composer_tools [data-testid="stPopover"] button {
  min-height: 2rem; padding: 0.25rem 0.75rem; border-radius: 999px;
  background: transparent; border: 1px solid var(--om-line); color: var(--om-muted);
}
.st-key-composer_tools [data-testid="stPopover"] button:hover:not(:disabled) {
  border-color: var(--om-teal); color: var(--om-ink);
}
.st-key-composer_tools [data-testid="stPopover"] button:focus-visible {
  outline: 2px solid var(--om-teal); outline-offset: 2px;
}
.st-key-composer_tools [data-testid="stPopover"] button p { font-size: 0.8rem; white-space: nowrap; }
/* Celular: os três botões cabem em uma linha (nomes longos terminam em reticências) */
@media (max-width: 640px) {
  [data-testid="stBottomBlockContainer"] { padding-top: 0.5rem; padding-bottom: 0.75rem; }
  .st-key-composer_tools { flex-wrap: nowrap; gap: 0.25rem; }
  .st-key-composer_tools > * { flex: 0 1 auto !important; min-width: 0 !important; }
  .st-key-composer_tools [data-testid="stPopover"] button { padding: 0.25rem 0.5rem; max-width: 100%; }
  .st-key-composer_tools [data-testid="stPopover"] button > div { min-width: 0; }
  .st-key-composer_tools [data-testid="stPopover"] button > div > div[aria-hidden="true"] { display: none; }
  .st-key-composer_tools [data-testid="stPopover"] button p {
    font-size: 0.75rem; overflow: hidden; text-overflow: ellipsis;
  }
}

/* ---------- Diversos ---------- */
.om-disclaimer { text-align: center; color: var(--om-muted); font-size: 0.75rem; margin-top: 2rem; }
.om-quota { font-size: 0.8rem; color: var(--om-muted); }
[data-testid="stTabs"] button p { font-weight: 500; }
@media (max-width: 640px) {
  .om-hero { grid-template-columns: 1fr; gap: 1rem; padding-top: 0.5rem; }
  .om-hero h2 { font-size: 1.6rem; }
  .om-hero .om-arch { max-width: 170px; }
  .om-facts > div { grid-template-columns: 1fr; gap: 0; }
  [class*="st-key-direct_"] { padding: 0.9rem 1rem; }
  .om-source { padding: 0.85rem 0.95rem; }
  .om-wordmark { font-size: 1.4rem; }
}
</style>
"""

LOGO_SVG = """<svg width="40" height="40" viewBox="0 0 40 40" role="img" aria-label="OdontoMind" xmlns="http://www.w3.org/2000/svg">
<rect width="40" height="40" rx="10" fill="#0B6E66"/>
<path d="M13.5 10.5c-3 0-5 2.4-5 5.6 0 2.6.9 4.4 1.6 6.6.8 2.6 1 7 3.1 7 1.9 0 2-4.4 3.4-6.3.6-.8 1.4-1.2 2.4-1.2s1.8.4 2.4 1.2c1.4 1.9 1.5 6.3 3.4 6.3 2.1 0 2.3-4.4 3.1-7 .7-2.2 1.6-4 1.6-6.6 0-3.2-2-5.6-5-5.6-2.2 0-3.3 1.2-5.5 1.2s-3.3-1.2-5.5-1.2z" fill="none" stroke="#F7F5F0" stroke-width="2" stroke-linejoin="round"/>
<circle cx="29.5" cy="11" r="2.2" fill="#F2C46B"/>
</svg>"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def render_brand() -> None:
    st.markdown(
        f'<div class="om-brand">{LOGO_SVG}<div class="om-wordmark">Odonto<span>Mind</span></div></div>'
        '<p class="om-tagline">Respostas clínicas diretas, com a prova na literatura.</p>',
        unsafe_allow_html=True,
    )


def _arch(lit: int = 0) -> str:
    """Arcada superior vista de baixo, do incisivo central ao segundo molar. `lit`: quantos dentes acesos de cada lado."""
    #        largura, espessura: incisivos, canino, pré-molares e molares
    sizes = ((21, 14), (17, 13), (18, 17), (17, 20), (17, 21), (25, 25), (24, 24))
    rx, ry, t, teeth = 88.0, 122.0, math.pi / 2, []

    def walk(angle: float, distance: float) -> float:
        # Anda pela curva: passos de ângulo iguais deixariam os dentes de trás mais afastados
        for _ in range(20):
            angle -= distance / 20 / math.hypot(rx * math.sin(angle), ry * math.cos(angle))
        return angle

    for i, (width, depth) in enumerate(sizes):
        t = walk(t, width / 2 + 1)
        turn = math.degrees(math.atan2(ry * math.cos(t), rx * math.sin(t)))
        for side in (1, -1):
            delay = (7 + i if side > 0 else 6 - i) * 0.1
            place = f"translate({115 + side * rx * math.cos(t):.1f} {140 - ry * math.sin(t):.1f}) rotate({side * turn:.1f})"
            teeth.append(f'<g transform="{place}"><rect{" class=" + chr(34) + "om-on" + chr(34) if i < lit else ""} x="{-width / 2}" '
                         f'y="{-depth / 2}" width="{width}" height="{depth}" rx="{6 if i < 3 else 8}" style="animation-delay:{delay:.1f}s"/>'
                         + (f'<path d="M{-width / 4} 0H{width / 4}M0 {-depth / 5}V{depth / 5}"/>' if i > 2 else "") + "</g>")
        t = walk(t, width / 2 + 1)
    return f'<svg class="om-arch" viewBox="0 0 230 152" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">{"".join(teeth)}</svg>'


def render_hero(title: str = "Pergunte como perguntaria a um professor de clínica.",
                text: str = "Você recebe primeiro a resposta direta. Depois, a explicação, os artigos que a comprovam "
                            "e as referências prontas para o seu trabalho.") -> None:
    st.markdown(f'<div class="om-hero"><div><h2>{title}</h2><p>{text}</p></div>{_arch(lit=3)}</div>', unsafe_allow_html=True)


WAIT_STEPS = {
    "live": {"plan": "Entendendo a pergunta", "search": "Buscando nas bases científicas",
             "select": "Escolhendo os melhores artigos", "read": "Lendo os artigos escolhidos"},
    "acervo": {"plan": "Entendendo a pergunta", "read": "Procurando no acervo"},
}


def wait_html(mode: str, current: str) -> str:
    """Tela de espera com a etapa real da busca."""
    steps = WAIT_STEPS[mode]
    now = list(steps).index(current) if current in steps else 0
    items = "".join(
        f'<li class="{"om-done" if i < now else "om-now" if i == now else ""}">{"✓ " if i < now else ""}{label}</li>'
        for i, label in enumerate(steps.values()))
    return f'<div class="om-wait" role="status">{_arch(lit=math.ceil(7 * (now + 1) / len(steps)) - 1)}<ol>{items}</ol></div>'


_EMOJI = "[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\uFE0F\u200D]"


def plain_label(text: Any) -> str:
    """Tira emojis do começo: bandeiras aparecem como letras soltas no Windows."""
    return re.sub(rf"^(?:{_EMOJI}|\s)+", "", str(text or ""))


def _plain_headings(markdown_text: str) -> str:
    return re.sub(rf"(?m)^(#{{2,4}})\s*{_EMOJI}+\s*", r"\1 ", markdown_text)


def preview(text: str) -> str:
    """Resposta ainda sendo escrita: sem a linha de controle e com as mesmas etiquetas da versão final."""
    if re.match(r"\s*\**\s*CONF", text, re.IGNORECASE):
        text = text.partition("\n")[2]
    return _style_citations(_plain_headings(text))


_CITE_RE = re.compile(r"\[(F\d+(?:\s*[,;]\s*F?\d+)*)\]")


# Marca longa repetida em cada frase cansa a leitura: na tela, vira uma etiqueta curta.
# Só tira os asteriscos quando abrem e fecham a própria marca, para não quebrar um negrito vizinho.
_NO_SOURCE_RE = re.compile(
    r"(?<!\*)\*\([^()\n]{0,40}conhecimento consolidado[^()\n]*\)\*(?!\*)|\([^()\n]{0,40}conhecimento consolidado[^()\n]*\)",
    re.IGNORECASE,
)


def _source_name(src: Dict[str, Any]) -> str:
    if src.get("doc_type") == "article":
        return f"{src.get('authors') or ''} ({src.get('year') or 's.d.'}). {references.clean(src.get('title'))}".strip()
    title = references.manual_title(src) or str(src.get("title") or src.get("source") or "Material do acervo").replace("_", " ")
    return "Compêndio OdontoMind" if _is_compendio(src) else title


def _is_compendio(src: Dict[str, Any]) -> bool:
    return "Compendio_Clinico" in str(src.get("source", ""))


def _style_citations(markdown_text: str, sources: Optional[List[Dict[str, Any]]] = None, key: str = "") -> str:
    """Transforma [F1, F3] em pequenas etiquetas visuais (o texto continua legível sem CSS).
    Com `sources` e `key`, cada uma mostra o artigo ao passar o mouse e leva ao cartão dele.
    Neutraliza qualquer HTML vindo do modelo antes de renderizar com unsafe_allow_html."""
    markdown_text = markdown_text.replace("<", "&lt;")
    markdown_text = _NO_SOURCE_RE.sub(
        '<span class="om-nosource" title="Conhecimento consolidado: não localizado nas fontes encontradas">sem fonte</span>',
        markdown_text,
    )
    if not (sources and key):
        return _CITE_RE.sub(lambda m: f'<span class="om-cite">{html.escape(m.group(1))}</span>', markdown_text)
    cards = {n: group[0][0] for group in group_sources(sources) for n, _ in group}

    def tag(match: "re.Match") -> str:
        tags = []
        for n in map(int, re.findall(r"\d+", match.group(1))):
            if n not in cards:
                tags.append(f'<span class="om-cite" title="Esta fonte não existe na lista">F{n}</span>')
                continue
            # Sem quebras nem | no título: quebrariam a linha de uma tabela em Markdown
            name = html.escape(re.sub(r"[\s|]+", " ", _source_name(sources[n - 1])), quote=True)
            name = re.sub(r"([*_`\[\]~$:])", lambda c: f"&#{ord(c.group(1))};", name)
            tags.append(f'<a class="om-cite" href="#om-{key}-{cards[n]}" target="_self" title="{name}">F{n}</a>')
        return f'<span class="om-cites">{"".join(tags)}</span>'

    return _CITE_RE.sub(tag, markdown_text)


def split_answer(answer: str) -> Dict[str, str]:
    """Separa a seção '✅ Resposta direta' do restante da resposta."""
    match = re.search(r"^#{2,4}\s*✅[^\n]*\n", answer, flags=re.MULTILINE)
    if not match:
        return {"direct": "", "rest": answer}
    after = answer[match.end():]
    nxt = re.search(r"^#{2,4}\s", after, flags=re.MULTILINE)
    direct = after[: nxt.start()] if nxt else after
    rest = answer[: match.start()] + (after[nxt.start():] if nxt else "")
    direct = re.sub(r"\n-{3,}\s*$", "", direct.strip()).strip()
    rest = re.sub(r"^\s*-{3,}\s*$", "", rest, flags=re.MULTILINE).strip()
    return {"direct": direct, "rest": rest}


_CONF_RE = re.compile(r"^\s*\**\s*CONFIAN[ÇC]A\s*:?\**\s*:?\s*\**\s*(Alta|Moderada|Baixa)\**\s*[—–\-:]*\s*(.*)$", re.IGNORECASE | re.MULTILINE)


def extract_confidence(answer: str) -> Dict[str, str]:
    """Lê a linha 'CONFIANÇA: Alta — motivo' que o modelo escreve no topo e a remove do texto."""
    match = _CONF_RE.search(answer[:400])
    if not match:
        return {"level": "", "reason": "", "body": _drop_conflicting_citations(answer)}
    body = (answer[: match.start()] + answer[match.end():]).lstrip()
    return {"level": match.group(1).capitalize(), "reason": match.group(2).strip(" *_"), "body": _drop_conflicting_citations(body)}


def _drop_conflicting_citations(answer: str) -> str:
    """Se a IA põe [Fn] e "sem fonte" na mesma frase, vale o mais cauteloso: fica só "sem fonte"."""
    mark = r"\*?\([^()\n]{0,40}conhecimento consolidado[^()\n]*\)\*?"
    cites = r"(?:[^\S\n]*\[F\d[^\]\n]*\](?:[^\S\n]*[,;])?)+"
    answer = re.sub(rf"{cites}([^\S\n]*[.,;]?[^\S\n]*)({mark})", r"\1\2", answer, flags=re.IGNORECASE)
    return re.sub(rf"({mark}){cites}", r"\1", answer, flags=re.IGNORECASE)


_GENERAL_RE = re.compile(r"\([^()\n]{0,40}conhecimento consolidado[^)\n]*\)|conhecimento consolidado", re.IGNORECASE)
_LETTER_RE = re.compile(r"[^\W\d_]")
_DOSE_RE = re.compile(
    r"\d\s*(?:mg|g|gramas?|mcg|[µμu]g|ml|u\.?i\.?|gotas?|comprimidos?|c[aá]psulas?|tubetes?|j/cm)(?![a-z])"
    r"|\b(?:um|uma|meio|dois|duas|tr[eê]s|quatro)\s+(?:gotas?|comprimidos?|c[aá]psulas?|tubetes?)\b"
    r"|\d\s*/\s*\d+\s*h|a cada \d+\s*(?:h\b|horas?)|\d+\s*(?:x|vezes)\s*(?:ao|por|/)\s*dia|por \d+\s*(?:a \d+\s*)?dias?\b",
    re.IGNORECASE,
)


def unsourced_passages(text: str) -> List[str]:
    """
    Trechos que a IA marcou como "conhecimento consolidado" (sem fonte). Se a marca vier junto de [Fn],
    o trecho conta como sem fonte, porque não dá para saber o que a fonte comprova.
    """
    lines = text.replace("*", "").replace("__", "").splitlines()
    passages = []
    for i, line in enumerate(lines):
        for mark in _GENERAL_RE.finditer(line):
            before = line[: mark.start()]
            # Tira os [Fn] colados na marca e volta até a citação ou marca anterior
            before = re.sub(r"(?:\s*\[F[^\]]*\][\s.,;]*)+$", "", before)
            before = before[max([m.end() for r in (_CITE_RE, _GENERAL_RE) for m in r.finditer(before)], default=0):]
            after = re.sub(r"^(?:[\s.,;]*\[F[^\]]*\])+", "", line[mark.end():])
            stops = [m.start() for r in (_CITE_RE, _GENERAL_RE) for m in r.finditer(after)]
            after = after[: min(stops, default=len(after))]

            passage = before
            # A marca também pode vir antes do conteúdo ("(conhecimento consolidado): 500 mg") ou no meio da frase
            is_title = before.rstrip().endswith(":") or after.lstrip().startswith(":")
            if is_title or not _LETTER_RE.search(before) or not mark.group().startswith("("):
                passage += " " + after
            if is_title and not _LETTER_RE.search(after):
                # Título de uma lista: a marca vale para os itens abaixo
                for item in lines[i + 1:]:
                    if not item.strip() or item.startswith("#") or _CITE_RE.search(item) or _GENERAL_RE.search(item):
                        break
                    passage += "\n" + item
            passages.append(passage.strip())
    return passages


# Força em gramas (sondagem, ortodontia) não é dose: "força de 25 g", "0,25 N (25 gramas)".
# "2 g de amoxicilina" continua sendo dose; na dúvida, o alerta aparece.
_FORCE_RE = re.compile(
    r"(?:(?:força|pressão)\s(?:[^.;:]|\.(?=\d)){0,50}?|\d\s*N\b[^.;:\d]{0,20})"
    r"\d+\s*(?:(?:a|e|-|–)\s*\d+\s*)?(?:g|gramas?)(?![a-z]|\s+de\s)",
    re.IGNORECASE,
)


def _has_dose(passage: str) -> bool:
    return bool(_DOSE_RE.search(_FORCE_RE.sub("", passage)))


_EXAM_SECTION_RE = re.compile(r"^#{2,4}[^\n]*Corre[çc][ãa]o item por item.*?(?=^#{2,4}\s|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL)


def _is_strong(src: Dict[str, Any]) -> bool:
    """Diretriz, revisão sistemática ou ensaio clínico randomizado (inclui os manuais do Ministério da Saúde)."""
    return int(src.get("evidence_rank") or 0) in (1, 2) or str(src.get("source", "")).startswith("MS_")


def compute_basis(answer: str, sources: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Descobre de onde a resposta veio olhando as citações [Fn] que o modelo realmente usou.
    Não depende da opinião do modelo: conta quais fontes foram citadas e de que tipo são.
    """
    cited = set()
    for group in _CITE_RE.findall(answer):
        for num in re.findall(r"\d+", group):
            cited.add(int(num))
    invalid = sum(1 for n in cited if not 1 <= n <= len(sources))
    articles = books = compendio = 0
    for n in cited:
        if 1 <= n <= len(sources):
            src = sources[n - 1]
            if src.get("doc_type") == "article":
                articles += 1
            elif "Compendio_Clinico" in str(src.get("source", "")):
                compendio += 1
            else:
                books += 1
    # Sem a seção "Resposta direta", a resposta inteira é avaliada como se fosse ela
    parts_text = split_answer(answer)
    direct = parts_text["direct"] or answer
    rest = parts_text["rest"] if parts_text["direct"] else ""
    # Em questão de prova, o gabarito depende de cada item: a correção conta como resposta direta
    exam = _EXAM_SECTION_RE.search(rest)
    conflict = bool(exam) and has_conflict(direct, exam.group())
    if exam:
        direct += "\n" + exam.group()
        rest = rest[: exam.start()] + rest[exam.end():]
    direct_cited = {int(n) for group in _CITE_RE.findall(direct) for n in re.findall(r"\d+", group)}
    unsourced_direct, unsourced_rest = unsourced_passages(direct), unsourced_passages(rest)
    info = {
        "invalid": invalid,
        "exam": bool(exam),
        "conflict": conflict,
        "direct_cited": any(1 <= n <= len(sources) for n in direct_cited),
        "direct_sources": sorted(n for n in direct_cited if 1 <= n <= len(sources)),
        "direct_strong": any(_is_strong(sources[n - 1]) for n in direct_cited if 1 <= n <= len(sources)),
        "unsourced_direct": len(unsourced_direct),
        "unsourced_rest": len(unsourced_rest),
        "unsourced_doses": sum(1 for p in unsourced_direct + unsourced_rest if _has_dose(p)),
    }
    has_general = bool(unsourced_direct or unsourced_rest)
    total = articles + books + compendio

    if total == 0:
        return {"icon": "⚠️", "title": "Não baseada nas fontes", "detail": "Conhecimento geral da IA — nenhuma fonte válida foi citada",
                "kind": "none", **info}
    parts = []
    if articles:
        parts.append(f"{articles} artigo{'s' if articles > 1 else ''} científico{'s' if articles > 1 else ''}")
    if books:
        parts.append(f"{books} trecho{'s' if books > 1 else ''} de livro ou manual oficial")
    if compendio:
        parts.append(f"{compendio} trecho{'s' if compendio > 1 else ''} do Compêndio OdontoMind")
    if articles and not (books or compendio):
        title, icon = "Baseada em artigos científicos", "📄"
    elif articles:
        title, icon = "Artigos científicos + material didático", "📄"
    else:
        title, icon = "Baseada em material didático (não em artigos)", "📘"
    detail = "Citou " + ", ".join(parts)
    if unsourced_direct:
        title += " · parte sem fonte"
        detail += " · parte da resposta direta vem de conhecimento geral"
    return {"icon": icon, "title": title, "detail": detail, "kind": "partial" if has_general else "sourced", **info}


_LEVEL_ORDER = ("Baixa", "Moderada", "Alta")


def limit_confidence(level: str, reason: str, basis: Dict[str, Any], checks: Dict[str, int]) -> Dict[str, str]:
    """
    Certeza da RESPOSTA DIRETA: a IA declara um nível e o app só pode baixá-lo. Detalhes sem fonte na
    explicação geram um aviso separado, mas uma dose sem fonte limita o nível onde quer que apareça.
    """
    part = "correção" if basis["exam"] else "resposta direta"
    if basis["conflict"]:
        cap, why = "Baixa", "o gabarito não combina com a correção dos itens"
    elif basis["kind"] == "none":
        cap, why = "Baixa", "nenhuma fonte válida foi citada"
    elif basis["unsourced_direct"] and not basis["direct_cited"]:
        cap, why = "Baixa", f"a {part} não tem fonte"
    elif basis["unsourced_direct"]:
        cap, why = "Moderada", f"parte da {part} não tem fonte"
    elif not basis["direct_cited"]:
        cap, why = "Moderada", f"a {part} não cita uma fonte"
    elif basis["unsourced_doses"]:
        cap, why = "Moderada", "há dose ou posologia sem fonte"
    elif checks["altered"]:
        cap, why = "Moderada", "há citação com diferenças que podem mudar o sentido"
    elif checks["missing"] or basis["invalid"]:
        cap, why = "Moderada", "há citação não encontrada nas fontes"
    elif basis["exam"] and set(basis["direct_sources"]) - set(checks["quoted"]):
        cap, why = "Moderada", "há fonte citada sem um trecho conferido"
    elif not basis["direct_strong"]:
        cap, why = "Moderada", f"a {part} não cita diretriz, revisão sistemática ou ensaio clínico randomizado"
    else:
        return {"level": level, "reason": reason}
    if level and _LEVEL_ORDER.index(level) <= _LEVEL_ORDER.index(cap):
        return {"level": level, "reason": reason}
    if not level:
        # Sem nível declarado, o app não inventa um: só garante o teto quando não há fonte
        return {"level": "Baixa", "reason": f"Definida pelo app: {why}."} if cap == "Baixa" else {"level": "", "reason": reason}
    return {"level": cap, "reason": f"Limitada pelo app: {why}. A IA havia indicado {level}."}


def verdict_notes(level: str, basis: Dict[str, Any]) -> List[str]:
    """Avisos mostrados abaixo dos quadros de origem, certeza e citações."""
    notes = []
    if basis["conflict"]:
        notes.append("⚠️ O gabarito não combina com a correção dos itens. Não use esta resposta sem conferir.")
    if basis["exam"]:
        notes.append("📝 Questão de prova: a IA pode errar. Confira o gabarito oficial ou pergunte ao professor.")
        n = basis["unsourced_direct"]
        if n:
            notes.append(f"ℹ️ A correção tem {n} trecho{'s' if n > 1 else ''} sem fonte confirmada.")
    if basis["unsourced_doses"]:
        notes.append("⚠️ Há dose ou posologia sem fonte. Confira na bula ou em uma fonte confiável antes de usar.")
    n = basis["unsourced_rest"]
    if n:
        notes.append(f"ℹ️ A explicação tem {n} trecho{'s' if n > 1 else ''} sem fonte confirmada, "
                     f"marcado{'s' if n > 1 else ''} como “sem fonte”.")
    if level == "Baixa":
        notes.append("ℹ️ Certeza baixa não significa que a resposta esteja errada. As fontes podem tratar do tema "
                     "sem comprovar o ponto principal. Confira em um livro ou em outra fonte confiável.")
    return notes


_CERTAINTY_HELP = (
    "<details class='om-verdict-help'><summary>O que esse nível significa?</summary>"
    "<p>Ele mostra o quanto as fontes encontradas comprovam a <b>resposta direta</b>. "
    "Em questões de prova, avalia a correção de todos os itens. Não mede se a resposta está certa e não equivale ao GRADE.</p><ul>"
    "<li><b>Alta:</b> as fontes citadas respondem direto à pergunta, concordam entre si e incluem diretriz, "
    "revisão sistemática ou ensaio clínico randomizado.</li>"
    "<li><b>Moderada:</b> as fontes respondem só em parte, são estudos menores ou discordam. "
    "Também é o máximo quando há problema em uma citação, dose sem fonte, resposta direta sem citação ou sem uma dessas fontes mais fortes.</li>"
    "<li><b>Baixa:</b> as fontes quase não tratam do ponto principal ou a resposta direta não tem fonte.</li></ul>"
    "<p>A IA escolhe o nível. O app confere as fontes e pode baixá-lo, mas nunca aumentá-lo.</p></details>"
)


_CHECK_BADGES = {
    "exato": ("ok", "✓ Conferido na fonte"),
    "parecido": ("ok", "✓ Conferido, com pequenas diferenças"),
    "outra": ("warn", "Está em outra fonte: F{n}"),
    "alterado": ("bad", "Diferente da fonte F{n}: confira"),
    "ausente": ("bad", "Não encontrado nas fontes"),
}


def _checks_fact(summary: Dict[str, int]) -> str:
    total, ok = summary["total"], summary["ok"]
    if total == 0:
        return "A resposta não trouxe trechos literais para conferir."
    parts = [f"{ok} de {total} trechos conferem com as fontes" if total > 1 else
             ("O trecho citado confere com a fonte" if ok else "O trecho citado não confere com a fonte")]
    if summary["wrong_source"]:
        parts.append(f"{summary['wrong_source']} com número de fonte trocado")
    if summary["altered"]:
        parts.append(f"{summary['altered']} com diferenças que podem mudar o sentido")
    if summary["missing"]:
        parts.append(f"{summary['missing']} não encontrado{'s' if summary['missing'] > 1 else ''}, possível erro da IA")
    cls = "" if ok == total else ' class="om-bad"' if summary["missing"] or summary["altered"] else ' class="om-warn"'
    return f"<span{cls}>{html.escape('; '.join(parts))}.</span>"


def _certainty(level: str, reason: str, basis: Dict[str, Any]) -> Tuple[str, str]:
    """(etiqueta de certeza, motivo)."""
    key = level.lower()
    if key not in ("alta", "moderada", "baixa"):
        key, level = "baixa" if basis["kind"] == "none" else "moderada", "não informada"
        reason = reason or "O modelo não classificou a certeza desta resposta."
    meter = '<span class="om-meter" aria-hidden="true"><i></i><i></i><i></i></span>'
    return f'<span class="om-pill om-lvl-{key}">{meter}Certeza {html.escape(level.lower())}</span>', reason


def render_verdict(level: str, reason: str, basis: Dict[str, Any], checks_summary: Optional[Dict[str, int]] = None) -> None:
    """De onde a resposta veio e o que conferir, logo abaixo da resposta direta."""
    reason = _certainty(level, reason, basis)[1]
    facts = [("Origem", f"{html.escape(basis['title'])}. {html.escape(basis['detail'])}."),
             ("Motivo", html.escape(reason[:1].upper() + reason[1:]))]
    if checks_summary is not None:
        facts.append(("Conferência", _checks_fact(checks_summary)))
    rows = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in facts if value)
    notes = "".join(
        f'<div class="om-note{" om-note-warn" if note.startswith("⚠️") else ""}">{html.escape(plain_label(note))}</div>'
        for note in (n.replace("ℹ️", "") for n in verdict_notes(level, basis)))
    st.markdown(f'<dl class="om-facts">{rows}</dl>{notes}{_CERTAINTY_HELP}', unsafe_allow_html=True)


def _annotate_quotes(markdown_text: str, checks: List[Dict[str, Any]]) -> str:
    """Marca cada linha da Comprovação textual com um marcador que vira selo depois do escape de HTML."""
    for i, chk in enumerate(checks):
        line = chk["line"]
        if line and line in markdown_text:
            markdown_text = markdown_text.replace(line, f"{line} ⟦CHK{i}⟧", 1)
    return markdown_text


def _render_check_badges(html_text: str, checks: List[Dict[str, Any]]) -> str:
    for i, chk in enumerate(checks):
        cls, label = _CHECK_BADGES[chk["status"]]
        html_text = html_text.replace(
            f"⟦CHK{i}⟧", f'<span class="om-check om-check-{cls}">{html.escape(label.format(n=chk.get("found_in")))}</span>'
        )
    return html_text


_PROOF_RE = re.compile(r"^#{2,4}[^\n]*Comprova[çc][ãa]o textual[^\n]*\n(.*?)(?=^#{2,4}\s|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL)
_TRANSLATION_RE = re.compile(r"^\s*(?:↳|[-*•])?\s*\**Tradu[çc][ãa]o[^:]*:\**\s*(.+)$", re.IGNORECASE)


def _quote_cards(section: str, checks: List[Dict[str, Any]], sources: List[Dict[str, Any]], key: str) -> str:
    """Trechos literais como cartões. Devolve "" se houver algo fora do formato: aí vale o texto da IA como está."""
    cards: List[Dict[str, Any]] = []
    pending = list(checks)
    for line in (l for l in section.splitlines() if l.strip() and not re.fullmatch(r"\s*-{3,}\s*", l)):
        translation = _TRANSLATION_RE.match(line)
        if translation and cards and not cards[-1]["pt"]:
            cards[-1]["pt"] = translation.group(1).strip(" *_\"“”")
            continue
        chk = next((c for c in pending if c["line"] and c["line"].strip() == line.strip()), None)
        if not chk:
            return ""
        same_line = [c for c in pending if c["line"] == chk["line"]]
        if len(same_line) > 1:
            return ""
        pending.remove(chk)
        cards.append({"chk": chk, "pt": ""})
    out = []
    for card in cards:
        chk = card["chk"]
        cls, label = _CHECK_BADGES[chk["status"]]
        foot = f'<span class="om-check om-check-{cls}">{html.escape(label.format(n=chk.get("found_in")))}</span>'
        n = chk["fn"]
        if n and 1 <= n <= len(sources):
            foot = f'{_style_citations(f"[F{n}]", sources, key)}<span>{html.escape(_short_name(sources[n - 1]))}</span>{foot}'
        # Uma linha em branco dentro do HTML encerraria o cartão no Markdown
        quote = html.escape(re.sub(r"\s+", " ", chk["quote"]))
        pt = f'<div class="om-quote-pt">{html.escape(card["pt"])}</div>' if card["pt"] else ""
        out.append(f'<div class="om-quote"><q>“{quote}”</q>{pt}<div class="om-quote-foot">{foot}</div></div>')
    return _literal("".join(out))


def _literal(html_text: str) -> str:
    """Impede que o Markdown interprete *, _, $ ou : dentro do texto dos cartões (só fora das tags)."""
    return re.sub(r"(<[^>]*>)|([*_`~$\\\[\]]|:(?=\w))",
                  lambda m: m.group(1) or f"&#{ord(m.group(2))};", html_text)


def _short_name(src: Dict[str, Any]) -> str:
    if src.get("doc_type") != "article":
        return f"{_source_name(src)}, página {src.get('page') or '?'}"
    first, more, _ = str(src.get("authors") or "").partition(",")
    author = f"{first} et al." if more else first
    return " · ".join(p for p in (f"{author} ({src.get('year') or 's.d.'})".strip(), str(src.get("journal") or "")) if p)


def render_answer(answer: str, key: str, sources: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Desenha a resposta e devolve o resumo da verificação (usado também na avaliação)."""
    conf = extract_confidence(answer)
    answer = conf["body"]
    checks: List[Dict[str, Any]] = []
    summary, basis, pill = None, None, ""
    if sources is not None and not answer.lstrip().startswith(("⚠️", "❌")):
        checks = check_quotes(answer, sources)
        summary = summarize_checks(checks)
        basis = compute_basis(answer, sources)
        conf.update(limit_confidence(conf["level"], conf["reason"], basis, summary))
        pill = _certainty(conf["level"], conf["reason"], basis)[0]

    def text(value: str) -> str:
        return _render_check_badges(_style_citations(_plain_headings(_annotate_quotes(value, checks)), sources, key), checks)

    parts = split_answer(answer)
    if parts["direct"]:
        with st.container(key=f"direct_{key}"):
            st.markdown(f'<div class="om-direct-head"><span class="om-direct-label">Resposta direta</span>{pill}</div>',
                        unsafe_allow_html=True)
            # Gabarito e alerta em linhas próprias (uma quebra simples é ignorada no Markdown)
            direct = re.sub(r"(?m)^(\*\*Gabarito.*)\n(?=\S)|\n(?=⚠️)", r"\1\n\n", parts["direct"])
            st.markdown(_style_citations(direct, sources, key), unsafe_allow_html=True)
    elif pill:
        st.markdown(pill, unsafe_allow_html=True)
    if basis:
        render_verdict(conf["level"], conf["reason"], basis, summary)
    if parts["rest"]:
        proof = _PROOF_RE.search(parts["rest"])
        cards = _quote_cards(proof.group(1), checks, sources, key) if proof and checks and sources else ""
        if cards:
            before, after = parts["rest"][: proof.start()].strip(), parts["rest"][proof.end():].strip()
            if before:
                st.markdown(text(before), unsafe_allow_html=True)
            st.markdown("### Trechos que comprovam")
            st.markdown(cards, unsafe_allow_html=True)
            if after:
                st.markdown(text(after), unsafe_allow_html=True)
        else:
            st.markdown(text(parts["rest"]), unsafe_allow_html=True)
    return {"confidence": conf["level"], "checks": summary}


def render_meta(items: List[str]) -> None:
    if any(items):
        body = " · ".join(html.escape(i) for i in items if i)
        st.markdown(f'<details class="om-how"><summary>Como esta resposta foi feita</summary><p>{_literal(body)}</p></details>',
                    unsafe_allow_html=True)


ACCESS_LABELS = {
    "free": "Texto completo grátis",
    "paid": "O texto completo pode exigir assinatura",
    "unknown": "Acesso ao texto completo não confirmado",
}
EXCERPT_WORDS = 40


def _safe_url(url: Any) -> str:
    """Os endereços vêm de bases externas: só http(s) pode virar link."""
    url = str(url or "").strip()
    return url if re.match(r"https?://[^\s]+$", url, re.IGNORECASE) else ""


def _read_parts(src: Dict[str, Any], sources: List[Dict[str, Any]]) -> str:
    """O que a IA recebeu do artigo, contando todos os trechos dele entre as fontes."""
    def ids(s: Dict[str, Any]) -> set:
        return {i for i in (str(s.get("pmid") or ""), normalize_doi(s.get("doi"))) if i} or {s.get("title")}

    same = [s for s in sources if s.get("doc_type") == "article" and ids(s) & ids(src)] or [src]
    if all(is_abstract(s) for s in same):
        return "A IA leu só o resumo"
    if any(is_abstract(s) for s in same):
        return "A IA leu o resumo e trechos do texto completo"
    return "A IA leu trechos do texto completo"


def _article_links(src: Dict[str, Any]) -> str:
    original = _safe_url(f"https://doi.org/{normalize_doi(src['doi'])}" if src.get("doi") else src.get("url"))
    free = _safe_url(src.get("free_url"))
    links = [(free, "Ler grátis", "om-main"), (original, "Ver artigo original", "" if free else "om-main")]
    body = "".join(f'<a class="{cls}" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'
                   for url, label, cls in links if url)
    return f'<div class="om-source-links">{body}</div>' if body else ""


def _access_label(src: Dict[str, Any]) -> str:
    access = src.get("access") if src.get("access") in ACCESS_LABELS else "unknown"
    return f'<span class="om-free">{ACCESS_LABELS[access]}</span>' if access == "free" else ACCESS_LABELS[access]


def _article_access_html(src: Dict[str, Any], sources: List[Dict[str, Any]]) -> str:
    read = _read_parts(src, sources)
    text = f"{_access_label(src)}. {read}."
    if read == "A IA leu só o resumo" and src.get("access") != "free":
        text += (" O resumo parece relevante para sua pergunta. Para ver doses, exceções e limites do estudo, "
                 "leia o artigo completo.")
    return f'<div class="om-source-access">{text}</div>{_article_links(src)}'


def _evidence_html(src: Dict[str, Any]) -> str:
    """Tipo de estudo com barras: mais barras, desenho de estudo mais forte (escala do app, não é o GRADE)."""
    rank = int(src.get("evidence_rank") or 0)
    label = html.escape(str(src.get("evidence_level") or LEVELS[0]))
    if not 1 <= rank <= 7:
        return f'<span class="om-evid">{label}</span>'
    bars = "".join(f'<i class="{"om-on" if i < 8 - rank else ""}" style="height:{4 + i * 1.6:.1f}px"></i>' for i in range(7))
    return (f'<span class="om-evid" title="Tipo de estudo. Mais barras indicam um desenho mais forte. Escala do app, não é o GRADE.">'
            f'<span aria-hidden="true">{bars}</span>{label}</span>')


def _article_head(src: Dict[str, Any]) -> Tuple[str, str]:
    """(título com link, autores · revista · citações) de um artigo."""
    title = html.escape(references.clean(src.get("title")).rstrip(".") or "Artigo sem título")
    url = _safe_url(src.get("url") or (f"https://doi.org/{src['doi']}" if src.get("doi") else ""))
    if url:
        title = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{title}</a>'
    parts = [html.escape(str(src.get("authors") or "")), f"<i>{html.escape(references.clean(src.get('journal')))}</i>",
             html.escape(str(src.get("year") or "")), html.escape(plain_label(src.get("repo_badge")))]
    cited = src.get("cited_by")
    if isinstance(cited, int):
        parts.append("ainda sem citações" if cited == 0 else f"citado {cited:,} {'vez' if cited == 1 else 'vezes'}".replace(",", "."))
    return title, " · ".join(p for p in parts if p and p != "<i></i>")


def group_sources(sources: List[Dict[str, Any]]) -> List[List[Tuple[int, Dict[str, Any]]]]:
    """Junta os trechos do mesmo artigo ou manual: [[(1, trecho), (2, trecho)], [(3, trecho)]]."""
    def ids(src: Dict[str, Any]) -> set:
        if src.get("doc_type") != "article":
            return {("arquivo", src.get("source") or id(src))}
        found = {("id", i) for i in (str(src.get("pmid") or ""), normalize_doi(src.get("doi"))) if i}
        return found or {("título", src.get("title") or id(src))}

    groups: List[Tuple[set, List[Tuple[int, Dict[str, Any]]]]] = []
    for n, src in enumerate(sources, 1):
        mine = ids(src)
        group = next((g for g in groups if g[0] & mine), None)
        if group:
            group[0].update(mine)
            group[1].append((n, src))
        else:
            groups.append((mine, [(n, src)]))
    return [g for _, g in groups]


def _excerpt_html(n: int, src: Dict[str, Any], numbered: bool) -> str:
    excerpt, label = str(src.get("text", "")), "Ver o trecho que a IA leu"
    words = excerpt.split()
    if is_abstract(src) and src.get("access") != "free" and len(words) > EXCERPT_WORDS:
        # O resumo pode ter direitos autorais: a tela mostra só o começo. A IA e a conferência usam o resumo inteiro
        excerpt, label = " ".join(words[:EXCERPT_WORDS]) + "…", "Ver começo do resumo (a IA leu o resumo inteiro)"
    page = str(src.get("page") or "").strip()
    where = "" if not page or is_abstract(src) else f" · {'seção' if src.get('doc_type') == 'article' else 'página'}: {page}"
    # Linha em branco encerraria o bloco HTML no Markdown
    body = html.escape(references.clean(re.sub(r"\s*\n\s*", " ", excerpt)) if "<" in excerpt else re.sub(r"\n\s*\n+", "\n", excerpt))
    prefix = f"F{n}: " if numbered else ""
    return f"<details><summary>{prefix}{label}{html.escape(where)}</summary><blockquote>{body}</blockquote></details>"


def _source_group(group: List[Tuple[int, Dict[str, Any]]], sources: List[Dict[str, Any]], key: str = "") -> str:
    """Um cartão por artigo, manual ou livro, com todos os trechos dele."""
    first, src = group[0]
    ids = "".join(f'<span class="om-source-id">F{n}</span>' for n, _ in group)
    access_html = ""
    if src.get("doc_type") == "article":
        best = max((s for _, s in group), key=lambda s: isinstance(s.get("cited_by"), int))
        kind = _evidence_html(src)
        title, cite = _article_head({**src, **({"cited_by": best["cited_by"]} if "cited_by" in best else {})})
        access_html = _article_access_html(src, sources)
    elif _is_compendio(src):
        kind, title = "Síntese didática do app", "Compêndio Clínico OdontoMind"
        cite = ("Baseado em Malamed, Hupp/Peterson, Andrade, Cohen, Lindhe, Baratieri e Neville. Não é transcrição dos livros "
                "e não deve ser citado como referência.")
    else:
        manual = references.manual_title(src)
        kind = "Manual do Ministério da Saúde" if manual else "Livro ou manual (PDF)"
        title = html.escape(manual or str(src.get("title") or src.get("source") or "Livro").replace("_", " "))
        cite = "Página " + ", ".join(dict.fromkeys(html.escape(str(s.get("page") or "?")) for _, s in group))
    excerpts = "".join(_excerpt_html(n, s, len(group) > 1) for n, s in group)
    anchor = f' id="om-{key}-{first}"' if key else ""
    return _literal(
        f'<div class="om-source"{anchor}><div class="om-source-head">{ids}{kind}</div>'
        f'<div class="om-source-title">{title}</div><div class="om-source-cite">{cite}</div>{access_html}{excerpts}</div>'
    )


def _source_card(idx: int, src: Dict[str, Any], sources: Optional[List[Dict[str, Any]]] = None) -> str:
    return _source_group([(idx, src)], sources or [src])


def cited_numbers(answer: str, total: int) -> set:
    return {n for group in _CITE_RE.findall(answer) for n in map(int, re.findall(r"\d+", group)) if n <= total}


def render_sources(sources: List[Dict[str, Any]], key: str, answer: str = "") -> None:
    """Artigos usados na resposta à vista; os outros, recolhidos."""
    if not sources:
        return
    cited = cited_numbers(answer, len(sources))
    groups = group_sources(sources)
    used = [g for g in groups if any(n in cited for n, _ in g)]
    others = [g for g in groups if g not in used]
    out = ""
    if used:
        out += '<div class="om-h">Artigos e fontes desta resposta</div>' + "".join(_source_group(g, sources, key) for g in used)
    if others:
        label = f"Também consultadas, mas não citadas ({len(others)})" if used else f"Fontes consultadas ({len(others)})"
        out += (f'<details class="om-rest"><summary>{label}</summary>'
                + "".join(_source_group(g, sources, key) for g in others) + "</details>")
    st.markdown(out, unsafe_allow_html=True)
    render_references([g[0][1] for g in used], key)


def render_references(sources: List[Dict[str, Any]], key: str, label: str = "Referências para o seu trabalho") -> None:
    """Texto pronto em ABNT e Vancouver e arquivo para gerenciadores de referências."""
    items = [s for s in sources if references.can_cite(s)]
    if not items:
        return
    with st.expander(f"{label} ({len(items)})", icon=":material/format_quote:"):
        tab_abnt, tab_vancouver = st.tabs(["ABNT", "Vancouver"])
        with tab_abnt:
            st.code("\n\n".join(sorted(map(references.abnt, items), key=str.casefold)), language=None, wrap_lines=True)
            st.caption("Em ABNT, deixe o nome da revista em negrito depois de colar.")
        with tab_vancouver:
            st.code("\n".join(f"{i}. {references.vancouver(s)}" for i, s in enumerate(items, 1)), language=None, wrap_lines=True)
        st.download_button("Baixar para Zotero ou Mendeley (.ris)", references.ris(items), file_name="odontomind.ris",
                           mime="application/x-research-info-systems", icon=":material/download:", key=f"ris_{key}", on_click="ignore")
        st.caption("Os dados vêm das bases científicas e podem estar incompletos. Confira cada referência antes de entregar.")


def render_library_stats(stats: Dict[str, Any]) -> None:
    st.markdown(f'<div class="om-side">Acervo: <b>{stats["total_chunks"]}</b> trechos de <b>{stats["total_files"]}</b> livros e '
                f'manuais e <b>{stats["total_articles"]}</b> artigos salvos</div>', unsafe_allow_html=True)


def render_books(files: List[str]) -> None:
    cards = ""
    for name in files:
        src = {"source": name}
        manual = references.manual_title(src)
        kind = "Manual do Ministério da Saúde" if manual else "Síntese didática do app" if _is_compendio(src) else "Livro (PDF)"
        title = manual or ("Compêndio Clínico OdontoMind" if _is_compendio(src) else re.sub(r"\.pdf$", "", name, flags=re.I).replace("_", " "))
        cards += (f'<div class="om-source"><div class="om-source-head">{kind}</div>'
                  f'<div class="om-source-title">{html.escape(title)}</div></div>')
    if cards:
        st.markdown(_literal(cards), unsafe_allow_html=True)


def article_result(art: Dict[str, Any], saved: bool = False) -> str:
    """Cartão de um artigo na Biblioteca de artigos. Os salvos nem sempre têm tipo de estudo e acesso."""
    title, cite = _article_head(art)
    return _literal(
        f'<div class="om-source"><div class="om-source-head">{"" if saved and not art.get("evidence_rank") else _evidence_html(art)}</div>'
        f'<div class="om-source-title">{title}</div><div class="om-source-cite">{cite}</div>'
        + ("" if saved and not art.get("access") else f'<div class="om-source-access">{_access_label(art)}.</div>')
        + f'{_article_links(art)}</div>'
    )


def render_disclaimer() -> None:
    st.markdown(
        '<div class="om-disclaimer">O OdontoMind apoia a decisão clínica, não a substitui. '
        "Confira sempre as condutas nas fontes primárias citadas.</div>",
        unsafe_allow_html=True,
    )
