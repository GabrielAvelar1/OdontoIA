"""Provedor Anthropic (Claude) do OdontoMind — usado quando o usuário escolhe Claude e informa a própria chave."""
from typing import Any, Dict, Iterator

CLAUDE_MODELS = {
    "claude-opus-5-5": "Claude Opus 5.5 (mais capaz)",
    "claude-sonnet-5-5": "Claude Sonnet 5.5 (mais barato e rápido)",
}


def stream_claude(system_prompt: str, user_prompt: str, api_key: str, model: str, meta: Dict[str, Any]) -> Iterator[str]:
    """Transmite a resposta do Claude em pedaços de texto. Erros viram mensagens legíveis na própria resposta."""
    try:
        import anthropic
    except ImportError:
        yield "❌ O pacote `anthropic` não está instalado. Rode `pip install anthropic`."
        return

    client = anthropic.Anthropic(api_key=api_key)
    model = model if model in CLAUDE_MODELS else "claude-opus-5-5"

    try:
        # Recusas de segurança são redirecionadas automaticamente para outro modelo no servidor
        with client.beta.messages.stream(
            model=model,
            max_tokens=16000,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            for text in stream.text_stream:
                if text:
                    meta.setdefault("model_used", model)
                    yield text
            final = stream.get_final_message()
            meta["model_used"] = final.model
            if final.stop_reason == "refusal":
                yield "\n\n⚠️ O modelo recusou responder a esta pergunta."
            elif final.stop_reason == "max_tokens":
                yield "\n\n⚠️ A resposta atingiu o limite de tamanho e foi cortada."
    except anthropic.AuthenticationError:
        meta["error"] = "auth"
        yield "❌ Chave da Anthropic inválida. Confira a chave em https://console.anthropic.com/settings/keys"
    except anthropic.PermissionDeniedError:
        meta["error"] = "permission"
        yield "❌ Esta chave da Anthropic não tem permissão para usar este modelo."
    except anthropic.RateLimitError:
        meta["error"] = "rate_limit"
        yield "❌ Limite de uso da Anthropic atingido. Aguarde um minuto ou verifique seus créditos."
    except anthropic.APIConnectionError:
        meta["error"] = "connection"
        yield "❌ Não foi possível conectar à Anthropic. Verifique a internet."
    except anthropic.APIStatusError as e:
        meta["error"] = str(e.status_code)
        yield f"❌ Erro da Anthropic ({e.status_code}): {e.message}"
