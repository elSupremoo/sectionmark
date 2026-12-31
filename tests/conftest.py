from __future__ import annotations

from pathlib import Path

import pytest

from sectionmark.parse import parse_part

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "data" / "raw" / "29cfr1910_2026-12-01.xml"


@pytest.fixture(scope="session")
def part():
    """Every node of the real regulation, parsed once."""
    return parse_part(SOURCE)


@pytest.fixture(scope="session")
def by_id(part):
    return {n.id: n for n in part}
