"""AnthropicClient tests. The real SDK builds each request, but a fake transport answers it."""

import json
import re
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from app.ai.anthropic_client import AnthropicClient
from app.ai.llm import LlmError, ToolCall
from app.routing.edge_cost import Profile

EVAL_QUESTIONS = Path(__file__).resolve().parents[4] / "eval" / "ask_questions.jsonl"

GOOD_INPUT = {"from_place": "union", "to_place": "Bascom Hall", "profile": "wheelchair"}


class FakeApi:
    """Stands in for Anthropic's server: records each request and sends a prepared reply."""

    def __init__(self, reply: httpx2.Response | Exception) -> None:
        """Set what every request gets back. An exception simulates a network failure."""
        self._reply = reply
        self.requests: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer one request from memory."""
        self.requests.append(request)
        if isinstance(self._reply, Exception):
            raise self._reply
        return self._reply

    def client(self) -> AnthropicClient:
        """Build the class under test, connected to this fake."""
        transport = httpx2.MockTransport(self.handle)
        http_client = anthropic.DefaultHttpxClient(transport=transport)
        return AnthropicClient("test-key", "test-model", http_client)


def reply(stop_reason: str, *content: dict[str, Any]) -> httpx2.Response:
    """Build a successful API response."""
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "test-model",
        "content": list(content),
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    return httpx2.Response(200, json=message)


def tool_use(arguments: dict[str, Any], name: str = "find_accessible_route") -> dict[str, Any]:
    """Build the content block for a tool call."""
    return {"type": "tool_use", "id": "toolu_1", "name": name, "input": arguments}


def test_tool_call_is_extracted_even_after_other_blocks() -> None:
    """Thinking and text can come first, so the reply can't be read by position."""
    api = FakeApi(
        reply(
            "tool_use",
            {"type": "thinking", "thinking": "", "signature": "abc"},
            {"type": "text", "text": "Looking that up."},
            tool_use(GOOD_INPUT),
        )
    )
    call = api.client().parse("wheelchair route from the union to Bascom Hall")
    assert call == ToolCall("union", "Bascom Hall", Profile.WHEELCHAIR)


def test_text_reply_means_not_a_route_request() -> None:
    """The model declines by answering in text instead of calling the tool."""
    api = FakeApi(reply("end_turn", {"type": "text", "text": "I only plan routes."}))
    assert api.client().parse("tell me a joke") is None


def test_request_offers_one_optional_strict_tool() -> None:
    """The request carries the configured model, the user's text and the tool from PLAN.md 10."""
    api = FakeApi(reply("end_turn"))
    api.client().parse("hello")
    (request,) = api.requests
    body = json.loads(request.content)
    assert request.headers["authorization"] == "Bearer test-key"
    assert body["model"] == "test-model"
    assert body["messages"] == [{"role": "user", "content": "hello"}]
    assert body["tool_choice"]["type"] == "auto"
    (tool,) = body["tools"]
    assert tool["strict"] is True
    schema = tool["input_schema"]
    assert list(schema["properties"]) == schema["required"] == list(GOOD_INPUT)
    assert schema["properties"]["profile"]["enum"] == ["standard", "wheelchair"]


def test_instructions_agree_about_place_names() -> None:
    """Every text the model reads asks for corrected spelling, and none asks for a plain copy."""
    api = FakeApi(reply("end_turn"))
    api.client().parse("hello")
    body = json.loads(api.requests[0].content)
    (tool,) = body["tools"]
    places = [tool["input_schema"]["properties"][name] for name in ("from_place", "to_place")]
    for text in [body["system"], tool["description"], *(place["description"] for place in places)]:
        assert re.search("spell", text), text
        assert "user's name for" in text
        assert not re.search("as the user wrote|own wording|in the user's words", text), text
    # Correcting spelling must not loosen the rule against choosing a place for the user.
    assert "Never choose between similarly named places" in body["system"]
    assert 'pass "union", not "Memorial Union" or "Union South"' in body["system"]


def test_prompt_examples_are_not_eval_questions() -> None:
    """An example copied from the eval would give away an answer and inflate the score."""
    api = FakeApi(reply("end_turn"))
    api.client().parse("hello")
    quoted = set(re.findall('"([^"]+)"', json.loads(api.requests[0].content)["system"]))
    # These aren't new examples: "the union" is the rule from PLAN.md 10, the rest are keywords.
    quoted -= {"the", "the union", "union", "Memorial Union", "Union South"}
    quoted -= {"wheelchair", "standard"}
    assert "Vylas Hal" in quoted
    lines = EVAL_QUESTIONS.read_text(encoding="utf-8").splitlines()
    questions = " | ".join(json.loads(line)["text"] for line in lines).lower()
    assert [example for example in quoted if example.lower() in questions] == []


def test_request_times_out_after_15_seconds() -> None:
    """Someone is waiting, so the SDK's default of 10 minutes would be far too long."""
    api = FakeApi(reply("end_turn"))
    api.client().parse("hello")
    assert set(api.requests[0].extensions["timeout"].values()) == {15.0}


def test_missing_key_fails_without_a_request() -> None:
    """The app can start without a key; only asking needs one."""
    with pytest.raises(LlmError, match="LLM_API_KEY"):
        AnthropicClient(None, "test-model").parse("hello")


@pytest.mark.parametrize(
    "failure",
    [
        httpx2.Response(401, json={"type": "error", "error": {"type": "x", "message": "bad key"}}),
        httpx2.Response(529, json={"type": "error", "error": {"type": "x", "message": "busy"}}),
        httpx2.ReadTimeout("too slow"),
        httpx2.ConnectError("no network"),
    ],
)
def test_api_failures_become_llm_errors(failure: httpx2.Response | Exception) -> None:
    """Callers handle one exception type, and a failure isn't retried while the user waits."""
    api = FakeApi(failure)
    with pytest.raises(LlmError, match="request failed"):
        api.client().parse("hello")
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    "response",
    [
        # Even a complete-looking tool call isn't trusted if the model was cut off.
        reply("max_tokens", tool_use(GOOD_INPUT)),
        reply("refusal"),
        reply("tool_use", tool_use(GOOD_INPUT, name="another_tool")),
        reply("tool_use", tool_use({"from_place": "union", "profile": "standard"})),
        reply("tool_use", tool_use({**GOOD_INPUT, "to_place": 7})),
        reply("tool_use", tool_use({**GOOD_INPUT, "profile": "bicycle"})),
        reply("tool_use", tool_use({"from_place": "union", "to_place": "Bascom Hall"})),
    ],
)
def test_unusable_replies_become_llm_errors(response: httpx2.Response) -> None:
    """Cut-off, refused or malformed replies are failures, not "this isn't a route request"."""
    with pytest.raises(LlmError):
        FakeApi(response).client().parse("hello")
