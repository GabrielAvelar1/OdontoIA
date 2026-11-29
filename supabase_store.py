"""
Integração do OdontoMind com o Supabase (banco Postgres + pgvector + login).

Ativa automaticamente quando SUPABASE_URL e SUPABASE_SECRET_KEY existem no .env ou nos secrets do
Streamlit. Sem elas, o app continua usando o ChromaDB local (útil para desenvolvimento).

As chaves ficam só no servidor: o Streamlit roda o Python no servidor, então nenhuma chave chega
ao navegador de quem usa o site.
"""
import json
import os
from typing import Any, Dict, Iterable, List, Optional

from dotenv import load_dotenv

load_dotenv()

CHUNKS_TABLE = "om_chunks"
PAGE = 1000
_admin_client = None


def setting(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    try:
        import streamlit as st
        for name in names:
            if name in st.secrets:
                return str(st.secrets[name]).strip()
    except Exception:
        pass
    return ""


def settings() -> Dict[str, str]:
    return {
        "url": setting("SUPABASE_URL"),
        "secret": setting("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        "publishable": setting("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY"),
    }


def is_enabled() -> bool:
    cfg = settings()
    return bool(cfg["url"] and cfg["secret"])


def admin():
    """Cliente do servidor (chave secreta). Usado só no backend; ignora RLS."""
    global _admin_client
    if _admin_client is None:
        from supabase import create_client
        cfg = settings()
        _admin_client = create_client(cfg["url"], cfg["secret"])
    return _admin_client


def check_connection() -> None:
    """Falha cedo (com mensagem clara) se a biblioteca, a URL ou a chave estiverem erradas."""
    admin().table("om_usage").select("dia").limit(1).execute()


def auth_client():
    """Cliente novo para login/cadastro (não altera o cliente do servidor)."""
    from supabase import create_client
    cfg = settings()
    return create_client(cfg["url"], cfg["publishable"] or cfg["secret"])


def _parse_vector(value: Any) -> List[float]:
    if isinstance(value, list):
        return value
    return json.loads(value) if value else []


class SupabaseCollection:
    """
    Substituto do Collection do ChromaDB com os métodos que o OdontoMind usa
    (count, get, upsert, delete), guardando trechos e embeddings na tabela om_chunks.
    Filtros `where` aceitam igualdade simples em campos do metadata: {"source": "x.pdf"}.
    """

    def __init__(self, embedding_fn):
        self.embedding_fn = embedding_fn

    def _filtered(self, query, where: Optional[Dict[str, Any]]):
        for key, value in (where or {}).items():
            query = query.eq(f"metadata->>{key}", str(value))
        return query

    def count(self) -> int:
        res = admin().table(CHUNKS_TABLE).select("id", count="exact").limit(1).execute()
        return res.count or 0

    def get(self, where: Optional[Dict[str, Any]] = None, include: Optional[Iterable[str]] = None, limit: Optional[int] = None):
        include = set(include or ["documents", "metadatas"])
        columns = ["id"]
        if "documents" in include:
            columns.append("content")
        if "metadatas" in include:
            columns.append("metadata")
        if "embeddings" in include:
            columns.append("embedding")

        rows: List[Dict[str, Any]] = []
        start = 0
        while True:
            end = start + PAGE - 1 if not limit else min(start + PAGE, limit) - 1
            query = self._filtered(admin().table(CHUNKS_TABLE).select(",".join(columns)), where)
            batch = query.order("id").range(start, end).execute().data or []
            rows.extend(batch)
            if len(batch) < end - start + 1 or (limit and len(rows) >= limit):
                break
            start += PAGE

        out: Dict[str, Any] = {"ids": [r["id"] for r in rows]}
        if "documents" in include:
            out["documents"] = [r["content"] for r in rows]
        if "metadatas" in include:
            out["metadatas"] = [r.get("metadata") or {} for r in rows]
        if "embeddings" in include:
            out["embeddings"] = [_parse_vector(r["embedding"]) for r in rows]
        return out

    def upsert(self, documents: List[str], metadatas: List[Dict[str, Any]], ids: List[str], embeddings=None) -> None:
        for i in range(0, len(documents), 64):
            docs = documents[i:i + 64]
            vectors = embeddings[i:i + 64] if embeddings is not None else self.embedding_fn(docs)
            rows = [
                {"id": ids[i + j], "content": docs[j], "metadata": metadatas[i + j],
                 "embedding": [float(x) for x in vectors[j]]}
                for j in range(len(docs))
            ]
            admin().table(CHUNKS_TABLE).upsert(rows).execute()

    def delete(self, where: Optional[Dict[str, Any]] = None, ids: Optional[List[str]] = None) -> None:
        query = admin().table(CHUNKS_TABLE).delete()
        if ids:
            query = query.in_("id", ids)
        elif where:
            query = self._filtered(query, where)
        else:
            query = query.neq("id", "")  # apaga tudo (PostgREST exige um filtro)
        query.execute()


# ---------------------------------------------------------------------------
# Artigos salvos e cota de uso
# ---------------------------------------------------------------------------
def list_saved_articles() -> List[Dict[str, Any]]:
    rows = admin().table("om_saved_articles").select("dados, chunks_count").order("criado_em").execute().data or []
    return [{**(r["dados"] or {}), "chunks_count": r["chunks_count"]} for r in rows]


def save_article_record(article: Dict[str, Any], chunks_count: int) -> None:
    key = article.get("id") or article.get("pmid") or article.get("title")
    admin().table("om_saved_articles").upsert({"id": str(key), "dados": article, "chunks_count": chunks_count}).execute()


def clear_saved_articles() -> None:
    admin().table("om_saved_articles").delete().neq("id", "").execute()


def reserve_usage(user_id: Optional[str], user_limit: Optional[int], global_limit: Optional[int]) -> str:
    """Confere os limites e soma 1 uso em uma única operação (None = sem limite)."""
    res = admin().rpc("om_reserve_usage", {
        "p_user": user_id, "p_user_limit": user_limit, "p_global_limit": global_limit,
    }).execute()
    return str(res.data)


def usage_today(day: str, user_id: Optional[str] = None) -> int:
    """Usos da chave padrão no dia: os da pessoa ou, sem user_id, os de todo o site."""
    query = admin().table("om_user_usage" if user_id else "om_usage").select("requisicoes").eq("dia", day)
    if user_id:
        query = query.eq("user_id", user_id)
    rows = query.execute().data or []
    return int(rows[0]["requisicoes"]) if rows else 0


# ---------------------------------------------------------------------------
# Login e histórico de conversas
# ---------------------------------------------------------------------------
def sign_in(email: str, password: str) -> Dict[str, Any]:
    res = auth_client().auth.sign_in_with_password({"email": email, "password": password})
    return {"id": res.user.id, "email": res.user.email}


def sign_up(email: str, password: str, nome: str) -> Dict[str, Any]:
    """Cria a conta. Se o projeto exige confirmação de e-mail, `confirmed` vem False."""
    res = auth_client().auth.sign_up({"email": email, "password": password, "options": {"data": {"nome": nome}}})
    return {"id": res.user.id if res.user else None, "email": email, "confirmed": res.session is not None}


def send_password_reset(email: str) -> None:
    auth_client().auth.reset_password_for_email(email)


SESSION_DAYS = 30


def _hash_token(token: str) -> str:
    import hashlib
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(user_id: str) -> str:
    """Cria uma sessão persistente e devolve o código que vai para o cookie (o banco guarda só o hash)."""
    import datetime as dt
    import secrets
    token = secrets.token_urlsafe(32)
    expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=SESSION_DAYS)
    admin().table("om_sessions").insert({
        "token_hash": _hash_token(token), "user_id": user_id, "expira_em": expires.isoformat(),
    }).execute()
    return token


def resolve_session(token: str) -> Optional[Dict[str, Any]]:
    """Devolve o usuário dono do código do cookie, se a sessão existir e não tiver expirado."""
    import datetime as dt
    if not token or len(token) > 200:
        return None
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    rows = admin().table("om_sessions").select("user_id").eq("token_hash", _hash_token(token)) \
        .gt("expira_em", now).limit(1).execute().data or []
    if not rows:
        return None
    user = admin().auth.admin.get_user_by_id(rows[0]["user_id"]).user
    return {"id": user.id, "email": user.email} if user else None


def delete_session(token: str) -> None:
    if token:
        admin().table("om_sessions").delete().eq("token_hash", _hash_token(token)).execute()


def get_profile(user_id: str) -> Dict[str, Any]:
    rows = admin().table("om_profiles").select("nome, is_admin").eq("id", user_id).execute().data or []
    return rows[0] if rows else {"nome": "", "is_admin": False}


def list_conversations(user_id: str, limit: int = 30) -> List[Dict[str, Any]]:
    return admin().table("om_conversations").select("id, titulo, atualizado_em") \
        .eq("user_id", user_id).order("atualizado_em", desc=True).limit(limit).execute().data or []


def create_conversation(user_id: str, titulo: str) -> str:
    res = admin().table("om_conversations").insert({"user_id": user_id, "titulo": titulo[:120]}).execute()
    return res.data[0]["id"]


def load_messages(user_id: str, conversation_id: str) -> List[Dict[str, Any]]:
    rows = admin().table("om_messages").select("role, content, sources, meta") \
        .eq("user_id", user_id).eq("conversation_id", conversation_id).order("id").execute().data or []
    return [{"role": r["role"], "content": r["content"], "sources": r.get("sources") or [], **(r.get("meta") or {})} for r in rows]


def add_message(user_id: str, conversation_id: str, msg: Dict[str, Any]) -> None:
    meta = {k: v for k, v in msg.items() if k not in ("role", "content", "sources")}
    admin().table("om_messages").insert({
        "conversation_id": conversation_id, "user_id": user_id,
        "role": msg["role"], "content": msg["content"],
        "sources": json.loads(json.dumps(msg.get("sources") or [], default=float)),
        "meta": json.loads(json.dumps(meta, default=str)),
    }).execute()
    import datetime as dt
    admin().table("om_conversations").update({"atualizado_em": dt.datetime.now(dt.timezone.utc).isoformat()}) \
        .eq("id", conversation_id).eq("user_id", user_id).execute()


def delete_conversation(user_id: str, conversation_id: str) -> None:
    admin().table("om_conversations").delete().eq("id", conversation_id).eq("user_id", user_id).execute()
