"""The second reading: does the answer follow from what it cites?

Plain code can confirm that a quote is in a paragraph. It cannot see that the
paragraph is about something else: "the heaviest box one person may lift is 200
pounds" came with a correct quote about the strength of a crane guard. So the
model reads its answer once more, with nothing but the question and the cited
text in front of it. This is a model's opinion, not proof. How much it helps is
measured in the evaluation, which can be run with and without it.
"""

from __future__ import annotations

from sectionmark.check import Draft
from sectionmark.providers.base import Provider, ProviderError, Reply, ToolSpec, User
from sectionmark.tools import Toolbox

SYSTEM = """\
You check an answer about 29 CFR Part 1910 before it is shown. You get the question, the \
paragraphs that the answer cites with the titles of their sections, and the answer.
Decide two things:
- same_subject: the paragraphs are about the thing, the activity and the kind of workplace in the \
question. A rule about a different machine, substance, industry or purpose is not the same \
subject, even if it has a number that fits.
- supported: the paragraphs say what the answer says.
First give a reason in one sentence. Reply with give_verdict."""

VERDICT = ToolSpec("give_verdict", "Say whether the answer may be shown.", {
    "type": "object",
    "properties": {"reason": {"type": "string", "description": "One sentence"},
                   "same_subject": {"type": "boolean"}, "supported": {"type": "boolean"}},
    "required": ["reason", "same_subject", "supported"],
    "additionalProperties": False,
})


def objection(question: str, draft: Draft, toolbox: Toolbox, provider: Provider,
              timeout: float) -> tuple[str | None, Reply]:
    """Why the answer should not be shown, or None, and the reply for its token counts."""
    cited = {c.citation: c.quote for s in draft.statements for c in s.citations}
    text = "\n\n".join([
        f"Question: {question}", "Cited:",
        *(toolbox.in_place(cite, quote) for cite, quote in cited.items()),
        "Answer: " + " ".join(s.text for s in draft.statements)])
    reply = provider.reply(SYSTEM, [VERDICT], [User(text)], timeout)
    verdict = next((c.arguments for c in reply.calls if c.name == VERDICT.name), None)
    if verdict is None:
        raise ProviderError("The second reading gave no verdict.")
    if verdict.get("same_subject") is True and verdict.get("supported") is True:
        return None, reply
    return str(verdict.get("reason") or "no reason given"), reply
