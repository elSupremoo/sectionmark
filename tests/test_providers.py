"""Both providers against a fake transport. No request leaves the machine."""

import json

import anthropic
import httpx2
import pytest

from sectionmark.answer import SYSTEM, TOOLS
from sectionmark.providers import ProviderDown, ProviderError, Results, ToolOutput, User
from sectionmark.providers.claude import ClaudeProvider
from sectionmark.providers.ollama import OllamaProvider


def claude(*answers):
    """A provider whose server gives these answers, and the list of requests it received."""
    requests, answers = [], list(answers)

    def handle(request):
        requests.append(request)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        return httpx2.Response(status, json=body)

    client = anthropic.Anthropic(
        api_key="test", max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)))
    return ClaudeProvider(client=client), requests


def message(stop_reason, *content):
    return 200, {"id": "msg_1", "type": "message", "role": "assistant",
                 "model": "claude-opus-5-6", "content": list(content),
                 "stop_reason": stop_reason, "stop_sequence": None,
                 "usage": {"input_tokens": 10, "output_tokens": 5,
                           "cache_read_input_tokens": 90, "cache_creation_input_tokens": 0}}


THINKING = {"type": "thinking", "thinking": "", "signature": "sig"}
USE = {"type": "tool_use", "id": "toolu_1", "name": "search", "input": {"query": "noise"}}


def test_claude_request():
    provider, requests = claude(message("tool_use", THINKING, USE))
    reply = provider.reply(SYSTEM, TOOLS, [User("Question: noise?")], 30)
    assert [(c.id, c.name, c.arguments) for c in reply.calls] == [
        ("toolu_1", "search", {"query": "noise"})]
    assert (reply.tokens_in, reply.tokens_out) == (100, 5)
    sent = json.loads(requests[0].content)
    assert sent["model"] == "claude-opus-5-6"
    assert sent["thinking"] == {"type": "adaptive"}
    assert sent["output_config"] == {"effort": "medium"}
    assert sent["fallbacks"] == "default"
    assert "tool_choice" not in sent
    assert all(t["strict"] for t in sent["tools"])
    assert not {"temperature", "top_p", "top_k"} & set(sent)


def test_claude_gets_its_own_blocks_back_unchanged():
    provider, requests = claude(message("tool_use", THINKING, USE),
                                message("end_turn", {"type": "text", "text": "Done."}))
    history = [User("Question: noise?")]
    history.append(provider.reply(SYSTEM, TOOLS, history, 30))
    history.append(Results([ToolOutput("toolu_1", "search", "8 paragraphs"),
                            ToolOutput("toolu_2", "search", "No such thing.", True)]))
    assert provider.reply(SYSTEM, TOOLS, history, 30).text == "Done."
    first, second = (json.loads(r.content)["messages"] for r in requests)
    assert second[: len(first)] == first
    assert second[1]["role"] == "assistant"
    assert second[1]["content"][0]["signature"] == "sig"
    assert second[1]["content"][1]["input"] == {"query": "noise"}
    results = second[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["toolu_1", "toolu_2"]
    assert [r["is_error"] for r in results] == [False, True]


def test_claude_sends_again_when_the_schema_was_not_met():
    broken = message("schema_enforcement_failed", USE)
    provider, requests = claude(broken, message("tool_use", USE))
    assert len(provider.reply(SYSTEM, TOOLS, [User("?")], 30).calls) == 1
    assert len(requests) == 2
    provider, _ = claude(broken, broken)
    with pytest.raises(ProviderError, match="schema_enforcement_failed"):
        provider.reply(SYSTEM, TOOLS, [User("?")], 30)


@pytest.mark.parametrize("answer, words", [
    (message("refusal"), "declined"),
    (message("max_tokens", USE), "stopped early"),
    ((401, {"type": "error", "error": {"type": "authentication_error", "message": "no"}}),
     "credentials"),
    ((429, {"type": "error", "error": {"type": "rate_limit_error", "message": "no"}}),
     "rate limit"),
    ((529, {"type": "error", "error": {"type": "overloaded_error", "message": "no"}}), "529"),
    (httpx2.ConnectError("no route"), "could not be reached"),
    (httpx2.ReadTimeout("slow"), "in time"),
])
def test_claude_failures_become_plain_messages(answer, words):
    provider, _ = claude(answer)
    with pytest.raises(ProviderError, match=words):
        provider.reply(SYSTEM, TOOLS, [User("?")], 30)


def test_claude_without_credentials():
    client = anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(lambda r: pytest.fail("a request was sent"))))
    client.api_key = None  # the state of a client that found no credentials
    with pytest.raises(ProviderError, match="no credentials"):
        ClaudeProvider(client=client).reply(SYSTEM, TOOLS, [User("?")], 30)


def ollama(handle):
    return OllamaProvider("qwen3:14b", transport=httpx2.MockTransport(handle))


def test_ollama_round_trip():
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json={"message": {
            "role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "search", "arguments": {"query": "noise"}}},
                {"function": {"name": "search", "arguments": '{"query": "ears"}'}}]},
            "prompt_eval_count": 7, "eval_count": 3})

    provider = ollama(handle)
    history = [User("Question: noise?")]
    reply = provider.reply(SYSTEM, TOOLS, history, 30)
    assert [c.arguments for c in reply.calls] == [{"query": "noise"}, {"query": "ears"}]
    assert len({c.id for c in reply.calls}) == 2
    history += [reply, Results([ToolOutput("x", "search", "Bad query.", True)])]
    provider.reply(SYSTEM, TOOLS, history, 30)
    assert [m["role"] for m in sent[1]["messages"]] == ["system", "user", "assistant", "tool"]
    assert sent[1]["messages"][3] == {"role": "tool", "tool_name": "search",
                                      "content": "Error: Bad query."}
    assert sent[0]["options"]["num_ctx"] == 8192
    assert sent[0]["truncate"] is False


def test_a_conversation_too_long_for_ollama_is_a_failure_of_the_answer():
    provider = ollama(lambda r: httpx2.Response(400, json={"error": "exceeds the context length"}))
    with pytest.raises(ProviderError, match="exceeds the context length") as caught:
        provider.reply(SYSTEM, TOOLS, [User("?")], 30)
    assert not isinstance(caught.value, ProviderDown)


@pytest.mark.parametrize("first", ["", 'search\n{"query": "noise"}'])
def test_ollama_repeats_a_reply_without_a_call_within_the_schema(first):
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        text = first if len(sent) == 1 else '{"name": "search", "arguments": {"query": "noise"}}'
        return httpx2.Response(200, json={"message": {"role": "assistant", "content": text},
                                          "prompt_eval_count": 5, "eval_count": 20})

    reply = ollama(handle).reply(SYSTEM, TOOLS, [User("?")], 30)
    assert [(c.name, c.arguments) for c in reply.calls] == [("search", {"query": "noise"})]
    assert (reply.text, reply.repeated, reply.tokens_out) == ("", 1, 40)
    assert "format" not in sent[0]
    shapes = sent[1]["format"]["anyOf"]
    assert [s["properties"]["name"]["const"] for s in shapes] == [t.name for t in TOOLS]


def test_ollama_gives_up_when_the_repeated_call_is_cut_off():
    replies = iter(["", '{"name": "sea'])
    handle = lambda r: httpx2.Response(200, json={  # noqa: E731
        "message": {"role": "assistant", "content": next(replies)}, "eval_count": 20})
    with pytest.raises(ProviderError, match="could not be read"):
        ollama(handle).reply(SYSTEM, TOOLS, [User("?")], 30)


def test_ollama_restart_unloads_and_loads_the_model():
    sent = []

    def handle(request):
        sent.append((request.url.path, json.loads(request.content)))
        return httpx2.Response(200, json={"done": True})

    ollama(handle).restart()
    assert sent == [
        ("/api/generate", {"model": "qwen3:14b", "keep_alive": 0}),
        ("/api/generate", {"model": "qwen3:14b", "options": {"num_ctx": 8192}})]


def test_ollama_unload_never_raises():
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(500)

    ollama(handle).unload()
    ollama(refuse_connection).unload()
    assert sent == [{"model": "qwen3:14b", "keep_alive": 0}]


def test_ollama_tells_how_much_of_the_model_is_on_the_gpu():
    answers = {"/api/generate": {}, "/api/version": {"version": "0.40.21"}, "/api/ps": {"models": [
        {"name": "other:latest", "digest": "1" * 64, "size": 1, "size_vram": 1},
        {"name": "qwen3:14b", "digest": "a" * 64, "size": 8 * 2**30, "size_vram": 2 * 2**30}]}}
    provider = ollama(lambda r: httpx2.Response(200, json=answers[r.url.path]))
    assert provider.details() == {"ollama": "0.40.21", "digest": "a" * 12, "context": 8192,
                                  "gpu_memory_gb": 2.0, "share_on_gpu": 0.25}


def refuse_connection(request):
    raise httpx2.ConnectError("refused")


@pytest.mark.parametrize("handle, words", [
    (refuse_connection, "not running"),
    (lambda r: httpx2.Response(404, json={"error": "model not found"}), "ollama pull qwen3:14b"),
    (lambda r: httpx2.Response(500), "error 500"),
    (lambda r: httpx2.Response(200, json={}), "could not be read"),
    (lambda r: httpx2.Response(200, content=b"<html>"), "could not be read"),
])
def test_ollama_failures_become_plain_messages(handle, words):
    with pytest.raises(ProviderError, match=words) as error:
        ollama(handle).reply(SYSTEM, TOOLS, [User("?")], 30)
    assert isinstance(error.value, ProviderDown) == ("could not be read" not in words)
