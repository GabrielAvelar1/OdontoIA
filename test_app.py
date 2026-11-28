"""Testa o app.py real com banco, busca e IA falsos (sem rede nem cota). Uso: python -m unittest"""
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import streamlit as st
from streamlit.testing.v1 import AppTest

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
            "supabase_store.usage_today": lambda: 0,
            "supabase_store.list_conversations": lambda user_id: [],
            "supabase_store.create_conversation": lambda user_id, title: "c1",
            "supabase_store.add_message": lambda user_id, conv_id, msg: self.saved.append(msg),
            "rag_engine.OdontoRAG": lambda: rag,
            "reference_library.ensure_reference_library": lambda *args: 0,
            "pipeline.search": self.search,
            "pipeline.get_cached_answer": lambda *args: None,
            "pipeline.store_answer": lambda *args: None,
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
        self.app.radio(key="ai_provider").set_value(provider).run()
        self.app.text_input(key=f"user_key_{provider}").set_value(f"chave-{provider}").run()

    def test_so_a_chave_do_gemini_vai_para_a_busca(self):
        for provider, search_key in (("claude", None), ("gemini", "chave-gemini")):
            self.type_key(provider)
            self.app.chat_input[0].set_value("pergunta").run()
            self.assertEqual(self.search.call_args.args[4], search_key)
            self.assertEqual(self.stream.call_args.kwargs["api_key"], f"chave-{provider}")

    def test_sair_apaga_as_chaves(self):
        self.type_key("gemini")
        self.type_key("claude")
        next(b for b in self.app.button if b.label == "Sair").click().run()
        self.app.session_state["user"] = dict(USER)
        self.app.run()
        for provider in ("claude", "gemini"):
            self.app.radio(key="ai_provider").set_value(provider).run()
            self.assertFalse(self.app.text_input(key=f"user_key_{provider}").value)

    def test_falha_libera_controles_e_salva_pergunta_com_resposta(self):
        during = {}

        def fail(*args):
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
