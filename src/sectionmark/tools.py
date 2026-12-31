"""The four tools. The answering loop and the MCP server call the same code."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sectionmark import citation
from sectionmark.nodes import Node
from sectionmark.retrieve import Retriever
from sectionmark.store import Store
from sectionmark.store.base import search_words, term_keys

SNIPPET_WORDS = 30
CHILD_BUDGET = 3500  # characters of subparagraphs shown with a paragraph
LONG_TABLE = 40  # rows; above this, only the rows asked for are shown


class ToolError(Exception):
    """A mistake the caller can correct, worded for the caller."""


@dataclass
class ToolResult:
    text: str
    opened: list[str] = field(default_factory=list)  # nodes whose full text is in `text`
    shown: list[str] = field(default_factory=list)  # nodes that are only listed


def _snippet(text: str) -> str:
    words = text.replace("\n", " / ").split()
    return " ".join(words[:SNIPPET_WORDS]) + (" ..." if len(words) > SNIPPET_WORDS else "")


class Toolbox:
    def __init__(self, store: Store, retriever: Retriever):
        self.store, self.retriever = store, retriever

    # --- search -----------------------------------------------------------------------------

    def search(self, query: str, limit: int = 8) -> ToolResult:
        """Find paragraphs by meaning and by words. Shows only the start of each one."""
        query = " ".join(query.split())[:500]
        if not query:
            raise ToolError("The query is empty.")
        results = self.retriever.search(query, max(1, min(limit, 20)))
        if not results:
            return ToolResult("No paragraph matches.")
        lines = []
        for n, r in enumerate(results, start=1):
            passage_text = r.node.full_text
            if r.node.kind == "table":
                passage_text = self._table(r.node, query)
            lines.append(f"{n}. {r.node.id}\n   {self._where(r.node)}\n   {_snippet(passage_text)}")
        lines.append("These are only the first words. Open a paragraph before you cite it.")
        return ToolResult("\n".join(lines), shown=[r.node.id for r in results])

    # --- open -------------------------------------------------------------------------------

    def open_paragraph(self, cite: str, find: str = "") -> ToolResult:
        """The full text of a paragraph, with what is above it and what is below it."""
        node = self._node(cite)
        opened, shown = [node.id], []
        lines = [node.id, f"Section: {self._section_title(node)}"]
        above = [a for a in self.store.ancestors(node) if a.kind != "section" and a.full_text]
        if above:
            lines.append("Above it:")
            for a in above:
                lines.append(f"  {a.id}: {a.full_text}")
                opened.append(a.id)
        lines.append("Text:")
        lines.append("  " + (self._table(node, find) if node.kind == "table" else self._text(node)))
        below, budget = [], CHILD_BUDGET
        for child in self._matching_first(self._descendants(node), find):
            entry = f"  {child.id}: {child.full_text}"
            if child.kind == "table":
                entry = f"  {child.id}: a table. Open it to read it."
                shown.append(child.id)
            elif child.reserved or not child.full_text:
                continue
            elif len(entry) <= budget:
                budget -= len(entry)
                opened.append(child.id)
            else:
                entry = f"  {child.id}: {_snippet(child.full_text)} (open it to read it)"
                shown.append(child.id)
            below.append(entry)
            if len(shown) > 12:
                below.append("  More paragraphs follow. Open a deeper one to see them.")
                break
        if below:
            lines.append("Below it:")
            lines += below
        targets = [target for target, found in node.refs if found]
        if targets:
            lines.append("It refers to: " + "; ".join(targets))
        return ToolResult("\n".join(lines), opened, shown)

    def in_place(self, cite: str, quote: str) -> str:
        """A paragraph with what is above it and the title of its section, without the rest."""
        node = self._node(cite)
        above = [f"{a.id}: {a.full_text}" for a in self.store.ancestors(node)
                 if a.kind != "section" and a.full_text]
        text = self._table(node, quote) if node.kind == "table" else self._text(node)
        return "\n".join([f"Section: {self._section_title(node)}", *above, f"{node.id}: {text}"])

    def follow_reference(self, cite: str, reference: str) -> ToolResult:
        """Open what a paragraph refers to, for example "paragraph (c)(1) of this section"."""
        node = self._node(cite)
        exists = lambda i: self.store.resolve(i) is not None  # noqa: E731
        text = reference.strip()
        if re.match(r"\(", text):
            text = f"paragraph {text}"
        found = [t for t, ok in citation.references(text, node.id, exists) if ok]
        if not found:
            known = [t for t, ok in node.refs if ok]
            hint = f" {node.id} refers to: {'; '.join(known)}." if known else ""
            raise ToolError(f'"{reference}" does not lead to a paragraph in Part 1910.{hint}')
        return self.open_paragraph(found[0])

    # --- definitions ------------------------------------------------------------------------

    def lookup_definition(self, term: str, section: str = "") -> ToolResult:
        """What a term means. Most definitions apply only to the section that holds them."""
        found: list[Node] = []
        for key in term_keys(term):
            for form in (key, re.sub(r"s$", "", key), f"{key}s"):
                found += [n for n in self.store.defined(form) if n not in found]
        if not found:
            raise ToolError(f'Part 1910 has no definition of "{term}" under that name.'
                            " Search for it instead.")
        home = citation.section_of(citation.parse(section) or "") if section else ""
        found.sort(key=lambda n: n.section != home)
        if home and found[0].section == home:
            others = [n.id for n in found if n.section != home]
            found = [n for n in found if n.section == home]
        else:
            others = [n.id for n in found[4:]]
            found = found[:4]
        lines, opened = [], []
        for n in found:
            lines.append(f"{n.id} (in {self._section_title(n)})\n  {n.full_text}")
            opened.append(n.id)
            for child in self._descendants(n):
                lines.append(f"  {child.id}: {child.full_text}")
                opened.append(child.id)
        if others:
            lines.append("Also defined in: " + "; ".join(others[:12]))
        return ToolResult("\n".join(lines), opened, others[:12])

    # --- helpers ----------------------------------------------------------------------------

    def _node(self, cite: str) -> Node:
        node_id = citation.parse(cite)
        if node_id is None:
            raise ToolError(f'"{cite}" is not a citation. Write it like 1910.147(c)(4)(i).')
        node = self.store.resolve(node_id)
        if node:
            return node
        nearest, trimmed = None, node_id
        while nearest is None and (cut := max(trimmed.rfind("("), trimmed.rfind(" "))) > 0:
            trimmed = trimmed[:cut].strip()
            nearest = self.store.get(trimmed)
        if nearest is None:
            raise ToolError(f"{node_id} is not in Part 1910.")
        below = "; ".join(c.id for c in self.store.children(nearest.id)[:12])
        raise ToolError(f"{node_id} does not exist. {nearest.id} does"
                        + (f", and it holds: {below}." if below else "."))

    @staticmethod
    def _matching_first(nodes: list[Node], find: str) -> list[Node]:
        """A definitions paragraph can have a hundred below it. The ones asked for go on top."""
        words = {w for w in search_words(find) if len(w) > 2}
        scores = {n.id: sum(w in n.full_text.lower() for w in words) for n in nodes}
        best = max(scores.values(), default=0)
        return sorted(nodes, key=lambda n: not best or scores[n.id] < best)

    def _descendants(self, node: Node) -> list[Node]:
        out: list[Node] = []
        for child in self.store.children(node.id):
            out.append(child)
            if child.kind != "table":
                out += self._descendants(child)
        return out

    def _section_title(self, node: Node) -> str:
        section = self.store.get(node.section)
        return f"{section.id} {section.heading}" if section else node.subpart

    def _where(self, node: Node) -> str:
        parts = [a.heading.rstrip(".") for a in self.store.ancestors(node) if a.heading]
        return " > ".join(parts) or node.subpart

    @staticmethod
    def _text(node: Node) -> str:
        text = node.full_text or "(no text of its own)"
        if node.kind == "appendix":
            text += "\n  (The text of appendices is not in this index.)"
        if node.has_figure:
            text += "\n  (A figure or formula printed here is not reproduced.)"
        return text

    @staticmethod
    def _table(node: Node, find: str) -> str:
        lines = node.text.split("\n")
        if len(lines) <= LONG_TABLE:
            return node.full_text
        words = {w for w in search_words(find) if len(w) > 2}
        scored = [(sum(w in line.lower() for w in words), i) for i, line in enumerate(lines[1:], 1)]
        best = max((s for s, _ in scored), default=0)
        rows = [lines[i] for s, i in scored if best and s == best][:15]
        note = (f"({len(lines) - 1} rows. Shown: rows that match.)" if rows else
                f"({len(lines) - 1} rows. Open it again with `find`, such as a substance name.)")
        return "\n".join([node.heading, lines[0], *rows, note])
