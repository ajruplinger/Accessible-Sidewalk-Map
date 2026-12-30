"""RateLimiter tests with a fake clock, so nothing has to wait."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.ai.rate_limit import RateLimiter, client_address


class FakeClock:
    """A clock that moves only when a test says so."""

    def __init__(self) -> None:
        """Start at an arbitrary time."""
        self.now = 1000.0

    def __call__(self) -> float:
        """Return the current fake time. This method lets the object be called like a function."""
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    """Provide a fresh clock."""
    return FakeClock()


@pytest.fixture
def limiter(clock: FakeClock) -> RateLimiter:
    """Provide a limiter that uses the fake clock."""
    return RateLimiter(clock)


def test_eleventh_request_in_a_minute_is_refused(limiter: RateLimiter) -> None:
    """Ten may arrive at once; the next must wait for one token, which takes 6 seconds."""
    assert [limiter.acquire("a") for _ in range(10)] == [0] * 10
    assert limiter.acquire("a") == pytest.approx(6)


def test_tokens_come_back_over_time(limiter: RateLimiter, clock: FakeClock) -> None:
    """After 6.1 seconds exactly one more request is allowed."""
    for _ in range(10):
        limiter.acquire("a")
    clock.now += 6.1
    assert limiter.acquire("a") == 0
    assert limiter.acquire("a") > 0


def test_a_long_break_does_not_save_up_extra_requests(
    limiter: RateLimiter, clock: FakeClock
) -> None:
    """The bucket never holds more than ten tokens."""
    limiter.acquire("a")
    clock.now += 3600
    allowed = [limiter.acquire("a") == 0 for _ in range(12)]
    assert allowed.count(True) == 10


def test_clients_have_separate_limits(limiter: RateLimiter) -> None:
    """One busy client doesn't block another."""
    for _ in range(11):
        limiter.acquire("a")
    assert limiter.acquire("b") == 0


def test_global_limit_covers_all_clients(limiter: RateLimiter, clock: FakeClock) -> None:
    """After 500 requests from 50 clients, even a new client must wait for the daily refill."""
    for client in range(50):
        for _ in range(10):
            assert limiter.acquire(str(client)) == 0
    assert limiter.acquire("new") == pytest.approx(24 * 60 * 60 / 500)
    clock.now += 173
    assert limiter.acquire("new") == 0


def test_refused_requests_do_not_use_the_global_allowance(limiter: RateLimiter) -> None:
    """A client that ignores its limit can't use up everyone else's day."""
    for _ in range(1000):
        limiter.acquire("greedy")
    allowed = sum(limiter.acquire(str(n)) == 0 for n in range(600))
    assert allowed == 490


def test_idle_clients_are_forgotten(limiter: RateLimiter, clock: FakeClock) -> None:
    """Otherwise the dictionary would grow by one entry for every visitor, forever."""
    for client in range(100):
        limiter.acquire(str(client))
    clock.now += 60
    limiter.acquire("new")
    assert set(limiter._clients) == {"new"}


def test_simultaneous_requests_cannot_share_a_token(limiter: RateLimiter) -> None:
    """The fake clock is frozen, so exactly ten of these can succeed."""
    with ThreadPoolExecutor(max_workers=8) as threads:
        waits = list(threads.map(limiter.acquire, ["a"] * 200))
    assert waits.count(0) == 10


@pytest.mark.parametrize(
    ("forwarded_for", "trust_proxy", "expected"),
    [
        ("1.1.1.1", False, "9.9.9.9"),  # anyone can send the header
        ("1.1.1.1", True, "1.1.1.1"),
        (" 1.1.1.1 , 2.2.2.2", True, "1.1.1.1"),
        (None, True, "9.9.9.9"),
        ("", True, "9.9.9.9"),
        (" ,2.2.2.2", True, "9.9.9.9"),
    ],
)
def test_client_address(forwarded_for: str | None, trust_proxy: bool, expected: str) -> None:
    """The proxy header counts only when the settings say it can be trusted."""
    assert client_address("9.9.9.9", forwarded_for, trust_proxy) == expected


def test_client_address_without_a_socket() -> None:
    """Some servers don't report an address. Those requests share one bucket."""
    assert client_address(None, None, False) == "unknown"
