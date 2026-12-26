import os
import re
import json
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, List, Dict, Any, Optional, Set, Tuple

import numpy as np

from evidence import ARTICLE_FIELDS, article_details, classify as classify_evidence, in_retracted, is_retracted, normalize_doi, ranking_bonus
from exam import is_exam_question
import supabase_store
from dotenv import load_dotenv

load_dotenv()

# Garante uso do armazenamento de certificados do sistema Windows
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

# Stopwords conversacionais em português que atrapalham buscas acadêmicas no SciELO/OpenAlex
PT_CONVERSATIONAL_STOPWORDS = {
    "qual", "quais", "como", "fazer", "feito", "feita", "passo", "passos", "para",
    "uma", "um", "uns", "umas", "dos", "das", "nos", "nas", "pelo", "pela", "sobre",
    "entre", "deve", "ser", "sao", "foi", "esta", "este", "isso", "aquele", "com",
    "sem", "por", "que", "quando", "onde", "segundo", "literatura", "artigos",
    "existe", "existem", "diferenca", "melhor", "pior", "pode", "podem", "fale",
    "explique", "descreva", "queria", "saber", "sobre", "protocolo", "conduta",
    # Comandos de prova: sem o planejador, ocupariam o lugar do assunto na busca
    "assinale", "marque", "julgue", "indique", "considere", "alternativa", "alternativas", "afirmativa",
    "afirmativas", "assertiva", "assertivas", "afirmacao", "afirmacoes", "questao", "enunciado", "item", "itens",
    "correta", "corretas", "correto", "corretos", "incorreta", "incorretas", "incorreto", "incorretos",
    "verdadeira", "verdadeiras", "verdadeiro", "verdadeiros", "falsa", "falsas", "falso", "falsos",
    "seguinte", "seguintes", "seguir", "exceto", "respeito"
}

# Dicionário ampliado de tradução clínica PT -> EN (MeSH e termos livres)
TERMOS_ODONTO_PT_EN = {
    "extracao de dentes posteriores": "posterior tooth extraction molar premolar surgical technique forceps",
    "extracao de dente posterior": "posterior tooth extraction molar premolar surgical technique forceps",
    "dentes posteriores": "posterior teeth molar premolar",
    "dente posterior": "posterior tooth molar premolar",
    "dentes anteriores": "anterior teeth incisor canine",
    "extracao dentaria": "tooth extraction exodontia surgical technique",
    "extracao": "tooth extraction exodontia",
    "extração": "tooth extraction exodontia",
    "exodontia": "tooth extraction exodontia oral surgery",
    "terceiro molar": "third molar extraction impacted",
    "siso": "third molar extraction",
    "sindesmotomia": "syndestomotomy mucoperiosteal flap tooth extraction",
    "forceps": "dental extraction forceps technique",
    "fórceps": "dental extraction forceps technique",
    "alavanca": "dental elevator luxation extraction",
    "odontoseccao": "tooth sectioning coronectomy osteotomy extraction",
    "odontosecção": "tooth sectioning osteotomy extraction",
    "alveolite": "alveolar osteitis dry socket management",
    "comunicacao bucossinusal": "oroantral communication fistula closure",
    "clareamento dental": "tooth bleaching whitening sensitivity",
    "clareamento": "tooth bleaching whitening",
    "implante dentario": "dental implants osseointegration",
    "implantes dentarios": "dental implants",
    "implante": "dental implants",
    "implantes": "dental implants",
    "peri-implantite": "peri-implantitis treatment",
    "periimplantite": "peri-implantitis treatment",
    "mucosite peri-implantar": "peri-implant mucositis treatment",
    "periodontite": "periodontitis periodontal therapy scaling",
    "gengivite": "gingivitis biofilm control",
    "curetas gracey": "Gracey curettes scaling root planing periodontal",
    "raspagem": "scaling and root planing subgingival periodontal",
    "endodontia": "endodontics root canal treatment",
    "tratamento de canal": "root canal treatment endodontic preparation irrigation",
    "abertura coronaria": "endodontic access cavity preparation",
    "hipoclorito de sodio": "sodium hypochlorite root canal irrigation",
    "canal": "root canal treatment endodontics",
    "anestesia local": "dental local anesthesia nerve block technique",
    "anestesia": "dental local anesthesia nerve block",
    "anestesico": "local anesthetics dentistry dosage",
    "anestésico": "local anesthetics dentistry dosage",
    "bloqueio alveolar inferior": "inferior alveolar nerve block technique",
    "lidocaina": "lidocaine epinephrine dental anesthesia maximum dose",
    "articaina": "articaine dental anesthesia",
    "mepivacaina": "mepivacaine dental anesthesia",
    "prilocaina": "prilocaine felypressin dental anesthesia",
    "bupivacaina": "bupivacaine dental anesthesia",
    "ibuprofeno": "ibuprofen",
    "paracetamol": "acetaminophen",
    "dipirona": "dipyrone",
    "analgesico": "postoperative pain analgesics",
    "anti-inflamatorio": "anti-inflammatory agents",
    "corticoide": "corticosteroids",
    "amoxicilina": "amoxicillin",
    "clindamicina": "clindamycin",
    "azitromicina": "azithromycin",
    "antibiotico": "antibiotics",
    "clorexidina": "chlorhexidine mouthwash",
    "fluor": "fluoride",
    "fluorose": "dental fluorosis",
    "creme dental": "fluoride toothpaste",
    "dentifricio": "fluoride toothpaste",
    "verniz fluoretado": "fluoride varnish",
    "selante": "pit and fissure sealants",
    "mucosite oral": "oral mucositis prevention",
    "osteonecrose": "medication-related osteonecrosis of the jaw",
    "bisfosfonato": "bisphosphonate osteonecrosis of the jaw",
    "penfigoide": "mucous membrane pemphigoid",
    "penfigo vulgar": "pemphigus vulgaris",
    "liquen plano": "oral lichen planus",
    "candidiase": "oral candidiasis",
    "leucoplasia": "oral leukoplakia",
    "herpes": "herpes simplex oral",
    "xerostomia": "xerostomia",
    "halitose": "halitosis",
    "diabetes": "diabetes mellitus",
    "diabetico": "diabetes mellitus",
    "hipertenso": "hypertension",
    "anticoagulante": "anticoagulants dental extraction bleeding",
    "paralisia cerebral": "cerebral palsy dental care",
    "crianca": "children",
    "pulpotomia": "pulpotomy primary molars",
    "avulsao": "tooth avulsion replantation",
    "protese total": "complete denture",
    "protese": "dental prosthesis",
    "ceramica": "dental ceramics",
    "gestante": "pregnancy pregnant women dental management local anesthesia",
    "gestantes": "pregnant women dental care anesthesia",
    "endocardite infecciosa": "infective endocarditis antibiotic prophylaxis dental",
    "endocardite": "infective endocarditis antibiotic prophylaxis dental",
    "profilaxia antibiotica": "antibiotic prophylaxis infective endocarditis dentistry",
    "profilaxia": "antibiotic prophylaxis dentistry",
    "carie dentaria": "dental caries selective caries removal",
    "carie": "dental caries",
    "cárie": "dental caries",
    "resina composta": "composite resin restoration incremental technique adhesive",
    "sistema adesivo": "dental adhesive universal selective enamel etching",
    "protecao pulpar": "pulp capping direct indirect MTA calcium hydroxide",
    "capeamento pulpar": "direct indirect pulp capping MTA calcium hydroxide",
    "resina": "composite resin restoration",
    "ortodontia": "orthodontics tooth movement",
    "bruxismo": "bruxism occlusal splint management",
    "dtm": "temporomandibular joint disorders TMD management",
    "atm": "temporomandibular joint",
    "dor orofacial": "orofacial pain management",
    "biopsia": "oral biopsy incisional excisional technique pathology",
    "biópsia": "oral biopsy incisional excisional technique",
    "ameloblastoma": "ameloblastoma odontogenic tumor",
    "ceratocisto": "odontogenic keratocyst",
    "cisto dentigero": "dentigerous cyst",
    "cisto radicular": "radicular periapical cyst"
}

HIGH_VALUE_SECTION_KEYWORDS = [
    "method", "technique", "procedure", "protocol", "surgical", "treatment",
    "result", "conclusion", "discussion", "clinical", "management", "guideline",
    "recommendation", "step", "finding", "resumo", "metodo", "resultado",
    "conclusao", "discussao", "tecnica", "conduta"
]

# Começos de palavra (sem acento): "dent" acha "dental", mas não "student"; "oral" é a palavra inteira, por causa
# de "behavioral". "Implant" e "alveol" sozinhos também são do coração e do pulmão.
DENTAL_MARKERS = re.compile(
    r"odont|maxil|\b(?:dent|edent|interdent|oral\b|intraoral|tooth|teeth|molar|premolar|pulp|gengiv|gingiv|"
    r"mandib|submandib|temporomandib|carie|cariog|carios|enamel|esmalte|bucal|bucais|buccal|boca|stomat|estomat|"
    r"peri-?implant|osseointegr|osteointegr|alveolite|alveolar (?:bone|ridge|osteitis|nerve|socket))"
)

# O NCBI aceita 3 pedidos por segundo (10 com chave). O limite vale para o servidor inteiro: com vários
# alunos ao mesmo tempo, os pedidos esperam a vez em vez de serem recusados. A folga cobre atrasos da rede.
_ncbi_lock = threading.Lock()
_ncbi_next = 0.0


def _wait_for_ncbi(interval: float) -> None:
    global _ncbi_next
    with _ncbi_lock:
        start = max(time.monotonic(), _ncbi_next)
        _ncbi_next = start + interval
    time.sleep(max(0.0, start - time.monotonic()))


def _urlopen(req: urllib.request.Request, timeout: float):
    """Abre a URL com a chave gratuita da base, se houver. Cada chave só vai para o site oficial dela."""
    host = urllib.parse.urlsplit(req.full_url).hostname
    if host == "api.openalex.org":
        key = supabase_store.setting("OPENALEX_API_KEY")
        if key:
            # Este tipo de cabeçalho não é repassado se a base redirecionar para outro site
            req.add_unredirected_header("Authorization", f"Bearer {key}")
    if host != "eutils.ncbi.nlm.nih.gov":
        return urllib.request.urlopen(req, timeout=timeout)

    key = supabase_store.setting("NCBI_API_KEY")
    if key:
        req = urllib.request.Request(f"{req.full_url}&{urllib.parse.urlencode({'api_key': key})}", headers=dict(req.header_items()))
    interval = 0.12 if key else 0.45
    _wait_for_ncbi(interval)
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code != 429:
            raise
        time.sleep(1)
        _wait_for_ncbi(interval)
        return urllib.request.urlopen(req, timeout=timeout)


# Palavras que aparecem em quase todo texto da área: não mostram que o trecho trata do assunto
_GENERIC_TERMS = set("""
and the for with not from versus das dos com sem para por uma
syndrome disease disorder systemic treatment therapy clinical patient management technique procedure effect use used
oral dental tooth teeth dentistry diagnosis lesion risk prevention local surgical surgery adult child children reaction
acute chronic maximum minimum material type class characteristics features etiology definition
sindrome doenca disturbio sistemico sistemica tratamento terapia clinico clinica paciente conduta tecnica
procedimento efeito uso bucal dente odontologia odontologico odontologica diagnostico lesao lesoes risco prevencao
cirurgia cirurgico adulto crianca reacao agudo cronico maximo maxima minimo minima tipo classe caracteristicas
etiologia definicao
""".split())


def is_generic(word: str) -> bool:
    return word in _GENERIC_TERMS or word.rstrip("s") in _GENERIC_TERMS


MIN_TERM_COVERAGE = 0.4
MIN_SIMILARITY = 0.3
FULL_TEXT_BONUS = 0.2

# Teste interno de 25/12/2026 (28 perguntas, notas às cegas, sem validação de especialista): com 4 por base e só
# palavras, 55 de 142 artigos escolhidos respondiam à pergunta. Com estes números, 80
CANDIDATES_PER_SOURCE = 10
ENOUGH_RESULTS = 4             # com isso, não faz outra consulta à mesma base só para completar a lista
SIMILARITY_WEIGHT = 3.0
SIMILARITY_CANDIDATES = 16     # os melhores por palavras; comparar o sentido de todos demoraria o dobro
TYPICAL_SIMILARITY = 0.6       # mantém a nota na mesma escala da busca por palavras
MIN_BRAZILIAN_SIMILARITY = 0.6
LIBRARY_SLOTS = 3              # diretrizes e manuais do acervo; sem as vagas, os artigos ao vivo os tiravam da resposta
LIBRARY_MIN_SCORE = 2.0
EMBED_BATCH = 8                # lotes pequenos: o servidor gratuito tem pouca memória
BRAZILIAN_BADGE = "🇧🇷 SciELO Brasil"
PLANNER_TIMEOUT_SECONDS = 20  # o planejador é só o começo da busca: se demorar, vale usar as regras

# Falhas que deixam a busca incompleta: o app avisa, e o cache guarda por menos tempo ou não guarda
PLANNER, RETRACTION_CHECK, FULL_TEXT, LIBRARY = "planejador", "conferência de retratações", "texto completo", "acervo"


def _report(problems: Optional[Set[str]], name: str, error: Any) -> None:
    print(f"Falha na busca ({name}): {error}")
    if problems is not None:
        problems.add(name)


def _shared_terms(text: str, query: str) -> Tuple[Set[str], int]:
    """Quais termos específicos da busca aparecem no texto, e quantos ela tem (o plural é a mesma palavra)."""
    def words(value: str) -> Set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", normalize_str(value)) if len(w) > 2}

    found = words(text)
    terms = {t for t in words(query) if not is_generic(t)}
    # Termos longos aceitam outra terminação (sealant/sealants, periodontite/periodontites)
    hits = {t.rstrip("s") for t in terms if t in found or (len(t) > 5 and any(w.startswith(t[:-2]) for w in found))}
    return hits, len({t.rstrip("s") for t in terms})


def _is_related(text: str, plan: Dict[str, Any], similarity: Optional[float] = None) -> bool:
    """
    O texto trata do assunto da busca? No acervo, exige termos em comum E semelhança de sentido: nos testes,
    cada sinal sozinho deixou passar trechos de periodontite em perguntas sobre outras doenças.
    Artigos já foram escolhidos pela base; basta confirmar os termos.
    """
    if similarity is not None and similarity < MIN_SIMILARITY:
        return False
    results = [_shared_terms(text, plan.get(key, "")) for key in ("en_broad", "pt_clean")]
    if not any(total for _, total in results):
        return True  # a busca só tem palavras genéricas
    if not plan.get("planned"):
        # Os termos podem não estar traduzidos, então não dá para exigir vários. Mas um artigo sem nenhum deles
        # só passaria por ser de odontologia. No acervo, vale a semelhança conferida acima.
        return similarity is not None or any(hits for hits, _ in results)
    if similarity is not None:
        return any(total and len(hits) / total >= MIN_TERM_COVERAGE for hits, total in results)
    # Artigo: sinônimos contam, mas a mesma palavra nos termos e nos sinônimos vale uma vez só
    extra, _ = _shared_terms(text, plan.get("en_synonyms", ""))
    return any(total and len(hits | extra) >= min(2, total) for hits, total in results)


def normalize_str(text: str) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join([c for c in nfkd if not unicodedata.combining(c)])

def _article_ids(article: Dict[str, Any]) -> Set[str]:
    return {i for i in (str(article.get("pmid") or ""), normalize_doi(article.get("doi"))) if i}


def _same_article(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Compara PMID e DOI. Se não houver como (um só tem PMID e o outro só DOI), compara título completo e ano."""
    pairs = [(str(a.get("pmid") or ""), str(b.get("pmid") or "")),
             (normalize_doi(a.get("doi")), normalize_doi(b.get("doi")))]
    compared = [x == y for x, y in pairs if x and y]
    if compared:
        return any(compared)
    titles = [re.sub(r"[^a-z0-9]+", " ", normalize_str(x.get("title", ""))).strip() for x in (a, b)]
    years = [int(y) for y in (str(x.get("year") or "")[:4] for x in (a, b)) if y.isdigit()]
    # Títulos curtos ("Oral lichen planus") se repetem em artigos diferentes
    return titles[0] == titles[1] and len(titles[0]) >= 20 and (len(years) < 2 or abs(years[0] - years[1]) <= 1)


def _share_access(chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Trechos do mesmo artigo mostram o mesmo acesso: o acervo pode não saber o que a busca ao vivo descobriu."""
    order = {"free": 0, "paid": 1}
    for chunk in chunks:
        same = [c for c in chunks if c is chunk or _article_ids(c) & _article_ids(chunk)]
        best = min(same, key=lambda c: (order.get(c.get("access"), 2), not c.get("free_url")))
        if best.get("access"):
            chunk.update(access=best["access"], free_url=best.get("free_url", ""))
        # Volume, páginas e citações: o acervo também pode não ter
        for field in ARTICLE_FIELDS:
            value = next((c[field] for c in same if c.get(field) not in (None, "")), None)
            if value is not None:
                chunk[field] = value
    return chunks


def _merge_duplicates(articles: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Junta as cópias do mesmo artigo. Vale a primeira, completada com o que só as outras informam."""
    merged: List[Dict[str, Any]] = []
    for art in articles:
        art = dict(art)
        # A cópia nova pode ligar duas que pareciam diferentes (uma só com PMID e outra só com DOI)
        same = [m for m in merged if _same_article(m, art)]
        if not same:
            merged.append(art)
            continue
        base = same[0]
        for other in same[1:] + [art]:
            retracted = is_retracted(base) or is_retracted(other)
            for field, value in other.items():
                if not base.get(field):
                    base[field] = value
            base["is_retracted"] = retracted
        merged = [m for m in merged if not any(m is dup for dup in same[1:])]
    return merged


def _select_chunks(pool: List[Dict[str, Any]], limit: int, library_slots: int) -> List[Dict[str, Any]]:
    """Os trechos com maior nota. Diretrizes e manuais do acervo que tratam do tema têm vagas garantidas."""
    def curated(chunk: Dict[str, Any]) -> bool:
        return chunk.get("collection") == "referencia" or str(chunk.get("source", "")).startswith("MS_")

    pool = sorted(pool, key=lambda c: -c.get("_score", 0))
    top = [c for c in pool if c.get("_score", 0) >= 0.6][:limit] or pool[:limit][:3]
    missing = max(0, library_slots - sum(map(curated, top)))
    extra = [c for c in pool[len(top):] if curated(c) and c.get("_score", 0) >= LIBRARY_MIN_SCORE][:missing]
    extra = extra[:sum(not curated(c) for c in top)]
    for weakest in [c for c in reversed(top) if not curated(c)][:len(extra)]:
        top = [c for c in top if c is not weakest]
    return sorted(top + extra, key=lambda c: -c.get("_score", 0))


def clean_portuguese_keywords(pt_query: str) -> str:
    """Remove palavras conversacionais ('Qual o passo a passo de uma...') mantendo apenas substantivos e termos clínicos."""
    norm = normalize_str(pt_query)
    words = re.findall(r"[a-z0-9\-]+", norm)
    clinical_words = [w for w in words if len(w) > 2 and w not in PT_CONVERSATIONAL_STOPWORDS]
    if not clinical_words:
        return pt_query.strip()
    return " ".join(clinical_words[:6])

def translate_query_rule_based(pt_query: str) -> str:
    """Converte uma pergunta em português em termos clínicos limpos em inglês sem stopwords em português."""
    norm_q = normalize_str(pt_query)
    matched_en = []

    for pt_phrase, en_phrase in sorted(TERMOS_ODONTO_PT_EN.items(), key=lambda x: len(x[0]), reverse=True):
        norm_pt = normalize_str(pt_phrase)
        if norm_pt in norm_q:
            matched_en.append(en_phrase)
            norm_q = norm_q.replace(norm_pt, " ")

    # Se for pergunta procedimental ("passo a passo", "como fazer", "técnica"), adiciona descritores de técnica
    is_procedural = any(w in normalize_str(pt_query) for w in ["passo", "como fazer", "tecnica", "protocolo", "tempo operatorio", "instrumenta"])
    if is_procedural and "technique" not in " ".join(matched_en):
        matched_en.append("surgical technique clinical procedure")

    if matched_en:
        # Remove palavras duplicadas mantendo ordem
        all_en_words = " ".join(matched_en).split()
        unique_en = list(dict.fromkeys(all_en_words))
        return " ".join(unique_en[:8])

    # Fallback: limpa stopwords em português
    return clean_portuguese_keywords(pt_query)

def reconstruct_inverted_index_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
    """Reconstrói o abstract a partir do formato inverted index do OpenAlex."""
    if not inverted_index:
        return ""
    word_pos = []
    for word, positions in inverted_index.items():
        for pos in positions:
            word_pos.append((pos, word))
    word_pos.sort(key=lambda x: x[0])
    return " ".join([w for _, w in word_pos])


def _open_access(work: Dict[str, Any]) -> Dict[str, Any]:
    """Se a OpenAlex conhece uma versão gratuita do artigo e onde ela está."""
    info = work.get("open_access") or {}
    if not isinstance(info.get("is_oa"), bool):
        return {}
    return {"is_oa": info["is_oa"], "oa_url": info.get("oa_url") or ""}


def _citations(work: Dict[str, Any]) -> Dict[str, Any]:
    """Quantas vezes o artigo foi citado, segundo a OpenAlex. Só aparece na tela: não muda a ordem nem a certeza."""
    count = work.get("cited_by_count")
    return {"cited_by": count} if isinstance(count, int) else {}


def _biblio(work: Dict[str, Any]) -> Dict[str, str]:
    """Volume, número e páginas segundo a OpenAlex (só o que ela informar)."""
    info = work.get("biblio") or {}
    first, last = str(info.get("first_page") or "").strip(), str(info.get("last_page") or "").strip()
    pages = f"{first}-{last}" if first and last and first != last else first
    found = {"volume": str(info.get("volume") or ""), "issue": str(info.get("issue") or ""), "pages": pages}
    return {field: value for field, value in found.items() if value}


class AcademicSearchService:
    def __init__(self, embedding_fn: Optional[Callable[[List[str]], Any]] = None):
        """`embedding_fn`: a mesma do acervo. Sem ela, os artigos são comparados só por palavras."""
        self.embedding_fn = embedding_fn
        self.pubmed_base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        self.europe_pmc_base = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
        self.openalex_base = "https://api.openalex.org/works"

    def build_search_plan(
        self,
        question: str,
        api_key: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
        quota: Any = None
    ) -> Dict[str, Any]:
        """
        Planejador de Busca Científica:
        1. `core_question`: a pergunta reescrita de forma autônoma (resolve "e em gestantes?" usando o histórico).
        2. `en_broad`: termos clínicos em inglês para PubMed e Europe PMC.
        3. `en_synonyms`: sinônimos/MeSH em inglês usados no reranking.
        4. `pt_clean`: termos clínicos em português para SciELO e para o acervo local.
        6. `topics`: em questões de prova com vários assuntos, uma busca para cada um (todos juntos não acham nada).
        5. `intent`: 'procedural' (passo a passo, técnica, conduta, dose) ou 'evidence' (comparação, eficácia).
        """
        norm_q = normalize_str(question)
        is_procedural = any(
            kw in norm_q for kw in [
                "passo a passo", "como fazer", "tecnica", "protocolo", "conduta",
                "dose", "maxima", "forceps", "alavanca", "instrument", "sequencia",
                "tempos operatorios", "preparo", "indicacao", "contraindicacao"
            ]
        )
        intent = "procedural" if is_procedural else "evidence"
        pt_clean = clean_portuguese_keywords(question)
        rule_en = translate_query_rule_based(question)

        key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        if not key:
            try:
                import streamlit as st
                if hasattr(st, "secrets") and "GEMINI_API_KEY" in st.secrets:
                    key = str(st.secrets["GEMINI_API_KEY"]).strip()
            except Exception:
                pass
        # Sem usos da chave padrão, planeja por regras (ou interrompe, se a resposta também depender dela)
        if key and not api_key and quota and not quota.allow():
            key = ""

        history_text = ""
        if history:
            recent = [m for m in history[-4:] if m.get("content")]
            history_text = "\n".join(
                # A pergunta vai quase inteira: "por que a IV é falsa?" depende do enunciado
                f"Usuário: {m['content'][:3000]}" if m["role"] == "user" else
                f"Assistente: {m['content'].split('### 📖')[0][:600]}"
                for m in recent
            )

        if key:
            try:
                from google import genai
                from google.genai import types
                client = genai.Client(
                    api_key=key, http_options=types.HttpOptions(timeout=PLANNER_TIMEOUT_SECONDS * 1000))
                history_block = f"Histórico recente (use só para entender perguntas de acompanhamento):\n{history_text}\n\n" if history_text else ""
                exam_block = """
- "topics": a dúvida é uma questão de prova. Liste de 1 a 5 assuntos que precisam de buscas separadas para julgar TODAS as afirmativas ou alternativas, cada um como {"en": "2 a 4 termos em INGLÊS", "pt": "2 a 4 termos em PORTUGUÊS"}. Junte itens do mesmo assunto. Busque o conceito que permite julgar o item (ex.: causa da síndrome de Stevens-Johnson), sem supor que a afirmativa é verdadeira.""" if is_exam_question(question) else ""
                prompt = f"""Você é bibliotecário especialista em busca odontológica no PubMed (MeSH) e SciELO.
{history_block}Dúvida atual: "{question}"

Responda um JSON com os campos:
- "core_question": a dúvida atual reescrita em português como pergunta completa e autônoma (inclua o assunto se a dúvida depender do histórico).
- "en_keywords": 3 a 6 termos clínicos em INGLÊS para o PubMed, focados no NÚCLEO da dúvida (ex: "lidocaine epinephrine maximum dose dental"). Sem operadores booleanos.
- "en_synonyms": até 8 sinônimos/termos MeSH em inglês relacionados ao núcleo (ex: ["local anesthetic toxicity", "mg/kg", "cartridge"]).
- "pt_keywords": 3 a 5 termos clínicos em PORTUGUÊS, sem palavras como "qual", "passo a passo", "como fazer".
- "intent": "procedural" se pede técnica, passo a passo, protocolo, dose ou conduta; senão "evidence".{exam_block}"""

                resp = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        response_mime_type="application/json"
                    )
                )
                if resp and resp.text:
                    raw = resp.text.strip()
                    if "{" in raw and "}" in raw:
                        parsed = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])

                        def as_text(value: Any) -> str:
                            if isinstance(value, (list, tuple)):
                                return " ".join(str(v).strip() for v in value if str(v).strip())
                            return str(value or "").strip()

                        en_kw = as_text(parsed.get("en_keywords"))
                        if en_kw:
                            llm_intent = as_text(parsed.get("intent")).lower()
                            topics = []
                            raw_topics = parsed.get("topics") if exam_block else None
                            for topic in (raw_topics if isinstance(raw_topics, list) else [])[:5]:
                                if isinstance(topic, dict) and as_text(topic.get("en")):
                                    en, pt = as_text(topic.get("en")), as_text(topic.get("pt"))
                                    topics.append({
                                        "core_question": pt, "en_broad": en, "en_synonyms": "",
                                        "pt_clean": pt, "intent": "evidence", "planned": True,
                                        "max_passes": 1,
                                    })
                            return {
                                "planned": True,
                                "topics": topics,
                                "core_question": as_text(parsed.get("core_question")) or question,
                                "en_broad": en_kw,
                                "en_synonyms": as_text(parsed.get("en_synonyms")),
                                "pt_clean": as_text(parsed.get("pt_keywords")) or pt_clean,
                                "intent": llm_intent if llm_intent in ("procedural", "evidence") else intent
                            }
            except Exception as e:
                print(f"Planejador LLM indisponível, usando regras: {e}")

        return {
            "core_question": question,
            "en_broad": rule_en,
            "en_synonyms": "",
            "pt_clean": pt_clean,
            "intent": intent
        }

    def extract_mesh_keywords(self, question: str, api_key: Optional[str] = None) -> str:
        plan = self.build_search_plan(question, api_key=api_key)
        return plan["en_broad"]

    # -------------------------------------------------------------
    # 1. BUSCA PUBMED / PMC (MULTI-PASS COM RELEVÂNCIA E FALLBACK)
    # -------------------------------------------------------------
    def search_pubmed(self, query: str, max_results: int = 3, study_type: str = "all_evidence", intent: str = "evidence",
                      problems: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        en_query = query.strip()

        type_filter = ""
        if intent == "procedural":
            dental = "(dentistry[MeSH Terms] OR dental[All Fields] OR oral surgery[All Fields])"
        else:
            dental = "(dentistry[MeSH Terms] OR dental[All Fields] OR oral[All Fields])"
            type_filter = {
                "systematic_reviews": " AND (systematic review[pt] OR meta-analysis[pt])",
                "guidelines": " AND (practice guideline[pt] OR guideline[pt])",
                "rct": " AND randomized controlled trial[pt]",
                "all_evidence": " AND (systematic review[pt] OR meta-analysis[pt] OR practice guideline[pt] "
                                "OR randomized controlled trial[pt] OR review[pt])",
            }.get(study_type, "")

        # Do mais específico para o mais abrangente. A primeira lista aceita artigos pagos (basta ter resumo); a
        # segunda garante os gratuitos, que muitas vezes têm o texto completo para a IA ler
        id_list = self._pubmed_ids([
            f"({en_query}) AND {dental} AND hasabstract[text]{type_filter}",
            f"({en_query}) AND hasabstract[text]",
        ], max_results, problems)
        id_list += [i for i in self._pubmed_ids([
            f"({en_query}) AND {dental} AND free full text[sb]{type_filter}",
            f"({en_query}) AND free full text[sb]",
        ], max_results, problems) if i not in id_list]
        return self._pubmed_articles(id_list, problems)

    def _pubmed_ids(self, search_passes: List[str], max_results: int, problems: Optional[Set[str]] = None) -> List[str]:
        """PMIDs da primeira busca; as seguintes só completam a lista."""
        id_list: List[str] = []
        for pass_term in search_passes:
            params = {
                "db": "pubmed",
                # Exclui retratados já na busca, para não ocuparem o lugar de artigos válidos
                "term": f"({pass_term}) NOT (retracted publication[pt] OR retraction notice[pt])",
                "retmode": "json",
                "retmax": str(max_results),
                "sort": "relevance"  # Ordenação por Melhor Correspondência Semântica (Best Match)
            }
            url = f"{self.pubmed_base}/esearch.fcgi?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
            try:
                with _urlopen(req, timeout=10) as response:
                    data = json.loads(response.read().decode())
                    for pid in data.get("esearchresult", {}).get("idlist", []):
                        if pid not in id_list:
                            id_list.append(pid)
                    if len(id_list) >= min(ENOUGH_RESULTS, max_results):
                        return id_list[:max_results]
            except Exception as e:
                _report(problems, "PubMed", e)
        return id_list[:max_results]

    def _pubmed_articles(self, id_list: List[str], problems: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        """Dados e resumos dos artigos, em duas chamadas para a lista toda."""
        if not id_list:
            return []

        summary_params = {"db": "pubmed", "id": ",".join(id_list), "retmode": "json"}
        sum_url = f"{self.pubmed_base}/esummary.fcgi?{urllib.parse.urlencode(summary_params)}"
        articles = []
        try:
            req_sum = urllib.request.Request(sum_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
            with _urlopen(req_sum, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                result = data.get("result", {})
                for pmid in id_list:
                    if pmid not in result:
                        continue
                    item = result[pmid]
                    authors = [a.get("name", "") for a in item.get("authors", []) if "name" in a]
                    authors_str = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")

                    doi = ""
                    pmcid = ""
                    for aid in item.get("articleids", []):
                        if aid.get("idtype") == "doi":
                            doi = aid.get("value", "")
                        elif aid.get("idtype") == "pmc":
                            pmcid = aid.get("value", "")

                    pubdate = item.get("pubdate", "").split(" ")[0]
                    articles.append({
                        "id": f"pubmed_{pmid}",
                        "source_repo": "PubMed Central (EUA)",
                        "repo_badge": "🇺🇸 PubMed",
                        "pmid": pmid,
                        "pmcid": pmcid,
                        "title": item.get("title", ""),
                        "authors": authors_str or "Autores não listados",
                        "authors_full": "; ".join(authors),
                        "journal": item.get("source", "PubMed / MEDLINE"),
                        "journal_full": item.get("fulljournalname", ""),
                        "volume": item.get("volume", ""),
                        "issue": item.get("issue", ""),
                        "pages": item.get("pages", ""),
                        "year": pubdate,
                        "doi": doi,
                        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                        "has_full_text": bool(pmcid),
                        "pubtypes": item.get("pubtype", []),
                    })
        except Exception as e:
            _report(problems, "PubMed", e)

        # Busca os resumos de todos os artigos numa única chamada (usados no ranqueamento e no contexto)
        if articles:
            try:
                fetch_url = f"{self.pubmed_base}/efetch.fcgi?" + urllib.parse.urlencode(
                    {"db": "pubmed", "id": ",".join(a["pmid"] for a in articles), "retmode": "xml"}
                )
                req_f = urllib.request.Request(fetch_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
                with _urlopen(req_f, timeout=12) as resp:
                    root = ET.fromstring(resp.read())
                abstracts = {}
                for pa in root.findall(".//PubmedArticle"):
                    pmid_el = pa.find(".//MedlineCitation/PMID")
                    if pmid_el is None or not pmid_el.text:
                        continue
                    parts = []
                    for abs_el in pa.findall(".//Abstract/AbstractText"):
                        text = "".join(abs_el.itertext()).strip()
                        label = abs_el.attrib.get("Label")
                        if text:
                            parts.append(f"{label}: {text}" if label else text)
                    if parts:
                        abstracts[pmid_el.text.strip()] = "\n".join(parts)
                for a in articles:
                    if a["pmid"] in abstracts:
                        a["abstract"] = abstracts[a["pmid"]]
            except Exception as e:
                _report(problems, "PubMed", e)

        return articles

    # -------------------------------------------------------------
    # 2. BUSCA EUROPE PMC (EMBL-EBI — ORDENADA POR RELEVÂNCIA)
    # -------------------------------------------------------------
    def search_europe_pmc(self, query: str, max_results: int = 3, study_type: str = "all_evidence", intent: str = "evidence",
                      problems: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        en_query = query.strip()
        # Busca inicial com foco em artigos com resumo e acesso aberto ordenados por relevância
        epmc_passes = [
            f"(dental OR dentistry OR oral) AND ({en_query}) AND (OPEN_ACCESS:y OR HAS_ABSTRACT:y)",
            f"({en_query}) AND HAS_ABSTRACT:y"
        ]

        articles = []
        for epmc_query in epmc_passes:
            params = {
                "query": f'({epmc_query}) NOT PUB_TYPE:"Retracted Publication" NOT PUB_TYPE:"Retraction of Publication"',
                "format": "json",
                "pageSize": str(max_results),
                "resultType": "core"
                # Sem sort=P_PDATE_D para usar o algoritmo oficial de RELEVÂNCIA do Europe PMC
            }
            url = f"{self.europe_pmc_base}?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0"})

            try:
                with _urlopen(req, timeout=6) as resp:  # 10 s não ajudou (medido em 01/12/2026)
                    data = json.loads(resp.read().decode())
                    results = data.get("resultList", {}).get("result", [])
                    for item in results:
                        art_id = item.get("id", "")
                        abstract = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", item.get("abstractText", ""))).strip()
                        if not abstract and not item.get("pmcid"):
                            continue
                        doi = item.get("doi", "")
                        title = item.get("title", "").rstrip(".")
                        names = [n.strip() for n in item.get("authorString", "").rstrip(". ").split(",") if n.strip()]
                        authors = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "") or "Autores não informados"
                        journal_info = item.get("journalInfo") or {}
                        journal = item.get("journalTitle") or (journal_info.get("journal") or {}).get("title", "Europe PMC")
                        year = str(item.get("pubYear", ""))

                        url_art = f"https://europepmc.org/article/{item.get('source', 'MED')}/{art_id}" if art_id else f"https://doi.org/{doi}"

                        articles.append({
                            "id": f"epmc_{art_id}",
                            "source_repo": "Europe PMC (Europa)",
                            "repo_badge": "🇪🇺 Europe PMC",
                            "pmid": art_id if item.get("source") == "MED" else "",
                            "pmcid": item.get("pmcid", ""),
                            "title": title,
                            "authors": authors,
                            "authors_full": "; ".join(names),
                            "journal": journal,
                            "journal_full": (journal_info.get("journal") or {}).get("title", ""),
                            "volume": journal_info.get("volume", ""),
                            "issue": journal_info.get("issue", ""),
                            "pages": item.get("pageInfo", ""),
                            "year": year,
                            "doi": doi,
                            "url": url_art,
                            "abstract": abstract,
                            "has_full_text": item.get("isOpenAccess") == "Y",
                            "pubtypes": (item.get("pubTypeList") or {}).get("pubType", []),
                        })
                    if len(articles) >= min(ENOUGH_RESULTS, max_results):
                        break
            except Exception as e:
                _report(problems, "Europe PMC", e)
                break  # lenta ou fora do ar: tentar de novo só dobraria a espera

        return articles[:max_results]

    # -------------------------------------------------------------
    # 3. BUSCA SCIELO / PERIÓDICOS BRASILEIROS (OPENALEX COM TERMOS LIMPOS)
    # -------------------------------------------------------------
    def search_scielo_brasil(self, pt_clean_query: str, en_query: str = "", max_results: int = 3, max_passes: int = 3,
                             problems: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        """
        Busca artigos brasileiros e em língua portuguesa (SciELO, USP, UNESP, UNICAMP, SBPqO) na OpenAlex,
        usando palavras-chave limpas (sem stopwords conversacionais como 'Qual o passo a passo...').
        """
        passes = [
            {
                "search": f"odontologia {pt_clean_query}",
                "filter": "type:article,authorships.institutions.country_code:BR"
            },
            {
                "search": pt_clean_query,
                "filter": "type:article,language:pt"
            }
        ]
        if en_query:
            passes.append({
                "search": f"dental {en_query}",
                "filter": "type:article,authorships.institutions.country_code:BR"
            })

        articles = []
        seen_ids = set()

        for p in passes[:max_passes]:
            params = {
                "search": p["search"],
                "filter": p["filter"] + ",is_retracted:false",
                "select": "id,doi,display_name,publication_year,authorships,primary_location,biblio,cited_by_count,"
                          "is_retracted,open_access,abstract_inverted_index",
                "per-page": str(max_results + 2),
                "sort": "relevance_score:desc"
            }
            url = f"{self.openalex_base}?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0 (mailto:estudante@odonto.edu.br)"})

            try:
                with _urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode())
                    results = data.get("results", [])
                    for work in results:
                        work_id = work.get("id", "").split("/")[-1]
                        if not work_id or work_id in seen_ids:
                            continue
                        abstract = reconstruct_inverted_index_abstract(work.get("abstract_inverted_index"))
                        title = work.get("display_name", "")
                        # Sem resumo não há texto para citar: só o título não comprova nada
                        if not abstract or not title:
                            continue

                        seen_ids.add(work_id)
                        year = str(work.get("publication_year", ""))
                        doi = (work.get("doi") or "").replace("https://doi.org/", "")

                        authorships = work.get("authorships", [])
                        authors_list = [a.get("author", {}).get("display_name", "") for a in authorships if a.get("author")]
                        authors_str = ", ".join(authors_list[:3]) + (" et al." if len(authors_list) > 3 else "")

                        journal = (work.get("primary_location") or {}).get("source", {})
                        journal_name = journal.get("display_name", "Periódico Nacional / SciELO") if journal else "Periódico Nacional / SciELO"
                        url_art = (work.get("primary_location") or {}).get("landing_page_url") or (f"https://doi.org/{doi}" if doi else "https://scielo.br")

                        articles.append({
                            "id": f"scielo_{work_id}",
                            "source_repo": "SciELO / Literatura Brasileira (USP, UNESP, SBPqO)",
                            "repo_badge": BRAZILIAN_BADGE,
                            "pmid": "",
                            "pmcid": "",
                            "title": title,
                            "authors": authors_str or "Autores não informados",
                            "authors_full": "; ".join(n for n in authors_list if n),
                            "journal": journal_name,
                            "journal_full": journal_name,
                            **_biblio(work),
                            "year": year,
                            "doi": doi,
                            "url": url_art,
                            "abstract": abstract,
                            "has_full_text": False,  # o app não baixa o texto completo desta base
                            "is_retracted": bool(work.get("is_retracted")),
                            **_open_access(work),
                            **_citations(work),
                        })
                        if len(articles) >= max_results:
                            break
                if len(articles) >= min(ENOUGH_RESULTS, max_results):
                    break
            except Exception as e:
                _report(problems, "SciELO/OpenAlex", e)
                break  # no limite de pedidos, insistir piora

        return articles

    # -------------------------------------------------------------
    # 4. BUSCA UNIFICADA MULTI-BASES (PARALELA)
    # -------------------------------------------------------------
    def search_all_sources(
        self,
        query: str,
        source_filter: str = "all",
        max_per_source: int = 2,
        study_type: str = "all_evidence",
        api_key: Optional[str] = None,
        plan: Optional[Dict[str, str]] = None,
        quota: Any = None,
        problems: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Executa busca em paralelo nas 3 bases (PubMed, Europe PMC, SciELO) e ordena pela relação com o tema.
        Recebe `plan` já pronto para não chamar o planejador duas vezes.
        """
        plan = plan or self.build_search_plan(query, api_key=api_key, quota=quota)
        if problems is not None and not plan.get("planned"):
            problems.add(PLANNER)
        articles = self._collect_candidates(plan, source_filter, max_per_source, study_type, problems)
        articles = self._clean_candidates(articles, self.find_retracted(articles, problems))
        terms = self._query_terms(plan["en_broad"], plan.get("en_synonyms", ""), plan["pt_clean"])
        # Se nenhum passar pelos filtros de assunto, mostra o que as bases devolveram: aqui quem escolhe é a pessoa
        return self.rank_articles(articles, terms, len(articles), plan) or articles

    def _collect_candidates(
        self, plan: Dict[str, Any], source_filter: str, max_per_source: int, study_type: str = "all_evidence",
        problems: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        en_query = plan["en_broad"]
        pt_clean = plan["pt_clean"]
        intent = plan["intent"]

        all_articles = []

        with ThreadPoolExecutor(max_workers=3) as executor:
            future_to_source = {}

            if source_filter in ["all", "international", "pubmed"]:
                future_to_source[executor.submit(self.search_pubmed, en_query, max_per_source, study_type, intent, problems)] = "PubMed"

            if source_filter in ["all", "international", "europe_pmc"]:
                future_to_source[executor.submit(self.search_europe_pmc, en_query, max_per_source, study_type, intent, problems)] = "Europe PMC"

            if source_filter in ["all", "scielo"]:
                future_to_source[executor.submit(self.search_scielo_brasil, pt_clean, en_query, max_per_source, plan.get("max_passes", 3), problems)] = "SciELO/OpenAlex"

            # Sempre na mesma ordem (PubMed, Europe PMC, SciELO): ela decide qual cópia de um repetido é a principal
            for future, name in future_to_source.items():
                try:
                    all_articles.extend(future.result())
                except Exception as err:
                    _report(problems, name, err)

        return all_articles

    def _clean_candidates(self, all_articles: List[Dict[str, Any]], retracted: Set[str]) -> List[Dict[str, Any]]:
        """Tira retratados (uma base pode marcar antes da outra) e repetidos, e classifica a evidência."""
        # Junta antes de tirar os retratados: se uma cópia foi retratada, todas saem
        all_articles = [a for a in _merge_duplicates(all_articles)
                        if not in_retracted(a, retracted) and not is_retracted(a)]

        for art in all_articles:
            rank, label = classify_evidence(art.get("pubtypes", []), art.get("journal", ""), art.get("title", ""))
            art["evidence_rank"], art["evidence_level"] = rank, label

        return all_articles

    def find_retracted(self, articles: List[Dict[str, Any]], problems: Optional[Set[str]] = None) -> Set[str]:
        """
        PMIDs e DOIs dos artigos da lista que foram retratados, segundo o PubMed e a OpenAlex.
        Se uma base falhar, vale o que a outra informou. A mesma consulta à OpenAlex (1 crédito) diz se há versão
        gratuita e quantas vezes o artigo foi citado: isso é guardado nos próprios artigos (`is_oa`, `oa_url`, `cited_by`).
        """
        pmids = sorted({str(a["pmid"]) for a in articles if str(a.get("pmid") or "").isdigit()})
        # Vírgula e | separam filtros na OpenAlex; um DOI com eles quebraria a consulta inteira
        dois = sorted({d for d in (normalize_doi(a.get("doi")) for a in articles) if d and not re.search(r"[,|]", d)})

        def get_json(url: str) -> Dict[str, Any]:
            req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
            with _urlopen(req, timeout=6) as resp:
                return json.loads(resp.read().decode())

        def check_pubmed(batch: List[str]) -> List[str]:
            term = "retracted publication[pt] AND (" + " OR ".join(f"{p}[uid]" for p in batch) + ")"
            params = {"db": "pubmed", "term": term, "retmode": "json", "retmax": str(len(batch))}
            return get_json(f"{self.pubmed_base}/esearch.fcgi?{urllib.parse.urlencode(params)}")["esearchresult"]["idlist"]

        access: Dict[str, Dict[str, Any]] = {}

        def check_openalex(batch: List[str]) -> List[str]:
            # O dobro de vagas: dois registros podem ter o mesmo DOI, e um retratado não pode ficar na página seguinte
            params = {"filter": f"doi:{'|'.join(batch)}", "select": "doi,is_retracted,open_access,cited_by_count,biblio",
                      "per-page": str(len(batch) * 2)}
            data = get_json(f"{self.openalex_base}?{urllib.parse.urlencode(params)}")
            works = data["results"]
            if (data.get("meta") or {}).get("count", 0) > len(works):
                _report(problems, RETRACTION_CHECK, "a OpenAlex não devolveu todos os artigos")
            for work in works:
                info, doi = _open_access(work), normalize_doi(work.get("doi"))
                known = access.setdefault(doi, {})
                if info and not known.get("is_oa"):
                    known.update(info)
                # Dois registros do mesmo artigo dividem as citações: vale o maior, para não contar em dobro
                cited = _citations(work).get("cited_by")
                if cited is not None:
                    known["cited_by"] = max(cited, known.get("cited_by", 0))
                for field, value in _biblio(work).items():
                    known.setdefault(field, value)
            return [normalize_doi(w.get("doi")) for w in works if w.get("is_retracted")]

        jobs = [(check_pubmed, pmids[i:i + 50]) for i in range(0, len(pmids), 50)]
        jobs += [(check_openalex, dois[i:i + 50]) for i in range(0, len(dois), 50)]
        found: Set[str] = set()
        with ThreadPoolExecutor(max_workers=2) as executor:
            for future in [executor.submit(check, batch) for check, batch in jobs]:
                try:
                    found.update(future.result())
                except Exception as e:
                    _report(problems, RETRACTION_CHECK, e)

        for art in articles:
            for field, value in access.get(normalize_doi(art.get("doi")), {}).items():
                # Volume e páginas: vale o que a base do artigo já informou
                if field not in ("volume", "issue", "pages") or not art.get(field):
                    art[field] = value

        # O mesmo artigo pode ter só PMID em uma base e só DOI em outra: guarda os dois
        for art in articles:
            if in_retracted(art, found) or is_retracted(art):
                found.update({str(art.get("pmid") or ""), normalize_doi(art.get("doi"))})
        found.discard("")
        return found

    # -------------------------------------------------------------
    # 5. EXTRAÇÃO DE CHUNKS E RERANKING CLÍNICO DE ARTIGO COMPLETO
    # -------------------------------------------------------------
    def fetch_article_content(self, article: Dict[str, Any], problems: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        """Extrai o texto completo (PMC XML) e o resumo estruturado de qualquer base."""
        chunks = []
        pmcid = article.get("pmcid")
        pmid = article.get("pmid")

        # 1. Inclui sempre o Abstract estruturado primeiro (pois sintetiza Objetivo, Métodos, Resultados e Conclusão)
        if article.get("abstract"):
            chunks.append({
                "section": "Resumo Clínico / Abstract",
                "text": article["abstract"]
            })
        elif pmid:
            pubmed_url = f"{self.pubmed_base}/efetch.fcgi?db=pubmed&id={pmid}&retmode=xml"
            try:
                req = urllib.request.Request(pubmed_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
                with _urlopen(req, timeout=10) as response:
                    xml_data = response.read()
                    root = ET.fromstring(xml_data)
                    for abs_elem in root.findall(".//AbstractText"):
                        label = abs_elem.attrib.get("Label", "Resumo Clínico")
                        text = "".join(abs_elem.itertext()).strip()
                        if text:
                            chunks.append({
                                "section": f"Abstract - {label.capitalize()}",
                                "text": text
                            })
            except Exception as e:
                _report(problems, "PubMed", e)

        # 2. Se tem texto completo no PMC (PubMed Central), extrai as seções do corpo do artigo
        if pmcid:
            clean_pmc = pmcid.replace("PMC", "")
            pmc_url = f"{self.pubmed_base}/efetch.fcgi?db=pmc&id={clean_pmc}&retmode=xml"
            try:
                req = urllib.request.Request(pmc_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
                with _urlopen(req, timeout=12) as response:
                    xml_data = response.read()
                    root = ET.fromstring(xml_data)

                    # Extrai também o abstract do XML do PMC se ainda não tiver
                    if not chunks:
                        for abs_p in root.findall(".//abstract//p"):
                            t = "".join(abs_p.itertext()).strip()
                            if t:
                                chunks.append({"section": "Abstract", "text": t})

                    for sec in root.findall(".//body//sec"):
                        sec_title_elem = sec.find("title")
                        sec_title = sec_title_elem.text.strip() if sec_title_elem is not None and sec_title_elem.text else "Corpo do Artigo"

                        paragraphs = []
                        for p in sec.findall("./p"):
                            text = "".join(p.itertext()).strip()
                            if text and len(text) > 40:
                                paragraphs.append(text)

                        if paragraphs:
                            full_sec_text = "\n\n".join(paragraphs)
                            words = full_sec_text.split()
                            i = 0
                            step = 320
                            while i < len(words):
                                chunk_text = " ".join(words[i:i + step])
                                chunks.append({
                                    "section": sec_title,
                                    "text": chunk_text
                                })
                                if i + step >= len(words):
                                    break
                                i += (step - 50)
            except Exception as e:
                _report(problems, FULL_TEXT, e)

        return chunks

    def rerank_article_chunks(
        self,
        chunks: List[Dict[str, Any]],
        en_keywords: str,
        pt_keywords: str,
        top_k: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Reranking Semântico e Seccional:
        Em vez de pegar apenas os 3 primeiros parágrafos da Introdução, avalia TODAS as seções
        do artigo e seleciona aquelas que contêm Métodos, Técnica Cirúrgica, Resultados, Conclusões
        e maior densidade dos termos pesquisados.
        """
        if len(chunks) <= top_k:
            return chunks

        query_terms = [
            w for w in re.findall(r"[a-z0-9\-]+", normalize_str(f"{en_keywords} {pt_keywords}"))
            if len(w) > 2
        ]

        scored = []
        for idx, c in enumerate(chunks):
            sec_norm = normalize_str(c.get("section", ""))
            text_norm = normalize_str(c.get("text", ""))

            score = 0.0
            # 1. Bônus para Abstract / Resumo (visão geral completa do estudo)
            if "abstract" in sec_norm or "resumo" in sec_norm:
                score += 2.2

            # 2. Bônus para seções clínicas de alta densidade (Métodos, Técnica, Resultados, Conclusão)
            if any(h in sec_norm for h in HIGH_VALUE_SECTION_KEYWORDS):
                score += 1.6

            # 3. Penalidade leve para introduções muito longas se houver seções de métodos/resultados
            if "introduction" in sec_norm and idx > 1:
                score -= 0.4

            # 4. Densidade de termos da pergunta
            term_hits = sum(1 for t in query_terms if t in text_norm)
            score += (term_hits / max(1, len(query_terms))) * 3.0

            scored.append((score, idx, c))

        scored.sort(key=lambda x: (-x[0], x[1]))
        return [item[2] for item in scored[:top_k]]

    @staticmethod
    def _query_terms(*texts: str) -> List[str]:
        terms = re.findall(r"[a-z0-9\-]+", normalize_str(" ".join(t for t in texts if t)))
        stop = PT_CONVERSATIONAL_STOPWORDS | {"and", "the", "for", "with", "dental", "dentistry", "oral", "odontologia"}
        return list(dict.fromkeys(t for t in terms if len(t) > 2 and t not in stop))

    @staticmethod
    def _term_coverage(text: str, terms: List[str]) -> float:
        """Fração dos termos da pergunta que aparecem no texto (0 a 1)."""
        if not terms:
            return 0.0
        norm = normalize_str(text)
        return sum(1 for t in terms if t in norm) / len(terms)

    def rank_articles(
        self, articles: List[Dict[str, Any]], terms: List[str], max_articles: int, plan: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Descarta os artigos sem relação com a pergunta e ordena os outros pelas palavras, pelo tipo de estudo e pelo
        sentido do título e do resumo.
        """
        scored = []
        for art in articles:
            if not _is_related(f"{art.get('title', '')} {art.get('abstract', '')}", plan):
                continue
            title_cov = self._term_coverage(art.get("title", ""), terms)
            abs_cov = self._term_coverage(art.get("abstract", ""), terms)
            score = title_cov * 2.0 + abs_cov + (FULL_TEXT_BONUS if art.get("has_full_text") else 0.0)
            score += ranking_bonus(art.get("evidence_rank", 0))
            # Prioriza literatura odontológica e rebaixa artigos de outras áreas (dermatologia, anestesia geral...)
            blob = normalize_str(f"{art.get('title', '')} {art.get('abstract', '')} {art.get('journal', '')}")
            score += 0.3 if DENTAL_MARKERS.search(blob) else -0.5
            art["relevance"] = round(score, 3)
            scored.append(art)

        # Nenhum artigo é melhor que um artigo de outro assunto
        relevant = [a for a in scored if a["relevance"] >= 0.25]
        relevant.sort(key=lambda a: -a["relevance"])
        by_meaning = self._rank_by_meaning(relevant, plan, max_articles)
        if by_meaning is not None:
            return by_meaning

        # Só com palavras: uma passada por base antes de repetir a mesma base
        picked, seen_repos = [], set()
        for art in relevant:
            if art["repo_badge"] not in seen_repos:
                picked.append(art)
                seen_repos.add(art["repo_badge"])
        for art in relevant:
            if art not in picked:
                picked.append(art)
        return sorted(picked[:max_articles], key=lambda a: -a["relevance"])

    def _embed(self, texts: List[str]) -> np.ndarray:
        rows = [v for i in range(0, len(texts), EMBED_BATCH) for v in self.embedding_fn(texts[i:i + EMBED_BATCH])]
        vectors = np.array(rows, dtype=np.float32)
        return vectors / (np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-9)

    def _rank_by_meaning(
        self, articles: List[Dict[str, Any]], plan: Dict[str, Any], max_articles: int
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Reordena comparando o sentido do título e do resumo com a busca. `articles` já vem ordenado por palavras.
        Devolve None se não for possível comparar (vale a ordem por palavras).
        """
        if not self.embedding_fn or not articles:
            return None

        def brazilian(art: Dict[str, Any]) -> bool:
            return art.get("repo_badge") == BRAZILIAN_BADGE

        size = max(SIMILARITY_CANDIDATES, max_articles)
        pool = articles[:size] + [a for a in articles[size:] if brazilian(a)][:4]
        queries = [f"{plan['en_broad']} {plan.get('en_synonyms', '')}".strip(), plan.get("pt_clean") or plan["en_broad"]]
        try:
            vectors = self._embed(queries + [f"{a.get('title', '')}. {a.get('abstract', '')}" for a in pool])
        except Exception as e:
            print(f"Comparação por sentido indisponível, usando só palavras: {e}")
            return None
        # O modelo entende melhor inglês: um artigo em português só recebe nota justa comparado com os termos em português
        similarities = (vectors[2:] @ vectors[:2].T).max(axis=1)
        for art, similarity in zip(pool, similarities):
            art["similarity"] = round(float(similarity), 3)
            art["word_relevance"] = art["relevance"]
            art["relevance"] = round(art["relevance"] + SIMILARITY_WEIGHT * (art["similarity"] - TYPICAL_SIMILARITY), 3)
        pool.sort(key=lambda a: -a["relevance"])

        picked = pool[:max_articles]
        # Um artigo brasileiro que trata do assunto tem lugar garantido, no lugar do último da lista
        if len(picked) > 2 and not any(brazilian(a) for a in picked):
            local = next((a for a in pool if brazilian(a) and a["similarity"] >= MIN_BRAZILIAN_SIMILARITY), None)
            if local:
                picked[-1] = local
        return picked

    def search_library(self, rag: Any, plan: Dict[str, Any], top_k: int) -> List[Dict[str, Any]]:
        """Trechos do acervo que realmente tratam do assunto (pode não haver nenhum)."""
        found = rag.search_relevant_excerpts(
            f"{plan['core_question']} {plan['pt_clean']}",
            top_k=top_k * 3,
            extra_terms=f"{plan['en_broad']} {plan.get('en_synonyms', '')}",
        )
        return [
            c for c in found
            if _is_related(f"{c['text']} {c.get('title', '')}", plan, similarity=1 - c.get("distance", 0) / 2)
        ][:top_k]

    def search_library_by_topic(self, rag: Any, plan: Dict[str, Any], top_k: int = 6) -> List[Dict[str, Any]]:
        """Só acervo: uma busca por assunto, sem repetir trechos."""
        plans = self._split_topics(plan)
        per_topic = top_k if len(plans) == 1 else 3
        return self._unique_chunks(c for p in plans for c in self.search_library(rag, p, per_topic))

    @staticmethod
    def _split_topics(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        return plan.get("topics") or [plan]

    @staticmethod
    def _unique_chunks(chunks: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Tira textos repetidos. No mesmo artigo, se um trecho contém o outro, fica o texto maior na 1ª posição."""
        unique: List[Tuple[str, Dict[str, Any]]] = []
        for chunk in chunks:
            # O acervo guarda "[SEÇÃO] texto"; a busca ao vivo, só o texto
            text = re.sub(r"\s+", " ", re.sub(r"^\[[^\]]*\]\s*", "", chunk["text"])).strip()
            same = [i for i, (other, c) in enumerate(unique) if text == other or (
                (text in other or other in text) and _article_ids(chunk) & _article_ids(c))]
            if not same:
                unique.append((text, chunk))
            elif len(text) > max(len(unique[i][0]) for i in same):
                best = {**unique[same[0]][1], "text": chunk["text"], "page": chunk.get("page", "")}
                unique[same[0]] = (text, best)
                unique = [u for i, u in enumerate(unique) if i not in same[1:]]
        return [chunk for _, chunk in unique]

    def live_multi_search_and_prepare_context(
        self,
        question: str,
        source_filter: str = "all",
        api_key: Optional[str] = None,
        max_articles: int = 5,
        local_rag: Optional[Any] = None,
        history: Optional[List[Dict[str, Any]]] = None,
        max_chunks: int = 8,
        quota: Any = None,
        on_step: Optional[Callable[[str], None]] = None
    ) -> Dict[str, Any]:
        """
        RAG Híbrido:
        1. Planeja a busca uma única vez (reescreve a pergunta, termos EN/PT, intenção).
        2. Consulta PubMed, Europe PMC e SciELO em paralelo, com mais candidatos do que o necessário.
        3. Filtra os artigos pela aderência à pergunta e baixa o conteúdo deles em paralelo.
        4. Junta trechos dos artigos e do Compêndio local e mantém só os mais relevantes para o núcleo da pergunta.
        `on_step` recebe o nome de cada etapa quando ela começa: "plan", "search", "select" e "read".
        """
        step = on_step or (lambda name: None)
        step("plan")
        plan = self.build_search_plan(question, api_key=api_key, history=history, quota=quota)
        problems: Set[str] = set() if plan.get("planned") else {PLANNER}
        core_question = plan.get("core_question") or question
        en_keywords = plan["en_broad"]
        pt_keywords = plan["pt_clean"]
        intent = plan["intent"]
        plans = self._split_topics(plan)
        # Questão com vários assuntos: menos fontes por assunto, para caber todos
        per_source, chunks_per_topic = (CANDIDATES_PER_SOURCE, max_chunks) if len(plans) == 1 else (8, 3)
        articles_per_topic = max_articles if len(plans) == 1 else 2

        # Cada busca na OpenAlex gasta 10 dos 1.000 créditos diários sem chave (são 10.000 com a chave gratuita).
        # Sem chave, uma questão com 5 assuntos usaria a cota de várias perguntas comuns.
        if len(plans) > 1 and source_filter == "all" and not supabase_store.setting("OPENALEX_API_KEY"):
            source_filter = "international"

        step("search")
        with ThreadPoolExecutor(max_workers=len(plans)) as executor:
            groups = list(executor.map(
                lambda p: self._collect_candidates(p, source_filter, per_source, problems=problems), plans))
        step("select")
        retracted = self.find_retracted([a for group in groups for a in group], problems)

        picks = []
        for topic, group in zip(plans, groups):
            terms = self._query_terms(topic["en_broad"], topic.get("en_synonyms", ""), topic["pt_clean"])
            picks.append((topic, terms, self.rank_articles(
                self._clean_candidates(group, retracted), terms, articles_per_topic, topic)))

        # O mesmo artigo pode servir a dois assuntos: baixa uma vez só
        unique = {a["id"]: a for _, _, arts in picks for a in arts}
        step("read")
        with ThreadPoolExecutor(max_workers=5) as executor:
            contents = dict(zip(unique, executor.map(
                lambda a: self.fetch_article_content(a, problems), unique.values())))

        selected: List[Dict[str, Any]] = []
        for topic, terms, arts in picks:
            pool = self._build_pool(topic, terms, arts, contents, local_rag, problems)
            # Só os trechos que tratam do núcleo da pergunta. Os repetidos saem depois do corte: nos testes, as vagas
            # que eles deixavam eram ocupadas por trechos mais fracos, às vezes de outro assunto
            selected += _select_chunks(pool, chunks_per_topic, LIBRARY_SLOTS if len(plans) == 1 else 1)
        selected = self._unique_chunks(_share_access(selected))
        articles = list(unique.values())
        if len(plans) > 1:
            en_keywords = " · ".join(p["en_broad"] for p in plans)
            pt_keywords = " · ".join(p["pt_clean"] for p in plans)

        return {
            "core_question": core_question,
            "keywords": f"EN: {en_keywords} | PT: {pt_keywords}",
            "intent": "Questão de prova" if is_exam_question(question) else
                      "Protocolo clínico / passo a passo" if intent == "procedural" else "Síntese de evidências",
            "articles": articles,
            "analyzed": sum(len(_merge_duplicates(group)) for group in groups),
            "chunks": selected,
            "problems": sorted(problems)
        }

    def _build_pool(
        self,
        plan: Dict[str, Any],
        terms: List[str],
        articles: List[Dict[str, Any]],
        contents: Dict[str, List[Dict[str, Any]]],
        local_rag: Optional[Any],
        problems: Optional[Set[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Junta e pontua os trechos do acervo e dos artigos sobre um assunto."""
        pool: List[Dict[str, Any]] = []

        # 1. Compêndio e acervo local
        if local_rag is not None:
            try:
                for lex in self.search_library(local_rag, plan, top_k=6):
                    lex["_score"] = self._term_coverage(lex["text"], terms) * 3.0 + lex.get("hybrid_score", 0) * 0.5
                    if lex.get("collection") == "referencia":
                        lex["_score"] += 0.8 + ranking_bonus(lex.get("evidence_rank", 0))  # diretriz/revisão curada
                    elif "Compendio_Clinico" in str(lex.get("source", "")):
                        lex["_score"] *= 0.75  # síntese didática: só entra quando não há fonte melhor
                    pool.append(lex)
            except Exception as e:
                _report(problems, LIBRARY, e)

        # 2. Artigos
        for art in articles:
            best_chunks = self.rerank_article_chunks(
                contents[art["id"]], en_keywords=plan["en_broad"], pt_keywords=plan["pt_clean"], top_k=2)
            for c in best_chunks:
                sec_norm = normalize_str(c.get("section", ""))
                section_bonus = 0.4 if any(h in sec_norm for h in HIGH_VALUE_SECTION_KEYWORDS + ["abstract", "resumo"]) else 0.0
                pool.append({
                    "text": c["text"],
                    "source": f"{art['authors']} ({art['year']}) - {art['journal']} [{art['repo_badge']}]",
                    "page": c.get("section", "Resumo"),
                    "doc_type": "article",
                    "title": art["title"],
                    "authors": art["authors"],
                    "journal": art["journal"],
                    "year": art["year"],
                    "doi": art["doi"],
                    "pmid": art.get("pmid", ""),
                    **article_details(art),
                    "url": art["url"],
                    "repo_badge": art["repo_badge"],
                    "evidence_level": art.get("evidence_level", ""),
                    "evidence_rank": art.get("evidence_rank", 0),
                    # O sentido só escolhe os artigos: somado aqui, ele tirava as diretrizes do acervo da resposta
                    "_score": self._term_coverage(c["text"], terms) * 3.0 + art.get("word_relevance", art.get("relevance", 0)) + section_bonus + ranking_bonus(art.get("evidence_rank", 0)) * 0.5
                })
        return pool
