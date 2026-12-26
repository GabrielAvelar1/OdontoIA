"""
Mede a BUSCA separadamente da resposta da IA, sem usar o Supabase.

  python avaliacao/medir_busca.py gravar   # usa a internet e 1 chamada ao Gemini Flash-Lite por pergunta
  python avaliacao/medir_busca.py medir    # repete a seleção com os dados gravados: sem internet e sem cota

`gravar` guarda o plano e TODOS os candidatos, antes dos filtros. Assim, `medir` compara versões do código com
os mesmos dados. O acervo é um laboratório à parte: PDFs do projeto + Biblioteca de Referência.

Limites: são poucas perguntas, a fonte esperada é um rascunho (não validado pelo orientador) e outras fontes
também podem ser boas. Use para ajustar o sistema, não como resultado do TCC.
"""
import argparse
import contextlib
import copy
import io
import json
import os
import sys
import time
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
# Antes de importar o projeto: o .env não substitui variáveis que já existem, mesmo vazias
for name in ("SUPABASE_URL", "SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
    os.environ[name] = ""

import supabase_store  # noqa: E402

if supabase_store.is_enabled():
    sys.exit("O Supabase continua ativo. A medição foi interrompida para não usar o banco do site.")

import rag_engine  # noqa: E402
from academic_search_service import AcademicSearchService  # noqa: E402
from reference_library import ensure_reference_library  # noqa: E402

OUT = os.path.join(ROOT, "avaliacao", "resultados")
LAB = os.path.join(OUT, "laboratorio")
SNAPSHOT = os.path.join(OUT, "busca_gravada.json")

# Pergunta -> fontes do acervo que deveriam aparecer (basta uma): PMID ou começo do nome do PDF
EXPECTED = {
    1: ["33853363"], 2: ["33853363"], 3: ["33853363"], 4: ["30829399", "MS_2009"], 5: ["MS_2009"],
    6: ["28362061"], 7: ["33624847"], 8: ["24338830"], 9: ["29926951", "29926952"], 10: ["29926952"],
    11: ["32383274"], 12: ["37271498"], 13: ["35300956"], 14: ["30664240"], 15: ["30664240"], 16: ["28759120"],
    17: ["23846772"], 18: ["29990391"], 21: ["36156769"], 22: ["39625051"], 23: ["MS_2009"], 24: ["MS_2019"],
}
# Casos extras, só para a busca: prova com vários assuntos e assuntos que não estão na Biblioteca de Referência
EXTRA = [
    {"id": 101, "pergunta": "Sobre lesões bucais, assinale a alternativa correta:\nA) O penfigoide das membranas mucosas "
                            "é autoimune.\nB) O líquen plano oral é contagioso.\nC) A candidíase é causada por vírus.\n"
                            "D) A sialometaplasia necrosante é maligna."},
    {"id": 102, "pergunta": "Como diferenciar penfigoide das membranas mucosas e pênfigo vulgar na boca?"},
    {"id": 103, "pergunta": "Quais são as características do ameloblastoma?"},
]


def questions():
    with open(os.path.join(ROOT, "avaliacao", "perguntas.json"), encoding="utf-8") as f:
        return json.load(f)["perguntas"] + EXTRA


def open_lab(academic, build=False):
    os.makedirs(LAB, exist_ok=True)
    with patch.object(rag_engine, "CHROMA_DATA_PATH", LAB):
        rag = rag_engine.OdontoRAG(use_supabase=False)
    if build:
        ensure_reference_library(rag, academic)
    return rag


def record():
    academic = AcademicSearchService()
    open_lab(academic, build=True)
    items = []
    for q in questions():
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            plan = academic.build_search_plan(q["pergunta"])
            plans = academic._split_topics(plan)
            groups = [academic._collect_candidates(p, "all" if len(plans) == 1 else "international",
                                                   4 if len(plans) == 1 else 3) for p in plans]
            everything = [a for g in groups for a in g]
            retracted = academic.find_retracted(everything)
            contents = {a["id"]: academic.fetch_article_content(a) for a in everything}
        problems = sorted({line.split(":")[0] for line in log.getvalue().splitlines() if line.strip()})
        items.append({"id": q["id"], "pergunta": q["pergunta"], "plan": plan, "groups": groups,
                      "retracted": sorted(retracted), "contents": contents, "problems": problems})
        print(f"{q['id']:>3} | plano da IA: {bool(plan.get('planned'))} | assuntos: {len(plans)} | "
              f"candidatos: {len(everything)} | falhas: {problems or '-'}", flush=True)
        # Grava a cada pergunta: uma interrupção não perde o que já foi gasto
        with open(SNAPSHOT, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False)
        time.sleep(4)


def position(chunks, expected):
    """Posição (a partir de 1) da primeira fonte esperada, ou 0."""
    for n, c in enumerate(chunks, 1):
        if any(str(c.get("source", "")).startswith(e) or f"/{e}" in str(c.get("url", "")) for e in expected):
            return n
    return 0


def drop_fake_abstracts(item):
    """Gravações da versão antiga trazem um "resumo" criado pelo site, que não existe no artigo."""
    fake = "Artigo científico brasileiro intitulado:"
    for art in (a for g in item["groups"] for a in g):
        if art.get("abstract", "").startswith(fake):
            art["abstract"] = ""
    for art_id, chunks in item["contents"].items():
        item["contents"][art_id] = [c for c in chunks if not c["text"].startswith(fake)]
    return item


def measure(label, keep_fake):
    academic = AcademicSearchService()
    rag = open_lab(academic)
    academic.embedding_fn = rag.embedding_fn
    with open(SNAPSHOT, encoding="utf-8") as f:
        items = json.load(f)
    positions = {"ao vivo + acervo": [], "só acervo": [], "só acervo, sem planejador": []}
    rows = []
    for item in items:
        item = item if keep_fake else drop_fake_abstracts(item)
        groups = iter(copy.deepcopy(item["groups"]))
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            rules = academic.build_search_plan(item["pergunta"])
        with patch.object(academic, "build_search_plan", return_value=item["plan"]), \
                patch.object(academic, "_collect_candidates", side_effect=lambda *a, **k: next(groups)), \
                patch.object(academic, "find_retracted", side_effect=lambda *a, **k: set(item["retracted"])), \
                patch.object(academic, "fetch_article_content", side_effect=lambda a, *x, **k: item["contents"].get(a["id"], [])), \
                patch("urllib.request.urlopen", side_effect=AssertionError("a medição não pode usar a internet")):
            live = academic.live_multi_search_and_prepare_context(item["pergunta"], local_rag=rag)["chunks"]
            found = {
                "ao vivo + acervo": live,
                "só acervo": academic.search_library_by_topic(rag, item["plan"]),
                "só acervo, sem planejador": academic.search_library_by_topic(rag, rules),
            }
        expected = EXPECTED.get(item["id"])
        if expected:
            for name, chunks in found.items():
                positions[name].append(position(chunks, expected))
        rows.append({"id": item["id"], "pergunta": item["pergunta"], "fontes": {
            name: [{"titulo": c.get("title") or c.get("source"), "base": c.get("repo_badge"), "parte": c.get("page"),
                    "inicio": c["text"][:160]} for c in chunks] for name, chunks in found.items()}})

    print(f"\n== {label} ==")
    for name, pos in positions.items():
        hits = sum(1 for p in pos if p)
        mrr = sum(1 / p for p in pos if p) / max(1, len(pos))
        print(f"{name:28} fonte esperada: {hits}/{len(pos)} | MRR: {mrr:.2f} | posições: {pos}")
    print("trechos por pergunta:", {n: round(sum(len(r['fontes'][n]) for r in rows) / len(rows), 1) for n in positions})
    path = os.path.join(OUT, f"busca_{label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"posicoes": positions, "perguntas": rows}, f, ensure_ascii=False, indent=1)
    print("Detalhes:", path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["gravar", "medir"])
    ap.add_argument("--nome", default="atual", help="nome do resultado (ex.: antes, depois)")
    ap.add_argument("--manter-resumos-criados", action="store_true", help="repete o erro antigo, só para comparar")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.action == "gravar":
        record()
    else:
        measure(args.nome, args.manter_resumos_criados)
