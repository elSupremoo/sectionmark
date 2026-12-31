"""How good the answers are: citations, facts, refusals, checker rejections and time."""

from __future__ import annotations

import json
import re
import statistics
import time
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

from sectionmark.answer import Answer, Answerer
from sectionmark.check import normalise
from sectionmark.evaluate.questions import Question
from sectionmark.evaluate.retrieval import percentile, same_branch
from sectionmark.providers import ProviderDown


def has_fact(options: list[str], text: str) -> bool:
    """One of the options is in the text, as a whole word: "5" is not in "50" or "1.5"."""
    text = normalise(text)
    return any(re.search(rf"(?<![\w.,]){re.escape(normalise(o))}(?![\d]|[.,]\d)", text)
               for o in options)


def score(question: Question, answer: Answer) -> dict:
    """Numbers for one answer. Citations are compared strictly and by branch."""
    text = " ".join(s.text for s in answer.statements)
    cited = list(dict.fromkeys(c.citation for s in answer.statements for c in s.citations))
    row = {
        "id": question.id, "kind": question.kind, "question": question.question,
        "status": answer.status, "expected": question.expected, "cited": cited,
        "statements": [s.text for s in answer.statements], "reason": answer.reason,
        "rejections": answer.rejections, "steps": [f"{s.tool}: {s.summary}" for s in answer.steps],
        "seconds": answer.seconds, "tokens_in": answer.tokens_in, "tokens_out": answer.tokens_out,
        "repeated": answer.repeated,
    }
    if question.expected and answer.status == "answered":
        fine = question.expected + question.also_ok
        row["precision"] = statistics.fmean(c in fine for c in cited)
        row["recall"] = statistics.fmean(e in cited for e in question.expected)
        row["branch_precision"] = statistics.fmean(
            any(same_branch(c, f) for f in fine) for c in cited)
        row["branch_recall"] = statistics.fmean(
            any(same_branch(c, e) for c in cited) for e in question.expected)
        row["facts"] = all(has_fact(options, text) for options in question.facts)
        row["right"] = row["facts"] and any(same_branch(c, f) for c in cited for f in fine)
    return row


def _mean(rows: Iterable[dict], key: str) -> float | None:
    values = [r[key] for r in rows if key in r]
    return statistics.fmean(values) if values else None


REASONS = {  # words in the checker's message: name in the report. The first that fits counts.
    "Second reading": "second reading objected",
    "is not a paragraph": "paragraph does not exist",
    "was not opened": "paragraph was not opened",
    "is not in the text": "quote is not in the paragraph",
    "too short": "quote too short",
    "no citation": "no citation",
}


def _reason(problem: str) -> str:
    return next((name for words, name in REASONS.items() if words in problem), "other")


def summarise(rows: list[dict]) -> dict:
    """Precision, recall and facts are over the questions that got an answer.

    `right` is over all answerable questions, so a refusal or a rejected answer counts against
    it. An answer is right if it has the facts and cites a paragraph that supports them.
    """
    inside = [r for r in rows if r["kind"] != "outside"]
    outside = [r for r in rows if r["kind"] == "outside"]
    answered = [r for r in inside if r["status"] == "answered"]
    seconds = [r["seconds"] for r in rows]
    drafts = [problems for r in rows for problems in r["rejections"]]

    def share(part: list, whole: list) -> float | None:
        return len(part) / len(whole) if whole else None

    return {
        "answerable": len(inside),
        "outside": len(outside),
        "answered": share(answered, inside),
        "right": share([r for r in answered if r["right"]], inside),
        "facts": _mean(answered, "facts"),
        "citation_precision": _mean(answered, "precision"),
        "citation_recall": _mean(answered, "recall"),
        "branch_precision": _mean(answered, "branch_precision"),
        "branch_recall": _mean(answered, "branch_recall"),
        "wrongly_refused": share([r for r in inside if r["status"] == "not_covered"], inside),
        "correctly_refused": share([r for r in outside if r["status"] == "not_covered"], outside),
        "answered_but_outside": share([r for r in outside if r["status"] == "answered"], outside),
        "first_draft_rejected": share([r for r in rows if r["rejections"]], rows),
        "ended_rejected": share([r for r in rows if r["status"] == "rejected"], rows),
        "failed": share([r for r in rows if r["status"] == "failed"], rows),
        "rejected_drafts": len(drafts),
        "rejection_reasons": dict(Counter(_reason(p) for d in drafts for p in d).most_common()),
        "median_seconds": statistics.median(seconds),
        "p95_seconds": percentile(seconds, 0.95),
        "median_tokens_in": statistics.median(r["tokens_in"] for r in rows),
        "repeated_requests": sum(r["repeated"] for r in rows),
        "median_tool_calls": statistics.median(len(r["steps"]) for r in rows),
    }


class Journal:
    """Rows written to disk one by one, so that a run that stops can go on where it was.

    The first line says what the run was: model, settings, questions, code. Rows from a run
    under other conditions are never mixed in.
    """

    def __init__(self, path: Path, conditions: dict):
        self.path, self.conditions = path, conditions
        self.rows: dict[str, dict] = {}
        if path.exists():
            first, *lines = path.read_text(encoding="utf-8").splitlines() or [""]
            if first and self._setup(json.loads(first)) != self._setup(conditions):
                raise ValueError(f"{path} belongs to a run under other conditions. Delete it to "
                                 "start again.")
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:  # the line being written when the run stopped
                    continue
                self.rows[row["id"]] = row
        path.parent.mkdir(parents=True, exist_ok=True)
        whole = [json.dumps(r, ensure_ascii=False) for r in (conditions, *self.rows.values())]
        path.write_text("\n".join(whole) + "\n", encoding="utf-8", newline="\n")

    @staticmethod
    def _setup(conditions: dict) -> dict:
        return {k: v for k, v in conditions.items() if k != "date"}  # a run may pass midnight

    def add(self, row: dict) -> None:
        self.rows[row["id"]] = row
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def evaluate(questions: list[Question], answerer: Answerer, journal: Journal | None = None,
             progress: Callable[[dict], None] = lambda row: None, restart_every: int = 0,
             pause: float = 0) -> dict:
    rows, asked = [], 0
    for q in questions:
        row = journal.rows.get(q.id) if journal else None
        if row is None:
            if asked:
                time.sleep(pause)  # lets other programs have the graphics card
            if restart_every and asked % restart_every == 0:
                answerer.provider.restart()  # not part of the time of any question
            asked += 1
            answer = answerer.ask(q.question)
            if answer.down:  # not the model's fault, so it is not a result
                raise ProviderDown(f"Stopped at {q.id}. {answer.reason} Run the same command "
                                   "again to go on from there.")
            row = score(q, answer)
            if journal:
                journal.add(row)
        rows.append(row)
        progress(row)
    kinds = {kind: summarise([r for r in rows if r["kind"] == kind])
             for kind in dict.fromkeys(q.kind for q in questions)}
    return {"questions": len(rows), "summary": summarise(rows), "by_kind": kinds, "rows": rows}
