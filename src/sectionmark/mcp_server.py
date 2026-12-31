"""The lookup tools as an MCP server, for use from any MCP client over stdio.

The client brings its own model and writes its own answer, so there is no submit_answer
here. verify_quote offers the same check to a client that wants it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as McpToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from sectionmark.check import Quote, check_quote
from sectionmark.tools import Toolbox, ToolError, ToolResult

INSTRUCTIONS = """\
Text of 29 CFR Part 1910, the OSHA general industry standards. Search, then open a paragraph \
before relying on it: search results show only its first words. Cite paragraphs as \
29 CFR 1910.147(c)(4)(i). Construction (Part 1926), recordkeeping (Part 1904) and the text of \
appendices are not here. This is not legal or safety advice."""

Citation = Annotated[str, Field(description="For example 1910.147(c)(4)(i)")]


def build_server(toolbox: Toolbox) -> MCPServer:
    edition = toolbox.store.meta().get("edition", "")
    server = MCPServer("sectionmark", instructions=f"{INSTRUCTIONS} Text as of {edition}.")
    reads_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    def run(tool: Callable[..., ToolResult], *arguments) -> str:
        try:
            return tool(*arguments).text
        except ToolError as e:
            raise McpToolError(str(e)) from e

    @server.tool(annotations=reads_only)
    def search(
        query: Annotated[str, Field(description="What to look for, in the regulation's words")],
        limit: Annotated[int, Field(ge=1, le=20)] = 8,
    ) -> str:
        """Find paragraphs by meaning and by words. Shows the first words of each."""
        return run(toolbox.search, query, limit)

    @server.tool(annotations=reads_only)
    def open_paragraph(
        citation: Citation,
        find: Annotated[str, Field(
            description="For a long table or a list of definitions, the row or term to show")] = "",
    ) -> str:
        """Read a paragraph in full, with the paragraphs above and below it."""
        return run(toolbox.open_paragraph, citation, find)

    @server.tool(annotations=reads_only)
    def follow_reference(
        citation: Citation,
        reference: Annotated[str, Field(
            description='The words of the reference, such as "paragraph (c)(1) of this section"')],
    ) -> str:
        """Open what a paragraph refers to."""
        return run(toolbox.follow_reference, citation, reference)

    @server.tool(annotations=reads_only)
    def lookup_definition(
        term: str,
        section: Annotated[str, Field(description="Prefer the definition in this section")] = "",
    ) -> str:
        """What a term means in the regulation."""
        return run(toolbox.lookup_definition, term, section)

    @server.tool(annotations=reads_only)
    def verify_quote(citation: Citation, quote: str) -> str:
        """Check that a paragraph exists and contains these exact words."""
        problem = check_quote(Quote(citation, quote), None, toolbox.store)
        return problem or "Confirmed."

    return server

