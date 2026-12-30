"""The small interface the rest of the app uses to talk to a language model.

Nothing here mentions a vendor. AskService depends on this interface, so tests can pass in a fake
and the provider could be swapped by writing one new class.
"""

from dataclasses import dataclass
from typing import Protocol

from app.routing.edge_cost import Profile


@dataclass(frozen=True)
class ToolCall:
    """What the model understood: two place names as text, and who is traveling.

    The names haven't been looked up yet, so they may be ambiguous or not exist.
    """

    from_place: str
    to_place: str
    profile: Profile


class LlmError(Exception):
    """The model couldn't be used: no API key, a network failure, or an unusable reply."""


class LlmClient(Protocol):
    """Anything that can turn a sentence into a ToolCall.

    A Protocol is like a Java interface, except that classes don't declare they implement it.
    Having a matching method is enough, and mypy checks that.
    """

    def parse(self, text: str) -> ToolCall | None:
        """Extract the route request, or return None if the text isn't one.

        Raises LlmError when the model can't give a usable answer.
        """
        ...
