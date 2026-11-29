"""Testa as regras de certeza, retratação, cota e chaves (sem rede). Uso: python -m unittest"""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

import numpy as np
import openai

import llm_service
import pipeline
import usage_tracker
from academic_search_service import AcademicSearchService
from evidence import is_retracted
from rag_engine import OdontoRAG
from ui import compute_basis, limit_confidence
from usage_tracker import Quota, QuotaExceeded

USER = {"id": "u1", "is_admin": False}
ARTICLE = {"doc_type": "article", "text": "trecho"}


class CertezaTests(unittest.TestCase):
    def level(self, declared, answer, missing=0):
        return limit_confidence(declared, "motivo", compute_basis(answer, [ARTICLE]), {"missing": missing})["level"]

    def test_teto_da_certeza(self):
        general = "Frase (conhecimento consolidado — não localizado nas fontes recuperadas)."
        self.assertEqual(self.level("Alta", "Sem citação."), "Baixa")
        self.assertEqual(self.level("Alta", "Fonte que não existe [F9]."), "Baixa")
        self.assertEqual(self.level("", "Sem citação."), "Baixa")
        self.assertEqual(self.level("Alta", f"Dado [F1]. {general}"), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1].", missing=1), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1] e [F9]."), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1]."), "Alta")

    def test_o_app_nunca_aumenta_a_certeza(self):
        self.assertEqual(self.level("Baixa", "Dado [F1].", missing=1), "Baixa")
        self.assertEqual(self.level("", "Dado [F1].", missing=1), "")


class RetratadosTests(unittest.TestCase):
    def test_reconhece_retratados_sem_confundir_termos_da_odontologia(self):
        for art in (
            {"pubtypes": ["Journal Article", "Retracted Publication"]},
            {"pubtypes": ["Retraction Notice"]},
            {"is_retracted": True},
            {"title": "RETRACTED: Full-arch implants"},
            {"title": "[Retracted] Full-arch implants"},
            {"title": "Retraction notice: Full-arch implants"},
        ):
            self.assertTrue(is_retracted(art), art)
        for title in ("Retraction of canines with miniscrews", "Gingival retraction: cord versus paste",
                      "Retraction cords in prosthodontics", "Retraction techniques: a review"):
            self.assertFalse(is_retracted({"title": title, "pubtypes": ["Journal Article"]}), title)

    def test_retratado_em_uma_base_sai_das_outras(self):
        service = AcademicSearchService()
        bad = {"title": "Ruim", "pmid": "1", "doi": "10.1/RUIM", "pubtypes": ["Retracted Publication"]}
        copy = {"title": "Ruim, cópia", "pmid": "", "doi": "https://doi.org/10.1/ruim"}
        good = {"title": "Bom", "pmid": "2", "doi": "10.1/bom"}
        plan = {"en_broad": "x", "pt_clean": "x", "intent": "evidence"}
        with patch.object(service, "search_pubmed", return_value=[bad]), \
                patch.object(service, "search_europe_pmc", return_value=[good]), \
                patch.object(service, "search_scielo_brasil", return_value=[copy]), \
                patch("urllib.request.urlopen", side_effect=OSError("sem rede")):
            self.assertEqual([a["title"] for a in service.search_all_sources("x", plan=plan)], ["Bom"])

    def test_retratado_do_acervo_sai_da_busca_e_falha_de_rede_nao_o_devolve(self):
        rag = OdontoRAG.__new__(OdontoRAG)
        metas = [{"doc_type": "article", "pmid": "1", "doi": ""}, {"doc_type": "article", "pmid": "2", "doi": ""}]
        rag.collection = MagicMock(**{"count.return_value": 2})
        rag.embedding_fn = lambda texts: [[1.0, 0.0]]
        rag._load_corpus = lambda: {"docs": ["ruim", "bom"], "metas": metas, "norm": ["ruim", "bom"],
                                    "emb": np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)}
        rag.retracted = set()
        self.assertEqual(rag.search_relevant_excerpts("pergunta", top_k=1)[0]["text"], "ruim")
        rag.refresh_retracted(MagicMock(**{"find_retracted.return_value": {"1"}}))
        rag.refresh_retracted(MagicMock(**{"find_retracted.return_value": set()}))
        self.assertEqual([c["text"] for c in rag.search_relevant_excerpts("pergunta", top_k=1)], ["bom"])


class CotaTests(unittest.TestCase):
    def setUp(self):
        self.reserve = MagicMock(return_value="ok")
        for target, fake in {
            "supabase_store.is_enabled": lambda: True,
            "supabase_store.setting": lambda name: {"LIMITE_DIARIO_USUARIO": "3"}.get(name, "inválido"),
            "supabase_store.reserve_usage": self.reserve,
        }.items():
            patcher = patch(target, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_cada_pergunta_gasta_um_uso_com_os_limites_certos(self):
        quota = Quota(USER, required=True)
        self.assertTrue(quota.allow() and quota.allow())
        self.reserve.assert_called_once_with("u1", 3, usage_tracker.DEFAULT_GLOBAL_LIMIT)
        Quota({"id": "adm", "is_admin": True}).allow()
        self.reserve.assert_called_with("adm", None, None)

    def test_limite_ou_falha_no_banco_bloqueia_a_chave_padrao(self):
        for result in ({"return_value": "usuario"}, {"return_value": "geral"}, {"side_effect": OSError("banco")}):
            self.reserve.configure_mock(**result)
            self.assertFalse(Quota(USER).allow())
            with self.assertRaises(QuotaExceeded):
                Quota(USER, required=True).allow()

    def test_sem_cota_o_planejador_nao_chama_a_ia(self):
        self.reserve.return_value = "geral"
        with patch("os.getenv", return_value="chave-do-sistema"), patch("google.genai.Client") as client:
            AcademicSearchService().build_search_plan("dose de lidocaína", quota=Quota(USER))
            client.assert_not_called()
            # Com a chave da própria pessoa, não gasta nem consulta os usos do site
            self.reserve.reset_mock()
            AcademicSearchService().build_search_plan("dose", api_key="chave-da-pessoa", quota=Quota(USER))
            client.assert_called_once_with(api_key="chave-da-pessoa")
            self.reserve.assert_not_called()

    def test_sem_cota_a_resposta_nao_chama_o_gemini(self):
        self.reserve.return_value = "usuario"
        with patch("llm_service.resolve_api_key", return_value="chave"), patch("llm_service._stream_gemini") as gemini:
            with self.assertRaises(QuotaExceeded):
                list(llm_service.stream_answer("p", [ARTICLE], quota=Quota(USER, required=True)))
            gemini.assert_not_called()

    def test_busca_sem_planejador_nao_vai_para_o_cache(self):
        self.reserve.return_value = "geral"
        academic = MagicMock()
        academic.live_multi_search_and_prepare_context.side_effect = \
            lambda **kw: {"chunks": [ARTICLE]} if kw["quota"].allow() or True else None
        for _ in range(2):
            found = pipeline.search("pergunta sem cota", "live", "all", None, None, None, academic, Quota(USER))
            self.assertFalse(found["cached"])


class OutrasIAsTests(unittest.TestCase):
    PROVIDERS = [p for p, info in llm_service.PROVIDERS.items() if "base_url" in info]

    def ask(self, provider, stream=None, error=None):
        meta = {}
        with patch("openai.OpenAI") as client:
            client.return_value.chat.completions.create.configure_mock(return_value=stream, side_effect=error)
            text = "".join(llm_service.stream_answer(
                "p", [ARTICLE], api_key="chave-secreta", meta=meta, provider=provider))
        return text, meta, client

    def test_cada_chave_vai_so_para_o_site_oficial_da_ia(self):
        hosts = {"openai": "api.openai.com", "xai": "api.x.ai", "deepseek": "api.deepseek.com",
                 "mistral": "api.mistral.ai", "openrouter": "openrouter.ai"}
        self.assertEqual(set(self.PROVIDERS), set(hosts))
        for provider, host in hosts.items():
            chunk = NS(model="m", choices=[NS(finish_reason="stop", delta=NS(content="oi"))])
            text, meta, client = self.ask(provider, stream=[chunk])
            self.assertEqual((text, meta.get("error")), ("oi", None))
            self.assertEqual(client.call_args.kwargs["api_key"], "chave-secreta")
            self.assertEqual(urlsplit(client.call_args.kwargs["base_url"]).hostname, host)

    def test_links_das_chaves_sao_https(self):
        for info in llm_service.PROVIDERS.values():
            self.assertTrue(info["key_url"].startswith("https://"))
            self.assertTrue(info["models"])

    def test_erro_nao_mostra_a_chave(self):
        for cls, status in ((openai.AuthenticationError, 401), (openai.RateLimitError, 429),
                            (openai.NotFoundError, 404), (openai.APIStatusError, 402), (openai.BadRequestError, 400)):
            response = MagicMock(status_code=status)
            text, meta, _ = self.ask("openai", error=cls("Incorrect key: chave-secreta", response=response, body=None))
            self.assertTrue(text.startswith("❌"), text)
            self.assertNotIn("chave-secreta", text)
            self.assertTrue(meta["error"])

    def test_chave_invalida_da_xai_vem_como_erro_400(self):
        error = openai.BadRequestError("Error code: 400", response=MagicMock(status_code=400),
                                       body="Incorrect API key provided.")
        self.assertIn("Chave inválida", self.ask("xai", error=error)[0])

    def test_resposta_cortada_ou_vazia_e_sinalizada(self):
        cut = NS(model="m", choices=[NS(finish_reason="length", delta=NS(content="parte"))])
        text, meta, _ = self.ask("openai", stream=[cut])
        self.assertIn("cortada", text)
        self.assertEqual(meta["error"], "length")
        self.assertEqual(self.ask("openai", stream=[])[1]["error"], "empty")


if __name__ == "__main__":
    unittest.main()
