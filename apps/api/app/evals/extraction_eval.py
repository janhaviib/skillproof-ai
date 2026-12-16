"""Job-skill extraction: what the rules extractor finds vs. hand labels.

Each labelled posting lists the catalogue skills a careful reader would say the job asks for,
and whether each is required or preferred. The text of each posting is stored with its labels,
so the eval doesn't depend on the job still being open.
"""

import json
from typing import Any

from app.evals.metrics import precision_recall_f1
from app.evals.search_eval import DATA
from app.modules.job_intelligence.skills import extract_job_skills


def load_postings() -> list[dict[str, Any]]:
    postings: list[dict[str, Any]] = json.loads((DATA / "job_skills_labels.json").read_text())
    return postings


def evaluate() -> dict[str, Any]:
    tp = fp = fn = 0
    importance_right = importance_total = 0
    per_posting = []
    for p in load_postings():
        found = {
            f.skill: f.importance
            for f in extract_job_skills(p["title"], p["description"], p["company"])
        }
        expected: dict[str, str] = p["expected"]
        hit = set(found) & set(expected)
        tp, fp, fn = tp + len(hit), fp + len(set(found) - hit), fn + len(set(expected) - hit)
        importance_total += len(hit)
        wrong_importance = sorted(s for s in hit if found[s] != expected[s])
        importance_right += len(hit) - len(wrong_importance)
        per_posting.append(
            {
                "key": p["key"],
                "title": p["title"],
                "false_positives": sorted(set(found) - hit),
                "missed": sorted(set(expected) - hit),
                "wrong_importance": wrong_importance,
            }
        )
    precision, recall, f1 = precision_recall_f1(tp, fp, fn)
    return {
        "postings": len(per_posting),
        "scores": {
            "skills (micro-averaged)": {"precision": precision, "recall": recall, "F1": f1},
        },
        "importance_accuracy": importance_right / importance_total if importance_total else 0.0,
        "per_posting": per_posting,
    }
