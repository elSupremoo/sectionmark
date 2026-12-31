import json

import pytest
from conftest import SOURCE, fill
from fakes import HashEmbedder, OverlapReranker, ScriptedProvider, call, refuse, submit, verdict

from sectionmark import cli, service
from sectionmark.config import Settings
from sectionmark.evaluate.questions import Question, save
from sectionmark.providers import ProviderDown
from sectionmark.store import open_store

CITE = "1910.147(c)(6)(i)"
QUOTE = "a periodic inspection of the energy control procedure at least annually"


@pytest.fixture
def index(sample, tmp_path, monkeypatch):
    """An index file as `sectionmark index` leaves it, with the models replaced by fakes."""
    path = str(tmp_path / "index.db")
    fill(open_store(path), sample).close()
    monkeypatch.setenv("SECTIONMARK_EMBEDDER", "hash")
    monkeypatch.setattr(service, "FastEmbedder", lambda *a: HashEmbedder())
    monkeypatch.setattr(service, "FastReranker", lambda *a: OverlapReranker())
    return path


@pytest.fixture
def script(monkeypatch):
    def use(*replies):
        monkeypatch.setattr("sectionmark.providers.make_provider",
                            lambda settings: ScriptedProvider(*replies))

    return use


def test_ask_prints_the_answer_with_its_citation(index, script, capsys):
    script(call("open_paragraph", citation=CITE, find=""), submit((CITE, QUOTE), text="Yearly."),
           verdict(True))
    assert cli.main(["ask", "How often?", "--store", index]) == 0
    out = capsys.readouterr().out
    assert "Yearly." in out
    assert f'29 CFR {CITE}: "{QUOTE}"' in out
    assert "Not legal or safety advice" in out


def test_a_refusal_is_not_an_error(index, script, capsys):
    script(refuse("Construction."))
    assert cli.main(["ask", "Trench?", "--store", index]) == 0
    assert "No answer (not covered). Construction." in capsys.readouterr().out


def test_without_an_index_the_message_says_what_to_do(tmp_path, capsys):
    assert cli.main(["ask", "How often?", "--store", str(tmp_path / "none.db")]) == 1
    assert "sectionmark index" in capsys.readouterr().err


def test_an_index_from_another_model_is_not_used(index, monkeypatch, capsys):
    monkeypatch.setenv("SECTIONMARK_EMBEDDER", "other")
    assert cli.main(["ask", "How often?", "--store", index]) == 1
    assert "built with hash, not other" in capsys.readouterr().err


def test_eval_parser_writes_its_results(tmp_path, monkeypatch):
    monkeypatch.setenv("SECTIONMARK_SOURCE", str(SOURCE))
    assert cli.main(["eval", "parser", "--out", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "parser.json").read_text(encoding="utf-8"))
    assert report["only_ecfr_missed"] == []


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("SECTIONMARK_PROVIDER", "claude")
    monkeypatch.setenv("SECTIONMARK_MAX_STEPS", "3")
    settings = Settings()
    assert (settings.provider, settings.max_steps) == ("claude", 3)
    assert Settings(source="x/29cfr1910_2026-12-01.xml").edition == "2026-12-01"


def test_eval_answers_stops_when_the_model_is_gone_and_goes_on_later(
        index, script, tmp_path, monkeypatch, capsys):
    questions = [Question(f"q{i}", "dev", "direct", f"How often {i}?", [CITE], [], [["yearly"]])
                 for i in range(2)]
    save(tmp_path / "q.jsonl", questions)
    monkeypatch.setattr(cli, "QUESTIONS", tmp_path / "q.jsonl")
    command = ["eval", "answers", "--store", index, "--out", str(tmp_path / "out")]
    good = [call("open_paragraph", citation=CITE, find=""), submit((CITE, QUOTE), text="Yearly."),
            verdict(True)]

    script(*good, ProviderDown("Error 500."))
    assert cli.main(command) == 1
    assert "Stopped at q1. Error 500." in capsys.readouterr().err

    script(*good)
    assert cli.main(command) == 0
    report = json.loads((tmp_path / "out" / "answers_dev.json").read_text(encoding="utf-8"))
    assert (report["questions"], report["summary"]["right"]) == (2, 1.0)
    assert not list((tmp_path / "out").glob("*.partial.jsonl"))
