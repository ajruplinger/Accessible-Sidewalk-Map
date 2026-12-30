"""HTTP tests for POST /api/ask. The integration tests use real PostGIS with a fake LLM."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as main
from app.ai.llm import ToolCall
from app.api import ask as ask_module
from app.config import Settings
from app.routing.edge_cost import Profile

NAMES = {1: "Helen C. White Hall", 2: "Memorial Union", 3: "Union South", 4: "Bascom Hall"}


class FakeLlm:
    """Reads "A > B", or "A > B wheelchair", instead of calling a model."""

    def parse(self, text: str) -> ToolCall | None:
        """Split the text, or decline if it has no arrow."""
        start, arrow, end = text.partition(" > ")
        if not arrow:
            return None
        profile = Profile.WHEELCHAIR if end.endswith(" wheelchair") else Profile.STANDARD
        return ToolCall(start, end.removesuffix(" wheelchair"), profile)


def client_without_database(config: Settings) -> TestClient:
    """Serve only the Ask router, as if the network had failed to load."""
    app = FastAPI()
    app.state.pool = None
    app.state.route_service = None
    app.include_router(ask_module.create_router(config, FakeLlm()))
    return TestClient(app)


# --- Without a database ---


def test_eleventh_request_gets_429_in_the_ask_shape() -> None:
    """The body matches the other Ask errors, and Retry-After says when to come back."""
    client = client_without_database(Settings(trust_proxy_headers=False))
    # Changing X-Forwarded-For doesn't help, because this app isn't behind a trusted proxy.
    statuses = [
        client.post(
            "/api/ask", json={"text": "hi"}, headers={"X-Forwarded-For": str(n)}
        ).status_code
        for n in range(10)
    ]
    refused = client.post("/api/ask", json={"text": "hi"})
    assert statuses == [200] * 10
    assert refused.status_code == 429
    assert refused.json()["type"] == "error"
    assert set(refused.json()) == {"type", "message"}
    assert refused.headers["retry-after"] == "6"


def test_visitors_behind_the_proxy_are_limited_separately() -> None:
    """In production every connection comes from Tailscale, so the header tells visitors apart."""
    client = client_without_database(Settings(trust_proxy_headers=True))
    for _ in range(11):
        first = client.post("/api/ask", json={"text": "hi"}, headers={"X-Forwarded-For": "1.1.1.1"})
    second = client.post("/api/ask", json={"text": "hi"}, headers={"X-Forwarded-For": "2.2.2.2"})
    assert (first.status_code, second.status_code) == (429, 200)


@pytest.mark.parametrize("text", ["", "x" * 501, "a\x00b"])
def test_unusable_text_is_a_normal_answer(text: str) -> None:
    """PLAN.md 9 reserves HTTP 400 for a malformed body."""
    response = client_without_database(Settings()).post("/api/ask", json={"text": text})
    assert response.status_code == 200
    assert response.json()["type"] == "error"


@pytest.mark.parametrize("content", ["{bad", "", "{}", '{"text": 5}', '{"text": null}'])
def test_malformed_body_is_a_400(content: str) -> None:
    """The real app answers in the shared error shape."""
    client = TestClient(main.create_app(Settings(llm_api_key=None)))
    headers = {"Content-Type": "application/json"}
    response = client.post("/api/ask", content=content, headers=headers)
    assert response.status_code == 400
    assert set(response.json()) == {"error"}


def test_ask_is_not_hidden_by_the_frontend(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The website is mounted at "/", which would swallow any router added after it."""
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    client = TestClient(main.create_app(Settings(llm_api_key=None)))
    assert client.post("/api/ask", content="{bad").status_code == 400


# --- With PostGIS ---


@pytest.fixture(scope="module")
def fake_llm_client(postgis_database: str) -> Iterator[TestClient]:
    """Start the real app on the seeded database, with only the LLM replaced."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ask_module, "AnthropicClient", lambda api_key, model: FakeLlm())
        app = main.create_app(Settings(database_url=postgis_database))
    with TestClient(app) as client:
        yield client


@pytest.mark.integration
def test_ask_without_a_key_is_a_friendly_error(postgis_database: str) -> None:
    """Required by PLAN.md 12. An empty key is what production passes when none is set."""
    config = Settings(database_url=postgis_database, llm_api_key="")
    with TestClient(main.create_app(config)) as client:
        response = client.post("/api/ask", json={"text": "College Library to Memorial Union"})
    assert response.status_code == 200
    assert response.json()["type"] == "error"
    assert "search boxes" in response.json()["message"]


@pytest.mark.integration
def test_ask_plans_the_same_route_as_the_route_endpoint(fake_llm_client: TestClient) -> None:
    """The JSON uses "from", not Python's `from_`, and the route is the ordinary one."""
    response = fake_llm_client.post(
        "/api/ask", json={"text": "College Library > Memorial Union wheelchair"}
    )
    params: dict[str, str | int] = {"fromPlace": 1, "toPlace": 2, "profile": "wheelchair"}
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"type", "from", "to", "profile", "route"}
    assert (body["type"], body["profile"]) == ("route", "wheelchair")
    assert (body["from"]["name"], body["to"]["name"]) == (NAMES[1], NAMES[2])
    assert body["route"] == fake_llm_client.get("/api/route", params=params).json()


@pytest.mark.integration
def test_ask_clarifies_an_ambiguous_place(fake_llm_client: TestClient) -> None:
    """ "the Union" matches two buildings, and the unanswered end is an explicit null."""
    body = fake_llm_client.post("/api/ask", json={"text": "the Union > Bascom"}).json()
    assert body["type"] == "clarify"
    assert body["question"] == 'Which place did you mean by "the Union"?'
    assert {option["name"] for option in body["options"]} == {NAMES[2], NAMES[3]}
    assert body["from"] is None
    assert body["to"]["name"] == NAMES[4]
    assert body["questions"] == [
        {"field": "from", "question": body["question"], "options": body["options"]}
    ]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Hogwarts > Bascom", 'I couldn\'t find a place called "Hogwarts".'),
        (
            "College Library > Bascom wheelchair",
            "No wheelchair-accessible path found. The only connection uses stairs.",
        ),
        ("tell me a joke", "I can only plan walking routes between places"),
    ],
)
def test_ask_explains_failures(fake_llm_client: TestClient, text: str, message: str) -> None:
    """Unknown places, impossible routes and other requests are all HTTP 200 with a reason."""
    response = fake_llm_client.post("/api/ask", json={"text": text})
    assert response.status_code == 200
    assert response.json()["type"] == "error"
    assert response.json()["message"].startswith(message)
