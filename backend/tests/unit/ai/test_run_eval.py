"""Tests for eval/run_eval.py and its questions, with a fake server."""

import csv
import importlib.util
import io
import json
import sys
import urllib.error
from datetime import datetime
from email.message import Message
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.ai import ask_service

EVAL_DIR = Path(__file__).resolve().parents[4] / "eval"


def _load_run_eval() -> ModuleType:
    """Import the script by path, because eval/ is outside the backend package."""
    spec = importlib.util.spec_from_file_location("run_eval", EVAL_DIR / "run_eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_eval"] = module  # @dataclass looks its module up here
    spec.loader.exec_module(module)
    return module


run_eval = _load_run_eval()

ROUTE = run_eval.Question("direct", "a to b", "route", "A", "B", "standard")
CLARIFY = run_eval.Question("ambiguous", "union to b", "clarify", None, "B", "wheelchair")
NONSENSE = run_eval.Question("nonsense", "hello", "error", None, None, None)


def answer(kind: str, start: str | None, end: str | None, profile: str) -> dict[str, Any]:
    """Build the parts of a route or clarify answer that are graded."""
    return {
        "type": kind,
        "from": {"name": start} if start else None,
        "to": {"name": end} if end else None,
        "profile": profile,
    }


# --- The questions ---


def test_questions_are_complete_and_consistent() -> None:
    """A malformed question would quietly lower the score, so check every line."""
    questions = run_eval.load_questions(EVAL_DIR / "ask_questions.jsonl")
    assert len(questions) >= 50
    assert len({question.text for question in questions}) == len(questions)
    assert {question.category for question in questions} == set(run_eval.CATEGORIES)
    for question in questions:
        ends = [question.from_place, question.to_place]
        if question.expect == "error":
            assert [*ends, question.profile] == [None, None, None], question
        else:
            assert question.profile in ("standard", "wheelchair"), question
            # A route needs both names; a clarify needs at least one end left to ask about.
            assert (None in ends) == (question.expect == "clarify"), question


# --- Grading ---


@pytest.mark.parametrize(
    ("question", "reply", "problem"),
    [
        (ROUTE, answer("route", "A", "B", "standard"), None),
        (ROUTE, answer("route", "B", "A", "standard"), "expected from = A, got B"),
        (ROUTE, answer("route", "A", "C", "standard"), "expected to = B, got C"),
        (ROUTE, answer("route", "A", "B", "wheelchair"), "expected profile standard"),
        (ROUTE, {"type": "error", "message": "No."}, "expected route, got error (No.)"),
        (CLARIFY, answer("clarify", None, "B", "wheelchair"), None),
        (CLARIFY, answer("clarify", "A", None, "wheelchair"), "expected from = None, got A"),
        (CLARIFY, answer("route", "A", "B", "wheelchair"), "expected clarify, got route"),
        (NONSENSE, {"type": "error", "message": "No."}, None),
    ],
)
def test_grading(question: Any, reply: dict[str, Any], problem: str | None) -> None:
    """An answer must match on type, both places and profile."""
    found = run_eval.find_problem(question, reply)
    if problem is None:
        assert found is None
    else:
        assert found is not None and found.startswith(problem)


@pytest.mark.parametrize(
    "message", [ask_service.UNAVAILABLE, ask_service.NOT_LOADED, ask_service.UNEXPECTED]
)
def test_broken_setup_stops_the_run(monkeypatch: pytest.MonkeyPatch, message: str) -> None:
    """Without this, a server with no API key would "correctly" refuse all the nonsense."""
    monkeypatch.setattr(run_eval, "ask", lambda url, text: {"type": "error", "message": message})
    with pytest.raises(run_eval.EvalStopped):
        run_eval.run([NONSENSE], "http://test", 0)


def test_ordinary_errors_do_not_stop_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Declining a request is a real answer."""
    reply = {"type": "error", "message": ask_service.NOT_A_ROUTE}
    monkeypatch.setattr(run_eval, "ask", lambda url, text: reply)
    results = run_eval.run([NONSENSE, ROUTE], "http://test", 0)
    assert [result.problem is None for result in results] == [True, False]


# --- HTTP ---


def http_error(code: int, headers: dict[str, str]) -> urllib.error.HTTPError:
    """Build the exception urllib raises for an error status."""
    message = Message()
    for name, value in headers.items():
        message[name] = value
    return urllib.error.HTTPError("http://test", code, "error", message, io.BytesIO())


def fake_server(monkeypatch: pytest.MonkeyPatch, *replies: Any) -> tuple[list[Any], list[float]]:
    """Replace the network and the clock. Returns the requests made and the waits taken."""
    remaining, requests, waits = list(replies), [], []

    def urlopen(request: Any, timeout: float) -> io.BytesIO:
        """Give the next prepared reply."""
        requests.append(request)
        reply = remaining.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(run_eval.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(run_eval.time, "sleep", waits.append)
    return requests, waits


def test_ask_posts_json_and_waits_when_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 429 isn't a wrong answer, so the same question is sent again."""
    reply = {"type": "error", "message": "No."}
    requests, waits = fake_server(monkeypatch, http_error(429, {"Retry-After": "6"}), reply)
    assert run_eval.ask("http://test/", "hi") == reply
    assert waits == [6.0]
    assert len(requests) == 2
    assert requests[1].full_url == "http://test/api/ask"
    assert json.loads(requests[1].data) == {"text": "hi"}


@pytest.mark.parametrize(
    "failure",
    [
        http_error(500, {}),
        http_error(429, {"Retry-After": "172"}),
        urllib.error.URLError("connection refused"),
        TimeoutError("too slow"),
    ],
)
def test_ask_gives_up_when_the_server_cannot_answer(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    """A crash, a used-up daily limit or no server at all stops the run."""
    fake_server(monkeypatch, failure)
    with pytest.raises(run_eval.EvalStopped):
        run_eval.ask("http://test", "hi")


# --- Reports ---


def test_report_counts_by_category_and_lists_failures() -> None:
    """The table is Markdown, so it can be pasted into the README."""
    results = [
        run_eval.Result(ROUTE, None),
        run_eval.Result(ROUTE, "expected to = B, got C"),
        run_eval.Result(NONSENSE, None),
    ]
    report = run_eval.markdown_report(results)
    assert "| direct | 1 | 2 | 50.0% |" in report
    assert "| typo | 0 | 0 | - |" in report
    assert "| **all** | 2 | 3 | 66.7% |" in report
    assert '- [direct] "a to b": expected to = B, got C' in report


def test_main_adds_one_history_line_per_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The column names are written once, and the note is saved with the score."""
    history = tmp_path / "history.csv"
    monkeypatch.setattr(run_eval, "HISTORY_FILE", history)
    monkeypatch.setattr(run_eval, "load_questions", lambda path: [NONSENSE])
    monkeypatch.setattr(run_eval, "ask", lambda url, text: {"type": "error", "message": "No."})
    assert run_eval.main(["--note", "first, with a comma"]) == 0
    assert run_eval.main(["--note", "second"]) == 0
    with history.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [row["note"] for row in rows] == ["first, with a comma", "second"]
    assert (rows[0]["accuracy"], rows[0]["nonsense"]) == ("100.0%", "1 of 1")
    datetime.fromisoformat(rows[0]["date"])


def test_main_records_nothing_when_stopped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A partial score would look like a real one."""
    history = tmp_path / "history.csv"
    monkeypatch.setattr(run_eval, "HISTORY_FILE", history)
    fake_server(monkeypatch, urllib.error.URLError("connection refused"))
    assert run_eval.main(["--delay", "0"]) == 1
    assert not history.exists()
    assert "connection refused" in capsys.readouterr().err
