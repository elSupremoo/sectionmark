"""The checker. Plain code decides whether an answer may be shown.

A model can cite a paragraph that does not exist, cite a real one it never
opened, or put words in quotation marks that the regulation does not contain.
Each of these can be tested without asking a model, so it is tested here, and an
answer that fails is not shown.

What this cannot test: whether a statement follows from the words it quotes.
That is left to the second reading, in reading.py.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Container
from dataclasses import dataclass, field

from sectionmark import citation
from sectionmark.nodes import Node
from sectionmark.store import Store

MIN_QUOTE_WORDS = 3
FIRST_WORDS = 5  # enough to tell which paragraph a changed quote was meant to come from


@dataclass
class Quote:
    citation: str
    quote: str


@dataclass
class Statement:
    text: str
    citations: list[Quote] = field(default_factory=list)


@dataclass
class Draft:
    """What the model submits."""

    answered: bool
    statements: list[Statement] = field(default_factory=list)
    reason: str = ""  # when the text does not answer the question


_SAME = str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014\u2044\u2212", "''\"\"--/-")


def _normal_form(text: str) -> tuple[str, list[int]]:
    """The text without differences in typography, spacing and letter case, and for each of
    its characters the position it came from."""
    out: list[str] = []
    origin: list[int] = []
    for position, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char).translate(_SAME).casefold():
            c = " " if c.isspace() else c
            if c == " " and (not out or out[-1] == " "):
                continue
            out.append(c)
            origin.append(position)
    return "".join(out), origin


def normalise(text: str) -> str:
    return _normal_form(text)[0].strip()


def locate(quote: str, text: str) -> tuple[int, int] | None:
    """Where a quote stands in a text, as (start, end). None if it is not there word for word."""
    wanted = normalise(quote).strip(" .,;:\"'")
    plain, origin = _normal_form(text)
    start = plain.find(wanted) if wanted else -1
    if start < 0:
        return None
    return origin[start], origin[start + len(wanted) - 1] + 1


def cited_node(c: Quote, store: Store) -> Node | None:
    """The paragraph a citation means.

    Definitions have no marker. The regulation's own way to cite one is by the paragraph that
    holds the list, 1910.134(b), so that is accepted and the quote tells which one is meant.
    """
    node_id = citation.parse(c.citation)
    node = store.resolve(node_id) if node_id else None
    if node and c.quote.strip() and locate(c.quote, node.full_text) is None:
        for child in store.children(node.id):
            if child.kind == "definition" and locate(c.quote, child.full_text):
                return child
    return node


def check_quote(c: Quote, opened: Container[str] | None, store: Store) -> str | None:
    """What is wrong with one citation, or None. Pass opened=None if nobody kept track."""
    node = cited_node(c, store)
    if node is None:
        return f'"{c.citation}" is not a paragraph of Part 1910.'
    if opened is not None and node.id not in opened:
        return f"{node.id} was not opened. Open it before citing it."
    if len(re.findall(r"\w+", c.quote)) < MIN_QUOTE_WORDS:
        return f"the quote from {node.id} is too short to check."
    if locate(c.quote, node.full_text) is None:
        problem = f'"{c.quote}" is not in the text of {node.id}.'
        if real := _near(c.quote, node, store):
            return f"{problem} It is in {real}. Open that paragraph and cite it."
        if similar := _near(" ".join(c.quote.split()[:FIRST_WORDS]), node, store):
            return f"{problem} {similar} begins like it. Open that paragraph and copy from it."
        return f"{problem} Copy one unbroken passage from that paragraph."
    return None


def _near(words: str, node: Node, store: Store) -> str | None:
    """The paragraph directly above or below this one that has the words."""
    around = [*store.children(node.id), *reversed(store.ancestors(node))]
    return next((n.id for n in around if locate(words, n.full_text)), None)


def check(draft: Draft, opened: Container[str], store: Store) -> list[str]:
    """Problems with a draft, worded so that the model can fix them. Empty means it passes."""
    if not draft.answered:
        return ["Do not add statements when answered is false."] if draft.statements else []
    if not draft.statements:
        return ["There are no statements. Add them, or set answered to false."]
    problems = []
    for number, statement in enumerate(draft.statements, start=1):
        where = f"Statement {number}"
        if not statement.text.strip():
            problems.append(f"{where} is empty.")
        if not statement.citations:
            problems.append(f"{where} has no citation.")
        for c in statement.citations:
            if problem := check_quote(c, opened, store):
                problems.append(f"{where}: {problem}")
    return problems
