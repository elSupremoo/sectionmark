from __future__ import annotations

import json
from typing import Any

import httpx2

from sectionmark.providers.base import (
    Provider,
    ProviderError,
    Reply,
    Results,
    ToolCall,
    Turn,
    User,
)

CONTEXT = 8192  # tokens; the server would otherwise cut long conversations without a word


class OllamaProvider(Provider):
    """A model on this machine, through Ollama's chat endpoint."""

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
        try:
            response = self.client.post("/api/chat", json=body, timeout=timeout)
            response.raise_for_status()
            data = response.json()
            message = data["message"]
        except httpx2.TimeoutException as e:
            raise ProviderError(f"{self.model} did not answer in time.") from e
        except httpx2.HTTPStatusError as e:
            detail = f"error {e.response.status_code}"
            if e.response.status_code == 404:
                detail = f"not installed. Run: ollama pull {self.model}"
            raise ProviderError(f"{self.model}: {detail}") from e
        except httpx2.TransportError as e:
            raise ProviderError("Ollama is not running on this machine.") from e
        except (KeyError, ValueError) as e:
            raise ProviderError("Ollama sent a reply that could not be read.") from e
        calls = [ToolCall(c.get("id") or f"call_{len(history)}_{i}", c["function"]["name"],
                          self._arguments(c["function"].get("arguments")))
                 for i, c in enumerate(message.get("tool_calls") or [])]
        return Reply(message.get("content", ""), calls, message,
                     data.get("prompt_eval_count", 0), data.get("eval_count", 0))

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
