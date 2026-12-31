from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import ROOT, fill

from sectionmark.answer import Answer
from sectionmark.check import Quote, Statement
from sectionmark.evaluate import answers
from sectionmark.evaluate.answers import Journal, has_fact, score, summarise
from sectionmark.evaluate.questions import Question, load, problems, split_of
from sectionmark.evaluate.retrieval import evaluate, recall, reciprocal_rank, same_branch
from sectionmark.store import open_store

QUESTIONS = ROOT / "eval" / "questions.jsonl"


def test_the_question_file_is_sound(part):
    store = fill(open_store(":memory:"), part)
    questions = load(QUESTIONS)
    assert problems(questions, store) == []
    assert len({q.id for q in questions}) == len(questions) == 158
    assert len({q.question for q in questions}) == len(questions)


def test_no_section_is_in_both_halves():
    halves = {"dev": set(), "test": set()}
    for q in load(QUESTIONS):
        if q.expected:
            halves[q.split].add(q.expected[0].split("(")[0].split(" ")[0])
    assert not halves["dev"] & halves["test"]
    assert all(halves.values())


def test_the_split_does_not_depend_on_the_question_when_there_is_a_section():
    assert split_of("a", ["1910.147(c)"]) == split_of("b", ["1910.147(e)(3)"])


def test_recall_and_reciprocal_rank():
    found = ["x", "b", "c", "a"]
    assert recall(["a", "b"], found, 1) == 0
    assert recall(["a", "b"], found, 2) == 0.5
    assert recall(["a", "b"], found, 4) == 1
    assert reciprocal_rank(["a", "b"], found) == 0.5
    assert reciprocal_rank(["z"], found) == 0


@pytest.mark.parametrize("a, b, same", [
    ("1910.147(c)", "1910.147(c)(4)", True), ("1910.147(c)(4)", "1910.147(c)", True),
    ("1910.147(c)(1)", "1910.147(c)(10)", False), ("1910.147", "1910.147(c)", True),
    ("1910.14", "1910.147", False)])
def test_same_branch(a, b, same):
    assert same_branch(a, b) is same


@pytest.mark.parametrize("options, text, expected", [
    (["5"], "at least 5 feet", True), (["5"], "at least 50 feet", False),
    (["5"], "at least 1.5 feet", False), (["5"], "no more than 5.", True),
    (["5"], "5.5 feet", False), (["1000", "1,000"], "1,000 ppm", True),
    (["annual"], "Annually, or more often", True), (["10 dB"], "10 dB or more", True)])
def test_facts_are_matched_as_whole_numbers(options, text, expected):
    assert has_fact(options, text) is expected


def question(**values):
    return Question(**{"id": "q", "split": "dev", "kind": "direct", "question": "?",
                       "expected": ["1910.1(a)"], "facts": [["5"]], **values})


def answer(*cites, text="It is 5 feet.", status="answered", **values):
    statements = [Statement(text, [Quote(c, "q") for c in cites])] if cites else []
    return Answer("?", status, statements, **values)


def test_scoring_one_answer():
    row = score(question(also_ok=["1910.1(c)"]), answer("1910.1(a)", "1910.1(c)", "1910.2"))
    assert row["precision"] == pytest.approx(2 / 3)
    assert row["recall"] == 1
    assert row["facts"] is True
    row = score(question(), answer("1910.1(a)(2)", text="No idea."))
    assert (row["precision"], row["recall"], row["branch_recall"]) == (0, 0, 1)
    assert row["facts"] is False


def test_the_summary_counts_refusals_against_right_answers():
    outside = question(kind="outside", expected=[], facts=[])
    rows = [
        score(question(), answer("1910.1(a)")),
        score(question(), answer(status="not_covered")),
        score(question(), answer(status="rejected", rejections=[
            ['Statement 1: "x" is not in the text of 1910.1(a).'], ["Statement 1 is empty."]])),
        score(outside, answer(status="not_covered")),
        score(outside, answer("1910.1(a)")),
    ]
    summary = summarise(rows)
    assert summary["right"] == pytest.approx(1 / 3)
    assert summary["citation_precision"] == 1
    assert summary["wrongly_refused"] == pytest.approx(1 / 3)
    assert summary["correctly_refused"] == 0.5
    assert summary["first_draft_rejected"] == pytest.approx(1 / 5)
    assert summary["rejection_reasons"] == {"quote is not in the paragraph": 1, "other": 1}


class Counting:
    """An answerer that stops working after some questions, like a run that crashes."""

    def __init__(self, stop_after=99):
        self.asked, self.stop_after = [], stop_after

    def ask(self, text):
        if len(self.asked) == self.stop_after:
            raise KeyboardInterrupt
        self.asked.append(text)
        return answer("1910.1(a)")


def test_a_run_that_stops_goes_on_where_it_was(tmp_path):
    path = tmp_path / "answers.partial.jsonl"
    questions = [question(id=f"q{i}", question=f"Question {i}?") for i in range(4)]
    with pytest.raises(KeyboardInterrupt):
        answers.evaluate(questions, Counting(2), Journal(path, {"model": "a"}))
    with path.open("a", encoding="utf-8") as f:
        f.write('{"id": "q2", "kind"')  # cut off in the middle of a line
    second = Counting()
    report = answers.evaluate(questions, second, Journal(path, {"model": "a"}))
    assert second.asked == ["Question 2?", "Question 3?"]
    assert report["questions"] == 4
    assert len(Journal(path, {"model": "a"}).rows) == 4


def test_the_model_is_restarted_between_questions():
    log = []
    answerer = Counting()
    answerer.asked = log
    answerer.provider = SimpleNamespace(restart=lambda: log.append("restart"))
    questions = [question(id=f"q{i}", question=f"Question {i}?") for i in range(3)]
    answers.evaluate(questions, answerer, restart_every=2)
    assert log == ["restart", "Question 0?", "Question 1?", "restart", "Question 2?"]


def test_rows_from_another_setup_are_not_mixed_in(tmp_path):
    path = tmp_path / "answers.partial.jsonl"
    Journal(path, {"model": "a", "date": "2026-12-30"})
    Journal(path, {"model": "a", "date": "2026-12-31"})
    with pytest.raises(ValueError, match="other conditions"):
        Journal(path, {"model": "b"})


def test_retrieval_evaluation_runs_every_mode(retriever):
    questions = [question(question="How often are lockout procedures inspected?",
                          expected=["1910.147(c)(6)(i)"]),
                 question(id="q2", kind="citation"),
                 question(id="q3", kind="outside", expected=[])]
    report = evaluate(questions, retriever)
    assert report["questions"] == 1
    for scores in report["modes"].values():
        assert 0 <= scores["recall@1"] <= scores["recall@20"] <= 1


def test_the_questions_are_kept_with_the_repository():
    assert Path(QUESTIONS).is_file()
