import logging
import os
import streamlit as st
from dotenv import load_dotenv
from rag_engine import OdontoRAG, DOCUMENTS_PATH
from llm_service import stream_answer, resolve_api_key, PROVIDERS, DEFAULT_PROVIDER, DEFAULT_GEMINI_MODEL
from academic_search_service import AcademicSearchService
from usage_tracker import Quota, QuotaExceeded, get_today_usage
import time
import ui
import pipeline
from evidence import article_details, in_retracted
from reference_library import ensure_reference_library
import supabase_store
import auth_ui

# Carrega variáveis de ambiente
load_dotenv()

st.set_page_config(
    page_title="OdontoMind — Odontologia Baseada em Evidências",
    page_icon="🦷",
    layout="centered",
    initial_sidebar_state="collapsed"
)
ui.inject_css()

# Com o Supabase configurado, o site exige login (cada pessoa tem seu histórico).
# Sem ele (desenvolvimento local), o app abre direto e quem usa é tratado como administrador.
if supabase_store.is_enabled():
    try:
        supabase_store.check_connection()
    except Exception as e:
        st.error(f"Não foi possível conectar ao banco de dados (Supabase): {e}")
        st.stop()
    current_user = auth_ui.require_login()
    is_admin = current_user["is_admin"]
else:
    current_user, is_admin = None, True

if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None

# Inicializa os serviços
@st.cache_resource
def get_rag_engine():
    return OdontoRAG()

@st.cache_resource
def get_academic_service():
    # O mesmo modelo que compara sentidos no acervo ordena os artigos
    return AcademicSearchService(rag.embedding_fn)

rag = get_rag_engine()
academic = get_academic_service()


@st.cache_resource(ttl=86400, show_spinner="Preparando a Biblioteca de Referência (diretrizes e revisões Cochrane)...")
def load_reference_library():
    # Roda ao iniciar o servidor e uma vez por dia: baixa do PubMed só o que ainda não está
    # indexado e confere se algum artigo do acervo foi retratado
    added = ensure_reference_library(rag, academic)
    rag.refresh_retracted(academic)
    return added


load_reference_library()

# Inicializa o histórico de mensagens
if "messages" not in st.session_state:
    st.session_state.messages = []

if "search_results" not in st.session_state:
    st.session_state.search_results = []

# Vem antes da barra lateral para `busy` travar também os botões dela; st.bottom mantém a caixa no rodapé
with st.bottom:
    chat_query = st.chat_input(
        "Faça uma pergunta...",
        submit_mode="disable",
    )
    # Qualquer clique no meio da resposta recarregaria a página e interromperia a IA
    busy = bool(chat_query)

# ==============================================================================
# BARRA LATERAL (SIDEBAR — MONITOR DE COTA & CONFIGURAÇÕES)
# ==============================================================================
with st.sidebar:
    if current_user:
        st.markdown(f"**{current_user['nome']}**")
        st.caption(current_user["email"])
        if st.button("Nova conversa", icon=":material/add:", key="new_side", use_container_width=True, disabled=busy):
            st.session_state.messages, st.session_state.conversation_id = [], None
            st.rerun()

        conversations = supabase_store.list_conversations(current_user["id"])
        if conversations:
            st.caption("Suas conversas")
            with st.container(gap=None):
                for conv in conversations:
                    active = conv["id"] == st.session_state.conversation_id
                    if st.button(conv["titulo"], key="conv_open" if active else f"conv_{conv['id']}",
                                 use_container_width=True, type="tertiary", disabled=busy):
                        st.session_state.conversation_id = conv["id"]
                        st.session_state.messages = supabase_store.load_messages(current_user["id"], conv["id"])
                        st.rerun()
            if st.session_state.conversation_id and st.button("Apagar conversa aberta", icon=":material/delete:",
                                                              use_container_width=True, disabled=busy):
                supabase_store.delete_conversation(current_user["id"], st.session_state.conversation_id)
                st.session_state.messages, st.session_state.conversation_id = [], None
                st.rerun()
        st.divider()

    # Monitor de Consumo de Cota Diária
    usage = get_today_usage(current_user)
    used, limit = usage["used"], usage["limit"]
    own = usage["scope"] == "usuario"

    st.progress(min(1.0, used / limit) if limit else 1.0,
                text=f"{'Seu uso gratuito hoje' if own else 'Uso da chave padrão hoje'}: {used} de {limit}")
    st.caption(("Com a sua chave do Gemini, você não gasta esses usos. " if own else
                "Ao chegar no limite, só o administrador continua com a chave padrão. ")
               + "O limite volta entre 4h e 5h da manhã (Brasília).")
    st.divider()

    # Resumo do Acervo
    stats = rag.get_stats()
    ui.render_library_stats(stats)

    if is_admin and stats["total_chunks"] > 0:
        if st.button("Restaurar acervo padrão", icon=":material/restart_alt:", use_container_width=True, disabled=busy,
                     help="Remove artigos salvos e livros enviados; mantém manuais, Compêndio e Biblioteca de Referência."):
            rag.clear_database()
            ensure_reference_library(rag, academic)
            st.session_state.search_results = []
            st.success("Acervo restaurado.")
            st.rerun()

    with st.expander("Ficha técnica para o TCC", icon=":material/school:"):
        st.markdown("""
        **Nome do Sistema:** OdontoMind  
        **Classificação:** Agente Híbrido de Suporte à Decisão Clínica (*Hybrid Agentic RAG — Metodologia ECC*)  
        **Bases Científicas Ao Vivo:** PubMed Central (EUA), SciELO Brasil (OpenAlex), Europe PMC  
        **Compêndio Padrão-Ouro Integrado:** Malamed (Anestesia), Hupp/Peterson (Cirurgia/Exodontia), Andrade & AHA/CFO (Farmacologia), Cohen/Lopes & Siqueira (Endodontia), Lindhe (Periodontia), Baratieri (Dentística), Neville (Patologia Oral).
        """)

    if current_user and st.button("Sair", icon=":material/logout:", use_container_width=True, disabled=busy):
        auth_ui.logout()
        st.rerun()

# ==============================================================================
# CABEÇALHO
# ==============================================================================
col_head1, col_head2 = st.columns([7, 3], vertical_alignment="center")
with col_head1:
    ui.render_brand()
with col_head2:
    if st.session_state.messages:
        if st.button("Nova conversa", icon=":material/add:", key="new_top", use_container_width=True, disabled=busy):
            st.session_state.messages, st.session_state.conversation_id = [], None
            st.rerun()

# ==============================================================================
# RODAPÉ FIXO: CAIXA DE PERGUNTA + ONDE PESQUISAR, BASES E IA
# ==============================================================================
MODE_LABELS = {"live": "Pesquisa ao vivo", "acervo": "Só meu acervo"}
REPO_LABELS = {"all": "Todas as bases", "scielo": "SciELO Brasil", "pubmed": "PubMed", "europe_pmc": "Europe PMC"}
# Nomes curtos nos botões, para os três caberem em uma linha no celular
MODE_SHORT = {"live": "Ao vivo", "acervo": "Meu acervo"}
REPO_SHORT = {**REPO_LABELS, "all": "3 bases", "scielo": "SciELO"}
PROVIDER_LABELS = {
    "gemini": "Google Gemini — padrão (gratuito)",
    **{p: f"{info['label']} — sua chave" for p, info in PROVIDERS.items() if p != "gemini"},
}

st.session_state.setdefault("search_mode", "live")
st.session_state.setdefault("search_repo", "all")
st.session_state.setdefault("ai_provider", DEFAULT_PROVIDER)
st.session_state.setdefault("model_gemini", DEFAULT_GEMINI_MODEL)
# O Streamlit descarta campos que saem da tela; regravar mantém o modelo e a chave de cada IA
# quando a pessoa troca de provedor. As chaves ficam só nesta sessão e são apagadas ao sair.
for _provider in PROVIDERS:
    for _key in (f"user_key_{_provider}", f"model_{_provider}"):
        if _key in st.session_state:
            st.session_state[_key] = st.session_state[_key]

with st.bottom:
    with st.container(key="composer_tools", horizontal=True, gap="small"):
        mode_option = st.session_state.search_mode
        with st.popover(
            MODE_SHORT[mode_option],
            icon=":material/travel_explore:" if mode_option == "live" else ":material/library_books:",
            key="pop_mode", disabled=busy,
        ):
            st.radio(
                "Onde pesquisar",
                options=list(MODE_LABELS),
                format_func=MODE_LABELS.get,
                captions=[
                    "PubMed, SciELO e Europe PMC em tempo real, mais o acervo",
                    "Diretrizes, manuais, livros e artigos salvos",
                ],
                key="search_mode",
            )

        repo_choice = st.session_state.search_repo
        with st.popover(
            REPO_SHORT[repo_choice], icon=":material/database:", key="pop_repo",
            disabled=busy or mode_option != "live",
            # Dica só quando está bloqueado: com o menu aberto, ela cobriria as opções
            help=None if mode_option == "live" else "As bases só são usadas na pesquisa ao vivo",
        ):
            st.radio("Bases científicas", options=list(REPO_LABELS), format_func=REPO_LABELS.get, key="search_repo")

        provider = st.session_state.ai_provider
        provider_info = PROVIDERS[provider]
        current_model = st.session_state.get(f"model_{provider}") or next(iter(provider_info["models"]), "")
        ai_label = provider_info["models"].get(current_model, current_model or provider_info["label"]).split(" (")[0]
        if current_model not in provider_info["models"]:
            # Nome digitado pode ser longo e espremer os outros botões no celular
            ai_label = ai_label.split("/")[-1]
            ai_label = ai_label if len(ai_label) <= 18 else ai_label[:17] + "…"
        needs_key = provider != "gemini" and not (st.session_state.get(f"user_key_{provider}") or "").strip()
        with st.popover(
            ai_label, icon=":material/key_off:" if needs_key else ":material/smart_toy:",
            key="pop_ai", disabled=busy,
        ):
            st.selectbox("Inteligência artificial", options=list(PROVIDERS), format_func=PROVIDER_LABELS.get, key="ai_provider")
            model_choice = st.selectbox(
                "Modelo",
                options=list(provider_info["models"]),
                format_func=lambda m: provider_info["models"].get(m, m),
                key=f"model_{provider}",
                # Nessas IAs, dá para digitar o código de outro modelo da conta
                accept_new_options="base_url" in provider_info,
                help="Você também pode digitar o código de outro modelo." if "base_url" in provider_info else None,
            )
            user_key = st.text_input(
                "Sua chave de API" + (" (opcional)" if provider == "gemini" else ""),
                type="password",
                placeholder="Cole sua chave aqui...",
                key=f"user_key_{provider}",
                help="A chave fica só nesta sessão e não é salva.",
            ).strip() or None
            st.link_button(
                f"Pegar minha chave: {provider_info['label']}", provider_info["key_url"],
                icon=":material/open_in_new:", use_container_width=True,
            )

            if user_key:
                st.caption(f"🔑 Usando a sua chave: {provider_info['label']}.")
            elif provider != "gemini":
                st.caption(f"⚠️ Cole sua chave para usar: {provider_info['label']}.")
            elif resolve_api_key("gemini"):
                st.caption("🟢 Usando a chave padrão do sistema.")
            else:
                st.caption("⚠️ Nenhuma chave padrão configurada. Cole a sua acima.")

# O planejador de busca sempre usa Gemini: só repassa a chave do usuário se ela for do Gemini
active_key = user_key if provider == "gemini" else None

nav_chat, nav_coletor, nav_livros = st.tabs([
    "Consultar",
    "Biblioteca de artigos",
    "Livros em PDF"
])

def history_for_llm():
    """Mensagens anteriores (sem a pergunta atual) para perguntas de acompanhamento."""
    return [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]


def problems_text(problems):
    return (f"⚠️ Busca parcial. Falhou, no todo ou em parte: {', '.join(problems)}. Pode haver menos fontes do que "
            "o normal: confira com atenção ou tente de novo mais tarde.")


def meta_items(msg):
    items = []
    if msg.get("mode"):
        items.append(msg["mode"])
    if msg.get("intent"):
        items.append(msg["intent"])
    if msg.get("model_used"):
        items.append(f"IA: {msg['model_used']}")
    if msg.get("articles_analyzed"):
        items.append(f"{msg['articles_analyzed']} artigos comparados, {msg['articles_found']} escolhidos")
    elif msg.get("articles_found"):
        items.append(f"{msg['articles_found']} artigos escolhidos")
    if msg.get("timing"):
        items.append(msg["timing"])
    if msg.get("keywords"):
        items.append(f"Descritores: {msg['keywords']}")
    return items


# ==============================================================================
# ABA 1: CONSULTAR
# ==============================================================================
AVATARS = {"user": ":material/person:", "assistant": ":material/dentistry:"}

with nav_chat:
    if not st.session_state.messages and not busy:
        ui.render_hero()

    # HISTÓRICO
    for i, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"], avatar=AVATARS[msg["role"]]):
            if msg["role"] == "user":
                with st.container(key=f"umsg_{i}"):
                    st.markdown(msg["content"])
            else:
                if msg.get("weaker_model"):
                    st.warning("O modelo escolhido não respondeu. Esta resposta é do **Gemini Flash-Lite**, um modelo "
                               "reserva que pode errar mais. Confira com atenção, tente mais tarde ou use a sua chave.")
                if msg.get("search_problems"):
                    st.caption(problems_text(msg["search_problems"]))
                ui.render_answer(msg["content"], key=f"h{i}", sources=msg.get("sources", []))
                ui.render_sources(msg.get("sources", []), key=f"h{i}", answer=msg["content"])
                ui.render_meta(meta_items(msg))

    user_query = chat_query

    def persist(*msgs):
        """Salva as mensagens, em ordem, no histórico do usuário (Supabase). Falhas não interrompem a resposta."""
        if not current_user:
            return
        try:
            if not st.session_state.conversation_id:
                st.session_state.conversation_id = supabase_store.create_conversation(current_user["id"], user_query)
            for msg in msgs:
                supabase_store.add_message(current_user["id"], st.session_state.conversation_id, msg)
        except Exception as e:
            st.toast(f"Não foi possível salvar no histórico: {e}")

    if user_query:
        st.session_state.messages.append({"role": "user", "content": user_query})
        with st.chat_message("user", avatar=AVATARS["user"]):
            with st.container(key=f"umsg_{len(st.session_state.messages) - 1}"):
                st.markdown(user_query)

        with st.chat_message("assistant", avatar=AVATARS["assistant"]):
            history = history_for_llm()
            mode_label = MODE_LABELS[mode_option]
            quota = Quota(current_user, required=provider == "gemini" and not user_key)
            waiting = st.empty()

            def show_step(name):
                waiting.markdown(ui.wait_html(mode_option, name), unsafe_allow_html=True)

            try:
                show_step("plan")
                search = pipeline.search(user_query, mode_option, repo_choice, history, active_key, rag, academic, quota,
                                         on_step=show_step)
                sources_found = search["chunks"]
                found = f"{search['articles_found']} artigos escolhidos" if search["articles_found"] else "Trechos do acervo escolhidos"
                if search.get("articles_analyzed"):
                    found += f" entre {search['articles_analyzed']} encontrados"
                waiting.markdown(f'<p class="om-found">{found}. Escrevendo a resposta…</p>', unsafe_allow_html=True)

                meta = {}
                t_answer = time.time()
                cached = pipeline.get_cached_answer(user_query, provider, model_choice, history, sources_found)
                if cached:
                    answer, meta["model_used"] = cached
                    meta["cached"] = True
                else:
                    writing, answer, drawn = st.empty(), "", 0.0
                    for piece in stream_answer(
                        query=user_query,
                        context_chunks=sources_found,
                        history=history,
                        api_key=user_key,
                        model_name=model_choice,
                        meta=meta,
                        provider=provider,
                        quota=quota,
                    ):
                        answer += str(piece)
                        # Redesenhar a cada pedacinho deixaria a página lenta
                        if time.monotonic() - drawn > 0.15:
                            writing.markdown(ui.preview(answer), unsafe_allow_html=True)
                            drawn = time.monotonic()
                    # A resposta do modelo reserva não vai para o cache: o modelo escolhido pode voltar logo
                    if not meta.get("error") and not meta.get("weaker_model"):
                        pipeline.store_answer(user_query, provider, model_choice, history, sources_found, answer, meta.get("model_used"))

                new_msg = {
                    "role": "assistant",
                    "content": answer,
                    "sources": sources_found,
                    "keywords": search.get("keywords"),
                    "intent": search.get("intent"),
                    "mode": mode_label,
                    "articles_found": search.get("articles_found"),
                    "articles_analyzed": search.get("articles_analyzed"),
                    "model_used": meta.get("model_used"),
                    "weaker_model": meta.get("weaker_model", False),
                    "search_problems": search.get("problems", []),
                    "timing": "resposta em cache" if meta.get("cached") else
                              f"busca {search['seconds']:.0f} s · resposta {time.time() - t_answer:.0f} s",
                }
            except QuotaExceeded as e:
                new_msg = {"role": "assistant", "content": f"⚠️ {e}"}
            except Exception:
                logging.exception("Falha ao buscar ou responder")
                new_msg = {
                    "role": "assistant",
                    "content": "❌ Não foi possível concluir a resposta. Tente de novo ou troque "
                               "onde pesquisar ou a IA, abaixo da pergunta.",
                }
            st.session_state.messages.append(new_msg)
            persist(*st.session_state.messages[-2:])
            # Redesenha a partir do histórico: libera os controles do rodapé e atualiza "Suas conversas"
            st.rerun()

    ui.render_disclaimer()

# ==============================================================================
# ABA 2: COLETOR E BIBLIOTECA DE ARTIGOS (PESQUISAR & SALVAR)
# ==============================================================================
with nav_coletor:
    st.markdown("### Biblioteca de artigos")
    st.caption("Pesquise um tema em português e veja primeiro os artigos mais ligados a ele.")

    with st.form("coletor", border=False):
        col_cq, col_crep, col_go = st.columns([5, 3, 2], vertical_alignment="bottom")
        coletor_query = col_cq.text_input("Tema", placeholder="Ex.: clareamento caseiro ou de consultório")
        coletor_repo = col_crep.selectbox("Base", options=list(REPO_LABELS), format_func=REPO_LABELS.get)
        coletor_go = col_go.form_submit_button("Pesquisar", icon=":material/search:", type="primary", use_container_width=True)

    if coletor_go:
        if not coletor_query.strip():
            st.warning("Digite um tema para pesquisar.")
        else:
            with st.spinner("Buscando e ordenando os artigos..."):
                problems = set()
                st.session_state.search_results = academic.search_all_sources(
                    query=coletor_query,
                    source_filter=coletor_repo,
                    max_per_source=10,
                    study_type="all_evidence",
                    api_key=active_key,
                    quota=Quota(current_user),
                    problems=problems,
                )
            if problems:
                st.caption(problems_text(sorted(problems)))
            if not st.session_state.search_results:
                st.warning("Nenhum artigo encontrado. Tente um sinônimo ou escolha “Todas as bases”.")

    # Exibição dos artigos encontrados
    if st.session_state.search_results:
        SORTS = {
            "Mais ligados ao tema": None,
            "Mais recentes": lambda a: str(a.get("year") or "")[:4],
            "Mais citados": lambda a: a.get("cited_by") or 0,
        }
        STUDIES = {"Todos os estudos": range(8), "Diretrizes e revisões sistemáticas": (1,), "Ensaios clínicos": (2, 3),
                   "Estudos observacionais": (4,), "Revisões narrativas": (5,)}
        col_sort, col_type, col_free = st.columns([3, 4, 3], vertical_alignment="bottom")
        sort_by = col_sort.selectbox("Ordenar por", list(SORTS), key="lib_sort")
        study = col_type.selectbox("Tipo de estudo", list(STUDIES), key="lib_study")
        only_free = col_free.checkbox("Só texto completo grátis", key="lib_free")

        results = [{**a, **article_details(a)} for a in st.session_state.search_results]
        shown = [a for a in results if (a.get("evidence_rank") or 0) in STUDIES[study]
                 and (not only_free or a["access"] == "free")]
        if SORTS[sort_by]:
            shown.sort(key=SORTS[sort_by], reverse=True)
        st.caption(f"{len(shown)} de {len(results)} artigos")
        if not shown:
            st.info("Nenhum artigo com esses filtros. Mude o tipo de estudo ou desmarque o texto grátis.")

        def save_article(art):
            return rag.add_article(art, academic.fetch_article_content(art))

        for art in shown:
            st.markdown(ui.article_result(art), unsafe_allow_html=True)
            if is_admin and st.button("Salvar no acervo", icon=":material/bookmark_add:", key=f"btn_save_coletor_{art['id']}"):
                with st.spinner("Salvando..."):
                    count = save_article(art)
                st.toast(f"Artigo salvo: {count} trechos.")
        ui.render_references([{**a, "doc_type": "article"} for a in shown], key="lib", label="Referências destes artigos")

        if is_admin and shown and st.button(f"Salvar os {len(shown)} artigos no acervo", icon=":material/library_add:",
                                            use_container_width=True):
            pbar, total_indexed = st.progress(0.0), 0
            for i, art in enumerate(shown):
                pbar.progress(i / len(shown), text=f"Salvando: {art['title'][:60]}...")
                total_indexed += save_article(art)
            pbar.empty()
            st.success(f"{len(shown)} artigos salvos, com {total_indexed} trechos.")

    # LISTA DE ARTIGOS JÁ SALVOS NO ACERVO
    st.markdown("### Artigos salvos no acervo")
    saved_articles = rag.get_indexed_articles()
    if not saved_articles:
        st.info("Nenhum artigo salvo ainda." + (" Pesquise um tema acima e salve os que quiser." if is_admin else ""))
    else:
        st.caption(f"{len(saved_articles)} artigos, usados também no modo “{MODE_LABELS['acervo']}”")
        for art in saved_articles:
            if in_retracted(art, rag.retracted):
                st.warning("Artigo retratado: ficou fora das buscas.")
            st.markdown(ui.article_result(art, saved=True), unsafe_allow_html=True)

# ==============================================================================
# ABA 3: LIVROS E COMPÊNDIO EM PDF
# ==============================================================================
with nav_livros:
    st.markdown("### Livros em PDF")
    st.caption("O acervo também inclui a Biblioteca de Referência (diretrizes e revisões Cochrane), os manuais do "
               "Ministério da Saúde e o Compêndio OdontoMind, uma síntese didática.")

    uploaded_files_main = None
    if not is_admin:
        st.caption("Só o administrador pode adicionar livros ao acervo.")
    else:
        uploaded_files_main = st.file_uploader(
            "Selecione um ou mais arquivos PDF de livros:",
            type=["pdf"],
            accept_multiple_files=True,
            key="uploader_main"
        )

    if uploaded_files_main:
        if st.button("Adicionar ao acervo", icon=":material/upload:", type="primary"):
            pbar = st.progress(0)
            status_box = st.empty()
            total_added = 0
            for idx, uploaded_file in enumerate(uploaded_files_main):
                status_box.text(f"Lendo e mapeando páginas: {uploaded_file.name}...")
                save_path = os.path.join(DOCUMENTS_PATH, os.path.basename(uploaded_file.name))
                with open(save_path, "wb") as f:
                    f.write(uploaded_file.getbuffer())

                chunks_count = rag.add_pdf(save_path)
                total_added += chunks_count
                pbar.progress((idx + 1) / len(uploaded_files_main))

            status_box.success(f"Concluído! {len(uploaded_files_main)} arquivo(s) indexado(s) com {total_added} páginas/trechos mapeados.")
            st.rerun()

    ui.render_books(stats["files"])
