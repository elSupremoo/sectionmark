import pytest
from fakes import ScriptedProvider, call, refuse, submit, verdict

from sectionmark.answer import MAX_REPAIRS, Answerer
from sectionmark.check import Draft, Quote, Statement
from sectionmark.providers import ProviderError, Reply
from sectionmark.reading import objection

CITE = "1910.147(c)(6)(i)"
GOOD = (CITE, "a periodic inspection of the energy control procedure at least annually")
OPEN = call("open_paragraph", citation=CITE, find="")


def ask(toolbox, *replies):
    provider = ScriptedProvider(*replies)
    return Answerer(toolbox, provider, second_reading=True).ask("How often?"), provider


def test_it_sees_the_question_the_answer_and_the_paragraph_in_place(toolbox):
    answer, provider = ask(toolbox, OPEN, submit(GOOD, text="Every year."), verdict(True))
    assert answer.status == "answered"
    [message] = provider.seen[-1]  # nothing of the earlier conversation
    for words in ("Question: How often?", "Answer: Every year.", GOOD[1],
                  "The control of hazardous energy"):
        assert words in message.text


def test_an_objection_sends_the_draft_back(toolbox):
    answer, provider = ask(toolbox, OPEN, submit(GOOD), verdict(False, "It is about locks."),
                           refuse("Not covered."))
    assert answer.status == "not_covered"
    assert answer.rejections[0][0].startswith("Second reading: It is about locks.")
    assert provider.seen[-1][-1].outputs[0].is_error


def test_an_answer_that_never_convinces_is_not_shown(toolbox):
    answer, _ = ask(toolbox, OPEN, *[submit(GOOD), verdict(False)] * (MAX_REPAIRS + 1))
    assert (answer.status, answer.statements) == ("rejected", [])


def test_a_draft_that_fails_the_plain_check_is_not_read_again(toolbox):
    answer, provider = ask(toolbox, OPEN, submit((CITE, "words that are not there")), refuse())
    assert answer.status == "not_covered"
    assert len(provider.seen) == 3


def test_no_verdict_means_no_answer(toolbox):
    answer, _ = ask(toolbox, OPEN, submit(GOOD), Reply("Looks fine to me."))
    assert (answer.status, answer.statements) == ("failed", [])


@pytest.mark.parametrize("same_subject, supported", [(True, False), (False, True), ("yes", True)])
def test_both_parts_must_be_a_plain_yes(toolbox, same_subject, supported):
    reply = call("give_verdict", reason="Why.", same_subject=same_subject, supported=supported)
    draft = Draft(True, [Statement("A.", [Quote(*GOOD)])])
    reason, _ = objection("?", draft, toolbox, ScriptedProvider(reply), 30)
    assert reason == "Why."


def test_a_long_table_is_shown_by_the_quoted_row(toolbox):
    cite = "1910.1000 Table Z-1"
    draft = Draft(True, [Statement("A.", [Quote(cite, "Acetone | 67-64-1 | 1000")])])
    provider = ScriptedProvider(verdict(True))
    objection("?", draft, toolbox, provider, 30)
    assert "Acetone" in provider.seen[0][0].text
    assert "Vinyl toluene" not in provider.seen[0][0].text


def test_an_unreachable_model_is_reported(toolbox):
    with pytest.raises(ProviderError):
        objection("?", Draft(True, []), toolbox, ScriptedProvider(ProviderError("gone")), 30)
