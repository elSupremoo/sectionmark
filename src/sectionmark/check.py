"""The checker. Plain code decides whether an answer may be shown.

A model can cite a paragraph that does not exist, cite a real one it never
opened, or put words in quotation marks that the regulation does not contain.
Each of these can be tested without asking a model, so it is tested here, and an
answer that fails is not shown.

What this cannot test: whether a statement follows from the words it quotes.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Container
from dataclasses import dataclass, field

from sectionmark import citation
from sectionmark.store import Store

MIN_QUOTE_WORDS = 3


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


def normalise(text: str) -> str:
    """Typography, spacing and letter case do not make two quotes different."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014\u2044\u2212",
                                        "''\"\"--/-"))
    return re.sub(r"\s+", " ", text).strip().casefold()


def quote_in(quote: str, text: str) -> bool:
    return normalise(quote).strip(" .,;:\"'") in normalise(text)


def check_quote(c: Quote, opened: Container[str] | None, store: Store) -> str | None:
    """What is wrong with one citation, or None. Pass opened=None if nobody kept track."""
    node_id = citation.parse(c.citation)
    node = store.resolve(node_id) if node_id else None
    if node is None:
        return f'"{c.citation}" is not a paragraph of Part 1910.'
    if opened is not None and node.id not in opened:
        return f"{node.id} was not opened. Open it before citing it."
    if len(re.findall(r"\w+", c.quote)) < MIN_QUOTE_WORDS:
        return f"the quote from {node.id} is too short to check."
    if not quote_in(c.quote, node.full_text):
        return (f'"{c.quote}" is not in the text of {node.id}. Copy one unbroken passage from '
                "that paragraph.")
    return None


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
