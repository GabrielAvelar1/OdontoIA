import os
import streamlit as st
from dotenv import load_dotenv
from rag_engine import OdontoRAG, DOCUMENTS_PATH
from llm_service import stream_answer, resolve_api_key, PROVIDERS, DEFAULT_GEMINI_MODEL
from academic_search_service import AcademicSearchService
from usage_tracker import get_today_usage
import time
import ui
import pipeline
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
    return AcademicSearchService()

rag = get_rag_engine()
academic = get_academic_service()


@st.cache_resource(show_spinner="Preparando a Biblioteca de Referência (diretrizes e revisões Cochrane)...")
def load_reference_library():
    # Roda uma vez por servidor: baixa do PubMed só o que ainda não está indexado
    return ensure_reference_library(rag, academic)


load_reference_library()

# Inicializa o histórico de mensagens
if "messages" not in st.session_state:
    st.session_state.messages = []

if "search_results" not in st.session_state:
    st.session_state.search_results = []

# ==============================================================================
# BARRA LATERAL (SIDEBAR — MONITOR DE COTA & CONFIGURAÇÕES)
# ==============================================================================
with st.sidebar:
    if current_user:
        st.markdown(f"**{current_user['nome']}**  \n<span style='font-size:0.8rem;opacity:0.7'>{current_user['email']}</span>",
                    unsafe_allow_html=True)
        col_new, col_out = st.columns(2)
        if col_new.button("＋ Nova", use_container_width=True, help="Começar uma nova conversa"):
            st.session_state.messages, st.session_state.conversation_id = [], None
            st.rerun()
        if col_out.button("Sair", use_container_width=True):
            auth_ui.logout()
            st.rerun()

        conversations = supabase_store.list_conversations(current_user["id"])
        if conversations:
            st.markdown("##### 🕘 Suas conversas")
            for conv in conversations:
                active = conv["id"] == st.session_state.conversation_id
                if st.button(("▸ " if active else "") + conv["titulo"][:48], key=f"conv_{conv['id']}",
                             use_container_width=True, type="secondary"):
                    st.session_state.conversation_id = conv["id"]
                    st.session_state.messages = supabase_store.load_messages(current_user["id"], conv["id"])
                    st.rerun()
            if st.session_state.conversation_id and st.button("🗑️ Apagar conversa aberta", use_container_width=True):
                supabase_store.delete_conversation(current_user["id"], st.session_state.conversation_id)
                st.session_state.messages, st.session_state.conversation_id = [], None
                st.rerun()
        st.divider()

    st.markdown("### 🤖 Inteligência artificial")

    provider = st.radio(
        "Provedor",
        options=list(PROVIDERS),
        format_func=lambda p: {
            "gemini": "Google Gemini — padrão (gratuito)",
            "claude": "Anthropic Claude — sua chave",
            "openai": "OpenAI — sua chave",
        }[p],
        help="O Gemini usa a chave do sistema. Para Claude ou OpenAI, cole a sua própria chave abaixo.",
    )
    provider_info = PROVIDERS[provider]

    if provider == "openai":
        model_choice = st.text_input("Modelo", value="", placeholder="nome do modelo, ex.: o da sua conta OpenAI")
    else:
        model_options = list(provider_info["models"])
        default_model = DEFAULT_GEMINI_MODEL if provider == "gemini" else model_options[0]
        model_choice = st.selectbox(
            "Modelo",
            options=model_options,
            index=model_options.index(default_model),
            format_func=lambda m: provider_info["models"][m],
        )

    user_key_input = st.text_input(
        "Sua chave de API" + (" (opcional)" if provider == "gemini" else ""),
        value="",
        type="password",
        placeholder="Cole sua chave aqui...",
        key=f"user_key_{provider}",
        help=f"A chave fica só nesta sessão do navegador e não é salva. Crie uma em {provider_info['key_url']}",
    )
    user_key = user_key_input.strip() or None

    if provider == "gemini":
        if user_key:
            st.caption("🔑 Usando a sua chave do Gemini nesta sessão.")
        elif resolve_api_key("gemini"):
            st.caption("🟢 Usando a chave padrão do sistema.")
        else:
            st.warning("Nenhuma chave padrão configurada. Cole a sua acima.")
    elif not user_key:
        st.info(f"Cole sua chave da {provider_info['label']} para usar este provedor.")
    else:
        st.caption(f"🔑 Usando a sua chave da {provider_info['label']} nesta sessão.")

    # O planejador de busca sempre usa Gemini: só repassa a chave do usuário se ela for do Gemini
    active_key = user_key if provider == "gemini" else None

    st.divider()

    # Monitor de Consumo de Cota Diária
    usage = get_today_usage()
    used_today = usage.get("requests_today", 0)
    daily_limit = usage.get("daily_limit", 1500)
    rpm_limit = usage.get("rpm_limit", 15)
    remaining = max(0, daily_limit - used_today)
    progress_val = min(1.0, used_today / daily_limit)

    st.subheader("📈 Uso da chave padrão hoje")
    st.progress(progress_val)
    st.caption(f"**Consultas realizadas hoje:** `{used_today}` / `{daily_limit}`")
    st.caption(f"**Restantes hoje:** `{remaining}` consultas")
    st.caption(f"⚡ **Capacidade:** até {rpm_limit} requisições/min")

    st.divider()

    # Resumo do Acervo
    stats = rag.get_stats()
    st.subheader("📊 Seu Acervo Permanente")
    st.metric(label="Trechos Clínicos Mapeados", value=stats["total_chunks"])
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        st.metric(label="PDFs / Livros", value=stats["total_files"])
    with col_s2:
        st.metric(label="Artigos Salvos", value=stats["total_articles"])

    if is_admin and stats["total_chunks"] > 0:
        if st.button("🔄 Restaurar acervo padrão", use_container_width=True,
                     help="Remove artigos salvos e livros enviados; mantém manuais, Compêndio e Biblioteca de Referência."):
            rag.clear_database()
            ensure_reference_library(rag, academic)
            st.session_state.search_results = []
            st.success("Acervo restaurado.")
            st.rerun()

    st.divider()
    with st.expander("🎓 Ficha Técnica para o TCC"):
        st.markdown("""
        **Nome do Sistema:** OdontoMind  
        **Classificação:** Agente Híbrido de Suporte à Decisão Clínica (*Hybrid Agentic RAG — Metodologia ECC*)  
        **Bases Científicas Ao Vivo:** PubMed Central (EUA), SciELO Brasil (OpenAlex), Europe PMC  
        **Compêndio Padrão-Ouro Integrado:** Malamed (Anestesia), Hupp/Peterson (Cirurgia/Exodontia), Andrade & AHA/CFO (Farmacologia), Cohen/Lopes & Siqueira (Endodontia), Lindhe (Periodontia), Baratieri (Dentística), Neville (Patologia Oral).
        """)

# ==============================================================================
# CABEÇALHO
# ==============================================================================
col_head1, col_head2 = st.columns([7, 3], vertical_alignment="center")
with col_head1:
    ui.render_brand()
with col_head2:
    if st.session_state.messages:
        if st.button("＋ Nova conversa", use_container_width=True):
            st.session_state.messages, st.session_state.conversation_id = [], None
            st.rerun()

# Fora das abas, a caixa de pergunta fica fixa no rodapé da página
chat_query = st.chat_input("Pergunte sobre condutas, técnicas, fármacos, doses ou evidências...")

nav_chat, nav_coletor, nav_livros = st.tabs([
    "💬 Consultar",
    "🔬 Biblioteca de artigos",
    "📂 Livros em PDF"
])

def history_for_llm():
    """Mensagens anteriores (sem a pergunta atual) para perguntas de acompanhamento."""
    return [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[:-1]]


def meta_items(msg):
    items = []
    if msg.get("mode"):
        items.append(msg["mode"])
    if msg.get("intent"):
        items.append(msg["intent"])
    if msg.get("model_used"):
        items.append(f"IA: {msg['model_used']}")
    if msg.get("timing"):
        items.append(msg["timing"])
    if msg.get("keywords"):
        items.append(f"Descritores: {msg['keywords']}")
    return items


# ==============================================================================
# ABA 1: CONSULTAR
# ==============================================================================
with nav_chat:
    col_mode, col_settings = st.columns([3, 2], vertical_alignment="bottom")
    with col_mode:
        mode_option = st.segmented_control(
            "Onde pesquisar",
            options=["live", "acervo"],
            format_func=lambda v: "🌐 Pesquisa ao vivo + Compêndio" if v == "live" else "📚 Só meu acervo",
            default="live",
            help="Ao vivo: busca em tempo real no PubMed, SciELO e Europe PMC e combina com o Compêndio Clínico. "
                 "Só meu acervo: usa apenas o Compêndio, livros em PDF e artigos que você salvou.",
        ) or "live"
    with col_settings:
        with st.popover("⚙️ Bases científicas", use_container_width=True):
            repo_choice = st.radio(
                "Bases científicas (modo ao vivo)",
                options=["all", "scielo", "pubmed", "europe_pmc"],
                format_func=lambda v: {
                    "all": "Todas (PubMed, SciELO, Europe PMC)",
                    "scielo": "🇧🇷 SciELO Brasil",
                    "pubmed": "🇺🇸 PubMed",
                    "europe_pmc": "🇪🇺 Europe PMC",
                }[v],
                disabled=mode_option != "live",
            )
            st.caption(f"IA ativa: **{provider_info['label']}** · `{model_choice or '—'}` (troque na barra lateral)")

    if not st.session_state.messages:
        ui.render_hero()

    # HISTÓRICO
    for i, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "🦷"):
            if msg["role"] == "user":
                with st.container(key=f"umsg_{i}"):
                    st.markdown(msg["content"])
            else:
                ui.render_answer(msg["content"], key=f"h{i}", sources=msg.get("sources", []))
                ui.render_meta(meta_items(msg))
                ui.render_sources(msg.get("sources", []))

    user_query = chat_query

    def persist(msg):
        """Salva a mensagem no histórico do usuário (Supabase). Falhas não interrompem a resposta."""
        if not current_user:
            return
        try:
            if not st.session_state.conversation_id:
                st.session_state.conversation_id = supabase_store.create_conversation(current_user["id"], user_query)
            supabase_store.add_message(current_user["id"], st.session_state.conversation_id, msg)
        except Exception as e:
            st.toast(f"Não foi possível salvar no histórico: {e}")

    if user_query:
        st.session_state.messages.append({"role": "user", "content": user_query})
        persist(st.session_state.messages[-1])
        with st.chat_message("user", avatar="🧑"):
            with st.container(key=f"umsg_{len(st.session_state.messages) - 1}"):
                st.markdown(user_query)

        with st.chat_message("assistant", avatar="🦷"):
            history = history_for_llm()
            mode_label = "Pesquisa ao vivo" if mode_option == "live" else "Só meu acervo"
            status_label = "Pesquisando na literatura..." if mode_option == "live" else "Pesquisando no seu acervo..."

            with st.status(status_label, expanded=False) as status:
                if mode_option == "live":
                    status.write("Planejando os descritores e consultando PubMed, SciELO, Europe PMC e a Biblioteca de Referência...")
                search = pipeline.search(user_query, mode_option, repo_choice, history, active_key, rag, academic)
                sources_found = search["chunks"]
                label = f"{len(sources_found)} trechos selecionados"
                if search["articles_found"]:
                    label = f"{search['articles_found']} artigos analisados · " + label
                label += " · ⚡ busca em cache" if search["cached"] else f" · {search['seconds']:.0f} s"
                status.update(label=label, state="complete")

            meta = {}
            t_answer = time.time()
            cached = pipeline.get_cached_answer(user_query, provider, model_choice, history, sources_found)
            if cached:
                answer, meta["model_used"] = cached
                meta["cached"] = True
            else:
                placeholder = st.empty()
                with placeholder.container():
                    answer = st.write_stream(stream_answer(
                        query=user_query,
                        context_chunks=sources_found,
                        history=history,
                        api_key=user_key,
                        model_name=model_choice,
                        meta=meta,
                        provider=provider,
                    ))
                placeholder.empty()
                answer = answer if isinstance(answer, str) else "".join(map(str, answer))
                pipeline.store_answer(user_query, provider, model_choice, history, sources_found, answer, meta.get("model_used"))

            new_msg = {
                "role": "assistant",
                "content": answer,
                "sources": sources_found,
                "keywords": search.get("keywords"),
                "intent": search.get("intent"),
                "mode": mode_label,
                "model_used": meta.get("model_used"),
                "timing": "⚡ resposta em cache" if meta.get("cached") else
                          f"⏱ busca {search['seconds']:.0f} s · resposta {time.time() - t_answer:.0f} s",
            }
            ui.render_answer(new_msg["content"], key=f"h{len(st.session_state.messages)}", sources=sources_found)
            ui.render_meta(meta_items(new_msg))
            ui.render_sources(sources_found)
            st.session_state.messages.append(new_msg)
            persist(new_msg)

    ui.render_disclaimer()

# ==============================================================================
# ABA 2: COLETOR E BIBLIOTECA DE ARTIGOS (PESQUISAR & SALVAR)
# ==============================================================================
with nav_coletor:
    st.markdown("### Biblioteca de artigos")
    st.caption("Pesquise um tema, escolha os artigos e salve no seu acervo para consultar no modo *Só meu acervo*.")

    col_cq, col_crep, col_cnum = st.columns([4, 3, 2])
    with col_cq:
        coletor_query = st.text_input(
            "Pesquisar Tema para Salvar:",
            placeholder="Ex: exodontia dentes posteriores, peri-implantite tratamento, clareamento caseiro vs consultorio"
        )
    with col_crep:
        coletor_repo = st.selectbox(
            "Base de Busca:",
            options=[
                ("🌐 Todas as Bases", "all"),
                ("🇧🇷 SciELO Brasil (USP, UNICAMP)", "scielo"),
                ("🇺🇸 PubMed Central (EUA)", "pubmed"),
                ("🇪🇺 Europe PMC (Europa)", "europe_pmc")
            ],
            format_func=lambda x: x[0]
        )[1]
    with col_cnum:
        coletor_max = st.selectbox("Artigos por Base:", options=[2, 3, 5], index=1)

    if st.button("🔍 Pesquisar Artigos para Salvar", type="primary"):
        if not coletor_query.strip():
            st.warning("Por favor, digite um tema para pesquisar.")
        else:
            with st.spinner("Buscando nas bases científicas selecionadas com o Planejador ECC..."):
                results = academic.search_all_sources(
                    query=coletor_query,
                    source_filter=coletor_repo,
                    max_per_source=coletor_max,
                    study_type="all_evidence",
                    api_key=active_key
                )
                st.session_state.search_results = results
                if not results:
                    st.warning("Nenhum artigo encontrado. Tente termos sinônimos ou selecione 'Todas as Bases'.")

    # Exibição dos artigos encontrados para salvar
    if st.session_state.search_results:
        st.write(f"#### 📄 Artigos Encontrados ({len(st.session_state.search_results)})")

        if not is_admin:
            st.info("🔒 Só o administrador pode salvar artigos no acervo compartilhado. Você pode abrir e ler os artigos pelos links.")
        if is_admin and st.button("📥 Salvar TODOS os Artigos Encontrados no Acervo Permanente", use_container_width=True):
            pbar = st.progress(0)
            status_box = st.empty()
            total_indexed = 0
            for i, art in enumerate(st.session_state.search_results):
                status_box.text(f"Salvando: {art['title'][:60]}...")
                chunks = academic.fetch_article_content(art)
                count = rag.add_article(art, chunks)
                total_indexed += count
                pbar.progress((i + 1) / len(st.session_state.search_results))
            status_box.success(f"Concluído! {total_indexed} trechos científicos salvos permanentemente no seu acervo.")
            st.rerun()

        st.divider()

        for i, art in enumerate(st.session_state.search_results):
            with st.container():
                st.markdown(f"##### {i+1}. {art.get('repo_badge', '')} [{art['title']}]({art['url']})")
                st.markdown(f"**Autores:** {art['authors']} | **Revista:** *{art['journal']}* ({art['year']})")
                badge_doi = f"**DOI:** [{art['doi']}](https://doi.org/{art['doi']})" if art.get("doi") else ""
                st.markdown(f"**Origem:** `{art['source_repo']}` | {badge_doi}")

                if is_admin and st.button(f"📥 Salvar este Artigo no Acervo Permanente", key=f"btn_save_coletor_{art['id']}"):
                    with st.spinner("Extraindo e salvando no banco vetorial..."):
                        chunks = academic.fetch_article_content(art)
                        count = rag.add_article(art, chunks)
                        st.success(f"Artigo salvo com sucesso! ({count} trechos indexados com citação).")
                        st.rerun()
                st.divider()

    # LISTA DE ARTIGOS JÁ SALVOS NO ACERVO
    st.markdown("### Artigos salvos no seu acervo")
    saved_articles = rag.get_indexed_articles()
    if not saved_articles:
        st.info("Nenhum artigo salvo manualmente no seu acervo ainda. Faça uma busca acima para salvar seus primeiros artigos!")
    else:
        st.caption(f"Total de artigos catalogados: **{len(saved_articles)}**")
        for art in saved_articles:
            with st.expander(f"🔬 {art.get('repo_badge', '📄')} {art.get('title')} ({art.get('year')})"):
                st.markdown(f"**Autores:** {art.get('authors')}")
                st.markdown(f"**Revista:** *{art.get('journal')}* | **Trechos Indexados:** `{art.get('chunks_count', '?')}`")
                st.markdown(f"🔗 [Acessar Artigo Original]({art.get('url')})")

# ==============================================================================
# ABA 3: LIVROS E COMPÊNDIO EM PDF
# ==============================================================================
with nav_livros:
    st.markdown("### Livros e Compêndio em PDF")
    st.info("📘 O acervo inclui a **Biblioteca de Referência** (diretrizes e revisões Cochrane), os **manuais do Ministério da Saúde** revisados e o **Compêndio OdontoMind** (síntese didática).")

    uploaded_files_main = None
    if not is_admin:
        st.caption("🔒 Só o administrador pode adicionar livros ao acervo compartilhado.")
    else:
        uploaded_files_main = st.file_uploader(
            "Selecione um ou mais arquivos PDF de livros:",
            type=["pdf"],
            accept_multiple_files=True,
            key="uploader_main"
        )

    if uploaded_files_main:
        if st.button("📥 Processar e Indexar Livros Selecionados", type="primary"):
            pbar = st.progress(0)
            status_box = st.empty()
            total_added = 0
            for idx, uploaded_file in enumerate(uploaded_files_main):
                status_box.text(f"Lendo e mapeando páginas: {uploaded_file.name}...")
                save_path = os.path.join(DOCUMENTS_PATH, uploaded_file.name)
                with open(save_path, "wb") as f:
                    f.write(uploaded_file.getbuffer())

                chunks_count = rag.add_pdf(save_path)
                total_added += chunks_count
                pbar.progress((idx + 1) / len(uploaded_files_main))

            status_box.success(f"Concluído! {len(uploaded_files_main)} arquivo(s) indexado(s) com {total_added} páginas/trechos mapeados.")
            st.rerun()

    st.divider()
    st.subheader(f"📘 Arquivos de Livros Salvos no Acervo ({len(stats['files'])})")
    for f in stats["files"]:
        st.write(f"- 📕 **{f}**")
