from __future__ import annotations

import hashlib
from pathlib import Path

from sectionmark.config import Settings
from sectionmark.embed import Embedder
from sectionmark.parse import parse_part
from sectionmark.passages import passages
from sectionmark.store import Store


def build_index(settings: Settings, store: Store, embedder: Embedder,
                context: bool = True) -> dict[str, str]:
    """Parse the source file and fill the store. Rebuilds from nothing every time."""
    source = Path(settings.source)
    nodes = parse_part(source)
    texts = list(passages(nodes, context))
    vectors = embedder.passages(p.full for p in texts)
    meta = {
        "source": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "edition": settings.edition,
        "embedder": embedder.name,
        "context": "headings" if context else "none",
        "nodes": str(len(nodes)),
        "passages": str(len(texts)),
    }
    store.build(nodes, texts, vectors, meta)
    return meta
