"""Ranking and set metrics. Pure functions, tested in tests/test_evals.py."""

import math
from collections.abc import Sequence


def precision_at_k(grades: Sequence[int], k: int) -> float:
    """Share of the top k that is relevant (grade >= 1). Missing positions count as misses."""
    return sum(1 for g in grades[:k] if g >= 1) / k


def dcg(grades: Sequence[int]) -> float:
    return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(grades))


def ndcg_at_k(grades: Sequence[int], all_grades: Sequence[int], k: int) -> float:
    """Graded NDCG. The ideal ranking uses every judged job for the query, not just the ones
    this system returned, so a system that misses good jobs is penalised."""
    ideal = dcg(sorted(all_grades, reverse=True)[:k])
    return dcg(grades[:k]) / ideal if ideal else 0.0


def reciprocal_rank(grades: Sequence[int], k: int) -> float:
    for i, g in enumerate(grades[:k]):
        if g >= 1:
            return 1 / (i + 1)
    return 0.0


def precision_recall_f1(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    """From counts, so it can be micro-averaged over many postings. Nothing predicted and
    nothing expected is a perfect score, not a division by zero."""
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f1
