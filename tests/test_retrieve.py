import pytest

from sectionmark.passages import MAX_WORDS, passages
from sectionmark.retrieve import MODES, Retriever, rrf
from sectionmark.store.base import search_words


def test_rrf_adds_the_reciprocal_ranks():
    scores = dict(rrf([["a", "b"], ["b", "c"]], k=60))
    assert scores["a"] == pytest.approx(1 / 61)
    assert scores["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert scores["c"] == pytest.approx(1 / 62)


def test_rrf_prefers_what_both_lists_have():
    assert [i for i, _ in rrf([["a", "b", "c"], ["d", "b", "e"]])][0] == "b"


def test_rrf_orders_ties_the_same_way_every_time():
    assert rrf([["b"], ["a"]]) == rrf([["a"], ["b"]])


def test_rrf_of_one_list_keeps_its_order():
    assert [i for i, _ in rrf([["z", "a", "m"]])] == ["z", "a", "m"]


def test_a_passage_carries_the_headings_and_the_lead_in(sample):
    p = next(p for p in passages(sample) if p.node_id == "1910.151(b)")
    assert "Medical services and first aid" in p.context
    item = next(p for p in passages(sample) if p.node_id == "1910.147(c)(7)(ii)(A)")
    assert "limitations of tags" in item.context
    assert item.body.startswith("Tags are essentially warning devices")


def test_long_text_is_split_and_nothing_is_lost(sample):
    parts = [p for p in passages(sample) if p.node_id == "1910.1000 Table Z-1"]
    assert len(parts) > 10
    assert [p.seq for p in parts] == list(range(len(parts)))
    assert any("Acetone" in p.body for p in parts)
    words = [p for p in passages(sample) if " Table" not in p.node_id and " table" not in p.node_id]
    assert max(len(p.body.split()) for p in words) <= MAX_WORDS * 1.5


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_finds_the_paragraph(retriever, mode):
    found = retriever.search("annual inspection of the energy control procedure", 10, mode)
    assert any(r.node.id.startswith("1910.147(c)(6)") for r in found)
    assert len({r.node.id for r in found}) == len(found)


def test_a_citation_goes_straight_to_its_paragraph(retriever):
    for query in ("1910.147(c)(4)(i)", "29 CFR 1910.147(c)(4)(i)", "§ 1910.147(c)(4)(i)"):
        found = retriever.search(query)
        assert [r.node.id for r in found] == ["1910.147(c)(4)(i)"]


def test_a_citation_inside_a_question_comes_first_and_only_once(retriever):
    found = [r.node.id for r in retriever.search("What does 1910.151(b) say about first aid?", 6)]
    assert found[0] == "1910.151(b)"
    assert found.count("1910.151(b)") == 1
    assert len(found) == 6


def test_punctuation_and_operators_in_a_query_are_harmless(retriever):
    for query in ('"', "a AND NOT (b", "lock* OR", "-- ; DROP TABLE nodes", "§§", "100%"):
        retriever.search(query)


def test_filler_words_are_dropped_unless_nothing_else_is_left():
    assert search_words("What is the limit for noise?") == ["limit", "noise"]
    assert search_words("what is it") == ["what", "is", "it"]
    assert search_words("?!") == []


def test_unknown_mode_is_refused(store):
    with pytest.raises(ValueError, match="bm25"):
        Retriever(store, None, mode="magic")


def test_a_row_of_a_long_table_carries_the_column_names(sample):
    rows = [p.body for p in passages(sample) if p.node_id == "1910.1000 Table Z-1"]
    acetone = next(r for r in rows if "Acetone" in r)
    assert "Substance: Acetone;" in acetone
    assert "ppm (a) ¹: 1000" in acetone


def test_passages_without_context_hold_only_the_paragraph(sample):
    assert all(p.context == "" and p.full == p.body for p in passages(sample, context=False))
