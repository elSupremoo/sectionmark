"""What is searched: every paragraph, together with the headings it sits under.

A paragraph such as "(ii) Making all reasonable efforts to contact the
authorized employee" says little on its own. Its passage therefore carries the
section title, the headings above it and, inside a list, the sentence that
introduces the list. Search reads the passage. Answers quote only the paragraph.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from sectionmark.nodes import Node

MAX_WORDS = 220  # the embedding model reads 512 tokens
TABLE_ROWS = 12


@dataclass(frozen=True)
class Passage:
    node_id: str
    seq: int
    context: str
    body: str


def _lead_in(text: str) -> str:
    """The last sentence of a paragraph that introduces a list."""
    if not text.rstrip().endswith((":", "\u2014")):
        return ""
    sentence = re.split(r"(?<=[.;]) (?=[A-Z])", text.strip())[-1]
    return " ".join(sentence.split()[-40:])


def _chunks(node: Node) -> Iterator[str]:
    if node.kind == "table":
        lines = node.text.split("\n")
        if len(lines) <= TABLE_ROWS + 1:
            yield node.text
            return
        for start in range(1, len(lines), TABLE_ROWS):
            yield "\n".join([lines[0], *lines[start : start + TABLE_ROWS]])
        return
    words: list[str] = []
    for sentence in re.split(r"(?<=[.;:]) ", node.text):
        new = sentence.split()
        if words and len(words) + len(new) > MAX_WORDS:
            yield " ".join(words)
            words = []
        words += new
    if words:
        yield " ".join(words)


def passages(nodes: list[Node]) -> Iterator[Passage]:
    by_id = {n.id: n for n in nodes}
    for node in nodes:
        if node.reserved or not (node.text or node.kind == "appendix"):
            continue  # a heading alone is found through the paragraphs under it
        trail: list[str] = []
        parent = by_id.get(node.parent or "")
        if parent and (lead := _lead_in(parent.text)):
            trail.append(lead)
        while parent:
            if parent.heading:
                trail.append(parent.heading.rstrip("."))
            parent = by_id.get(parent.parent or "")
        if not trail and node.kind == "appendix":
            trail.append(node.subpart)
        context = " > ".join(reversed(trail))
        for seq, chunk in enumerate(_chunks(node) if node.text else [""]):
            body = f"{node.heading} {chunk}".strip()
            yield Passage(node.id, seq, context, body)
