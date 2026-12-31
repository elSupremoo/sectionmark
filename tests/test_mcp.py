import pytest
from mcp import Client

from sectionmark.mcp_server import build_server

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(toolbox):
    async with Client(build_server(toolbox), raise_exceptions=True) as client:
        yield client


async def test_the_tools_are_listed_as_read_only(client):
    tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == {
        "search", "open_paragraph", "follow_reference", "lookup_definition", "verify_quote"}
    assert all(t.annotations.read_only_hint for t in tools)
    assert all(t.description for t in tools)


async def test_search_and_open(client):
    found = await client.call_tool("search", {"query": "first aid supplies", "limit": 3})
    assert "1910.151(b)" in found.content[0].text
    opened = await client.call_tool("open_paragraph", {"citation": "29 CFR 1910.151(b)"})
    assert "Adequate first aid supplies shall be readily available." in opened.content[0].text


async def test_reference_and_definition(client):
    followed = await client.call_tool("follow_reference", {
        "citation": "1910.147(e)(3)", "reference": "paragraph (c)(4) of this section"})
    assert followed.content[0].text.startswith("1910.147(c)(4)")
    meaning = await client.call_tool("lookup_definition", {"term": "attendant"})
    assert "stationed outside" in meaning.content[0].text


async def test_a_mistake_is_an_error_the_model_can_read(client):
    result = await client.call_tool("open_paragraph", {"citation": "1910.151(z)"})
    assert result.is_error
    assert "1910.151 does" in result.content[0].text


async def test_verify_quote(client):
    async def verify(quote):
        result = await client.call_tool("verify_quote",
                                        {"citation": "1910.151(b)", "quote": quote})
        return result.content[0].text

    assert await verify("Adequate first aid supplies") == "Confirmed."
    assert "is not in the text" in await verify("a box of plasters")
