"""Limit how often the Ask box can be used, because every request can cost money.

A token bucket holds up to `capacity` tokens and refills steadily. Each request takes one token,
and an empty bucket means "wait". This allows a short burst but limits the average rate, and it
needs only two numbers per client instead of a list of request times.

The buckets live in this process's memory. That is enough because the app runs as one process.
"""

import threading
import time
from collections.abc import Callable

CLIENT_REQUESTS = 10
CLIENT_PERIOD_S = 60.0
GLOBAL_REQUESTS = 500
GLOBAL_PERIOD_S = 24 * 60 * 60.0

Clock = Callable[[], float]


class TokenBucket:
    """Allows `capacity` requests at once, refilling fully over `period_s` seconds."""

    def __init__(self, capacity: int, period_s: float, now: float) -> None:
        """Start full."""
        self._capacity = capacity
        self._tokens_per_s = capacity / period_s
        self._tokens = float(capacity)
        self._updated = now

    def refill(self, now: float) -> None:
        """Add the tokens earned since the last refill, never going over the capacity."""
        earned = (now - self._updated) * self._tokens_per_s
        self._tokens = min(self._capacity, self._tokens + earned)
        self._updated = now

    def wait_s(self) -> float:
        """Return how many seconds until a whole token is available, or 0 if one is now."""
        return max(0.0, (1 - self._tokens) / self._tokens_per_s)

    def take(self) -> None:
        """Use one token. Call this only when `wait_s` is 0."""
        self._tokens -= 1

    @property
    def is_full(self) -> bool:
        """Whether this bucket is no different from a new one."""
        return self._tokens >= self._capacity


class RateLimiter:
    """Applies a limit per client and a shared one across all clients."""

    def __init__(self, clock: Clock = time.monotonic) -> None:
        """Start with full buckets. Tests pass a fake `clock` so they never have to sleep.

        time.monotonic only moves forward, unlike the wall clock, which can be corrected.
        """
        self._clock = clock
        # FastAPI runs requests on several threads. Like Java's synchronized, the lock stops two
        # of them from both taking the last token.
        self._lock = threading.Lock()
        self._everyone = TokenBucket(GLOBAL_REQUESTS, GLOBAL_PERIOD_S, clock())
        self._clients: dict[str, TokenBucket] = {}

    def acquire(self, client: str) -> float:
        """Allow a request and return 0, or refuse it and return the seconds to wait."""
        with self._lock:
            now = self._clock()
            self._everyone.refill(now)
            self._forget_idle_clients(now)
            bucket = self._clients.get(client) or TokenBucket(CLIENT_REQUESTS, CLIENT_PERIOD_S, now)

            wait_s = max(bucket.wait_s(), self._everyone.wait_s())
            # Take from both buckets or neither. Otherwise a blocked client that kept retrying
            # would use up everyone else's daily allowance.
            if wait_s == 0:
                bucket.take()
                self._everyone.take()
                self._clients[client] = bucket
            return wait_s

    def _forget_idle_clients(self, now: float) -> None:
        """Refill every client's bucket and drop the full ones, so memory use stays small."""
        for bucket in self._clients.values():
            bucket.refill(now)
        self._clients = {name: b for name, b in self._clients.items() if not b.is_full}


def client_address(socket_host: str | None, forwarded_for: str | None, trust_proxy: bool) -> str:
    """Return the IP address to count a request against.

    In production every connection comes from Tailscale on the same server, which puts the
    visitor's address in the X-Forwarded-For header and discards any value the visitor sent.
    Without such a proxy anyone could fill in the header and dodge the limit by inventing
    addresses, so it is used only when the settings say a trusted proxy sets it.
    """
    if trust_proxy and forwarded_for:
        first_hop = forwarded_for.split(",")[0].strip()
        if first_hop:
            return first_hop
    return socket_host or "unknown"
