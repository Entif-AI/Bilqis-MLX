"""Disposable native #1641 proof for prospective measured-perfect C05 preflight."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.bamf_bundle.admission import accept_and_publish, load_accepted_generation
from bilqis_mlx.runtime.bamf_operator import session
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_operator.session_parts.session_support import _execution_context
from bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer import HostSourceAuthoritySigner
from bilqis_mlx.runtime.mlx_memory import training_memory_policy
from bilqis_mlx.runtime.retention import local_preflight
from bilqis_mlx.runtime.tests.capability.factory.retention import retention_throughput_profile
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import (
    host_source_authority_patch,
)
from bilqis_mlx.runtime.tests.custody.bamf_bundle.teacher_custody_fixtures import (
    selection_teacher,
)
from bilqis_mlx.runtime.tests.operator.pre_neural.pre_neural_journey_support import (
    COMBINED_REGISTRY, _teacher_authority,
)

import bilqis_mlx.runtime.retention.local_screen as local_screen


ARTIFACT = "5f8fba20ecc0adebf39c3b663fdffa4f766e780915197f09d116713042a479e7"
TARGETS = ("A.EDGE", "A.IDENTITY")
INITIAL_HORIZON = int(os.environ.get("BILQIS_1641_INITIAL_HORIZON", "16"))
FOLLOWUP_HORIZON = 1
MAX_FOLLOWUP_VISITS = int(os.environ.get("BILQIS_1641_MAX_FOLLOWUPS", "24"))
SKIP = "PERFECT_TARGET_SKIPPED"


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


def _resource_holds(run_dir: Path, target: str) -> frozenset[str]:
    with evidence_mode(strict=False):
        _parent, context, _atlas, _feature = _execution_context(run_dir)
    capabilities = tuple(
        getattr(item, "capability_id", getattr(item, "id", None))
        for item in context.release.execution_plan.capabilities)
    if target not in capabilities:
        raise AssertionError(f"target {target} is not in the executable release")
    return frozenset(item for item in capabilities if item and item != target)


def _capture_hooks():
    observed = {"preflight_wall_seconds": 0.0}
    real_preflight = local_preflight.prepare_factory_target_preflight
    real_target_stage = local_screen.target_stage

    def capture_preflight(*args, **kwargs):
        started = time.perf_counter()
        value = real_preflight(*args, **kwargs)
        observed["preflight_wall_seconds"] += max(0.0, time.perf_counter() - started)
        observed["preflight"] = value
        return value

    def capture_target_stage(*args, **kwargs):
        result = real_target_stage(*args, **kwargs)
        preflight = kwargs.get("preflight")
        if preflight is not None:
            pair = result[3]
            capability = preflight.visit.capability_id
            observed["final_target"] = {
                "preflight_case_census_sha256":
                    preflight.assessment.cohort.expected_case_digest,
                "parent_case_census_sha256": pair.parent.cohort.expected_case_digest,
                "candidate_case_census_sha256": pair.candidate.cohort.expected_case_digest,
                "preflight_case_ids": [case.case_id for case in preflight.assessment.cohort.cases],
                "parent_case_ids": [case.case_id for case in pair.parent.cohort.cases],
                "candidate_case_ids": [case.case_id for case in pair.candidate.cohort.cases],
                "parent_score": list(pair.parent.score(capability)),
                "candidate_score": list(pair.candidate.score(capability)),
            }
        return result

    return observed, capture_preflight, capture_target_stage


def _run_visit(run_dir: Path, *, horizon: int, holds=frozenset()):
    observed, capture_preflight, capture_target_stage = _capture_hooks()
    real_prepare = session.prepare_bamf_visit

    def capture_prepare(*args, **kwargs):
        prepared = real_prepare(*args, **kwargs)
        observed["prepared"] = prepared
        return prepared

    before = load_accepted_generation(run_dir)
    before_identity = candidate_identity_digest(before.retained_state)
    started = time.perf_counter()
    with evidence_mode(strict=False), patch.object(
            local_preflight, "prepare_factory_target_preflight",
            side_effect=capture_preflight), patch.object(
                local_screen, "target_stage", side_effect=capture_target_stage), patch.object(
                    session, "prepare_bamf_visit", side_effect=capture_prepare):
        result = session._visit(
            run_dir, 0.0, steps_per_visit=horizon, batch_size=32, progress=None,
            source_prefetch_workers=0, source_prefetch_executor=None,
            source_prefetch_metrics=None, observer=None, run_authority_binding=None,
            resource_holds=holds)
    wall = max(0.0, time.perf_counter() - started)
    after = load_accepted_generation(run_dir)
    prepared = observed.get("prepared")
    if prepared is None:
        raise AssertionError("ordinary visit did not return a prepared visit")
    preflight = observed.get("preflight", prepared.preflight)
    trace = {
        "result": result,
        "capability": prepared.capability,
        "horizon_limit": horizon,
        "generation_before": before.generation,
        "generation_after": after.generation,
        "optimizer_step_before": before.retained_state.optimizer_step,
        "optimizer_step_after": after.retained_state.optimizer_step,
        "visit_wall_seconds": wall,
        "preflight_wall_seconds": observed["preflight_wall_seconds"],
        "post_preflight_wall_seconds": max(
            0.0, wall - observed["preflight_wall_seconds"]),
    }
    if preflight is not None and prepared.capability is not None:
        correct, total = preflight.assessment.score(prepared.capability)
        trace.update({
            "parent_correct": correct,
            "total": total,
            "measured": prepared.capability in preflight.coverage.measured_capabilities,
            "case_census_sha256": preflight.assessment.cohort.expected_case_digest,
        })
    steps = 0 if prepared.step is None else prepared.step.transaction.update_steps
    trace["candidate_optimizer_steps"] = steps
    final_target = observed.get("final_target")
    trace["final_target"] = final_target
    if result in {"ACCEPTED", "REJECTED"}:
        if steps <= 0 or final_target is None:
            raise AssertionError("trainable ordinary visit did not execute/evaluate candidate")
        case_sets = (
            final_target["preflight_case_ids"], final_target["parent_case_ids"],
            final_target["candidate_case_ids"])
        digests = (
            final_target["preflight_case_census_sha256"],
            final_target["parent_case_census_sha256"],
            final_target["candidate_case_census_sha256"],
        )
        if not (case_sets[0] == case_sets[1] == case_sets[2]
                and digests[0] == digests[1] == digests[2]):
            raise AssertionError("final C05 did not reuse prospective target cohort")
    if result == SKIP:
        if steps != 0:
            raise AssertionError("perfect-target skip executed candidate optimizer work")
        if (trace.get("measured") is not True
                or trace.get("total", 0) <= 0
                or trace.get("parent_correct") != trace.get("total")):
            raise AssertionError("perfect-target skip was not measured-perfect")
        if (after.generation != before.generation
                or after.retained_state.optimizer_step != before.retained_state.optimizer_step
                or candidate_identity_digest(after.retained_state) != before_identity):
            raise AssertionError("perfect-target skip mutated learner custody")
    return prepared, trace


def _event_counts(run_dir: Path, generation: int) -> Counter:
    events = data_plane().indexed_event_tail(
        run_dir, terminal_generation=generation)["events"]
    return Counter(event.get("event") for event in events)


def _skip_credit_guard(run_dir: Path, before_counts, generation: int):
    after_counts = _event_counts(run_dir, generation)
    if (after_counts["BAMF_PERFECT_TARGET_SKIPPED"]
            != before_counts["BAMF_PERFECT_TARGET_SKIPPED"] + 1
            or after_counts["BAMF_CANDIDATE_REJECTED"]
            != before_counts["BAMF_CANDIDATE_REJECTED"]
            or after_counts["BAMF_C16_3_ACCEPTED"]
            != before_counts["BAMF_C16_3_ACCEPTED"]):
        raise AssertionError("neutral skip fabricated candidate acceptance/rejection credit")


def _exercise_real_cadence(run_dir: Path):
    target = "A.EDGE"
    initial_holds = _resource_holds(run_dir, target)
    before = load_accepted_generation(run_dir)
    prepared, initial = _run_visit(
        run_dir, horizon=INITIAL_HORIZON, holds=initial_holds)
    if (initial["result"] != "ACCEPTED"
            or initial["capability"] != target
            or initial.get("measured") is not False
            or initial.get("parent_correct") == initial.get("total")
            or initial["candidate_optimizer_steps"] != INITIAL_HORIZON
            or initial["generation_after"] != before.generation + 1):
        raise AssertionError(
            "initial ordinary A.EDGE visit did not establish expected trainable baseline: "
            + json.dumps(initial, sort_keys=True))
    accepted = load_accepted_generation(run_dir)
    if accepted.baseline_evidence is None:
        raise AssertionError("accepted trainable visit did not retain C05 baseline custody")

    followups = []
    for _ in range(MAX_FOLLOWUP_VISITS):
        current = load_accepted_generation(run_dir)
        counts_before = _event_counts(run_dir, current.generation)
        _prepared, trace = _run_visit(run_dir, horizon=FOLLOWUP_HORIZON)
        followups.append(trace)
        if trace["result"] == SKIP:
            final = load_accepted_generation(run_dir)
            _skip_credit_guard(run_dir, counts_before, final.generation)
            return initial, followups, trace
        if trace["result"] not in {
                "ACCEPTED", "REJECTED", "GRADE_TRANSITIONED",
                "ACQUISITION_REARMED", "NO_ADMISSIBLE_TEACHING"}:
            raise AssertionError(
                "unexpected cadence outcome before measured-perfect skip: "
                + json.dumps(trace, sort_keys=True))
    raise AssertionError(
        "bounded ordinary cadence never reauthorized a measured-perfect skip: "
        + json.dumps(followups, sort_keys=True))


def _run_native_witness(root: Path, artifact: Path, source: Path, before_proof):
    with tempfile.TemporaryDirectory(prefix="issue1641-") as directory, \
            host_source_authority_patch(COMBINED_REGISTRY), patch(
                "bilqis_mlx.runtime.foundation_teacher_owner.live_authority",
                return_value=(
                    _teacher_authority(), "d" * 40,
                    {"teacher": selection_teacher()})), patch(
                "bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer."
                "read_host_system_source_authority_signer",
                side_effect=lambda registry: HostSourceAuthoritySigner(
                    "owner:c06", "44" * 32, registry)), \
            training_memory_policy(mx):
        stage = Path(directory)
        os.environ.update(
            BILQIS_A01_ATLAS_BUNDLE=str(artifact),
            BILQIS_ATLAS_REAL_ARTIFACT=str(artifact),
            BILQIS_DATA_PLANE=str(stage / "plane.sqlite3"),
        )
        run_dir, _parent, _context = retention_throughput_profile._prepare_run(
            stage, root, source, artifact)
        initial, followups, skip = _exercise_real_cadence(run_dir)
        return {
            "schema": "bilqis.issue-1641.native-preflight-witness/v3",
            "authorizing": False,
            "published_to_production": False,
            "failing_before": before_proof,
            "initial_trainable_visit": initial,
            "cadence_followups": followups,
            "skip": skip,
            "cost": {
                "optimizer_steps_avoided": initial["candidate_optimizer_steps"],
                "trainable_post_preflight_wall_seconds":
                    initial["post_preflight_wall_seconds"],
                "skip_post_preflight_wall_seconds": skip["post_preflight_wall_seconds"],
                "net_post_preflight_wall_seconds_avoided": max(
                    0.0, initial["post_preflight_wall_seconds"]
                    - skip["post_preflight_wall_seconds"]),
            },
        }


def main() -> int:
    if not mx.metal.is_available():
        raise SystemExit("Apple Metal is required")
    root = Path.cwd().resolve()
    artifact = root / "bilqis_mlx/bootstrap_assets/atlas" / ARTIFACT
    source = root / "vendor/legacy-v16"
    if not artifact.is_dir() or not source.is_dir():
        raise SystemExit("retained A01 artifact and pinned legacy source are required")
    before_proof = _main_before_proof(root)
    if (before_proof["main_has_prospective_target_preflight"]
            or not before_proof["main_candidate_horizon_precedes_retention"]):
        raise AssertionError("current main no longer demonstrates the #1641 failing-before order")
    previous_device = mx.default_device()
    mx.set_default_device(mx.gpu)
    try:
        receipt = _run_native_witness(root, artifact, source, before_proof)
    finally:
        mx.set_default_device(previous_device)
    print("ISSUE1641_NATIVE_WITNESS " + json.dumps(receipt, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
