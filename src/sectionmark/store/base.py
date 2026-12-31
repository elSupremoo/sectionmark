from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import NamedTuple

import numpy as np

from sectionmark.nodes import Node
from sectionmark.passages import Passage

STOPWORDS = frozenset(
    """a an and any are as at be been by can could did do does for from had has have how i if in
    into is it its may me must my need of on or our shall should so than that the their them then
    there these they this to under was we were what when where which who why will with would you
    your""".split()  # noqa: SIM905
)


class Hit(NamedTuple):
    node_id: str
    seq: int  # which passage of the node matched
    score: float


def search_words(query: str) -> list[str]:
    """The words of a question that are worth searching for."""
    words = re.findall(r"\w+", query.lower())
    return list(dict.fromkeys(w for w in words if w not in STOPWORDS)) or words


def term_keys(term: str) -> list[str]:
    """Ways a defined term may be asked for: 'Permit space (PS) or space' has three."""
    variants = [term, re.sub(r"\([^)]*\)", " ", term), *re.findall(r"\(([^)]+)\)", term)]
    variants += [part for v in variants[:2] for part in re.split(r"\s+or\s+", v)]
    keys = (" ".join(re.findall(r"\w+", v.lower())) for v in variants)
    return list(dict.fromkeys(k for k in keys if k))


class Store(ABC):
    """Where the regulation lives. SQLite and PostgreSQL implement the same few reads."""

    @abstractmethod
    def build(self, nodes: list[Node], passages: list[Passage], vectors: np.ndarray,
              meta: dict[str, str]) -> None: ...

    @abstractmethod
    def meta(self) -> dict[str, str]: ...

    @abstractmethod
    def get(self, node_id: str) -> Node | None: ...

    @abstractmethod
    def children(self, node_id: str) -> list[Node]: ...

    @abstractmethod
    def sections(self) -> list[Node]: ...

    @abstractmethod
    def defined(self, key: str) -> list[Node]:
        """Definitions whose term has this key (see term_keys)."""

    @abstractmethod
    def passage(self, node_id: str, seq: int) -> Passage: ...

    @abstractmethod
    def match_text(self, query: str, limit: int) -> list[Hit]: ...

    @abstractmethod
    def match_vector(self, vector: np.ndarray, limit: int) -> list[Hit]: ...

    @abstractmethod
    def close(self) -> None: ...

    def ancestors(self, node: Node) -> list[Node]:
        """From the section down to the parent."""
        out: list[Node] = []
        parent = self.get(node.parent) if node.parent else None
        while parent:
            out.append(parent)
            parent = self.get(parent.parent) if parent.parent else None
        return out[::-1]

    def resolve(self, node_id: str) -> Node | None:
        """The node for a citation, allowing for lists that run inside a paragraph.

        1910.147(a)(2)(iii)(B)(1) is an item in the text of paragraph (B), not a node, so
        the citation leads to (B). It must be there: "(1)" has to appear in that text.
        """
        node = self.get(node_id)
        inside: list[str] = []
        while node is None and node_id.endswith(")") and '"' not in node_id:
            cut = node_id.rindex("(")
            inside.append(node_id[cut:])
            node_id = node_id[:cut]
            node = self.get(node_id)
        if node is None or not all(item in node.text for item in inside):
            return None
        return node


def best_per_node(hits: Iterable[Hit], limit: int) -> list[Hit]:
    """Keep the best passage of each node."""
    best: dict[str, Hit] = {}
    for hit in sorted(hits, key=lambda h: -h.score):
        best.setdefault(hit.node_id, hit)
    return list(best.values())[:limit]


def open_store(location: str) -> Store:
    """A path opens SQLite; a postgresql:// URL opens PostgreSQL."""
    if location.startswith(("postgresql://", "postgres://")):
        from sectionmark.store.postgres import PostgresStore

        return PostgresStore(location)
    from sectionmark.store.sqlite import SqliteStore

    return SqliteStore(location)
