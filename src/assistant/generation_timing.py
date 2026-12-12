"""Request-local phase durations for the existing pilot timing log."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter


_stages: ContextVar[dict[str, list[float]] | None] = ContextVar("generation_stages", default=None)


@contextmanager
def capture_stages():
    durations = {}
    token = _stages.set(durations)
    try:
        yield durations
    finally:
        _stages.reset(token)


@contextmanager
def stage(name: str):
    durations = _stages.get()
    if durations is None:
        yield
        return
    start = perf_counter()
    try:
        yield
    finally:
        durations.setdefault(name, []).append(round((perf_counter() - start) * 1000, 2))
