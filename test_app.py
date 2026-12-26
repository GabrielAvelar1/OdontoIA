"""Testa o app.py real com banco, busca e IA falsos (sem rede nem cota). Uso: python -m unittest"""
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from llm_service import PROVIDERS

APP = Path(__file__).with_name("app.py")
USER = {"id": "u1", "email": "teste@example.test", "nome": "Teste", "is_admin": False}


class AppTests(unittest.TestCase):
    def setUp(self):
        st.cache_resource.clear()
        self.saved = []
        self.search = MagicMock(return_value={
            "chunks": [{"text": "trecho", "source": "t.pdf", "page": "1"}], "keywords": None, "intent": None,
            "articles_found": 0, "seconds": 1.0, "cached": False,
        })
        self.stream = MagicMock(side_effect=lambda **kw: iter(["resposta"]))
        self.reserve = MagicMock(return_value="ok")
        self.store = MagicMock()
        self.popover = MagicMock(wraps=st.popover)
        rag = MagicMock()
        rag.get_stats.return_value = {"total_chunks": 0, "total_files": 0, "total_articles": 0, "files": []}
        rag.get_indexed_articles.return_value = []
        fakes = {
            "supabase_store.is_enabled": lambda: True,
            "supabase_store.admin": MagicMock(side_effect=AssertionError("acesso ao banco real")),
            "supabase_store.check_connection": lambda: None,
            "supabase_store.resolve_session": lambda token: None,
            "supabase_store.get_profile": lambda user_id: USER,
            "supabase_store.delete_session": lambda token: None,
            "supabase_store.usage_today": lambda *args: 0,
            "supabase_store.reserve_usage": self.reserve,
            "supabase_store.list_conversations": lambda user_id: [],
            "supabase_store.create_conversation": lambda user_id, title: "c1",
            "supabase_store.add_message": lambda user_id, conv_id, msg: self.saved.append(msg),
            "rag_engine.OdontoRAG": lambda: rag,
            "reference_library.ensure_reference_library": lambda *args: 0,
            "pipeline.search": self.search,
            "pipeline.get_cached_answer": lambda *args: None,
            "pipeline.store_answer": self.store,
            "llm_service.stream_answer": self.stream,
            "streamlit.popover": self.popover,
        }
        for target, fake in fakes.items():
            patcher = patch(target, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.app = AppTest.from_file(APP, default_timeout=60)
        self.app.session_state["user"] = dict(USER)
        self.app.run()
        self.assertFalse(self.app.exception)

    def type_key(self, provider):
        self.app.selectbox(key="ai_provider").set_value(provider).run()
        self.app.text_input(key=f"user_key_{provider}").set_value(f"chave-{provider}").run()

    def test_so_a_chave_do_gemini_vai_para_a_busca(self):
        for provider, search_key in (("claude", None), ("openai", None), ("gemini", "chave-gemini")):
            self.type_key(provider)
            self.app.chat_input[0].set_value("pergunta").run()
            self.assertEqual(self.search.call_args.args[4], search_key)
            self.assertEqual(self.stream.call_args.kwargs["api_key"], f"chave-{provider}")

    def test_cada_ia_tem_modelos_e_link_da_propria_chave(self):
        for provider, info in PROVIDERS.items():
            self.app.selectbox(key="ai_provider").set_value(provider).run()
            self.assertFalse(self.app.exception)
            self.assertIn(self.app.selectbox(key=f"model_{provider}").value, info["models"])
            self.assertEqual([link.proto.url for link in self.app.get("link_button")], [info["key_url"]])

    def test_sem_usos_gratuitos_avisa_e_nao_mostra_resposta(self):
        self.search.side_effect = lambda *args, **kw: args[-1].allow()
        self.reserve.return_value = "usuario"
        self.app.chat_input[0].set_value("pergunta").run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.saved[1]["content"].startswith("⚠️ Você atingiu o limite"))
        self.stream.assert_not_called()

    def test_limite_atingido_so_na_hora_da_resposta_tambem_avisa(self):
        # Busca em cache: a primeira chamada à IA é a da resposta
        def stream(**kw):
            kw["quota"].allow()
            yield "não deveria aparecer"

        self.stream.side_effect = stream
        self.reserve.return_value = "geral"
        self.app.chat_input[0].set_value("pergunta").run()
        self.assertTrue(self.saved[1]["content"].startswith("⚠️ A chave gratuita do site"))

    def test_resposta_do_modelo_reserva_tem_aviso_e_nao_vai_para_o_cache(self):
        def stream(weaker):
            def run(**kw):
                kw["meta"].update(model_used="modelo", weaker_model=weaker)
                yield "resposta"
            return run

        self.stream.side_effect = stream(False)
        self.app.chat_input[0].set_value("pergunta").run()
        self.assertFalse(self.app.warning)
        self.store.assert_called_once()

        self.store.reset_mock()
        self.stream.side_effect = stream(True)
        self.app.chat_input[0].set_value("outra").run()
        self.assertFalse(self.app.exception)
        self.assertIn("Flash-Lite", self.app.warning[0].value)
        self.assertTrue(self.saved[-1]["weaker_model"])
        self.store.assert_not_called()

    def test_busca_parcial_tem_aviso_que_fica_salvo_com_a_resposta(self):
        def notices():
            return [c.value for c in self.app.caption if "Busca parcial" in c.value]

        self.app.chat_input[0].set_value("pergunta").run()
        self.assertEqual(notices(), [])
        self.search.return_value = {**self.search.return_value, "problems": ["Europe PMC", "planejador"]}
        self.app.chat_input[0].set_value("outra").run()
        self.assertFalse(self.app.exception)
        self.assertEqual(len(notices()), 1)
        self.assertIn("Europe PMC, planejador", notices()[0])
        self.assertEqual(self.saved[-1]["search_problems"], ["Europe PMC", "planejador"])

    def test_salvar_o_cookie_nao_muda_as_abas_de_lugar(self):
        # Se a posição muda, as abas antigas aparecem embaixo da pergunta até a resposta terminar
        def tabs_position():
            self.app.run()
            return next(i for i, block in self.app.main.children.items() if block.type == "tab_container")

        self.app.session_state["_cookie_pending"] = ("codigo", 10)
        after_login = tabs_position()
        self.assertNotIn("_cookie_pending", self.app.session_state)
        self.assertEqual(after_login, tabs_position())

    def test_sair_apaga_as_chaves(self):
        self.type_key("gemini")
        self.type_key("claude")
        next(b for b in self.app.button if b.label == "Sair").click().run()
        self.app.session_state["user"] = dict(USER)
        self.app.run()
        for provider in ("claude", "gemini"):
            self.app.selectbox(key="ai_provider").set_value(provider).run()
            self.assertFalse(self.app.text_input(key=f"user_key_{provider}").value)

    def test_falha_libera_controles_e_salva_pergunta_com_resposta(self):
        during = {}

        def fail(*args, **kw):
            during["saved"] = list(self.saved)
            during["locked"] = [call.kwargs["disabled"] for call in self.popover.call_args_list[-3:]]
            raise RuntimeError("falha simulada")

        self.search.side_effect = fail
        with self.assertLogs(level="ERROR"):
            self.app.chat_input[0].set_value("pergunta").run()

        self.assertEqual(during, {"saved": [], "locked": [True, True, True]})
        self.assertFalse(self.app.exception)
        self.assertEqual([m["role"] for m in self.saved], ["user", "assistant"])
        self.assertTrue(self.saved[1]["content"].startswith("❌"))
        self.assertEqual([call.kwargs["disabled"] for call in self.popover.call_args_list[-3:]], [False] * 3)


if __name__ == "__main__":
    unittest.main()
