"""The eval code itself: metrics, label files, and the agent scenario runner.

The extraction eval doubles as a regression test: if a change to the rules makes the
extractor worse on the labelled postings, CI fails here.
"""

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder
from app.evals import agent_eval, extraction_eval, search_eval
from app.evals.metrics import ndcg_at_k, precision_at_k, precision_recall_f1, reciprocal_rank
from app.evals.search_eval import weighted_fusion
from app.integrations.llm.base import ChatTurn, LLMUsage
from app.models.agent import AgentConversation, AgentMemory
from tests.test_agent import _octo
from tests.test_matching import world  # noqa: F401

# ---------- metrics ----------


def test_ranking_metrics() -> None:
    assert precision_at_k([2, 0, 1], 3) == pytest.approx(2 / 3)
    assert precision_at_k([2], 10) == 0.1  # missing positions are misses
    judged = [2, 1, 0, 0]
    assert ndcg_at_k([2, 1, 0], judged, 3) == pytest.approx(1.0)
    assert ndcg_at_k([0, 1, 2], judged, 3) < ndcg_at_k([1, 2, 0], judged, 3) < 1.0
    assert ndcg_at_k([0, 0], [0, 0], 2) == 0.0
    assert reciprocal_rank([0, 0, 1], 10) == pytest.approx(1 / 3)
    assert reciprocal_rank([0, 0], 10) == 0.0


def test_precision_recall_f1_edge_cases() -> None:
    assert precision_recall_f1(0, 0, 0) == (1.0, 1.0, 1.0)  # nothing to find, nothing found
    assert precision_recall_f1(0, 2, 0)[0] == 0.0
    p, r, f1 = precision_recall_f1(3, 1, 1)
    assert (p, r, f1) == (0.75, 0.75, 0.75)


def test_weighted_fusion() -> None:
    keyword, semantic = ["a", "b", "c"], ["c", "d", "a"]
    assert weighted_fusion(keyword, semantic, 0.0)[:3] == ["c", "d", "a"]
    fused = weighted_fusion(keyword, semantic, 1.0)
    assert fused[:2] == ["a", "c"]  # in both lists, ranked by summed reciprocal ranks
    assert set(fused) == {"a", "b", "c", "d"}


# ---------- labelled data ----------


def test_search_labels_cover_every_query() -> None:
    labels = search_eval.load_labels()
    for q in search_eval.load_queries():
        grades = labels[q["id"]]
        assert len(grades) >= 10, q["id"]
        assert set(grades.values()) <= {0, 1, 2}
        assert all(":" in key for key in grades)  # source:external_id, same on every machine


def test_extractor_holds_its_measured_quality() -> None:
    """Measured on Day 6: F1 0.95. Fail if a rules change drops it noticeably."""
    result = extraction_eval.evaluate()
    assert result["postings"] >= 10
    assert result["scores"]["skills (micro-averaged)"]["F1"] >= 0.9
    assert result["importance_accuracy"] >= 0.85


# ---------- agent scenarios ----------


class PolicyChat:
    """A fake model with a fixed policy: pick a tool from keywords, then answer citing the
    first job the tool returned (plus one made-up ID in one scenario)."""

    model = "fake-model"

    def chat(self, *, system: str, tools: Any, messages: list[dict[str, Any]]) -> ChatTurn:
        last = messages[-1]["content"]
        if isinstance(last, list) and any(b.get("type") == "tool_result" for b in last):
            result = json.loads(next(b for b in last if b.get("type") == "tool_result")["content"])
            jobs = result.get("matches") or result.get("results") or []
            cite = f" [job:{jobs[0]['job_id']}]" if jobs else ""
            return self._turn([{"type": "text", "text": f"Here you go.{cite}"}], "end_turn")
        text = last if isinstance(last, str) else " ".join(b.get("text", "") for b in last)
        text = text.strip().split("\n\n")[-1]  # the question, after the per-user context
        if "internships" in text:
            return self._call("match_jobs", {"level": "intern"})
        if "India" in text:
            return self._call("match_jobs", {"level": "intern", "country": "India"})
        if "Please remember" in text:
            return self._call("remember", {"fact": "Wants remote roles only"})
        reply = f"I can help with jobs. [job:{uuid.uuid4()}]" if "Hi" in text else "Sure."
        return self._turn([{"type": "text", "text": reply}], "end_turn")

    def _call(self, name: str, tool_input: dict[str, Any]) -> ChatTurn:
        block = {"type": "tool_use", "id": f"tu_{uuid.uuid4().hex[:8]}", "name": name}
        return self._turn([{**block, "input": tool_input}], "tool_use")

    @staticmethod
    def _turn(content: list[dict[str, Any]], stop: str) -> ChatTurn:
        return ChatTurn(content=content, stop_reason=stop, usage=LLMUsage("fake-model", 10, 5))


def test_agent_scenarios_are_scored_and_cleaned_up(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    rows = agent_eval.run_scenarios(db, _octo(db), PolicyChat(), world)
    by_id = {r["id"]: r for r in rows}

    assert by_id["a01"]["tools_ok"] and by_id["a01"]["called"] == ["match_jobs"]
    assert by_id["a07"]["args_ok"] is True  # country=India was passed
    assert by_id["a06"]["tools_ok"]  # remember
    assert not by_id["a02"]["tools_ok"]  # needed skill_gaps, called nothing
    assert by_id["a10"]["tools_ok"]  # off-topic: no tools is right
    assert by_id["a09"]["unverified"] == 1  # the made-up job ID is caught

    for r in rows:
        r["seconds"] = 0.1
    summary = agent_eval.summarise(rows)
    assert 0 < summary["tool-choice accuracy"] < 1
    assert summary["unverified-citation rate"] > 0

    # Nothing the eval created is left behind.
    assert db.scalar(select(func.count()).select_from(AgentConversation)) == 0
    assert db.scalar(select(func.count()).select_from(AgentMemory)) == 0
