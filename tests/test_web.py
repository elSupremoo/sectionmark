import json
import re

import pytest
from fakes import ScriptedProvider, call, refuse, submit
from fastapi.testclient import TestClient

from sectionmark.answer import Answerer
from sectionmark.web import create_app
from sectionmark.web.view import label, pieces, place, table

CITE = "1910.147(c)(6)(i)"
QUOTE = "a periodic inspection of the energy control procedure at least annually"
OPEN = call("open_paragraph", citation=CITE, find="")


@pytest.fixture
def client(toolbox):
    def make(*replies):
        return TestClient(create_app(Answerer(toolbox, ScriptedProvider(*replies))))

    return make


def events(response):
    found = re.findall(r"event: (\w+)\ndata: (.*)\n\n", response.text)
    return [(kind, json.loads(data)) for kind, data in found]


def test_ask_streams_the_steps_and_then_the_answer(client):
    response = client(OPEN, submit((CITE, QUOTE))).get("/ask", params={"q": "How often?"})
    assert response.headers["content-type"].startswith("text/event-stream")
    found = events(response)
    assert [kind for kind, _ in found] == ["step", "step", "answer"]
    last = found[-1][1]
    assert last["answer"]["status"] == "answered"
    assert last["answer"]["statements"][0]["citations"] == [{"citation": CITE, "quote": QUOTE}]
    assert f"/p/{CITE}?quote=a+periodic" in last["html"]


def test_ask_streams_a_rejected_draft(client):
    replies = OPEN, submit((CITE, "words that are not there")), refuse("Not covered.")
    found = events(client(*replies).get("/ask", params={"q": "How often?"}))
    assert [kind for kind, _ in found] == ["step", "step", "rejected", "answer"]
    assert "does not answer this" in found[-1][1]["html"]


def test_ask_as_json(client):
    response = client(refuse("Construction.")).get(
        "/ask", params={"q": "Trench?"}, headers={"Accept": "application/json"})
    assert response.json()["status"] == "not_covered"
    assert response.json()["reason"] == "Construction."


@pytest.mark.parametrize("query", ["", "   ", "x" * 401])
def test_ask_refuses_an_empty_or_huge_question(client, query):
    assert client().get("/ask", params={"q": query}).status_code == 422


def test_the_page_works_without_javascript(client):
    page = client(OPEN, submit((CITE, QUOTE), text="Every year.")).get("/", params={"q": "When?"})
    assert "Every year." in page.text
    assert f"<mark>{QUOTE}</mark>" in page.text
    assert "not legal or safety advice" in page.text


def test_the_first_page_lists_the_sections(client):
    page = client().get("/")
    assert "Contents of Part 1910" in page.text
    assert "/p/1910.147" in page.text


def test_the_contents_as_a_fragment(client):
    fragment = client().get("/", headers={"X-Fragment": "1"}).text
    assert "Contents of Part 1910" in fragment
    assert "<html" not in fragment


def test_what_a_model_writes_is_escaped(client):
    page = client(refuse("<script>alert(1)</script>")).get("/", params={"q": "<b>x</b>"})
    assert "<script>alert" not in page.text
    assert "<b>x</b>" not in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]


def test_a_paragraph_as_a_page_and_as_a_fragment(client):
    c = client()
    page = c.get(f"/p/{CITE}", params={"quote": QUOTE})
    assert page.text.startswith("<!doctype html>")
    fragment = c.get(f"/p/{CITE}", params={"quote": QUOTE}, headers={"X-Fragment": "1"})
    assert "<html" not in fragment.text
    assert f"<mark>{QUOTE}</mark>" in fragment.text
    assert fragment.text.count('aria-current="true"') == 3  # (c), (6) and (i)


def test_paragraphs_with_quotes_and_spaces_in_their_names_can_be_opened(client):
    c = client()
    page = c.get('/p/1910.147(b) "Affected employee"')
    assert page.status_code == 200
    links = re.findall(r'href="(/p/[^"]+)"', c.get("/p/1910.147(b)").text)
    assert len(links) > 10
    assert all(c.get(link.replace("&#34;", '"')).status_code == 200 for link in links)


def test_a_paragraph_that_does_not_exist(client):
    c = client()
    assert "is not a paragraph of Part 1910" in c.get("/p/1910.147(z)").json()["detail"]
    page = c.get("/p/nonsense", headers={"Accept": "text/html"})
    assert page.status_code == 404
    assert "is not a paragraph" in page.text


def test_pieces_put_together_are_the_whole_text(store):
    for node_id in (CITE, "1910.147(c)(6)", "1910.151(b)"):
        node = store.get(node_id)
        for quote in ("", QUOTE, "Periodic inspection"):
            assert "".join(p.text for p in pieces(node, quote)) == node.full_text


def test_the_ladder_has_one_step_for_each_level(store):
    shown = place(store, store.get("1910.147(c)(6)(i)(A)"))
    assert [label(level.node) for level in shown.levels] == ["(c)", "(6)", "(i)", "(A)"]
    assert [m.label for m in shown.levels[-1].markers] == ["(A)", "(B)", "(C)", "(D)"]


def test_a_long_table_shows_the_rows_around_the_quote(store):
    node = store.get("1910.1000 Table Z-1")
    shown = table(node, "Acetone | 67-64-1 | 1000")
    assert len(shown.rows) < 12
    assert [cells[0] for cells, marked in shown.rows if marked] == ["Acetone"]
    assert shown.hidden + len(shown.rows) == len(table(node, everything=True).rows)
