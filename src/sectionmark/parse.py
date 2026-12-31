"""Turn the eCFR XML of Part 1910 into citable nodes.

The XML is almost flat. A section is a list of <P> elements, and the legal
hierarchy exists only in the markers at the start of each paragraph:

    <P>(c) <I>General</I>-(1) <I>Program.</I> The employer shall ...</P>
    <P>(2) <I>Lockout/tagout.</I> (i) If an energy isolating device ...</P>

One element can open several levels, and a marker alone does not say which
level it is on: "(i)" is a roman numeral under (h)(2), or the letter after
(h). `read_markers` settles this for a whole section at once. It keeps the few
cheapest readings while it walks through the markers, so the paragraphs that
follow an ambiguous marker decide what it was.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from sectionmark.citation import join_path, references
from sectionmark.nodes import Node

# Private-use characters that mark italics while a paragraph is taken apart.
IT, END = "\ue000", "\ue001"
_ITALIC_CODES = {"01", "03", "04", "15"}
_SUPER = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


# --- text ------------------------------------------------------------------------------------


def _script(text: str, table: dict[int, int], fallback: str) -> str:
    text = text.strip()
    if re.fullmatch(r"[0-9+\- ]+", text):
        return text.replace(" ", ",").translate(table)
    return fallback.format(text) if text else ""


def render(elem: ET.Element) -> str:
    """Text of an element, with italics kept as marks and scripts as Unicode."""
    code = elem.get("T")
    if elem.tag in ("img", "MATH", "FTREF"):
        return ""
    if elem.tag == "br":
        return " "
    inner = elem.text or ""
    for child in elem:
        inner += render(child) + (child.tail or "")
    if elem.tag in ("sup", "SU") or (elem.tag == "E" and code == "51"):
        return _script(inner, _SUPER, "[{}]")
    if elem.tag == "sub" or (elem.tag == "E" and code in ("52", "54")):
        return _script(inner, _SUB, "_{}")
    if elem.tag in ("I", "em") or (elem.tag == "E" and code in _ITALIC_CODES):
        return f"{IT}{inner}{END}"
    return inner


def squeeze(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\b([cm]?m|ft|feet|in|inch|inches|meters?) ([²³])", r"\1\2", text)


def plain(text: str) -> str:
    return squeeze(text.replace(IT, "").replace(END, ""))


def has_figure(elem: ET.Element) -> bool:
    return any(e.tag in ("img", "MATH") for e in elem.iter())


# --- markers ---------------------------------------------------------------------------------

_MARK = rf"\(\s*(?P<it>{IT}?)\s*(?P<text>[A-Za-z]{{1,5}}|\d{{1,3}})\s*{END}?\s*\)"
_RANGE = rf"(?:\s*(?:-|–|—|through)\s*\(\s*{IT}?(?P<last>[A-Za-z]{{1,5}}|\d{{1,3}}){END}?\s*\))?"
_LEAD = re.compile(rf"\s*{_MARK}{_RANGE}\s*")
_ITALIC_RUN = re.compile(rf"\s*{IT}(?P<run>[^{IT}{END}]*){END}")


@dataclass
class Mark:
    text: str
    italic: bool = False
    last: str = ""  # end of a "(3)-(5) [Reserved]" range
    heading: str = ""


@dataclass
class Item:
    """One element of a section, before its place in the hierarchy is known."""

    kind: str  # marked | flush | definition | note | table
    marks: list[Mark] = field(default_factory=list)
    text: str = ""
    term: str = ""
    title: str = ""
    figure: bool = False
    paths: list[tuple] = field(default_factory=list)  # filled in by read_markers


# "(b) When must I provide overflow piping? (1) You must ...": a heading without italics.
_PLAIN_HEADING = re.compile(rf"(?P<head>[A-Z][^.?:;(){IT}]{{3,90}}[.?])\s*(?=\(\s*(?:1|i|A)\s*\))")
_ITALIC_HEADING = re.compile(
    rf"\s*(?P<head>{IT}[^{IT}{END}]*{END}(?:\s*[-–—]\s*{IT}[^{IT}{END}]*{END})*)"
    r"(?P<tail>\s*\)?\s*[.:]?\s*[-–—]?\s*)"
)


def take_marks(raw: str) -> tuple[list[Mark], str]:
    """Split the leading markers, and any headings between them, from the text."""
    marks: list[Mark] = []
    # "<I>Definitions. Atmospheric tank</I> means": a heading and a term in one italic run
    rest = re.sub(rf"{IT}(Definitions?\.) ([^{END}]+{END})", rf"{IT}\1{END} {IT}\2", raw)
    while m := _LEAD.match(rest):
        mark = Mark(m["text"], bool(m["it"]), m["last"] or "")
        marks.append(mark)
        rest = rest[m.end() :]
        if h := _PLAIN_HEADING.match(rest):
            mark.heading = plain(h["head"])
            rest = rest[h.end() :]
        elif h := _ITALIC_HEADING.match(rest):
            following = rest[h.end() :]
            ended = re.search(r"[.?:—–-]\s*$", plain(h["head"])) or h["tail"].strip()
            if ended or not following:
                mark.heading = re.sub(r"[\s—–-]+$", "", plain(h["head"] + h["tail"]))
                rest = following
    return marks, rest


def _alpha(text: str) -> int | None:
    if len(set(text)) != 1 or len(text) > 3:
        return None
    return (len(text) - 1) * 26 + ord(text[0].lower()) - 96


_ROMAN = re.compile(r"(x{0,3}|xl|lx{0,3})(ix|iv|v?i{0,3})")


def _roman(text: str) -> int | None:
    low = text.lower()
    if not low or not _ROMAN.fullmatch(low):
        return None
    values = {"i": 1, "v": 5, "x": 10, "l": 50}
    total = 0
    for ch, nxt in zip(low, low[1:] + " ", strict=True):
        v = values[ch]
        total += -v if values.get(nxt, 0) > v else v
    return total


def _forms(text: str) -> list[tuple[str, int]]:
    """What a marker can be on its own: a digit, a letter, a roman numeral."""
    if text.isdigit():
        return [("digit", int(text))]
    out = []
    case = "upper" if text.isupper() else "lower"
    if (n := _alpha(text)) is not None:
        out.append((case, n))
    if case == "lower" and (n := _roman(text)) is not None:
        out.append(("roman", n))
    return out


# (level, form, italic): the CFR scheme is (a)(1)(i)(A)(1)(i), the last two in
# italics. Older OSHA sections use an italic lower-case letter at level four, and
# 1910.1030(d)(4)(iii) goes one level deeper, to an italic capital.
_SCHEME = [
    (1, "lower", False),
    (2, "digit", False),
    (3, "roman", False),
    (4, "upper", False),
    (4, "lower", True),
    (5, "digit", True),
    (6, "roman", True),
    (7, "upper", True),
]
CHILD, WRONG_FACE, GAP, SKIP, BACK = 0.1, 2.0, 3.0, 4.0, 10.0
BEAM = 32

# A state is (outer, inner). `outer` is the path in the scheme above, as
# (label, number) pairs. `inner` is None, or the path inside the unnumbered
# definition that is open, as (label, number, form) triples.
State = tuple[tuple, tuple | None]


def _step(number: int, previous: int) -> float:
    if number == previous + 1:
        return 0.0
    return GAP if number > previous else BACK


def _moves(state: State, mark: Mark, above: int, above_inner: int) -> list[tuple[float, State]]:
    outer, inner = state
    readings = _forms(mark.text)
    label = mark.last or mark.text  # after "(3)-(5) [Reserved]" the place is (5)
    ends = dict(_forms(mark.last)) if mark.last else {}
    moves: list[tuple[float, State]] = []
    for form, number in readings:
        end = ends.get(form, number)
        for level, want, italic in _SCHEME:
            if want != form or level <= above:
                continue
            cost = 0.0 if italic == mark.italic else WRONG_FACE
            if level <= len(outer):
                cost += _step(number, outer[level - 1][1])
            else:
                cost += CHILD + _step(number, 0) + SKIP * (level - len(outer) - 1)
                if inner is not None:
                    cost += GAP
            path = outer[: level - 1] + ((None, 0),) * (level - 1 - len(outer))
            moves.append((cost, (path + ((label, end),), None)))
        if inner is None:
            continue
        for depth in range(above_inner, len(inner)):
            if inner[depth][2] == form:
                cost = _step(number, inner[depth][1])
                moves.append((cost, (outer, inner[:depth] + ((label, end, form),))))
        if form not in {i[2] for i in inner}:
            cost = 2.5 * CHILD + _step(number, 0)
            moves.append((cost, (outer, inner + ((label, end, form),))))
    return moves


def read_markers(items: list[Item]) -> None:
    """Choose a level for every marker in a section and store the paths."""
    beam: list[tuple[float, State, tuple | None]] = [(0.0, ((), None), None)]
    for item in items:
        if item.kind == "definition":
            beam = _prune([(c, (state[0], ()), (state, back)) for c, state, back in beam])
            continue
        for position, mark in enumerate(item.marks):
            grown = []
            for cost, state, back in beam:
                outer, inner = state
                # A later marker in the same element must be deeper than the one before it.
                above = len(outer) if position and inner is None else 0
                above_inner = len(inner) if position and inner else 0
                if position and inner:
                    above = 99
                for extra, new in _moves(state, mark, above, above_inner):
                    grown.append((cost + extra, new, (state, back)))
            # No reading fits: it was not a marker after all, so keep the place.
            beam = _prune(grown) or [(c + BACK, s, (s, b)) for c, s, b in beam]
    _, state, back = beam[0]
    states = [state]
    while back is not None:
        state, back = back
        states.append(state)
    states.reverse()
    step = 1
    for item in items:
        if item.kind == "definition":
            step += 1
            continue
        for _ in item.marks:
            item.paths.append(states[step])
            step += 1


def _prune(beam: list) -> list:
    best: dict[State, tuple] = {}
    for entry in sorted(beam, key=lambda e: e[0]):
        best.setdefault(entry[1], entry)
    return list(best.values())[:BEAM]


# --- tables ----------------------------------------------------------------------------------


def table_rows(table: ET.Element) -> tuple[list[str], list[list[str]]]:
    """Header labels and body rows, with row and column spans filled in."""

    def grid(rows: list[ET.Element]) -> list[list[str]]:
        filled: dict[tuple[int, int], str] = {}
        width = 0
        for r, row in enumerate(rows):
            c = 0
            for cell in row:
                while (r, c) in filled:
                    c += 1
                value = plain(render(cell))
                for dr in range(int(cell.get("rowspan") or 1)):
                    for dc in range(int(cell.get("colspan") or 1)):
                        filled[(r + dr, c + dc)] = value if not dc else ""
                c += int(cell.get("colspan") or 1)
                width = max(width, c)
        return [[filled.get((r, c), "") for c in range(width)] for r in range(len(rows))]

    head_rows = [tr for head in table.iter("THEAD") for tr in head.iter("TR")]
    body_rows = [tr for body in table.iter("TBODY") for tr in body.iter("TR")]
    # A spanning label belongs to every column below it, so repeat it before joining.
    labels: list[str] = []
    head = grid(head_rows)
    spans = [[int(c.get("colspan") or 1) for c in tr] for tr in head_rows]
    for r, row in enumerate(head):
        if any(s > 1 for s in spans[r]):
            for c in range(1, len(row)):
                if not row[c] and not (r and head[r - 1][c]):
                    row[c] = row[c - 1]
    for c in range(len(head[0]) if head else 0):
        parts = list(dict.fromkeys(row[c] for row in head if row[c]))
        labels.append(" / ".join(parts))
    return labels, grid(body_rows)


def table_item(elem: ET.Element) -> Item:
    title, lines = "", []
    for table in elem.iter("TABLE"):
        caption = table.find("CAPTION")
        if caption is not None:
            title = title or plain(render(caption))
        labels, rows = table_rows(table)
        if any(labels):
            lines.append(" | ".join(labels))
        lines += [" | ".join(row).rstrip(" |") for row in rows if any(row)]
        for foot in table.iter("TFOOT"):
            lines += [t for tr in foot.iter("TR") if (t := plain(render(tr)))]
    return Item("table", title=title, text="\n".join(lines))


# --- sections --------------------------------------------------------------------------------

_APPENDIX = re.compile(r"Appendix(?:es)?\s+([A-Z](?:-(?:\d+|[IVX]+))?)?\s*(?:to|,|—|$)", re.I)
_NOT_A_TERM = re.compile(r"(note|exception|example)\b|(caution|warning)\W*$", re.I)
_MEANS = re.compile(r"(?P<term>[^.;:]{1,120}?),? (?:shall )?means?\b")


def term_of(raw: str, defining: bool) -> str:
    """The term a paragraph defines, or "". Terms open the paragraph in italics.

    "Combination ladder means ...", with only "Combination" in italics, still defines
    "Combination ladder". Without "means", the paragraph must sit among definitions.
    """
    run = _ITALIC_RUN.match(raw)
    if not run or _NOT_A_TERM.match(plain(run["run"])):
        return ""
    italic = plain(run["run"]).strip(" .,:;—–-")
    means = _MEANS.match(plain(raw))
    if means and len(means["term"]) >= len(italic) and len(means["term"].split()) <= 10:
        return re.sub(r"^The term ", "", means["term"]).strip(" .,:;—–-")
    return italic if defining else ""


_RUN_ON = re.compile(
    rf"(?<=[.;]) (?=\(\s*{IT}?(?P<text>[A-Za-z]{{1,4}}|\d{{1,2}}){END}?\s*\)\s*{IT}?[A-Z])"
)


def split_run_on(raw: str, seen: dict[str, int]) -> list[str]:
    """Split "(ii) ... shaking. (iii) Laundering ..." where the source runs two together.

    `seen` holds the last number of each form in the section, so only a marker that
    continues an open list splits the text. "(1) ...; or (2) ..." inside a sentence stays.
    """
    pieces, start = [], 0
    for mark in take_marks(raw)[0]:
        seen.update(_forms(mark.last or mark.text))
    for m in _RUN_ON.finditer(raw):
        nexts = [(f, n) for f, n in _forms(m["text"]) if n > 1 and seen.get(f) == n - 1]
        if nexts:
            pieces.append(raw[start : m.start()])
            start = m.end()
            seen.update(nexts)
    return [*pieces, raw[start:]]


def section_items(section: ET.Element) -> tuple[list[Item], list[str]]:
    """The elements of a section in order, and the titles of its appendices."""
    items: list[Item] = []
    appendices: list[str] = []
    in_appendix = False
    seen: dict[str, int] = {}
    scope = DefinitionScope("efinition" in plain(render(section.find("HEAD"))))
    for elem in section:
        tag = elem.tag
        heads = [plain(render(h)) for h in elem.iter() if h.tag == "HD1"]
        titles = [h for h in heads if h.lower().startswith("append")]
        if titles or in_appendix:
            in_appendix = True
            appendices += titles
            continue
        if tag in ("HEAD", "CITA", "EDNOTE", "APPRO", "BCAP", "TCAP"):
            continue
        if tag in ("img", "MATH"):
            if items:
                items[-1].figure = True
            continue
        if tag in ("NOTE", "EXAMPLE"):
            text = "\n".join(t for c in elem if (t := plain(render(c))))
            text = re.sub(r"^(note|example):?\n", lambda m: m[0].strip() + " ", text, flags=re.I)
            items.append(Item("note", text=text, figure=has_figure(elem)))
            continue
        if tag == "DIV":
            items.append(table_item(elem))
            continue
        if tag != "P":
            parts = list(elem) if tag == "EXTRACT" else [elem]
            text = "\n".join(t for c in parts if (t := plain(render(c))))
            items.append(Item("flush", text=text, figure=has_figure(elem)))
            continue
        for raw in split_run_on(render(elem), seen):
            marks, rest = take_marks(raw)
            scope.read(marks)
            items += paragraph_items(raw, marks, rest, scope.open, has_figure(elem))
    return items, appendices


def paragraph_items(raw: str, marks: list[Mark], rest: str, defining: bool, figure: bool):
    """Yield the item or items that one <P> holds."""
    if not marks:
        term = term_of(raw, defining)
        yield Item("definition" if term else "flush", term=term, text=plain(raw), figure=figure)
        return
    opens = "efinition" in marks[-1].heading
    term = term_of(rest, defining)
    if opens and term:  # "(b) Definitions. Atmospheric tank means ..."
        yield Item("marked", marks=marks)
        yield Item("definition", term=term, text=plain(rest), figure=figure)
        return
    if defining and not term and not opens and marks[-1].heading and plain(rest):
        term = marks[-1].heading.rstrip(".")
    yield Item("marked", marks=marks, text=plain(rest), term=term, figure=figure)


class DefinitionScope:
    """Whether the paragraphs being read are definitions.

    A paragraph headed "Definitions" opens the scope, and the next paragraph on the same
    level closes it: (c) after "(b) Definitions", (2) after "(1) Definitions".
    """

    def __init__(self, whole_section: bool):
        self.whole_section = whole_section
        self.closes_at: set[tuple[str, int, bool]] = set()

    @property
    def open(self) -> bool:
        return self.whole_section or bool(self.closes_at)

    def read(self, marks: list[Mark]) -> None:
        for mark in marks:
            if any((f, n, mark.italic) in self.closes_at for f, n in _forms(mark.text)):
                self.closes_at = set()
            if "efinition" in mark.heading:
                self.closes_at = {(f, n + 1, mark.italic) for f, n in _forms(mark.text)}


def build_section(section: ET.Element, subpart: str, order: int) -> list[Node]:
    number = section.get("N", "")
    title = re.sub(r"^§+\s*1910\.[\d.\-–]+\s*", "", plain(render(section.find("HEAD"))))
    sec_id = f"1910.{number.split('.')[1].split('-')[0]}"
    root = Node(sec_id, "section", sec_id, subpart, None, order, 0, heading=title,
                reserved="[Reserved]" in title)
    nodes: dict[str, Node] = {sec_id: root}
    items, appendices = section_items(section)
    read_markers(items)

    def add(node_id: str, kind: str, parent: str, **fields) -> Node:
        base, n = node_id, 2
        while node_id in nodes:  # a marker the source repeats
            node_id = f"{base} [{n}]"
            n += 1
        node = Node(node_id, kind, sec_id, subpart, parent, order + len(nodes),
                    nodes[parent].depth + 1, **fields)
        nodes[node_id] = node
        return node

    def place(outer: tuple, inner: tuple | None) -> tuple[str, str]:
        base = sec_id + join_path(label for label, _ in outer if label)
        if inner is not None:
            base = open_definition
            path = [label for label, _, _ in inner]
        else:
            base = sec_id
            path = [label for label, _ in outer if label]
        parent = base
        for i in range(len(path) - 1, 0, -1):
            if base + join_path(path[:i]) in nodes:
                parent = base + join_path(path[:i])
                break
        return base + join_path(path), parent

    current = root  # flush text, notes and tables attach to the last paragraph
    marked = root  # definitions attach to the last numbered paragraph
    open_definition = ""
    for item in items:
        if item.kind == "marked":
            for i, (mark, (outer, inner)) in enumerate(zip(item.marks, item.paths, strict=True)):
                node_id, parent = place(outer, inner)
                final = i == len(item.marks) - 1
                if mark.last:  # a range names two paragraphs; the last one is added below
                    first = node_id[: node_id.rindex("(")] + f"({mark.text})"
                    add(first, "paragraph", parent, text="[Reserved]", reserved=True)
                current = add(
                    node_id,
                    "definition" if final and item.term else "paragraph",
                    parent,
                    heading=mark.heading,
                    text=item.text if final else "",
                    term=item.term if final else "",
                    reserved=final and item.text == "[Reserved]",
                )
                if inner is None:
                    marked = current
            current.has_figure |= item.figure
        elif item.kind == "definition":
            current = add(f'{marked.id} "{item.term}"', "definition", marked.id,
                          text=item.text, term=item.term, has_figure=item.figure)
            open_definition = current.id
        elif item.kind == "table":
            if m := re.match(r"Table ([A-Z]{1,2}-\d+(?:-\d+)?[A-Za-z]?|[IVX]+|\d+)\b", item.title):
                add(f"{sec_id} Table {m[1].upper()}", "table", sec_id,
                    heading=item.title, text=item.text)
            else:
                n = sum(x.kind == "table" and x.parent == current.id for x in nodes.values())
                add(f"{current.id} table" + (f" {n + 1}" if n else ""), "table", current.id,
                    heading=item.title, text=item.text)
        elif item.kind == "note":
            n = sum(x.kind == "note" and x.parent == current.id for x in nodes.values())
            add(f"{current.id} note" + (f" {n + 1}" if n else ""), "note", current.id,
                text=item.text, has_figure=item.figure)
        elif item.text:
            current.text = f"{current.text}\n{item.text}".strip()
            current.has_figure |= item.figure
        else:
            current.has_figure |= item.figure
    for heading in appendices:
        m = _APPENDIX.match(heading)
        if m and m[1] and f"{sec_id} Appendix {m[1].upper()}" not in nodes:
            add(f"{sec_id} Appendix {m[1].upper()}", "appendix", sec_id, heading=heading)
    return list(nodes.values())


def parse_part(path: str | Path) -> list[Node]:
    root = ET.parse(path).getroot()
    nodes: list[Node] = []
    subpart, letter = "", ""
    # Document order, not subpart by subpart: in the source, the <DIV6> of Subpart Z is
    # empty and its sections follow it as siblings.
    for div in root.iter():
        if div.tag == "DIV6":
            subpart, letter = plain(render(div.find("HEAD"))), div.get("N", "")
        elif div.tag == "DIV8":
            nodes += build_section(div, subpart, len(nodes))
        elif div.tag == "DIV9":
            heading = plain(render(div.find("HEAD")))
            m = _APPENDIX.match(heading)
            node_id = f"Subpart {letter} Appendix" + (f" {m[1].upper()}" if m and m[1] else "")
            if all(n.id != node_id for n in nodes):
                nodes.append(Node(node_id, "appendix", f"Subpart {letter}", subpart, None,
                                  len(nodes), 0, heading=heading))
    ids = {n.id for n in nodes}
    for node in nodes:
        node.refs = references(node.full_text, node.id, ids.__contains__)
    return nodes
