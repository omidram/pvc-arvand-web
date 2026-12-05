"""Recent API durations, so the requirements page can say whether the program itself is slow."""

from __future__ import annotations

import threading
from collections import deque

_lock = threading.Lock()
_samples: deque[float] = deque(maxlen=40)


def note(milliseconds: float) -> None:
    if milliseconds < 0 or milliseconds > 120_000:
        return
    with _lock:
        _samples.append(float(milliseconds))


def summary() -> dict:
    with _lock:
        values = list(_samples)
    if not values:
        return {"count": 0, "median_ms": None, "slow_ms": None}
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "median_ms": round(ordered[len(ordered) // 2]),
        "slow_ms": round(ordered[max(0, int(len(ordered) * 0.9) - 1)]),
    }
