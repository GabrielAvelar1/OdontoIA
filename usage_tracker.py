"""
Proteção da chave padrão do Gemini (a do sistema).

Cada pergunta, ou busca na Biblioteca de artigos, que usa essa chave gasta 1 uso, mesmo que chame a IA
duas vezes (planejar a busca e responder). Há um limite por pessoa e um geral: só o limite por pessoa
não bastaria, porque alguém pode criar várias contas. Quem usa a própria chave do Gemini não gasta usos.
Com Claude, ChatGPT e outras IAs, só o planejamento da busca usa a chave do sistema; sem usos, a busca
continua com regras simples e a resposta usa a chave da pessoa.
"""
import datetime
import json
import os
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

import supabase_store

USAGE_FILE = os.path.join(os.path.dirname(__file__), "documents", "usage_stats.json")

DEFAULT_USER_LIMIT = 20
DEFAULT_GLOBAL_LIMIT = 200


def _limit(name: str, default: int) -> int:
    value = supabase_store.setting(name)
    return int(value) if value.isdecimal() else default


def user_limit() -> int:
    return _limit("LIMITE_DIARIO_USUARIO", DEFAULT_USER_LIMIT)


def global_limit() -> int:
    return _limit("LIMITE_DIARIO_GERAL", DEFAULT_GLOBAL_LIMIT)


def quota_day() -> str:
    """O Google zera a cota diária à meia-noite do Pacífico (4h ou 5h da manhã em Brasília)."""
    return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()


def _local_usage() -> int:
    try:
        with open(USAGE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return int(data["requests_today"]) if data.get("date") == quota_day() else 0
    except Exception:
        return 0


def _reserve(user: Optional[Dict[str, Any]]) -> str:
    """Reserva 1 uso. Devolve "ok", "usuario" ou "geral" (qual limite acabou)."""
    if supabase_store.is_enabled():
        if not user or user.get("is_admin"):
            # O administrador e a avaliação contam no total, mas não são bloqueados
            return supabase_store.reserve_usage(user["id"] if user else None, None, None)
        return supabase_store.reserve_usage(user["id"], user_limit(), global_limit())
    # Desenvolvimento local, sem login: só conta
    with open(USAGE_FILE, "w", encoding="utf-8") as f:
        json.dump({"date": quota_day(), "requests_today": _local_usage() + 1}, f)
    return "ok"


def get_today_usage(user: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Uso de hoje: o da própria pessoa ou, para o administrador, o de todo o site."""
    if not supabase_store.is_enabled():
        return {"used": _local_usage(), "limit": global_limit(), "scope": "geral"}
    own = bool(user and not user.get("is_admin"))
    used = 0
    try:
        used = supabase_store.usage_today(quota_day(), user["id"] if own else None)
    except Exception as e:
        print(f"Aviso ao ler cota no Supabase: {e}")
    return {"used": used, "limit": user_limit() if own else global_limit(), "scope": "usuario" if own else "geral"}


class QuotaExceeded(Exception):
    """A pergunta dependia da chave padrão e não há usos disponíveis. A mensagem é mostrada à pessoa."""


_MESSAGES = {
    "usuario": "Você atingiu o limite de hoje da chave gratuita do site.",
    "geral": "A chave gratuita do site atingiu o limite geral de hoje.",
    "erro": "Não foi possível conferir o limite de uso da chave gratuita agora. Tente de novo em instantes.",
}


class Quota:
    """
    Uso da chave padrão em UMA pergunta. Reserva 1 uso só quando a primeira chamada à IA vai acontecer
    (resposta em cache não gasta nada) e reaproveita essa decisão no resto da pergunta.
    required=True: sem usos, a pergunta para. required=False: a busca segue sem o planejador de IA.
    """

    def __init__(self, user: Optional[Dict[str, Any]] = None, required: bool = False):
        self.user = user
        self.required = required
        self.status: Optional[str] = None

    @property
    def denied(self) -> bool:
        return self.status not in (None, "ok")

    def allow(self) -> bool:
        if self.status is None:
            try:
                self.status = _reserve(self.user)
            except Exception as e:
                # Sem conseguir contar, não usa a chave: liberar aqui deixaria a cota desprotegida
                print(f"Aviso ao reservar cota: {e}")
                self.status = "erro"
        if self.denied and self.required:
            message = _MESSAGES.get(self.status, _MESSAGES["erro"])
            if self.status != "erro":
                message += (" Ela volta entre 4h e 5h da manhã (horário de Brasília). Para continuar agora, "
                            "coloque a sua chave no menu de IA, abaixo da pergunta.")
            raise QuotaExceeded(message)
        return not self.denied
