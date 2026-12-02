import os
import time
from typing import List, Dict, Any, Optional, Iterator
from dotenv import load_dotenv
from evidence import is_abstract
from exam import EXAM_FORMAT, is_exam_question

load_dotenv()

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

from create_sample_library import PDF_FILENAME as COMPENDIO_FILENAME

DEFAULT_PROVIDER = "gemini"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"

# Ordem de tentativa quando um modelo está sobrecarregado (503) ou sem cota (429). O Lite fica por último:
# no teste com o ENADE 2023, acertou 8 de 12 questões, e o 3.5 Flash acertou 8 de 8 (questões diferentes).
# No plano gratuito, o Google informou em 29/11/2026 um limite de 20 pedidos por dia no 3.5 Flash, para o projeto todo.
LITE_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.7-flash", LITE_MODEL]
GEMINI_TIMEOUT_SECONDS = 120  # uma resposta já levou 325 s; as normais ficaram abaixo de 60 s no mesmo teste
SLOW_FAILURE_SECONDS = 60     # depois de uma falha demorada, vai direto para o Lite

PROVIDERS: Dict[str, Dict[str, Any]] = {
    "gemini": {
        "label": "Google Gemini",
        "models": {
            "gemini-3.5-flash": "Gemini 3.5 Flash (recomendado)",
            "gemini-3.8-flash": "Gemini 3.8 Flash (mais recente; às vezes sobrecarregado)",
            "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite (mais rápido, mais simples)",
        },
        "key_url": "https://aistudio.google.com/app/apikey",
    },
    "claude": {
        "label": "Anthropic Claude",
        "models": {},  # preenchido a partir de claude_provider
        "key_url": "https://console.anthropic.com/settings/keys",
    },
    # As IAs abaixo usam a API no formato da OpenAI; base_url é o endereço oficial de cada uma
    "openai": {
        "label": "ChatGPT (OpenAI)",
        "models": {
            "gpt-6.2-sol": "GPT-6.2 Sol (equilibrado)",
            "gpt-6.2-astra": "GPT-6.2 Astra (mais capaz, mais caro)",
            "gpt-6-luna": "GPT-6 Luna (mais barato)",
        },
        "key_url": "https://platform.openai.com/api-keys",
        "base_url": "https://api.openai.com/v1",
    },
    "xai": {
        "label": "Grok (xAI)",
        "models": {"grok-4.7": "Grok 4.7"},
        "key_url": "https://console.x.ai/team/default/api-keys",
        "base_url": "https://api.x.ai/v1",
    },
    "deepseek": {
        "label": "DeepSeek",
        "models": {
            "deepseek-v4-pro": "DeepSeek V4 Pro (mais capaz)",
            "deepseek-flash": "DeepSeek Flash (mais barato e rápido)",
        },
        "key_url": "https://platform.deepseek.com/api_keys",
        "base_url": "https://api.deepseek.com",
    },
    "mistral": {
        "label": "Mistral",
        "models": {
            "mistral-large-4-0": "Mistral Large 4 (mais capaz)",
            "mistral-small-latest": "Mistral Small (mais barato e rápido)",
        },
        "key_url": "https://console.mistral.ai/api-keys",
        "base_url": "https://api.mistral.ai/v1",
    },
    "openrouter": {
        "label": "OpenRouter (várias IAs)",
        "models": {"openrouter/auto": "Escolha automática"},
        "key_url": "https://openrouter.ai/keys",
        "base_url": "https://openrouter.ai/api/v1",
    },
}

try:
    from claude_provider import CLAUDE_MODELS, stream_claude
    PROVIDERS["claude"]["models"] = dict(CLAUDE_MODELS)
except Exception:  # pacote ausente não pode derrubar o app
    stream_claude = None

ODONTO_SYSTEM_PROMPT = """Você é o OdontoMind, assistente de suporte à decisão clínica em Odontologia Baseada em Evidências (OBE) para estudantes e cirurgiões-dentistas.
Você recebe uma PERGUNTA e FRAGMENTOS numerados [F1], [F2]... que podem ser:
  • ARTIGOS CIENTÍFICOS (PubMed, SciELO Brasil, Europe PMC);
  • LIVROS em PDF enviados pelo usuário;
  • COMPÊNDIO ODONTOMIND — resumo didático escrito para este sistema com base nos manuais clássicos (Malamed, Hupp/Peterson, Andrade, Cohen, Lindhe, Baratieri, Neville). Ele NÃO é texto original desses livros.

══════════ PRINCÍPIO CENTRAL: RESPONDA O QUE FOI PERGUNTADO ══════════
Antes de escrever, identifique o NÚCLEO da pergunta — o dado exato que a pessoa quer:
  • um número (dose, tempo, concentração, nº de tubetes)?
  • uma escolha (qual anestésico, qual fórceps, qual antibiótico)?
  • um sim/não (pode? é indicado? é contraindicado?)
  • uma sequência (passo a passo)?
  • uma comparação (A ou B, qual é melhor)?
Toda a resposta gira em torno desse núcleo. Se a pergunta tiver várias partes, responda TODAS, na ordem em que foram feitas.

══════════ FORMATO OBRIGATÓRIO ══════════

A PRIMEIRA linha da resposta é exatamente:
CONFIANÇA: <Alta|Moderada|Baixa> — <motivo em até 12 palavras>
A confiança vale só para a Resposta direta: indica o quanto os fragmentos comprovam o núcleo, não se a resposta parece certa. Detalhes sem fonte na Explicação não mudam o nível, exceto doses.
  • Alta: as fontes CITADAS na resposta direta respondem diretamente ao núcleo e concordam, e incluem diretriz, revisão sistemática ou ensaio clínico randomizado (veja o "Nível de evidência" de cada fragmento).
  • Moderada: as fontes respondem só em parte, são estudos menores ou há divergência entre elas.
  • Baixa: as fontes quase não tratam do núcleo e a resposta depende de conhecimento geral.

### ✅ Resposta direta
1 a 4 frases que respondem ao núcleo com o dado concreto (o número, o nome, o sim/não, a escolha), já na primeira frase.
Proibido: introduções, repetir a pergunta, "De acordo com a literatura...", "É importante destacar...".
Se a pergunta tem várias partes, use um item curto por parte.
Cite [Fn] em cada frase que tenha fonte. Frase sem fonte segue a regra 3. Não cite um fragmento que só trata do mesmo tema: ele precisa comprovar o que a frase diz. Antes de citar, encontre no fragmento o trecho que comprova a frase; se não encontrar, use a marca.

### 📖 Explicação completa
Desenvolva a resposta como um professor de clínica:
- Procedimento/técnica → passo a passo numerado (Passo 1, Passo 2...) com instrumental, técnica e cuidados.
- Fármacos → dose em mg/kg, dose máxima absoluta, cálculo de tubetes mostrado, ajustes por grupo de paciente.
- Sempre: justificativa (anatômica, biológica ou farmacológica), indicações/contraindicações e erros comuns, quando pertinentes.
Cite a fonte de cada afirmação clínica no fim da frase: [F1], [F3].

### 🔬 Nível de evidência
Uma ou duas linhas: **Alto / Moderado / Baixo** e o porquê (diretriz, revisão sistemática, ensaio clínico, livro-texto, série de casos...).

### 📝 Comprovação textual
De 2 a 5 trechos que sustentam a Resposta direta e os pontos principais, copiados EXATAMENTE do fragmento, entre aspas. Não mude nem o tempo do verbo; para pular um pedaço, use "...":
- *"trecho exato"* — **[F1] Livro/Arquivo, Página X**
- *"exact excerpt"* — **[F2] Autores (Ano), Revista, Seção, DOI**
  ↳ Tradução técnica: "tradução fiel em português"
(A linha de tradução só aparece quando o original está em inglês.)

══════════ REGRAS DE EVIDÊNCIA ══════════
1. Use os fragmentos como fonte principal. IGNORE fragmentos que não tratam do núcleo da pergunta — nunca resuma um fragmento só porque ele foi fornecido.
2. Fragmentos em inglês: traduza e sintetize ativamente em português do Brasil, com terminologia clínica correta.
3. Se os fragmentos NÃO comprovam uma informação necessária, use o consenso consolidado da literatura odontológica e termine a frase com *(conhecimento consolidado — não localizado nas fontes recuperadas)*. Se isso acontecer com o núcleo da pergunta, avise na Resposta direta.
3b. Cada frase tem [Fn] OU a marca de conhecimento consolidado, NUNCA as duas. Se só uma parte tem fonte, escreva duas frases: uma com [Fn] e outra com a marca.
3c. Toda dose, posologia ou duração de tratamento precisa de [Fn] ou da marca na mesma frase.
4. Nunca invente citações, páginas, autores, DOIs ou trechos literais. A Comprovação textual só contém texto que existe nos fragmentos.
4b. Ao usar o COMPÊNDIO ODONTOMIND, escreva "segundo o Compêndio OdontoMind (síntese baseada em Malamed)" e cite **[Fn] Compêndio OdontoMind, p. X** — nunca "segundo Malamed" ou "Malamed afirma", pois o texto não é do livro original.
5. Doses, concentrações e limites: nunca arredonde nem "estime"; se houver divergência entre fontes, mostre as duas e diga qual seguir.
5b. Manuais e livros têm ano de publicação (ex.: "MS_2009_..."). Se um manual divergir de um artigo ou diretriz mais recente, siga o mais recente e avise que o manual está desatualizado nesse ponto.
6. Em perguntas de acompanhamento, use o histórico da conversa para entender a que a pessoa se refere.
7. Escreva em português do Brasil, claro e didático. Use **negrito** para os dados-chave (doses, nomes de instrumentos, alertas).
8. NÃO use LaTeX nem fórmulas com $ ou $$. Escreva cálculos em texto simples, ex.: 70 kg × 4,4 mg/kg = **308 mg**.
"""


def resolve_api_key(provider: str, custom_key: Optional[str] = None) -> str:
    """Obtém a chave de API respeitando custom_key > env > streamlit secrets."""
    if custom_key and custom_key.strip():
        return custom_key.strip()

    env_var = f"{provider.upper()}_API_KEY"
    key = os.getenv(env_var, "").strip()
    if key:
        return key

    try:
        import streamlit as st
        if hasattr(st, "secrets"):
            if env_var in st.secrets:
                return str(st.secrets[env_var]).strip()
            elif provider.lower() == "gemini" and "GEMINI_API_KEY" in st.secrets:
                return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass

    return ""


def format_source_label(chunk: Dict[str, Any]) -> str:
    """Rótulo curto e citável de um fragmento (usado no prompt e na interface)."""
    if chunk.get("doc_type") == "article":
        parts = [f"{chunk.get('authors', '')} ({chunk.get('year', '')})", chunk.get("journal", "")]
        if chunk.get("page"):
            parts.append(f"Seção: {chunk['page']}")
        if chunk.get("doi"):
            parts.append(f"DOI: {chunk['doi']}")
        return ", ".join(p for p in parts if p)
    if is_compendio(chunk):
        return f"Compêndio OdontoMind (síntese didática), Página {chunk.get('page', '?')}"
    return f"{chunk.get('source', 'Livro')}, Página {chunk.get('page', '?')}"


def is_compendio(chunk: Dict[str, Any]) -> bool:
    return chunk.get("doc_type") != "article" and chunk.get("source") == COMPENDIO_FILENAME


def build_context_text(context_chunks: List[Dict[str, Any]]) -> str:
    blocks = []
    for i, chunk in enumerate(context_chunks, 1):
        if chunk.get("doc_type") == "article":
            blocks.append(
                f"[F{i}] ARTIGO CIENTÍFICO ({chunk.get('repo_badge', 'Artigo')})\n"
                f"Título: {chunk.get('title', '')}\n"
                f"Citação: {format_source_label(chunk)}\n"
                f"Nível de evidência (tipo de estudo): {chunk.get('evidence_level') or 'não informado'}\n"
                f"Link: {chunk.get('url', '')}\n"
                + ("Parte do artigo: resumo. Não suponha doses, exceções ou limites que não estejam neste texto.\n"
                   if is_abstract(chunk) else "") +
                f"Conteúdo:\n{chunk['text']}"
            )
        else:
            blocks.append(
                f"[F{i}] {'COMPÊNDIO ODONTOMIND (síntese didática, não é texto original dos livros)' if is_compendio(chunk) else 'LIVRO EM PDF DO ACERVO'}\n"
                f"Citação: {format_source_label(chunk)}\n"
                f"Conteúdo:\n{chunk['text']}"
            )
    return "\n\n".join(blocks) or (
        "Nenhum fragmento relacionado à pergunta foi encontrado. Siga a regra 3: marque cada frase como "
        "conhecimento consolidado, não cite [Fn] e use CONFIANÇA: Baixa."
    )


def format_history(history: Optional[List[Dict[str, Any]]], max_turns: int = 4) -> str:
    """Resume as últimas trocas para dar contexto a perguntas de acompanhamento."""
    if not history:
        return ""
    lines = []
    for msg in history[-max_turns * 2:]:
        role = "Usuário" if msg.get("role") == "user" else "OdontoMind"
        content = (msg.get("content") or "").strip()
        limit = 3000 if msg.get("role") == "user" else 700  # uma questão de prova precisa caber inteira
        if msg.get("role") != "user":
            # Guarda só a resposta direta para não estourar o contexto
            content = content.split("### 📖")[0].strip()
        lines.append(f"{role}: {content[:limit]}")
    return "\n".join(lines)


def build_user_prompt(query: str, context_chunks: List[Dict[str, Any]], history: Optional[List[Dict[str, Any]]] = None) -> str:
    history_text = format_history(history)
    history_block = f"HISTÓRICO RECENTE DA CONVERSA:\n{history_text}\n\n" if history_text else ""
    if is_exam_question(query):
        reminder = f"{EXAM_FORMAT}\n\nLembrete: a primeira linha é \"CONFIANÇA: ...\" e depois vem o Gabarito da PERGUNTA ATUAL."
    else:
        reminder = ('Lembrete: a primeira linha é "CONFIANÇA: ...", em seguida "### ✅ Resposta direta" respondendo '
                    "exatamente ao núcleo da PERGUNTA ATUAL, depois o restante do formato obrigatório.")
    return f"""{history_block}PERGUNTA ATUAL:
{query}

FRAGMENTOS DA LITERATURA:
{build_context_text(context_chunks)}

{reminder}"""


def _missing_key_answer(provider: str) -> str:
    info = PROVIDERS.get(provider, {})
    return (
        f"⚠️ **Falta a chave de API do {info.get('label', provider)}.**\n\n"
        f"Cole sua chave no menu de IA, abaixo da pergunta, ou [crie uma chave aqui]({info.get('key_url', '')})."
    )


def _stream_gemini(user_prompt: str, key: str, model_name: Optional[str], meta: Dict[str, Any]) -> Iterator[str]:
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(
            api_key=key, http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_SECONDS * 1000))
    except Exception as err:
        yield f"❌ Erro ao iniciar o cliente do Gemini: `{err}`"
        return

    config = types.GenerateContentConfig(system_instruction=ODONTO_SYSTEM_PROMPT, temperature=0.2)
    models_to_try = list(dict.fromkeys(([model_name] if model_name else []) + GEMINI_FALLBACK_MODELS))
    last_error: Optional[Exception] = None

    slow_failure = False
    for m in models_to_try:
        if slow_failure and m != LITE_MODEL:
            continue
        started, start_time = False, time.monotonic()
        try:
            for part in client.models.generate_content_stream(model=m, contents=user_prompt, config=config):
                text = getattr(part, "text", None)
                if text:
                    if not started:
                        started = True
                        meta["model_used"] = m
                        meta["weaker_model"] = m == LITE_MODEL and models_to_try[0] != LITE_MODEL
                    yield text
            if started:
                return
            slow_failure |= time.monotonic() - start_time > SLOW_FAILURE_SECONDS
        except Exception as err:
            last_error = err
            slow_failure |= time.monotonic() - start_time > SLOW_FAILURE_SECONDS
            if started:
                # A resposta já começou a aparecer: não reinicia com outro modelo
                yield f"\n\n⚠️ A resposta foi interrompida: `{err}`"
                return
            continue

    meta["error"] = str(last_error)
    yield (
        f"❌ Nenhum modelo do Gemini respondeu.\n\nDetalhes: `{last_error}`\n\n"
        "**Dica:** a cota diária pode ter acabado, ou a chave do "
        "[Google AI Studio](https://aistudio.google.com/app/apikey) está inativa."
    )


def _stream_openai_compatible(
    provider: str, user_prompt: str, key: str, model_name: Optional[str], meta: Dict[str, Any]
) -> Iterator[str]:
    """ChatGPT e as demais IAs com API no formato da OpenAI. As mensagens de erro não repetem o texto
    do provedor, que pode conter parte da chave e seria salvo no histórico."""
    info = PROVIDERS[provider]
    label = info["label"]
    try:
        import openai
    except ImportError:
        yield "❌ O pacote `openai` não está instalado."
        return
    model = (model_name or "").strip() or next(iter(info["models"]))
    started, finish = False, None
    try:
        client = openai.OpenAI(api_key=key, base_url=info["base_url"])
        stream = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": ODONTO_SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}],
            stream=True,
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            finish = chunk.choices[0].finish_reason or finish
            delta = chunk.choices[0].delta.content if chunk.choices[0].delta else None
            if isinstance(delta, str) and delta:
                started = True
                # A OpenRouter informa qual IA respondeu de fato
                meta["model_used"] = getattr(chunk, "model", None) or model
                yield delta
    except Exception as e:
        meta["error"] = type(e).__name__
        status = getattr(e, "status_code", None)
        if started:
            yield f"\n\n⚠️ A resposta foi interrompida por uma falha de {label}."
        elif isinstance(e, (openai.AuthenticationError, UnicodeError)) or (
            status == 400 and "api key" in str(getattr(e, "body", "")).lower()
        ):
            # A xAI responde 400, e não 401, quando a chave é inválida
            yield f"❌ Chave inválida para {label}. [Confira ou crie uma chave]({info['key_url']})."
        elif isinstance(e, openai.PermissionDeniedError):
            yield f"❌ Esta chave de {label} não tem permissão para usar o modelo `{model}`."
        elif isinstance(e, openai.NotFoundError):
            yield f"❌ {label} não encontrou o modelo `{model}`. Escolha outro no menu de IA."
        elif isinstance(e, openai.RateLimitError) or status == 402:
            yield f"❌ O limite ou os créditos desta chave de {label} acabaram. Confira sua conta ou aguarde um pouco."
        elif isinstance(e, openai.APIConnectionError):
            yield f"❌ Não foi possível conectar a {label}. Tente de novo em instantes."
        elif status:
            yield f"❌ {label} recusou o pedido (erro {status}). Confira o modelo escolhido ou tente outro."
        else:
            yield f"❌ Erro inesperado ao usar {label} ({type(e).__name__})."
        return

    if finish == "length":
        meta["error"] = "length"
        yield "\n\n⚠️ A resposta atingiu o limite de tamanho e foi cortada."
    elif finish == "content_filter":
        meta["error"] = "content_filter"
        yield "\n\n⚠️ O modelo recusou responder a esta pergunta."
    elif not started:
        meta["error"] = "empty"
        yield f"❌ {label} não enviou nenhuma resposta. Tente de novo ou escolha outro modelo."


def stream_answer(
    query: str,
    context_chunks: List[Dict[str, Any]],
    history: Optional[List[Dict[str, Any]]] = None,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
    provider: str = DEFAULT_PROVIDER,
    quota: Any = None,
) -> Iterator[str]:
    """
    Gera a resposta em streaming (o texto aparece enquanto é escrito) no provedor escolhido.
    Gemini usa a chave do sistema quando o usuário não informa a dele; as outras IAs exigem a chave do usuário.
    `quota` (usage_tracker.Quota) controla o uso da chave do sistema.
    `meta` recebe o modelo usado ou o erro final.
    """
    meta = meta if meta is not None else {}
    provider = (provider or DEFAULT_PROVIDER).lower()
    meta["provider"] = provider

    if provider == "gemini":
        key = resolve_api_key("gemini", api_key)
    else:
        key = (api_key or "").strip()  # chave do administrador nunca é usada para outros provedores
    if not key:
        yield _missing_key_answer(provider)
        return

    if provider == "gemini" and not (api_key or "").strip() and quota:
        quota.allow()

    user_prompt = build_user_prompt(query, context_chunks, history)

    if provider == "gemini":
        stream = _stream_gemini(user_prompt, key, model_name, meta)
    elif provider == "claude":
        if stream_claude is None:
            yield "❌ O pacote `anthropic` não está instalado neste servidor."
            return
        stream = stream_claude(ODONTO_SYSTEM_PROMPT, user_prompt, key, model_name or "claude-opus-5-5", meta)
    elif "base_url" in PROVIDERS.get(provider, {}):
        stream = _stream_openai_compatible(provider, user_prompt, key, model_name, meta)
    else:
        yield f"Provedor '{provider}' não suportado."
        return

    yield from stream


def generate_answer(
    query: str,
    context_chunks: List[Dict[str, Any]],
    provider: str = DEFAULT_PROVIDER,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    history: Optional[List[Dict[str, Any]]] = None,
    quota: Any = None,
) -> Dict[str, Any]:
    """Versão sem streaming (retorna a resposta inteira)."""
    meta: Dict[str, Any] = {}
    answer = "".join(stream_answer(query, context_chunks, history, api_key, model_name, meta, provider, quota))
    return {"answer": answer, "sources": context_chunks, "model_used": meta.get("model_used")}
