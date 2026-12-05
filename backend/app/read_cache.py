"""Short memory cache for heavy read-only plant queries.

The dashboard, monitoring page and reports ask for the same totals many times
a minute. The numbers come from a single SQLite file, so repeating a scan for
every browser poll keeps the file busy.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, TypeVar

T = TypeVar("T")

_lock = threading.Lock()
_box: dict[str, tuple[float, object]] = {}
_waiters: dict[str, threading.Event] = {}


def get_or_compute(key: str, ttl_seconds: float, compute: Callable[[], T]) -> T:
    """Return a cached value, or let one caller compute it while the others wait."""
    while True:
        with _lock:
            now = time.monotonic()
            hit = _box.get(key)
            if hit is not None and now - hit[0] < ttl_seconds:
                return hit[1]  # type: ignore[return-value]
            waiter = _waiters.get(key)
            if waiter is None:
                waiter = threading.Event()
                _waiters[key] = waiter
                leader = True
            else:
                leader = False
        if not leader:
            waiter.wait(180)
            continue
        try:
            value = compute()
        except BaseException:
            with _lock:
                _waiters.pop(key, None)
            waiter.set()
            raise
        with _lock:
            _box[key] = (time.monotonic(), value)
            _waiters.pop(key, None)
        waiter.set()
        return value
