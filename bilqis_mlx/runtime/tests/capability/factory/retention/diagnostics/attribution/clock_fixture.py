"""Only the native test's diagnostic clock is controlled; MLX and wall time are real."""

from contextlib import ExitStack, contextmanager
from itertools import count
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

from bilqis_mlx.runtime.learning_step_attribution import numerics

LOGICAL_TICK_SECONDS = 0.001


@contextmanager
def native_probe_clock(*, real_clock):
    """Measure real native phases even when their budget clock is test-controlled."""
    elapsed = {"probe": 0.0, "reverse": 0.0, "projection": 0.0}

    def measure(function, phase):
        def measured(*args, **kwargs):
            started = monotonic()
            try:
                return function(*args, **kwargs)
            finally:
                elapsed[phase] += monotonic() - started
        return measured

    with ExitStack() as stack:
        for name, phase in (("project_margins", "probe"), ("_reverse_project", "reverse"),
                            ("_project_pieces", "projection")):
            stack.enter_context(patch.object(numerics, name, measure(getattr(numerics, name), phase)))
        if not real_clock:
            ticks = count(step=LOGICAL_TICK_SECONDS)
            # Patch only this module's clock reference, not time.monotonic in
            # the whole process. Real elapsed measurements and the external
            # governor continue to use the actual system clock.
            stack.enter_context(patch.object(numerics, "time", SimpleNamespace(monotonic=ticks.__next__)))
        yield elapsed
