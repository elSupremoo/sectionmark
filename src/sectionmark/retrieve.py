"""Finding paragraphs: BM25, vectors, both together, and an optional reranker."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sectionmark import citation
from sectionmark.embed import Embedder, Reranker
from sectionmark.nodes import Node
from sectionmark.store import Hit, Store

MODES = ("bm25", "vector", "hybrid", "hybrid+rerank")


@dataclass
class Result:
    node: Node
    seq: int
    score: float


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: an item scores 1 / (k + rank) in every list that has it.

    BM25 scores and cosine similarities are on different scales. Ranks are not, so this
    needs no weights or normalisation.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


class Retriever:
    def __init__(self, store: Store, embedder: Embedder | None, reranker: Reranker | None = None,
                 mode: str = "hybrid+rerank", pool: int = 50, rerank_pool: int = 30):
        if mode not in MODES:
            raise ValueError(f"search mode must be one of {', '.join(MODES)}")
        self.store, self.embedder, self.reranker = store, embedder, reranker
        self.mode, self.pool, self.rerank_pool = mode, pool, rerank_pool

    def search(self, query: str, limit: int = 8, mode: str | None = None) -> list[Result]:
        """Paragraphs for a question. A citation in it goes straight to that paragraph."""
        mode = mode or self.mode
        cited = [n for c in citation.find(query) if (n := self.store.resolve(c))]
        first = [Result(n, 0, float("inf")) for n in cited]
        if first and citation.parse(query):
            return first[:limit]
        seen = {n.id for n in cited}
        ranked = [r for r in self._ranked(query, limit + len(seen), mode) if r.node.id not in seen]
        return (first + ranked)[:limit]

    def _ranked(self, query: str, limit: int, mode: str) -> list[Result]:
        hits: dict[str, Hit] = {}
        rankings: list[list[str]] = []
        if mode != "vector":
            found = self.store.match_text(query, self.pool)
            rankings.append([h.node_id for h in found])
            hits.update({h.node_id: h for h in found})
        if mode != "bm25":
            found = self.store.match_vector(self.embedder.query(query), self.pool)
            rankings.append([h.node_id for h in found])
            for h in found:
                hits.setdefault(h.node_id, h)
        order = rrf(rankings)
        if mode == "hybrid+rerank" and self.reranker and order:
            head = order[: self.rerank_pool]
            texts = []
            for node_id, _ in head:
                p = self.store.passage(node_id, hits[node_id].seq)
                texts.append(f"{p.context}\n{p.body}" if p.context else p.body)
            scores = self.reranker.score(query, texts)
            reranked = sorted(zip(scores, head, strict=True), key=lambda pair: -pair[0])
            order = [(node_id, score) for score, (node_id, _) in reranked]
        return [Result(self.store.get(i), hits[i].seq, score) for i, score in order[:limit]]
