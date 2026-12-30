"""Measure how often the Ask box understands a request.

Sends every question in ask_questions.jsonl to a running server, compares each answer with the
expected one, prints accuracy by category and adds a line to history.csv. It uses only the
standard library, so any Python 3.12 can run it. From the repo root:

    python eval/run_eval.py --note "baseline"

A full run takes about 7 minutes, because the server allows 10 requests a minute per client.
"""

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
QUESTIONS_FILE = EVAL_DIR / "ask_questions.jsonl"
HISTORY_FILE = EVAL_DIR / "history.csv"

CATEGORIES = ("direct", "nickname", "typo", "profile", "ambiguous", "nonsense")

# A little over 6 seconds keeps a run just under the server's 10 requests a minute.
DEFAULT_DELAY_S = 6.5
REQUEST_TIMEOUT_S = 30.0
# A longer wait than this means the daily limit is used up, not the per-minute one.
MAX_RETRY_WAIT_S = 120.0

# Error messages that mean the server couldn't really try. Nonsense questions expect an error, so
# without this check a server with no API key would score full marks on them. The messages are
# copied from backend/app/ai/ask_service.py, and a backend test fails if they stop matching.
SETUP_ERRORS = (
    "Sorry, the assistant is unavailable right now.",
    "The walking network isn't loaded.",
    "Something went wrong while planning that route.",
)

Answer = dict[str, Any]


class EvalStopped(Exception):
    """The run can't give a meaningful score. The message says what to fix."""


@dataclass(frozen=True)
class Question:
    """One request and the answer it should get.

    `from_place` and `to_place` are official place names. For a "clarify" question, None marks an
    end the app should ask about. For an "error" question, both places and the profile are None.
    """

    category: str
    text: str
    expect: str
    from_place: str | None
    to_place: str | None
    profile: str | None


@dataclass(frozen=True)
class Result:
    """A graded question. `problem` says what was wrong, or is None if the answer was right."""

    question: Question
    problem: str | None


def load_questions(path: Path) -> list[Question]:
    """Read one question per line. JSON Lines files are easy to add to and to compare in Git."""
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    return [
        Question(
            row["category"], row["text"], row["expect"], row["from"], row["to"], row["profile"]
        )
        for row in rows
    ]


def find_problem(question: Question, answer: Answer) -> str | None:
    """Compare an answer with the expected one. Return the first difference, or None."""
    if answer["type"] != question.expect:
        detail = answer.get("message") or answer.get("question") or "it planned a route"
        return f"expected {question.expect}, got {answer['type']} ({detail})"
    if question.expect == "error":
        return None
    for field, expected in (("from", question.from_place), ("to", question.to_place)):
        actual = answer[field]["name"] if answer[field] else None
        if actual != expected:
            return f"expected {field} = {expected}, got {actual}"
    if answer["profile"] != question.profile:
        return f"expected profile {question.profile}, got {answer['profile']}"
    return None


def ask(base_url: str, text: str) -> Answer:
    """Send one question and return the JSON answer, waiting if the server says to slow down."""
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/ask",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    while True:
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
                answer: Answer = json.load(response)
                return answer
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                raise EvalStopped(f"The server answered with HTTP {exc.code}.") from exc
            wait_s = float(exc.headers.get("Retry-After", "10"))
            if wait_s > MAX_RETRY_WAIT_S:
                raise EvalStopped("The server's daily request limit is used up.") from exc
            print(f"  rate limited, waiting {wait_s:.0f} s", flush=True)
            time.sleep(wait_s)
        except (OSError, ValueError) as exc:  # not reachable, timed out, or not JSON
            raise EvalStopped(f"No usable answer from {base_url}: {exc}") from exc


def run(questions: Sequence[Question], base_url: str, delay_s: float) -> list[Result]:
    """Ask and grade every question in order."""
    results = []
    for number, question in enumerate(questions, start=1):
        if number > 1:
            time.sleep(delay_s)
        answer = ask(base_url, question.text)
        message = str(answer.get("message", ""))
        if message.startswith(SETUP_ERRORS):
            raise EvalStopped(
                f'The server answered "{message}" Check its log, LLM_API_KEY and the imported data.'
            )
        result = Result(question, find_problem(question, answer))
        results.append(result)
        verdict = "ok  " if result.problem is None else "FAIL"
        print(f"[{number}/{len(questions)}] {verdict} {question.text}", flush=True)
    return results


def count_correct(results: Sequence[Result], category: str | None = None) -> tuple[int, int]:
    """Return (correct, total) for one category, or for everything."""
    chosen = [r for r in results if category is None or r.question.category == category]
    return sum(r.problem is None for r in chosen), len(chosen)


def percent(correct: int, total: int) -> str:
    """Format a share as a percentage, or a dash when there is nothing to count."""
    return f"{100 * correct / total:.1f}%" if total else "-"


def markdown_report(results: Sequence[Result]) -> str:
    """Build the accuracy table, ready to paste into the README, and the list of failures."""
    lines = ["| Category | Correct | Total | Accuracy |", "|---|---:|---:|---:|"]
    for category in CATEGORIES:
        correct, total = count_correct(results, category)
        lines.append(f"| {category} | {correct} | {total} | {percent(correct, total)} |")
    correct, total = count_correct(results)
    lines.append(f"| **all** | {correct} | {total} | {percent(correct, total)} |")

    failures = [result for result in results if result.problem is not None]
    lines += ["", f"Failures: {len(failures)}"]
    lines += [f'- [{r.question.category}] "{r.question.text}": {r.problem}' for r in failures]
    return "\n".join(lines)


def append_history(path: Path, note: str, results: Sequence[Result], when: datetime) -> None:
    """Add one line for this run, writing the column names first if the file is new."""
    is_new = not path.exists()
    correct, total = count_correct(results)
    by_category = [count_correct(results, category) for category in CATEGORIES]
    # newline="" is what the csv module needs; otherwise Windows gets blank lines between rows.
    with path.open("a", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        if is_new:
            writer.writerow(["date", "note", "correct", "total", "accuracy", *CATEGORIES])
        writer.writerow(
            [
                when.isoformat(sep=" ", timespec="minutes"),
                note,
                correct,
                total,
                percent(correct, total),
                *(f"{right} of {asked}" for right, asked in by_category),
            ]
        )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the eval from the command line. Returns the process exit code."""
    parser = argparse.ArgumentParser(description="Measure the Ask box's accuracy.")
    parser.add_argument("--base-url", default="http://localhost:8000", help="server to test")
    parser.add_argument(
        "--delay", type=float, default=DEFAULT_DELAY_S, help="seconds between questions"
    )
    parser.add_argument("--note", default="", help="what changed since the last run")
    args = parser.parse_args(argv)

    # Place names can contain characters an old Windows terminal can't show. Print "?" for them
    # instead of crashing near the end of a run.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        results = run(load_questions(QUESTIONS_FILE), args.base_url, args.delay)
    except EvalStopped as exc:
        # A partial score would look like a real one, so nothing is saved.
        print(f"Stopped, and nothing was recorded. {exc}", file=sys.stderr)
        return 1
    print("\n" + markdown_report(results))
    append_history(HISTORY_FILE, args.note, results, datetime.now())
    print(f"\nAdded this run to {HISTORY_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
