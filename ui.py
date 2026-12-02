"""Identidade visual e componentes de interface do OdontoMind."""
import html
import re
from typing import Any, Dict, List, Optional

import streamlit as st

from evidence import is_abstract, normalize_doi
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
/* Esconde Share, estrela, editar, Fork e GitHub (Streamlit Cloud). Não esconda stToolbar nem
   stHeader inteiros: o botão » que abre a barra lateral fica dentro deles. */
[data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"] { display: none !important; }
/* A barra superior tem 60px: o espaço acima evita que ela corte o logo */
.block-container { max-width: 980px; padding-top: 4.5rem; padding-bottom: 6rem; }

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

/* Selo de origem e certeza (antes da resposta direta) */
.om-verdict { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 0.5rem; margin: 0 0 0.75rem 0; }
.om-verdict-item {
  border: 1px solid var(--om-line); background: var(--om-surface); border-radius: 8px; padding: 0.6rem 0.85rem;
}
.om-verdict-label {
  font-size: 0.7rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: var(--om-muted);
}
.om-verdict-value { font-weight: 600; font-size: 0.95rem; color: var(--om-ink); margin-top: 0.15rem; }
.om-verdict-detail { font-size: 0.8rem; color: var(--om-muted); margin-top: 0.1rem; }
.om-lvl-alta { border-color: rgba(79, 209, 188, 0.45); background: var(--om-teal-soft); }
.om-lvl-alta .om-verdict-value { color: var(--om-teal); }
.om-lvl-moderada { border-color: rgba(242, 196, 107, 0.45); background: var(--om-amber-soft); }
.om-lvl-moderada .om-verdict-value { color: var(--om-amber); }
.om-lvl-baixa { border-color: rgba(244, 151, 138, 0.45); background: var(--om-red-soft); }
.om-lvl-baixa .om-verdict-value { color: var(--om-red); }
.om-meter { display: inline-flex; gap: 3px; margin-right: 0.4rem; vertical-align: 1px; }
.om-meter i { width: 14px; height: 6px; border-radius: 2px; background: var(--om-line); display: block; }
.om-lvl-alta .om-meter i { background: var(--om-teal); }
.om-lvl-moderada .om-meter i:nth-child(-n+2) { background: var(--om-amber); }
.om-lvl-baixa .om-meter i:first-child { background: var(--om-red); }
.om-verdict-note { font-size: 0.85rem; color: var(--om-ink); margin: 0 0 0.4rem 0; }
.om-verdict-help { font-size: 0.82rem; color: var(--om-muted); margin: 0 0 0.75rem 0; }
.om-verdict-help summary { cursor: pointer; }
.om-verdict-help p, .om-verdict-help li { font-size: 0.82rem; }
@media (max-width: 820px) { .om-verdict { grid-template-columns: 1fr; } }
.om-nosource { font-size: 0.72rem; font-weight: 600; border-radius: 4px; padding: 0 0.35rem; color: var(--om-amber); background: var(--om-amber-soft); font-style: normal; white-space: nowrap; }
.om-check { display: inline-block; font-size: 0.72rem; font-weight: 600; border-radius: 4px; padding: 0 0.35rem; margin-left: 0.3rem; font-style: normal; }
.om-check-ok { color: var(--om-teal); background: var(--om-teal-soft); }
.om-check-warn { color: var(--om-amber); background: var(--om-amber-soft); }
.om-check-bad { color: var(--om-red); background: var(--om-red-soft); }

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
  font-size: 0.75rem; font-weight: 700; color: var(--om-canvas); background: var(--om-teal);
  border-radius: 4px; padding: 0.05rem 0.4rem;
}
.om-source-kind { font-size: 0.75rem; color: var(--om-muted); }
.om-evid {
  display: inline-block; margin-left: 0.35rem; padding: 0 0.4rem; border-radius: 4px; font-weight: 600;
  border: 1px solid var(--om-line); color: var(--om-muted);
}
.om-evid-1, .om-evid-2 { color: var(--om-teal); border-color: rgba(79, 209, 188, 0.45); }
.om-evid-3, .om-evid-4 { color: var(--om-amber); border-color: rgba(242, 196, 107, 0.45); }
.om-evid-5, .om-evid-6, .om-evid-7 { color: var(--om-red); border-color: rgba(244, 151, 138, 0.45); }
.om-source-title { font-weight: 600; color: var(--om-ink); margin: 0.25rem 0; line-height: 1.35; }
.om-source-title a { color: var(--om-ink); text-decoration: underline; text-decoration-color: var(--om-line); }
.om-source-title a:hover { text-decoration-color: var(--om-teal); }
.om-source-cite { font-size: 0.82rem; color: var(--om-muted); }
.om-source-access { font-size: 0.82rem; color: var(--om-ink); margin-top: 0.4rem; line-height: 1.5; }
.om-source-links { display: flex; gap: 0.4rem 1rem; flex-wrap: wrap; margin-top: 0.3rem; font-size: 0.85rem; }
.om-source-links a { color: var(--om-teal); text-decoration: underline; }
.om-source details { margin-top: 0.4rem; }
.om-source summary { font-size: 0.8rem; color: var(--om-teal); cursor: pointer; }
.om-source blockquote {
  margin: 0.5rem 0 0 0; padding: 0.5rem 0.75rem; border-left: 3px solid var(--om-line);
  font-size: 0.85rem; color: var(--om-ink); background: var(--om-canvas); white-space: pre-wrap;
}

/* ---------- Controles junto da caixa de pergunta ---------- */
[data-testid="stBottomBlockContainer"] { padding-bottom: 1.25rem; }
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
  <li><b>1</b>Origem e certeza</li>
  <li><b>2</b>Resposta direta</li>
  <li><b>3</b>Explicação completa</li>
  <li><b>4</b>Trechos literais e fontes</li>
</ol>
""",
        unsafe_allow_html=True,
    )


_CITE_RE = re.compile(r"\[(F\d+(?:\s*[,;]\s*F?\d+)*)\]")


# Marca longa repetida em cada frase cansa a leitura: na tela, vira uma etiqueta curta.
# Só tira os asteriscos quando abrem e fecham a própria marca, para não quebrar um negrito vizinho.
_NO_SOURCE_RE = re.compile(
    r"(?<!\*)\*\([^()\n]{0,40}conhecimento consolidado[^()\n]*\)\*(?!\*)|\([^()\n]{0,40}conhecimento consolidado[^()\n]*\)",
    re.IGNORECASE,
)


def _style_citations(markdown_text: str) -> str:
    """Transforma [F1, F3] em pequenas etiquetas visuais (o texto continua legível sem CSS).
    Neutraliza qualquer HTML vindo do modelo antes de renderizar com unsafe_allow_html."""
    markdown_text = markdown_text.replace("<", "&lt;")
    markdown_text = _NO_SOURCE_RE.sub(
        '<span class="om-nosource" title="Conhecimento consolidado: não localizado nas fontes encontradas">sem fonte</span>',
        markdown_text,
    )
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
    "exato": ("ok", "✓ conferido na fonte"),
    "parecido": ("ok", "✓ conferido (pequenas diferenças)"),
    "outra": ("warn", "⚠ está em outra fonte: F{n}"),
    "alterado": ("bad", "✗ diferente da fonte F{n}: confira"),
    "ausente": ("bad", "✗ não encontrado nas fontes"),
}


def _checks_box(summary: Dict[str, int]) -> str:
    total, ok = summary["total"], summary["ok"]
    if total == 0:
        lvl, value, detail = "moderada", "Sem trechos literais", "A resposta não trouxe citações entre aspas para conferir."
    else:
        lvl = "alta" if ok == total else ("moderada" if ok >= total / 2 else "baixa")
        value = f"{ok} de {total} conferidas"
        parts = []
        if summary["wrong_source"]:
            parts.append(f"{summary['wrong_source']} com número de fonte trocado")
        if summary["altered"]:
            parts.append(f"{summary['altered']} com diferenças que podem mudar o sentido")
        if summary["missing"]:
            parts.append(f"{summary['missing']} não encontrada(s) — possível erro da IA")
        detail = "; ".join(parts) or "Todos os trechos conferem com as fontes citadas."
    return (
        f'<div class="om-verdict-item om-lvl-{lvl}"><div class="om-verdict-label">Citações verificadas</div>'
        f'<div class="om-verdict-value">{html.escape(value)}</div>'
        f'<div class="om-verdict-detail">{html.escape(detail)}</div></div>'
    )


def render_verdict(level: str, reason: str, basis: Dict[str, Any], checks_summary: Optional[Dict[str, int]] = None) -> None:
    level_key = level.lower() if level else ""
    if level_key not in ("alta", "moderada", "baixa"):
        level_key, level = "baixa" if basis["kind"] == "none" else "moderada", "Não informada"
        reason = reason or "O modelo não classificou a certeza desta resposta."
    meter = '<span class="om-meter" aria-hidden="true"><i></i><i></i><i></i></span>'
    st.markdown(
        f'<div class="om-verdict" role="group" aria-label="Origem e certeza da resposta">'
        f'<div class="om-verdict-item"><div class="om-verdict-label">Origem da resposta</div>'
        f'<div class="om-verdict-value">{basis["icon"]} {html.escape(basis["title"])}</div>'
        f'<div class="om-verdict-detail">{html.escape(basis["detail"])}</div></div>'
        f'<div class="om-verdict-item om-lvl-{level_key}"><div class="om-verdict-label">Certeza da resposta direta</div>'
        f'<div class="om-verdict-value">{meter}{html.escape(level)}</div>'
        f'<div class="om-verdict-detail">{html.escape(reason)}</div></div>'
        + (_checks_box(checks_summary) if checks_summary is not None else "")
        + '</div>'
        + "".join(f'<div class="om-verdict-note">{html.escape(note)}</div>' for note in verdict_notes(level, basis))
        + _CERTAINTY_HELP,
        unsafe_allow_html=True,
    )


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


def render_answer(answer: str, key: str, sources: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Desenha a resposta e devolve o resumo da verificação (usado também na avaliação)."""
    conf = extract_confidence(answer)
    answer = conf["body"]
    checks: List[Dict[str, Any]] = []
    summary = None
    if sources is not None and not answer.lstrip().startswith(("⚠️", "❌")):
        checks = check_quotes(answer, sources)
        summary = summarize_checks(checks)
        basis = compute_basis(answer, sources)
        conf.update(limit_confidence(conf["level"], conf["reason"], basis, summary))
        render_verdict(conf["level"], conf["reason"], basis, summary)
    parts = split_answer(answer)
    if parts["direct"]:
        with st.container(key=f"direct_{key}"):
            st.markdown('<div class="om-direct-label">Resposta direta</div>', unsafe_allow_html=True)
            # Gabarito e alerta em linhas próprias (uma quebra simples é ignorada no Markdown)
            direct = re.sub(r"(?m)^(\*\*Gabarito.*)\n(?=\S)|\n(?=⚠️)", r"\1\n\n", parts["direct"])
            st.markdown(_style_citations(direct), unsafe_allow_html=True)
    if parts["rest"]:
        annotated = _annotate_quotes(parts["rest"], checks)
        st.markdown(_render_check_badges(_style_citations(annotated), checks), unsafe_allow_html=True)
    return {"confidence": conf["level"], "checks": summary}


def render_meta(items: List[str]) -> None:
    chips = "".join(f'<span class="om-chip">{html.escape(i)}</span>' for i in items if i)
    if chips:
        st.markdown(f'<div class="om-meta">{chips}</div>', unsafe_allow_html=True)


ACCESS_LABELS = {
    "free": "🟢 Texto completo grátis",
    "paid": "🔒 O texto completo pode exigir assinatura",
    "unknown": "⚪ Acesso ao texto completo não confirmado",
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


def _article_access_html(src: Dict[str, Any], sources: List[Dict[str, Any]]) -> str:
    access = src.get("access") if src.get("access") in ACCESS_LABELS else "unknown"
    read = _read_parts(src, sources)
    text = f"{ACCESS_LABELS[access]} · 🤖 {read}."
    if read == "A IA leu só o resumo" and access != "free":
        text += (" O resumo parece relevante para sua pergunta. Para ver doses, exceções e limites do estudo, "
                 "leia o artigo completo.")
    original = _safe_url(f"https://doi.org/{normalize_doi(src['doi'])}" if src.get("doi") else src.get("url"))
    links = [(original, "Ver artigo original ↗"), (_safe_url(src.get("free_url")), "Abrir versão grátis ↗")]
    links_html = "".join(f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'
                         for url, label in links if url)
    return f'<div class="om-source-access">{text}</div><div class="om-source-links">{links_html}</div>'


def _source_card(idx: int, src: Dict[str, Any], sources: Optional[List[Dict[str, Any]]] = None) -> str:
    esc = lambda v: html.escape(str(v or ""))
    excerpt, summary, access_html = esc(src.get("text", "")), "Ver trecho enviado à IA", ""
    if src.get("doc_type") == "article":
        access_html = _article_access_html(src, sources or [src])
        words = str(src.get("text", "")).split()
        if is_abstract(src) and src.get("access") != "free" and len(words) > EXCERPT_WORDS:
            # O resumo pode ter direitos autorais: a tela mostra só o começo. A IA e a conferência usam o resumo inteiro
            excerpt = esc(" ".join(words[:EXCERPT_WORDS])) + "…"
            summary = "Ver começo do resumo (a IA leu o resumo inteiro)"
        kind = esc(src.get("repo_badge", "Artigo científico"))
        if src.get("evidence_level"):
            rank = int(src.get("evidence_rank") or 0)
            kind += f' <span class="om-evid om-evid-{rank}">{esc(src["evidence_level"])}</span>'
        title = esc(src.get("title") or "Artigo sem título")
        url = _safe_url(src.get("url") or (f"https://doi.org/{src['doi']}" if src.get("doi") else ""))
        title_html = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{title}</a>' if url else title
        cite_parts = [f"{esc(src.get('authors'))} ({esc(src.get('year'))})", f"<i>{esc(src.get('journal'))}</i>"]
        if src.get("page"):
            cite_parts.append(f"Seção: {esc(src.get('page'))}")
        if src.get("doi"):
            cite_parts.append(f"DOI {esc(src.get('doi'))}")
    elif "Compendio_Clinico" in str(src.get("source", "")):
        kind = "📘 Compêndio OdontoMind — síntese didática (não é transcrição dos livros)"
        title_html = "Compêndio Clínico OdontoMind"
        cite_parts = [f"Página {esc(src.get('page'))}", "baseado em Malamed, Hupp/Peterson, Andrade, Cohen, Lindhe, Baratieri e Neville"]
    else:
        kind = "📕 Livro ou manual oficial (PDF)"
        title_html = esc((src.get("title") or src.get("source", "Livro")).replace("_", " "))
        cite_parts = [f"Página {esc(src.get('page'))}", esc(src.get("source"))]
    cite = " · ".join(p for p in cite_parts if p and p.strip() not in ("()", "<i></i>"))
    return (
        f'<div class="om-source"><div class="om-source-head"><span class="om-source-id">F{idx}</span>'
        f'<span class="om-source-kind">{kind}</span></div>'
        f'<div class="om-source-title">{title_html}</div><div class="om-source-cite">{cite}</div>'
        f'{access_html}<details><summary>{summary}</summary><blockquote>{excerpt}</blockquote></details></div>'
    )


def render_sources(sources: List[Dict[str, Any]], label: Optional[str] = None) -> None:
    if not sources:
        return
    with st.expander(label or f"📚 Fontes consultadas ({len(sources)})"):
        st.markdown("".join(_source_card(i, s, sources) for i, s in enumerate(sources, 1)), unsafe_allow_html=True)


def render_disclaimer() -> None:
    st.markdown(
        '<div class="om-disclaimer">O OdontoMind apoia a decisão clínica, não a substitui. '
        "Confira sempre as condutas nas fontes primárias citadas.</div>",
        unsafe_allow_html=True,
    )
