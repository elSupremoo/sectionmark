from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np

from sectionmark.nodes import Node
from sectionmark.passages import Passage
from sectionmark.store.base import Hit, Store, best_per_node, search_words, term_keys

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE nodes (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, section TEXT NOT NULL, subpart TEXT NOT NULL,
    parent TEXT, ord INTEGER NOT NULL, depth INTEGER NOT NULL, heading TEXT NOT NULL,
    text TEXT NOT NULL, term TEXT NOT NULL, has_figure INTEGER NOT NULL,
    reserved INTEGER NOT NULL, refs TEXT NOT NULL
);
CREATE INDEX nodes_parent ON nodes (parent, ord);
CREATE TABLE terms (key TEXT NOT NULL, node_id TEXT NOT NULL);
CREATE INDEX terms_key ON terms (key);
CREATE TABLE passages (
    id INTEGER PRIMARY KEY, node_id TEXT NOT NULL, seq INTEGER NOT NULL,
    context TEXT NOT NULL, body TEXT NOT NULL, vector BLOB NOT NULL
);
CREATE INDEX passages_node ON passages (node_id, seq);
CREATE VIRTUAL TABLE passages_fts USING fts5 (
    context, body, content='passages', content_rowid='id',
    tokenize='porter unicode61 remove_diacritics 2'
);
"""
NODE_COLUMNS = ("id, kind, section, subpart, parent, ord, depth, heading, text, term, "
                "has_figure, reserved, refs")
CONTEXT_WEIGHT, BODY_WEIGHT = 0.5, 1.0


def node_row(node: Node) -> tuple:
    return (node.id, node.kind, node.section, node.subpart, node.parent, node.order, node.depth,
            node.heading, node.text, node.term, int(node.has_figure), int(node.reserved),
            json.dumps(node.refs))


def row_node(row: tuple) -> Node:
    refs = json.loads(row[12]) if isinstance(row[12], str) else row[12]
    return Node(*row[:10], has_figure=bool(row[10]), reserved=bool(row[11]),
                refs=[(target, found) for target, found in refs])


class SqliteStore(Store):
    """One file. Text search is FTS5's BM25; vector search is an exact scan in memory."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        # sqlite3 is compiled in serialized mode, so threads may share the connection.
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self._vectors: tuple[np.ndarray, list[tuple[str, int]]] | None = None

    def close(self) -> None:
        self.db.close()

    def build(self, nodes, passages, vectors, meta) -> None:
        tables = ("passages_fts", "passages", "terms", "nodes", "meta")
        with self.db:
            for table in tables:
                self.db.execute(f"DROP TABLE IF EXISTS {table}")
            for statement in SCHEMA.split(";\n"):
                self.db.execute(statement)
            self.db.executemany(
                f"INSERT INTO nodes ({NODE_COLUMNS}) VALUES ({','.join('?' * 13)})",
                map(node_row, nodes))
            self.db.executemany(
                "INSERT INTO terms VALUES (?, ?)",
                [(key, n.id) for n in nodes if n.term for key in term_keys(n.term)])
            self.db.executemany(
                "INSERT INTO passages (node_id, seq, context, body, vector) VALUES (?,?,?,?,?)",
                [(p.node_id, p.seq, p.context, p.body, v.astype("<f4").tobytes())
                 for p, v in zip(passages, vectors, strict=True)])
            self.db.execute("INSERT INTO passages_fts (passages_fts) VALUES ('rebuild')")
            self.db.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
        self._vectors = None

    def meta(self) -> dict[str, str]:
        try:
            return dict(self.db.execute("SELECT key, value FROM meta"))
        except sqlite3.OperationalError:
            return {}

    def _nodes(self, where: str, *args) -> list[Node]:
        rows = self.db.execute(f"SELECT {NODE_COLUMNS} FROM nodes {where}", args)
        return [row_node(r) for r in rows]

    def get(self, node_id):
        return next(iter(self._nodes("WHERE id = ?", node_id)), None)

    def children(self, node_id):
        return self._nodes("WHERE parent = ? ORDER BY ord", node_id)

    def sections(self):
        return self._nodes("WHERE parent IS NULL ORDER BY ord")

    def defined(self, key):
        return self._nodes("WHERE id IN (SELECT node_id FROM terms WHERE key = ?) ORDER BY ord",
                           key)

    def passage(self, node_id, seq):
        row = self.db.execute(
            "SELECT context, body FROM passages WHERE node_id = ? AND seq = ?", (node_id, seq)
        ).fetchone()
        return Passage(node_id, seq, *row)

    def match_text(self, query, limit):
        match = " OR ".join(f'"{w}"' for w in search_words(query))
        if not match:
            return []
        rows = self.db.execute(
            "SELECT p.node_id, p.seq, -bm25(passages_fts, ?, ?) AS score "
            "FROM passages_fts JOIN passages p ON p.id = passages_fts.rowid "
            "WHERE passages_fts MATCH ? ORDER BY score DESC LIMIT ?",
            (CONTEXT_WEIGHT, BODY_WEIGHT, match, limit * 3))
        return best_per_node((Hit(*r) for r in rows), limit)

    def match_vector(self, vector, limit):
        if self._vectors is None:
            rows = self.db.execute("SELECT node_id, seq, vector FROM passages").fetchall()
            matrix = np.frombuffer(b"".join(r[2] for r in rows), dtype="<f4")
            self._vectors = matrix.reshape(len(rows), -1), [(r[0], r[1]) for r in rows]
        matrix, owners = self._vectors
        scores = matrix @ np.asarray(vector, dtype="<f4")
        top = np.argsort(-scores)[: limit * 3]
        return best_per_node((Hit(*owners[i], float(scores[i])) for i in top), limit)
