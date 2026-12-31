"""The same checks for both stores."""

import os
import subprocess

import pytest
from conftest import fill
from fakes import HashEmbedder

from sectionmark.store import open_store

IMAGE = "pgvector/pgvector:pg17"


def docker_is_running() -> bool:
    try:
        done = subprocess.run(["docker", "info"], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


@pytest.fixture(scope="module")
def postgres_url():
    if url := os.environ.get("SECTIONMARK_TEST_PG_URL"):
        yield url
        return
    pytest.importorskip("psycopg", reason="needs `uv sync --extra postgres`")
    if not docker_is_running():
        pytest.skip("Docker is not running. Start it, or set SECTIONMARK_TEST_PG_URL.")
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer(IMAGE, driver=None) as container:
        yield container.get_connection_url()


@pytest.fixture(scope="module", params=["sqlite", pytest.param("postgres",
                                                               marks=pytest.mark.postgres)])
def any_store(request, sample, tmp_path_factory):
    if request.param == "sqlite":
        target = str(tmp_path_factory.mktemp("store") / "test.db")
    else:
        target = request.getfixturevalue("postgres_url")
    store = fill(open_store(target), sample)
    yield store
    store.close()


def test_nodes_come_back_as_they_went_in(any_store, sample):
    for node in sample[::97]:
        assert any_store.get(node.id) == node
    assert any_store.get("1910.147(z)") is None


def test_children_are_in_the_order_of_the_text(any_store):
    ids = [n.id for n in any_store.children("1910.147(c)(6)(i)")]
    assert ids == [f"1910.147(c)(6)(i)({x})" for x in "ABCD"]


def test_ancestors_run_from_the_section_down(any_store):
    node = any_store.get("1910.147(c)(6)(i)(A)")
    assert [a.id for a in any_store.ancestors(node)] == [
        "1910.147", "1910.147(c)", "1910.147(c)(6)", "1910.147(c)(6)(i)"]


def test_definitions_are_found_by_term(any_store):
    found = any_store.defined("affected employee")
    assert [n.id for n in found] == ['1910.147(b) "Affected employee"']


def test_text_search_finds_other_forms_of_a_word(any_store):
    found = [h.node_id for h in any_store.match_text("inspecting energy control procedures", 10)]
    assert any(i.startswith("1910.147(c)(6)") for i in found)


def test_text_search_returns_each_paragraph_once(any_store):
    found = [h.node_id for h in any_store.match_text("ppm mg/m3 substance", 20)]
    assert len(found) == len(set(found))


def test_vector_search_puts_the_same_text_first(any_store):
    passage = any_store.passage("1910.151(b)", 0)
    vector = HashEmbedder().query(f"{passage.context}\n{passage.body}")
    hits = any_store.match_vector(vector, 5)
    assert hits[0].node_id == "1910.151(b)"
    assert hits[0].score == pytest.approx(1.0, abs=1e-4)


def test_meta(any_store):
    assert any_store.meta()["edition"] == "2026-12-01"


def test_building_twice_replaces_the_old_index(any_store, sample):
    fill(any_store, sample)
    assert len(any_store.children("1910.147(c)(6)(i)")) == 4
