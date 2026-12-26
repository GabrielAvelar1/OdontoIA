import os
import re
import json
import threading
import time
import unicodedata
from typing import List, Dict, Any, Optional, Set
from pypdf import PdfReader
import chromadb
from chromadb.utils import embedding_functions
from create_sample_library import generate_sample_pdf, PDF_FILENAME
import supabase_store
from evidence import article_details, in_retracted, normalize_doi

# Configurações do Banco Vetorial Local (ChromaDB)
CHROMA_DATA_PATH = os.path.join(os.path.dirname(__file__), "chroma_db")
DOCUMENTS_PATH = os.path.join(os.path.dirname(__file__), "documents")
INDEXED_ARTICLES_FILE = os.path.join(DOCUMENTS_PATH, "indexed_articles.json")

os.makedirs(DOCUMENTS_PATH, exist_ok=True)
os.makedirs(CHROMA_DATA_PATH, exist_ok=True)

PT_STOPWORDS = {
    "qual", "quais", "como", "fazer", "para", "uma", "uns", "umas", "dos", "das",
    "nos", "nas", "pelo", "pela", "sobre", "entre", "deve", "ser", "sao", "foi",
    "esta", "este", "isso", "aquele", "com", "sem", "por", "que", "quando", "onde",
    "passo", "segundo", "literatura", "odontologia", "odontologica", "clinica"
}

SYNONYM_EXPANSIONS = {
    "extracao": ["exodontia", "forceps", "alavanca", "sindesmotomia", "luxacao", "avulsao", "alveolo"],
    "exodontia": ["extracao", "forceps", "alavanca", "sindesmotomia", "luxacao", "odontoseccao"],
    "posteriores": ["molares", "pre-molares", "18r", "18l", "17", "150", "151", "furca"],
    "posterior": ["molar", "pre-molar", "18r", "18l", "17", "150", "151"],
    "canal": ["endodontia", "endodontico", "pulpectomia", "odontometria", "hipoclorito", "obturacao", "guta-percha"],
    "anestesia": ["anestesico", "lidocaina", "articaina", "mepivacaina", "bloqueio", "tubetes", "malamed"],
    "gestante": ["gravida", "trimestre", "fda", "lidocaina", "hipotensao", "supina"],
    "endocardite": ["profilaxia", "amoxicilina", "aha", "valvar", "azitromicina"],
    "gengiva": ["periodontia", "periodontite", "raspagem", "gracey", "sondagem"],
    "resina": ["adesivo", "condicionamento", "acido", "fosforico", "esmalte", "dentina", "fator-c"],
    "biopsia": ["incisional", "excisional", "formol", "lesao", "estomatologia"]
}

CORPUS_CHECK_SECONDS = 60  # de quanto em quanto tempo confere se o acervo mudou fora deste servidor
# Uma versão antiga salvava este "resumo" criado pelo site, que não existe no artigo: não pode ser citado
FAKE_ABSTRACT = "Artigo científico brasileiro intitulado:"


def normalize_text(text: str) -> str:
    """Remove acentos e converte para minúsculas para comparação lexical híbrida."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join([c for c in nfkd if not unicodedata.combining(c)])

def token_root(token: str) -> str:
    """Radical simples para português: tira o final para casar plural/singular e variações (tubetes→tubet)."""
    if len(token) <= 4:
        return token
    return token[: max(4, len(token) - 2)]


def extract_search_tokens(query: str) -> List[str]:
    """Extrai termos clínicos relevantes em português/inglês e expande sinônimos odontológicos."""
    norm = normalize_text(query)
    words = re.findall(r"[a-z0-9\-]+", norm)
    tokens = [w for w in words if len(w) > 2 and w not in PT_STOPWORDS]
    expanded = list(tokens)
    for t in tokens:
        for key, syns in SYNONYM_EXPANSIONS.items():
            if key in t:
                expanded.extend(syns)
    return list(dict.fromkeys(expanded))


class OdontoRAG:
    access: Dict[str, Dict[str, Any]] = {}  # PMID ou DOI -> acesso ao texto completo e número de citações
    corpus_version = 0  # muda quando o acervo ou a lista de retratados muda (faz parte da chave do cache de buscas)
    _corpus_cache: Optional[Dict[str, Any]] = None
    _corpus_lock = threading.Lock()

    def _corpus_changed(self) -> None:
        with self._corpus_lock:
            self.corpus_version += 1
            self._corpus_cache = None

    def __init__(self, use_supabase: Optional[bool] = None):
        self.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
        self.use_supabase = supabase_store.is_enabled() if use_supabase is None else use_supabase
        if self.use_supabase:
            # Acervo permanente no Supabase (sobrevive a reinícios do servidor)
            self.chroma_client = None
            self.collection = supabase_store.SupabaseCollection(self.embedding_fn)
        else:
            self.chroma_client = chromadb.PersistentClient(path=CHROMA_DATA_PATH)
            self.collection = self._open_chroma_collection()
        self.retracted: Set[str] = set()  # PMIDs e DOIs do acervo que foram retratados
        self.ensure_seed_library()

    def _open_chroma_collection(self):
        return self.chroma_client.get_or_create_collection(
            name="acervo_odontologia",
            embedding_function=self.embedding_fn,
            metadata={"description": "Acervo de livros, diretrizes e artigos de Odontologia"}
        )

    def ensure_seed_library(self):
        """
        Garante que o Compêndio Clínico Padrão-Ouro (9 capítulos) esteja sempre gerado e indexado,
        inclusive em deploys na nuvem (Streamlit Cloud) onde o banco vetorial inicia vazio.
        """
        compendio_path = os.path.join(DOCUMENTS_PATH, PDF_FILENAME)
        old_sample = os.path.join(DOCUMENTS_PATH, "Manual_Diretrizes_Clinicas_Odontologia_Exemplo.pdf")

        # Remove o arquivo antigo de 3 páginas se existir
        if os.path.exists(old_sample):
            try:
                os.remove(old_sample)
            except Exception:
                pass

        # Remove do banco trechos de PDFs que não existem mais na pasta documents/.
        # No Supabase não: PDFs enviados pelo site não ficam no disco do servidor, só no banco.
        try:
            if self.use_supabase:
                raise StopIteration
            all_meta = self.collection.get(include=["metadatas"])
            orphan_sources = {
                m.get("source") for m in all_meta.get("metadatas", [])
                if m and m.get("doc_type") != "article" and m.get("source")
                and str(m["source"]).lower().endswith(".pdf")
                and not os.path.exists(os.path.join(DOCUMENTS_PATH, m["source"]))
            }
            for src in orphan_sources:
                self.collection.delete(where={"source": src})
        except StopIteration:
            pass
        except Exception as e:
            print(f"Aviso ao limpar trechos órfãos: {e}")

        # Gera o Compêndio Padrão-Ouro atualizado se ainda não existir
        if not os.path.exists(compendio_path):
            try:
                generate_sample_pdf(DOCUMENTS_PATH)
            except Exception as e:
                print(f"Aviso ao gerar compêndio padrão: {e}")

        # Indexa todo PDF de documents/ que ainda não está no banco (Compêndio, manuais do MS, livros enviados)
        try:
            indexed_sources = {
                m.get("source") for m in self.collection.get(include=["metadatas"]).get("metadatas", []) if m
            }
        except Exception:
            indexed_sources = set()

        for fname in sorted(os.listdir(DOCUMENTS_PATH)):
            if fname.lower().endswith(".pdf") and fname not in indexed_sources:
                try:
                    self.add_pdf(os.path.join(DOCUMENTS_PATH, fname))
                except Exception as e:
                    print(f"Erro ao indexar PDF {fname}: {e}")

    def extract_text_from_pdf(self, pdf_path: str) -> List[Dict[str, Any]]:
        """
        Extrai o texto página por página preservando o número da página para citação acadêmica.
        """
        reader = PdfReader(pdf_path)
        pages_data = []
        filename = os.path.basename(pdf_path)

        for idx, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            text = text.strip()
            if text:
                pages_data.append({
                    "text": text,
                    "page": idx + 1,
                    "source": filename
                })
        return pages_data

    def chunk_text(self, text: str, chunk_size: int = 420, overlap: int = 80) -> List[str]:
        """
        Divide o texto em blocos (chunks) mantendo sobreposição para preservar contexto clínico completo.
        """
        words = text.split()
        chunks = []
        if not words:
            return chunks

        i = 0
        while i < len(words):
            chunk = " ".join(words[i:i + chunk_size])
            chunks.append(chunk)
            if i + chunk_size >= len(words):
                break
            i += (chunk_size - overlap)
        return chunks

    def add_pdf(self, pdf_path: str) -> int:
        """
        Processa um PDF, cria os chunks com metadados de fonte e página e salva no ChromaDB.
        """
        pages = self.extract_text_from_pdf(pdf_path)
        documents = []
        metadatas = []
        ids = []

        filename = os.path.basename(pdf_path)
        chunk_counter = 0

        for page_info in pages:
            chunks = self.chunk_text(page_info["text"], chunk_size=420, overlap=80)
            for chunk in chunks:
                chunk_id = f"{filename}_p{page_info['page']}_c{chunk_counter}"
                documents.append(chunk)
                metadatas.append({
                    "source": filename,
                    "page": str(page_info["page"]),
                    "doc_type": "pdf",
                    "chunk_id": chunk_id,
                    "title": filename.replace("_", " ").replace(".pdf", ""),
                    "authors": "Compêndio OdontoMind — síntese didática baseada em Malamed, Hupp/Peterson, Andrade, Cohen, Lindhe, Baratieri e Neville" if filename == PDF_FILENAME else "Livro em PDF do acervo",
                    "journal": "Literatura Odontológica de Referência",
                    "year": "2026",
                    "doi": "",
                    "url": ""
                })
                ids.append(chunk_id)
                chunk_counter += 1

        if documents:
            self.collection.upsert(
                documents=documents,
                metadatas=metadatas,
                ids=ids
            )
            self._corpus_changed()
        return len(documents)

    def add_article(self, article: Dict[str, Any], chunks: List[Dict[str, Any]], collection: str = "acervo", record: bool = True) -> int:
        """
        Adiciona fragmentos de um artigo científico (PubMed, SciELO, Europe PMC) com metadados completos.
        """
        if not chunks:
            return 0

        documents = []
        metadatas = []
        ids = []

        art_id = article.get("id") or article.get("pmid") or "art"
        title = article.get("title", "")
        authors = article.get("authors", "")
        journal = article.get("journal", "")
        year = str(article.get("year", ""))
        doi = article.get("doi", "")
        url = article.get("url", "")
        repo_badge = article.get("repo_badge", "📄 Artigo")

        for idx, chunk in enumerate(chunks):
            chunk_id = f"art_{art_id}_c{idx}"
            sec = chunk.get("section", "Resumo/Corpo")
            contextualized_text = f"[{sec.upper()}] {chunk['text']}"

            documents.append(contextualized_text)
            metadatas.append({
                "source": f"{authors} ({year}) - {journal}",
                "page": sec,
                "doc_type": "article",
                "chunk_id": chunk_id,
                "title": title,
                "authors": authors,
                "journal": journal,
                "year": year,
                "doi": doi,
                "url": url,
                "repo_badge": repo_badge,
                "collection": collection,
                "evidence_level": article.get("evidence_level", ""),
                "evidence_rank": int(article.get("evidence_rank", 0) or 0),
                "pmid": str(article.get("pmid", "")),
            })
            ids.append(chunk_id)

        self.collection.upsert(
            documents=documents,
            metadatas=metadatas,
            ids=ids
        )
        self._corpus_changed()

        if record:
            self._record_indexed_article(article, len(documents))
        return len(documents)

    def _record_indexed_article(self, article: Dict[str, Any], chunks_count: int):
        """Armazena histórico de artigos indexados para exibir no painel."""
        if self.use_supabase:
            supabase_store.save_article_record(article, chunks_count)
            return
        articles = self.get_indexed_articles()
        art_key = article.get("id") or article.get("pmid") or article.get("title")
        articles = [a for a in articles if (a.get("id") or a.get("pmid") or a.get("title")) != art_key]
        article_record = dict(article)
        article_record["chunks_count"] = chunks_count
        articles.append(article_record)
        with open(INDEXED_ARTICLES_FILE, "w", encoding="utf-8") as f:
            json.dump(articles, f, ensure_ascii=False, indent=2)

    def get_indexed_articles(self) -> List[Dict[str, Any]]:
        """Retorna a lista de artigos científicos indexados."""
        if self.use_supabase:
            try:
                return supabase_store.list_saved_articles()
            except Exception as e:
                print(f"Aviso ao ler artigos salvos: {e}")
                return []
        if not os.path.exists(INDEXED_ARTICLES_FILE):
            return []
        try:
            with open(INDEXED_ARTICLES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def _load_corpus(self) -> Dict[str, Any]:
        """Mantém em memória textos, metadados e vetores do acervo (recarrega quando o acervo muda)."""
        cache, version = self._corpus_cache, self.corpus_version
        if cache and time.monotonic() - cache["checked"] < CORPUS_CHECK_SECONDS:
            return cache
        count = self.collection.count()
        if cache and cache["count"] == count:
            cache["checked"] = time.monotonic()
            return cache
        import numpy as np
        data = self.collection.get(include=["documents", "metadatas", "embeddings"])
        emb = np.array(data["embeddings"], dtype=np.float32) if count else np.zeros((0, 384), dtype=np.float32)
        if len(emb):
            emb /= np.linalg.norm(emb, axis=1, keepdims=True) + 1e-9
        loaded = {
            "count": count,
            "checked": time.monotonic(),
            "docs": data["documents"],
            "metas": data["metadatas"],
            "norm": [normalize_text(d + " " + (m or {}).get("title", "")) for d, m in zip(data["documents"], data["metadatas"])],
            "emb": emb,
        }
        with self._corpus_lock:
            if version == self.corpus_version:  # se o acervo mudou durante a leitura, a próxima busca lê de novo
                if cache:
                    self.corpus_version += 1  # mudou fora deste servidor
                self._corpus_cache = loaded
        return loaded

    def search_relevant_excerpts(self, query: str, top_k: int = 5, extra_terms: str = "") -> List[Dict[str, Any]]:
        """
        Busca híbrida em TODO o acervo:
        - similaridade vetorial (embeddings) de cada trecho com a pergunta;
        - palavras-chave com radical simples em português ("tubetes" encontra "tubete") e sinônimos clínicos.
        Antes, só os 20 vizinhos vetoriais eram avaliados por palavra-chave; trechos com o termo exato,
        mas vetorialmente distantes, ficavam de fora.
        `extra_terms`: descritores em inglês do planejador, para achar diretrizes e artigos em inglês.
        Peso das fontes: Biblioteca de Referência sobe; Compêndio (síntese escrita por IA) desce.
        """
        import numpy as np
        corpus = self._load_corpus()
        if not corpus["docs"]:
            self.ensure_seed_library()
            self._corpus_changed()
            corpus = self._load_corpus()
            if not corpus["docs"]:
                return []

        q_vec = np.array(self.embedding_fn([f"{query} {extra_terms}".strip()])[0], dtype=np.float32)
        q_vec /= np.linalg.norm(q_vec) + 1e-9
        cos = corpus["emb"] @ q_vec
        # Mesma escala de antes: distância L2² entre vetores normalizados = 2 - 2·cos
        vector_scores = 1.0 / (1.0 + np.maximum(0.0, 2.0 - 2.0 * cos))

        # Palavras genéricas ("tratamento") contam aqui: sem elas, trechos úteis de diretrizes saíram da seleção
        roots = [token_root(t) for t in extract_search_tokens(f"{query} {extra_terms}")]
        roots = list(dict.fromkeys(r for r in roots if r))
        lexical_scores = np.zeros(len(corpus["docs"]), dtype=np.float32)
        if roots:
            for i, norm_doc in enumerate(corpus["norm"]):
                hits = 0.0
                for r in roots:
                    n = norm_doc.count(r)
                    if n:
                        hits += 1.0 + (0.35 if n > 1 else 0.0)
                lexical_scores[i] = (hits / len(roots)) * 2.5

        hybrid = vector_scores + lexical_scores
        for i, meta in enumerate(corpus["metas"]):
            meta = meta or {}
            if meta.get("collection") == "referencia":
                hybrid[i] += 0.6
            elif meta.get("source") == PDF_FILENAME:
                hybrid[i] *= 0.8
        candidates = []
        for i in np.argsort(-hybrid):
            if len(candidates) == top_k:
                break
            meta = corpus["metas"][i] or {}
            if in_retracted(meta, self.retracted) or FAKE_ABSTRACT in corpus["docs"][i][:200]:
                continue
            candidates.append({
                "text": corpus["docs"][i],
                "source": meta.get("source", "Desconhecido"),
                "page": meta.get("page", "?"),
                "doc_type": meta.get("doc_type", "pdf"),
                "title": meta.get("title", ""),
                "authors": meta.get("authors", ""),
                "journal": meta.get("journal", ""),
                "year": meta.get("year", ""),
                "doi": meta.get("doi", ""),
                "pmid": meta.get("pmid", ""),
                "url": meta.get("url", ""),
                "repo_badge": meta.get("repo_badge", "📘 Compêndio/Livro"),
                "evidence_level": meta.get("evidence_level", ""),
                "evidence_rank": meta.get("evidence_rank", 0),
                "collection": meta.get("collection", ""),
                **(self.access.get(str(meta.get("pmid") or "")) or self.access.get(normalize_doi(meta.get("doi"))) or {}),
                "distance": float(2.0 - 2.0 * cos[i]),
                "hybrid_score": float(hybrid[i]),
            })
        return candidates

    def refresh_retracted(self, academic: Any) -> None:
        """Confere se algum artigo do acervo foi retratado. Ele some das buscas, mas nada é apagado."""
        unique = {}
        for meta in self._load_corpus()["metas"]:
            if meta and meta.get("doc_type") == "article":
                unique[(meta.get("pmid"), meta.get("doi"))] = dict(meta)
        # Soma ao que já se sabia: uma falha de rede não pode devolver um retratado às buscas
        found = academic.find_retracted(list(unique.values()))
        # A mesma consulta diz se há versão gratuita. Se ela falhou, vale o que já se sabia
        self.access = {**self.access, **{
            key: article_details(art) for art in unique.values() if "is_oa" in art
            for key in (str(art.get("pmid") or ""), normalize_doi(art.get("doi"))) if key}}
        if found - self.retracted:
            self.retracted |= found
            self._corpus_changed()

    def get_stats(self) -> Dict[str, Any]:
        """Retorna estatísticas sobre o acervo indexado."""
        total_chunks = self.collection.count()
        if self.use_supabase:
            corpus = self._load_corpus()
            pdf_files = sorted({m.get("source") for m in corpus["metas"] if m and m.get("doc_type") == "pdf" and m.get("source")})
        else:
            pdf_files = [f for f in os.listdir(DOCUMENTS_PATH) if f.lower().endswith(('.pdf', '.txt'))]
        articles = self.get_indexed_articles()
        return {
            "total_chunks": total_chunks,
            "total_files": len(pdf_files),
            "files": pdf_files,
            "total_articles": len(articles),
            "articles": articles
        }

    def clear_database(self):
        """Reinicia o acervo: remove artigos salvos e livros enviados e reindexa os PDFs padrão.
        A Biblioteca de Referência é mantida (no Supabase) ou reindexada pelo app (no ChromaDB)."""
        if self.use_supabase:
            data = self.collection.get(include=["metadatas"])
            to_delete = [i for i, m in zip(data["ids"], data["metadatas"]) if (m or {}).get("collection") != "referencia"]
            for k in range(0, len(to_delete), 200):
                self.collection.delete(ids=to_delete[k:k + 200])
            supabase_store.clear_saved_articles()
            self._corpus_changed()
            self.ensure_seed_library()
            return
        self.chroma_client.delete_collection("acervo_odontologia")
        self.collection = self.chroma_client.get_or_create_collection(
            name="acervo_odontologia",
            embedding_function=self.embedding_fn,
            metadata={"description": "Acervo de livros, diretrizes e artigos de Odontologia"}
        )
        if os.path.exists(INDEXED_ARTICLES_FILE):
            os.remove(INDEXED_ARTICLES_FILE)
        self._corpus_changed()
        self.ensure_seed_library()
