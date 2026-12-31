from __future__ import annotations

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from sectionmark.nodes import Node
from sectionmark.passages import Passage
from sectionmark.store.base import Hit, Store, best_per_node, search_words, term_keys
from sectionmark.store.sqlite import NODE_COLUMNS, node_row, row_node

SCHEMA = """
DROP TABLE IF EXISTS passages, terms, nodes, meta;
CREATE TABLE meta (key text PRIMARY KEY, value text NOT NULL);
CREATE TABLE nodes (
    id text PRIMARY KEY, kind text NOT NULL, section text NOT NULL, subpart text NOT NULL,
    parent text, ord integer NOT NULL, depth integer NOT NULL, heading text NOT NULL,
    text text NOT NULL, term text NOT NULL, has_figure integer NOT NULL,
    reserved integer NOT NULL, refs jsonb NOT NULL
);
CREATE INDEX nodes_parent ON nodes (parent, ord);
CREATE TABLE terms (key text NOT NULL, node_id text NOT NULL REFERENCES nodes (id));
CREATE INDEX terms_key ON terms (key);
CREATE TABLE passages (
    id serial PRIMARY KEY, node_id text NOT NULL REFERENCES nodes (id), seq integer NOT NULL,
    context text NOT NULL, body text NOT NULL, vector vector({size}) NOT NULL,
    words tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', body), 'A') ||
        setweight(to_tsvector('english', context), 'C')
    ) STORED
);
CREATE INDEX passages_node ON passages (node_id, seq);
CREATE INDEX passages_words ON passages USING gin (words);
"""


class PostgresStore(Store):
    """PostgreSQL with pgvector.

    Two things differ from the SQLite store. Text ranking is ts_rank_cd, which is not BM25:
    it has no term rarity, so the two stores can order results differently. Vector search is
    an exact scan here as well. At this size (under 20,000 rows) an approximate index would
    save little time and lose some results.
    """

    def __init__(self, url: str):
        self.db = psycopg.connect(url, autocommit=True)
        self.db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(self.db)

    def close(self) -> None:
        self.db.close()

    def build(self, nodes, passages, vectors, meta) -> None:
        with self.db.transaction(), self.db.cursor() as cur:
            cur.execute(SCHEMA.format(size=len(vectors[0])))
            cur.executemany(
                f"INSERT INTO nodes ({NODE_COLUMNS}) VALUES ({','.join(['%s'] * 13)})",
                [node_row(n) for n in nodes])
            cur.executemany(
                "INSERT INTO terms VALUES (%s, %s)",
                [(key, n.id) for n in nodes if n.term for key in term_keys(n.term)])
            cur.executemany(
                "INSERT INTO passages (node_id, seq, context, body, vector) "
                "VALUES (%s, %s, %s, %s, %s)",
                [(p.node_id, p.seq, p.context, p.body, np.asarray(v, dtype=np.float32))
                 for p, v in zip(passages, vectors, strict=True)])
            cur.executemany("INSERT INTO meta VALUES (%s, %s)", list(meta.items()))

    def meta(self) -> dict[str, str]:
        try:
            return dict(self.db.execute("SELECT key, value FROM meta").fetchall())
        except psycopg.errors.UndefinedTable:
            return {}

    def _nodes(self, where: str, *args) -> list[Node]:
        rows = self.db.execute(f"SELECT {NODE_COLUMNS} FROM nodes {where}", args)
        return [row_node(r) for r in rows]

    def get(self, node_id):
        return next(iter(self._nodes("WHERE id = %s", node_id)), None)

    def children(self, node_id):
        return self._nodes("WHERE parent = %s ORDER BY ord", node_id)

    def sections(self):
        return self._nodes("WHERE parent IS NULL ORDER BY ord")

    def defined(self, key):
        return self._nodes("WHERE id IN (SELECT node_id FROM terms WHERE key = %s) ORDER BY ord",
                           key)

    def passage(self, node_id, seq):
        row = self.db.execute(
            "SELECT context, body FROM passages WHERE node_id = %s AND seq = %s", (node_id, seq)
        ).fetchone()
        return Passage(node_id, seq, *row)

    def match_text(self, query, limit):
        words = " or ".join(f'"{w}"' for w in search_words(query))
        if not words:
            return []
        rows = self.db.execute(
            "SELECT node_id, seq, ts_rank_cd('{0.05, 0.3, 0.5, 1.0}', words, q) AS score "
            "FROM passages, websearch_to_tsquery('english', %s) q "
            "WHERE words @@ q ORDER BY score DESC, id LIMIT %s",
            (words, limit * 3))
        return best_per_node((Hit(*r) for r in rows), limit)

    def match_vector(self, vector, limit):
        rows = self.db.execute(
            "SELECT node_id, seq, 1 - (vector <=> %s) AS score FROM passages "
            "ORDER BY vector <=> %s LIMIT %s",
            (vector := np.asarray(vector, dtype=np.float32), vector, limit * 3))
        return best_per_node((Hit(*r) for r in rows), limit)


