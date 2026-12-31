import pytest

from sectionmark.tools import CHILD_BUDGET, ToolError


def test_search_shows_only_the_start_and_opens_nothing(toolbox):
    result = toolbox.search("annual inspection of the energy control procedure")
    assert result.opened == []
    assert result.shown
    assert "Open a paragraph before you cite it" in result.text


def test_open_shows_parents_text_and_children(toolbox):
    result = toolbox.open_paragraph("29 CFR 1910.147(c)(6)(i)")
    assert result.opened[0] == "1910.147(c)(6)(i)"
    assert "1910.147(c)(6)" in result.opened
    assert "1910.147(c)(6)(i)(A)" in result.opened
    assert "at least annually" in result.text


def test_whatever_counts_as_opened_was_shown_in_full(toolbox, store):
    for cite in ("1910.147(c)", "1910.146(d)", "1910.134(d)", "1910.95(g)"):
        result = toolbox.open_paragraph(cite)
        for node_id in result.opened:
            assert store.get(node_id).full_text in result.text
        assert len(result.text) < CHILD_BUDGET * 3


def test_a_large_paragraph_lists_what_it_leaves_out(toolbox):
    result = toolbox.open_paragraph("1910.147(c)")
    assert result.shown
    assert not set(result.shown) & set(result.opened)


def test_a_long_list_puts_the_ones_asked_for_first(toolbox):
    name = '1910.146(b) "Retrieval system"'
    assert name not in toolbox.open_paragraph("1910.146(b)").opened
    assert name in toolbox.open_paragraph("1910.146(b)", "retrieval system").opened[:3]
    unknown = toolbox.open_paragraph("1910.146(b)", "zebra")
    assert unknown.opened == toolbox.open_paragraph("1910.146(b)").opened


def test_a_long_table_shows_the_rows_asked_for(toolbox):
    closed = toolbox.open_paragraph("1910.1000 Table Z-1")
    assert "Acetone" not in closed.text
    found = toolbox.open_paragraph("1910.1000 Table Z-1", "acetone")
    assert "Acetone" in found.text
    assert "Substance" in found.text  # the header row comes with it


def test_a_missing_paragraph_gets_a_useful_error(toolbox):
    with pytest.raises(ToolError, match=r"\(c\)\(99\) does not exist.*1910\.147\(c\)\(1\)"):
        toolbox.open_paragraph("1910.147(c)(99)")
    with pytest.raises(ToolError, match="not in Part 1910"):
        toolbox.open_paragraph("1910.9999")
    with pytest.raises(ToolError, match="not a citation"):
        toolbox.open_paragraph("the lockout rule")


def test_follow_reference_reads_it_from_where_it_stands(toolbox):
    words = "paragraph (c)(7)(ii) of this section"
    result = toolbox.follow_reference("1910.147(c)(6)(i)(D)", words)
    assert result.opened[0] == "1910.147(c)(7)(ii)"
    assert toolbox.follow_reference("1910.147(e)(3)", "(c)(4)").opened[0] == "1910.147(c)(4)"


def test_follow_reference_says_what_it_could_have_followed(toolbox):
    with pytest.raises(ToolError, match=r"refers to: 1910\.147\(c\)\(7\)\(ii\)"):
        toolbox.follow_reference("1910.147(c)(6)(i)(D)", "29 CFR 1926.501")


def test_definitions_by_term_abbreviation_and_plural(toolbox):
    for term in ("permit space", "Permit-required confined space", "permit spaces"):
        assert "engulfing an entrant" in toolbox.lookup_definition(term).text


def test_a_definition_from_the_section_asked_for_comes_first(toolbox):
    result = toolbox.lookup_definition("hazardous atmosphere", "1910.146(d)")
    assert result.opened[0] == '1910.146(b) "Hazardous atmosphere"'
    assert "19.5 percent" in result.text


def test_an_unknown_term_is_an_error(toolbox):
    with pytest.raises(ToolError, match="no definition"):
        toolbox.lookup_definition("flux capacitor")
