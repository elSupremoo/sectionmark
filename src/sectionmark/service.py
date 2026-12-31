"""Puts the parts together from the settings."""

from __future__ import annotations

from sectionmark.config import Settings
from sectionmark.embed import FastEmbedder, FastReranker
from sectionmark.retrieve import Retriever
from sectionmark.store import open_store
from sectionmark.tools import Toolbox


class NoIndex(Exception):
    pass


def open_toolbox(settings: Settings) -> Toolbox:
    store = open_store(settings.store)
    built_with = store.meta().get("embedder")
    if built_with is None:
        store.close()
        raise NoIndex("There is no index yet. Run: sectionmark index")
    if built_with != settings.embedder:
        store.close()
        raise NoIndex(f"The index was built with {built_with}, not {settings.embedder}. "
                      "Run: sectionmark index")
    needs_vectors = settings.search_mode != "bm25"
    embedder = FastEmbedder(settings.embedder, settings.model_dir) if needs_vectors else None
    reranker = (FastReranker(settings.reranker, settings.model_dir)
                if settings.search_mode.endswith("+rerank") else None)
    return Toolbox(store, Retriever(store, embedder, reranker, settings.search_mode))
