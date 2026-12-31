from __future__ import annotations

import contextlib
import json
import time
from typing import Any

import httpx2

from sectionmark.providers.base import (
    Provider,
    ProviderDown,
    ProviderError,
    Reply,
    Results,
    ToolCall,
    ToolSpec,
    Turn,
    User,
)


class OllamaProvider(Provider):
    """A model on this machine, through Ollama's chat endpoint.

    Every turn has to be a tool call, and Ollama does not hold a model to that. The model
    sometimes writes the call as plain text, or with a bracket too many, and then Ollama drops
    it and returns an empty message. A request that brought no call is made once more, with
    the output limited to JSON that fits one of the tools.
    """

    def __init__(self, model: str = "qwen3:14b", url: str = "http://127.0.0.1:11434",
                 context: int = 8192, think: bool = False,
                 transport: httpx2.BaseTransport | None = None):
        self.name = f"ollama/{model}"
        self.model, self.context, self.think = model, context, think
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
            "truncate": False,  # otherwise it drops the start of a long conversation in silence
            "options": {"num_ctx": self.context, "num_predict": 1500, "temperature": 0, "seed": 1},
        }
        end = time.monotonic() + timeout
        data = self._post(body, timeout)
        message, used = data["message"], [data]
        if not message.get("tool_calls"):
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
        for request in ({"keep_alive": 0}, {"options": {"num_ctx": self.context}}):
            self._send("/api/generate", {"model": self.model, **request}, 120)

    def unload(self) -> None:
        """If a request is running, Ollama unloads the model as soon as it ends."""
        with contextlib.suppress(ProviderError):
            self._send("/api/generate", {"model": self.model, "keep_alive": 0}, 10)

    def details(self) -> dict[str, Any]:
        """Also shows a model that runs on the CPU because the GPU is gone or full."""
        self.restart()
        version = self.client.get("/api/version").json()["version"]
        loaded = self.client.get("/api/ps").json()["models"]
        name = self.model.removesuffix(":latest")
        [model] = [m for m in loaded if m["name"].removesuffix(":latest") == name]
        return {"ollama": version, "digest": model["digest"][:12], "context": self.context,
                "gpu_memory_gb": round(model["size_vram"] / 1024**3, 1),
                "share_on_gpu": round(model["size_vram"] / model["size"], 2)}

    def _post(self, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        data = self._send("/api/chat", body, timeout)
        if not isinstance(data.get("message"), dict):
            raise ProviderError("Ollama sent a reply that could not be read.")
        return data

    def _send(self, path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        try:
            response = self.client.post(path, json=body, timeout=max(timeout, 0.1))
            response.raise_for_status()
            return dict(response.json())
        except httpx2.TimeoutException as e:
            raise ProviderError(f"{self.model} did not answer in time.") from e
        except httpx2.HTTPStatusError as e:
            detail = f"error {e.response.status_code}"
            if e.response.status_code == 400:  # the conversation is longer than the context
                raise ProviderError(f"{self.model} refused the request: {e.response.text}") from e
            if e.response.status_code == 404:
                detail = f"not installed. Run: ollama pull {self.model}"
            raise ProviderDown(f"{self.model}: {detail}") from e
        except httpx2.TransportError as e:
            raise ProviderDown("Ollama is not running on this machine.") from e
        except (TypeError, ValueError) as e:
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
