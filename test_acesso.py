"""Testa os artigos pagos: busca, acesso, links e o que aparece na tela (sem rede). Uso: python -m unittest"""
import io
import json
import unittest
import urllib.parse
from unittest.mock import MagicMock, patch

import ui
from academic_search_service import RETRACTION_CHECK, AcademicSearchService, _merge_duplicates, _share_access
from evidence import access_info, is_abstract
from llm_service import build_context_text
from rag_engine import OdontoRAG

LONG = " ".join(f"palavra{i}" for i in range(200))


def article(**extra):
    return {"doc_type": "article", "title": "Título", "text": LONG, "page": "Resumo Clínico / Abstract",
            "pmid": "1", "doi": "10.1/X", "url": "https://pubmed.ncbi.nlm.nih.gov/1/", **extra}


class BuscaTests(unittest.TestCase):
    def answer(self, reply, call):
        """Responde às consultas com `reply(parâmetros)` e devolve o resultado e os parâmetros enviados."""
        sent = []

        def urlopen(req, timeout):
            params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(req.full_url).query))
            sent.append(params)
            return io.BytesIO(json.dumps(reply(params)).encode())

        with patch("academic_search_service._urlopen", side_effect=urlopen):
            return call(), sent

    def test_pubmed_junta_os_mais_relevantes_com_os_gratuitos_sem_repetir(self):
        service = AcademicSearchService()
        for intent in ("evidence", "procedural"):
            def reply(params):
                free = "free full text[sb]" in params["term"]
                return {"esearchresult": {"idlist": ["2", "3"] if free else ["1", "2"]}}

            with patch.object(service, "_pubmed_articles", side_effect=lambda ids, problems: ids):
                ids, sent = self.answer(reply, lambda: service.search_pubmed("tema", 2, intent=intent))
            self.assertEqual(ids, ["1", "2", "3"])
            self.assertIn("hasabstract[text]", sent[0]["term"])
            self.assertNotIn("free full text", sent[0]["term"])
            self.assertTrue(all("NOT (retracted publication[pt]" in p["term"] for p in sent))

    def test_openalex_aceita_artigo_pago_e_guarda_o_acesso(self):
        work = {"id": "W1", "display_name": "Pago", "abstract_inverted_index": {"Texto": [0]},
                "open_access": {"is_oa": False, "oa_url": None}}
        found, sent = self.answer(lambda p: {"results": [work]},
                                  lambda: AcademicSearchService().search_scielo_brasil("tema", max_results=1))
        self.assertNotIn("is_oa", sent[0]["filter"])
        self.assertIn("is_retracted:false", sent[0]["filter"])
        self.assertEqual(access_info(found[0])["access"], "paid")

    def check(self, works, arts, count=None):
        def reply(params):
            if "term" in params:
                return {"esearchresult": {"idlist": []}}
            return {"results": works, "meta": {"count": len(works) if count is None else count}}

        problems = set()
        found, sent = self.answer(reply, lambda: AcademicSearchService().find_retracted(arts, problems))
        return found, problems, [p for p in sent if "filter" in p]

    def test_uma_consulta_mostra_retratados_e_acesso(self):
        arts = [{"doi": "10.1/PAGO"}, {"doi": "10.1/livre"}, {"doi": "10.1/ruim", "pmid": "9"}, {"doi": "10.1/outro"}]
        works = [
            {"doi": "https://doi.org/10.1/pago", "open_access": {"is_oa": False, "oa_url": None}},
            {"doi": "https://doi.org/10.1/livre", "open_access": {"is_oa": True, "oa_url": "https://livre.test/a"}},
            {"doi": "https://doi.org/10.1/livre", "open_access": {"is_oa": False}},  # outro registro do mesmo artigo
            {"doi": "https://doi.org/10.1/ruim", "is_retracted": True, "open_access": {"is_oa": True}},
        ]
        found, problems, sent = self.check(works, arts)
        self.assertEqual((found, problems, len(sent)), ({"10.1/ruim", "9"}, set(), 1))
        self.assertEqual([access_info(a)["access"] for a in arts], ["paid", "free", "free", "unknown"])
        self.assertEqual(access_info(arts[1])["free_url"], "https://livre.test/a")

    def test_lista_incompleta_conta_como_falha_na_conferencia(self):
        self.assertEqual(self.check([], [{"doi": "10.1/x"}], count=0)[1], set())
        self.assertEqual(self.check([], [{"doi": "10.1/x"}], count=3)[1], {RETRACTION_CHECK})


class AcessoTests(unittest.TestCase):
    def test_sem_informacao_nao_diz_que_e_pago(self):
        self.assertEqual(access_info({})["access"], "unknown")
        self.assertEqual(access_info({"has_full_text": False})["access"], "unknown")
        self.assertEqual(access_info({"is_oa": False})["access"], "paid")
        pmc = access_info({"is_oa": False, "has_full_text": True, "pmcid": "PMC12"})
        self.assertEqual(pmc, {"access": "free", "free_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC12/"})

    def test_copia_gratuita_vale_para_o_artigo_todo(self):
        paid, free = {"doi": "10.1/x", "is_oa": False}, {"doi": "10.1/X", "is_oa": True, "oa_url": "https://livre.test"}
        for copies in ([paid, free], [free, paid]):
            self.assertEqual(access_info(_merge_duplicates(copies)[0])["access"], "free")
        library, live = article(), article(access="free", free_url="https://livre.test")
        other = article(pmid="2", doi="", access="paid", free_url="")
        shared = _share_access([library, live, other])
        self.assertEqual([c["access"] for c in shared], ["free", "free", "paid"])
        self.assertEqual(shared[0]["free_url"], "https://livre.test")
        self.assertNotIn("access", _share_access([{"text": "manual"}])[0])

    def test_acervo_guarda_o_acesso_mesmo_se_a_proxima_consulta_falhar(self):
        rag = OdontoRAG.__new__(OdontoRAG)
        rag.retracted = set()
        meta = {"doc_type": "article", "pmid": "1", "doi": "10.1/X"}
        rag.collection = MagicMock(**{"count.return_value": 1, "get.return_value": {
            "documents": ["texto"], "metadatas": [meta], "embeddings": [[1.0, 0.0]]}})
        rag.embedding_fn = lambda texts: [[1.0, 0.0]]

        def check(arts):
            arts[0]["is_oa"] = False
            return set()

        rag.refresh_retracted(MagicMock(find_retracted=check))
        rag.refresh_retracted(MagicMock(**{"find_retracted.return_value": set()}))
        self.assertEqual(rag.search_relevant_excerpts("tema")[0]["access"], "paid")
        self.assertNotIn("is_oa", meta)
        self.assertEqual(OdontoRAG.access, {})  # não vaza para outros acervos


class TelaTests(unittest.TestCase):
    def card(self, src, sources=None):
        return ui._source_card(1, src, sources)

    def test_so_o_comeco_do_resumo_aparece_se_nao_houver_versao_gratis(self):
        for access in ("paid", "unknown", None):
            card = self.card(article(access=access))
            self.assertIn("palavra39…", card)
            self.assertNotIn("palavra40", card)
            self.assertIn("leia o artigo completo", card)
        self.assertIn("palavra199", self.card(article(access="free")))
        self.assertIn("palavra199", self.card(article(access="paid", page="Results")))

    def test_mostra_o_que_a_ia_leu_do_artigo_todo(self):
        abstract, body = article(access="free"), article(access="free", page="4. Discussion", doi="")
        other = article(pmid="2", doi="10.1/outro", page="Results")
        self.assertIn("A IA leu só o resumo", self.card(abstract, [abstract, other]))
        for src in (abstract, body):
            self.assertIn("A IA leu o resumo e trechos do texto completo", self.card(src, [abstract, body, other]))
        self.assertIn("A IA leu trechos do texto completo", self.card(other, [abstract, other]))

    def test_links_do_artigo_e_da_versao_gratis(self):
        card = self.card(article(access="free", free_url="https://livre.test/a?b=1&c=2"))
        self.assertIn('href="https://doi.org/10.1/x"', card)
        self.assertIn('href="https://livre.test/a?b=1&amp;c=2"', card)
        self.assertIn("https://pubmed.ncbi.nlm.nih.gov/1/", self.card(article(doi="", access="paid")))
        self.assertNotIn("Abrir versão grátis", self.card(article(access="paid")))

    def test_endereco_perigoso_nao_vira_link(self):
        for url in ("javascript:alert(1)", " JavaScript:alert(1)", "data:text/html,x", "//x.test", "https://x.test/ onclick=1"):
            card = self.card(article(doi="", url=url, free_url=url, access="free"))
            self.assertNotIn("<a ", card, url)
        self.assertNotIn('"><script>', self.card(article(doi='10.1/"><script>')))

    def test_manual_nao_ganha_aviso_de_acesso(self):
        manual = {"doc_type": "pdf", "source": "MS.pdf", "page": "1", "text": LONG}
        self.assertNotIn("om-source-access", self.card(manual))
        self.assertIn("palavra199", self.card(manual))
        self.assertFalse(is_abstract({**manual, "page": "Resumo"}))

    def test_a_ia_recebe_o_resumo_inteiro_com_o_aviso(self):
        context = build_context_text([article(access="paid")])
        self.assertIn("palavra199", context)
        self.assertIn("Parte do artigo: resumo", context)
        self.assertNotIn("Parte do artigo: resumo", build_context_text([article(page="Results")]))


if __name__ == "__main__":
    unittest.main()
