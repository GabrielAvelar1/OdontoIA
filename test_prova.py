"""Testa as questões de prova, a busca por assunto e o filtro de fontes (sem rede). Uso: python -m unittest"""
import json
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

import academic_search_service as search_module
import llm_service
import pipeline
from academic_search_service import AcademicSearchService, _is_related
from exam import has_conflict, is_exam_question
from ui import _style_citations, compute_basis, extract_confidence, limit_confidence, verdict_notes

MARK = "*(conhecimento consolidado — não localizado nas fontes recuperadas)*"
STRONG = {"doc_type": "article", "text": "trecho", "evidence_rank": 1}
WEAK = {"doc_type": "article", "text": "trecho", "evidence_rank": 5}


def plan(en, pt="", **extra):
    return {"core_question": pt, "en_broad": en, "en_synonyms": "", "pt_clean": pt,
            "intent": "evidence", "planned": True, **extra}


class ReconhecerQuestaoTests(unittest.TestCase):
    def test_reconhece_os_formatos_de_prova(self):
        for text in (
            "Sobre a lidocaína:\nA) é um éster\nB) é uma amida\nC) não é anestésico",
            "Sobre a lidocaína: a) é um éster b) é uma amida c) não é anestésico",
            "Sobre a lidocaína:\n(A) éster\n(B) amida\n(C) outro",
            "Sobre a lidocaína:\nA. éster\nB. amida\nC. outro",
            "Avalie:\n* I. Primeira.\n* II. Segunda.\n* III. Terceira.",
            "Avalie:\nI - Primeira.\nII - Segunda.\nIII - Terceira.",
            "I. O NaOCl irriga canais.\nPORQUE\nII. O NaOCl remove smear layer.",
            "( ) A cárie é infecciosa.\n( ) O flúor previne cárie.",
            "O paciente deve receber\nA uma conduta.\nB outra conduta.\nC nenhuma.\nD todas.\nE encaminhamento.",
            "É correto apenas o que se afirma em",
            "Assinale a alternativa incorreta sobre a periodontite.",
            "Marque a opção correta sobre o eritema multiforme",
            "Julgue os itens sobre a cárie dentária.",
            "Verdadeiro ou falso: a articaína tem anel tiofeno.",
            "É correto afirmar que a benzocaína é uma amida?",
        ):
            self.assertTrue(is_exam_question(text), text)

    def test_pergunta_comum_nao_vira_questao_de_prova(self):
        for text in (
            "", "Qual a dose máxima de lidocaína?", "Qual a conduta na periodontite estágio III grau B?",
            "Qual a diferença entre classe I, II e III de Angle?", "O que é melhor: MTA ou Biodentine?",
            "A vitamina A e a vitamina C ajudam na cicatrização?", "Qual anestésico escolher para gestante?",
            "A gestante tem dor.\nE agora, qual a conduta?",
            "Como avaliar um paciente com dor?", "Por que a IV é falsa?", "Hepatite A, B e C: quais cuidados?",
        ):
            self.assertFalse(is_exam_question(text), text)

    def test_so_a_questao_de_prova_recebe_o_formato_de_prova(self):
        exam = llm_service.build_user_prompt("Assinale a alternativa correta:\nA) x\nB) y\nC) z", [])
        self.assertIn("Correção item por item", exam)
        self.assertIn("NUNCA invente letras", exam)
        self.assertNotIn("Correção item por item", llm_service.build_user_prompt("Qual a dose de lidocaína?", []))


class FiltroTests(unittest.TestCase):
    LUPUS = plan("systemic lupus erythematosus oral lesions", "lúpus eritematoso sistêmico lesões bucais")

    def test_exige_termos_e_semelhanca_no_acervo(self):
        perio = "Treatment of systemic periodontitis in patients with oral lesions"
        self.assertFalse(_is_related(perio, self.LUPUS, similarity=0.65))  # parecido, mas de outro assunto
        lupus = "Lupus erythematosus may cause oral ulcers"
        self.assertTrue(_is_related(lupus, self.LUPUS, similarity=0.5))
        self.assertFalse(_is_related(lupus, self.LUPUS, similarity=0.1))
        self.assertTrue(_is_related("O lúpus eritematoso pode causar úlceras", self.LUPUS, similarity=0.5))

    def test_artigo_aceita_variacoes_e_sinonimos(self):
        self.assertTrue(_is_related("Fissure sealant for molars", plan("fissure sealants caries")))
        p = plan("osteonecrosis jaw bisphosphonates")
        self.assertFalse(_is_related("Antiresorptive drugs and denosumab", p))
        self.assertTrue(_is_related("Jaw problems and denosumab", {**p, "en_synonyms": "denosumab antiresorptive"}))
        self.assertFalse(_is_related("Periodontitis treatment guideline", self.LUPUS))

    def test_sem_planejador_ou_so_com_palavras_genericas_nao_exige_termos(self):
        self.assertTrue(_is_related("Any text", {"en_broad": "cárie", "pt_clean": "cárie"}, similarity=0.5))
        self.assertTrue(_is_related("Any text", plan("dental treatment", "tratamento"), similarity=0.5))

    def test_ranking_nao_completa_a_lista_com_artigos_de_outro_assunto(self):
        art = {"title": "Periodontitis guideline", "abstract": "dental", "repo_badge": "x", "evidence_rank": 1}
        self.assertEqual(AcademicSearchService().rank_articles([art], ["lupus"], 5, self.LUPUS), [])

    def test_acervo_descarta_antes_de_cortar_a_lista(self):
        rag = MagicMock()
        junk = {"text": "periodontitis", "title": "", "distance": 0.4}
        good = {"text": "lupus erythematosus", "title": "", "distance": 1.0}
        rag.search_relevant_excerpts.return_value = [junk] * 6 + [good]
        self.assertEqual(AcademicSearchService().search_library(rag, self.LUPUS, top_k=2), [good])


class BuscaPorAssuntoTests(unittest.TestCase):
    QUESTION = "Assinale a alternativa correta:\nA) lúpus\nB) penfigoide\nC) ambas"

    def ask_planner(self, question, answer):
        with patch("google.genai.Client") as client:
            client.return_value.models.generate_content.return_value.text = json.dumps(answer)
            result = AcademicSearchService().build_search_plan(question, api_key="chave")
            return result, client.return_value.models.generate_content.call_args.kwargs["contents"]

    def test_planejador_separa_assuntos_so_em_questao_de_prova(self):
        answer = {"en_keywords": "lupus pemphigoid", "pt_keywords": "lupus penfigoide",
                  "topics": [{"en": "lupus", "pt": "lúpus"}, {"en": ""}, "inválido", {"en": ["mucous", "pemphigoid"]}]
                  + [{"en": f"t{i}"} for i in range(9)]}
        result, prompt = self.ask_planner(self.QUESTION, answer)
        self.assertIn('"topics"', prompt)
        self.assertEqual([t["en_broad"] for t in result["topics"]], ["lupus", "mucous pemphigoid", "t0"])
        result, prompt = self.ask_planner("Qual a dose de lidocaína?", answer)
        self.assertNotIn('"topics"', prompt)
        self.assertEqual(result["topics"], [])
        self.assertEqual(self.ask_planner(self.QUESTION, {**answer, "topics": "inválido"})[0]["topics"], [])

    def test_cada_assunto_tem_busca_e_fontes_proprias(self):
        service = AcademicSearchService()
        topics = [plan("lupus erythematosus"), plan("mucous pemphigoid")]
        full = plan("lupus pemphigoid", topics=topics)

        def collect(p, source_filter, per_source, problems):
            key = p["en_broad"]
            base = {"authors": "", "journal": "", "year": "2020", "url": "", "repo_badge": "x"}
            return [{**base, "id": key, "title": f"{key} review", "abstract": key, "doi": key},
                    {**base, "id": "perio", "title": "Periodontitis", "abstract": "dental", "doi": "perio"}]

        with patch.object(service, "build_search_plan", return_value=full), \
                patch.object(service, "_collect_candidates", side_effect=collect) as collected, \
                patch.object(service, "find_retracted", return_value=set()) as retracted, \
                patch.object(service, "fetch_article_content",
                             side_effect=lambda a, problems: [{"section": "Abstract", "text": f"texto sobre {a['title']}"}]):
            data = service.live_multi_search_and_prepare_context(self.QUESTION)
        self.assertEqual(collected.call_count, 2)
        retracted.assert_called_once()
        self.assertEqual([c["title"] for c in data["chunks"]], ["lupus erythematosus review", "mucous pemphigoid review"])
        self.assertEqual(data["intent"], "Questão de prova")

    def test_so_acervo_tambem_busca_por_assunto_sem_repetir(self):
        service = AcademicSearchService()
        topics = [plan("lupus"), plan("pemphigoid")]
        same, other = {"text": "a"}, {"text": "b"}
        with patch.object(service, "search_library", side_effect=[[same], [dict(same), other]]):
            self.assertEqual(service.search_library_by_topic(None, plan("x", topics=topics)), [same, other])

    def test_sem_chave_a_questao_com_varios_assuntos_nao_gasta_a_cota_da_openalex(self):
        for topics, key, chosen, expected in (
            (2, "", "all", "international"), (2, "chave", "all", "all"), (0, "", "all", "all"), (2, "", "scielo", "scielo"),
        ):
            service = AcademicSearchService()
            full = plan("x", topics=[plan("a"), plan("b")][:topics])
            with patch("supabase_store.setting", return_value=key), \
                    patch.object(service, "build_search_plan", return_value=full), \
                    patch.object(service, "find_retracted", return_value=set()), \
                    patch.object(service, "_collect_candidates", return_value=[]) as collect:
                service.live_multi_search_and_prepare_context(self.QUESTION, source_filter=chosen)
            self.assertEqual({c.args[1] for c in collect.call_args_list}, {expected})


class LimitesDasBasesTests(unittest.TestCase):
    def open(self, url, keys=None, opener=None):
        opener = opener or MagicMock()
        with patch("urllib.request.urlopen", opener), patch("supabase_store.setting", lambda name: (keys or {}).get(name, "")), \
                patch("academic_search_service.time.sleep"):
            search_module._urlopen(urllib.request.Request(url, headers={"User-Agent": "teste"}), timeout=1)
        return opener

    def test_cada_chave_so_vai_para_a_base_dela_e_nao_segue_redirecionamento(self):
        keys = {"OPENALEX_API_KEY": "chave-a", "NCBI_API_KEY": "chave-n"}
        sent = self.open("https://api.openalex.org/works?x=1", keys).call_args.args[0]
        self.assertEqual(sent.unredirected_hdrs["Authorization"], "Bearer chave-a")
        self.assertNotIn("Authorization", sent.headers)
        self.assertNotIn("chave", sent.full_url)
        sent = self.open("https://eutils.ncbi.nlm.nih.gov/x?a=1", keys).call_args.args[0]
        self.assertTrue(sent.full_url.endswith("&api_key=chave-n"))
        self.assertEqual(sent.get_header("User-agent"), "teste")
        self.assertFalse(sent.has_header("Authorization"))
        for url in ("https://www.ebi.ac.uk/x?a=1", "https://exemplo.test/api.openalex.org?eutils.ncbi.nlm.nih.gov"):
            sent = self.open(url, keys).call_args.args[0]
            self.assertFalse(sent.has_header("Authorization"))
            self.assertNotIn("chave", sent.full_url)

    def test_pubmed_espera_a_vez_e_tenta_de_novo_uma_vez(self):
        waits = []
        with patch.object(search_module, "_ncbi_next", 0.0), patch("academic_search_service.time.monotonic", return_value=100.0), \
                patch("academic_search_service.time.sleep", side_effect=waits.append):
            for _ in range(3):
                search_module._wait_for_ncbi(0.45)
        self.assertEqual([round(w, 2) for w in waits], [0.0, 0.45, 0.9])

        def error(code):
            return urllib.error.HTTPError("u", code, "erro", {}, None)

        url = "https://eutils.ncbi.nlm.nih.gov/x?a=1"
        self.assertEqual(self.open(url, opener=MagicMock(side_effect=[error(429), "ok"])).call_count, 2)
        for errors, calls in (([error(429), error(429)], 2), ([error(500)], 1)):
            opener = MagicMock(side_effect=errors)
            with self.assertRaises(urllib.error.HTTPError):
                self.open(url, opener=opener)
            self.assertEqual(opener.call_count, calls)


class GabaritoTests(unittest.TestCase):
    ROMANS = "- **I. Verdadeira.** x\n- **II. Verdadeira.** x\n- **III. Falsa.** A forma correta é y."

    def test_acusa_gabarito_que_contradiz_a_correcao(self):
        for key, items in (
            ("B) Apenas I e III.", self.ROMANS),
            ("As verdadeiras são I, II e III", self.ROMANS),
            ("V – F – V", "- **1. Verdadeira.** x\n- **2. Verdadeira.** x\n- **3. Verdadeira.** x"),
            ("V – V", "- **(V) Texto.** Verdadeira. x\n- **(F) Texto.** Verdadeira. x"),
            ("A) texto", "- **A) Correta.** x\n- **B) Correta.** x\n- **C) Incorreta.** x"),
            ("B", "- **A) Correta.** x\n- **B) Incorreta.** x\n- **C) Incorreta.** x"),
        ):
            self.assertTrue(has_conflict(f"**Gabarito: {key}**\nMotivo.", items), (key, items))

    def test_nao_acusa_gabarito_coerente_ou_formato_incerto(self):
        for key, items in (
            ("B) Apenas I e II.", self.ROMANS),
            ("C) III, apenas.", self.ROMANS),  # o comando pede as falsas
            ("As verdadeiras são I e II; a III é falsa", self.ROMANS),
            ("E) Todas estão corretas", self.ROMANS),
            ("V – V – F", self.ROMANS),
            ("C) texto", "- **A) Correta.** x\n- **B) Correta.** x\n- **C) Incorreta.** x"),
            ("A) texto", "- **A) Correta.** x\n- **B) Incorreta.** x"),
            ("C) A asserção I é verdadeira, e a II é falsa.", "- **Asserção I. Verdadeira.** x\n- **Asserção II. Falsa.** x"),
            ("não é possível definir", self.ROMANS),
            ("B", ""),
        ):
            self.assertFalse(has_conflict(f"**Gabarito: {key}**\nMotivo.", items), (key, items))
        self.assertFalse(has_conflict("Sem gabarito.", self.ROMANS))
        two = "**Questão 1** **Gabarito: I e III** **Questão 2** **Gabarito: B**"
        self.assertFalse(has_conflict(two, self.ROMANS))

    def test_contradicao_baixa_a_certeza_e_mostra_aviso(self):
        answer = (f"### ✅ Resposta direta\n**Gabarito: B) I e III.** [F1]\n\n### 📖 Correção item por item\n{self.ROMANS} [F1]")
        basis = compute_basis(answer, [STRONG])
        limited = limit_confidence("Alta", "m", basis, {"missing": 0, "altered": 0, "quoted": [1]})
        self.assertEqual(limited["level"], "Baixa")
        self.assertIn("não combina", verdict_notes("Baixa", basis)[0])


class ModeloReservaTests(unittest.TestCase):
    def ask(self, behavior, model=llm_service.DEFAULT_GEMINI_MODEL, seconds=1):
        """behavior: modelo -> texto da resposta; os outros falham depois de `seconds` segundos."""
        clock, tried, meta = [0.0], [], {}

        def stream(model, **kw):
            tried.append(model)
            if model not in behavior:
                clock[0] += seconds
                raise RuntimeError("sobrecarregado")
            return iter([MagicMock(text=behavior[model])])

        with patch("google.genai.Client") as client, patch("llm_service.time.monotonic", lambda: clock[0]):
            client.return_value.models.generate_content_stream.side_effect = stream
            text = "".join(llm_service.stream_answer("p", [STRONG], api_key="chave", model_name=model, meta=meta))
            timeout = client.call_args.kwargs["http_options"].timeout
        self.assertEqual(timeout, llm_service.GEMINI_TIMEOUT_SECONDS * 1000)
        return text, tried, meta

    def test_lite_e_o_ultimo_e_fica_sinalizado(self):
        lite = llm_service.LITE_MODEL
        text, tried, meta = self.ask({lite: "oi"})
        self.assertEqual((text, tried), ("oi", llm_service.GEMINI_FALLBACK_MODELS))
        self.assertEqual(tried[-1], lite)
        self.assertTrue(meta["weaker_model"])

    def test_outro_modelo_ou_lite_escolhido_pela_pessoa_nao_recebe_o_aviso(self):
        self.assertFalse(self.ask({"gemini-3.8-flash": "oi"})[2]["weaker_model"])
        self.assertFalse(self.ask({llm_service.LITE_MODEL: "oi"}, model=llm_service.LITE_MODEL)[2]["weaker_model"])

    def test_depois_de_uma_falha_demorada_vai_direto_para_o_lite(self):
        tried = self.ask({llm_service.LITE_MODEL: "oi"}, seconds=llm_service.SLOW_FAILURE_SECONDS + 1)[1]
        self.assertEqual(tried, [llm_service.DEFAULT_GEMINI_MODEL, llm_service.LITE_MODEL])


class SemFontesTests(unittest.TestCase):
    def test_sem_fontes_a_ia_responde_avisando_em_vez_de_usar_fontes_de_outro_assunto(self):
        academic = MagicMock()
        academic.live_multi_search_and_prepare_context.return_value = {"chunks": []}
        rag = MagicMock()
        self.assertEqual(pipeline.search("assunto sem fontes", "live", "all", None, None, rag, academic)["chunks"], [])
        rag.search_relevant_excerpts.assert_not_called()
        self.assertIn("use CONFIANÇA: Baixa", llm_service.build_user_prompt("pergunta", []))
        with patch("llm_service._stream_gemini", return_value=iter(["resposta"])):
            self.assertEqual("".join(llm_service.stream_answer("p", [], api_key="chave")), "resposta")

    def test_questoes_com_o_mesmo_comeco_nao_dividem_respostas(self):
        start = "Enunciado igual. " * 40
        a = [{"role": "user", "content": start + "IV fala de lúpus"}]
        b = [{"role": "user", "content": start + "IV fala de cárie"}]
        pipeline.store_answer("por que a IV é falsa?", "gemini", "m", a, [STRONG], "resposta de lúpus", "m")
        self.assertEqual(pipeline.get_cached_answer("por que a IV é falsa?", "gemini", "m", a, [STRONG])[0], "resposta de lúpus")
        self.assertIsNone(pipeline.get_cached_answer("por que a IV é falsa?", "gemini", "m", b, [STRONG]))
        self.assertIn("IV fala de lúpus", llm_service.format_history(a))


class CertezaDaProvaTests(unittest.TestCase):
    def check(self, items, direct="**Gabarito: B** Motivo [F1].", sources=(STRONG,), quoted=(1,)):
        answer = (f"### ✅ Resposta direta\n{direct}\n\n### 📖 Correção item por item\n{items}\n\n"
                  "### 🔬 Nível de evidência\nAlto.\n")
        basis = compute_basis(answer, list(sources))
        limited = limit_confidence("Alta", "m", basis, {"missing": 0, "altered": 0, "quoted": list(quoted)})
        return limited["level"], limited["reason"], basis

    def test_item_sem_fonte_limita_a_certeza_do_gabarito(self):
        self.assertEqual(self.check("- **I. Verdadeira.** Motivo [F1].")[0], "Alta")
        level, reason, basis = self.check(f"- **I. Verdadeira.** Motivo [F1].\n- **II. Falsa.** Motivo {MARK}.")
        self.assertEqual((level, basis["unsourced_direct"], basis["unsourced_rest"]), ("Moderada", 1, 0))
        self.assertIn("parte da correção", reason)
        self.assertEqual(self.check(f"- **I.** Motivo {MARK}.", direct=f"**Gabarito: B** {MARK}.", quoted=())[0], "Baixa")

    def test_cada_fonte_citada_precisa_de_um_trecho_conferido(self):
        level, reason, _ = self.check("- **I.** Motivo [F2].", sources=(STRONG, STRONG), quoted=(1,))
        self.assertEqual(level, "Moderada")
        self.assertIn("sem um trecho conferido", reason)
        self.assertEqual(self.check("- **I.** Motivo [F2].", sources=(STRONG, STRONG), quoted=(1, 2))[0], "Alta")

    def test_alta_exige_evidencia_forte_citada(self):
        # Ter uma diretriz na lista não basta: ela precisa ser citada
        level, reason, _ = self.check("- **I.** Motivo [F1].", sources=(WEAK, STRONG))
        self.assertEqual(level, "Moderada")
        self.assertIn("diretriz", reason)
        manual = {"doc_type": "pdf", "source": "MS_2009_Guia.pdf", "text": "t"}
        self.assertEqual(self.check("- **I.** Motivo [F1].", sources=(manual,))[0], "Alta")

    def test_aviso_de_prova(self):
        self.assertIn("gabarito oficial", verdict_notes("Alta", self.check("- **I.** Motivo [F1].")[2])[0])
        common = compute_basis("### ✅ Resposta direta\nSim [F1].", [STRONG])
        self.assertEqual(verdict_notes("Alta", common), [])


class MarcaSemFonteTests(unittest.TestCase):
    def test_com_fonte_e_sem_fonte_juntos_fica_so_sem_fonte(self):
        for text in (f"Frase [F7] {MARK}.", f"Frase [F7]. {MARK}", f"Frase {MARK} [F7].", f"Frase [F1] [F2, F3] {MARK}."):
            body = extract_confidence(text)["body"]
            self.assertNotIn("[F", body, text)
            self.assertIn("conhecimento consolidado", body)

    def test_citacao_de_outra_frase_continua(self):
        for text in (f"Uma frase [F1]. Outra frase {MARK}.", f"Uma frase {MARK}.\n[F1] outra linha", f"Uma {MARK}. Outra frase [F1]."):
            self.assertIn("[F1]", extract_confidence(text)["body"], text)

    def test_marca_vira_etiqueta_curta_sem_quebrar_o_negrito(self):
        self.assertEqual(_style_citations(f"Frase {MARK}.").count("sem fonte</span>."), 1)
        styled = _style_citations(f"**Frase {MARK.strip('*')}**")
        self.assertTrue(styled.startswith("**Frase <span") and styled.endswith("</span>**"), styled)
        self.assertNotIn("<b>", _style_citations("<b>x</b>"))


if __name__ == "__main__":
    unittest.main()
