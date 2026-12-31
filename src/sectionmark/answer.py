"""The answering loop: the model asks for tools, reads, and submits an answer to be checked."""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from typing import Any

from sectionmark.check import Draft, Quote, Statement, check, cited_node
from sectionmark.providers.base import (
    Provider,
    ProviderDown,
    ProviderError,
    Reply,
    Results,
    ToolCall,
    ToolOutput,
    ToolSpec,
    User,
)
from sectionmark.reading import objection
from sectionmark.tools import Toolbox, ToolError, ToolResult

MAX_REPAIRS = 2  # drafts the checker may send back before the run ends without an answer

SYSTEM = """\
You answer questions about 29 CFR Part 1910, the OSHA general industry safety standards.
Use only the text you open with the tools. Never answer from memory.

How to work:
1. Read the search results you are given. If none fits, search again with other words. Use the \
regulation's own terms: "powered industrial truck" for forklift, "energy control" for lockout.
2. Open the paragraph that seems to answer the question and read it. Follow its references and \
look up defined terms if the answer depends on them. For a long table, pass `find`.
3. Check that the paragraph covers this situation. Read the title of its section: a section about \
one industry, substance, machine or kind of site has rules for that only.
4. If the question asks for two things, find the paragraph for each. Search again for the second.
5. Call submit_answer.

How to answer:
- One to three short statements in plain words. Give the number, time limit or condition asked for.
- Every statement needs a citation: the paragraph that says it, as written in the tool result, \
and a quote copied word for word from that paragraph. No dots in the middle of a quote.
- Many questions are not covered by Part 1910: construction sites, injury recordkeeping, wages, \
transport, environmental rules. If the text does not answer the question, set answered to false \
and give the reason. Do not offer a rule about something else instead."""


def _object(**properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _string(description: str) -> dict:
    return {"type": "string", "description": description}


TOOLS = [
    ToolSpec("search", "Find paragraphs by meaning and by words. Shows the first words of each.",
             _object(query=_string("What to look for, in the words of a regulation"))),
    ToolSpec("open_paragraph",
             "Read a paragraph in full, with the paragraphs above and below it.",
             _object(citation=_string("For example 1910.147(c)(4)(i) or 1910.1000 Table Z-1"),
                     find=_string("For a long table, the row to show, such as a substance name. "
                                  "For a list of definitions, the term. Otherwise empty"))),
    ToolSpec("follow_reference", "Open what a paragraph refers to.",
             _object(citation=_string("The paragraph that contains the reference"),
                     reference=_string('Its words, for example "paragraph (c)(1) of this section"'
                                       ))),
    ToolSpec("lookup_definition", "What a term means in the regulation.",
             _object(term=_string("The term"),
                     section=_string("The section the question is about, or empty"))),
    ToolSpec("submit_answer", "Give the final answer. It is checked before anyone sees it.",
             _object(
                 answered={"type": "boolean",
                           "description": "False if Part 1910 does not answer the question"},
                 statements={"type": "array", "description": "Empty if answered is false",
                             "items": _object(
                                 text=_string("One statement in plain words"),
                                 citations={"type": "array", "items": _object(
                                     paragraph=_string("The paragraph that says it"),
                                     quote=_string("Words copied from that paragraph"))})},
                 reason=_string("If answered is false, why. Otherwise empty"))),
]


@dataclass
class Step:
    tool: str
    arguments: dict[str, Any]
    summary: str
    ok: bool = True


@dataclass
class Answer:
    """status is answered, not_covered, rejected (by the checker) or failed."""

    question: str
    status: str
    statements: list[Statement] = field(default_factory=list)
    reason: str = ""
    problems: list[str] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    rejections: list[list[str]] = field(default_factory=list)
    model: str = ""
    seconds: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    repeated: int = 0
    down: bool = False  # it failed because the model could not be reached

    def count(self, reply: Reply) -> None:
        self.tokens_in += reply.tokens_in
        self.tokens_out += reply.tokens_out
        self.repeated += reply.repeated

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Event:
    kind: str  # step, rejected or answer
    step: Step | None = None
    problems: list[str] = field(default_factory=list)
    answer: Answer | None = None


def read_draft(arguments: dict[str, Any]) -> Draft:
    """The arguments of submit_answer. Local models do not always keep to the schema."""
    statements = []
    given = arguments.get("statements")
    for s in given if isinstance(given, list) else []:
        s = s if isinstance(s, dict) else {"text": str(s)}
        quotes = [Quote(str(c.get("paragraph", "")), str(c.get("quote", "")))
                  for c in s.get("citations") or [] if isinstance(c, dict)]
        statements.append(Statement(str(s.get("text", "")), quotes))
    answered = arguments.get("answered")
    if isinstance(answered, str):
        answered = answered.strip().lower() == "true"
    if answered is None:
        answered = bool(statements)
    return Draft(bool(answered), statements, str(arguments.get("reason") or ""))


class Answerer:
    def __init__(self, toolbox: Toolbox, provider: Provider, max_steps: int = 8,
                 time_limit: float = 180.0, second_reading: bool = False):
        self.toolbox, self.provider, self.second_reading = toolbox, provider, second_reading
        self.max_steps, self.time_limit = max_steps, time_limit

    def ask(self, question: str) -> Answer:
        for event in self.run(question):
            if event.answer:
                return event.answer
        raise AssertionError("every run ends with an answer event")

    def run(self, question: str) -> Iterator[Event]:
        """Yields what happens, ending with one event that holds the answer."""
        question = " ".join(question.split())
        start = time.monotonic()
        answer = Answer(question, "failed", model=self.provider.name)
        opened: dict[str, None] = {}

        def finish(status: str, **values: Any) -> Event:
            answer.status, answer.opened = status, list(opened)
            answer.seconds = round(time.monotonic() - start, 2)
            for name, value in values.items():
                setattr(answer, name, value)
            return Event("answer", answer=answer)

        # Every run needs a first search, so the code does it and saves the model a turn.
        step, output = self._use(ToolCall("first", "search", {"query": question}), opened)
        answer.steps.append(step)
        yield Event("step", step=step)
        history: list = [User(f"Question: {question}\n\nSearch results:\n{output.text}")]

        for number in range(1, self.max_steps + 1):
            left = self.time_limit - (time.monotonic() - start)
            if left <= 0:
                yield finish("failed", reason="No answer within the time limit.")
                return
            try:
                reply = self.provider.reply(SYSTEM, TOOLS, history, left)
            except ProviderError as e:
                yield finish("failed", reason=str(e), down=isinstance(e, ProviderDown))
                return
            answer.count(reply)
            history.append(reply)
            last = number == self.max_steps - 1
            if not reply.calls:
                history.append(User("Call submit_answer to give your answer." if last else
                                    "Use a tool, or call submit_answer to give your answer."))
                continue
            outputs = []
            for call in reply.calls:
                if call.name != "submit_answer":
                    step, output = self._use(call, opened)
                    answer.steps.append(step)
                    outputs.append(output)
                    yield Event("step", step=step)
                    continue
                draft = read_draft(call.arguments)
                problems = check(draft, opened, self.toolbox.store)
                if not problems and not draft.answered:
                    yield finish("not_covered", reason=draft.reason)
                    return
                if not problems:
                    for quote in (c for s in draft.statements for c in s.citations):
                        quote.citation = cited_node(quote, self.toolbox.store).id
                    try:
                        problems = self._read_again(question, draft, answer, start)
                    except ProviderError as e:
                        yield finish("failed", reason=str(e), down=isinstance(e, ProviderDown))
                        return
                if not problems:
                    yield finish("answered", statements=draft.statements)
                    return
                answer.rejections.append(problems)
                yield Event("rejected", problems=problems)
                if len(answer.rejections) > MAX_REPAIRS:
                    yield finish("rejected", problems=problems,
                                 reason="The model wrote an answer, but the paragraphs it cites "
                                 "do not support it, so it is not shown.")
                    return
                outputs.append(ToolOutput(call.id, call.name, "Not accepted. " + " ".join(problems)
                                          + " Correct this and submit again.", True))
            if last:
                outputs[-1].text += "\n\nNo tools are left. Call submit_answer now."
            history.append(Results(outputs))
        yield finish("failed", reason="No answer within the step limit.")

    def _read_again(self, question: str, draft: Draft, answer: Answer, start: float) -> list[str]:
        if not self.second_reading:
            return []
        left = self.time_limit - (time.monotonic() - start)
        reason, reply = objection(question, draft, self.toolbox, self.provider, left)
        answer.count(reply)
        return [f"Second reading: {reason} Find a paragraph that answers the question, or set "
                "answered to false."] if reason else []

    def _use(self, call: ToolCall, opened: dict[str, None]) -> tuple[Step, ToolOutput]:
        """Run one tool. A mistake by the model becomes a message to it, not an exception."""
        try:
            result = self._dispatch(call.name, call.arguments)
        except ToolError as e:
            return (Step(call.name, call.arguments, str(e), False),
                    ToolOutput(call.id, call.name, str(e), True))
        opened.update(dict.fromkeys(result.opened))
        summary = result.opened[0] if result.opened else f"{len(result.shown)} paragraphs"
        return (Step(call.name, call.arguments, summary),
                ToolOutput(call.id, call.name, result.text))

    def _dispatch(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        def text(key: str, needed: bool = True) -> str:
            value = str(arguments.get(key) or "").strip()
            if needed and not value:
                raise ToolError(f"{name} needs {key}.")
            return value

        if name == "search":
            return self.toolbox.search(text("query"))
        if name == "open_paragraph":
            return self.toolbox.open_paragraph(text("citation"), text("find", False))
        if name == "follow_reference":
            return self.toolbox.follow_reference(text("citation"), text("reference"))
        if name == "lookup_definition":
            return self.toolbox.lookup_definition(text("term"), text("section", False))
        raise ToolError(f"There is no tool named {name}.")
