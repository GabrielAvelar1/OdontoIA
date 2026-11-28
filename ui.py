"""Identidade visual e componentes de interface do OdontoMind."""
import html
import re
from typing import Any, Dict, List, Optional

import streamlit as st

# Paleta "porcelana clínica": marfim de esmalte, verde-petróleo e um acento âmbar para alertas.
CSS = """
<style>
:root {
  --om-ink: #13302D;
  --om-muted: #5B6B68;
  --om-surface: #FFFFFF;
  --om-canvas: #F7F5F0;
  --om-line: #DAD5C9;
  --om-teal: #0B6E66;
  --om-teal-soft: #E3F0EC;
  --om-amber: #8A5A00;
  --om-amber-soft: #FBF1DC;
}

#MainMenu, footer { visibility: hidden; }
.block-container { max-width: 980px; padding-top: 2rem; padding-bottom: 6rem; }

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
.om-hero { padding: 1.5rem 0 1rem 0; }
.om-hero h2 {
  font-family: 'Fraunces', Georgia, serif; font-weight: 500; font-size: 2rem;
  line-height: 1.2; margin: 0 0 0.5rem 0; color: var(--om-ink);
}
.om-hero p { color: var(--om-muted); font-size: 1rem; margin: 0; max-width: 40rem; }
.om-steps { display: flex; gap: 1.5rem; flex-wrap: wrap; margin: 1rem 0 1.5rem 0; padding: 0; list-style: none; }
.om-steps li { color: var(--om-muted); font-size: 0.85rem; display: flex; align-items: center; gap: 0.5rem; }
.om-steps b {
  display: inline-grid; place-items: center; width: 1.5rem; height: 1.5rem; border-radius: 50%;
  background: var(--om-teal-soft); color: var(--om-teal); font-size: 0.75rem;
}
.om-section-label {
  font-size: 0.75rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase;
  color: var(--om-muted); margin: 0.5rem 0 0.5rem 0;
}

/* Botões de perguntas rápidas: texto alinhado à esquerda, título + descrição */
.st-key-quick_prompts button {
  justify-content: flex-start; text-align: left; min-height: 4.5rem;
  background: var(--om-surface); border: 1px solid var(--om-line);
}
.st-key-quick_prompts button:hover { border-color: var(--om-teal); color: var(--om-ink); }
.st-key-quick_prompts button > div,
.st-key-quick_prompts button > div > span { justify-content: flex-start; width: 100%; }
.st-key-quick_prompts button [data-testid="stMarkdownContainer"] { width: 100%; text-align: left; }
.st-key-quick_prompts button p { text-align: left; color: var(--om-muted); font-size: 0.85rem; }
.st-key-quick_prompts button strong { color: var(--om-ink); font-size: 0.95rem; }

/* ---------- Mensagens ---------- */
[data-testid="stChatMessage"] { background: transparent; padding: 0.5rem 0; }
[data-testid="stChatMessage"]:has([class*="st-key-umsg_"]) {
  background: var(--om-surface); border: 1px solid var(--om-line); border-radius: 8px; padding: 0.75rem 1rem;
}
[data-testid="stChatMessage"] h3 {
  font-family: 'Inter', sans-serif; font-size: 1rem; font-weight: 600; color: var(--om-ink);
  margin: 1.5rem 0 0.5rem 0; padding-bottom: 0.25rem; border-bottom: 1px solid var(--om-line);
}

/* Resposta direta em destaque */
[class*="st-key-direct_"] {
  background: var(--om-teal-soft); border-left: 4px solid var(--om-teal);
  border-radius: 0 8px 8px 0; padding: 1rem 1.25rem;
}
.om-direct-label {
  font-size: 0.75rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase;
  color: var(--om-teal); margin-bottom: 0.25rem;
}
[class*="st-key-direct_"] p { font-size: 1.05rem; line-height: 1.6; margin-bottom: 0.25rem; }

/* Citações [F1] no texto */
.om-cite {
  display: inline-block; font-size: 0.72rem; font-weight: 600; color: var(--om-teal);
  background: var(--om-teal-soft); border-radius: 4px; padding: 0 0.3rem; margin: 0 0.1rem;
  vertical-align: 0.1em; white-space: nowrap;
}

/* Aviso de conhecimento consolidado */
[data-testid="stChatMessage"] em { color: inherit; }

/* ---------- Metadados da resposta ---------- */
.om-meta { display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0.75rem 0 0.25rem 0; }
.om-chip {
  font-size: 0.75rem; color: var(--om-muted); background: var(--om-surface);
  border: 1px solid var(--om-line); border-radius: 999px; padding: 0.15rem 0.6rem;
}

/* ---------- Cartões de fontes ---------- */
.om-source {
  background: var(--om-surface); border: 1px solid var(--om-line); border-radius: 8px;
  padding: 0.75rem 1rem; margin-bottom: 0.5rem;
}
.om-source-head { display: flex; gap: 0.5rem; align-items: baseline; flex-wrap: wrap; }
.om-source-id {
  font-size: 0.75rem; font-weight: 700; color: #FFFFFF; background: var(--om-teal);
  border-radius: 4px; padding: 0.05rem 0.4rem;
}
.om-source-kind { font-size: 0.75rem; color: var(--om-muted); }
.om-source-title { font-weight: 600; color: var(--om-ink); margin: 0.25rem 0; line-height: 1.35; }
.om-source-title a { color: var(--om-ink); text-decoration: underline; text-decoration-color: var(--om-line); }
.om-source-title a:hover { text-decoration-color: var(--om-teal); }
.om-source-cite { font-size: 0.82rem; color: var(--om-muted); }
.om-source details { margin-top: 0.4rem; }
.om-source summary { font-size: 0.8rem; color: var(--om-teal); cursor: pointer; }
.om-source blockquote {
  margin: 0.5rem 0 0 0; padding: 0.5rem 0.75rem; border-left: 3px solid var(--om-line);
  font-size: 0.85rem; color: var(--om-ink); background: var(--om-canvas); white-space: pre-wrap;
}

/* ---------- Diversos ---------- */
.om-disclaimer { text-align: center; color: var(--om-muted); font-size: 0.75rem; margin-top: 2rem; }
.om-quota { font-size: 0.8rem; color: var(--om-muted); }
[data-testid="stTabs"] button p { font-weight: 500; }
@media (max-width: 640px) {
  .om-hero h2 { font-size: 1.5rem; }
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


def render_hero() -> None:
    st.markdown(
        """
<div class="om-hero">
  <h2>Pergunte como perguntaria a um professor de clínica.</h2>
  <p>O OdontoMind busca no PubMed, SciELO, Europe PMC e no Compêndio Clínico, responde primeiro o que você perguntou
  e depois explica, com os trechos originais de cada fonte.</p>
</div>
<ol class="om-steps">
  <li><b>1</b>Resposta direta</li>
  <li><b>2</b>Explicação completa</li>
  <li><b>3</b>Nível de evidência</li>
  <li><b>4</b>Trechos literais e fontes</li>
</ol>
""",
        unsafe_allow_html=True,
    )


_CITE_RE = re.compile(r"\[(F\d+(?:\s*[,;]\s*F?\d+)*)\]")


def _style_citations(markdown_text: str) -> str:
    """Transforma [F1, F3] em pequenas etiquetas visuais (o texto continua legível sem CSS).
    Neutraliza qualquer HTML vindo do modelo antes de renderizar com unsafe_allow_html."""
    markdown_text = markdown_text.replace("<", "&lt;")
    return _CITE_RE.sub(lambda m: f'<span class="om-cite">{html.escape(m.group(1))}</span>', markdown_text)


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


def render_answer(answer: str, key: str) -> None:
    parts = split_answer(answer)
    if parts["direct"]:
        with st.container(key=f"direct_{key}"):
            st.markdown('<div class="om-direct-label">Resposta direta</div>', unsafe_allow_html=True)
            st.markdown(_style_citations(parts["direct"]), unsafe_allow_html=True)
    if parts["rest"]:
        st.markdown(_style_citations(parts["rest"]), unsafe_allow_html=True)


def render_meta(items: List[str]) -> None:
    chips = "".join(f'<span class="om-chip">{html.escape(i)}</span>' for i in items if i)
    if chips:
        st.markdown(f'<div class="om-meta">{chips}</div>', unsafe_allow_html=True)


def _source_card(idx: int, src: Dict[str, Any]) -> str:
    esc = lambda v: html.escape(str(v or ""))
    excerpt = esc(src.get("text", ""))
    if src.get("doc_type") == "article":
        kind = esc(src.get("repo_badge", "Artigo científico"))
        title = esc(src.get("title") or "Artigo sem título")
        url = src.get("url") or (f"https://doi.org/{src['doi']}" if src.get("doi") else "")
        title_html = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{title}</a>' if url else title
        cite_parts = [f"{esc(src.get('authors'))} ({esc(src.get('year'))})", f"<i>{esc(src.get('journal'))}</i>"]
        if src.get("page"):
            cite_parts.append(f"Seção: {esc(src.get('page'))}")
        if src.get("doi"):
            cite_parts.append(f"DOI {esc(src.get('doi'))}")
    else:
        kind = "📘 Livro / Compêndio"
        title_html = esc((src.get("title") or src.get("source", "Livro")).replace("_", " "))
        cite_parts = [f"Página {esc(src.get('page'))}", esc(src.get("authors"))]
    cite = " · ".join(p for p in cite_parts if p and p.strip() not in ("()", "<i></i>"))
    return (
        f'<div class="om-source"><div class="om-source-head"><span class="om-source-id">F{idx}</span>'
        f'<span class="om-source-kind">{kind}</span></div>'
        f'<div class="om-source-title">{title_html}</div><div class="om-source-cite">{cite}</div>'
        f'<details><summary>Ver trecho enviado à IA</summary><blockquote>{excerpt}</blockquote></details></div>'
    )


def render_sources(sources: List[Dict[str, Any]], label: Optional[str] = None) -> None:
    if not sources:
        return
    with st.expander(label or f"📚 Fontes consultadas ({len(sources)})"):
        st.markdown("".join(_source_card(i, s) for i, s in enumerate(sources, 1)), unsafe_allow_html=True)


def render_disclaimer() -> None:
    st.markdown(
        '<div class="om-disclaimer">O OdontoMind apoia a decisão clínica, não a substitui. '
        "Confira sempre as condutas nas fontes primárias citadas.</div>",
        unsafe_allow_html=True,
    )
