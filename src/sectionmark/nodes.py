from __future__ import annotations

from dataclasses import dataclass, field

KINDS = ("section", "paragraph", "definition", "note", "table", "appendix")


@dataclass
class Node:
    """One citable piece of the regulation."""

    id: str
    kind: str
    section: str
    subpart: str
    parent: str | None
    order: int
    depth: int
    heading: str = ""
    text: str = ""
    term: str = ""
    has_figure: bool = False  # a figure or formula image here is not reproduced
    reserved: bool = False
    refs: list[tuple[str, bool]] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        between = "\n" if self.kind == "table" else " "
        return f"{self.heading}{between}{self.text}".strip()
