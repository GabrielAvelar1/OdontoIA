"""
Avaliação do OdontoMind com perguntas-gabarito (seção de Resultados do TCC).

Roda o MESMO fluxo do app (busca → resposta → verificação de citações) para cada pergunta de
avaliacao/perguntas.json e mede:
  • acerto dos fatos-chave esperados (na resposta direta e na resposta inteira);
  • citações literais conferidas nas fontes;
  • nível de certeza declarado e origem da resposta (artigos / material didático / sem fonte);
  • uso da Biblioteca de Referência e tempos de busca e resposta.

Uso (na pasta do projeto):
  python avaliacao/run_eval.py                      # todas as perguntas, Gemini padrão
  python avaliacao/run_eval.py --limit 5            # só as 5 primeiras
  python avaliacao/run_eval.py --provider claude --model claude-opus-5-5 --key SUA_CHAVE
  python avaliacao/run_eval.py --mode acervo        # só acervo local (sem bases ao vivo)

Gera avaliacao/resultados/resultado_<data>.csv e relatorio_<data>.md.
Cada pergunta consome 2 chamadas de IA (planejador + resposta).
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import pipeline  # noqa: E402
from academic_search_service import AcademicSearchService  # noqa: E402
from citation_check import check_quotes, summarize  # noqa: E402
from llm_service import DEFAULT_GEMINI_MODEL, PROVIDERS, generate_answer  # noqa: E402
from rag_engine import OdontoRAG  # noqa: E402
from reference_library import ensure_reference_library  # noqa: E402
from usage_tracker import Quota  # noqa: E402
from ui import compute_basis, extract_confidence, limit_confidence, split_answer  # noqa: E402


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def fact_hits(text: str, facts) -> int:
    t = norm(text)
    return sum(1 for alternatives in facts if any(norm(a) in t for a in alternatives))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="gemini", choices=list(PROVIDERS))
    ap.add_argument("--model", default=None)
    ap.add_argument("--key", default=None, help="chave de API (obrigatória para todas, menos o Gemini)")
    ap.add_argument("--mode", default="live", choices=["live", "acervo"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ids", default="", help="ex.: 1,5,9")
    ap.add_argument("--pause", type=float, default=4.0, help="segundos entre perguntas (respeita a cota gratuita)")
    args = ap.parse_args()
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")

    model = args.model or (DEFAULT_GEMINI_MODEL if args.provider == "gemini" else next(iter(PROVIDERS[args.provider]["models"])))
    data = json.load(open(os.path.join(ROOT, "avaliacao", "perguntas.json"), encoding="utf-8"))
    questions = data["perguntas"]
    if args.ids:
        wanted = {int(x) for x in args.ids.split(",")}
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit:
        questions = questions[: args.limit]

    rag = OdontoRAG()
    academic = AcademicSearchService(rag.embedding_fn)
    ensure_reference_library(rag, academic)
    rag.refresh_retracted(academic)

    rows = []
    for n, q in enumerate(questions, 1):
        print(f"[{n}/{len(questions)}] {q['pergunta']}")
        quota = Quota()  # conta no total do site, sem bloquear a avaliação
        search = pipeline.search(q["pergunta"], args.mode, "all", None, args.key if args.provider == "gemini" else None, rag, academic, quota)
        t0 = time.time()
        result = generate_answer(q["pergunta"], search["chunks"], provider=args.provider, api_key=args.key, model_name=model, quota=quota)
        answer_s = round(time.time() - t0, 1)

        conf = extract_confidence(result["answer"])
        body = conf["body"]
        direct = split_answer(body)["direct"]
        basis = compute_basis(body, search["chunks"])
        checks = summarize(check_quotes(body, search["chunks"]))
        limited = limit_confidence(conf["level"], conf["reason"], basis, checks)
        n_facts = len(q["fatos"])
        refs_used = sum(1 for c in search["chunks"] if c.get("collection") == "referencia")
        row = {
            "id": q["id"], "area": q["area"], "pergunta": q["pergunta"],
            "fatos_esperados": n_facts,
            "fatos_na_resposta_direta": fact_hits(direct, q["fatos"]),
            "fatos_na_resposta": fact_hits(body, q["fatos"]),
            "acerto_completo": int(fact_hits(body, q["fatos"]) == n_facts),
            "certeza": limited["level"] or "não informada",
            "certeza_declarada_pela_ia": conf["level"] or "não informada",
            "origem": basis["title"],
            "sem_fonte": int(basis["kind"] == "none"),
            "citacoes_total": checks["total"], "citacoes_conferidas": checks["ok"],
            "citacoes_fonte_trocada": checks["wrong_source"], "citacoes_nao_encontradas": checks["missing"],
            "citacoes_alteradas": checks["altered"],
            "trechos_sem_fonte_resposta_direta": basis["unsourced_direct"],
            "trechos_sem_fonte_explicacao": basis["unsourced_rest"], "doses_sem_fonte": basis["unsourced_doses"],
            "trechos_biblioteca_referencia": refs_used, "trechos_total": len(search["chunks"]),
            "tempo_busca_s": search["seconds"], "tempo_resposta_s": answer_s,
            "modelo": result.get("model_used") or model,
            "erro": int(result["answer"].lstrip().startswith(("❌", "⚠️"))),
            "gabarito_validado": int(bool(q.get("validado"))),
            "resposta_direta": re.sub(r"\s+", " ", direct)[:600],
        }
        rows.append(row)
        print(f"    fatos {row['fatos_na_resposta']}/{n_facts} · certeza {row['certeza']} · citações {checks['ok']}/{checks['total']} · {row['modelo']} · {answer_s}s")
        if n < len(questions):
            time.sleep(args.pause)

    out_dir = os.path.join(ROOT, "avaliacao", "resultados")
    os.makedirs(out_dir, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    csv_path = os.path.join(out_dir, f"resultado_{stamp}_{args.provider}.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)

    ok_rows = [r for r in rows if not r["erro"]]
    total_facts = sum(r["fatos_esperados"] for r in ok_rows) or 1
    total_quotes = sum(r["citacoes_total"] for r in ok_rows) or 1
    pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "—"
    mean = lambda key: sum(r[key] for r in ok_rows) / max(1, len(ok_rows))
    levels = {lv: sum(1 for r in ok_rows if r["certeza"].lower() == lv.lower()) for lv in ("Alta", "Moderada", "Baixa")}
    report = f"""# Avaliação do OdontoMind — {dt.datetime.now():%d/%m/%Y %H:%M}

- **IA:** {args.provider} · `{model}` · **Modo de busca:** {args.mode}
- **Perguntas:** {len(rows)} ({len(rows) - len(ok_rows)} com erro de IA/cota, fora das médias)
- **Gabaritos validados pelo orientador:** {sum(r['gabarito_validado'] for r in rows)} de {len(rows)}

| Métrica | Resultado |
|---|---|
| Fatos-chave presentes na resposta | {pct(sum(r['fatos_na_resposta'] for r in ok_rows), total_facts)} |
| Fatos-chave já na **resposta direta** | {pct(sum(r['fatos_na_resposta_direta'] for r in ok_rows), total_facts)} |
| Perguntas com todos os fatos | {pct(sum(r['acerto_completo'] for r in ok_rows), len(ok_rows))} |
| Citações literais conferidas na fonte | {pct(sum(r['citacoes_conferidas'] for r in ok_rows), total_quotes)} |
| Citações não encontradas (possível alucinação) | {pct(sum(r['citacoes_nao_encontradas'] for r in ok_rows), total_quotes)} |
| Citações com diferenças que podem mudar o sentido | {pct(sum(r['citacoes_alteradas'] for r in ok_rows), total_quotes)} |
| Respostas sem nenhuma fonte citada | {pct(sum(r['sem_fonte'] for r in ok_rows), len(ok_rows))} |
| Certeza da resposta direta: Alta / Moderada / Baixa | {levels['Alta']} / {levels['Moderada']} / {levels['Baixa']} |
| Perguntas que usaram a Biblioteca de Referência | {pct(sum(1 for r in ok_rows if r['trechos_biblioteca_referencia']), len(ok_rows))} |
| Tempo médio de busca / resposta | {mean('tempo_busca_s'):.1f} s / {mean('tempo_resposta_s'):.1f} s |

## Por pergunta

| # | Área | Fatos | Certeza | Citações | Origem |
|---|---|---|---|---|---|
""" + "\n".join(
        f"| {r['id']} | {r['area']} | {r['fatos_na_resposta']}/{r['fatos_esperados']} | {r['certeza']} | "
        f"{r['citacoes_conferidas']}/{r['citacoes_total']} | {r['origem']} |" for r in rows
    ) + "\n\n> Os fatos-chave são verificados por correspondência de termos; leia as respostas no CSV antes de concluir.\n"
    md_path = os.path.join(out_dir, f"relatorio_{stamp}_{args.provider}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"\nCSV: {csv_path}\nRelatório: {md_path}")


if __name__ == "__main__":
    main()
