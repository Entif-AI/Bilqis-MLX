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
    started = time.perf_counter()
    step_peaks = []

    def sample(phase: str, **facts) -> dict:
        mx.synchronize()
        process = process_memory_snapshot(os.getpid())
        record = {
            "phase": phase,
            "wall_seconds": time.perf_counter() - started,
            "cpu_seconds": time.process_time(),
            "mlx_active_bytes": int(mx.get_active_memory()),
            "mlx_cache_bytes": int(mx.get_cache_memory()),
            "mlx_peak_bytes": int(mx.get_peak_memory()),
            "physical_footprint_bytes": process.physical_footprint_bytes,
            "rss_bytes": process.rss_bytes,
            **facts,
        }
        with events_path.open("a") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
        return record

    from bilqis_mlx.runtime.bamf_operator.session_parts._candidate import (
        candidate_execution as horizon_module,
    )
    from bilqis_mlx.runtime.candidate import execution as batch_module
    from bilqis_mlx.runtime.bamf_operator.session_parts import retention as retention_module

    original_horizon_step = horizon_module._execute_horizon_step
    original_logical_batch = batch_module.execute_factory_logical_batch
    original_admit = batch_module._learning_first_admit
    original_retention = retention_module._evaluate_retention
    microbatch_module = sys.modules[original_logical_batch.__module__]
    original_microbatch_grad = microbatch_module.bamf_microbatch_value_and_grad
    original_scalar_grad = microbatch_module.bamf_value_and_grad

    def horizon_step(*call_args, **call_kwargs):
        ordinal = int(call_args[0])
        mx.reset_peak_memory()
        sample("candidate_step_before", candidate_step=ordinal)
        try:
            result = original_horizon_step(*call_args, **call_kwargs)
        except BaseException:
            sample("candidate_step_error", candidate_step=ordinal)
            raise
        step = result[0]
        plan = getattr(step, "resource_plan", None)
        after = sample(
            "candidate_step_after", candidate_step=ordinal,
            logical_rows=len(getattr(plan, "logical_row_ids", ()) or ()),
            microbatch_size=getattr(plan, "microbatch_size", None),
            microbatch_count=len(getattr(plan, "groups", ()) or ()),
            estimated_peak_bytes=getattr(plan, "estimated_peak_bytes", None),
        )
        step_peaks.append(after["mlx_peak_bytes"])
        return result

    def logical_batch(*call_args, **call_kwargs):
        plan = call_args[6]
        sample(
            "logical_batch_before",
            logical_rows=len(plan.logical_row_ids),
            microbatch_size=plan.microbatch_size,
            microbatch_count=len(plan.groups),
            estimated_peak_bytes=plan.estimated_peak_bytes,
        )
        result = original_logical_batch(*call_args, **call_kwargs)
        sample("logical_batch_after")
        return result

    def admit(*call_args, **call_kwargs):
        sample("optimizer_admit_before")
        result = original_admit(*call_args, **call_kwargs)
        sample("optimizer_admit_after")
        return result

    def microbatch_grad(*call_args, **call_kwargs):
        rows = call_args[1]
        sample("microbatch_grad_before", rows=len(rows))
        result = original_microbatch_grad(*call_args, **call_kwargs)
        sample("microbatch_grad_after", rows=len(rows))
        return result

    def scalar_grad(*call_args, **call_kwargs):
        sample("scalar_grad_before")
        result = original_scalar_grad(*call_args, **call_kwargs)
        sample("scalar_grad_after")
        return result

    def retention(*call_args, **call_kwargs):
        sample("retention_before")
        result = original_retention(*call_args, **call_kwargs)
        sample("retention_after")
        return result

    mx.set_default_device(mx.gpu)
    with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(plane)}):
        with ExitStack() as stack:
            stack.enter_context(_control_patches(
                _load_control(args.control_module, args.control_sha256)))
            stack.enter_context(_live_bamf_dashboard_refresh(board))
            stack.enter_context(patch.object(
                horizon_module, "_execute_horizon_step", horizon_step))
            stack.enter_context(patch.object(
                batch_module, "execute_factory_logical_batch", logical_batch))
            stack.enter_context(patch.object(
                batch_module, "_learning_first_admit", admit))
            stack.enter_context(patch.object(
                microbatch_module, "bamf_microbatch_value_and_grad", microbatch_grad))
            stack.enter_context(patch.object(
                microbatch_module, "bamf_value_and_grad", scalar_grad))
            stack.enter_context(patch.object(
                retention_module, "_evaluate_retention", retention))
            sample("operator_before")
            result = operate_bamf(
                run, minutes=5, max_visits=1,
                steps_per_visit=args.steps_per_visit, batch_size=BATCH_SIZE,
                reserve_gib=100.0, source_prefetch_workers=2,
                strict_mode=False, progress=lambda message: print(message, flush=True))
            sample("operator_after")

    summary = {
        "schema": "bilqis.bamf.issue1628-allocation-probe/v1",
        "steps_per_visit": args.steps_per_visit,
        "status": str(result.status),
        "accepted": result.accepted,
        "rejected": result.rejected,
        "max_step_mlx_peak_bytes": max(step_peaks, default=0),
        "events": str(events_path),
    }
    (output / "allocation-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print("ISSUE1628_ALLOCATION_PROBE " + json.dumps(summary, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
