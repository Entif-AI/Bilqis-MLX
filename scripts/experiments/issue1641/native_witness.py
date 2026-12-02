#!/usr/bin/env python3
"""Process-isolated disposable native #1641 measured-perfect preflight witness."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS


ARTIFACT = "5f8fba20ecc0adebf39c3b663fdffa4f766e780915197f09d116713042a479e7"
TARGET = "A.EDGE"
DEFAULT_HORIZONS = (8, 10, 12)
DEFAULT_MAX_GENERATIONS = 4


def _main_before_proof(root: Path) -> dict:
    source = subprocess.check_output(
        ["git", "show", "origin/main:bilqis_mlx/runtime/bamf_operator/"
         "session_parts/native_session.py"], cwd=root, text=True)
    execute = source.split("def execute_selected_visit(", 1)[1]
    horizon = execute.index("candidate_horizon_execution(")
    retention = execute.index("retention_result(")
    return {
        "main_has_prospective_target_preflight":
            "prepare_factory_target_preflight" in execute[:horizon],
        "main_candidate_horizon_precedes_retention": horizon < retention,
    }


def _phase_runtime():
    import mlx.core as mx
    from unittest.mock import patch

    from bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer import (
        HostSourceAuthoritySigner,
    )
    from bilqis_mlx.runtime.mlx_memory import training_memory_policy
    from bilqis_mlx.runtime.tests.capability.factory.retention import (
        retention_throughput_profile,
    )
    from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import (
        host_source_authority_patch,
    )
    from bilqis_mlx.runtime.tests.custody.bamf_bundle.teacher_custody_fixtures import (
        selection_teacher,
    )
    from bilqis_mlx.runtime.tests.operator.pre_neural.pre_neural_journey_support import (
        COMBINED_REGISTRY, _teacher_authority,
    )
    from native_witness_runtime import (
        SKIP, prepare_candidate, publish_baseline_fixture, record_real_skip,
        resource_holds,
    )
    return NS(
        mx=mx, patch=patch, HostSourceAuthoritySigner=HostSourceAuthoritySigner,
        training_memory_policy=training_memory_policy,
        retention_throughput_profile=retention_throughput_profile,
        host_source_authority_patch=host_source_authority_patch,
        selection_teacher=selection_teacher, COMBINED_REGISTRY=COMBINED_REGISTRY,
        teacher_authority=_teacher_authority, SKIP=SKIP,
        prepare_candidate=prepare_candidate, publish_baseline_fixture=publish_baseline_fixture,
        record_real_skip=record_real_skip, resource_holds=resource_holds,
    )


def _phase_context(stage: Path, rt):
    root = Path.cwd().resolve()
    artifact = root / "bilqis_mlx/bootstrap_assets/atlas" / ARTIFACT
    source = root / "vendor/legacy-v16"
    if not artifact.is_dir() or not source.is_dir():
        raise SystemExit("retained A01 artifact and pinned legacy source are required")
    output.parent.mkdir(parents=True, exist_ok=True)
    with rt.host_source_authority_patch(rt.COMBINED_REGISTRY), rt.patch(
            "bilqis_mlx.runtime.foundation_teacher_owner.live_authority",
            return_value=(
                rt.teacher_authority(), "d" * 40,
                {"teacher": rt.selection_teacher()})), rt.patch(
            "bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer."
            "read_host_system_source_authority_signer",
            side_effect=lambda registry: rt.HostSourceAuthoritySigner(
                "owner:c06", "44" * 32, registry)), rt.training_memory_policy(rt.mx):
        os.environ.update(
            BILQIS_A01_ATLAS_BUNDLE=str(artifact),
            BILQIS_ATLAS_REAL_ARTIFACT=str(artifact),
            BILQIS_DATA_PLANE=str(stage / "plane.sqlite3"),
        )
        run_dir = stage / "target"
        if not (run_dir / "bamf-state.json").is_file():
            rt.retention_throughput_profile._prepare_run(
                stage, root, source, artifact, run_id="issue1641-native-witness")
        holds = rt.resource_holds(run_dir, TARGET)
        yield run_dir, holds


def _execute_phase(stage: Path, horizon: int, output: Path, rt, mode: str) -> dict:
    from contextlib import contextmanager

    context = contextmanager(_phase_context)
    with context(stage, rt) as (run_dir, holds):
        if mode == "skip":
            skip = rt.record_real_skip(run_dir, holds, horizon)
            return {"state": "SKIPPED", "horizon": horizon, "skip": skip}
        prepared, evaluation, trace = rt.prepare_candidate(run_dir, holds, horizon)
        if prepared.status == rt.SKIP:
            return {
                "state": "SKIP_READY", "horizon": horizon, "trace": trace,
            }
        if prepared.status == "ACCEPTED":
            publication, current = rt.publish_baseline_fixture(
                run_dir, prepared, evaluation)
            return {
                "state": "BASELINE_PUBLISHED", "horizon": horizon, "trace": trace,
                "published_generation": current.generation,
                "published_manifest_sha256": publication["manifest_sha256"],
            }
        if prepared.status == "REJECTED":
            return {"state": "REJECTED", "horizon": horizon, "trace": trace}
        raise AssertionError(f"unexpected target-only setup state: {prepared.status}")


def _phase(stage: Path, horizon: int, output: Path, mode: str) -> int:
    rt = _phase_runtime()
    previous_device = rt.mx.default_device()
    rt.mx.set_default_device(rt.mx.gpu)
    try:
        phase = _execute_phase(stage, horizon, output, rt, mode)
        output.write_text(json.dumps(phase, indent=2, sort_keys=True) + "\n")
        print("ISSUE1641_NATIVE_PHASE " + json.dumps(phase, sort_keys=True), flush=True)
        return 0
    finally:
        try:
            rt.mx.synchronize()
            rt.mx.clear_cache()
        finally:
            rt.mx.set_default_device(previous_device)


def _horizons() -> tuple[int, ...]:
    raw = os.environ.get("BILQIS_1641_HORIZONS")
    if raw is None:
        return DEFAULT_HORIZONS
    values = tuple(int(item) for item in raw.split(",") if item.strip())
    if not values or any(item <= 0 for item in values):
        raise SystemExit("BILQIS_1641_HORIZONS must contain positive integers")
    return values


def _run_phase(root: Path, stage: Path, ordinal: int, horizon: int, mode="candidate") -> dict:
    output = stage / f"phase-{ordinal:02d}-{mode}-h{horizon}.json"
    command = [
        sys.executable, "-B", str(Path(__file__).resolve()),
        "--phase", mode, "--stage", str(stage),
        "--horizon", str(horizon), "--output", str(output),
    ]
    env = dict(os.environ)
    env["PYTHONPATH"] = "."
    env["BILQIS_TEST_WORKERS"] = "1"
    completed = subprocess.run(command, cwd=root, env=env, check=False)
    if completed.returncode != 0:
        raise RuntimeError(
            f"#1641 native phase {ordinal} horizon {horizon} failed "
            f"with return code {completed.returncode}")
    if not output.is_file():
        raise RuntimeError(f"#1641 native phase {ordinal} emitted no receipt")
    return json.loads(output.read_text())


def _max_generations() -> int:
    max_generations = int(os.environ.get(
        "BILQIS_1641_MAX_GENERATIONS", str(DEFAULT_MAX_GENERATIONS)))
    if max_generations <= 0:
        raise SystemExit("BILQIS_1641_MAX_GENERATIONS must be positive")
    return max_generations


def _restart_skip(root, stage, phases, ordinal, horizon, trace):
    skipped = _run_phase(root, stage, ordinal + 1, horizon, mode="skip")
    if (skipped["state"] != "SKIPPED"
            or skipped["skip"]["case_census_sha256"] != trace["case_census_sha256"]
            or skipped["skip"]["prospective_seed"] != trace["prospective_seed"]):
        raise AssertionError(
            "restart did not reproduce the exact measured-perfect cohort")
    phases.append(skipped)
    return ordinal + 1, {**skipped, "skip_ready_trace": trace}


def _drive_phases(root: Path, stage: Path):
    phases = []
    first_trainable = None
    final = None
    ordinal = 0
    for _generation in range(_max_generations()):
        published = False
        for horizon in _horizons():
            ordinal += 1
            phase = _run_phase(root, stage, ordinal, horizon)
            phases.append(phase)
            trace = phase.get("trace") or {}
            if first_trainable is None and trace.get("candidate_optimizer_steps", 0) > 0:
                first_trainable = trace
            if phase["state"] == "SKIP_READY":
                ordinal, final = _restart_skip(
                    root, stage, phases, ordinal, horizon, trace)
                break
            if phase["state"] == "BASELINE_PUBLISHED":
                published = True
                break
            if phase["state"] != "REJECTED":
                raise AssertionError(f"unexpected phase state: {phase['state']}")
        if final is not None:
            break
        if not published:
            raise AssertionError(
                "bounded target-only native setup could not publish a lawful baseline")
    if final is None:
        raise AssertionError(
            "bounded target-only native setup never reached measured-perfect skip")
    if first_trainable is None:
        raise AssertionError(
            "native witness never exercised an imperfect/unearned trainable visit")
    return phases, first_trainable, final


def _witness_receipt(root, before_proof, phases, first_trainable, final):
    skip = final["skip"]
    return {
        "schema": "bilqis.issue-1641.native-preflight-witness/v5",
        "source_git_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "authorizing": False,
        "published_to_production": False,
        "sovereign_learner_mutated": False,
        "target_capability": TARGET,
        "failing_before": before_proof,
        "phase_processes": len(phases),
        "process_restart_boundaries": max(0, len(phases) - 1),
        "first_trainable_visit": first_trainable,
        "phases": phases,
        "skip": skip,
        "cost": {
            "optimizer_steps_avoided": final["horizon"],
            "trainable_post_preflight_wall_seconds":
                first_trainable["post_preflight_wall_seconds"],
            "skip_post_preflight_wall_seconds":
                skip["post_preflight_wall_seconds"],
            "net_post_preflight_wall_seconds_avoided": max(
                0.0,
                first_trainable["post_preflight_wall_seconds"]
                - skip["post_preflight_wall_seconds"]),
        },
        "retained_taught_foundation_identity_unchanged_on_skip":
            bool(skip["retained_identity_unchanged"]),
        "baseline_custody_unchanged_on_skip":
            bool(skip["baseline_custody_unchanged"]),
        "passed": True,
    }


def _controller(output: Path | None) -> int:
    root = Path.cwd().resolve()
    before_proof = _main_before_proof(root)
    if (before_proof["main_has_prospective_target_preflight"]
            or not before_proof["main_candidate_horizon_precedes_retention"]):
        raise AssertionError("current main no longer demonstrates the #1641 failing-before order")
    stage = Path(tempfile.mkdtemp(prefix="issue1641-native-split-"))
    try:
        phases, first_trainable, final = _drive_phases(root, stage)
        receipt = _witness_receipt(
            root, before_proof, phases, first_trainable, final)
        if output is not None:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        print("ISSUE1641_NATIVE_WITNESS " + json.dumps(receipt, sort_keys=True), flush=True)
        shutil.rmtree(stage)
        return 0
    except Exception:
        print(f"ISSUE1641_NATIVE_STAGE_PRESERVED {stage}", flush=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase", choices=("controller", "candidate", "skip"), default="controller")
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--horizon", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.phase != "controller":
        if args.stage is None or args.horizon is None or args.output is None:
            parser.error("--phase candidate/skip requires --stage, --horizon and --output")
        return _phase(args.stage, args.horizon, args.output, args.phase)
    return _controller(args.output)


if __name__ == "__main__":
    raise SystemExit(main())
