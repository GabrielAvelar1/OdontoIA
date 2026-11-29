"""
Verificador de citações literais.

A IA é instruída a copiar trechos EXATOS das fontes na seção "Comprovação textual". Este módulo confere,
sem usar IA, se cada trecho entre aspas realmente existe no texto da fonte citada ([Fn]).

Status possíveis:
- "exato":     o trecho está na fonte citada (ignorando acentos, maiúsculas e pontuação);
- "parecido":  está na fonte citada e só muda algo que não altera o sentido (ex.: exhibits/exhibited);
- "outra":     não está na fonte citada, mas está em outra fonte da lista (número [Fn] trocado);
- "alterado":  há um trecho quase igual em uma fonte, mas com diferenças que podem mudar o sentido
               (número, unidade, negação, "increased" no lugar de "decreased"...);
- "ausente":   não foi encontrado em nenhuma fonte → possível alucinação.
"""
import html
import os
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

_SECTION_RE = re.compile(r"^#{2,4}[^\n]*Comprova[çc][ãa]o textual[^\n]*$", re.IGNORECASE | re.MULTILINE)
_QUOTE_RE = re.compile(r'[“"]([^"“”]{12,}?)[”"]')
_FN_RE = re.compile(r"\[?F(\d+)\]?")
MIN_FRAGMENT = 20


# Sinais que mudam o sentido viram palavras; o resto da pontuação é ignorado
_SYMBOLS = {"µ": "u", "μ": "u", "%": " pct ", "≤": " lte ", "≥": " gte ", "<": " lt ", ">": " gt ", "±": " pm "}


def _norm(text: str) -> str:
    text = re.sub(r"</?[A-Za-z][^<>]*>", " ", html.unescape(text or ""))
    # A extração do texto às vezes gruda o título na frase seguinte ("sitesA periodontitis case...")
    text = re.sub(r"(?<=[a-zà-ÿ]{3})(?=[A-ZÀ-Ý])", " ", text).lower()
    text = text.replace("<=", "≤").replace(">=", "≥")
    for symbol, word in _SYMBOLS.items():
        text = text.replace(symbol, word)
    text = re.sub(r"(^|[\s(\[=])[-−–](?=\d)", r"\1 neg ", text)
    # Mantém decimais inteiros: senão "4 mg" seria encontrado dentro de "4,4 mg"
    text = re.sub(r"(?<=\d)[.,·](?=\d)", "p", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


SIMILAR = 0.9
_FILLERS = {"the", "an", "that"}
_NEGATIONS = {"no", "not", "nao"}
_INFLECTIONS = {"", "e", "s", "es", "d", "ed", "ing", "m", "ram"}


def _same_word(a: str, b: str) -> bool:
    """Mesma palavra com outra terminação (exhibits/exhibited). Números nunca são equivalentes."""
    if a == b:
        return True
    if re.search(r"\d", a + b):
        return False
    root = len(os.path.commonprefix([a, b]))
    return root >= 4 and a[root:] in _INFLECTIONS and b[root:] in _INFLECTIONS


def _harmless(quote_words: List[str], source_words: List[str]) -> bool:
    """
    A diferença só é aceita se for artigo, terminação da palavra ou palavra partida na quebra de linha.
    Qualquer outra é recusada: listar só o que é perigoso deixaria passar trocas como increased/decreased.
    """
    a = [w for w in quote_words if w not in _FILLERS]
    b = [w for w in source_words if w not in _FILLERS]
    if len(a) == len(b):
        return all(_same_word(x, y) for x, y in zip(a, b))
    joined = "".join(a)
    return joined == "".join(b) and not re.search(r"\d", joined) and not _NEGATIONS & {*a, *b}


def _compare(fragment: str, source: str) -> Tuple[float, bool]:
    """Compara o trecho com a parte correspondente da fonte: (semelhança de 0 a 1, mantém o sentido?)."""
    if not fragment or not source:
        return 0.0, False
    if f" {fragment} " in f" {source} ":
        return 1.0, True
    words, src = fragment.split(), source.split()
    longest = SequenceMatcher(None, words, src, autojunk=False).find_longest_match(0, len(words), 0, len(src))
    if not longest.size:
        return 0.0, False
    # Acha onde o trecho começa e termina na fonte; texto vizinho não pode baixar a nota
    low = max(0, longest.b - longest.a - 5)
    window = src[low:longest.b - longest.a + len(words) + 5]
    blocks = [b for b in SequenceMatcher(None, words, window, autojunk=False).get_matching_blocks() if b.size]
    first, last = blocks[0], blocks[-1]
    span = window[max(0, first.b - first.a):last.b + len(words) - last.a]
    score = SequenceMatcher(None, fragment, " ".join(span), autojunk=False).ratio()
    changes = SequenceMatcher(None, words, span, autojunk=False).get_opcodes()
    return score, all(tag == "equal" or _harmless(words[i:j], span[k:m]) for tag, i, j, k, m in changes)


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
        # Trecho curto com número também conta: pode ser uma dose
        fragments = [f for f in fragments if len(f) >= MIN_FRAGMENT or re.search(r"\d", f)] or [_norm(q["quote"])]

        def compare_in(idx: Optional[int]) -> Tuple[float, bool]:
            if idx is None or not (0 <= idx < len(norm_sources)):
                return 0.0, False
            pairs = [_compare(f, norm_sources[idx]) for f in fragments]
            return min(score for score, _ in pairs), all(same for _, same in pairs)

        cited_idx = q["fn"] - 1 if q["fn"] else None
        cited_score, cited_same = compare_in(cited_idx)
        others = [(*compare_in(i), i + 1) for i in range(len(norm_sources))]
        # (mantém o sentido, semelhança, número da fonte) da melhor opção entre todas as fontes
        best_same, best_score, best_fn = max(((same, score, fn) for score, same, fn in others
                                              if score >= SIMILAR), default=(False, 0.0, None))
        if cited_same and cited_score == 1.0:
            status, where = "exato", q["fn"]
        elif cited_same and cited_score >= SIMILAR:
            status, where = "parecido", q["fn"]
        elif best_same:
            status, where = "outra", best_fn
        elif cited_score >= SIMILAR:
            status, where = "alterado", q["fn"]
        elif best_score >= SIMILAR:
            status, where = "alterado", best_fn
        else:
            status, where = "ausente", None
        results.append({**q, "status": status, "found_in": where, "score": round(cited_score, 3)})
    return results


def summarize(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    ok = sum(1 for r in results if r["status"] in ("exato", "parecido"))
    return {
        "total": len(results),
        "ok": ok,
        # Fontes que têm pelo menos um trecho conferido
        "quoted": sorted({r["fn"] for r in results if r["status"] in ("exato", "parecido") and r["fn"]}),
        "wrong_source": sum(1 for r in results if r["status"] == "outra"),
        "altered": sum(1 for r in results if r["status"] == "alterado"),
        "missing": sum(1 for r in results if r["status"] == "ausente"),
    }
