"""What the answering loop needs from a language model, and nothing more.

A conversation is a list of turns: what the user says, what the model replies,
and what the tools returned. Each provider turns that list into its own format.
Turns are only ever added at the end. Claude checks that the history before its
thinking blocks is unchanged, and caching works on an unchanged beginning too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(Exception):
    """The model could not be reached or gave nothing usable. Safe to show to a user."""


class ProviderDown(ProviderError):
    """The service itself failed. This says nothing about how well the model answers."""


@dataclass
class User:
    text: str


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Reply:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None  # the reply in the provider's own form, sent back unchanged
    tokens_in: int = 0
    tokens_out: int = 0
    repeated: int = 0  # requests made again because the first reply was unusable


@dataclass
class ToolOutput:
    id: str
    name: str
    text: str
    is_error: bool = False


@dataclass
class Results:
    outputs: list[ToolOutput]


Turn = User | Reply | Results


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]


class Provider(Protocol):
    name: str

    def reply(self, system: str, tools: list[ToolSpec], history: list[Turn],
              timeout: float) -> Reply: ...

    def restart(self) -> None:
        """Free what a long run has piled up. Nothing to do for a model that runs elsewhere."""

    def unload(self) -> None:
        """Give back the memory of a model that runs on this machine. Must not raise."""

    def details(self) -> dict[str, Any]:
        """What to write down about the model with the results of an evaluation."""
        return {}
