#!/usr/bin/env python3
"""Disposable matched native witness for #1670 exact failed-specimen replay.

Control and treatment start from independently constructed copies of the same
authenticated foundation learner. Each MLX arm runs in a fresh child process so
the first arm's model/optimizer/runtime residency is released before the second
arm begins. The treatment delta remains exactly one source-rebound failed
specimen per optimizer step.

This witness intentionally scores the taught specimen itself. #1670 is a
FOUNDATION_ACQUISITION experiment; unseen/generalization telemetry is not an
acceptance gate. No operator-owned learner is opened or mutated.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
ARM_WORKER = Path(__file__).with_name("native_witness_arm.py")
sys.path.insert(0, str(ROOT))

from scripts.experiments.issue1670.process_isolation import run_arm_process


SCHEMA = "bilqis.bamf.issue1670-native-witness/v1"


def _matched_start(control: dict, treatment: dict) -> bool:
    return all(control[key] == treatment[key] for key in (
        "initial_candidate_identity",
        "accepted_parent_generation",
        "factory_release_sha256",
        "target_capability",
        "direct_row_ids",
        "miss_cohort_case_ids",
        "selected_exact_semantic_identity",
        "selected_exact_case_id",
    ))


def _max_resource_peak(control: dict, treatment: dict) -> dict[str, int]:
    keys = (
        "mlx_active_bytes",
        "mlx_cache_bytes",
        "mlx_peak_bytes",
        "host_peak_rss_bytes",
    )
    return {
        key: max(
            int(control["resource_peak"].get(key, 0)),
            int(treatment["resource_peak"].get(key, 0)),
        )
        for key in keys
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capability", default="B.AND")
    parser.add_argument("--direct-each", type=int, default=4)
    parser.add_argument("--miss-each", type=int, default=4)
    parser.add_argument("--horizon", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="issue1670-native-") as directory:
        stage = Path(directory)
        control = run_arm_process(
            ARM_WORKER,
            stage / "control",
            "control",
            capability=args.capability,
            direct_each=args.direct_each,
            miss_each=args.miss_each,
            horizon=args.horizon,
        )
        treatment = run_arm_process(
            ARM_WORKER,
            stage / "treatment",
            "treatment",
            capability=args.capability,
            direct_each=args.direct_each,
            miss_each=args.miss_each,
            horizon=args.horizon,
        )

    matched = _matched_start(control, treatment)
    result = {
        "schema": SCHEMA,
        "source_git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "authorizing": False,
        "published": False,
        "sovereign_learner_mutated": False,
        "foundation_acquisition_scoring": True,
        "held_out_or_generalization_gate": False,
        "treatment_delta": "one bounded exact failed-specimen replay row per optimizer step",
        "matched_authenticated_start": matched,
        "control": control,
        "treatment": treatment,
        "retained_taught_correct_delta_treatment_minus_control": (
            treatment["retained_taught_correct_change"]
            - control["retained_taught_correct_change"]),
        "retained_exact_delta_treatment_minus_control": (
            treatment["retained_exact_change"] - control["retained_exact_change"]),
        "wall_seconds_total": max(0.0, time.perf_counter() - started),
        "resource_peak_max_across_isolated_arms": _max_resource_peak(
            control, treatment),
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("ISSUE1670_NATIVE_RESULT " + json.dumps(result, sort_keys=True), flush=True)
    if not matched or treatment["exact_misses_physically_delivered"] != args.horizon:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
