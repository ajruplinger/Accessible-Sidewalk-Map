"""LlmClient that uses Claude through the Anthropic Messages API.

The model is offered one "tool" (a function described with JSON Schema). It never runs anything:
"calling" the tool means replying with JSON arguments that match the schema. That gives us
structured data instead of prose we would have to parse.
"""

import anthropic
from anthropic.types import Message, ToolParam

from app.ai.llm import LlmError, ToolCall
from app.routing.edge_cost import Profile

TIMEOUT_S = 15.0

# Room for the model's private thinking, which counts toward this limit, plus a short tool call.
MAX_TOKENS = 2048

TOOL_NAME = "find_accessible_route"

SYSTEM_PROMPT = """\
You read requests typed into a walking-route planner for the UW-Madison campus and downtown \
Madison. You only extract what the user asked for. Other code looks up the places and plans the \
route.

When to call find_accessible_route:
- Call it only when the user wants a route or directions and names both a start and a destination.
- For anything else, do not call it. Reply with one short sentence instead.
- Call it even if you don't recognize a place. Other code decides whether the place exists.

Place names:
- Copy each name as the user wrote it. Fix obvious spelling mistakes and drop a leading "the".
- Never choose between similarly named places and never make a name more specific. If the user \
writes "the union", pass "union", not "Memorial Union" or "Union South". The app will ask which \
one they meant.
- Keep nicknames and abbreviations as they are. Do not replace them with official names.

Profile:
- Use "wheelchair" if the user mentions a wheelchair, accessibility, a stroller, a walker, a \
mobility scooter, crutches, avoiding stairs or a step-free route.
- Otherwise use "standard".
"""

# "strict" makes the API guarantee that the arguments match this schema. It requires every
# property to be listed as required and additionalProperties to be false.
ROUTE_TOOL: ToolParam = {
    "name": TOOL_NAME,
    "description": (
        "Plan a walking route between two named places on the UW-Madison campus or in downtown "
        "Madison. Use it only when the user asks for a route or directions and gives both ends. "
        "Place names are searched for later, so pass the user's own wording, not a guess at the "
        "official name."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "from_place": {
                "type": "string",
                "description": "Where the route starts, in the user's words, such as 'union'.",
            },
            "to_place": {
                "type": "string",
                "description": "Where the route ends, in the user's words, such as 'Bascom Hall'.",
            },
            "profile": {
                "type": "string",
                "enum": [profile.value for profile in Profile],
                "description": "'wheelchair' for any step-free or mobility need, else 'standard'.",
            },
        },
        "required": ["from_place", "to_place", "profile"],
        "additionalProperties": False,
    },
}


class AnthropicClient:
    """Asks Claude to extract the start, end and profile from a sentence."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        http_client: anthropic.DefaultHttpxClient | None = None,
    ) -> None:
        """Prepare the SDK client. Nothing is sent until `parse`.

        A missing key is allowed here so the rest of the app can start without one. Tests pass an
        `http_client` that answers from memory.
        """
        self._model = model
        self._client: anthropic.Anthropic | None = None
        if api_key:
            # The SDK normally retries twice, which could keep someone waiting for three timeouts.
            self._client = anthropic.Anthropic(
                api_key=api_key, timeout=TIMEOUT_S, max_retries=0, http_client=http_client
            )

    def parse(self, text: str) -> ToolCall | None:
        """Send the text to Claude and return its tool call, or None if it made none."""
        if self._client is None:
            raise LlmError("LLM_API_KEY is not set")
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                tools=[ROUTE_TOOL],
                # "auto" lets the model decline by answering in text. A route has one start and
                # one end, so more than one call would never make sense.
                tool_choice={"type": "auto", "disable_parallel_tool_use": True},
                messages=[{"role": "user", "content": text}],
            )
        except anthropic.AnthropicError as exc:  # timeouts, bad key, rate limits, server errors
            raise LlmError(f"The Anthropic API request failed: {exc}") from exc
        return _read_reply(message)


def _read_reply(message: Message) -> ToolCall | None:
    """Turn Claude's reply into a ToolCall, None for a text answer, or an LlmError."""
    if message.stop_reason == "end_turn":
        return None
    if message.stop_reason != "tool_use":
        # "max_tokens" can leave a half-written tool call, and "refusal" means a safety filter
        # stopped the reply. Neither tells us what the user wanted.
        raise LlmError(f"The model stopped early: {message.stop_reason}")

    # The reply is a list of blocks. Thinking or text can come before the tool call, so look for
    # it by type instead of taking the first block.
    for block in message.content:
        if block.type == "tool_use" and block.name == TOOL_NAME:
            return _to_tool_call(block.input)
    raise LlmError("The model's reply has no route tool call")


def _to_tool_call(arguments: dict[str, object]) -> ToolCall:
    """Check the model's arguments ourselves, because output from a model is untrusted input."""
    from_place, to_place = arguments.get("from_place"), arguments.get("to_place")
    if not isinstance(from_place, str) or not isinstance(to_place, str):
        raise LlmError("The model's tool call is missing a place name")
    try:
        profile = Profile(str(arguments.get("profile")))  # a missing one becomes "None"
    except ValueError as exc:
        raise LlmError("The model's tool call has an unknown profile") from exc
    return ToolCall(from_place, to_place, profile)
