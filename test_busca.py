"""Testa as fontes, as falhas, o cache e os repetidos da busca (sem rede nem banco). Uso: python -m unittest"""
import io
import json
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

import pipeline
import rag_engine
from academic_search_service import (DENTAL_MARKERS, PLANNER, RETRACTION_CHECK, AcademicSearchService, _is_related,
                                     _merge_duplicates, clean_portuguese_keywords)
from rag_engine import OdontoRAG

PLAN = {"core_question": "", "en_broad": "pemphigoid", "en_synonyms": "", "pt_clean": "penfigoide",
        "intent": "evidence", "planned": True}


def fake_rag(docs, metas=None):
    """OdontoRAG sem banco: o acervo vem de uma coleção falsa."""
    rag = OdontoRAG.__new__(OdontoRAG)
    rag.retracted = set()
    rag.embedding_fn = lambda texts: [[1.0, 0.0] for _ in texts]
    rag.collection = MagicMock(**{
        "count.side_effect": lambda: len(docs),
        "get.side_effect": lambda **kw: {"documents": list(docs), "metadatas": metas or [{} for _ in docs],
                                         "embeddings": [[1.0, 0.0] for _ in docs]},
    })
    return rag


class ResumoVerdadeiroTests(unittest.TestCase):
    def test_artigo_sem_resumo_nao_vira_fonte(self):
        works = [{"id": "W1", "display_name": "Só título", "abstract_inverted_index": None},
                 {"id": "W2", "display_name": "Com resumo", "abstract_inverted_index": {"Texto": [0], "real": [1]}}]
        with patch("academic_search_service._urlopen", return_value=io.BytesIO(json.dumps({"results": works}).encode())):
            found = AcademicSearchService().search_scielo_brasil("tema", max_results=2, max_passes=1)
        self.assertEqual([(a["title"], a["abstract"], a["has_full_text"]) for a in found],
                         [("Com resumo", "Texto real", False)])

    def test_resumo_criado_por_versao_antiga_nao_sai_do_acervo(self):
        fake = f"[RESUMO CLÍNICO / ABSTRACT] {rag_engine.FAKE_ABSTRACT} Tema, publicado em Revista (2020)."
        rag = fake_rag([fake, "texto real"])
        self.assertEqual([c["text"] for c in rag.search_relevant_excerpts("tema", top_k=2)], ["texto real"])


class FalhasTests(unittest.TestCase):
    def test_cada_falha_e_informada(self):
        service, problems = AcademicSearchService(), set()
        with patch("academic_search_service._urlopen", side_effect=OSError("fora do ar")):
            service._collect_candidates(PLAN, "all", 2, problems=problems)
            self.assertEqual(problems, {"PubMed", "Europe PMC", "SciELO/OpenAlex"})
            problems.clear()
            service.find_retracted([{"pmid": "1", "doi": "10.1/x"}], problems)
            self.assertEqual(problems, {RETRACTION_CHECK})
            problems.clear()
            service.fetch_article_content({"abstract": "resumo", "pmcid": "PMC1"}, problems)
            self.assertEqual(problems, {"texto completo"})

    def test_busca_informa_quando_o_planejador_ou_o_acervo_falha(self):
        service, rag = AcademicSearchService(), MagicMock()
        rag.search_relevant_excerpts.side_effect = OSError("banco")
        with patch.object(service, "build_search_plan", return_value={**PLAN, "planned": False}), \
                patch.object(service, "_collect_candidates", return_value=[]):
            data = service.live_multi_search_and_prepare_context("pergunta", local_rag=rag)
        self.assertEqual(data["problems"], ["acervo", PLANNER])

    def test_planejador_com_erro_ou_json_invalido_usa_as_regras(self):
        for config in ({"side_effect": OSError("tempo esgotado")}, {"return_value": MagicMock(text="inválido")}):
            with patch("google.genai.Client") as client:
                client.return_value.models.generate_content.configure_mock(**config)
                plan = AcademicSearchService().build_search_plan("O que é alveolite?", api_key="chave")
            self.assertFalse(plan.get("planned"))
            self.assertTrue(plan["en_broad"])

    def test_comandos_de_prova_nao_ocupam_o_lugar_do_assunto(self):
        words = clean_portuguese_keywords("Assinale a alternativa correta a respeito de penfigoide e pênfigo")
        self.assertEqual(words, "penfigoide penfigo")


class CacheTests(unittest.TestCase):
    def setUp(self):
        pipeline._search_cache.clear()
        self.addCleanup(pipeline._search_cache.clear)
        self.now = 1000.0
        patcher = patch("pipeline.time.time", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cached(self, problems, wait, rag=None, change=lambda: None):
        pipeline._search_cache.clear()
        academic = MagicMock()
        academic.live_multi_search_and_prepare_context.return_value = {"chunks": [{"text": "x"}], "problems": problems}

        def search():
            return pipeline.search("pergunta", "live", "all", None, None, rag, academic)

        self.assertFalse(search()["cached"])
        self.now += wait
        change()
        result = search()
        self.assertEqual(result["problems"], problems)  # o aviso continua mesmo quando a busca vem do cache
        return result["cached"]

    def test_busca_incompleta_fica_menos_tempo_ou_nao_fica_no_cache(self):
        self.assertTrue(self.cached([], 5 * 3600))
        self.assertFalse(self.cached([], 7 * 3600))
        self.assertTrue(self.cached(["Europe PMC"], 60))
        self.assertFalse(self.cached(["Europe PMC"], pipeline.PARTIAL_TTL_SECONDS + 1))
        self.assertFalse(self.cached([PLANNER], 1))
        self.assertFalse(self.cached(["Europe PMC", RETRACTION_CHECK], 1))

    def test_so_acervo_sem_planejador_nao_vai_para_o_cache(self):
        academic = MagicMock()
        academic.build_search_plan.return_value = {**PLAN, "planned": False}
        academic.search_library_by_topic.return_value = [{"text": "x"}]
        for _ in range(2):
            result = pipeline.search("só acervo", "acervo", "all", None, None, None, academic)
            self.assertEqual((result["cached"], result["problems"]), (False, [PLANNER]))

    def test_mudanca_no_acervo_ou_nos_retratados_refaz_a_busca(self):
        rag = fake_rag(["a"], [{"doc_type": "article", "pmid": "1"}])
        academic = MagicMock(**{"find_retracted.return_value": {"1"}})
        self.assertFalse(self.cached([], 1, rag, change=lambda: rag.refresh_retracted(academic)))
        self.assertTrue(self.cached([], 1, rag, change=lambda: rag.refresh_retracted(academic)))  # nada novo
        add = lambda: rag.add_article({"id": "n"}, [{"text": "novo"}], record=False)
        self.assertFalse(self.cached([], 1, rag, change=add))


class TermosTests(unittest.TestCase):
    def test_a_mesma_palavra_nos_termos_e_nos_sinonimos_vale_uma_vez(self):
        plan = {**PLAN, "en_broad": "pemphigoid immunotherapy rituximab", "pt_clean": "penfigoide imunoterapia"}
        for synonyms in ("", "immunotherapy agents", "immunotherapies"):
            self.assertFalse(_is_related("Immunotherapy in melanoma", {**plan, "en_synonyms": synonyms}), synonyms)
        self.assertTrue(_is_related("Immunotherapy for pemphigoid", plan))

    def test_singular_e_plural_sao_a_mesma_palavra(self):
        plan = {**PLAN, "en_broad": "sealant sealants", "pt_clean": ""}
        self.assertTrue(_is_related("Dental sealants", plan))


class OdontologiaTests(unittest.TestCase):
    def test_pedaco_de_outra_palavra_nao_conta_como_odontologia(self):
        for text in ("student behavioral accident", "incident and temporal residential care", "moral and electoral",
                     "cardiac implant", "alveolar macrophages of the lung", "maximal pulmonary effort"):
            self.assertIsNone(DENTAL_MARKERS.search(text), text)
        for text in ("dental care", "oral mucosa", "orthodontic", "nonsurgical periodontal therapy", "endodontics",
                     "craniomaxillofacial", "submandibular", "premolars", "edentulous", "peri-implantitis", "alveolar bone",
                     "caries", "carie", "osseointegration", "pulpotomy", "estomatologia", "saude bucal", "maxilares"):
            self.assertIsNotNone(DENTAL_MARKERS.search(text), text)

    def test_sem_planejador_ser_de_odontologia_nao_basta(self):
        plan = {"en_broad": "pemphigoid mucous membrane", "pt_clean": "penfigoide mucosas"}
        art = {"abstract": "Dental retainers", "repo_badge": "x", "evidence_rank": 1, "has_full_text": True}

        def ranked(title):
            return AcademicSearchService().rank_articles([{**art, "title": title}], ["pemphigoid"], 5, plan)

        self.assertEqual(ranked("Guideline on orthodontic retainers"), [])
        self.assertEqual(len(ranked("Guideline on oral pemphigoid")), 1)

    def test_vaga_de_repetido_nao_e_preenchida_por_fonte_mais_fraca(self):
        service = AcademicSearchService()
        base = {"pmid": "1", "page": "", "_score": 5}
        pool = [{**base, "text": "Resumo completo do artigo"}, {**base, "text": "completo do artigo"},
                {"text": "fonte fraca", "page": "", "_score": 1}]
        with patch.object(service, "build_search_plan", return_value=PLAN), \
                patch.object(service, "_collect_candidates", return_value=[]), \
                patch.object(service, "_build_pool", return_value=pool):
            data = service.live_multi_search_and_prepare_context("pergunta", max_chunks=2)
        self.assertEqual([c["text"] for c in data["chunks"]], ["Resumo completo do artigo"])


class RepetidosTests(unittest.TestCase):
    TITLE = "Treatment of mucous membrane pemphigoid: a systematic review"

    def test_copias_do_mesmo_artigo_viram_uma_com_os_dados_das_duas(self):
        pubmed = {"id": "p", "pmid": "1", "doi": "", "title": self.TITLE + ".", "year": "2020", "pubtypes": ["Systematic Review"]}
        openalex = {"id": "o", "pmid": "", "doi": "10.1/X", "title": self.TITLE.upper(), "year": "2021", "abstract": "texto"}
        merged = _merge_duplicates([pubmed, openalex])
        self.assertEqual(len(merged), 1)
        self.assertEqual((merged[0]["id"], merged[0]["doi"], merged[0]["abstract"]), ("p", "10.1/X", "texto"))
        self.assertEqual(pubmed["doi"], "")  # não altera o original
        found = AcademicSearchService()._clean_candidates([pubmed, openalex], set())
        self.assertEqual([a["evidence_rank"] for a in found], [1])

    def test_copia_liga_duas_que_pareciam_diferentes(self):
        a = {"pmid": "1", "title": "Título A"}
        b = {"doi": "https://doi.org/10.1/X", "title": "Título B"}
        link = {"pmid": "1", "doi": "10.1/x", "title": "Título C"}
        self.assertEqual(len(_merge_duplicates([a, b])), 2)
        self.assertEqual(len(_merge_duplicates([a, b, link])), 1)

    def test_artigos_diferentes_nao_sao_juntados(self):
        for a, b in (
            ({"doi": "10.1/a", "title": self.TITLE}, {"doi": "10.1/b", "title": self.TITLE}),
            ({"pmid": "1", "title": self.TITLE}, {"doi": "10.1/b", "title": self.TITLE + " and other lesions"}),
            ({"pmid": "1", "title": self.TITLE, "year": "2010"}, {"doi": "10.1/b", "title": self.TITLE, "year": "2020"}),
            ({"pmid": "1", "title": "Dental caries"}, {"doi": "10.1/b", "title": "Dental caries"}),
        ):
            self.assertEqual(len(_merge_duplicates([a, b])), 2, (a, b))

    def test_se_uma_copia_foi_retratada_todas_saem(self):
        good = {"pmid": "1", "title": self.TITLE, "pubtypes": ["Journal Article"]}
        bad = {"doi": "10.1/x", "title": self.TITLE, "is_retracted": True}
        for copies in ([good, bad], [bad, good]):
            self.assertEqual(AcademicSearchService()._clean_candidates(copies, set()), [])

    def test_mesmo_trecho_do_acervo_e_da_busca_aparece_uma_vez(self):
        library = {"text": "[RESULTS] Sealants reduce  caries.", "page": "Results", "pmid": "1", "collection": "referencia", "_score": 3}
        live = {"text": "Sealants reduce caries.", "page": "Resumo", "pmid": "1", "_score": 2}
        whole = {"text": "Background. Sealants reduce caries. End.", "page": "Resumo", "pmid": "1", "_score": 1}
        unique = AcademicSearchService._unique_chunks
        self.assertEqual(unique([library, live]), [library])
        # O texto maior fica no lugar do menor, com os dados e a posição do mais bem colocado
        self.assertEqual(unique([library, live, whole]), [{**library, "text": whole["text"], "page": "Resumo"}])
        self.assertEqual(unique([whole, library]), [whole])
        self.assertEqual(len(unique([live, {**whole, "pmid": "2"}])), 2)  # outro artigo


class AcervoTests(unittest.TestCase):
    def test_nao_conta_os_trechos_no_banco_a_cada_busca(self):
        docs = ["um"]
        rag = fake_rag(docs)
        with patch("rag_engine.time.monotonic") as clock:
            clock.return_value = 100.0
            for _ in range(5):
                rag.search_relevant_excerpts("tema")
            self.assertEqual((rag.collection.count.call_count, rag.collection.get.call_count), (1, 1))
            docs.append("dois")  # mudou fora deste servidor
            version = rag.corpus_version
            clock.return_value += rag_engine.CORPUS_CHECK_SECONDS + 1
            self.assertEqual(len(rag.search_relevant_excerpts("tema")), 2)
            self.assertGreater(rag.corpus_version, version)

    def test_salvar_artigo_atualiza_o_acervo_na_hora_mesmo_com_o_mesmo_total(self):
        docs = ["antigo"]
        rag = fake_rag(docs)
        rag.search_relevant_excerpts("tema")
        docs[0] = "novo"
        rag.add_article({"id": "a"}, [{"text": "novo"}], record=False)
        self.assertEqual(rag.search_relevant_excerpts("tema")[0]["text"], "novo")

    def test_mudanca_durante_a_leitura_nao_deixa_o_acervo_antigo_na_memoria(self):
        rag = fake_rag(["antigo"])
        data = rag.collection.get()

        def slow_get(**kw):
            rag._corpus_changed()
            return data

        rag.collection.get.side_effect = slow_get
        self.assertEqual(rag._load_corpus()["docs"], ["antigo"])
        self.assertIsNone(rag._corpus_cache)

    def test_acervo_vazio_nao_quebra(self):
        rag = fake_rag([])
        with patch.object(rag, "ensure_seed_library") as seed:
            self.assertEqual(rag.search_relevant_excerpts("tema"), [])
        seed.assert_called_once()
        self.assertEqual(rag._load_corpus()["emb"].dtype, np.float32)


if __name__ == "__main__":
    unittest.main()
