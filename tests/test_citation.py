import pytest

from sectionmark.citation import display, find, parse, references


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1910.147", "1910.147"),
        ("29 CFR 1910.147(c)(4)(i)", "1910.147(c)(4)(i)"),
        ("29 C.F.R. § 1910.147 (c) (4)(i).", "1910.147(c)(4)(i)"),
        ("§1910.147(b) “Affected employee”", '1910.147(b) "Affected employee"'),
        ('1910.269(x) "Hazardous atmosphere"(5)', '1910.269(x) "Hazardous atmosphere"(5)'),
        ("1910.147(c)(4)(i) note", "1910.147(c)(4)(i) note"),
        ("1910.147(c)(4)(i) note 2", "1910.147(c)(4)(i) note 2"),
        ("29 CFR 1910.1000, Table z-1", "1910.1000 Table Z-1"),
        ("1910.104(b)(3)(v) table", "1910.104(b)(3)(v) table"),
        ("1910.134 Appendix B-1", "1910.134 Appendix B-1"),
        ("29 CFR Part 1910, Subpart I Appendix A", "Subpart I Appendix A"),
        ("Appendix A to Subpart I", "Subpart I Appendix A"),
    ],
)
def test_parse(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize("text", ["", "1926.501(b)", "paragraph (c)", "1910.147(c) or more"])
def test_parse_refuses_what_is_not_one_citation(text):
    assert parse(text) is None


def test_display_round_trips():
    for node_id in ("1910.147(b) \"Energized\"", "1910.147(c)", "Subpart I Appendix A",
                    "1910.1000 Table Z-1"):
        assert parse(display(node_id)) == node_id


def test_find_keeps_order_and_drops_repeats():
    text = "Is 1910.147(c)(6) stricter than 29 CFR 1910.333(b)(2)? See 1910.147(c)(6)."
    assert find(text) == ["1910.147(c)(6)", "1910.333(b)(2)"]


def refs(text, source, known):
    return references(text, source, set(known).__contains__)


def test_reference_to_this_section():
    assert refs("See paragraph (c)(4) of this section.", "1910.147(d)", ["1910.147(c)(4)"]) == [
        ("1910.147(c)(4)", True)
    ]


def test_elided_reference_takes_the_level_of_the_item_before_it():
    text = "Exception to paragraphs (c)(2) and (3) of this section."
    known = ["1910.25(c)(2)", "1910.25(c)(3)"]
    assert refs(text, "1910.25(c)(5)", known) == [(k, True) for k in known]


def test_reference_to_another_section():
    text = "as required by paragraph (f) of § 1910.134 and by § 1910.28(b)(1) and (2)"
    known = ["1910.134(f)", "1910.28(b)(1)", "1910.28(b)(2)"]
    assert {t for t, ok in refs(text, "1910.1(a)", known) if ok} == set(known)


def test_missing_target_is_reported_not_hidden():
    assert refs("see paragraph (z) of this section", "1910.147(a)", []) == [("1910.147(z)", False)]


def test_a_table_may_be_named_in_lower_case():
    text = "in accordance with table J-1 of this section"
    assert references(text, "1910.141(c)(1)(i)", lambda i: True) == [("1910.141 Table J-1", True)]
