import os
import streamlit as st
from dotenv import load_dotenv
from rag_engine import OdontoRAG, DOCUMENTS_PATH
from llm_service import stream_answer, resolve_api_key
from academic_search_service import AcademicSearchService
from usage_tracker import get_today_usage
import ui

# Carrega variáveis de ambiente
load_dotenv()

st.set_page_config(
    page_title="OdontoMind — Odontologia Baseada em Evidências",
    page_icon="🦷",
    layout="centered",
    initial_sidebar_state="collapsed"
)
ui.inject_css()

# Inicializa os serviços
@st.cache_resource
def get_rag_engine():
    return OdontoRAG()

@st.cache_resource
def get_academic_service():
    return AcademicSearchService()

rag = get_rag_engine()
academic = get_academic_service()

# Inicializa o histórico de mensagens
if "messages" not in st.session_state:
    st.session_state.messages = []

if "search_results" not in st.session_state:
    st.session_state.search_results = []

# ==============================================================================
# BARRA LATERAL (SIDEBAR — MONITOR DE COTA & CONFIGURAÇÕES)
# ==============================================================================
with st.sidebar:
    st.markdown("### Configurações")
    st.caption("Chave de API, cota de uso e acervo")
    st.divider()

    # Status da Chave Oficial
    has_system_key = bool(resolve_api_key("gemini"))
    if has_system_key:
        st.success("🟢 Chave padrão do sistema ativa")
    else:
        st.warning("⚠️ Nenhuma chave padrão detectada")

    # Substituição por chave pessoal opcional
    custom_key_input = st.text_input(
        "Substituir por chave pessoal (opcional):",
        value="",
        type="password",
        placeholder="Cole sua chave aqui...",
        help="Deixe em branco para usar a chave padrão do sistema."
    )
    active_key = custom_key_input if custom_key_input.strip() else None
    if active_key:
        st.caption("🔑 Utilizando sua chave personalizada para esta sessão.")

    st.divider()

    # Monitor de Consumo de Cota Diária
    usage = get_today_usage()
    used_today = usage.get("requests_today", 0)
    daily_limit = usage.get("daily_limit", 1500)
    rpm_limit = usage.get("rpm_limit", 15)
    remaining = max(0, daily_limit - used_today)
    progress_val = min(1.0, used_today / daily_limit)

    st.subheader("📈 Limite de Uso da IA")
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

    if stats["total_chunks"] > 0:
        if st.button("🔄 Restaurar Acervo Padrão-Ouro", use_container_width=True):
            rag.clear_database()
            st.session_state.search_results = []
            st.success("Acervo restaurado para o Compêndio Clínico Padrão-Ouro!")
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
            st.session_state.messages = []
            st.rerun()

# Fora das abas, a caixa de pergunta fica fixa no rodapé da página
chat_query = st.chat_input("Pergunte sobre condutas, técnicas, fármacos, doses ou evidências...")

nav_chat, nav_coletor, nav_livros = st.tabs([
    "💬 Consultar",
    "🔬 Biblioteca de artigos",
    "📂 Livros em PDF"
])

QUICK_PROMPTS = [
    ("🦷 Exodontia de posteriores", "Passo a passo, alavancas e fórceps",
     "Qual o passo a passo de uma extração de dentes posteriores, incluindo anestesia, sindesmotomia, alavancas, escolha dos fórceps e sutura?"),
    ("💉 Dose máxima de lidocaína", "Cálculo em mg/kg e nº de tubetes",
     "Qual a dose máxima de lidocaína 2% com epinefrina 1:100.000 para um adulto de 70 kg e quantos tubetes isso representa?"),
    ("🔬 Tratamento endodôntico", "Irrigação, odontometria e obturação",
     "Qual o passo a passo do tratamento endodôntico, incluindo soluções irrigadoras, odontometria e remoção de smear layer?"),
    ("❤️ Profilaxia de endocardite", "Quem tem indicação e posologia",
     "Quais pacientes têm indicação de profilaxia antibiótica para endocardite infecciosa em procedimentos odontológicos e qual a posologia, inclusive para alérgicos à penicilina?"),
    ("🤰 Atendimento a gestantes", "Trimestre, anestésico e fármacos seguros",
     "Qual o melhor trimestre para atender gestantes, qual anestésico local usar e quais medicamentos são seguros ou contraindicados?"),
    ("🪥 Curetas de Gracey", "Qual cureta para cada face",
     "Qual cureta de Gracey usar em cada região e face dentária durante a raspagem periodontal?"),
]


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
        items.append(msg["model_used"])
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
        with st.popover("⚙️ Modelo e bases", use_container_width=True):
            model_choice = st.radio(
                "Modelo de IA",
                options=["gemini-3.5-flash-lite", "gemini-3.8-flash"],
                format_func=lambda v: "⚡ Gemini 3.5 Flash-Lite (rápido)" if v == "gemini-3.5-flash-lite" else "🧠 Gemini 3.8 Flash (mais profundo)",
            )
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

    quick_prompt = None

    if not st.session_state.messages:
        ui.render_hero()
        st.markdown('<div class="om-section-label">Comece por um exemplo</div>', unsafe_allow_html=True)
        with st.container(key="quick_prompts"):
            cols = st.columns(2)
            for i, (title, desc, prompt) in enumerate(QUICK_PROMPTS):
                with cols[i % 2]:
                    if st.button(f"**{title}**  \n{desc}", key=f"qp_{i}", use_container_width=True):
                        # Guarda a pergunta e recarrega para a tela de boas-vindas sumir
                        st.session_state.pending_prompt = prompt
                        st.rerun()

    if st.session_state.get("pending_prompt"):
        quick_prompt = st.session_state.pop("pending_prompt")

    # HISTÓRICO
    for i, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "🦷"):
            if msg["role"] == "user":
                with st.container(key=f"umsg_{i}"):
                    st.markdown(msg["content"])
            else:
                ui.render_answer(msg["content"], key=f"h{i}")
                ui.render_meta(meta_items(msg))
                ui.render_sources(msg.get("sources", []))

    user_query = chat_query
    if quick_prompt:
        user_query = quick_prompt

    if user_query:
        st.session_state.messages.append({"role": "user", "content": user_query})
        with st.chat_message("user", avatar="🧑"):
            with st.container(key=f"umsg_{len(st.session_state.messages) - 1}"):
                st.markdown(user_query)

        with st.chat_message("assistant", avatar="🦷"):
            history = history_for_llm()
            keywords_used = intent_detected = None
            question_for_llm = user_query

            if mode_option == "live":
                mode_label = "Pesquisa ao vivo"
                with st.status("Pesquisando na literatura...", expanded=False) as status:
                    status.write("Planejando os descritores e consultando PubMed, SciELO e Europe PMC...")
                    search_data = academic.live_multi_search_and_prepare_context(
                        question=user_query,
                        source_filter=repo_choice,
                        api_key=active_key,
                        max_articles=5,
                        local_rag=rag,
                        history=history,
                    )
                    keywords_used = search_data.get("keywords")
                    intent_detected = search_data.get("intent")
                    sources_found = search_data.get("chunks", [])
                    if not sources_found:
                        status.write("Nada relevante nas bases ao vivo; usando o Compêndio Clínico.")
                        sources_found = rag.search_relevant_excerpts(user_query, top_k=4)
                    status.update(
                        label=f"{len(search_data.get('articles', []))} artigos analisados · {len(sources_found)} trechos selecionados",
                        state="complete",
                    )
            else:
                mode_label = "Só meu acervo"
                with st.status("Pesquisando no seu acervo...", expanded=False) as status:
                    sources_found = rag.search_relevant_excerpts(user_query, top_k=6)
                    status.update(label=f"{len(sources_found)} trechos encontrados no acervo", state="complete")

            meta = {}
            placeholder = st.empty()
            with placeholder.container():
                answer = st.write_stream(stream_answer(
                    query=question_for_llm,
                    context_chunks=sources_found,
                    history=history,
                    api_key=active_key,
                    model_name=model_choice,
                    meta=meta,
                ))
            placeholder.empty()

            new_msg = {
                "role": "assistant",
                "content": answer if isinstance(answer, str) else "".join(map(str, answer)),
                "sources": sources_found,
                "keywords": keywords_used,
                "intent": intent_detected,
                "mode": mode_label,
                "model_used": meta.get("model_used"),
            }
            ui.render_answer(new_msg["content"], key=f"h{len(st.session_state.messages)}")
            ui.render_meta(meta_items(new_msg))
            ui.render_sources(sources_found)
            st.session_state.messages.append(new_msg)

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

        if st.button("📥 Salvar TODOS os Artigos Encontrados no Acervo Permanente", use_container_width=True):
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

                if st.button(f"📥 Salvar este Artigo no Acervo Permanente", key=f"btn_save_coletor_{art['id']}"):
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
    st.info("📘 **Compêndio Clínico Integrado Automaticamente:** O OdontoMind já vem com um Compêndio Clínico Padrão-Ouro de 10 páginas cobrindo **Cirurgia/Exodontia (Hupp/Peterson), Anestesiologia (Malamed), Farmacologia/Endocardite (Andrade/AHA/CFO), Endodontia (Cohen/Lopes & Siqueira), Periodontia (Lindhe), Dentística (Baratieri) e Patologia Oral (Neville)**. Você também pode adicionar novos capítulos e livros em PDF abaixo!")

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
