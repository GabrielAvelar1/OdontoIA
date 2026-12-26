"""
Referências bibliográficas das fontes citadas: ABNT (NBR 6023), Vancouver e arquivo RIS (Zotero, Mendeley, EndNote).

Usa só o que as bases informaram. Um dado que falta (volume, páginas) é omitido, nunca inventado: a tela avisa
para conferir antes de entregar o trabalho.
"""
import html
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from evidence import normalize_doi

# Manuais oficiais do acervo: o PDF não informa esses dados
MANUALS = {
    "MS_2009_Guia_Recomendacoes_Uso_Fluoretos": {
        "title": "Guia de recomendações para o uso de fluoretos no Brasil", "year": "2009", "pages": "56",
        "series": "(Série A. Normas e Manuais Técnicos)"},
    "MS_2019_Guia_Saude_Bucal_Pessoa_com_Deficiencia": {
        "title": "Guia de Atenção à Saúde Bucal da Pessoa com Deficiência", "year": "2019", "pages": "120",
        "isbn": "978-85-334-2743-3"},
}

_MONTHS = ("jan.", "fev.", "mar.", "abr.", "maio", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez.")
_SUFFIXES = {"filho", "neto", "junior", "júnior", "sobrinho", "segundo", "jr", "jr."}
_PARTICLES = {"da", "de", "do", "das", "dos", "e", "del", "di", "van", "von", "der", "den", "la", "le"}
_GROUP_RE = re.compile(
    r"\b(association|society|group|committee|council|federation|organi[sz]ation|academy|collaboration|network|"
    r"consortium|college|minist[eé]rio|ministry|sociedade|associa[cç][aã]o|grupo|comit[eê]|conselho|universidade|"
    r"university|institute?|center|centre|panel|team)\b", re.IGNORECASE)


def clean(value: Any) -> str:
    """Tira marcas HTML que algumas bases deixam no título ("<i>in vitro</i>") e espaços repetidos."""
    text = re.sub(r"</?[A-Za-z][^<>]*>", "", html.unescape(html.unescape(str(value or ""))))
    return re.sub(r"\s+", " ", text).strip()


def split_name(name: str) -> Tuple[str, str]:
    """(sobrenome, prenomes). Entende "Yao YX" (PubMed), "Maria da Silva Filho" (OpenAlex) e "Silva, M.".
    Prenomes vazios indicam um grupo ou entidade."""
    name = clean(name).strip(" ,;")
    if "," in name:
        last, first = name.split(",", 1)
        return last.strip(), first.strip()
    words = name.split()
    if len(words) < 2 or _GROUP_RE.search(name):
        return name, ""
    # PubMed e Europe PMC: iniciais no fim ("van der Berg JH", "Silva Jr AB")
    if re.fullmatch(r"[A-ZÀ-Þ]{1,3}", words[-1]) and not name.isupper():
        return " ".join(words[:-1]), words[-1]
    size = 2 if words[-1].lower() in _SUFFIXES and len(words) > 2 else 1
    return " ".join(words[-size:]), " ".join(words[:-size])


def _initials(first: str) -> List[str]:
    if re.fullmatch(r"[A-ZÀ-Þ]{1,3}", first):
        return list(first)
    return [w[0].upper() for w in re.split(r"[\s.\-]+", first) if w and w.lower() not in _PARTICLES]


def _authors(src: Dict[str, Any]) -> Tuple[List[str], bool]:
    """Nomes informados e se a lista está cortada ("et al.")."""
    full = [n.strip() for n in str(src.get("authors_full") or "").split(";") if n.strip()]
    if full:
        return full, False
    text = clean(src.get("authors"))
    if not text or re.match(r"autores\b", text, re.IGNORECASE):
        return [], False
    short = re.sub(r",?\s*et al\.?$", "", text)
    return [n.strip() for n in short.split(",") if n.strip()], short != text


def _abnt_name(name: str) -> str:
    last, first = split_name(name)
    if not first:
        return last.upper()
    if re.fullmatch(r"[A-ZÀ-Þ]{1,3}", first):
        first = " ".join(f"{c}." for c in first)
    return f"{last.upper()}, {first}"


def _vancouver_name(name: str) -> str:
    last, first = split_name(name)
    return f"{last} {''.join(_initials(first))}".strip()


def _sentence(text: str) -> str:
    return text if not text or text[-1] in ".?!" else text + "."


def _link(src: Dict[str, Any]) -> str:
    doi = normalize_doi(src.get("doi"))
    url = f"https://doi.org/{doi}" if doi else str(src.get("url") or "").strip()
    return url if re.match(r"https?://\S+$", url) else ""


def _manual(src: Dict[str, Any]) -> Optional[Dict[str, str]]:
    return MANUALS.get(re.sub(r"\.pdf$", "", str(src.get("source") or ""), flags=re.IGNORECASE))


def manual_title(src: Dict[str, Any]) -> str:
    return (_manual(src) or {}).get("title", "")


def can_cite(src: Dict[str, Any]) -> bool:
    """Artigos e manuais oficiais. O Compêndio é uma síntese do app e não pode ir para a lista de referências."""
    return bool(_manual(src)) or (src.get("doc_type") == "article" and bool(clean(src.get("title"))))


def abnt(src: Dict[str, Any], today: Optional[date] = None) -> str:
    today = today or date.today()
    manual = _manual(src)
    if manual:
        parts = [f"BRASIL. Ministério da Saúde. {manual['title']}. Brasília: Ministério da Saúde, {manual['year']}. "
                 f"{manual['pages']} p.", manual.get("series", ""), f"ISBN {manual['isbn']}." if manual.get("isbn") else ""]
        return " ".join(p for p in parts if p)
    names, cut = _authors(src)
    # A NBR 6023 permite citar só o primeiro autor seguido de "et al." quando há quatro ou mais
    if names and (cut or len(names) > 3):
        authors = f"{_abnt_name(names[0])} et al."
    else:
        authors = _sentence("; ".join(map(_abnt_name, names)))
    # O PubMed junta o subtítulo ("Medicina oral : official publication of..."): basta o título
    journal = clean(src.get("journal_full") or src.get("journal")).split(" : ")[0]
    details = [journal, f"v. {src['volume']}" if src.get("volume") else "", f"n. {src['issue']}" if src.get("issue") else "",
               f"p. {src['pages']}" if src.get("pages") else "", str(src.get("year") or "")[:4]]
    text = " ".join(p for p in (authors, _sentence(clean(src.get("title"))), _sentence(", ".join(d for d in details if d))) if p)
    doi, link = normalize_doi(src.get("doi")), _link(src)
    if doi:
        text += f" DOI: {doi}."
    if link:
        text += f" Disponível em: {link}. Acesso em: {today.day} {_MONTHS[today.month - 1]} {today.year}."
    return text


def vancouver(src: Dict[str, Any]) -> str:
    manual = _manual(src)
    if manual:
        return (f"Brasil. Ministério da Saúde. {manual['title']}. Brasília: Ministério da Saúde; {manual['year']}. "
                f"{manual['pages']} p.")
    names, cut = _authors(src)
    authors = ", ".join(map(_vancouver_name, names[:6])) + (", et al" if cut or len(names) > 6 else "")
    issue = f"({src['issue']})" if src.get("issue") else ""
    volume = f"{src.get('volume') or ''}{issue}"
    where = str(src.get("year") or "")[:4] + (f";{volume}" if volume else "") + (f":{src['pages']}" if src.get("pages") else "")
    doi, link = normalize_doi(src.get("doi")), _link(src)
    parts = [_sentence(authors), _sentence(clean(src.get("title"))), _sentence(clean(src.get("journal"))), _sentence(where)]
    text = " ".join(p for p in parts if p)
    return f"{text} doi: {doi}" if doi else (f"{text} Disponível em: {link}" if link else text)


def ris(sources: Iterable[Dict[str, Any]]) -> str:
    """Arquivo que o Zotero, o Mendeley e o EndNote importam."""
    lines: List[str] = []

    def add(tag: str, value: Any) -> None:
        value = clean(value)
        if value:
            lines.append(f"{tag}  - {value}")

    for src in sources:
        manual = _manual(src)
        if manual:
            for tag, value in (("TY", "BOOK"), ("AU", "Brasil. Ministério da Saúde"), ("TI", manual["title"]), ("PY", manual["year"]),
                               ("PB", "Ministério da Saúde"), ("CY", "Brasília"), ("SN", manual.get("isbn"))):
                add(tag, value)
        else:
            add("TY", "JOUR")
            for name in _authors(src)[0]:
                last, first = split_name(name)
                if re.fullmatch(r"[A-ZÀ-Þ]{1,3}", first):
                    first = " ".join(f"{c}." for c in first)
                add("AU", f"{last}, {first}" if first else last)
            first_page, _, last_page = str(src.get("pages") or "").partition("-")
            for tag, value in (("TI", src.get("title")), ("T2", src.get("journal_full") or src.get("journal")),
                               ("PY", str(src.get("year") or "")[:4]), ("VL", src.get("volume")), ("IS", src.get("issue")),
                               ("SP", first_page), ("EP", last_page), ("DO", normalize_doi(src.get("doi"))), ("UR", _link(src))):
                add(tag, value)
        lines.append("ER  - ")
        lines.append("")
    return "\r\n".join(lines)
