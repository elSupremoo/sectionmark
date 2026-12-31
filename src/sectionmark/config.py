"""Settings, read from the environment. Every one has a default that works offline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"SECTIONMARK_{name}", default)


@dataclass(frozen=True)
class Settings:
    source: str = field(default_factory=lambda: _env("SOURCE", "data/raw/29cfr1910_2026-12-01.xml"))
    store: str = field(default_factory=lambda: _env("STORE", "data/sectionmark.db"))
    model_dir: str = field(default_factory=lambda: _env("MODEL_DIR", "data/models"))
    embedder: str = field(default_factory=lambda: _env("EMBEDDER", "BAAI/bge-small-en-v1.5"))
    reranker: str = field(
        default_factory=lambda: _env("RERANKER", "Xenova/ms-marco-MiniLM-L-6-v2"))
    search_mode: str = field(default_factory=lambda: _env("SEARCH_MODE", "vector+rerank"))
    provider: str = field(default_factory=lambda: _env("PROVIDER", "ollama"))
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://127.0.0.1:11434"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "qwen3:14b"))
    ollama_context: int = field(  # tokens; more takes more graphics memory
        default_factory=lambda: int(_env("OLLAMA_CONTEXT", "8192")))
    claude_model: str = field(default_factory=lambda: _env("CLAUDE_MODEL", "claude-opus-5-6"))
    max_steps: int = field(default_factory=lambda: int(_env("MAX_STEPS", "8")))
    time_limit: float = field(default_factory=lambda: float(_env("TIME_LIMIT", "180")))

    second_reading: bool = field(default_factory=lambda: _env("SECOND_READING", "on") != "off")

    @property
    def edition(self) -> str:
        """The date in the source file's name: the day the text was in force."""
        return Path(self.source).stem.split("_")[-1]
