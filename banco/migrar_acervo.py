"""
Copia o acervo local (ChromaDB em chroma_db/) para o Supabase, reaproveitando os embeddings já calculados.

Uso, na pasta do projeto e com SUPABASE_URL e SUPABASE_SECRET_KEY no .env:
    python banco/migrar_acervo.py

Pode rodar mais de uma vez: trechos com o mesmo id são atualizados, não duplicados.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import chromadb  # noqa: E402

import supabase_store  # noqa: E402
from rag_engine import CHROMA_DATA_PATH, INDEXED_ARTICLES_FILE  # noqa: E402


def main() -> None:
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if not supabase_store.is_enabled():
        sys.exit("Defina SUPABASE_URL e SUPABASE_SECRET_KEY no .env antes de migrar.")

    local = chromadb.PersistentClient(path=CHROMA_DATA_PATH).get_collection("acervo_odontologia")
    data = local.get(include=["documents", "metadatas", "embeddings"])
    total = len(data["ids"])
    print(f"Trechos no acervo local: {total}")

    remote = supabase_store.SupabaseCollection(embedding_fn=None)
    for start in range(0, total, 200):
        end = min(start + 200, total)
        remote.upsert(
            documents=data["documents"][start:end],
            metadatas=data["metadatas"][start:end],
            ids=data["ids"][start:end],
            embeddings=[list(map(float, e)) for e in data["embeddings"][start:end]],
        )
        print(f"  enviados {end}/{total}")

    if os.path.exists(INDEXED_ARTICLES_FILE):
        articles = json.load(open(INDEXED_ARTICLES_FILE, encoding="utf-8"))
        for art in articles:
            supabase_store.save_article_record({k: v for k, v in art.items() if k != "chunks_count"}, art.get("chunks_count", 0))
        print(f"Artigos salvos migrados: {len(articles)}")

    print(f"Concluído. Trechos no Supabase agora: {remote.count()}")


if __name__ == "__main__":
    main()
