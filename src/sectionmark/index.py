from __future__ import annotations

import hashlib
from pathlib import Path

from sectionmark.config import Settings
from sectionmark.embed import Embedder
from sectionmark.parse import parse_part
from sectionmark.passages import passages
from sectionmark.store import Store


def build_index(settings: Settings, store: Store, embedder: Embedder) -> dict[str, str]:
    """Parse the source file and fill the store. Rebuilds from nothing every time."""
    source = Path(settings.source)
    nodes = parse_part(source)
    texts = list(passages(nodes))
    vectors = embedder.passages(f"{p.context}\n{p.body}" for p in texts)
    meta = {
        "source": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "edition": settings.edition,
        "embedder": embedder.name,
        "nodes": str(len(nodes)),
        "passages": str(len(texts)),
    }
    store.build(nodes, texts, vectors, meta)
    return meta
