"""Testa a escolha dos artigos pelo sentido, as referências e os cartões da resposta (sem rede). Uso: python -m unittest"""
import unittest
from datetime import date

import references
import ui
from academic_search_service import BRAZILIAN_BADGE, AcademicSearchService, _select_chunks
from evidence import classify

PLAN = {"en_broad": "sealant", "en_synonyms": "", "pt_clean": "selante"}
HOJE = date(2026, 12, 25)


def article(n, **extra):
    return {"doc_type": "article", "title": f"Artigo {n}", "abstract": "", "text": "trecho", "page": "Results", "pmid": str(n),
            "authors": "Yao YX, Li B", "journal": "J Dent", "year": "2023", "url": f"https://x.test/{n}",
            "repo_badge": "🇺🇸 PubMed", "relevance": 1.0, **extra}


class SentidoTests(unittest.TestCase):
    def rank(self, articles, scores, k=3):
        def embed(texts):
            return [[1.0, 0.0] if t in ("sealant", "selante") else
                    [scores[t.split(".")[0]], (1 - scores[t.split(".")[0]] ** 2) ** 0.5] for t in texts]
        found = AcademicSearchService(embed)._rank_by_meaning(articles, PLAN, k)
        return [a["title"] for a in found]

    def test_o_sentido_muda_a_ordem_e_guarda_a_nota_das_palavras(self):
        arts = [article(1), article(2)]
        self.assertEqual(self.rank(arts, {"Artigo 1": 0.1, "Artigo 2": 0.9}), ["Artigo 2", "Artigo 1"])
        self.assertEqual([a["word_relevance"] for a in arts], [1.0, 1.0])

    def test_brasileiro_so_tem_vaga_se_tratar_do_assunto(self):
        def run(similarity):
            arts = [article(i) for i in range(1, 5)] + [article(5, repo_badge=BRAZILIAN_BADGE, relevance=0.1)]
            return self.rank(arts, {**{f"Artigo {i}": 0.9 for i in range(1, 5)}, "Artigo 5": similarity})
        self.assertIn("Artigo 5", run(0.7))
        self.assertNotIn("Artigo 5", run(0.4))

    def test_sem_o_modelo_vale_a_ordem_por_palavras(self):
        def broken(texts):
            raise RuntimeError("sem memória")
        for fn in (None, broken):
            self.assertIsNone(AcademicSearchService(fn)._rank_by_meaning([article(1)], PLAN, 3))

    def test_diretrizes_do_acervo_tem_vaga_sem_passar_do_limite(self):
        live = [{"id": i, "_score": 5.0 - i * 0.1} for i in range(8)]
        library = [{"id": f"b{i}", "collection": "referencia", "_score": s} for i, s in enumerate((3.0, 2.5, 1.0))]
        chosen = [c["id"] for c in _select_chunks(live + library, 8, 3)]
        self.assertEqual(chosen, [0, 1, 2, 3, 4, 5, "b0", "b1"])  # a terceira é fraca demais
        self.assertEqual(len(_select_chunks(live, 8, 3)), 8)
        self.assertEqual(_select_chunks([], 8, 3), [])


class TipoDeEstudoTests(unittest.TestCase):
    def test_titulo_corrige_o_tipo_generico(self):
        cases = [(["Review"], "Sealants: a systematic review", 1), (["Review"], "Sealants in children", 5),
                 (["Review"], "Sealants: protocol for a systematic review", 5), ([], "Protocol for a systematic review", 0),
                 (["Comment", "Review"], "Comment on a systematic review", 5),
                 ([], "Dental students' knowledge of prophylaxis guidelines: a survey", 4), ([], "Guideline for sealants", 1)]
        for types, title, rank in cases:
            self.assertEqual(classify(types, "", title)[0], rank, title)


class ReferenciasTests(unittest.TestCase):
    FULL = article(1, title="Is it better? &lt;i&gt;In vitro&lt;/i&gt;", authors_full="Yao YX; van der Berg JH; Li B; Silva Jr AB",
                   journal_full="Journal of Dentistry : official journal of X", volume="10", issue="2", pages="5-9", doi="10.1/ABC")

    def test_abnt_e_vancouver(self):
        self.assertEqual(references.abnt(self.FULL, HOJE),
                         "YAO, Y. X. et al. Is it better? In vitro. Journal of Dentistry, v. 10, n. 2, p. 5-9, 2023. DOI: 10.1/abc. "
                         "Disponível em: https://doi.org/10.1/abc. Acesso em: 25 dez. 2026.")
        self.assertEqual(references.vancouver(self.FULL),
                         "Yao YX, van der Berg JH, Li B, Silva Jr AB. Is it better? In vitro. J Dent. 2023;10(2):5-9. doi: 10.1/abc")

    def test_dado_que_falta_e_omitido(self):
        text = references.abnt(article(1, authors="Autores não informados", url="javascript:x"), HOJE)
        self.assertEqual(text, "Artigo 1. J Dent, 2023.")

    def test_nomes_brasileiros_e_entidades(self):
        self.assertEqual(references.split_name("Maria da Silva Filho"), ("Silva Filho", "Maria da"))
        self.assertEqual(references.split_name("JOÃO SÁ"), ("SÁ", "JOÃO"))
        self.assertEqual(references.split_name("American Dental Association"), ("American Dental Association", ""))

    def test_compendio_nao_e_citavel_e_manual_sim(self):
        self.assertFalse(references.can_cite({"doc_type": "pdf", "source": "Compendio_Clinico_Odontologia_Padrao_Ouro.pdf"}))
        manual = {"doc_type": "pdf", "source": "MS_2009_Guia_Recomendacoes_Uso_Fluoretos.pdf"}
        self.assertTrue(references.can_cite(manual))
        self.assertTrue(references.abnt(manual, HOJE).startswith("BRASIL. Ministério da Saúde. Guia de recomendações"))

    def test_ris_nao_aceita_linha_nova_vinda_da_base(self):
        text = references.ris([{**self.FULL, "title": "Um\r\nER  - \r\nTY  - BOOK"}])
        self.assertEqual(text.count("\r\nER  - "), 1)
        self.assertEqual(text.count("AU  - "), 4)


class CartoesTests(unittest.TestCase):
    def test_trechos_do_mesmo_artigo_ficam_em_um_cartao(self):
        sources = [article(1), article(2), article(1, pmid="", doi="10.1/x"), article(1, doi="10.1/X")]
        self.assertEqual([[n for n, _ in g] for g in ui.group_sources(sources[:2] + [sources[3]])], [[1, 3], [2]])

    def test_citacao_leva_ao_cartao_e_nao_aceita_html(self):
        sources = [article(1, title='Bom "><script>x</script> | *a*'), article(1)]
        out = ui._style_citations("Texto [F2, F9]", sources, "h1")
        self.assertIn('href="#om-h1-1"', out)
        self.assertIn(">F9</span>", out)
        self.assertNotIn("<script", ui._style_citations("Texto [F1]", sources, "h1"))
        self.assertIn('id="om-h1-1"', ui._source_group([(1, sources[0])], sources, "h1"))

    def test_trecho_fora_do_formato_mantem_o_texto_da_ia(self):
        sources = [article(1, text="Os selantes reduzem a cárie em molares permanentes.")]
        line = '- *"Os selantes reduzem a cárie em molares permanentes"* — **[F1] J Dent**'
        checks = ui.check_quotes("### Comprovação textual\n" + line, sources)
        good = ui._quote_cards(line + '\n  ↳ Tradução técnica: "igual"', checks, sources, "h1")
        self.assertIn("Conferido na fonte", good)
        self.assertIn("om-quote-pt", good)
        self.assertEqual(ui._quote_cards(line + "\nObservação importante.", checks, sources, "h1"), "")

    def test_previa_esconde_a_linha_de_controle(self):
        self.assertEqual(ui.preview("CONFIANÇA: Alta — mot"), "")
        self.assertEqual(ui.preview("CONFIANÇA: Alta — motivo\n### ✅ Resposta direta\nSim"), "### Resposta direta\nSim")

    def test_numero_de_citacoes(self):
        for count, text in ((0, "ainda sem citações"), (1, "citado 1 vez"), (1234, "citado 1.234 vezes")):
            self.assertIn(text, ui.article_result(article(1, cited_by=count)))
        self.assertNotIn("citad", ui.article_result(article(1)))


if __name__ == "__main__":
    unittest.main()
