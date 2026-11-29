"""
Fluxo de busca do OdontoMind, compartilhado pelo app e pelo script de avaliação.

Inclui cache em memória (por servidor) para que perguntas repetidas — comuns em demonstrações —
respondam na hora, e cronometra cada etapa.
"""
import hashlib
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from exam import is_exam_question

CACHE_TTL_SECONDS = 6 * 3600
_MAX_ITEMS = 300
_lock = threading.Lock()
_search_cache: Dict[Tuple, Tuple[float, Dict[str, Any]]] = {}
_answer_cache: Dict[Tuple, Tuple[float, str, str]] = {}


def _history_key(history: Optional[List[Dict[str, Any]]]) -> Tuple:
    if not history:
        return ()
    # Conteúdo inteiro: duas questões com o mesmo começo não podem dividir a resposta de um "por quê?".
    # As 8 mensagens são as mesmas que vão para a IA (format_history).
    return tuple((m.get("role"), m.get("content") or "") for m in history[-8:])


def _get(cache: Dict, key: Tuple):
    with _lock:
        item = cache.get(key)
        if item and time.time() - item[0] < CACHE_TTL_SECONDS:
            return item
        cache.pop(key, None)
        return None


def _put(cache: Dict, key: Tuple, *value) -> None:
    with _lock:
        if len(cache) >= _MAX_ITEMS:
            cache.pop(next(iter(cache)))
        cache[key] = (time.time(), *value)


def search(
    question: str,
    mode: str,
    source_filter: str,
    history: Optional[List[Dict[str, Any]]],
    api_key: Optional[str],
    rag: Any,
    academic: Any,
    quota: Any = None,
) -> Dict[str, Any]:
    """Busca as fontes da pergunta. mode = 'live' (bases ao vivo + acervo) ou 'acervo' (só acervo local).
    `quota` (usage_tracker.Quota) controla o uso da chave padrão no planejador."""
    key = (question.strip().lower(), mode, source_filter, _history_key(history))
    cached = _get(_search_cache, key)
    if cached:
        return {**cached[1], "cached": True, "seconds": 0.0}

    start = time.time()
    if mode == "live":
        data = academic.live_multi_search_and_prepare_context(
            question=question, source_filter=source_filter, api_key=api_key,
            max_articles=5, local_rag=rag, history=history, quota=quota,
        )
        chunks = data.get("chunks", [])
        result = {
            "chunks": chunks,
            "keywords": data.get("keywords"),
            "intent": data.get("intent"),
            "articles_found": len(data.get("articles", [])),
        }
    else:
        plan = academic.build_search_plan(question, api_key=api_key, history=history, quota=quota)
        chunks = academic.search_library_by_topic(rag, plan)
        result = {
            "chunks": chunks,
            "keywords": f"EN: {plan['en_broad']} | PT: {plan['pt_clean']}",
            "intent": "Questão de prova" if is_exam_question(question) else None,
            "articles_found": 0,
        }
    result["seconds"] = round(time.time() - start, 1)
    # Busca feita sem o planejador (sem cota) é mais fraca: não vai para o cache de todos
    if result["chunks"] and not (quota and quota.denied):
        _put(_search_cache, key, {k: v for k, v in result.items() if k != "seconds"})
    return {**result, "cached": False}


def _answer_key(question: str, provider: str, model: str, history, chunks) -> Tuple:
    sig = hashlib.sha1("".join(c.get("text", "")[:200] for c in chunks).encode("utf-8")).hexdigest()
    return (question.strip().lower(), provider, model or "", _history_key(history), sig)


def get_cached_answer(question, provider, model, history, chunks) -> Optional[Tuple[str, str]]:
    """Retorna (resposta, modelo usado) se a mesma pergunta já foi respondida com as mesmas fontes."""
    item = _get(_answer_cache, _answer_key(question, provider, model, history, chunks))
    return (item[1], item[2]) if item else None


def store_answer(question, provider, model, history, chunks, answer: str, model_used: str) -> None:
    if answer and not answer.lstrip().startswith(("⚠️", "❌")) and "A resposta foi interrompida" not in answer:
        _put(_answer_cache, _answer_key(question, provider, model, history, chunks), answer, model_used or model)
