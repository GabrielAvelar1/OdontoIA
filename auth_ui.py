"""Tela de login e cadastro do OdontoMind (Supabase Auth)."""
import re
from typing import Any, Dict, Optional

import streamlit as st

import supabase_store
import ui

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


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


def _set_user(user: Dict[str, Any]) -> None:
    profile = supabase_store.get_profile(user["id"])
    st.session_state.user = {
        "id": user["id"],
        "email": user["email"],
        "nome": profile.get("nome") or user["email"].split("@")[0],
        "is_admin": bool(profile.get("is_admin")),
    }
    st.session_state.messages = []
    st.session_state.conversation_id = None


def current_user() -> Optional[Dict[str, Any]]:
    return st.session_state.get("user")


def logout() -> None:
    for key in ("user", "conversation_id"):
        st.session_state.pop(key, None)
    st.session_state.messages = []


def require_login() -> Dict[str, Any]:
    """Mostra a tela de acesso e interrompe o app até a pessoa entrar."""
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
            if st.form_submit_button("Entrar", type="primary", use_container_width=True):
                try:
                    _set_user(supabase_store.sign_in(email.strip(), password))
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
                            _set_user(res)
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
