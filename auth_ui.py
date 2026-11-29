"""Tela de login e cadastro do OdontoMind (Supabase Auth)."""
import re
from typing import Any, Dict, Optional

import streamlit as st

import supabase_store
import ui

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COOKIE_NAME = "om_session"


def _queue_cookie(value: str, max_age: int) -> None:
    """Agenda a gravação do cookie; ela acontece na próxima vez que a tela é desenhada."""
    st.session_state._cookie_pending = (value, max_age)


def _flush_cookie() -> None:
    # O espaço existe mesmo sem cookie: se ele sumisse, o resto da página mudaria de posição, e as abas
    # antigas ficariam embaixo da pergunta até a resposta terminar
    slot = st.container()
    pending = st.session_state.pop("_cookie_pending", None)
    if not pending:
        return
    value, max_age = pending
    # Código aleatório (letras, números, - e _): não precisa de escape. Secure só em HTTPS.
    slot.html(
        "<script>document.cookie = '" + COOKIE_NAME + "=" + value + "; Max-Age=" + str(max_age)
        + "; Path=/; SameSite=Lax' + (location.protocol === 'https:' ? '; Secure' : '');</script>",
        unsafe_allow_javascript=True,
    )


def _friendly_error(err: Exception) -> str:
    msg = str(err).lower()
    if "invalid login" in msg or "invalid credentials" in msg:
        return "E-mail ou senha incorretos."
    if "email not confirmed" in msg:
        return "Confirme seu e-mail pelo link que enviamos antes de entrar."
    if "already registered" in msg or "already been registered" in msg:
        return "Este e-mail já tem conta. Use a aba Entrar."
    if "password" in msg and ("6" in msg or "short" in msg or "weak" in msg):
        return "A senha precisa ter pelo menos 6 caracteres."
    if "rate limit" in msg or "too many" in msg:
        return "Muitas tentativas. Aguarde alguns minutos e tente de novo."
    return f"Não foi possível concluir: {err}"


def _set_user(user: Dict[str, Any], remember: bool = False) -> None:
    profile = supabase_store.get_profile(user["id"])
    st.session_state.user = {
        "id": user["id"],
        "email": user["email"],
        "nome": profile.get("nome") or user["email"].split("@")[0],
        "is_admin": bool(profile.get("is_admin")),
    }
    st.session_state.messages = []
    st.session_state.conversation_id = None
    if remember:
        try:
            token = supabase_store.create_session(user["id"])
            st.session_state._session_token = token
            _queue_cookie(token, supabase_store.SESSION_DAYS * 86400)
        except Exception as e:
            print(f"Aviso: não foi possível criar a sessão persistente: {e}")


def _restore_from_cookie() -> None:
    """Na primeira execução de cada aba, entra automaticamente se o navegador tiver uma sessão válida."""
    if st.session_state.get("_cookie_checked"):
        return
    st.session_state._cookie_checked = True
    token = st.context.cookies.get(COOKIE_NAME)
    if not token:
        return
    try:
        user = supabase_store.resolve_session(token)
    except Exception as e:
        print(f"Aviso ao validar sessão salva: {e}")
        return
    if user:
        _set_user(user)
        st.session_state._session_token = token
    else:
        _queue_cookie("", 0)  # sessão expirada ou encerrada: apaga o cookie


def current_user() -> Optional[Dict[str, Any]]:
    return st.session_state.get("user")


def logout() -> None:
    token = st.session_state.pop("_session_token", None)
    try:
        supabase_store.delete_session(token)
    except Exception as e:
        print(f"Aviso ao encerrar sessão: {e}")
    _queue_cookie("", 0)
    for key in ("user", "conversation_id"):
        st.session_state.pop(key, None)
    # Em computador compartilhado, a próxima pessoa não pode herdar as chaves de API digitadas
    for key in [k for k in st.session_state if str(k).startswith("user_key_")]:
        del st.session_state[key]
    st.session_state.messages = []


def require_login() -> Dict[str, Any]:
    """Mostra a tela de acesso e interrompe o app até a pessoa entrar."""
    _flush_cookie()
    _restore_from_cookie()
    user = current_user()
    if user:
        # Recarrega a permissão de administrador a cada 60 s (muda no banco sem precisar sair e entrar)
        import time
        if time.time() - user.get("_checked", 0) > 60:
            try:
                user["is_admin"] = bool(supabase_store.get_profile(user["id"]).get("is_admin"))
            except Exception:
                pass
            user["_checked"] = time.time()
        return user

    ui.render_brand()
    st.markdown(
        '<div class="om-hero"><h2>Entre para consultar o OdontoMind.</h2>'
        "<p>Sua conta guarda o histórico das suas consultas. O acesso é gratuito.</p></div>",
        unsafe_allow_html=True,
    )
    tab_in, tab_up, tab_reset = st.tabs(["Entrar", "Criar conta", "Esqueci a senha"])

    with tab_in:
        with st.form("login_form"):
            email = st.text_input("E-mail", key="login_email")
            password = st.text_input("Senha", type="password", key="login_password")
            remember = st.checkbox("Manter conectado neste navegador (30 dias)", value=True, key="login_remember")
            if st.form_submit_button("Entrar", type="primary", use_container_width=True):
                try:
                    _set_user(supabase_store.sign_in(email.strip(), password), remember=remember)
                    st.rerun()
                except Exception as e:
                    st.error(_friendly_error(e))

    with tab_up:
        with st.form("signup_form"):
            nome = st.text_input("Nome", key="signup_nome")
            email = st.text_input("E-mail", key="signup_email")
            password = st.text_input("Senha (mínimo 6 caracteres)", type="password", key="signup_password")
            if st.form_submit_button("Criar conta", type="primary", use_container_width=True):
                if not _EMAIL_RE.match(email.strip()):
                    st.error("Digite um e-mail válido.")
                elif len(password) < 6:
                    st.error("A senha precisa ter pelo menos 6 caracteres.")
                else:
                    try:
                        res = supabase_store.sign_up(email.strip(), password, nome.strip())
                        if res["confirmed"]:
                            _set_user(res, remember=True)
                            st.rerun()
                        else:
                            st.success("Conta criada! Abra o e-mail que enviamos, confirme o cadastro e depois entre pela aba Entrar.")
                    except Exception as e:
                        st.error(_friendly_error(e))

    with tab_reset:
        with st.form("reset_form"):
            email = st.text_input("E-mail da conta", key="reset_email")
            if st.form_submit_button("Enviar link para redefinir a senha", use_container_width=True):
                try:
                    supabase_store.send_password_reset(email.strip())
                    st.success("Se o e-mail tiver conta, você receberá um link para criar uma nova senha.")
                except Exception as e:
                    st.error(_friendly_error(e))

    ui.render_disclaimer()
    st.stop()
