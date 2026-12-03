#!/usr/bin/env python3
"""One-visit #1628 allocation attribution probe."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mlx.core as mx

from bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch import (
    _live_bamf_dashboard_refresh,
)
from bilqis_mlx.runtime.bamf_operator.session import operate_bamf
from bilqis_mlx.runtime.memory_safety import process_memory_snapshot
from scripts.bamf.profiling.issue1566_teacher_yield_witness import _dashboard
from scripts.bamf.profiling.issue1628.baseline import clone_curated_baseline
from scripts.bamf.profiling.issue1628.competence_priority import (
    BATCH_SIZE,
    _control_patches,
    _load_control,
)


class _ProbeRecorder:
    def __init__(self, events_path: Path):
        self.events_path = events_path
        self.started = time.perf_counter()
        self.step_peaks = []

    def sample(self, phase: str, **facts) -> dict:
        mx.synchronize()
        process = process_memory_snapshot(os.getpid())
        record = {
            "phase": phase,
            "wall_seconds": time.perf_counter() - self.started,
            "cpu_seconds": time.process_time(),
            "mlx_active_bytes": int(mx.get_active_memory()),
            "mlx_cache_bytes": int(mx.get_cache_memory()),
            "mlx_peak_bytes": int(mx.get_peak_memory()),
            "physical_footprint_bytes": process.physical_footprint_bytes,
            "rss_bytes": process.rss_bytes,
            **facts,
        }
        with self.events_path.open("a") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
        return record


class _Instrumentation:
    def __init__(self, recorder, horizon_module, batch_module, retention_module):
        self.recorder = recorder
        self.horizon_module = horizon_module
        self.batch_module = batch_module
        self.retention_module = retention_module
        self.original_horizon_step = horizon_module._execute_horizon_step
        self.original_logical_batch = batch_module.execute_factory_logical_batch
        self.original_admit = batch_module._learning_first_admit
        self.original_retention = retention_module._evaluate_retention
        self.microbatch_module = sys.modules[self.original_logical_batch.__module__]
        self.original_microbatch_grad = self.microbatch_module.bamf_microbatch_value_and_grad
        self.original_scalar_grad = self.microbatch_module.bamf_value_and_grad

    def horizon_step(self, *call_args, **call_kwargs):
        ordinal = int(call_args[0])
        mx.reset_peak_memory()
        self.recorder.sample("candidate_step_before", candidate_step=ordinal)
        try:
            result = self.original_horizon_step(*call_args, **call_kwargs)
        except BaseException:
            self.recorder.sample("candidate_step_error", candidate_step=ordinal)
            raise
        plan = getattr(result[0], "resource_plan", None)
        after = self.recorder.sample(
            "candidate_step_after", candidate_step=ordinal,
            logical_rows=len(getattr(plan, "logical_row_ids", ()) or ()),
            microbatch_size=getattr(plan, "microbatch_size", None),
            microbatch_count=len(getattr(plan, "groups", ()) or ()),
            estimated_peak_bytes=getattr(plan, "estimated_peak_bytes", None))
        self.recorder.step_peaks.append(after["mlx_peak_bytes"])
        return result

    def logical_batch(self, *call_args, **call_kwargs):
        plan = call_args[6]
        self.recorder.sample(
            "logical_batch_before", logical_rows=len(plan.logical_row_ids),
            microbatch_size=plan.microbatch_size,
            microbatch_count=len(plan.groups),
            estimated_peak_bytes=plan.estimated_peak_bytes)
        result = self.original_logical_batch(*call_args, **call_kwargs)
        self.recorder.sample("logical_batch_after")
        return result

    def admit(self, *call_args, **call_kwargs):
        self.recorder.sample("optimizer_admit_before")
        result = self.original_admit(*call_args, **call_kwargs)
        self.recorder.sample("optimizer_admit_after")
        return result

    def microbatch_grad(self, *call_args, **call_kwargs):
        rows = call_args[1]
        self.recorder.sample("microbatch_grad_before", rows=len(rows))
        result = self.original_microbatch_grad(*call_args, **call_kwargs)
        self.recorder.sample("microbatch_grad_after", rows=len(rows))
        return result

    def scalar_grad(self, *call_args, **call_kwargs):
        self.recorder.sample("scalar_grad_before")
        result = self.original_scalar_grad(*call_args, **call_kwargs)
        self.recorder.sample("scalar_grad_after")
        return result

    def retention(self, *call_args, **call_kwargs):
        self.recorder.sample("retention_before")
        result = self.original_retention(*call_args, **call_kwargs)
        self.recorder.sample("retention_after")
        return result

    def install(self, stack):
        stack.enter_context(patch.object(
            self.horizon_module, "_execute_horizon_step", self.horizon_step))
        stack.enter_context(patch.object(
            self.batch_module, "execute_factory_logical_batch", self.logical_batch))
        stack.enter_context(patch.object(
            self.batch_module, "_learning_first_admit", self.admit))
        stack.enter_context(patch.object(
            self.microbatch_module, "bamf_microbatch_value_and_grad", self.microbatch_grad))
        stack.enter_context(patch.object(
            self.microbatch_module, "bamf_value_and_grad", self.scalar_grad))
        stack.enter_context(patch.object(
            self.retention_module, "_evaluate_retention", self.retention))


def _run_probe(args, run, plane, board, recorder):
    from bilqis_mlx.runtime.bamf_operator.session_parts._candidate import (
        candidate_execution as horizon_module,
    )
    from bilqis_mlx.runtime.candidate import execution as batch_module
    from bilqis_mlx.runtime.bamf_operator.session_parts import retention as retention_module

    instrumentation = _Instrumentation(
        recorder, horizon_module, batch_module, retention_module)
    mx.set_default_device(mx.gpu)
    with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(plane)}):
        with ExitStack() as stack:
            stack.enter_context(_control_patches(
                _load_control(args.control_module, args.control_sha256)))
            stack.enter_context(_live_bamf_dashboard_refresh(board))
            instrumentation.install(stack)
            recorder.sample("operator_before")
            result = operate_bamf(
                run, minutes=5, max_visits=1,
                steps_per_visit=args.steps_per_visit, batch_size=BATCH_SIZE,
                reserve_gib=100.0, source_prefetch_workers=2,
                strict_mode=False, progress=lambda message: print(message, flush=True))
            recorder.sample("operator_after")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--baseline-root", required=True, type=Path)
    parser.add_argument("--control-module", required=True, type=Path)
    parser.add_argument("--control-sha256", required=True)
    parser.add_argument("--steps-per-visit", required=True, type=int)
    args = parser.parse_args()

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    events_path = output / "allocation-events.jsonl"
    baseline_root = args.baseline_root.resolve()
    config = json.loads((baseline_root / "configuration.json").read_text())
    clone_curated_baseline(output, baseline_root, config)
    run = output / "run"
    plane = output / "plane.sqlite3"
    board, _draws = _dashboard(run)
    recorder = _ProbeRecorder(events_path)
    result = _run_probe(args, run, plane, board, recorder)

    summary = {
        "schema": "bilqis.bamf.issue1628-allocation-probe/v1",
        "steps_per_visit": args.steps_per_visit,
        "status": str(result.status),
        "accepted": result.accepted,
        "rejected": result.rejected,
        "max_step_mlx_peak_bytes": max(recorder.step_peaks, default=0),
        "events": str(events_path),
    }
    (output / "allocation-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print("ISSUE1628_ALLOCATION_PROBE " + json.dumps(summary, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
