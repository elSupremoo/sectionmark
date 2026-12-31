"""Prepares a paragraph for display: its place in the hierarchy, and the quote marked in it."""

from __future__ import annotations

from dataclasses import dataclass, field

from sectionmark.check import locate
from sectionmark.nodes import Node
from sectionmark.store import Store

ROWS_AROUND = 5
MANY_ROWS = 40


@dataclass
class Piece:
    text: str
    heading: bool = False
    marked: bool = False


@dataclass
class Marker:
    id: str
    label: str
    current: bool = False


@dataclass
class Level:
    """One step of the ladder: the paragraphs side by side at this depth, and the chosen one."""

    node: Node
    markers: list[Marker]
    pieces: list[Piece] = field(default_factory=list)
    table: Table | None = None


@dataclass
class Table:
    caption: str
    header: list[str]
    rows: list[tuple[list[str], bool]]
    hidden: int = 0


@dataclass
class Place:
    section: Node | None
    levels: list[Level]
    below: list[Level]
    node: Node


def label(node: Node) -> str:
    """What sets a paragraph apart from its siblings: "(c)", "Table Z-1", a defined term."""
    if node.kind == "section":
        return node.id
    if node.kind == "definition":
        return node.term
    if node.kind == "paragraph":
        return node.id[node.id.rindex("(") :]
    return node.id.removeprefix(node.parent or "").removeprefix(node.section).strip()


def pieces(node: Node, quote: str = "") -> list[Piece]:
    """The text cut where the heading ends and where the quoted words begin and end."""
    text = node.full_text
    head = len(node.heading) if text.startswith(node.heading) else 0
    span = locate(quote, text) if quote else None
    cuts = sorted({0, head, len(text), *(span or ())})
    return [Piece(text[a:b], b <= head, span is not None and span[0] <= a and b <= span[1])
            for a, b in zip(cuts, cuts[1:], strict=False)]


def table(node: Node, quote: str = "", everything: bool = False) -> Table:
    header, *lines = node.text.split("\n")
    rows = [(line.split(" | "), bool(quote) and locate(quote, line) is not None)
            for line in lines]
    hidden = 0
    if len(rows) > MANY_ROWS and not everything:
        first = next((i for i, (_, marked) in enumerate(rows) if marked), ROWS_AROUND)
        kept = rows[max(0, first - ROWS_AROUND) : first + ROWS_AROUND + 1]
        rows, hidden = kept, len(rows) - len(kept)
    return Table(node.heading or label(node), header.split(" | "), rows, hidden)


def place(store: Store, node: Node, quote: str = "", everything: bool = False) -> Place:
    path = [*store.ancestors(node), node]
    levels = []
    for step in path:
        if step.kind == "section":
            continue
        same = [step]
        if step.kind == "paragraph" and step.parent:
            same = [s for s in store.children(step.parent) if s.kind == "paragraph"]
        level = Level(step, [Marker(s.id, label(s), s.id == step.id) for s in same])
        _fill(level, quote if step is node else "", everything)
        levels.append(level)
    below = []
    for child in store.children(node.id):
        level = Level(child, [Marker(child.id, label(child))])
        _fill(level, quote, everything)
        below.append(level)
    section = path[0] if path[0].kind == "section" else None
    return Place(section, levels, below, node)


def _fill(level: Level, quote: str, everything: bool) -> None:
    if level.node.kind == "table":
        level.table = table(level.node, quote, everything)
    else:
        level.pieces = pieces(level.node, quote)
