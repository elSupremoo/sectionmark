"""How well each search mode finds the paragraphs that answer a question."""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable, Iterable

from sectionmark.evaluate.questions import Question
from sectionmark.retrieve import MODES, Retriever

DEPTHS = (1, 5, 10, 20)


def same_branch(a: str, b: str) -> bool:
    """One is the other, or holds it. Opening a paragraph also shows what is above and below."""
    return a == b or a.startswith(b + "(") or b.startswith(a + "(")


def recall(expected: Iterable[str], found: list[str], k: int,
           match: Callable[[str, str], bool] = str.__eq__) -> float:
    expected = list(expected)
    return sum(any(match(f, e) for f in found[:k]) for e in expected) / len(expected)


def reciprocal_rank(expected: Iterable[str], found: list[str]) -> float:
    expected = set(expected)
    return next((1 / rank for rank, f in enumerate(found, 1) if f in expected), 0.0)


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def scored(questions: list[Question]) -> list[Question]:
    """Questions that name their paragraph skip the ranking, so they would flatter every mode."""
    return [q for q in questions if q.expected and q.kind != "citation"]


def evaluate(questions: list[Question], retriever: Retriever,
             modes: Iterable[str] = MODES) -> dict:
    questions = scored(questions)
    depth = max(DEPTHS)
    report: dict = {"questions": len(questions), "modes": {}, "per_question": {}}
    retriever.search("warm up", depth)
    for mode in modes:
        rows, seconds = [], []
        for q in questions:
            start = time.perf_counter()
            found = [r.node.id for r in retriever.search(q.question, depth, mode)]
            seconds.append(time.perf_counter() - start)
            rows.append((q, found))
            ranks = report["per_question"].setdefault(q.id, {"question": q.question})
            ranks[mode] = [found.index(e) + 1 if e in found else None for e in q.expected]
        report["modes"][mode] = {
            **{f"recall@{k}": statistics.fmean(recall(q.expected, f, k) for q, f in rows)
               for k in DEPTHS},
            "branch_recall@10": statistics.fmean(
                recall(q.expected, f, 10, same_branch) for q, f in rows),
            "mrr@20": statistics.fmean(reciprocal_rank(q.expected, f) for q, f in rows),
            "median_ms": 1000 * statistics.median(seconds),
            "p95_ms": 1000 * percentile(seconds, 0.95),
        }
    return report


def by_kind(questions: list[Question], report: dict, k: int = 10) -> dict:
    """recall@k for each kind of question."""
    kinds: dict[str, dict] = {}
    for q in scored(questions):
        for mode in report["modes"]:
            ranks = report["per_question"][q.id][mode]
            share = sum(r is not None and r <= k for r in ranks) / len(ranks)
            kinds.setdefault(q.kind, {}).setdefault(mode, []).append(share)
    return {kind: {"questions": len(next(iter(modes.values()))),
                   **{m: statistics.fmean(v) for m, v in modes.items()}}
            for kind, modes in kinds.items()}
