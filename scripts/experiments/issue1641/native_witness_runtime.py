"""Native mechanics shared by the disposable #1641 qualification witness."""
from __future__ import annotations

from collections import Counter
import time
from unittest.mock import patch

from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.bamf_bundle.admission import (
    accept_and_publish, derive_successor_bundle, load_accepted_generation,
)
from bilqis_mlx.runtime.bamf_bundle.publication.events import reconcile_bamf_outbox
from bilqis_mlx.runtime.bamf_operator import session
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_operator.session_parts.session_support import _execution_context
from bilqis_mlx.runtime.factory_retention_owner import bind_factory_baseline_successor
from bilqis_mlx.runtime.retention import local_preflight

import bilqis_mlx.runtime.bamf_operator.session_parts.native_session as native_session
import bilqis_mlx.runtime.retention.local_screen as local_screen


TARGET = "A.EDGE"
SKIP = "PERFECT_TARGET_SKIPPED"


def resource_holds(run_dir, target: str = TARGET) -> frozenset[str]:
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
    real_evaluate = native_session.evaluate_factory_retention_candidate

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

    def capture_evaluation(*args, **kwargs):
        value = real_evaluate(*args, **kwargs)
        observed["evaluation"] = value
        return value

    return observed, capture_preflight, capture_target_stage, capture_evaluation


def prepare_candidate(run_dir, holds: frozenset[str], horizon: int):
    observed, capture_preflight, capture_target_stage, capture_evaluation = _capture_hooks()
    before = load_accepted_generation(run_dir)
    started = time.perf_counter()
    with evidence_mode(strict=False), patch.object(
            local_preflight, "prepare_factory_target_preflight",
            side_effect=capture_preflight), patch.object(
                local_screen, "target_stage", side_effect=capture_target_stage), patch.object(
                    native_session, "evaluate_factory_retention_candidate",
                    side_effect=capture_evaluation):
        prepared = session.prepare_bamf_visit(
            run_dir, steps_per_visit=horizon, batch_size=32, reserve_gib=0.0,
            source_prefetch_workers=0, resource_holds=holds)
    wall = max(0.0, time.perf_counter() - started)
    after = load_accepted_generation(run_dir)
    if candidate_identity_digest(after.retained_state) != candidate_identity_digest(
            before.retained_state):
        raise AssertionError("prepare-only candidate mutated accepted learner custody")
    preflight = observed.get("preflight", prepared.preflight)
    if preflight is None or prepared.capability != TARGET:
        raise AssertionError(
            f"ordinary prepare did not issue {TARGET} preflight: {prepared.status}")
    correct, total = preflight.assessment.score(TARGET)
    steps = 0 if prepared.step is None else prepared.step.transaction.update_steps
    trace = {
        "status": prepared.status,
        "generation": before.generation,
        "optimizer_step": before.retained_state.optimizer_step,
        "parent_correct": correct,
        "total": total,
        "measured": TARGET in preflight.coverage.measured_capabilities,
        "prospective_seed": preflight.seed,
        "candidate_optimizer_steps": steps,
        "case_census_sha256": preflight.assessment.cohort.expected_case_digest,
        "prepare_wall_seconds": wall,
        "preflight_wall_seconds": observed["preflight_wall_seconds"],
        "post_preflight_wall_seconds": max(
            0.0, wall - observed["preflight_wall_seconds"]),
        "final_target": observed.get("final_target"),
    }
    _require_trace(prepared, trace)
    return prepared, observed.get("evaluation"), trace


def _require_trace(prepared, trace):
    if prepared.status in {"ACCEPTED", "REJECTED"}:
        final_target = trace["final_target"]
        if trace["candidate_optimizer_steps"] <= 0 or final_target is None:
            raise AssertionError("trainable candidate did not execute/evaluate")
        ids = (
            final_target["preflight_case_ids"], final_target["parent_case_ids"],
            final_target["candidate_case_ids"])
        digests = (
            final_target["preflight_case_census_sha256"],
            final_target["parent_case_census_sha256"],
            final_target["candidate_case_census_sha256"])
        if not (ids[0] == ids[1] == ids[2] and digests[0] == digests[1] == digests[2]):
            raise AssertionError("final C05 did not reuse the prospective cohort")
    if prepared.status == SKIP and (
            not trace["measured"] or trace["total"] <= 0
            or trace["parent_correct"] != trace["total"]
            or trace["candidate_optimizer_steps"] != 0):
        raise AssertionError("skip-ready preflight was not measured-perfect zero-step")


def publish_baseline_fixture(run_dir, prepared, evaluation):
    if prepared.status != "ACCEPTED" or evaluation is None:
        raise AssertionError("baseline fixture publication requires accepted C05 evaluation")
    candidate = derive_successor_bundle(
        prepared.parent,
        prepared.retained,
        parent_manifest_sha256=prepared.successor.parent_manifest_sha256,
        delivery_events=({
            "event": "ISSUE_1641_DISPOSABLE_BASELINE",
            "optimizer_step": prepared.retained.optimizer_step,
            "capability": prepared.capability,
        },),
    )
    candidate = bind_factory_baseline_successor(evaluation, candidate)
    if candidate.baseline_evidence != evaluation.baseline_ledger.to_record():
        raise AssertionError("disposable baseline successor lost C05 custody")
    publication = accept_and_publish(
        run_dir, candidate, prepared.retained, decision=prepared.decision,
        feature_sha256=candidate.extents.factor_map_digest,
        reserve_gib=0.0,
        training_authorities=prepared.step.transaction.training_authorities)
    current = load_accepted_generation(run_dir)
    if (current.generation != prepared.parent.generation + 1
            or current.baseline_evidence is None
            or not reconcile_bamf_outbox(
                run_dir, current, publish_missing=False)):
        raise AssertionError("disposable baseline-only accepted state is not clean")
    return publication, current


def _event_counts(run_dir, generation: int) -> Counter:
    events = data_plane().indexed_event_tail(
        run_dir, terminal_generation=generation)["events"]
    return Counter(event.get("event") for event in events)


def record_real_skip(run_dir, holds: frozenset[str], horizon: int):
    before = load_accepted_generation(run_dir)
    before_identity = candidate_identity_digest(before.retained_state)
    before_baseline = before.baseline_evidence
    counts_before = _event_counts(run_dir, before.generation)
    observed, capture_preflight, _capture_target_stage, _capture_evaluation = _capture_hooks()
    real_prepare = session.prepare_bamf_visit

    def capture_prepare(*args, **kwargs):
        prepared = real_prepare(*args, **kwargs)
        observed["prepared"] = prepared
        return prepared

    started = time.perf_counter()
    with evidence_mode(strict=False), patch.object(
            local_preflight, "prepare_factory_target_preflight",
            side_effect=capture_preflight), patch.object(
                session, "prepare_bamf_visit", side_effect=capture_prepare):
        result = session._visit(
            run_dir, 0.0, steps_per_visit=horizon, batch_size=32, progress=None,
            source_prefetch_workers=0, source_prefetch_executor=None,
            source_prefetch_metrics=None, observer=None, run_authority_binding=None,
            resource_holds=holds)
    return _skip_receipt(
        run_dir, before, before_identity, before_baseline, counts_before,
        observed, result, max(0.0, time.perf_counter() - started))


def _skip_receipt(run_dir, before, before_identity, before_baseline,
                  counts_before, observed, result, wall):
    after = load_accepted_generation(run_dir)
    prepared = observed.get("prepared")
    preflight = observed.get("preflight")
    if result != SKIP or prepared is None or preflight is None:
        raise AssertionError(f"ordinary terminal visit did not skip: {result}")
    correct, total = preflight.assessment.score(TARGET)
    if (prepared.step is not None or TARGET not in preflight.coverage.measured_capabilities
            or correct != total or total <= 0):
        raise AssertionError("terminal skip was not measured-perfect zero-step")
    if (after.generation != before.generation
            or after.retained_state.optimizer_step != before.retained_state.optimizer_step
            or candidate_identity_digest(after.retained_state) != before_identity
            or after.baseline_evidence != before_baseline):
        raise AssertionError("neutral skip mutated retained learner custody")
    counts_after = _event_counts(run_dir, after.generation)
    if (counts_after["BAMF_PERFECT_TARGET_SKIPPED"]
            != counts_before["BAMF_PERFECT_TARGET_SKIPPED"] + 1
            or counts_after["BAMF_CANDIDATE_REJECTED"]
            != counts_before["BAMF_CANDIDATE_REJECTED"]
            or counts_after["BAMF_C16_3_ACCEPTED"]
            != counts_before["BAMF_C16_3_ACCEPTED"]):
        raise AssertionError("neutral skip fabricated acceptance/rejection credit")
    return {
        "result": result, "parent_correct": correct, "total": total,
        "candidate_optimizer_steps": 0,
        "case_census_sha256": preflight.assessment.cohort.expected_case_digest,
        "prospective_seed": preflight.seed,
        "generation_before": before.generation, "generation_after": after.generation,
        "optimizer_step_before": before.retained_state.optimizer_step,
        "optimizer_step_after": after.retained_state.optimizer_step,
        "retained_identity_unchanged": True, "baseline_custody_unchanged": True,
        "visit_wall_seconds": wall,
        "preflight_wall_seconds": observed["preflight_wall_seconds"],
        "post_preflight_wall_seconds": max(
            0.0, wall - observed["preflight_wall_seconds"]),
    }
