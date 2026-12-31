import pytest
from fakes import ScriptedProvider, call, refuse, submit

from sectionmark.answer import MAX_REPAIRS, TOOLS, Answerer, read_draft
from sectionmark.providers import ProviderError, Reply

CITE = "1910.147(c)(6)(i)"
GOOD = (CITE, "a periodic inspection of the energy control procedure at least annually")
OPEN = call("open_paragraph", citation=CITE, find="")


def ask(toolbox, *replies, **options):
    provider = ScriptedProvider(*replies)
    answerer = Answerer(toolbox, provider, **options)
    return answerer.ask("How often are procedures inspected?"), provider


def test_search_open_answer(toolbox):
    answer, provider = ask(toolbox, OPEN, submit(GOOD))
    assert answer.status == "answered"
    assert [s.tool for s in answer.steps] == ["search", "open_paragraph"]
    assert answer.statements[0].citations[0].citation == CITE
    assert CITE in answer.opened
    assert "Search results:" in provider.seen[0][0].text


def test_the_citation_is_stored_in_one_form(toolbox):
    answer, _ = ask(toolbox, OPEN, submit(("29 CFR 1910.147 (c)(6)(i)", GOOD[1])))
    assert answer.statements[0].citations[0].citation == CITE


def test_a_paragraph_seen_only_in_the_search_results_cannot_be_cited(toolbox):
    answer, provider = ask(toolbox, submit(GOOD), OPEN, submit(GOOD))
    assert answer.status == "answered"
    assert "was not opened" in answer.rejections[0][0]
    sent_back = provider.seen[1][-1].outputs[0]
    assert sent_back.is_error
    assert "Open it before citing it" in sent_back.text


def test_an_answer_that_keeps_failing_is_not_shown(toolbox):
    bad = submit((CITE, "the employer should probably inspect it"))
    answer, _ = ask(toolbox, OPEN, *[bad] * (MAX_REPAIRS + 1))
    assert answer.status == "rejected"
    assert answer.statements == []
    assert len(answer.rejections) == MAX_REPAIRS + 1


def test_a_question_the_text_does_not_answer(toolbox):
    answer, _ = ask(toolbox, refuse("This is about construction."))
    assert (answer.status, answer.reason) == ("not_covered", "This is about construction.")


def test_a_wrong_tool_call_becomes_a_message(toolbox):
    answer, provider = ask(toolbox, call("open_paragraph", citation="1910.147(c)(99)"),
                           call("open_paragraph"), call("fly"), refuse())
    assert answer.status == "not_covered"
    texts = [turns[-1].outputs[0].text for turns in provider.seen[1:]]
    assert "does not exist" in texts[0]
    assert "needs citation" in texts[1]
    assert "no tool named fly" in texts[2]
    assert [s.ok for s in answer.steps] == [True, False, False, False]


def test_the_number_of_steps_is_bounded_and_the_last_one_is_announced(toolbox):
    answer, provider = ask(toolbox, *[OPEN] * 20, max_steps=4)
    assert answer.status == "failed"
    assert len(provider.seen) == 4
    assert "Call submit_answer now" in provider.seen[3][-1].outputs[-1].text
    assert "Call submit_answer now" not in provider.seen[2][-1].outputs[-1].text


def test_a_reply_without_a_tool_call_is_asked_to_continue(toolbox):
    answer, provider = ask(toolbox, Reply("Every year, I think."), OPEN, submit(GOOD))
    assert answer.status == "answered"
    assert "call submit_answer" in provider.seen[1][-1].text


def test_the_time_limit_ends_the_run(toolbox):
    answer, provider = ask(toolbox, OPEN, time_limit=0)
    assert answer.status == "failed"
    assert provider.seen == []


def test_a_provider_error_is_reported_and_not_raised(toolbox):
    answer, _ = ask(toolbox, ProviderError("Ollama is not running on this machine."))
    assert (answer.status, answer.reason) == ("failed", "Ollama is not running on this machine.")


def test_history_is_only_added_to(toolbox):
    _, provider = ask(toolbox, OPEN, Reply("Hm."), OPEN, submit(GOOD))
    for before, after in zip(provider.seen, provider.seen[1:], strict=False):
        assert after[: len(before)] == before


@pytest.mark.parametrize("arguments", [
    {}, {"statements": None}, {"statements": ["just words"]}, {"statements": "words"},
    {"answered": "true", "statements": [{"text": "x", "citations": ["1910.1"]}]}])
def test_drafts_of_the_wrong_shape_do_not_break_the_loop(toolbox, arguments):
    read_draft(arguments)
    answer, _ = ask(toolbox, call("submit_answer", **arguments), refuse())
    assert answer.status == "not_covered"


def test_tool_schemas_are_strict():
    def walk(schema):
        if schema.get("type") == "object":
            assert schema["additionalProperties"] is False
            assert schema["required"] == list(schema["properties"])
            for inner in schema["properties"].values():
                walk(inner)
        elif schema.get("type") == "array":
            walk(schema["items"])

    for tool in TOOLS:
        walk(tool.schema)
