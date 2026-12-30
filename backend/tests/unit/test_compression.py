"""Large responses are compressed by the app, because Tailscale Funnel doesn't do it."""

from fastapi.testclient import TestClient

import app.main as main


def test_large_response_is_compressed_when_the_browser_accepts_it() -> None:
    """The API description stands in for /api/network, which needs a database."""
    # Not used as a context manager, so the startup code that opens a database never runs.
    client = TestClient(main.create_app())
    compressed = client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    plain = client.get("/openapi.json", headers={"Accept-Encoding": "identity"})

    assert compressed.headers["content-encoding"] == "gzip"
    assert int(compressed.headers["content-length"]) < int(plain.headers["content-length"]) / 2
    assert "content-encoding" not in plain.headers
    assert compressed.json() == plain.json()  # the client unpacks it again


def test_small_response_is_not_compressed() -> None:
    """Below about 500 bytes, compression costs time and saves nothing."""
    response = TestClient(main.create_app()).get("/health", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in response.headers
