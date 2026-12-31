from __future__ import annotations

import argparse
import dataclasses
import os
import sys
import time
from pathlib import Path

from sectionmark.config import Settings

QUESTIONS = Path("eval/questions.jsonl")


def main(argv: list[str] | None = None) -> int:
    # Windows consoles often use a code page without the characters in the regulation.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    settings = Settings()
    changes = {name: value for name in ("store", "provider", "search_mode", "second_reading")
               if (value := getattr(args, name, None)) is not None}
    settings = dataclasses.replace(settings, **changes)
    from sectionmark.evaluate.headroom import LowMemory
    from sectionmark.providers import ProviderError
    from sectionmark.service import NoIndex

    try:
        return args.run(args, settings) or 0
    except (NoIndex, LowMemory, ProviderError, FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sectionmark", description="Questions about 29 CFR Part 1910, with citations.")
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, run, help: str, parent=commands) -> argparse.ArgumentParser:
        sub = parent.add_parser(name, help=help, description=help)
        sub.set_defaults(run=run)
        sub.add_argument("--store", help="SQLite file or PostgreSQL URL")
        return sub

    index = command("index", _index, "Parse the regulation and build the search index")
    index.add_argument("--without-context", action="store_true",
                       help="leave the headings out of the passages, to compare")
    ask = command("ask", _ask, "Answer one question")
    ask.add_argument("question")
    ask.add_argument("--provider", choices=["ollama", "claude"])
    serve = command("serve", _serve, "Run the web page and the API")
    serve.add_argument("--provider", choices=["ollama", "claude"])
    serve.add_argument("--port", type=int, default=8010)
    command("mcp", _mcp, "Run the MCP server on standard input and output")

    evaluation = commands.add_parser("eval", help="Run an evaluation")
    parts = evaluation.add_subparsers(required=True, metavar="part")
    command("parser", _eval_parser, "Compare the parser with eCFR's own paragraph list", parts)
    command("questions", _eval_questions, "Check the question file against the text", parts)
    for name, run, help in (("retrieval", _eval_retrieval, "Compare the search modes"),
                            ("answers", _eval_answers, "Answer the questions and score them")):
        sub = command(name, run, help, parts)
        sub.add_argument("--split", choices=["dev", "test"], default="dev")
        sub.add_argument("--name", help="name of the result files")
        if name == "answers":
            sub.add_argument("--provider", choices=["ollama", "claude"])
            sub.add_argument("--search-mode", dest="search_mode")
            sub.add_argument("--without-second-reading", dest="second_reading",
                             action="store_const", const=False,
                             help="show what the plain checker alone lets through")
            sub.add_argument("--limit", type=int)
            sub.add_argument("--restart-every", type=int, default=5, metavar="N",
                             help="reload the local model after N questions to free memory")
            sub.add_argument("--pause", type=float, default=1, metavar="SECONDS",
                             help="rest between two questions")
            sub.add_argument("--min-free-gpu", type=float, default=4, metavar="GB",
                             help="stop when less graphics memory is free")
            sub.add_argument("--min-free-ram", type=float, default=3, metavar="GB",
                             help="stop when less main memory is free")
    for sub in parts.choices.values():
        sub.add_argument("--out", default="results")
    return parser


def _index(args, settings: Settings) -> None:
    from sectionmark.embed import FastEmbedder
    from sectionmark.index import build_index
    from sectionmark.store import open_store

    print("Reading the regulation and computing vectors. This takes a few minutes on a CPU.")
    store = open_store(settings.store)
    meta = build_index(settings, store, FastEmbedder(settings.embedder, settings.model_dir),
                       context=not args.without_context)
    print(f"{meta['nodes']} paragraphs, {meta['passages']} passages, text of {meta['edition']}.")


def _answerer(settings: Settings):
    from sectionmark.answer import Answerer
    from sectionmark.providers import make_provider
    from sectionmark.service import open_toolbox

    return Answerer(open_toolbox(settings), make_provider(settings), settings.max_steps,
                    settings.time_limit, settings.second_reading)


def _ask(args, settings: Settings) -> int:
    answer = None
    for event in _answerer(settings).run(args.question):
        if event.step:
            print(f"  {event.step.tool}: {event.step.summary}", file=sys.stderr)
        for problem in event.problems:
            print(f"  not accepted: {problem}", file=sys.stderr)
        answer = event.answer or answer
    if answer.status != "answered":
        print(f"No answer ({answer.status.replace('_', ' ')}). {answer.reason}")
        return 0 if answer.status == "not_covered" else 1
    for s in answer.statements:
        print(f"\n{s.text}")
        for c in s.citations:
            print(f'  29 CFR {c.citation}: "{c.quote}"')
    print("\nNot legal or safety advice.")
    return 0


def _serve(args, settings: Settings) -> None:
    import uvicorn

    from sectionmark.web import create_app

    uvicorn.run(create_app(_answerer(settings)), host="127.0.0.1", port=args.port)


def _mcp(args, settings: Settings) -> None:
    from sectionmark.mcp_server import build_server
    from sectionmark.service import open_toolbox

    build_server(open_toolbox(settings)).run()


def _eval_parser(args, settings: Settings) -> None:
    import json

    from sectionmark.check_parser import compare
    from sectionmark.evaluate.report import write
    from sectionmark.parse import parse_part

    ids = Path(settings.source).parents[1] / "check" / f"ecfr_ids_{settings.edition}.txt"
    report = compare(parse_part(settings.source), ids)
    short = {k: v for k, v in report.items() if isinstance(v, int)}
    text = "\n".join(f"| {k} | {v} |" for k, v in short.items())
    print(write(args.out, "parser", report, f"| measure | count |\n| --- | --- |\n{text}\n"))
    print(json.dumps(short, indent=1))


def _eval_questions(args, settings: Settings) -> int:
    from sectionmark.evaluate.questions import load, problems
    from sectionmark.store import open_store

    questions = load(QUESTIONS)
    found = problems(questions, open_store(settings.store))
    print("\n".join(found) or f"{len(questions)} questions, no problems.")
    return 1 if found else 0


def _eval_retrieval(args, settings: Settings) -> None:
    from sectionmark.evaluate.questions import load
    from sectionmark.evaluate.report import conditions, retrieval_markdown, write
    from sectionmark.evaluate.retrieval import by_kind, evaluate
    from sectionmark.service import open_toolbox

    settings = dataclasses.replace(settings, search_mode="hybrid+rerank")  # loads every model
    toolbox = open_toolbox(settings)
    questions = load(QUESTIONS, args.split)
    report = evaluate(questions, toolbox.retriever)
    report = {"split": args.split, **report, "by_kind": by_kind(questions, report),
              "conditions": conditions(QUESTIONS, toolbox.store.meta(),
                                       reranker=settings.reranker)}
    markdown = retrieval_markdown(report)
    print(markdown)
    print(write(args.out, args.name or f"retrieval_{args.split}", report, markdown))


def _eval_answers(args, settings: Settings) -> None:
    from sectionmark.evaluate.answers import Journal, evaluate
    from sectionmark.evaluate.headroom import Headroom
    from sectionmark.evaluate.questions import load
    from sectionmark.evaluate.report import answers_markdown, conditions, write

    answerer = _answerer(settings)
    questions = load(QUESTIONS, args.split)[: args.limit]
    name = args.name or f"answers_{args.split}"
    headroom = Headroom(args.min_free_gpu, args.min_free_ram)

    def progress(row: dict) -> None:
        facts = {True: "facts ok", False: "FACTS MISSING", None: ""}[row.get("facts")]
        print(f"{row['id']} {row['kind']:11}{row['status']:12}{row['seconds']:6.1f}s "
              f"{len(row['rejections'])} rejected  {facts}  {row['question']}", flush=True)

    def stop(problem: str) -> None:
        """Ends the process, which also cancels a request that hangs. The answers are on disk."""
        print(f"Stopped at {time.strftime('%H:%M:%S')}. {problem} Run the same command again to "
              "go on from there.", file=sys.stderr, flush=True)
        answerer.provider.unload()
        os._exit(1)

    with headroom.watch(stop):
        try:
            setup = conditions(
                QUESTIONS, answerer.toolbox.store.meta(), model=answerer.provider.name,
                search_mode=settings.search_mode, max_steps=settings.max_steps,
                time_limit=settings.time_limit, second_reading=settings.second_reading,
                provider=answerer.provider.details())  # loads the model
            headroom.check()
            journal = Journal(Path(args.out) / f"{name}.partial.jsonl", setup)
            report = evaluate(questions, answerer, journal, progress, args.restart_every,
                              args.pause)
        finally:
            answerer.provider.unload()
    report = {"split": args.split, **report, "least_free_gb": headroom.lowest,
              "conditions": setup}
    markdown = answers_markdown(report)
    print(markdown)
    print(write(args.out, name, report, markdown))
    journal.path.unlink()  # everything in it is in the report now


if __name__ == "__main__":
    sys.exit(main())
