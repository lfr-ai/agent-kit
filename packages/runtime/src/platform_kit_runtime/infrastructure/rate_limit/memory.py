"""Per-process fixed-window counters; each replica enforces its own limit."""

from collections.abc import Callable
import math
import time

from platform_kit_runtime.core.rate_limit import WindowCount

_DEFAULT_MAX_KEYS = 100_000


class InMemoryRateLimitStore:
    """Bounded in-process counters for a single event loop.

    With N replicas a client may receive up to N times the policy limit; use a
    shared store when that matters. Each new window first drops expired windows
    from the oldest end; at capacity it then drops the oldest window, which
    resets that client's count.
    """

    def __init__(
        self,
        *,
        max_keys: int = _DEFAULT_MAX_KEYS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Bind the capacity and a monotonic clock.

        Args:
            max_keys (int): Positive number of concurrently tracked keys.
            clock (Callable[[], float]): Monotonic seconds; injectable for tests.

        Raises:
            ValueError: ``max_keys`` is not a positive integer.
        """
        if type(max_keys) is not int or max_keys < 1:
            message = "max_keys must be a positive integer."
            raise ValueError(message)
        self._max_keys = max_keys
        self._clock = clock
        # Insertion order equals window start order, so eviction scans only the
        # front. With mixed window lengths an expired window behind a live one
        # stays until it reaches the front or its key is hit again.
        # Each window keeps its start and length: ``(now + w) - now`` can round
        # above ``w`` for a large clock value, but ``w - (now - start)`` cannot.
        self._windows: dict[str, tuple[float, int, int]] = {}

    async def hit(self, *, key: str, window_seconds: int) -> WindowCount:
        """Count one request for ``key`` without awaiting, so it is atomic.

        Args:
            key (str): Pseudonymous client key.
            window_seconds (int): Positive window length for a new window.

        Returns:
            WindowCount: The updated count and the time until the window resets.
        """
        now = self._clock()
        start, length, count = self._windows.get(key, (now, 0, 0))
        if now - start >= length:
            self._windows.pop(key, None)
            self._evict(now=now)
            start, length, count = now, window_seconds, 0
        count += 1
        self._windows[key] = (start, length, count)
        remaining = length - (now - start)
        return WindowCount(count=count, reset_seconds=max(math.ceil(remaining), 1))

    def _evict(self, *, now: float) -> None:
        while self._windows:
            oldest = next(iter(self._windows))
            start, length, _ = self._windows[oldest]
            expired = now - start >= length
            if not expired and len(self._windows) < self._max_keys:
                return
            del self._windows[oldest]
