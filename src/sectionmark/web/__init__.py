"""The web page and the API."""

from __future__ import annotations

import datetime
import itertools
import json
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote as percent
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, PackageLoader

from sectionmark import citation
from sectionmark.answer import Answerer, Event
from sectionmark.web.view import place

LONGEST_QUESTION = 400
EXAMPLES = (
    "How often do lockout procedures have to be inspected?",
    "What is the exposure limit for acetone?",
    "Can the attendant step into a permit space to help?",
    "How deep can a trench be before it needs shoring?",
)
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                               "form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def paragraph_url(node_id: str, quote: str = "") -> str:
    path = "/p/" + percent(node_id, safe="()")
    return f"{path}?{urlencode({'quote': quote})}" if quote else path


def day(iso: str) -> str:
    try:
        date = datetime.date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{date:%B} {date.day}, {date.year}"


def ecfr_url(node_id: str, edition: str) -> str:
    anchor = node_id.split(" ")[0]
    section = citation.section_of(anchor)
    return f"https://www.ecfr.gov/on/{edition}/title-29/section-{section}" + (
        f"#p-{percent(anchor, safe='()')}" if anchor != section else "")


def create_app(answerer: Answerer) -> FastAPI:
    store = answerer.toolbox.store
    edition = store.meta().get("edition", "")
    pages = Environment(loader=PackageLoader("sectionmark.web"), autoescape=True,
                        trim_blocks=True, lstrip_blocks=True)
    pages.globals.update(url=paragraph_url, edition=day(edition), examples=EXAMPLES,
                         model=answerer.provider.name, longest=LONGEST_QUESTION,
                         ecfr=lambda node_id: ecfr_url(node_id, edition))
    subparts = [(name, list(sections)) for name, sections in
                itertools.groupby(store.sections(), key=lambda n: n.subpart)]

    app = FastAPI(title="sectionmark", docs_url=None, redoc_url=None, openapi_url="/openapi.json",
                  description="Questions about 29 CFR Part 1910, answered with citations.")
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    def render(name: str, **values) -> str:
        return pages.get_template(name).render(**values)

    def find(cite: str):
        node_id = citation.parse(cite)
        node = store.resolve(node_id) if node_id else None
        if node is None:
            raise HTTPException(404, f"{cite} is not a paragraph of Part 1910.")
        return node

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, q: str = Query("", max_length=LONGEST_QUESTION)):
        """The page. With a question and no JavaScript, the answer is in the page itself.
        `X-Fragment` asks for the contents without the page around them."""
        if request.headers.get("x-fragment"):
            return render("contents.html", subparts=subparts)
        answer = answerer.ask(q) if q.strip() else None
        shown = None
        if answer and answer.statements:
            first = answer.statements[0].citations[0]
            shown = place(store, store.get(first.citation), first.quote)
        return render("page.html", question=q, answer=answer, place=shown, subparts=subparts)

    @app.get("/p/{cite:path}", response_class=HTMLResponse)
    def paragraph(request: Request, cite: str, quote: str = Query("", max_length=2000),
                  whole: bool = False):
        """One paragraph in its place. `X-Fragment` asks for it without the page around it."""
        shown = place(store, find(cite), quote, whole)
        if request.headers.get("x-fragment"):
            return render("paragraph.html", place=shown, quote=quote)
        return render("page.html", question="", answer=None, place=shown, quote=quote,
                      subparts=subparts)

    @app.get("/ask")
    def ask(request: Request, q: str = Query(min_length=1, max_length=LONGEST_QUESTION)):
        """Answer a question. Server-sent events while it works: `step` and `rejected`, then one
        `answer`. With `Accept: application/json`, only the answer, as JSON."""
        if not q.strip():
            raise HTTPException(422, "The question is empty.")
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse(answerer.ask(q).as_dict())
        return StreamingResponse(stream(answerer.run(q)), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    def stream(events: Iterator[Event]) -> Iterator[str]:
        for event in events:
            data = {"html": render("event.html", event=event)}
            if event.answer:
                data["answer"] = event.answer.as_dict()
            yield f"event: {event.kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    @app.exception_handler(HTTPException)
    async def problem(request: Request, error: HTTPException):
        if "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(render("page.html", question="", answer=None, place=None,
                                       problem=error.detail, subparts=subparts),
                                error.status_code)
        return JSONResponse({"detail": error.detail}, error.status_code)

    return app
