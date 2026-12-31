"""The citation grammar: reading, writing and finding references to Part 1910.

Every node in the index has one id, and the id is its citation without the
"29 CFR" prefix:

    1910.147                              a section
    1910.147(c)(4)(i)                     a paragraph
    1910.147(b) "Affected employee"       an unnumbered definition
    1910.269(x) "Hazardous atmosphere"(5) a numbered item inside a definition
    1910.147(c)(4)(i) note                a note printed after that paragraph
    1910.1000 Table Z-1                   a captioned table
    1910.104(b)(3)(v) table               a table without a caption
    1910.134 Appendix A                   an appendix (title only)
    Subpart I Appendix A                  an appendix to a subpart (title only)
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

MARKER = r"\(\s*[A-Za-z0-9]{1,5}\s*\)"
_PREFIX = r"(?:29\s*C\.?\s*F\.?\s*R\.?\s*)?(?:part\s+)?(?:§+\s*)?"
_SUFFIX = (
    r"(?:"
    r"\s*\"(?P<term>[^\"]{1,120})\"(?P<inner>(?:\s*" + MARKER + r")*)"
    r")?"
    r"(?:"
    r"[\s,]*(?P<note>note|table)(?:\s+(?P<num>\d{1,2}))?(?![\w-])"
    r"|[\s,]*table\s+(?P<table>[A-Z]{1,2}-\d+(?:-\d+)?[A-Za-z]?|[IVX]+|\d+)(?![\w-])"
    r"|[\s,]*app(?:endix|\.)\s+(?P<app>[A-Z](?:-(?:\d+|[IVX]+))?)(?![\w-])"
    r")?"
)
CITATION = re.compile(
    _PREFIX + r"1910\.(?P<sec>\d{1,4})(?!\d)(?P<path>(?:\s*" + MARKER + r")*)" + _SUFFIX,
    re.IGNORECASE,
)
SUBPART_APPENDIX = re.compile(
    r"subpart\s+(?P<sub>[A-Z]{1,2}),?\s+app(?:endix|\.)(?:\s+(?P<app>[A-Z]))?(?![\w-])"
    r"|app(?:endix|\.)(?:\s+(?P<app2>[A-Z]))?\s+to\s+subpart\s+(?P<sub2>[A-Z]{1,2})(?![\w-])",
    re.IGNORECASE,
)


def split_path(path: str) -> tuple[str, ...]:
    """'(c)(4)(i)' -> ('c', '4', 'i')"""
    return tuple(m.strip("() \t") for m in re.findall(MARKER, path))


def join_path(markers: Iterable[str]) -> str:
    return "".join(f"({m})" for m in markers)


def section_of(node_id: str) -> str:
    m = re.match(r"1910\.\d+", node_id)
    return m.group(0) if m else node_id


def display(node_id: str) -> str:
    """The id as it is shown to people."""
    text = re.sub(r'"([^"]*)"', "\u201c\\1\u201d", node_id)
    return f"29 CFR Part 1910, {text}" if text.startswith("Subpart") else f"29 CFR {text}"


def straighten(text: str) -> str:
    return text.replace("\u201c", '"').replace("\u201d", '"').replace("\u00a0", " ")


def _id_from_match(m: re.Match[str]) -> str:
    node_id = f"1910.{int(m['sec'])}" + join_path(split_path(m["path"] or ""))
    if m["term"]:
        node_id += f' "{" ".join(m["term"].split())}"' + join_path(split_path(m["inner"] or ""))
    if m["note"]:
        node_id += f" {m['note'].lower()}"
        if m["num"] and m["num"] != "1":
            node_id += f" {int(m['num'])}"
    elif m["table"]:
        node_id = f"1910.{int(m['sec'])} Table {m['table'].upper()}"
    elif m["app"]:
        node_id = f"1910.{int(m['sec'])} Appendix {m['app'].upper()}"
    return node_id


def _subpart_id(m: re.Match[str]) -> str:
    letter = m["app"] or m["app2"]
    return f"Subpart {(m['sub'] or m['sub2']).upper()} Appendix" + (
        f" {letter.upper()}" if letter else ""
    )


def parse(text: str) -> str | None:
    """Read one citation that is the whole string. None if it is not a citation."""
    text = straighten(text).strip().rstrip(".;,")
    if m := CITATION.fullmatch(text):
        return _id_from_match(m)
    stripped = re.sub(r"^29\s*CFR\s*(?:part\s*1910)?,?\s*", "", text, flags=re.IGNORECASE)
    if m := SUBPART_APPENDIX.fullmatch(stripped):
        return _subpart_id(m)
    return None


def find(text: str) -> list[str]:
    """Every full citation inside a longer text, in order, without repeats."""
    text = straighten(text)
    found = [(m.start(), _id_from_match(m)) for m in CITATION.finditer(text)]
    found += [(m.start(), _subpart_id(m)) for m in SUBPART_APPENDIX.finditer(text)]
    return list(dict.fromkeys(node_id for _, node_id in sorted(found)))


# --- references inside regulation text -------------------------------------------------------

_GROUP = r"(?:" + MARKER + r")+"
_LIST = _GROUP + r"(?:\s*(?:,|;|and|or|through|to|and/or)\s*(?:and\s+|or\s+)?" + _GROUP + r")*"
_PARAGRAPHS = re.compile(
    r"paragraphs?\s+(?P<list>" + _LIST + r")"
    r"(?:\s+(?:of|in|to)\s+(?:§\s*)?(?P<sec>1910\.\d{1,4}))?",
    re.IGNORECASE,
)
_SECTION_LIST = re.compile(
    r"1910\.\d{1,4}(?:" + MARKER + r")*(?P<more>(?:\s*(?:,|and|or|through)\s*(?:and\s+|or\s+)?"
    + _GROUP + r")+)"
)
_NAMED = re.compile(r"\b[Tt]able\s+(?P<table>[A-Z]{1,2}-\d+(?:-\d+)?)\b")


def _form(marker: str) -> str:
    if marker.isdigit():
        return "digit"
    return "upper" if marker.isupper() else "lower"


def _expand(first: tuple[str, ...], group: tuple[str, ...]) -> list[tuple[str, ...]]:
    """Readings of an elided item: after (c)(2), "(3)" can mean (c)(3)."""
    readings = [group] if _form(group[0]) == "lower" else []
    for i in range(len(first) - 1, -1, -1):
        if _form(first[i]) == _form(group[0]):
            readings.append(first[:i] + group)
    return readings + ([group] if group not in readings else [])


def references(text: str, source_id: str, exists: Callable[[str], bool]) -> list[tuple[str, bool]]:
    """References made by a paragraph, as (target id, whether that id exists).

    Relative forms are resolved from the paragraph that contains them:
    "paragraph (c)(3) of this section", "paragraphs (c)(2) and (3)". Where the
    text allows several readings, the first one that exists is taken.
    """
    text = straighten(text)
    section = section_of(source_id)
    source_path = split_path(source_id[len(section):].split('"')[0].split(" ")[0])
    out: dict[str, bool] = {}

    def add(sec: str, readings: list[tuple[str, ...]]) -> tuple[str, ...]:
        for r in readings:
            if exists(sec + join_path(r)):
                out[sec + join_path(r)] = True
                return r
        out.setdefault(sec + join_path(readings[0]), False)
        return readings[0]

    for node_id in find(text):
        out[node_id] = exists(node_id)
    for m in _SECTION_LIST.finditer(text):
        head = parse(text[m.start() : m.start("more")]) or section
        last = split_path(head[len(section_of(head)) :])
        for group in re.findall(_GROUP, m["more"]):
            last = add(section_of(head), _expand(last, split_path(group)))
    for m in _PARAGRAPHS.finditer(text):
        sec = m["sec"] or section
        last: tuple[str, ...] | None = None
        for group in re.findall(_GROUP, m["list"]):
            path = split_path(group)
            readings = _expand(last, path) if last else [path]
            if not m["sec"]:  # "paragraph (2) of this paragraph": try the enclosing levels too
                readings += [source_path[:i] + path for i in range(len(source_path), 0, -1)]
            last = add(sec, readings)
    for m in _NAMED.finditer(text):
        node_id = f"{section} Table {m['table'].upper()}"
        if node_id not in out and exists(node_id):
            out[node_id] = True
    out.pop(source_id, None)
    return list(out.items())
