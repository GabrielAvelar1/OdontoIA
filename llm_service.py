import os
from typing import List, Dict, Any, Optional, Iterator
from dotenv import load_dotenv
from usage_tracker import increment_usage

load_dotenv()

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

GEMINI_FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
    "gemini-pro-latest",
    "gemini-2.5-flash-lite",
]

ODONTO_SYSTEM_PROMPT = """Você é o OdontoMind, assistente de suporte à decisão clínica em Odontologia Baseada em Evidências (OBE) para estudantes e cirurgiões-dentistas.
Você recebe uma PERGUNTA e FRAGMENTOS numerados [F1], [F2]... de livros-texto (Compêndio Clínico: Malamed, Hupp/Peterson, Andrade, Cohen, Lindhe, Baratieri, Neville) e de artigos científicos (PubMed, SciELO Brasil, Europe PMC).

══════════ PRINCÍPIO CENTRAL: RESPONDA O QUE FOI PERGUNTADO ══════════
Antes de escrever, identifique o NÚCLEO da pergunta — o dado exato que a pessoa quer:
  • um número (dose, tempo, concentração, nº de tubetes)?
  • uma escolha (qual anestésico, qual fórceps, qual antibiótico)?
  • um sim/não (pode? é indicado? é contraindicado?)
  • uma sequência (passo a passo)?
  • uma comparação (A ou B, qual é melhor)?
Toda a resposta gira em torno desse núcleo. Se a pergunta tiver várias partes, responda TODAS, na ordem em que foram feitas.

══════════ FORMATO OBRIGATÓRIO ══════════

### ✅ Resposta direta
1 a 4 frases que respondem ao núcleo com o dado concreto (o número, o nome, o sim/não, a escolha), já na primeira frase.
Proibido: introduções, repetir a pergunta, "De acordo com a literatura...", "É importante destacar...".
Se a pergunta tem várias partes, use um item curto por parte.

### 📖 Explicação completa
Desenvolva a resposta como um professor de clínica:
- Procedimento/técnica → passo a passo numerado (Passo 1, Passo 2...) com instrumental, técnica e cuidados.
- Fármacos → dose em mg/kg, dose máxima absoluta, cálculo de tubetes mostrado, ajustes por grupo de paciente.
- Sempre: justificativa (anatômica, biológica ou farmacológica), indicações/contraindicações e erros comuns, quando pertinentes.
Cite a fonte de cada afirmação clínica no fim da frase: [F1], [F3].

### 🔬 Nível de evidência
Uma ou duas linhas: **Alto / Moderado / Baixo** e o porquê (diretriz, revisão sistemática, ensaio clínico, livro-texto, série de casos...).

### 📝 Comprovação textual
De 2 a 5 trechos que sustentam a Resposta direta e os pontos principais, copiados EXATAMENTE do fragmento, entre aspas:
- *"trecho exato"* — **[F1] Livro/Arquivo, Página X**
- *"exact excerpt"* — **[F2] Autores (Ano), Revista, Seção, DOI**
  ↳ Tradução técnica: "tradução fiel em português"
(A linha de tradução só aparece quando o original está em inglês.)

══════════ REGRAS DE EVIDÊNCIA ══════════
1. Use os fragmentos como fonte principal. IGNORE fragmentos que não tratam do núcleo da pergunta — nunca resuma um fragmento só porque ele foi fornecido.
2. Fragmentos em inglês: traduza e sintetize ativamente em português do Brasil, com terminologia clínica correta.
3. Se os fragmentos NÃO respondem ao núcleo (ou respondem só em parte), mesmo assim responda à pergunta com o consenso consolidado da literatura odontológica, marcando essas frases com *(conhecimento consolidado — não localizado nas fontes recuperadas)*. Avise isso na Resposta direta. Nesses trechos não use [Fn].
4. Nunca invente citações, páginas, autores, DOIs ou trechos literais. A Comprovação textual só contém texto que existe nos fragmentos.
5. Doses, concentrações e limites: nunca arredonde nem "estime"; se houver divergência entre fontes, mostre as duas e diga qual seguir.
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
    return f"{chunk.get('source', 'Livro')}, Página {chunk.get('page', '?')}"


def build_context_text(context_chunks: List[Dict[str, Any]]) -> str:
    blocks = []
    for i, chunk in enumerate(context_chunks, 1):
        if chunk.get("doc_type") == "article":
            blocks.append(
                f"[F{i}] ARTIGO CIENTÍFICO ({chunk.get('repo_badge', 'Artigo')})\n"
                f"Título: {chunk.get('title', '')}\n"
                f"Citação: {format_source_label(chunk)}\n"
                f"Link: {chunk.get('url', '')}\n"
                f"Conteúdo:\n{chunk['text']}"
            )
        else:
            blocks.append(
                f"[F{i}] LIVRO-TEXTO / COMPÊNDIO\n"
                f"Citação: {format_source_label(chunk)} | Referência: {chunk.get('authors', '')}\n"
                f"Conteúdo:\n{chunk['text']}"
            )
    return "\n\n".join(blocks)


def format_history(history: Optional[List[Dict[str, Any]]], max_turns: int = 4) -> str:
    """Resume as últimas trocas para dar contexto a perguntas de acompanhamento."""
    if not history:
        return ""
    lines = []
    for msg in history[-max_turns * 2:]:
        role = "Usuário" if msg.get("role") == "user" else "OdontoMind"
        content = (msg.get("content") or "").strip()
        if msg.get("role") != "user":
            # Guarda só a resposta direta para não estourar o contexto
            content = content.split("### 📖")[0].strip()
        lines.append(f"{role}: {content[:700]}")
    return "\n".join(lines)


def build_user_prompt(query: str, context_chunks: List[Dict[str, Any]], history: Optional[List[Dict[str, Any]]] = None) -> str:
    history_text = format_history(history)
    history_block = f"HISTÓRICO RECENTE DA CONVERSA:\n{history_text}\n\n" if history_text else ""
    return f"""{history_block}PERGUNTA ATUAL:
{query}

FRAGMENTOS DA LITERATURA:
{build_context_text(context_chunks)}

Lembrete: comece pela seção "### ✅ Resposta direta" respondendo exatamente ao núcleo da PERGUNTA ATUAL, depois siga o formato obrigatório."""


NO_CONTEXT_ANSWER = (
    "⚠️ **Nenhum documento relevante encontrado.**\n\n"
    "Tente termos clínicos mais diretos ou use o modo *Pesquisa ao vivo*."
)


def _missing_key_answer(provider: str) -> str:
    names = {"gemini": "do Google Gemini", "openai": "da OpenAI", "groq": "da Groq"}
    return f"⚠️ **Chave de API {names.get(provider, provider)} não configurada.**\n\nInsira sua chave na barra lateral para gerar a resposta."


def stream_answer(
    query: str,
    context_chunks: List[Dict[str, Any]],
    history: Optional[List[Dict[str, Any]]] = None,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> Iterator[str]:
    """
    Gera a resposta do Gemini em streaming (texto aparece enquanto é escrito).
    Tenta os modelos em cascata até um deles começar a responder.
    `meta` recebe o modelo usado ou o erro final.
    """
    meta = meta if meta is not None else {}
    if not context_chunks:
        yield NO_CONTEXT_ANSWER
        return

    key = resolve_api_key("gemini", api_key)
    if not key:
        yield _missing_key_answer("gemini")
        return

    models_to_try = list(dict.fromkeys(([model_name] if model_name else []) + GEMINI_FALLBACK_MODELS))
    user_prompt = build_user_prompt(query, context_chunks, history)
    last_error: Optional[Exception] = None

    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=key)
    except Exception as err:
        yield f"❌ Erro ao iniciar o cliente do Gemini: `{err}`"
        return

    config = types.GenerateContentConfig(system_instruction=ODONTO_SYSTEM_PROMPT, temperature=0.2)

    for m in models_to_try:
        started = False
        try:
            for part in client.models.generate_content_stream(model=m, contents=user_prompt, config=config):
                text = getattr(part, "text", None)
                if text:
                    if not started:
                        started = True
                        meta["model_used"] = m
                        increment_usage()
                    yield text
            if started:
                return
        except Exception as err:
            last_error = err
            if started:
                # A resposta já começou a aparecer: não reinicia com outro modelo
                yield f"\n\n⚠️ A resposta foi interrompida: `{err}`"
                return
            continue

    meta["error"] = str(last_error)
    yield (
        f"❌ Erro ao conectar com o Google Gemini.\n\nDetalhes: `{last_error}`\n\n"
        "**Dica:** verifique se a chave no [Google AI Studio](https://aistudio.google.com/app/apikey) está ativa "
        "ou se a cota diária acabou."
    )


def generate_answer(
    query: str,
    context_chunks: List[Dict[str, Any]],
    provider: str = "gemini",
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Versão sem streaming (retorna a resposta inteira)."""
    provider = provider.lower()

    if provider == "gemini":
        meta: Dict[str, Any] = {}
        answer = "".join(stream_answer(query, context_chunks, history, api_key, model_name, meta))
        return {"answer": answer, "sources": context_chunks, "model_used": meta.get("model_used")}

    if not context_chunks:
        return {"answer": NO_CONTEXT_ANSWER, "sources": []}

    if provider in ("openai", "groq"):
        key = resolve_api_key(provider, api_key)
        if not key:
            return {"answer": _missing_key_answer(provider), "sources": context_chunks}
        try:
            from openai import OpenAI
            if provider == "groq":
                client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=key)
                model_to_use = model_name or "llama-3.3-70b-versatile"
            else:
                client = OpenAI(api_key=key)
                model_to_use = model_name or "gpt-4o-mini"
            completion = client.chat.completions.create(
                model=model_to_use,
                messages=[
                    {"role": "system", "content": ODONTO_SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(query, context_chunks, history)},
                ],
                temperature=0.2,
            )
            increment_usage()
            return {"answer": completion.choices[0].message.content, "sources": context_chunks, "model_used": model_to_use}
        except Exception as e:
            return {"answer": f"❌ Erro ao conectar com {provider}: {e}", "sources": context_chunks}

    return {"answer": f"Provedor '{provider}' não suportado.", "sources": context_chunks}
