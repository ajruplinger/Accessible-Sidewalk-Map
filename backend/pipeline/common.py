"""Code shared by both importers: Overpass download, the local cache and the DB connection."""

import argparse
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg

from app.config import settings

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# Overpass asks clients to identify themselves and may reject a library's default User-Agent.
USER_AGENT = "sidewalk-network-importer/0.1"
# A little longer than the 180 s limit inside the queries, so the server gives up first.
DOWNLOAD_TIMEOUT_S = 200
# Relative to the working directory: the importers are run from backend/. Gitignored.
CACHE_DIR = Path("data")

type OverpassJson = dict[str, Any]


class PipelineError(Exception):
    """A problem the user can act on; importers print the message without a stack trace."""


def parse_refresh(description: str, argv: list[str] | None) -> bool:
    """Read the command line and return whether `--refresh` was given."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--refresh", action="store_true", help="download again instead of using the cached JSON"
    )
    return bool(parser.parse_args(argv).refresh)


def download(query: str) -> OverpassJson:
    """POST a query to Overpass and return its JSON, or raise `PipelineError`."""
    request = urllib.request.Request(
        OVERPASS_URL,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_S) as response:
            result: OverpassJson = json.load(response)
    except OSError as error:  # URLError, HTTPError and timeouts are all OSErrors
        raise PipelineError(f"Overpass download failed ({error}). Try again shortly.") from error
    except ValueError as error:
        raise PipelineError("Overpass did not return JSON. Try again shortly.") from error

    # When a query runs out of time or memory, Overpass still answers HTTP 200 with partial
    # data and explains itself in "remark". Accepting that would silently lose sidewalks.
    remark = str(result.get("remark", ""))
    if "error" in remark.lower():
        raise PipelineError(f"Overpass returned incomplete data: {remark}")
    return result


def load_overpass(
    query_path: Path,
    cache_path: Path,
    refresh: bool,
    fetch: Callable[[str], OverpassJson] = download,
) -> OverpassJson:
    """Return the cached response, downloading only if it is missing or `refresh` is set.

    `fetch` is a parameter so tests can pass a fake instead of using the network.
    """
    if cache_path.exists() and not refresh:
        print(f"Using cached {cache_path} (pass --refresh to download again)")
        cached: OverpassJson = json.loads(cache_path.read_text(encoding="utf-8"))
        return cached

    print("Downloading from Overpass (this can take a minute)...")
    result = fetch(query_path.read_text(encoding="utf-8"))
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temporary name, then rename: an interrupted write never looks like a valid cache.
    partial_path = cache_path.with_suffix(".partial")
    partial_path.write_text(json.dumps(result), encoding="utf-8")
    partial_path.replace(cache_path)
    return result


def run_in_database[T](work: Callable[[psycopg.Connection], T]) -> T:
    """Connect to `DATABASE_URL`, run `work` in one transaction and return its result.

    psycopg's `with` block commits if `work` returns and rolls back if it raises, so a failed
    import leaves the previous data in place.
    """
    try:
        with psycopg.connect(settings.database_url) as connection:
            return work(connection)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn) as error:
        raise PipelineError(
            "The database tables are missing or out of date. Run `alembic upgrade head` first."
        ) from error
    except psycopg.OperationalError as error:
        raise PipelineError(
            f"Database problem: {error}\nIs it running? Try `docker compose up -d`."
        ) from error
