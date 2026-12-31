"""The question set and its split.

Each line of eval/questions.jsonl has a question and the paragraphs that answer it:

  expected  paragraphs a complete answer must cite, all of them
  also_ok   paragraphs that support the answer but are not needed
  facts     words the answer must contain; each entry is a list of alternatives
  kind      direct, near_miss, definition, table, multi, citation or outside

"outside" questions have no answer in Part 1910. The right response is to say so.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sectionmark import citation
from sectionmark.store import Store

DEV_SHARE = 0.4


@dataclass
class Question:
    id: str
    split: str
    kind: str
    question: str
    expected: list[str] = field(default_factory=list)
    also_ok: list[str] = field(default_factory=list)
    facts: list[list[str]] = field(default_factory=list)
    note: str = ""


def split_of(question: str, expected: list[str]) -> str:
    """Development or test, decided by a hash and not by a person.

    The hash is taken over the section number, so questions about one section always land on
    the same side. Tuning on one of them cannot then help with another in the test half.
    """
    group = citation.section_of(expected[0]) if expected else question
    share = int(hashlib.sha256(group.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "dev" if share < DEV_SHARE else "test"


def load(path: str | Path, split: str | None = None) -> list[Question]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    questions = [Question(**json.loads(line)) for line in lines if line.strip()]
    return [q for q in questions if split in (None, q.split)]


def save(path: str | Path, questions: list[Question]) -> None:
    lines = (json.dumps(asdict(q), ensure_ascii=False) for q in questions)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def problems(questions: list[Question], store: Store) -> list[str]:
    """What a script can check: that the citations exist and that the text has the facts."""
    found = []
    for q in questions:
        if q.split != split_of(q.question, q.expected):
            found.append(f"{q.id}: wrong split")
        if (q.kind == "outside") != (not q.expected):
            found.append(f"{q.id}: only questions of kind outside have no expected paragraph")
        text = ""
        for cite in q.expected + q.also_ok:
            node = store.get(cite)
            if node is None:
                found.append(f"{q.id}: {cite} does not exist")
            else:
                text += " " + node.full_text.lower()
        # "not required" and similar words are the answer in other words, so one match is enough.
        for fact in q.facts:
            if q.expected and not any(option.lower() in text for option in fact):
                found.append(f"{q.id}: none of {fact} is in the expected text")
    return found
