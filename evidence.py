"""
Classificação do nível de evidência de um artigo a partir do TIPO DE PUBLICAÇÃO informado pelas bases
(PubMed "pubtype", Europe PMC "pubTypeList"). Segue a pirâmide clássica da Odontologia Baseada em Evidências.

rank 1 = evidência mais forte ... rank 6 = mais fraca; 0 = não classificado.
"""
import re
from typing import Any, Dict, Iterable, Set, Tuple

LEVELS = {
    1: "Diretriz / Revisão sistemática",
    2: "Ensaio clínico randomizado",
    3: "Ensaio clínico não randomizado",
    4: "Estudo observacional",
    5: "Revisão narrativa",
    6: "Relato de caso / opinião",
    7: "Estudo laboratorial (in vitro / animal)",
    0: "Tipo de estudo não informado",
}

# Estudos de bancada ou em animais não são evidência clínica direta, mesmo quando o PubMed os
# marca como "Comparative Study" ou "Randomized"
_LAB_TITLE = r"in vitro|in-vitro|\bex vivo|\brats?\b|\bmice\b|\bmurine\b|\banimal model|\bbovine\b|\bextracted teeth\b|estudo laboratorial|in situ"

# Ordem importa: o primeiro padrão que casar define o nível
_RULES = [
    (1, r"practice guideline|guideline|consensus|systematic review|meta-analysis|network meta|cochrane"),
    (2, r"randomized controlled trial|randomised controlled trial"),
    (3, r"controlled clinical trial|clinical trial|equivalence trial|pragmatic"),
    (4, r"observational|cohort|case-control|cross-sectional|comparative study|multicenter study|evaluation study"),
    (5, r"\breview\b"),
    (6, r"case reports?|editorial|comment|letter|news"),
]

# Padrões no título, usados só quando a base não informa o tipo (ex.: OpenAlex/SciELO)
_TITLE_RULES = [
    (1, r"systematic review|meta-analys|umbrella review|revis[aã]o sistem[aá]tica|metan[aá]lise"),
    # Pesquisa sobre o que as pessoas sabem ou fazem com uma diretriz não é a diretriz
    (4, r"\bsurvey\b|\bquestionnaire|\bknowledge\b.*\b(?:students?|dentists?|practi[ct])|\bconhecimento d[eo]s? "),
    (1, r"guideline|diretriz|consenso"),
    (2, r"randomi[sz]ed|randomizad|ensaio cl[ií]nico randomizado"),
    (4, r"cohort|coorte|cross-sectional|transversal|case-control|caso-controle"),
    (6, r"case report|relato de caso"),
    (5, r"\breview\b|revis[aã]o de literatura|revis[aã]o narrativa"),
]


# O Europe PMC (e às vezes o PubMed) marca revisões sistemáticas só como "Review": o título desfaz a dúvida.
# O protocolo de uma revisão ainda não tem resultados
_SYSTEMATIC_TITLE = r"systematic review|meta-analys|umbrella review|revis[aã]o sistem[aá]tica|metan[aá]lise"
_PROTOCOL_TITLE = r"\bprotocol\b|\bprotocolo\b"


# "Retraction:" só com dois-pontos: em odontologia, "retraction" também é afastar a gengiva ou mover dentes
_RETRACTED_TITLE = r"^\W*(retracted|retraction|artigo retratado|retratado|retrata[cç][aã]o)( article| paper| notice| note)?\s*[:\]]"


def is_retracted(article: Dict[str, Any]) -> bool:
    """Artigo retratado (invalidado por erro ou fraude) ou aviso de retratação, segundo a base ou o título."""
    types = " | ".join(t.lower() for t in article.get("pubtypes") or [] if t)
    return (
        bool(article.get("is_retracted"))
        or bool(re.search(r"retracted publication|retraction of publication|retraction notice", types))
        or bool(re.match(_RETRACTED_TITLE, (article.get("title") or "").lower()))
    )


def normalize_doi(doi: Any) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", str(doi or "").strip().lower())


def in_retracted(article: Dict[str, Any], retracted: Set[str]) -> bool:
    """`retracted`: PMIDs e DOIs devolvidos por AcademicSearchService.find_retracted."""
    return bool({str(article.get("pmid") or ""), normalize_doi(article.get("doi"))} & retracted)


def classify(pubtypes: Iterable[str], journal: str = "", title: str = "") -> Tuple[int, str]:
    """Retorna (rank, rótulo em português) do nível de evidência."""
    types = " | ".join(t.lower() for t in pubtypes if t)
    if "cochrane" in (journal or "").lower():
        return 1, LEVELS[1]
    title_l = (title or "").lower()
    if re.search(_LAB_TITLE, title_l) and not re.search(r"systematic review|meta-analys", title_l):
        return 7, LEVELS[7]
    systematic_title = re.search(_SYSTEMATIC_TITLE, title_l) and not re.search(_PROTOCOL_TITLE, title_l)
    for rank, pattern in _RULES:
        if types and re.search(pattern, types):
            # Um comentário ou carta sobre uma revisão continua sendo opinião, mesmo com "Review" na lista
            if rank == 5 and systematic_title and not re.search(_RULES[-1][1], types):
                rank = 1
            return rank, LEVELS[rank]
    if re.search(_SYSTEMATIC_TITLE, title_l) and not systematic_title:
        return 0, LEVELS[0]
    for rank, pattern in _TITLE_RULES:
        if re.search(pattern, title_l):
            return rank, LEVELS[rank]
    return 0, LEVELS[0]


def ranking_bonus(rank: int) -> float:
    """Peso extra no ranqueamento: evidência mais forte sobe na lista."""
    return {1: 0.6, 2: 0.45, 3: 0.3, 4: 0.15, 5: 0.05, 6: -0.15, 7: -0.25}.get(rank, 0.0)


def access_info(article: Dict[str, Any]) -> Dict[str, str]:
    """
    Acesso ao texto completo: 'free' (há versão gratuita), 'paid' (a OpenAlex não conhece nenhuma) ou
    'unknown'. Não diz o que a IA leu: um artigo gratuito pode ter só o resumo entre os trechos.
    """
    if article.get("is_oa") or article.get("has_full_text"):
        pmcid = str(article.get("pmcid") or "")
        url = f"https://pmc.ncbi.nlm.nih.gov/articles/PMC{pmcid.replace('PMC', '')}/" if pmcid else article.get("oa_url") or ""
        return {"access": "free", "free_url": url}
    return {"access": "paid" if article.get("is_oa") is False else "unknown", "free_url": ""}


# Dados do artigo que vão junto com cada trecho, para o cartão e a referência bibliográfica
ARTICLE_FIELDS = ("authors_full", "journal_full", "volume", "issue", "pages", "cited_by")


def article_details(article: Dict[str, Any]) -> Dict[str, Any]:
    """Acesso, citações e dados da referência. Só inclui o que a base informou."""
    return {**access_info(article), **{f: article[f] for f in ARTICLE_FIELDS if article.get(f) not in (None, "")}}


def is_abstract(chunk: Dict[str, Any]) -> bool:
    """O trecho é do resumo do artigo (e não do texto completo)?"""
    return chunk.get("doc_type") == "article" and bool(re.match(r"\s*(resumo|abstract)", str(chunk.get("page") or ""), re.I))
