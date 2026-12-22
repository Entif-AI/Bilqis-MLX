"""Opt-in, bounded wall-clock sampling of the operator's Python call stack."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from threading import Event, Thread, get_ident
from time import monotonic
from uuid import uuid4


INTERVAL_SECONDS = 0.050
DURATION_SECONDS = 120.0
MAX_STACK_DEPTH = 64


def _stack(thread_id):
    frame = sys._current_frames().get(thread_id)
    stack = []
    while frame is not None and len(stack) < MAX_STACK_DEPTH:
        code = frame.f_code
        stack.append((code.co_filename, code.co_qualname, frame.f_lineno))
        frame = frame.f_back
    return tuple(reversed(stack))


def _collect(path, thread_id, stop, *, interval, duration):
    counts = Counter()
    started = previous = monotonic()
    deadline = started + duration
    max_gap = 0.0
    try:
        while not stop.wait(max(0, min(interval, deadline - monotonic()))):
            now = monotonic()
            if now > deadline:
                break
            max_gap = max(max_gap, now - previous)
            previous = now
            stack = _stack(thread_id)
            if stack:
                counts[stack] += 1
            if now >= deadline:
                break
        elapsed = monotonic() - started
        samples = sum(counts.values())
        max_gap = max(max_gap, monotonic() - previous)
        report = {
            "schema": "bilqis.trainer.python-wall-sampling/v1",
            "pid": os.getpid(),
            "interval_seconds": interval,
            "duration_limit_seconds": duration,
            "elapsed_seconds": elapsed,
            "samples": samples,
            "estimated_missed_intervals": max(0, round(elapsed / interval) - samples),
            "max_sample_gap_seconds": max_gap,
            "stack_order": "outermost-to-innermost",
            "frame_fields": ["file", "function", "line"],
            "stacks": [{"samples": count, "frames": stack}
                       for stack, count in counts.most_common()],
        }
        with path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, separators=(",", ":"))
        print(f"Trainer sampling profile: {path}", file=sys.stderr, flush=True)
    except Exception as error:
        # Diagnostics are advisory and must never stop or alter learning.
        print(f"Trainer sampling profile unavailable: {error}", file=sys.stderr, flush=True)


@contextmanager
def profile_training(run_dir, *, interval=INTERVAL_SECONDS, duration=DURATION_SECONDS):
    """Sample once, then publish outside the accepted student's custody directory."""
    run = Path(run_dir).expanduser().absolute()
    directory = run.parent / ".trainer-profiles"
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{run.name}-{name}-{os.getpid()}-{uuid4().hex[:8]}.json"
    stop = Event()
    thread = Thread(target=_collect, args=(path, get_ident(), stop),
                    kwargs={"interval": interval, "duration": duration},
                    name="trainer-sampling-profile", daemon=True)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        thread.start()
    except (OSError, RuntimeError) as error:
        print(f"Trainer sampling profile unavailable: {error}", file=sys.stderr, flush=True)
        yield
        return
    try:
        yield
    finally:
        stop.set()
        thread.join()
