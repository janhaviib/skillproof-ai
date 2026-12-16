"""Run the evals: uv run python -m app.evals {search,extraction,agent,all} [--json PATH]

`all` runs search and extraction (no LLM needed). `agent` calls the configured LLM: about
30 requests, a few minutes on Groq's free tier.
"""

import argparse
import json
import sys
from typing import Any

from app.ai.embeddings.embedder import get_embedder
from app.db.errors import friendly_db_errors
from app.db.session import SessionLocal
from app.evals import extraction_eval, search_eval
from app.integrations.llm.base import LLMError


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(v: Any) -> str:
        return f"{v:.3f}" if isinstance(v, float) else str(v)

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def run_search() -> dict[str, Any]:
    with friendly_db_errors(), SessionLocal() as db:
        result = search_eval.evaluate(db, get_embedder())
    print(f"\nSearch relevance ({result['queries']} labelled queries, top 10)\n")
    metrics = ["P@10", "NDCG@10", "MRR@10", "failed (NDCG<0.3)", "judged@10"]
    rows = [
        [mode, *[s[m] for m in metrics], f"{s['p50_ms']:.0f}"]
        for mode, s in result["modes"].items()
    ]
    print(_table(["mode", *metrics, "p50 ms"], rows))
    print("\nHybrid with a weight on the keyword list (1.0 = the app today)\n")
    cols = ["keyword_weight", "NDCG@10", "failed (NDCG<0.3)", "judged@10"]
    print(_table(cols, [[r[c] for c in cols] for r in result["fusion_ablation"]]))
    return result


def run_extraction() -> dict[str, Any]:
    result = extraction_eval.evaluate()
    print(f"\nJob-skill extraction ({result['postings']} labelled postings)\n")
    rows = [[k, *v.values()] for k, v in result["scores"].items()]
    print(_table(["what", "precision", "recall", "F1"], rows))
    print(f"\nRequired vs. preferred right for {result['importance_accuracy']:.0%} of found skills")
    for p in result["per_posting"]:
        if p["false_positives"] or p["missed"] or p["wrong_importance"]:
            print(
                f"  {p['title'][:50]}: extra {p['false_positives']}, missed {p['missed']}, "
                f"wrong importance {p['wrong_importance']}"
            )
    return result


def run_agent(login: str | None) -> dict[str, Any]:
    from app.evals import agent_eval

    result = agent_eval.evaluate(login)
    print(f"\nCareer agent ({result['scenarios']} scenarios, model {result['model']})\n")
    print(_table(["metric", "value"], [[k, v] for k, v in result["summary"].items()]))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["search", "extraction", "agent", "all"])
    parser.add_argument("--json", metavar="PATH", help="also write the full results here")
    parser.add_argument("--login", help="agent: profile to chat as (default: latest analysed)")
    args = parser.parse_args()
    suites = ["search", "extraction"] if args.suite == "all" else [args.suite]
    out: dict[str, Any] = {}
    runners = {
        "search": run_search,
        "extraction": run_extraction,
        "agent": lambda: run_agent(args.login),
    }
    try:
        for suite in suites:
            out[suite] = runners[suite]()
    except LLMError as exc:
        sys.exit(f"LLM unavailable: {exc}")
    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f, indent=1, default=str)


if __name__ == "__main__":
    main()
