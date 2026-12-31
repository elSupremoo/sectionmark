"""What is searched: every paragraph, together with the headings it sits under.

A paragraph such as "(ii) Making all reasonable efforts to contact the
authorized employee" says little on its own. Its passage therefore carries the
section title, the headings above it and, inside a list, the sentence that
introduces the list. Search reads the passage. Answers quote only the paragraph.

A long table is one passage per row, with the column names written into the row:
"Substance: Acetone; ppm: 1000". Twelve rows to a passage hid the substance among others.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from sectionmark.nodes import Node

MAX_WORDS = 220  # the embedding model reads 512 tokens
SMALL_TABLE = 12  # rows; a longer table gets one passage for each row


@dataclass(frozen=True)
class Passage:
    node_id: str
    seq: int
    context: str
    body: str

    @property
    def full(self) -> str:
        return f"{self.context}\n{self.body}" if self.context else self.body


def _lead_in(text: str) -> str:
    """The last sentence of a paragraph that introduces a list."""
    if not text.rstrip().endswith((":", "\u2014")):
        return ""
    sentence = re.split(r"(?<=[.;]) (?=[A-Z])", text.strip())[-1]
    return " ".join(sentence.split()[-40:])


def _chunks(node: Node) -> Iterator[str]:
    if node.kind == "table":
        header, *rows = node.text.split("\n")
        if len(rows) <= SMALL_TABLE:
            yield node.text
            return
        labels = header.split(" | ")
        for row in rows:
            cells = zip(labels, row.split(" | "), strict=False)
            yield "; ".join(f"{label}: {cell}" for label, cell in cells if cell)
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


def passages(nodes: list[Node], context: bool = True) -> Iterator[Passage]:
    """With context=False, only the paragraphs themselves. It is there to be compared with."""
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
        above = " > ".join(reversed(trail)) if context else ""
        for seq, chunk in enumerate(_chunks(node) if node.text else [""]):
            body = f"{node.heading} {chunk}".strip()
            yield Passage(node.id, seq, above, body)
