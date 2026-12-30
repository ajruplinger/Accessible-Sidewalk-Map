"""Overpass download and cache behaviour, with every HTTP call replaced by a fake."""

import io
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import psycopg
import pytest

from pipeline import common
from pipeline.common import OverpassJson, PipelineError, download, load_overpass

SAMPLE: OverpassJson = {"elements": [{"type": "node", "id": 1}]}


def fail_if_called(query: str) -> OverpassJson:
    """Stand in for the downloader in tests where a download would be a bug."""
    raise AssertionError("should not download")


@pytest.fixture
def query_path(tmp_path: Path) -> Path:
    """Write a throwaway query file."""
    path = tmp_path / "query.overpassql"
    path.write_text("out;", encoding="utf-8")
    return path


def test_first_run_downloads_and_later_runs_use_the_cache(query_path: Path, tmp_path: Path) -> None:
    cache_path = tmp_path / "data" / "sample.json"
    queries: list[str] = []

    def fetch(query: str) -> OverpassJson:
        queries.append(query)
        return SAMPLE

    assert load_overpass(query_path, cache_path, refresh=False, fetch=fetch) == SAMPLE
    assert queries == ["out;"]
    assert load_overpass(query_path, cache_path, refresh=False, fetch=fail_if_called) == SAMPLE
    assert list(cache_path.parent.iterdir()) == [cache_path]  # no .partial file left behind


def test_refresh_replaces_the_cache(query_path: Path, tmp_path: Path) -> None:
    cache_path = tmp_path / "sample.json"
    cache_path.write_text('{"elements": []}', encoding="utf-8")
    assert load_overpass(query_path, cache_path, True, lambda query: SAMPLE) == SAMPLE
    assert json.loads(cache_path.read_text(encoding="utf-8")) == SAMPLE


def test_failed_refresh_keeps_the_old_cache(query_path: Path, tmp_path: Path) -> None:
    cache_path = tmp_path / "sample.json"
    cache_path.write_text(json.dumps(SAMPLE), encoding="utf-8")

    def fetch(query: str) -> OverpassJson:
        raise PipelineError("offline")

    with pytest.raises(PipelineError, match="offline"):
        load_overpass(query_path, cache_path, True, fetch)
    assert json.loads(cache_path.read_text(encoding="utf-8")) == SAMPLE


def test_download_posts_the_query_with_a_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        sent.append(request)
        return io.BytesIO(json.dumps(SAMPLE).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert download("node(1);out;") == SAMPLE

    request = sent[0]
    assert request.full_url == common.OVERPASS_URL
    assert request.get_method() == "POST"
    assert request.get_header("User-agent") == common.USER_AGENT
    assert isinstance(request.data, bytes)
    assert urllib.parse.parse_qs(request.data.decode()) == {"data": ["node(1);out;"]}


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"<html>busy</html>", "did not return JSON"),
        (b'{"elements": [], "remark": "runtime error: Query timed out"}', "incomplete data"),
    ],
)
def test_download_rejects_bad_bodies(
    monkeypatch: pytest.MonkeyPatch, body: bytes, message: str
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: io.BytesIO(body))
    with pytest.raises(PipelineError, match=message):
        download("out;")


def test_download_reports_network_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(PipelineError, match="no route to host"):
        download("out;")


@pytest.mark.parametrize(
    ("database_error", "message"),
    [
        (psycopg.errors.UndefinedTable("nodes"), "alembic upgrade head"),
        (psycopg.errors.UndefinedColumn("crossing_island"), "alembic upgrade head"),
        (psycopg.OperationalError("connection refused"), "docker compose up -d"),
    ],
)
def test_database_errors_tell_the_user_what_to_do(
    monkeypatch: pytest.MonkeyPatch, database_error: Exception, message: str
) -> None:
    def fake_connect(url: str) -> psycopg.Connection:
        raise database_error

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    with pytest.raises(PipelineError, match=message):
        common.run_in_database(lambda connection: None)
