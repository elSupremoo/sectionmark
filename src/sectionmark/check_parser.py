"""Compare the parser's paragraph ids with the ids eCFR gives the same text.

eCFR's site renders the regulation with its own parser and puts an id on every
paragraph it recognises. The list in data/check was saved once. It was not used
to build the index, only to find mistakes in it.
"""

from __future__ import annotations

import re
from pathlib import Path

from sectionmark.citation import split_path
from sectionmark.nodes import Node

_NUMBERED = re.compile(r"1910\.\d+(?:\([A-Za-z0-9]{1,5}\))+")


def _key(text: str) -> str:
    return re.sub(r"\W+", " ", text).strip().lower()


def compare(nodes: list[Node], ids_file: str | Path) -> dict:
    lines = [
        line for line in Path(ids_file).read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    theirs = {line for line in lines if _NUMBERED.fullmatch(line)}
    by_id = {n.id: n for n in nodes}
    ours = {i for i in by_id if _NUMBERED.fullmatch(i)}

    inline, missed = [], []
    for node_id in sorted(theirs - ours):
        parent = node_id
        while parent not in by_id:
            parent = parent[: parent.rindex("(")]
        rest = split_path(node_id[len(parent) :])
        inside = all(f"({m})" in by_id[parent].full_text for m in rest)
        (inline if inside else missed).append(node_id)
    extra = sorted(ours - theirs)
    reserved = [i for i in extra if by_id[i].reserved]

    terms = {_key(line) for line in lines if "\u201c" in line}
    our_terms = {_key(n.id) for n in nodes if n.kind == "definition" and '"' in n.id}
    refs = [(n.id, target, found) for n in nodes for target, found in n.refs]
    return {
        "nodes": len(nodes),
        "numbered_paragraphs": len(ours),
        "numbered_paragraphs_ecfr": len(theirs),
        "same_id": len(ours & theirs),
        "only_ecfr_inline_lists": len(inline),
        "only_ecfr_missed": missed,
        "only_here_reserved": len(reserved),
        "only_here_other": [i for i in extra if not by_id[i].reserved],
        "defined_terms_ecfr": len(terms),
        "defined_terms_here": len(our_terms),
        "defined_terms_same_wording": len(terms & our_terms),
        "references": len(refs),
        "references_without_a_target": len([r for r in refs if not r[2]]),
    }
