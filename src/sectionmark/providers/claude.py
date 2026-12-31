from __future__ import annotations

from typing import Any

import anthropic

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

MAX_TOKENS = 16_000


class ClaudeProvider(Provider):
    """Claude through the official SDK.

    The model always thinks before it answers. `effort` sets how much, and it is set here
    because the default differs between models. Tools are strict: their arguments follow the
    schema. A tool cannot be forced on this model, so the prompt asks for submit_answer.
    """

    def __init__(self, model: str = "claude-opus-5-6", effort: str = "medium",
                 client: anthropic.Anthropic | None = None):
        self.name = f"claude/{model}"
        self.model, self.effort = model, effort
        self.client = client

    def reply(self, system, tools, history, timeout) -> Reply:
        response = self._create(system, tools, history, timeout)
        if response.stop_reason == "schema_enforcement_failed":
            # Nothing in such a reply may be used. Sending the request again can succeed.
            response = self._create(system, tools, history, timeout)
        if response.stop_reason == "refusal":
            raise ProviderError("The model declined to answer this question.")
        if response.stop_reason not in ("tool_use", "end_turn"):
            raise ProviderError(f"The model stopped early ({response.stop_reason}).")
        calls = []
        if response.stop_reason == "tool_use":
            calls = [ToolCall(b.id, b.name, dict(b.input))
                     for b in response.content if b.type == "tool_use"]
        return Reply(
            text="".join(b.text for b in response.content if b.type == "text"),
            calls=calls,
            raw=response.content,
            tokens_in=(response.usage.input_tokens + (response.usage.cache_read_input_tokens or 0)
                       + (response.usage.cache_creation_input_tokens or 0)),
            tokens_out=response.usage.output_tokens,
        )

    def _create(self, system: str, tools: list[ToolSpec], history: list[Turn], timeout: float):
        try:
            if self.client is None:
                self.client = anthropic.Anthropic()
            return self.client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                tools=[{"name": t.name, "description": t.description, "input_schema": t.schema,
                        "strict": True} for t in tools],
                messages=[self._message(turn) for turn in history],
                thinking={"type": "adaptive"},
                output_config={"effort": self.effort},
                cache_control={"type": "ephemeral"},
                # If a safety classifier declines by mistake, the API retries on another model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                timeout=timeout,
            )
        except anthropic.AuthenticationError as e:
            raise ProviderDown("Claude did not accept the credentials.") from e
        except anthropic.RateLimitError as e:
            raise ProviderDown("Claude's rate limit was reached. Try again later.") from e
        except anthropic.APIStatusError as e:
            raise ProviderDown(f"Claude returned an error ({e.status_code}).") from e
        except anthropic.APITimeoutError as e:
            raise ProviderError("Claude did not answer in time.") from e
        except anthropic.APIConnectionError as e:
            raise ProviderDown("Claude could not be reached.") from e
        except TypeError as e:  # what the SDK raises when it finds no credentials at all
            if "authentication method" not in str(e):
                raise
            raise ProviderDown("Claude has no credentials. See the README.") from e

    @staticmethod
    def _message(turn: Turn) -> dict[str, Any]:
        if isinstance(turn, User):
            return {"role": "user", "content": turn.text}
        if isinstance(turn, Results):
            return {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": o.id, "content": o.text,
                 "is_error": o.is_error} for o in turn.outputs]}
        return {"role": "assistant", "content": turn.raw}
