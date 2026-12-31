from __future__ import annotations

from pathlib import Path

import pytest
from fakes import HashEmbedder, OverlapReranker

from sectionmark.parse import parse_part
from sectionmark.passages import passages
from sectionmark.retrieve import Retriever
from sectionmark.store import open_store
from sectionmark.tools import Toolbox

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "data" / "raw" / "29cfr1910_2026-12-01.xml"


@pytest.fixture(scope="session")
def part():
    """Every node of the real regulation, parsed once."""
    return parse_part(SOURCE)


@pytest.fixture(scope="session")
def by_id(part):
    return {n.id: n for n in part}


SECTIONS = ("1910.7", "1910.95", "1910.134", "1910.146", "1910.147", "1910.151", "1910.1000")


@pytest.fixture(scope="session")
def sample(part):
    """A few whole sections: enough to test search and the tools without the real models."""
    return [n for n in part if n.section in SECTIONS]


def fill(store, nodes):
    texts = list(passages(nodes))
    vectors = HashEmbedder().passages(f"{p.context}\n{p.body}" for p in texts)
    store.build(nodes, texts, vectors, {"edition": "2026-12-01", "embedder": "hash"})
    return store


@pytest.fixture(scope="session")
def store(sample):
    store = fill(open_store(":memory:"), sample)
    yield store
    store.close()


@pytest.fixture(scope="session")
def retriever(store):
    return Retriever(store, HashEmbedder(), OverlapReranker())


@pytest.fixture(scope="session")
def toolbox(store, retriever):
    return Toolbox(store, retriever)
