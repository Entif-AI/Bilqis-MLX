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
    physical_rows = logical_rows = planned_groups = None
    compile_state = None
    while frame is not None and len(stack) < MAX_STACK_DEPTH:
        code = frame.f_code
        stack.append((code.co_filename, code.co_qualname, frame.f_lineno))
        # Inspect only primitive geometry in known operator frames. Never
        # materialize tensor values or retain the frame/locals in a report.
        if (code.co_name == "_materialize_gradient"
                and code.co_filename.endswith("/atlas_model_microbatch.py")):
            rows = frame.f_locals.get("row_batches")
            if type(rows) is tuple:
                physical_rows = len(rows)
        elif (code.co_name in ("_learning_first_value_and_grad_impl", "_bamf_value_and_grad_impl")
                and code.co_filename.endswith("/training/gradient.py")):
            physical_rows = 1
        elif (code.co_name == "_learning_first_microbatch_value_and_grad_impl"
                and code.co_filename.endswith("/microbatch/execution.py")):
            state = frame.f_locals.get("_compile_state")
            if state in ("disabled", "cold", "hit", "miss"):
                compile_state = state
        elif (code.co_name == "accumulate_logical_batch_gradients"
                and code.co_filename.endswith("/c08_gradient_accumulation.py")):
            total = frame.f_locals.get("total_rows")
            groups = getattr(frame.f_locals.get("plan"), "groups", None)
            if type(total) is int and type(groups) is tuple:
                logical_rows, planned_groups = total, len(groups)
        frame = frame.f_back
    geometry = (
        (logical_rows, planned_groups, physical_rows, compile_state)
        if physical_rows is not None and logical_rows is not None else None
    )
    return tuple(reversed(stack)), geometry


def _route_compile_cache_stats():
    # The module may not have loaded by the time sampling stops. Do not import
    # MLX or cause a compile merely to collect diagnostic statistics.
    for name, module in tuple(sys.modules.items()):
        if name.endswith(".microbatch.compiled_route"):
            stats = getattr(module, "compiled_route_cache_stats", None)
            if callable(stats):
                return stats()
    return None


def _collect(path, thread_id, stop, *, interval, duration):
    counts = Counter()
    batch_counts = Counter()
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
            stack, geometry = _stack(thread_id)
            if stack:
                counts[stack] += 1
            if geometry is not None:
                batch_counts[geometry] += 1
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
            "gradient_batch_samples": [
                {"logical_rows": key[0], "planned_groups": key[1],
                 "physical_rows": key[2], "compile_state": key[3], "samples": count}
                for key, count in batch_counts.most_common()],
            "compiled_route_cache": _route_compile_cache_stats(),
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
