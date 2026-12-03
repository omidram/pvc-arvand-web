"""Request flag: this call belongs to the demo database, not the plant."""

from __future__ import annotations

from contextvars import ContextVar

demo_scope: ContextVar[bool] = ContextVar("pvc_demo_scope", default=False)


def demo_active() -> bool:
    return bool(demo_scope.get())
