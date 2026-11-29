import os
import re
import json
import unicodedata
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional, Set
from evidence import classify as classify_evidence, in_retracted, is_retracted, normalize_doi, ranking_bonus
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
    "explique", "descreva", "queria", "saber", "sobre", "protocolo", "conduta"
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

DENTAL_MARKERS = [
    "dent", "odont", "oral", "tooth", "teeth", "molar", "pulp", "periodont", "gingiv",
    "endodont", "maxill", "mandib", "implant", "caries", "enamel", "orthodont", "bucal",
    "boca", "alveol", "inferior alveolar", "stomatol", "estomatol", "exodont"
]

def normalize_str(text: str) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join([c for c in nfkd if not unicodedata.combining(c)])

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


class AcademicSearchService:
    def __init__(self):
        self.pubmed_base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        self.europe_pmc_base = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
        self.openalex_base = "https://api.openalex.org/works"

    def build_search_plan(
        self,
        question: str,
        api_key: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
        quota: Any = None
    ) -> Dict[str, str]:
        """
        Planejador de Busca Científica:
        1. `core_question`: a pergunta reescrita de forma autônoma (resolve "e em gestantes?" usando o histórico).
        2. `en_broad`: termos clínicos em inglês para PubMed e Europe PMC.
        3. `en_synonyms`: sinônimos/MeSH em inglês usados no reranking.
        4. `pt_clean`: termos clínicos em português para SciELO e para o acervo local.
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
                f"{'Usuário' if m['role'] == 'user' else 'Assistente'}: {m['content'].split('### 📖')[0][:300]}"
                for m in recent
            )

        if key:
            try:
                from google import genai
                from google.genai import types
                client = genai.Client(api_key=key)
                history_block = f"Histórico recente (use só para entender perguntas de acompanhamento):\n{history_text}\n\n" if history_text else ""
                prompt = f"""Você é bibliotecário especialista em busca odontológica no PubMed (MeSH) e SciELO.
{history_block}Dúvida atual: "{question}"

Responda um JSON com os campos:
- "core_question": a dúvida atual reescrita em português como pergunta completa e autônoma (inclua o assunto se a dúvida depender do histórico).
- "en_keywords": 3 a 6 termos clínicos em INGLÊS para o PubMed, focados no NÚCLEO da dúvida (ex: "lidocaine epinephrine maximum dose dental"). Sem operadores booleanos.
- "en_synonyms": até 8 sinônimos/termos MeSH em inglês relacionados ao núcleo (ex: ["local anesthetic toxicity", "mg/kg", "cartridge"]).
- "pt_keywords": 3 a 5 termos clínicos em PORTUGUÊS, sem palavras como "qual", "passo a passo", "como fazer".
- "intent": "procedural" se pede técnica, passo a passo, protocolo, dose ou conduta; senão "evidence"."""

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
                            return {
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
    def search_pubmed(self, query: str, max_results: int = 3, study_type: str = "all_evidence", intent: str = "evidence") -> List[Dict[str, Any]]:
        en_query = query.strip()

        # Constrói passes de busca em cascata (do mais específico para o mais abrangente)
        search_passes = []

        if intent == "procedural":
            # Para perguntas de técnica/passo a passo, prioriza revisões clínicas, diretrizes e artigos com texto completo ordenados por RELEVÂNCIA
            search_passes.append(
                f"({en_query}) AND (dentistry[MeSH Terms] OR dental[All Fields] OR oral surgery[All Fields]) AND free full text[sb]"
            )
            search_passes.append(
                f"({en_query}) AND free full text[sb]"
            )
            search_passes.append(
                f"({en_query}) AND hasabstract[text]"
            )
        else:
            type_filter = ""
            if study_type == "systematic_reviews":
                type_filter = " AND (systematic review[pt] OR meta-analysis[pt])"
            elif study_type == "guidelines":
                type_filter = " AND (practice guideline[pt] OR guideline[pt])"
            elif study_type == "rct":
                type_filter = " AND randomized controlled trial[pt]"
            elif study_type == "all_evidence":
                type_filter = " AND (systematic review[pt] OR meta-analysis[pt] OR practice guideline[pt] OR randomized controlled trial[pt] OR review[pt])"

            search_passes.append(
                f"({en_query}) AND (dentistry[MeSH Terms] OR dental[All Fields] OR oral[All Fields]) AND free full text[sb]{type_filter}"
            )
            search_passes.append(
                f"({en_query}) AND free full text[sb]"
            )
            search_passes.append(
                f"({en_query}) AND hasabstract[text]"
            )

        id_list = []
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
                with urllib.request.urlopen(req, timeout=10) as response:
                    data = json.loads(response.read().decode())
                    found_ids = data.get("esearchresult", {}).get("idlist", [])
                    for pid in found_ids:
                        if pid not in id_list:
                            id_list.append(pid)
                    if len(id_list) >= max_results:
                        id_list = id_list[:max_results]
                        break
            except Exception as e:
                print(f"Erro PubMed Search pass: {e}")

        if not id_list:
            return []

        summary_params = {"db": "pubmed", "id": ",".join(id_list), "retmode": "json"}
        sum_url = f"{self.pubmed_base}/esummary.fcgi?{urllib.parse.urlencode(summary_params)}"
        articles = []
        try:
            req_sum = urllib.request.Request(sum_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
            with urllib.request.urlopen(req_sum, timeout=10) as resp:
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
                        "journal": item.get("source", "PubMed / MEDLINE"),
                        "year": pubdate,
                        "doi": doi,
                        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                        "has_full_text": bool(pmcid),
                        "pubtypes": item.get("pubtype", []),
                    })
        except Exception as e:
            print(f"Erro PubMed Summary: {e}")

        # Busca os resumos de todos os artigos numa única chamada (usados no ranqueamento e no contexto)
        if articles:
            try:
                fetch_url = f"{self.pubmed_base}/efetch.fcgi?" + urllib.parse.urlencode(
                    {"db": "pubmed", "id": ",".join(a["pmid"] for a in articles), "retmode": "xml"}
                )
                req_f = urllib.request.Request(fetch_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
                with urllib.request.urlopen(req_f, timeout=12) as resp:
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
                print(f"Erro PubMed Abstracts: {e}")

        return articles

    # -------------------------------------------------------------
    # 2. BUSCA EUROPE PMC (EMBL-EBI — ORDENADA POR RELEVÂNCIA)
    # -------------------------------------------------------------
    def search_europe_pmc(self, query: str, max_results: int = 3, study_type: str = "all_evidence", intent: str = "evidence") -> List[Dict[str, Any]]:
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
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode())
                    results = data.get("resultList", {}).get("result", [])
                    for item in results:
                        art_id = item.get("id", "")
                        abstract = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", item.get("abstractText", ""))).strip()
                        if not abstract and not item.get("pmcid"):
                            continue
                        doi = item.get("doi", "")
                        title = item.get("title", "").rstrip(".")
                        authors = item.get("authorString", "Autores não informados")
                        journal = item.get("journalTitle") or item.get("journalInfo", {}).get("journal", {}).get("title", "Europe PMC")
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
                            "journal": journal,
                            "year": year,
                            "doi": doi,
                            "url": url_art,
                            "abstract": abstract,
                            "has_full_text": item.get("isOpenAccess") == "Y",
                            "pubtypes": (item.get("pubTypeList") or {}).get("pubType", []),
                        })
                    if len(articles) >= max_results:
                        articles = articles[:max_results]
                        break
            except Exception as e:
                print(f"Erro Europe PMC: {e}")

        return articles

    # -------------------------------------------------------------
    # 3. BUSCA SCIELO / PERIÓDICOS BRASILEIROS (OPENALEX COM TERMOS LIMPOS)
    # -------------------------------------------------------------
    def search_scielo_brasil(self, pt_clean_query: str, en_query: str = "", max_results: int = 3) -> List[Dict[str, Any]]:
        """
        Busca artigos brasileiros e em língua portuguesa (SciELO, USP, UNESP, UNICAMP, SBPqO) na OpenAlex,
        usando palavras-chave limpas (sem stopwords conversacionais como 'Qual o passo a passo...').
        """
        passes = [
            {
                "search": f"odontologia {pt_clean_query}",
                "filter": "is_oa:true,type:article,authorships.institutions.country_code:BR"
            },
            {
                "search": pt_clean_query,
                "filter": "is_oa:true,type:article,language:pt"
            }
        ]
        if en_query:
            passes.append({
                "search": f"dental {en_query}",
                "filter": "is_oa:true,type:article,authorships.institutions.country_code:BR"
            })

        articles = []
        seen_ids = set()

        for p in passes:
            params = {
                "search": p["search"],
                "filter": p["filter"] + ",is_retracted:false",
                "per-page": str(max_results + 2),
                "sort": "relevance_score:desc"
            }
            url = f"{self.openalex_base}?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0 (mailto:estudante@odonto.edu.br)"})

            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode())
                    results = data.get("results", [])
                    for work in results:
                        work_id = work.get("id", "").split("/")[-1]
                        if not work_id or work_id in seen_ids:
                            continue
                        abstract = reconstruct_inverted_index_abstract(work.get("abstract_inverted_index"))
                        title = work.get("display_name", "")
                        if not abstract and not title:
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
                            "repo_badge": "🇧🇷 SciELO Brasil",
                            "pmid": "",
                            "pmcid": "",
                            "title": title,
                            "authors": authors_str or "Autores Brasileiros",
                            "journal": journal_name,
                            "year": year,
                            "doi": doi,
                            "url": url_art,
                            "abstract": abstract or f"Artigo científico brasileiro intitulado: {title}, publicado em {journal_name} ({year}).",
                            "has_full_text": True,
                            "is_retracted": bool(work.get("is_retracted")),
                        })
                        if len(articles) >= max_results:
                            break
                if len(articles) >= max_results:
                    break
            except Exception as e:
                print(f"Erro SciELO/OpenAlex: {e}")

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
        quota: Any = None
    ) -> List[Dict[str, Any]]:
        """
        Executa busca em paralelo nas 3 bases (PubMed, Europe PMC, SciELO).
        Recebe `plan` já pronto para não chamar o planejador duas vezes.
        """
        plan = plan or self.build_search_plan(query, api_key=api_key, quota=quota)
        en_query = plan["en_broad"]
        pt_clean = plan["pt_clean"]
        intent = plan["intent"]

        all_articles = []

        with ThreadPoolExecutor(max_workers=3) as executor:
            future_to_source = {}

            if source_filter in ["all", "pubmed"]:
                future_to_source[executor.submit(self.search_pubmed, en_query, max_per_source, study_type, intent)] = "pubmed"

            if source_filter in ["all", "europe_pmc"]:
                future_to_source[executor.submit(self.search_europe_pmc, en_query, max_per_source, study_type, intent)] = "europe_pmc"

            if source_filter in ["all", "scielo"]:
                future_to_source[executor.submit(self.search_scielo_brasil, pt_clean, en_query, max_per_source)] = "scielo"

            for future in as_completed(future_to_source):
                try:
                    arts = future.result()
                    all_articles.extend(arts)
                except Exception as err:
                    print(f"Erro na busca: {err}")

        # Uma base pode marcar a retratação antes da outra: confere também entre bases
        retracted = self.find_retracted(all_articles)
        all_articles = [a for a in all_articles if not in_retracted(a, retracted) and not is_retracted(a)]

        for art in all_articles:
            rank, label = classify_evidence(art.get("pubtypes", []), art.get("journal", ""), art.get("title", ""))
            art["evidence_rank"], art["evidence_level"] = rank, label

        # Deduplicação por DOI ou título normalizado (Padrão ECC)
        seen_keys = set()
        unique_articles = []
        for art in all_articles:
            key = (art.get("doi") or normalize_str(art.get("title", ""))[:40]).strip()
            if key and key not in seen_keys:
                seen_keys.add(key)
                unique_articles.append(art)

        return unique_articles

    def find_retracted(self, articles: List[Dict[str, Any]]) -> Set[str]:
        """
        PMIDs e DOIs dos artigos da lista que foram retratados, segundo o PubMed e a OpenAlex.
        Se uma base falhar, vale o que a outra informou.
        """
        pmids = sorted({str(a["pmid"]) for a in articles if str(a.get("pmid") or "").isdigit()})
        # Vírgula e | separam filtros na OpenAlex; um DOI com eles quebraria a consulta inteira
        dois = sorted({d for d in (normalize_doi(a.get("doi")) for a in articles) if d and not re.search(r"[,|]", d)})

        def get_json(url: str) -> Dict[str, Any]:
            req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                return json.loads(resp.read().decode())

        def check_pubmed(batch: List[str]) -> List[str]:
            term = "retracted publication[pt] AND (" + " OR ".join(f"{p}[uid]" for p in batch) + ")"
            params = {"db": "pubmed", "term": term, "retmode": "json", "retmax": str(len(batch))}
            return get_json(f"{self.pubmed_base}/esearch.fcgi?{urllib.parse.urlencode(params)}")["esearchresult"]["idlist"]

        def check_openalex(batch: List[str]) -> List[str]:
            params = {"filter": f"is_retracted:true,doi:{'|'.join(batch)}", "select": "doi", "per-page": str(len(batch))}
            works = get_json(f"{self.openalex_base}?{urllib.parse.urlencode(params)}")["results"]
            return [normalize_doi(w.get("doi")) for w in works]

        jobs = [(check_pubmed, pmids[i:i + 50]) for i in range(0, len(pmids), 50)]
        jobs += [(check_openalex, dois[i:i + 50]) for i in range(0, len(dois), 50)]
        found: Set[str] = set()
        with ThreadPoolExecutor(max_workers=2) as executor:
            for future in [executor.submit(check, batch) for check, batch in jobs]:
                try:
                    found.update(future.result())
                except Exception as e:
                    print(f"Aviso: não foi possível conferir retratações em uma das bases: {e}")

        # O mesmo artigo pode ter só PMID em uma base e só DOI em outra: guarda os dois
        for art in articles:
            if in_retracted(art, found) or is_retracted(art):
                found.update({str(art.get("pmid") or ""), normalize_doi(art.get("doi"))})
        found.discard("")
        return found

    # -------------------------------------------------------------
    # 5. EXTRAÇÃO DE CHUNKS E RERANKING CLÍNICO DE ARTIGO COMPLETO
    # -------------------------------------------------------------
    def fetch_article_content(self, article: Dict[str, Any]) -> List[Dict[str, Any]]:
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
                with urllib.request.urlopen(req, timeout=10) as response:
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
            except Exception:
                pass

        # 2. Se tem texto completo no PMC (PubMed Central), extrai as seções do corpo do artigo
        if pmcid:
            clean_pmc = pmcid.replace("PMC", "")
            pmc_url = f"{self.pubmed_base}/efetch.fcgi?db=pmc&id={clean_pmc}&retmode=xml"
            try:
                req = urllib.request.Request(pmc_url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
                with urllib.request.urlopen(req, timeout=12) as response:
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
            except Exception:
                pass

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

    def rank_articles(self, articles: List[Dict[str, Any]], terms: List[str], max_articles: int) -> List[Dict[str, Any]]:
        """
        Ordena os artigos pela aderência do título+resumo aos termos da pergunta,
        descarta os que não têm relação e mantém diversidade de bases.
        """
        scored = []
        for art in articles:
            title_cov = self._term_coverage(art.get("title", ""), terms)
            abs_cov = self._term_coverage(art.get("abstract", ""), terms)
            score = title_cov * 2.0 + abs_cov + (0.2 if art.get("has_full_text") else 0.0)
            score += ranking_bonus(art.get("evidence_rank", 0))
            # Prioriza literatura odontológica e rebaixa artigos de outras áreas (dermatologia, anestesia geral...)
            blob = normalize_str(f"{art.get('title', '')} {art.get('abstract', '')} {art.get('journal', '')}")
            score += 0.3 if any(d in blob for d in DENTAL_MARKERS) else -0.5
            art["relevance"] = round(score, 3)
            scored.append(art)

        relevant = [a for a in scored if a["relevance"] >= 0.25] or scored[:2]
        relevant.sort(key=lambda a: -a["relevance"])

        # Uma passada por base antes de repetir a mesma base
        picked, seen_repos = [], set()
        for art in relevant:
            if art["repo_badge"] not in seen_repos:
                picked.append(art)
                seen_repos.add(art["repo_badge"])
        for art in relevant:
            if art not in picked:
                picked.append(art)
        return sorted(picked[:max_articles], key=lambda a: -a["relevance"])

    def live_multi_search_and_prepare_context(
        self,
        question: str,
        source_filter: str = "all",
        api_key: Optional[str] = None,
        max_articles: int = 5,
        local_rag: Optional[Any] = None,
        history: Optional[List[Dict[str, Any]]] = None,
        max_chunks: int = 8,
        quota: Any = None
    ) -> Dict[str, Any]:
        """
        RAG Híbrido:
        1. Planeja a busca uma única vez (reescreve a pergunta, termos EN/PT, intenção).
        2. Consulta PubMed, Europe PMC e SciELO em paralelo, com mais candidatos do que o necessário.
        3. Filtra os artigos pela aderência à pergunta e baixa o conteúdo deles em paralelo.
        4. Junta trechos dos artigos e do Compêndio local e mantém só os mais relevantes para o núcleo da pergunta.
        """
        plan = self.build_search_plan(question, api_key=api_key, history=history, quota=quota)
        core_question = plan.get("core_question") or question
        en_keywords = plan["en_broad"]
        pt_keywords = plan["pt_clean"]
        intent = plan["intent"]
        terms = self._query_terms(en_keywords, plan.get("en_synonyms", ""), pt_keywords)

        candidates = self.search_all_sources(
            query=core_question,
            source_filter=source_filter,
            max_per_source=4,
            study_type="all_evidence",
            api_key=api_key,
            plan=plan
        )
        articles = self.rank_articles(candidates, terms, max_articles)

        pool: List[Dict[str, Any]] = []

        # 1. Compêndio e acervo local
        if local_rag is not None:
            try:
                local_query = f"{core_question} {pt_keywords}"
                en_terms = f"{en_keywords} {plan.get('en_synonyms', '')}"
                for lex in local_rag.search_relevant_excerpts(local_query, top_k=6, extra_terms=en_terms):
                    lex["_score"] = self._term_coverage(lex["text"], terms) * 3.0 + lex.get("hybrid_score", 0) * 0.5
                    if lex.get("collection") == "referencia":
                        lex["_score"] += 0.8 + ranking_bonus(lex.get("evidence_rank", 0))  # diretriz/revisão curada
                    elif "Compendio_Clinico" in str(lex.get("source", "")):
                        lex["_score"] *= 0.75  # síntese didática: só entra quando não há fonte melhor
                    pool.append(lex)
            except Exception as e:
                print(f"Aviso ao consultar RAG local na fusão híbrida: {e}")

        # 2. Conteúdo dos artigos (download em paralelo)
        with ThreadPoolExecutor(max_workers=max(1, len(articles))) as executor:
            contents = list(executor.map(self.fetch_article_content, articles))

        for art, raw_chunks in zip(articles, contents):
            best_chunks = self.rerank_article_chunks(raw_chunks, en_keywords=en_keywords, pt_keywords=pt_keywords, top_k=2)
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
                    "url": art["url"],
                    "repo_badge": art["repo_badge"],
                    "evidence_level": art.get("evidence_level", ""),
                    "evidence_rank": art.get("evidence_rank", 0),
                    "_score": self._term_coverage(c["text"], terms) * 3.0 + art.get("relevance", 0) + section_bonus + ranking_bonus(art.get("evidence_rank", 0)) * 0.5
                })

        # 3. Seleção final: só os trechos que tratam do núcleo da pergunta
        pool.sort(key=lambda c: -c.get("_score", 0))
        selected = [c for c in pool if c.get("_score", 0) >= 0.6][:max_chunks] or pool[:3]

        return {
            "core_question": core_question,
            "keywords": f"EN: {en_keywords} | PT: {pt_keywords}",
            "intent": "Protocolo clínico / passo a passo" if intent == "procedural" else "Síntese de evidências",
            "articles": articles,
            "chunks": selected
        }
