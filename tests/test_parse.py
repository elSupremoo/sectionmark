from xml.etree import ElementTree as ET

import pytest

from sectionmark.parse import build_section


def section(*body: str, head: str = "§ 1910.900 Test section.", number: str = "1910.900"):
    xml = f'<DIV8 N="{number}" TYPE="SECTION"><HEAD>{head}</HEAD>{"".join(body)}</DIV8>'
    return build_section(ET.fromstring(xml), "Subpart X", 0)


def paths(nodes):
    return [n.id.removeprefix("1910.900") for n in nodes[1:]]


def p(*texts: str) -> list[str]:
    return [f"<P>{t}</P>" for t in texts]


def test_one_element_can_open_several_levels():
    nodes = section(*p("(c) <I>General</I>—(1) <I>Program.</I> (i) The employer shall act.",
                       "(ii) And keep records."))
    assert paths(nodes) == ["(c)", "(c)(1)", "(c)(1)(i)", "(c)(1)(ii)"]
    assert [n.heading for n in nodes[1:4]] == ["General", "Program.", ""]
    assert nodes[3].text == "The employer shall act."
    assert nodes[3].parent == "1910.900(c)(1)"


def test_i_after_h_is_a_letter_when_j_follows():
    nodes = section(*p("(h) Eight.", "(1) One.", "(2) Two.", "(i) Nine.", "(j) Ten."))
    assert paths(nodes) == ["(h)", "(h)(1)", "(h)(2)", "(i)", "(j)"]


def test_i_after_h_is_a_numeral_when_ii_follows():
    nodes = section(*p("(h) Eight.", "(1) One.", "(2) Two.", "(i) First.", "(ii) Second.",
                       "(i) Nine.", "(1) One."))
    assert paths(nodes) == ["(h)", "(h)(1)", "(h)(2)", "(h)(2)(i)", "(h)(2)(ii)", "(i)", "(i)(1)"]


def test_a_last_i_after_h_is_a_letter():
    assert paths(section(*p("(h) Eight.", "(1) One.", "(i) Nine.")))[-1] == "(i)"


def test_v_and_x_can_be_letters_too():
    nodes = section(*p("(u) U.", "(1) One.", "(i) A.", "(ii) B.", "(v) V.", "(w) W."))
    assert paths(nodes)[-2:] == ["(v)", "(w)"]


def test_italic_digits_are_the_fifth_level():
    nodes = section(*p("(a) A.", "(1) One.", "(i) I.", "(A) Cap.", "(<I>1</I>) Deep.",
                       "(<I>2</I>) Deep two.", "(2) Two."))
    assert paths(nodes)[-3:] == ["(a)(1)(i)(A)(1)", "(a)(1)(i)(A)(2)", "(a)(2)"]


def test_older_sections_use_italic_letters_at_the_fourth_level():
    nodes = section(*p("(b) B.", "(2) Two.", "(iv) Four.", "(<I>a</I>) Tanks.", "(<I>b</I>) Vents.",
                       "(v) Five."))
    assert paths(nodes)[-3:] == ["(b)(2)(iv)(a)", "(b)(2)(iv)(b)", "(b)(2)(v)"]


def test_heading_without_italics():
    nodes = section(*p("(b) When must I provide piping? (1) You must provide it for a tank having:",
                       "(i) A large capacity."))
    assert paths(nodes) == ["(b)", "(b)(1)", "(b)(1)(i)"]
    assert nodes[1].heading == "When must I provide piping?"


def test_an_inline_list_stays_in_its_paragraph():
    nodes = section(*p("(a) Procedures show that (1) service is essential; and (2) it is safe."))
    assert paths(nodes) == ["(a)"]


def test_run_on_paragraphs_are_split():
    nodes = section(*p("(a) A.", "(1) One.", "(i) First.",
                       "(ii) No blowing or shaking. (iii) Laundering shall be done wet.",
                       "(iv) Fourth."))
    assert paths(nodes)[-3:] == ["(a)(1)(ii)", "(a)(1)(iii)", "(a)(1)(iv)"]
    assert nodes[-2].text == "Laundering shall be done wet."


def test_reserved_range_moves_the_place_forward():
    nodes = section(*p("(a) A.", "(1) One.", "(2)-(4) [Reserved]", "(5) Five."))
    assert paths(nodes) == ["(a)", "(a)(1)", "(a)(2)", "(a)(4)", "(a)(5)"]
    assert [n.reserved for n in nodes[1:]] == [False, False, True, True, False]


def test_definitions_are_cited_by_term():
    nodes = section(*p("(b) <I>Definitions.</I>", "<I>Energized.</I> Connected to a source.",
                       "<I>Combination</I> ladder means a ladder of two kinds.",
                       "(c) <I>General.</I> Be safe."))
    assert paths(nodes) == ["(b)", '(b) "Energized"', '(b) "Combination ladder"', "(c)"]
    assert nodes[2].kind == "definition"
    assert nodes[4].kind == "paragraph"


def test_heading_and_first_term_in_one_italic_run():
    nodes = section(*p("(b) <I>Definitions. Atmospheric tank</I> means a tank."))
    assert paths(nodes) == ["(b)", '(b) "Atmospheric tank"']


def test_numbered_items_inside_a_definition_belong_to_it():
    nodes = section(*p("(b) <I>Definitions.</I>", "<I>Hazard</I> means:", "(1) Fire; or",
                       "(2) Shock.", "<I>Other</I> means else.", "(c) Next."))
    assert paths(nodes) == ["(b)", '(b) "Hazard"', '(b) "Hazard"(1)', '(b) "Hazard"(2)',
                            '(b) "Other"', "(c)"]


def test_flush_text_joins_the_paragraph_before_it():
    nodes = section(*p("(a) First."), "<FP>Second.</FP>", "<EXTRACT><P>Third.</P></EXTRACT>")
    assert nodes[1].text == "First.\nSecond.\nThird."


def test_note_hangs_under_the_paragraph_it_follows():
    nodes = section(*p("(a) A."), "<NOTE><HED>Note:</HED><P>Minor work.</P></NOTE>", *p("(b) B."))
    assert paths(nodes) == ["(a)", "(a) note", "(b)"]
    assert nodes[2].text == "Note: Minor work."


TABLE = """<DIV><DIV><TABLE>{caption}<THEAD>
<TR><TH rowspan="2">Substance</TH><TH colspan="2">Limit</TH></TR>
<TR><TH>ppm</TH><TH>mg/m<sup>3</sup></TH></TR>
</THEAD><TBODY><TR><TD>Acetone</TD><TD>1000</TD><TD>2400</TD></TR>
<TR><TD>Acrylamide</TD><TD/><TD>0.3</TD></TR></TBODY></TABLE></DIV></DIV>"""


def test_table_with_a_caption():
    caption = "<CAPTION><P>Table Z-1—Limits</P></CAPTION>"
    table = section(*p("(a) A."), TABLE.format(caption=caption))[-1]
    assert table.id == "1910.900 Table Z-1"
    assert table.parent == "1910.900"
    assert table.text.splitlines() == [
        "Substance | Limit / ppm | Limit / mg/m³", "Acetone | 1000 | 2400", "Acrylamide |  | 0.3"]


def test_table_without_a_caption_hangs_under_its_paragraph():
    assert paths(section(*p("(a) A."), TABLE.format(caption="")))[-1] == "(a) table"


def test_appendix_text_is_left_out_but_its_title_is_kept():
    nodes = section(*p("(a) A."),
                    "<EXTRACT><HD1>Appendix A to § 1910.900—Fit Testing (Mandatory)</HD1>"
                    "<P>1. Not indexed.</P></EXTRACT>")
    assert paths(nodes) == ["(a)", " Appendix A"]
    assert nodes[-1].kind == "appendix"
    assert nodes[-1].text == ""


def test_a_figure_is_flagged_where_it_was_left_out():
    nodes = section(*p("(a) A."), "<img src='x.gif'/>", *p("(b) B."))
    assert [n.has_figure for n in nodes[1:]] == [True, False]


# --- the real file ----------------------------------------------------------------------------


def test_subpart_z_is_not_lost(by_id):
    """In the source, Subpart Z's element is empty and its sections come after it."""
    assert by_id["1910.1200(h)(1)"].subpart.startswith("Subpart Z")
    assert sum(n.kind == "section" for n in by_id.values()) == 204


@pytest.mark.parametrize(
    ("node_id", "starts"),
    [
        ("1910.147(c)(4)(i)", "Procedures shall be developed, documented and utilized"),
        ("1910.147(c)(6)(i)(A)", "The periodic inspection shall be perfomed"),
        ("1910.1030(d)(4)(iii)(A)(3)(ii)(B)", "Constructed to contain all contents"),
        ("1910.106(b)(2)(iv)(b)", "Normal vents shall be sized"),
        ("1910.1001(h)(3)(iii)", "Laundering of contaminated clothing"),
    ],
)
def test_known_paragraphs(by_id, node_id, starts):
    assert by_id[node_id].text.startswith(starts)


def test_ids_are_unique_and_parents_exist(part, by_id):
    assert len(by_id) == len(part)
    assert all(n.parent in by_id for n in part if n.parent)


def test_agreement_with_ecfr(part):
    from conftest import ROOT

    from sectionmark.check_parser import compare

    report = compare(part, ROOT / "data" / "check" / "ecfr_ids_2026-12-01.txt")
    assert report["only_ecfr_missed"] == []
    assert report["same_id"] >= 16_890
    assert report["defined_terms_same_wording"] >= 910
