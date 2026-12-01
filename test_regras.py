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
from academic_search_service import PLANNER_TIMEOUT_SECONDS, AcademicSearchService
from citation_check import check_quotes
from evidence import is_retracted
from rag_engine import OdontoRAG
from ui import compute_basis, limit_confidence, verdict_notes
from usage_tracker import Quota, QuotaExceeded

USER = {"id": "u1", "is_admin": False}
ARTICLE = {"doc_type": "article", "text": "trecho", "evidence_rank": 1}  # revisão sistemática: não limita a certeza


GENERAL = "*(conhecimento consolidado — não localizado nas fontes recuperadas)*"


class CertezaTests(unittest.TestCase):
    def level(self, declared, direct, rest="", **checks):
        answer = f"### ✅ Resposta direta\n{direct}\n\n### 📖 Explicação completa\n{rest}\n"
        basis = compute_basis(answer, [ARTICLE])
        return limit_confidence(declared, "motivo", basis, {"missing": 0, "altered": 0, **checks})["level"]

    def test_teto_da_certeza(self):
        self.assertEqual(self.level("Alta", "Sem citação."), "Baixa")
        self.assertEqual(self.level("Alta", "Fonte que não existe [F9]."), "Baixa")
        self.assertEqual(self.level("", "Sem citação."), "Baixa")
        self.assertEqual(self.level("Alta", f"Definição {GENERAL}.", "Detalhe [F1]."), "Baixa")
        self.assertEqual(self.level("Alta", f"Dado [F1]. Outro dado {GENERAL}."), "Moderada")
        self.assertEqual(self.level("Alta", "Sem citação aqui.", "Só aqui [F1]."), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1].", missing=1), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1].", altered=1), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1] e [F9]."), "Moderada")
        self.assertEqual(self.level("Alta", "Dado [F1]."), "Alta")

    def test_detalhe_sem_fonte_na_explicacao_nao_baixa_a_certeza(self):
        self.assertEqual(self.level("Alta", "Sim [F1].", f"Isolar o campo por 30 segundos {GENERAL}."), "Alta")

    def test_o_app_nunca_aumenta_a_certeza(self):
        self.assertEqual(self.level("Baixa", "Dado [F1].", missing=1), "Baixa")
        self.assertEqual(self.level("", "Dado [F1].", missing=1), "")

    def test_resposta_sem_secoes_e_avaliada_inteira(self):
        basis = compute_basis(f"Dado [F1]. Outro {GENERAL}.", [ARTICLE])
        self.assertEqual((basis["unsourced_direct"], basis["unsourced_rest"]), (1, 0))

    def test_dose_sem_fonte_limita_a_certeza_em_qualquer_lugar(self):
        for text in (
            f"Usar **4 mg** via oral {GENERAL}.",
            f"Usar **4** mg via oral {GENERAL}.",
            f"Usar 4 mg via oral. {GENERAL}",
            f"Usar 4 mg via oral [F1] {GENERAL}.",        # com fonte e sem fonte ao mesmo tempo
            f"Usar 4 mg via oral {GENERAL} [F1].",
            f"{GENERAL} Usar 4 mg via oral.",
            f"**Dose:** {GENERAL} 4 mg via oral.",
            f"**Esquema {GENERAL}:**\n- Amoxicilina 500 mg\n- Repouso",
            f"**Esquema:** {GENERAL}\n- Amoxicilina 500 mg",
            "Pelo conhecimento consolidado, usar 4 mg.",
            f"Com força leve na sondagem, usar 2 g de amoxicilina {GENERAL}.",
            f"Se a pressão estiver controlada, usar 4 mg {GENERAL}.",
            f"Sondar com força de 25 g. Usar 2 g por via oral {GENERAL}.",
            f"Tomar 2 gramas de amoxicilina {GENERAL}.",
            f"Tomar dois comprimidos {GENERAL}.",
            f"Tomar de 8/8h {GENERAL}.",
            f"Manter a cada 12 horas {GENERAL}.",
            f"Manter por 7 dias {GENERAL}.",
        ):
            self.assertEqual(self.level("Alta", "Sim [F1].", text), "Moderada", text)

    def test_dose_com_fonte_nao_e_confundida_com_detalhe_sem_fonte(self):
        for text in (f"Usar 4 mg [F1]. Cuidado com alergia {GENERAL}.",
                     f"Cuidado com alergia {GENERAL}. Usar 4 mg [F1].",
                     f"Força clínica de 0,2 N (20 a 25 gramas) {GENERAL}.",
                     f"Sondar com pressão de 20 a 25 g {GENERAL}.",
                     f"Sondar com 0,25 N (cerca de 25 g) {GENERAL}.",
                     f"Sondar com força de 0.25 N ou 25 gramas {GENERAL}.",
                     f"Bolsa de 4 mm {GENERAL}.", f"Ácido a 37% por 15 a 30 segundos {GENERAL}."):
            self.assertEqual(self.level("Alta", "Sim [F1].", text), "Alta", text)

    def test_avisos_separados(self):
        answer = f"### ✅ Resposta direta\nSim [F1].\n\n### 📖 Explicação\nUsar 4 mg {GENERAL}.\nIsolar {GENERAL}."
        notes = verdict_notes("Baixa", compute_basis(answer, [ARTICLE]))
        self.assertIn("dose", notes[0])
        self.assertIn("2 trechos", notes[1])
        self.assertIn("não significa que a resposta esteja errada", notes[2])
        self.assertEqual(verdict_notes("Alta", compute_basis("### ✅ Resposta direta\nSim [F1].", [ARTICLE])), [])


class CitacoesTests(unittest.TestCase):
    SOURCE = ("Regarding clinical outcomes, although the BD group exhibited a trend toward enhanced dentin bridge "
              "formation, both capping agents yielded an excellent 100% clinical success rate. Throughout the "
              "observation period all teeth were vital.")

    def status(self, quote, source=None, fn=1, extra=()):
        answer = f'### 📝 Comprovação textual\n- *"{quote}"* — **[F{fn}] Autor**\n'
        return check_quotes(answer, [{"text": source or self.SOURCE}, *({"text": t} for t in extra)])[0]["status"]

    def test_diferenca_que_nao_muda_o_sentido_e_parecida(self):
        base = "the BD group exhibits a trend toward enhanced dentin bridge formation"
        self.assertEqual(self.status(base + ", both capping agents yielded an excellent 100% clinical success rate."), "parecido")
        self.assertEqual(self.status(base), "parecido")  # o tamanho da citação não pode mudar o resultado
        self.assertEqual(self.status("exhibits a trend toward enhanced dentin bridge formation"), "parecido")
        self.assertEqual(self.status("the treatment of deep caries in adults", "the treat- ment of deep caries in adults"), "parecido")

    def test_copia_exata_ignora_so_pontuacao(self):
        self.assertEqual(self.status("Both capping agents yielded an excellent 100% clinical success rate"), "exato")
        self.assertEqual(self.status("A dose máxima é de 4.4 mg/kg em adultos", "a dose maxima é de 4,4 mg/kg em adultos"), "exato")
        self.assertEqual(self.status("risk was lower in the group (p < 0.05)", "Risk was lower in the group (p &lt; 0.05)"), "exato")

    def test_titulo_grudado_na_frase_da_fonte_nao_atrapalha(self):
        self.assertEqual(self.status("A periodontitis case is defined by the loss of support",
                                     "more than 30% bleeding sitesA periodontitis case is defined by the loss of support."), "exato")

    def test_mudanca_de_sentido_e_recusada(self):
        for source, quote in (
            ("patients should receive 500 mg of amoxicillin before the surgery", "patients should receive 50 mg of amoxicillin before the surgery"),
            ("patients should receive 500 mg of amoxicillin before the surgery", "patients should receive 500 g of amoxicillin before the surgery"),
            ("adults received exactly 10 µg of the drug before the surgery", "adults received exactly 10 g of the drug before the surgery"),
            ("the maximum dose of lidocaine is 4.4 mg/kg in healthy adults", "the maximum dose of lidocaine is 44 mg/kg in healthy adults"),
            ("the maximum dose is 4.4 mg/kg of lidocaine in healthy adults", "4 mg/kg of lidocaine in healthy adults"),
            ("antibiotics are not recommended before the extraction of teeth", "antibiotics are recommended before the extraction of teeth"),
            ("antibiotics are recommended before the extraction of teeth", "antibiotics are not recommended before the extraction of teeth"),
            ("o antibiótico não é recomendado antes da exodontia simples", "o antibiótico é recomendado antes da exodontia simples"),
            ("the treatment increased the risk of bleeding after the surgery", "the treatment decreased the risk of bleeding after the surgery"),
            ("the drug is contraindicated in patients with severe liver disease", "the drug is indicated in patients with severe liver disease"),
            ("patients received prednisone every day before the oral surgery", "patients received prednisolone every day before the oral surgery"),
            ("the difference between both groups was significant (p > 0.05)", "the difference between both groups was significant (p < 0.05)"),
            ("the mean difference between both groups was -1.2 mm in adults", "the mean difference between both groups was 1.2 mm in adults"),
        ):
            self.assertIn(self.status(quote, source), ("alterado", "ausente"), quote)

    def test_status_alterado_ausente_e_outra_fonte(self):
        changed = "both capping agents yielded an excellent 10% clinical success rate"
        self.assertEqual(self.status(changed), "alterado")
        self.assertEqual(self.status("uma frase inventada que não aparece em nenhuma fonte"), "ausente")
        right = "both capping agents yielded an excellent 10% clinical success rate in this other study"
        self.assertEqual(self.status(changed, extra=[right]), "outra")

    def test_pedaco_curto_com_numero_tambem_e_conferido(self):
        source = "amoxicillin was given to adult patients before surgery at 500 mg daily"
        self.assertEqual(self.status("amoxicillin was given to adult patients ... 500 mg", source), "exato")
        self.assertNotIn(self.status("amoxicillin was given to adult patients ... 900 mg", source), ("exato", "parecido"))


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
            client.assert_called_once()
            self.assertEqual(client.call_args.kwargs["api_key"], "chave-da-pessoa")
            self.assertEqual(client.call_args.kwargs["http_options"].timeout, PLANNER_TIMEOUT_SECONDS * 1000)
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
