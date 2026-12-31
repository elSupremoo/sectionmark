"""Results as a JSON file with everything in it and a markdown table to read."""

from __future__ import annotations

import datetime
import hashlib
import json
import platform
import subprocess
from pathlib import Path


def conditions(questions_file: Path, meta: dict[str, str], **more) -> dict:
    """What a reader needs to know to run it again."""
    def git(*command: str) -> str:
        done = subprocess.run(["git", *command], capture_output=True, text=True)
        return done.stdout.strip() if done.returncode == 0 else ""

    return {
        "date": datetime.date.today().isoformat(),
        "commit": git("rev-parse", "--short", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")),
        "questions_sha256": hashlib.sha256(questions_file.read_bytes()).hexdigest()[:16],
        "index": meta,
        "python": platform.python_version(),
        **more,
    }


def cell(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}" if value <= 1 else f"{value:.1f}"
    return str(value)


def table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def retrieval_markdown(report: dict) -> str:
    modes = report["modes"]
    columns = list(next(iter(modes.values())))
    kinds = report["by_kind"]
    return "\n\n".join([
        f"Retrieval, {report['split']} split, {report['questions']} questions. "
        f"Commit {report['conditions']['commit']}, {report['conditions']['date']}.",
        table(["mode", *columns], [[mode, *scores.values()] for mode, scores in modes.items()]),
        "recall@10 by kind of question:",
        table(["kind", "questions", *modes],
              [[kind, v["questions"], *(v[m] for m in modes)] for kind, v in kinds.items()]),
    ]) + "\n"


def answers_markdown(report: dict) -> str:
    summary = report["summary"]
    plain = {k: v for k, v in summary.items() if not isinstance(v, dict)}
    reasons = summary["rejection_reasons"] or {"none": 0}
    shown = ["answered", "right", "facts", "citation_precision", "citation_recall",
             "wrongly_refused", "correctly_refused", "first_draft_rejected"]
    return "\n\n".join([
        f"Answers, {report['split']} split, {report['questions']} questions, "
        f"{report['conditions']['model']}, search mode {report['conditions']['search_mode']}, "
        f"second reading {'on' if report['conditions']['second_reading'] else 'off'}. "
        f"Commit {report['conditions']['commit']}, {report['conditions']['date']}.",
        table(["measure", "value"], [[k, v] for k, v in plain.items()]),
        "Least free memory while it ran: " + ", ".join(
            f"{kind} {free:.1f} GB" for kind, free in report["least_free_gb"].items()) + ".",
        "Why the checker rejected drafts:",
        table(["problem", "times"], [[k, v] for k, v in reasons.items()]),
        "By kind of question:",
        table(["kind", "questions", *shown],
              [[kind, v["answerable"] + v["outside"], *(v[k] for k in shown)]
               for kind, v in report["by_kind"].items()]),
    ]) + "\n"


def write(folder: str | Path, name: str, report: dict, markdown: str) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{name}.json"
    target.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                      newline="\n")
    (folder / f"{name}.md").write_text(markdown, encoding="utf-8", newline="\n")
    return target
