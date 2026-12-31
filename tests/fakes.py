"""Stand-ins for the models, so that the default tests need no download and no network."""

from __future__ import annotations

import re
import zlib

import numpy as np

from sectionmark.providers.base import Reply, ToolCall


class HashEmbedder:
    """A bag of words hashed into a vector. Texts that share words come out similar."""

    name = "hash"
    size = 256

    def query(self, text: str) -> np.ndarray:
        vector = np.zeros(self.size, dtype=np.float32)
        for word in re.findall(r"[a-z0-9]{3,}", text.lower()):
            vector[zlib.crc32(word.encode()) % self.size] += 1.0
        return vector / (np.linalg.norm(vector) or 1.0)

    def passages(self, texts) -> np.ndarray:
        return np.array([self.query(t) for t in texts])


class OverlapReranker:
    name = "overlap"

    def score(self, query, texts):
        words = set(re.findall(r"[a-z]{4,}", query.lower()))
        return [float(len(words & set(re.findall(r"[a-z]{4,}", t.lower())))) for t in texts]


class ScriptedProvider:
    """Plays a fixed list of replies and records what it was sent."""

    name = "scripted"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    def restart(self):
        pass

    def unload(self):
        self.unloaded = True

    def details(self):
        return {"digest": "0"}

    def reply(self, system, tools, history, timeout):
        self.seen.append(list(history))
        item = self.replies.pop(0) if self.replies else Reply("...")
        if isinstance(item, Exception):
            raise item
        return item


def call(name, **arguments):
    return Reply(calls=[ToolCall(f"c_{name}", name, arguments)])


def submit(*pairs, text="A statement."):
    citations = [{"paragraph": p, "quote": q} for p, q in pairs]
    return call("submit_answer", answered=True, reason="",
                statements=[{"text": text, "citations": citations}])


def verdict(ok, reason="Same subject."):
    return call("give_verdict", reason=reason, same_subject=ok, supported=ok)


def refuse(reason="Not covered."):
    return call("submit_answer", answered=False, statements=[], reason=reason)
