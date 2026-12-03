"""Per-request research deadline, shared across model, retrieval and retries."""
from contextlib import contextmanager
from contextvars import ContextVar
import time
import math
import os

_deadline = ContextVar("research_deadline", default=None)


class ResearchBudgetExpired(TimeoutError):
    pass


def remaining():
    deadline = _deadline.get()
    return None if deadline is None else deadline - time.monotonic()


def bounded_timeout(default):
    left = remaining()
    if left is not None and left <= 0:
        raise ResearchBudgetExpired("Research budget exhausted")
    return default if left is None else min(default, left)


@contextmanager
def window():
    if _deadline.get() is not None:
        yield
        return
    try:
        budget = float(os.getenv("AI_RESEARCH_BUDGET_S", "15"))
        if not math.isfinite(budget): raise ValueError()
        budget = max(0, min(120, budget))
    except ValueError:
        budget = 15
    token = _deadline.set(time.monotonic() + budget)
    try:
        yield
    finally:
        _deadline.reset(token)
