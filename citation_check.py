"""
Verificador de citações literais.

A IA é instruída a copiar trechos EXATOS das fontes na seção "Comprovação textual". Este módulo confere,
sem usar IA, se cada trecho entre aspas realmente existe no texto da fonte citada ([Fn]).

Status possíveis:
- "exato":     o trecho está na fonte citada (ignorando acentos, maiúsculas e pontuação);
- "parecido":  está na fonte citada com pequenas diferenças (≥ 90% dos caracteres coincidem em ordem);
- "outra":     não está na fonte citada, mas está em outra fonte da lista (número [Fn] trocado);
- "ausente":   não foi encontrado em nenhuma fonte → possível alucinação.
"""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, List

_SECTION_RE = re.compile(r"^#{2,4}[^\n]*Comprova[çc][ãa]o textual[^\n]*$", re.IGNORECASE | re.MULTILINE)
_QUOTE_RE = re.compile(r'[“"]([^"“”]{12,}?)[”"]')
_FN_RE = re.compile(r"\[?F(\d+)\]?")
MIN_FRAGMENT = 20


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _similarity(fragment: str, source: str) -> float:
    """Fração do trecho que aparece, em ordem, dentro da fonte (1.0 = idêntico)."""
    if not fragment or not source:
        return 0.0
    if fragment in source:
        return 1.0
    matcher = SequenceMatcher(None, fragment, source, autojunk=False)
    longest = matcher.find_longest_match(0, len(fragment), 0, len(source))
    # Compara o trecho com a janela da fonte ao redor do maior bloco em comum
    start = max(0, longest.b - longest.a - 20)
    window = source[start:start + len(fragment) + 40]
    return SequenceMatcher(None, fragment, window, autojunk=False).ratio()


def extract_quotes(answer: str) -> List[Dict[str, Any]]:
    """Encontra os trechos entre aspas da seção 'Comprovação textual' e a fonte [Fn] de cada um."""
    match = _SECTION_RE.search(answer)
    if not match:
        return []
    section = answer[match.end():]
    nxt = re.search(r"^#{2,4}\s", section, flags=re.MULTILINE)
    if nxt:
        section = section[: nxt.start()]

    quotes = []
    for line_no, line in enumerate(section.splitlines()):
        stripped = line.strip()
        if not stripped or stripped.startswith("↳") or "tradução" in stripped.lower()[:30]:
            continue  # linhas de tradução não são citação literal
        found = _QUOTE_RE.findall(stripped)
        if not found:
            continue
        fn = _FN_RE.search(stripped[stripped.rfind(found[-1]) + len(found[-1]):] or stripped)
        quotes.append({
            "line": line.rstrip(),
            "quote": max(found, key=len).strip(),
            "fn": int(fn.group(1)) if fn else None,
        })
    return quotes


def check_quotes(answer: str, sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    norm_sources = [_norm(s.get("text", "")) for s in sources]
    results = []
    for q in extract_quotes(answer):
        # Trechos com reticências viram fragmentos verificados separadamente
        fragments = [_norm(f) for f in re.split(r"\.\.\.|…|\[\.\.\.\]", q["quote"])]
        fragments = [f for f in fragments if len(f) >= MIN_FRAGMENT] or [_norm(q["quote"])]

        def score_in(idx: int) -> float:
            if idx is None or not (0 <= idx < len(norm_sources)):
                return 0.0
            return min(_similarity(f, norm_sources[idx]) for f in fragments)

        cited_idx = q["fn"] - 1 if q["fn"] else None
        cited_score = score_in(cited_idx)
        if cited_score >= 0.999:
            status, where = "exato", q["fn"]
        elif cited_score >= 0.9:
            status, where = "parecido", q["fn"]
        else:
            best = max(range(len(norm_sources)), key=score_in, default=None)
            best_score = score_in(best) if best is not None else 0.0
            if best_score >= 0.9:
                status, where = "outra", best + 1
            else:
                status, where = "ausente", None
        results.append({**q, "status": status, "found_in": where, "score": round(cited_score, 3)})
    return results


def summarize(results: List[Dict[str, Any]]) -> Dict[str, int]:
    ok = sum(1 for r in results if r["status"] in ("exato", "parecido"))
    return {
        "total": len(results),
        "ok": ok,
        "wrong_source": sum(1 for r in results if r["status"] == "outra"),
        "missing": sum(1 for r in results if r["status"] == "ausente"),
    }
