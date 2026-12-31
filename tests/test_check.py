import pytest

from sectionmark.check import Draft, Quote, Statement, check, cited_node, locate, normalise

CITE = "1910.147(c)(6)(i)"
TEXT = "The employer shall conduct a periodic inspection of the energy control procedure"


def draft(cite=CITE, quote=TEXT, text="Inspect the procedure every year."):
    return Draft(True, [Statement(text, [Quote(cite, quote)])])


def test_a_correct_draft_passes(store):
    assert check(draft(), {CITE}, store) == []


@pytest.mark.parametrize("cite", ["29 CFR 1910.147(c)(6)(i)", "§ 1910.147(c)(6)(i)",
                                  "1910.147 (c)(6)(i)"])
def test_the_ways_to_write_a_citation_are_equal(store, cite):
    assert check(draft(cite), {CITE}, store) == []


def test_a_paragraph_that_does_not_exist(store):
    assert "is not a paragraph" in check(draft("1910.147(c)(66)"), {CITE}, store)[0]
    assert "is not a paragraph" in check(draft("1926.501(b)"), {CITE}, store)[0]


def test_a_real_paragraph_that_was_not_opened(store):
    assert "was not opened" in check(draft(), {"1910.147(c)(4)"}, store)[0]


def test_a_quote_from_another_paragraph(store):
    other = "Adequate first aid supplies shall be readily available."
    assert "is not in the text" in check(draft(quote=other), {CITE}, store)[0]


def test_the_message_names_the_paragraph_that_has_the_words(store):
    parent = "1910.147(c)(6)"
    [problem] = check(draft(parent), {parent}, store)
    assert "It is in 1910.147(c)(6)(i)." in problem
    [problem] = check(draft(parent, quote=TEXT.replace("energy", "power")), {parent}, store)
    assert "1910.147(c)(6)(i) begins like it" in problem


def test_a_definition_is_cited_by_the_paragraph_that_holds_it(store):
    term = '1910.147(b) "Affected employee"'
    quote = store.get(term).full_text[:80]
    assert check(draft("1910.147(b)", quote), {"1910.147(b)", term}, store) == []
    assert cited_node(Quote("1910.147(b)", quote), store).id == term
    [problem] = check(draft("1910.147(b)", quote), {"1910.147(b)"}, store)
    assert f"{term} was not opened" in problem


def test_a_changed_word_is_caught(store):
    changed = TEXT.replace("shall", "should")
    assert "is not in the text" in check(draft(quote=changed), {CITE}, store)[0]


def test_two_pieces_joined_with_dots_are_caught(store):
    joined = "The employer shall conduct a periodic inspection ... at least annually"
    assert "is not in the text" in check(draft(quote=joined), {CITE}, store)[0]


def test_a_quote_too_short_to_mean_anything(store):
    assert "too short" in check(draft(quote="shall"), {CITE}, store)[0]


def test_every_statement_needs_a_citation(store):
    assert "has no citation" in check(Draft(True, [Statement("Trust me.")]), {CITE}, store)[0]


def test_an_answer_needs_statements_and_a_refusal_has_none(store):
    assert check(Draft(True), set(), store)
    assert check(Draft(False, reason="Not covered."), set(), store) == []
    assert check(Draft(False, draft().statements, "Not covered."), {CITE}, store)


def test_one_bad_citation_fails_the_answer_and_is_named(store):
    good, bad = draft().statements[0], draft("1910.147(c)(66)").statements[0]
    problems = check(Draft(True, [good, bad]), {CITE}, store)
    assert len(problems) == 1
    assert problems[0].startswith("Statement 2")


def test_typography_does_not_matter_but_words_do():
    assert normalise("“Danger:\u00a0Do  Not Use”") == '"danger: do not use"'
    assert locate("shall not—ever", "It SHALL not-ever happen")
    assert not locate("5 feet", "50-feet away")


def test_a_quote_is_located_in_the_original_text():
    text = "Note:  The “signal word”\nshall be 1½ inches high."
    start, end = locate('"signal word" shall be', text)
    assert text[start:end] == "signal word”\nshall be"
    start, end = locate("be 11/2 inches", text)
    assert text[start:end] == "be 1½ inches"
    assert locate("", text) is None
    assert locate("...", text) is None
