"""
Biblioteca de Referência do OdontoMind: diretrizes clínicas e revisões sistemáticas de referência,
escolhidas a dedo e com PMID conferido. Ela substitui o Compêndio (síntese escrita por IA) como base
principal do acervo local.

Só os PMIDs ficam no repositório. O conteúdo (resumo do PubMed e, quando o artigo é de acesso aberto,
o texto completo do PubMed Central) é baixado das bases oficiais na primeira inicialização.
"""
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List

from evidence import classify

# PMID -> tema (em português, para exibição)
REFERENCES: Dict[str, str] = {
    "33853363": "Profilaxia de endocardite infecciosa — AHA 2021",
    "29926951": "Classificação das periodontites — World Workshop 2017",
    "29926952": "Estadiamento e graduação da periodontite — 2017",
    "32383274": "Tratamento da periodontite estágios I–III — diretriz EFP S3 (2020)",
    "35688447": "Tratamento da periodontite estágio IV — diretriz EFP S3 (2022)",
    "29926955": "Doenças peri-implantares — consenso World Workshop 2017",
    "37271498": "Prevenção e tratamento de doenças peri-implantares — diretriz EFP S3 (2023)",
    "30829399": "Dentifrícios fluoretados de diferentes concentrações — Cochrane 2019",
    "23846772": "Verniz fluoretado em crianças e adolescentes — Cochrane 2013",
    "28759120": "Selantes de fóssulas e fissuras — Cochrane 2017",
    "28362061": "Clorexidina como coadjuvante na saúde gengival — Cochrane 2017",
    "33624847": "Antibióticos para prevenir complicações após exodontias — Cochrane 2021",
    "36156769": "Tratamento local da alveolite — Cochrane 2022",
    "24338830": "Ibuprofeno e/ou paracetamol após cirurgia de terceiros molares — Cochrane 2013",
    "29990391": "Anestésicos locais injetáveis em Odontologia — Cochrane 2018",
    "35300956": "Osteonecrose dos maxilares por medicamentos — AAOMS 2022",
    "30664240": "Cárie profunda e polpa exposta — ESE 2019",
    "39625051": "Prevenção da mucosite oral com fotobiomodulação — Cochrane 2024",
}

# Documentos de consenso que o PubMed marca apenas como "Review"
CONSENSUS_PMIDS = {"33853363", "29926952"}

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
BADGE = "⭐ Biblioteca de Referência"


def _get(url: str) -> bytes:
    time.sleep(0.35)  # limite público do NCBI: 3 requisições por segundo
    req = urllib.request.Request(url, headers={"User-Agent": "OdontoMind-TCC/2.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read()


def _fetch_records(pmids: List[str]) -> List[Dict[str, Any]]:
    """Metadados + resumo estruturado de vários PMIDs em duas chamadas."""
    summary = json.loads(_get(f"{BASE}/esummary.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "id": ",".join(pmids), "retmode": "json"})))["result"]
    root = ET.fromstring(_get(f"{BASE}/efetch.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"})))

    abstracts: Dict[str, List[Dict[str, str]]] = {}
    for pa in root.findall(".//PubmedArticle"):
        pmid_el = pa.find(".//MedlineCitation/PMID")
        if pmid_el is None or not pmid_el.text:
            continue
        parts = []
        for ab in pa.findall(".//Abstract/AbstractText"):
            text = "".join(ab.itertext()).strip()
            if text:
                label = (ab.attrib.get("Label") or "Resumo").capitalize()
                parts.append({"section": f"Abstract - {label}", "text": text})
        abstracts[pmid_el.text.strip()] = parts

    records = []
    for pmid in pmids:
        item = summary.get(pmid)
        if not item:
            continue
        authors = [a.get("name", "") for a in item.get("authors", []) if a.get("name")]
        ids = {a.get("idtype"): a.get("value", "") for a in item.get("articleids", [])}
        rank, label = classify(item.get("pubtype", []), item.get("source", ""), item.get("title", ""))
        if pmid in CONSENSUS_PMIDS:
            rank, label = 1, "Diretriz / Declaração de consenso"
        records.append({
            "id": f"ref_{pmid}",
            "pmid": pmid,
            "pmcid": ids.get("pmc", ""),
            "doi": ids.get("doi", ""),
            "title": item.get("title", "").rstrip("."),
            "authors": ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else ""),
            "journal": item.get("source", ""),
            "year": item.get("pubdate", "")[:4],
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            "repo_badge": BADGE,
            "source_repo": "Biblioteca de Referência (PubMed)",
            "tema": REFERENCES[pmid],
            "evidence_rank": rank,
            "evidence_level": label,
            "abstract_parts": abstracts.get(pmid, []),
        })
    return records


def ensure_reference_library(rag: Any, academic: Any, log=print) -> int:
    """Indexa no acervo as referências que ainda não estão lá. Retorna quantas foram adicionadas."""
    try:
        existing = {
            m.get("pmid") for m in rag.collection.get(where={"collection": "referencia"}, include=["metadatas"]).get("metadatas", [])
            if m
        }
    except Exception:
        existing = set()

    missing = [p for p in REFERENCES if p not in existing]
    if not missing:
        return 0

    try:
        records = _fetch_records(missing)
    except Exception as e:
        log(f"Biblioteca de Referência indisponível agora (sem internet ou NCBI fora do ar): {e}")
        return 0

    added = 0
    for rec in records:
        chunks = list(rec.pop("abstract_parts"))
        if rec.get("pmcid"):
            try:
                full = academic.fetch_article_content({"pmcid": rec["pmcid"], "pmid": rec["pmid"], "abstract": "x"})
                chunks += [c for c in full if c.get("section") != "Resumo Clínico / Abstract"]
            except Exception as e:
                log(f"Texto completo indisponível para PMID {rec['pmid']}: {e}")
        if chunks:
            rag.add_article(rec, chunks, collection="referencia", record=False)
            added += 1
    return added
