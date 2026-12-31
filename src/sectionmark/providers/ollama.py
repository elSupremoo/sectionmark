from __future__ import annotations

import json
import time
from typing import Any

import httpx2

from sectionmark.providers.base import (
    Provider,
    ProviderError,
    Reply,
    Results,
    ToolCall,
    ToolSpec,
    Turn,
    User,
)

CONTEXT = 8192  # tokens; the server would otherwise cut long conversations without a word


class OllamaProvider(Provider):
    """A model on this machine, through Ollama's chat endpoint.

    Ollama does not hold a model to a tool's schema. When the model writes a call with a
    bracket too many, Ollama drops it and returns an empty message. The request is then made
    once more with the output limited to JSON that fits one of the tools.
    """

    def __init__(self, model: str = "qwen3:14b", url: str = "http://127.0.0.1:11434",
                 think: bool = False, transport: httpx2.BaseTransport | None = None):
        self.name = f"ollama/{model}"
        self.model, self.think = model, think
        self.client = httpx2.Client(base_url=url, transport=transport)

    def reply(self, system, tools, history, timeout) -> Reply:
        messages = [{"role": "system", "content": system}]
        for turn in history:
            messages += self._messages(turn)
        body = {
            "model": self.model,
            "messages": messages,
            "tools": [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.schema}}
                for t in tools],
            "stream": False,
            "think": self.think,
            "options": {"num_ctx": CONTEXT, "num_predict": 1500, "temperature": 0, "seed": 1},
        }
        end = time.monotonic() + timeout
        data = self._post(body, timeout)
        message, used = data["message"], [data]
        lost = not message.get("content") and not message.get("tool_calls")
        if lost and data.get("eval_count", 0) > 1:
            data = self._post(body | {"format": self._any_call(tools)}, end - time.monotonic())
            message = {"role": "assistant", "content": "",
                       "tool_calls": [{"function": self._parse(data["message"]["content"])}]}
            used.append(data)
        calls = [ToolCall(c.get("id") or f"call_{len(history)}_{i}", c["function"]["name"],
                          self._arguments(c["function"].get("arguments")))
                 for i, c in enumerate(message.get("tool_calls") or [])]
        return Reply(message.get("content", ""), calls, message,
                     sum(d.get("prompt_eval_count", 0) for d in used),
                     sum(d.get("eval_count", 0) for d in used), repeated=len(used) - 1)

    def restart(self) -> None:
        """Unload the model and load it again.

        The process that runs the model keeps earlier prompts in main memory, up to 8 GB, for
        when they come back. In an evaluation they never do, and a small machine runs out.
        """
        for request in ({"keep_alive": 0}, {"options": {"num_ctx": CONTEXT}}):
            self.client.post("/api/generate", json={"model": self.model, **request}, timeout=120)

    def _post(self, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        try:
            response = self.client.post("/api/chat", json=body, timeout=max(timeout, 0.1))
            response.raise_for_status()
            data = response.json()
            data["message"]["role"]  # a reply without a message is no reply
            return data
        except httpx2.TimeoutException as e:
            raise ProviderError(f"{self.model} did not answer in time.") from e
        except httpx2.HTTPStatusError as e:
            detail = f"error {e.response.status_code}"
            if e.response.status_code == 404:
                detail = f"not installed. Run: ollama pull {self.model}"
            raise ProviderError(f"{self.model}: {detail}") from e
        except httpx2.TransportError as e:
            raise ProviderError("Ollama is not running on this machine.") from e
        except (KeyError, TypeError, ValueError) as e:
            raise ProviderError("Ollama sent a reply that could not be read.") from e

    @staticmethod
    def _any_call(tools: list[ToolSpec]) -> dict[str, Any]:
        """The JSON schema of a call to one of the tools."""
        return {"anyOf": [{"type": "object", "required": ["name", "arguments"],
                           "additionalProperties": False,
                           "properties": {"name": {"const": t.name}, "arguments": t.schema}}
                          for t in tools]}

    @staticmethod
    def _parse(text: str) -> dict[str, Any]:
        try:
            call = json.loads(text)
            return {"name": call["name"], "arguments": call["arguments"]}
        except (KeyError, TypeError, ValueError) as e:  # cut off at num_predict
            raise ProviderError("The model wrote a tool call that could not be read.") from e

    @staticmethod
    def _arguments(value: Any) -> dict[str, Any]:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return {}
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _messages(turn: Turn) -> list[dict[str, Any]]:
        if isinstance(turn, User):
            return [{"role": "user", "content": turn.text}]
        if isinstance(turn, Results):
            return [{"role": "tool", "tool_name": o.name,
                     "content": f"Error: {o.text}" if o.is_error else o.text}
                    for o in turn.outputs]
        return [turn.raw]
