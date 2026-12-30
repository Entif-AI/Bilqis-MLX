"""Opt-in process-wide diagnostic instrumentation; never controls safety."""
from contextlib import contextmanager
from time import perf_counter

_ENABLED = False


def profiling_enabled() -> bool:
    return _ENABLED


def diagnostic_clock() -> float:
    """Read the clock only for a requested profile; inactive durations are zero."""
    return perf_counter() if _ENABLED else 0.0


@contextmanager
def diagnostic_profile():
    global _ENABLED
    previous = _ENABLED
    _ENABLED = True
    try:
        yield
    finally:
        _ENABLED = previous


def record_phase(timings: dict, key: str, started: float) -> None:
    if _ENABLED:
        timings[key] = timings.get(key, 0.0) + perf_counter() - started


def record_count(timings: dict, key: str, count: int) -> None:
    if _ENABLED:
        timings[key] = count
