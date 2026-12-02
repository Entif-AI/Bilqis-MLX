#!/usr/bin/env python3
"""Bounded disposable ordinary-path witness for #1641 perfect-target preflight."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.learning._atlas_candidate.identity_binding import (
    candidate_identity_for_canonical_consumer,
)
from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
from bilqis_mlx.runtime.bamf_operator import operate_bamf
from bilqis_mlx.runtime.mlx_memory import training_memory_policy
from bilqis_mlx.runtime.tests.capability.factory.retention import (
    retention_throughput_profile as fixture,
)


ROOT = Path(__file__).resolve().parents[3]
ARTIFACT = ROOT / "bilqis_mlx/bootstrap_assets/atlas/5f8fba20ecc0adebf39c3b663fdffa4f766e780915197f09d116713042a479e7"
SCHEMA = "bilqis.bamf.issue1641-native-witness/v1"
TERMINALS = ("BAMF_C16_3_ACCEPTED", "BAMF_CANDIDATE_REJECTED", "BAMF_PERFECT_TARGET_SKIPPED")


def _events(run_dir: Path) -> list[dict]:
    path = run_dir / "events.jsonl"
    if not path.is_file():
        return []
    result = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if event.get("event") in TERMINALS:
            result.append(event)
    return result


def _identity(student) -> dict:
    return {
        "generation": student.generation,
        "optimizer_step": student.retained_state.optimizer_step,
        "candidate_identity_sha256": candidate_identity_for_canonical_consumer(
            student.retained_state),
        "manifest_sha256": student.retained_state.custody.manifest_sha256,
    }


def _run_sessions(run_dir: Path, max_sessions: int, horizon: int):
    sessions = []
    first_training = skipped = None
    for ordinal in range(1, max_sessions + 1):
        before = _identity(load_accepted_generation(run_dir))
        before_events = len(_events(run_dir))
        result = operate_bamf(
            run_dir, minutes=1, max_visits=1, steps_per_visit=horizon,
            batch_size=4, reserve_gib=0.0, source_prefetch_workers=0,
            strict_mode=False)
        mx.synchronize()
        record = {
            "ordinal": ordinal, "status": result.status, "visits": result.visits,
            "accepted": result.accepted, "rejected": result.rejected,
            "skipped": result.skipped, "elapsed_seconds": result.elapsed_seconds,
            "before": before, "after": _identity(load_accepted_generation(run_dir)),
            "terminal_event": (_events(run_dir)[before_events:] or [None])[-1],
        }
        sessions.append(record)
        if first_training is None and result.accepted + result.rejected == 1:
            first_training = record
        if result.skipped == 1:
            skipped = record
            break
    return sessions, first_training, skipped


def _passed(first_training, skipped) -> bool:
    if first_training is None or skipped is None:
        return False
    event = skipped["terminal_event"] or {}
    evidence = event.get("evidence") or {}
    return bool(
        event.get("event") == "BAMF_PERFECT_TARGET_SKIPPED"
        and evidence.get("parent_correct") == evidence.get("total")
        and evidence.get("total", 0) > 0
        and skipped["before"] == skipped["after"]
        and first_training["skipped"] == 0
        and first_training["accepted"] + first_training["rejected"] == 1)


def _receipt(sessions, first_training, skipped, horizon, started):
    return {
        "schema": SCHEMA,
        "source_git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "authorizing": False, "published": False, "sovereign_learner_mutated": False,
        "ordinary_operator_path": True, "foundation_acquisition_scoring": True,
        "held_out_or_generalization_gate": False,
        "configured_candidate_horizon": horizon, "sessions": sessions,
        "first_trainable_visit": first_training, "measured_perfect_skip_visit": skipped,
        "optimizer_steps_avoided": horizon if skipped is not None else 0,
        "candidate_mutation_on_skip": (
            None if skipped is None else skipped["before"] != skipped["after"]),
        "skip_wall_seconds": None if skipped is None else skipped["elapsed_seconds"],
        "training_wall_seconds": (
            None if first_training is None else first_training["elapsed_seconds"]),
        "net_wall_seconds_vs_first_trainable_visit": (
            None if first_training is None or skipped is None else
            first_training["elapsed_seconds"] - skipped["elapsed_seconds"]),
        "retained_taught_foundation_identity_unchanged_on_skip": (
            False if skipped is None else skipped["before"] == skipped["after"]),
        "passed": _passed(first_training, skipped),
        "wall_seconds_total": max(0.0, time.perf_counter() - started),
    }


def _execute(max_sessions: int, horizon: int, output: Path) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    previous = mx.default_device()
    mx.set_default_device(mx.gpu)
    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="issue1641-native-") as directory:
            stage = Path(directory)
            with fixture.host_source_authority_patch(), training_memory_policy(mx), patch.dict(
                    os.environ, {
                        "BILQIS_A01_ATLAS_BUNDLE": str(ARTIFACT),
                        "BILQIS_DATA_PLANE": str(stage / "plane.sqlite3"),
                    }):
                run_dir, _parent, _context = fixture._prepare_run(
                    stage, ROOT, ROOT / "vendor/legacy-v16", ARTIFACT,
                    run_id="issue1641-native-witness")
                sessions, first_training, skipped = _run_sessions(
                    run_dir, max_sessions, horizon)
                result = _receipt(sessions, first_training, skipped, horizon, started)
                output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
                print("ISSUE1641_NATIVE_RESULT " + json.dumps(result, sort_keys=True), flush=True)
                return 0 if result["passed"] else 2
    finally:
        mx.set_default_device(previous)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-sessions", type=int, default=24)
    parser.add_argument("--horizon", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.max_sessions < 2 or args.horizon < 1:
        parser.error("max-sessions >= 2 and horizon >= 1 are required")
    return _execute(args.max_sessions, args.horizon, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
