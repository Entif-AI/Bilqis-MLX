#!/usr/bin/env python3
"""Disposable matched native witness for #1670 exact failed-specimen replay.

The two arms start from independently constructed copies of the same authenticated
foundation learner.  They use identical direct source rows, seeds, optimizer
hyperparameters, horizon and C05 retention law.  The treatment arm adds exactly one
source-rebound specimen that the accepted parent independently answered incorrectly.

This witness intentionally scores the taught specimen itself.  #1670 is a
FOUNDATION_ACQUISITION experiment; unseen/generalization telemetry is not an
acceptance gate.  No operator-owned learner is opened or mutated.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import mlx.core as mx

from bilqis_mlx.factory.teaching import describe_delivered_teaching
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.learning.student_ops import train_bamf_factory_step
from bilqis_mlx.runtime.bamf_bundle import authenticate_bamf_execution_feature_context
from bilqis_mlx.runtime.bamf_bundle.admission import bind_accepted_execution_cache
from bilqis_mlx.runtime.capability_evaluation import (
    EvaluationCohort, EvidenceKind, EvidenceStage, case_census_digest,
    evaluate_capabilities, _answer_identity,
)
from bilqis_mlx.runtime.exact_miss_replay import (
    capture_accepted_parent_exact_misses, materialize_exact_miss,
)
from bilqis_mlx.runtime.factory_candidate_training import FactoryDeliveryObservation
from bilqis_mlx.runtime.factory_retention_owner import (
    _candidate_from_bound_parent, _instruments, bind_current_retention_protection_plan,
    bind_current_retention_source_rows, evaluate_factory_retention_candidate,
    factory_complete_solver,
)
from bilqis_mlx.runtime.mlx_memory import training_memory_policy
from bilqis_mlx.runtime.teacher_observation_capture import ObservationCapture, store_sidecar
from bilqis_mlx.runtime.tests.capability.factory.owner import bamf_c16_2c_witness_support as c16
from bilqis_mlx.runtime.tests.capability.factory.retention import retention_throughput_profile as fixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import (
    host_source_authority_patch,
)


SCHEMA = "bilqis.bamf.issue1670-native-witness/v1"
MISS_SEED_START = 167000
MISS_SEED_ATTEMPTS = 64


def _memory() -> dict[str, int]:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return {
        "mlx_active_bytes": int(mx.get_active_memory()),
        "mlx_cache_bytes": int(mx.get_cache_memory()),
        "mlx_peak_bytes": int(mx.get_peak_memory()),
        "host_peak_rss_bytes": int(usage.ru_maxrss),
    }


def _assessment(context, bundle, artifact, instruments, cohort, *, cache=None):
    kwargs = {} if cache is None else {"execution_cache": cache}
    solver, generation = factory_complete_solver(
        context, bundle, str(artifact), instruments, **kwargs)
    return evaluate_capabilities(solver, cohort, generation)


def _miss_cohort(context, parent, artifact, cache, protection, capability, each):
    target = protection.for_target(capability)
    group = next(group for cap, group in target.evaluated_capability_groups
                 if cap == capability)
    for seed in range(MISS_SEED_START, MISS_SEED_START + MISS_SEED_ATTEMPTS):
        rows = tuple(context.draw_rows(seed=seed, capability=capability, each=each))
        instruments = _instruments(
            context, parent, str(artifact), rows, seed=seed, each=each,
            release_prevalidated=True)
        cases = tuple(item.case for item in instruments)
        cohort = EvaluationCohort(
            EvidenceKind.FRESH_TARGET, cases, ((capability, group),),
            protection.rubric_sha256, target.evaluation_scope_sha256,
            protection.source_sha256, protection.policy_epoch_sha256,
            (), (), case_census_digest(cases),
            evidence_stage=EvidenceStage.FOUNDATION_ACQUISITION)
        parent_assessment = _assessment(
            context, parent, artifact, instruments, cohort, cache=cache)
        misses = capture_accepted_parent_exact_misses(
            parent_assessment, instruments,
            run_id=cache.run_id, accepted_generation=cache.generation,
            accepted_manifest_sha256=cache.accepted_manifest_sha256,
            factory_release_sha256=context.release.release_sha256,
            retention_policy_epoch_sha256=protection.policy_epoch_sha256)
        if misses:
            return seed, rows, instruments, cohort, parent_assessment, misses
    raise RuntimeError("NO_REPLAYABLE_ACCEPTED_PARENT_MISS_IN_BOUNDED_WITNESS_WINDOW")


def _score(assessment, capability):
    correct, total = assessment.score(capability)
    return {"correct": correct, "total": total, "accuracy": correct / total}


def _candidate_horizon(
        run_dir, parent, context, feature_path, artifact, cache, capability,
        direct_rows, direct_seed, exact_miss, horizon, *, treatment):
    execution = context.release.execution_plan.capability_map[capability]
    bound, provenance, _policy = c16.bound_visit(
        parent, run_dir, capability, execution.grade_id)
    delivery = describe_delivered_teaching(
        context.release, capability, execution.teaching_option_ids[0], direct_rows)
    capture = ObservationCapture(run_dir, {})
    capture.attempt_id = f"issue1670-{'treatment' if treatment else 'control'}"
    capture.proposal_id = store_sidecar(
        run_dir, {"attempt_id": capture.attempt_id})["sha256"]
    capture.select_option(capability, None)
    exact_rows = ()
    rehearsal_by_id = {}
    rehearsal_bindings = {}
    rehearsal_authorities = {}
    selected_sha = None
    if treatment:
        row, authority, binding = materialize_exact_miss(context, exact_miss)
        exact_rows = (row,)
        selected_sha = exact_miss["exact_miss_sha256"]
        rehearsal_by_id[row["id"]] = "exact_miss_replay"
        rehearsal_bindings[row["id"]] = binding
        rehearsal_authorities[row["id"]] = authority
    teacher_hp = type(fixture.HP)(
        fixture.C05_TRAINING_LEARNING_RATE,
        fixture.HP.betas, fixture.HP.eps, fixture.HP.weight_decay)
    candidate = None
    steps = []
    started = time.perf_counter()
    for ordinal in range(1, horizon + 1):
        rows = (*direct_rows, *exact_rows)
        controls = {
            "exact_miss_replay_selected": int(treatment),
            "exact_miss_replay_delivered": len(exact_rows),
            **({"exact_miss_replay_sha256": selected_sha} if selected_sha else {}),
        }
        observation = FactoryDeliveryObservation(
            capture, parent.retained_state.optimizer_step + ordinal,
            tuple(direct_rows), direct_seed, controls=controls,
            exact_replay=exact_rows)
        step = train_bamf_factory_step(
            run_dir, context, parent, str(artifact), feature_path, rows,
            capability=capability, delivery=delivery,
            requested_count=len(rows), source_seed=direct_seed,
            source_each=len(direct_rows), optimizer_step_seed=1669 + ordinal,
            visit_provenance=provenance,
            teacher_strategy={"policy": "issue1670-native-exact-replay"},
            teacher_hparams=teacher_hp, max_norm=1.0, observation=observation,
            rehearsal_by_id=rehearsal_by_id,
            rehearsal_bindings=rehearsal_bindings,
            rehearsal_authorities=rehearsal_authorities,
            candidate=candidate, finalize_candidate=(ordinal == horizon),
        )
        candidate = step.transaction
        steps.append(step)
    mx.synchronize()
    return bound, exact_rows, tuple(steps), max(0.0, time.perf_counter() - started)


def _prepare_arm(stage, artifact, capability, *, treatment):
    stage.mkdir(parents=True, exist_ok=True)
    run_dir, parent, context = fixture._prepare_run(
        stage, ROOT, ROOT / "vendor/legacy-v16", artifact,
        run_id=f"issue1670-{'treatment' if treatment else 'control'}")
    parent, context, _atlas_path, feature_path = fixture._execution_context(run_dir)
    cache = bind_accepted_execution_cache(run_dir)
    protection = bind_current_retention_protection_plan(context, parent, cache)
    bind_current_retention_source_rows(context, cache, capability)
    return run_dir, parent, context, feature_path, cache, protection


def _run_arm(stage, artifact, capability, direct_each, miss_each, horizon, treatment):
    run_dir, parent, context, feature_path, cache, protection = _prepare_arm(
        stage, artifact, capability, treatment=treatment)
    initial_identity = candidate_identity_digest(parent.retained_state)
    miss_seed, _miss_rows, instruments, cohort, parent_assessment, misses = _miss_cohort(
        context, parent, artifact, cache, protection, capability, miss_each)
    exact_miss = misses[0]
    direct_seed = c16.SOURCE_SEED
    direct_rows = tuple(context.draw_rows(
        seed=direct_seed, capability=capability, each=direct_each))
    if exact_miss["case_id"] in {row["id"] for row in direct_rows}:
        raise AssertionError("exact replay row collided with ordinary direct source row")
    mx.clear_cache()
    mx.reset_peak_memory()
    arm_started = time.perf_counter()
    bound, exact_rows, steps, training_wall = _candidate_horizon(
        run_dir, parent, context, feature_path, artifact, cache, capability,
        direct_rows, direct_seed, exact_miss, horizon, treatment=treatment)
    evaluation = evaluate_factory_retention_candidate(
        context, steps[-1].transaction, str(artifact), capability,
        run_dir=run_dir, accepted_parent=parent, execution_cache=cache)
    decision = issue_factory_retention_decision(evaluation)
    _, candidate_bundle, _, _ = _candidate_from_bound_parent(
        parent, cache, steps[-1].transaction, canonical_identity_required=False)
    candidate_assessment = _assessment(
        context, candidate_bundle, artifact, instruments, cohort)
    retained_assessment = candidate_assessment if decision.accepted else parent_assessment
    wall = max(0.0, time.perf_counter() - arm_started)
    parent_score = _score(parent_assessment, capability)
    candidate_score = _score(candidate_assessment, capability)
    retained_score = _score(retained_assessment, capability)
    replayed_case = exact_miss["case_id"]
    case_index = next(i for i, case in enumerate(cohort.cases) if case.case_id == replayed_case)
    parent_exact = int(
        _answer_identity(parent_assessment.results[case_index].answer)
        == _answer_identity(cohort.cases[case_index].gold))
    candidate_exact = int(
        _answer_identity(candidate_assessment.results[case_index].answer)
        == _answer_identity(cohort.cases[case_index].gold))
    retained_exact = candidate_exact if decision.accepted else parent_exact
    outcome = [list(item) for item in evaluation.decision.outcome_scores]
    protected_regressions = [item for item in outcome
                             if item[0] != capability and item[2] < item[1]]
    return {
        "arm": "treatment" if treatment else "control",
        "initial_candidate_identity": initial_identity,
        "accepted_parent_generation": parent.generation,
        "accepted_manifest_sha256": cache.accepted_manifest_sha256,
        "factory_release_sha256": context.release.release_sha256,
        "target_capability": capability,
        "direct_row_ids": [row["id"] for row in direct_rows],
        "miss_seed": miss_seed,
        "replayable_misses_available": len(misses),
        "selected_exact_miss_sha256": exact_miss["exact_miss_sha256"],
        "selected_exact_case_id": replayed_case,
        "exact_misses_selected": int(treatment),
        "exact_misses_physically_delivered": horizon if treatment else 0,
        "physical_exact_row_ids": [row["id"] for row in exact_rows],
        "attempted_optimizer_steps": horizon,
        "retained_optimizer_steps": horizon if decision.accepted else 0,
        "retention_accepted": bool(decision.accepted),
        "retention_reason": decision.reason,
        "candidate_target_deltas": outcome,
        "protected_regressions": protected_regressions,
        "taught_foundation_cohort_before": parent_score,
        "taught_foundation_cohort_candidate": candidate_score,
        "taught_foundation_cohort_retained": retained_score,
        "exact_taught_specimen_before": parent_exact,
        "exact_taught_specimen_candidate": candidate_exact,
        "exact_taught_specimen_retained": retained_exact,
        "retained_taught_correct_change": retained_score["correct"] - parent_score["correct"],
        "retained_exact_change": retained_exact - parent_exact,
        "retained_taught_correct_change_per_wall_minute": (
            (retained_score["correct"] - parent_score["correct"]) * 60.0 / wall
            if wall > 0 else None),
        "training_wall_seconds": training_wall,
        "wall_seconds": wall,
        "resource_peak": _memory(),
        "selected_visit": bound.identity.to_record(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capability", default="B.AND")
    parser.add_argument("--direct-each", type=int, default=4)
    parser.add_argument("--miss-each", type=int, default=4)
    parser.add_argument("--horizon", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not mx.metal.is_available():
        raise SystemExit("Apple Metal is required")
    artifact = ROOT / "bilqis_mlx/bootstrap_assets/atlas/5f8fba20ecc0adebf39c3b663fdffa4f766e780915197f09d116713042a479e7"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    previous = mx.default_device()
    mx.set_default_device(mx.gpu)
    try:
        with tempfile.TemporaryDirectory(prefix="issue1670-native-") as directory:
            stage = Path(directory)
            with host_source_authority_patch(), training_memory_policy(mx), patch.dict(
                    os.environ, {
                        "BILQIS_A01_ATLAS_BUNDLE": str(artifact),
                        "BILQIS_DATA_PLANE": str(stage / "plane.sqlite3"),
                    }):
                control = _run_arm(
                    stage / "control", artifact, args.capability,
                    args.direct_each, args.miss_each, args.horizon, False)
                treatment = _run_arm(
                    stage / "treatment", artifact, args.capability,
                    args.direct_each, args.miss_each, args.horizon, True)
        matched = all(control[key] == treatment[key] for key in (
            "initial_candidate_identity", "accepted_parent_generation",
            "factory_release_sha256", "target_capability", "direct_row_ids",
            "selected_exact_miss_sha256", "selected_exact_case_id"))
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
        }
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print("ISSUE1670_NATIVE_RESULT " + json.dumps(result, sort_keys=True), flush=True)
        if not matched or treatment["exact_misses_physically_delivered"] != args.horizon:
            return 2
        return 0
    finally:
        mx.set_default_device(previous)


if __name__ == "__main__":
    raise SystemExit(main())
