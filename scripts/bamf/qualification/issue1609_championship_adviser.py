#!/usr/bin/env python3
"""Disposable native qualification for issue #1609 championship advice."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import time
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.learning.atlas_candidate import resolve_candidate
from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.learning.champions import Checkpoint
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost
from bilqis_mlx.runtime.accepted_teacher_custody import derive_c03_successor_bundle
from bilqis_mlx.runtime.admission import _executable_factory_admission
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import bind_accepted_execution_cache
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import (
    bind_accepted_execution_feature_context,
)
from bilqis_mlx.runtime.bamf_bundle.admission import accept_and_publish, load_accepted_generation
from bilqis_mlx.runtime.bamf_operator.championship import bind_accepted_championship_successor
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.capability_retention import (
    EvaluationCohort, EvidenceKind, case_census_digest, evaluate_capabilities,
)
from bilqis_mlx.runtime.championship_advisers import (
    championship_adviser_session, championship_mentor_supervision,
    prepare_championship_adviser_pool,
)
from bilqis_mlx.runtime.factory_complete_solver import (
    factory_complete_solver, factory_evaluation_instruments,
)
from bilqis_mlx.runtime.factory_retention_owner import (
    CURRENT_EVIDENCE_STAGE, bind_current_retention_protection_plan,
    bind_factory_baseline_successor,
    evaluate_factory_retention_candidate,
)
from bilqis_mlx.runtime.mlx_memory import training_memory_policy
from bilqis_mlx.runtime.memory_safety import capture_quiescent_memory_sample
from bilqis_mlx.runtime.retention.championship_evidence import (
    capability_championship_instruments,
)
from bilqis_mlx.runtime._factory_retention_support import _training_exclusions
from bilqis_mlx.runtime.state import _fingerprint
from bilqis_mlx.runtime.tests.capability.factory.owner.bamf_c16_2c_witness_support import (
    C03_FIXTURE_SEED_OFFSET, real_candidate_training_horizon,
)
from bilqis_mlx.runtime.tests.capability.factory.retention.factory_retention_live_support import (
    C05_TRAINING_LEARNING_RATE, HP, live_factory_context,
)
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import (
    host_source_authority_patch,
)
from bilqis_mlx.runtime.bamf_first_student import BamfFoundationConfig, preflight_bamf_foundation
from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactIdentity
from bilqis_mlx.state_dag import persist


CAPABILITY = "A.IDENTITY"


def _foundation(root: Path, artifact: Path):
    repo = Path.cwd()
    source = (repo / "vendor/legacy-v16").resolve()
    context, _ = live_factory_context(repo, source)
    atlas = json.loads((artifact / "atlas.json").read_text())
    identity = AtlasArtifactIdentity(
        artifact.name, atlas["release_sha256"], atlas["source_bundle_id"])
    source_run, target = root / "source", root / "target"
    origin = Checkpoint("7" * 64, "bundles/issue1609-origin", 0, True)
    _, release_file, admission = _executable_factory_admission(
        source_run, context.release, origin, _fingerprint(context.graph), context.graph)
    persist(source_run, {
        "generation": 0,
        "factory_release_sha256": context.release.release_sha256,
        "factory_release_file": release_file,
        "factory_admission_v2": asdict(admission),
        "semantic_graph_sha256": _fingerprint(context.graph),
        "school": {"current_student": asdict(origin)},
        "result": "READY_FOR_HUMAN_START",
    })
    config = BamfFoundationConfig(
        source_run_dir=str(source_run), run_id="issue1609-disposable",
        run_seed=993, semantic_graph=context.graph, atlas_artifact=identity,
        optimizer_hyperparameters=HP)
    preflight_bamf_foundation(config, context.release, target)
    parent = load_accepted_generation(target)
    accepted = AcceptedRuntimeHost(target).source_context(
        graph=context.graph, source_root=source)
    feature = bind_accepted_execution_feature_context(target, parent, None)
    object.__setattr__(accepted, "_accepted_feature_context", feature)
    feature_path = feature.feature_artifact_path
    return context, source, target, parent, accepted, feature_path


def _assessment(context, parent, artifact: Path, rows, seed: int):
    instruments = factory_evaluation_instruments(
        context, parent, str(artifact), rows, seed=seed, release_prevalidated=True)
    solver, generation = factory_complete_solver(context, parent, str(artifact), instruments)
    cases = tuple(item.case for item in instruments)
    cohort = EvaluationCohort(
        EvidenceKind.FIXED_SCHOOL, cases, ((CAPABILITY, "A"),),
        "1" * 64, "2" * 64, "3" * 64, "4" * 64, (), (),
        case_census_digest(cases))
    assessment = evaluate_capabilities(solver, cohort, generation)
    return assessment.score(CAPABILITY)


def _qualifies(score) -> bool:
    correct, total = score
    return total > 0 and 10 * correct > 9 * total


def _championship_panel(context, parent, artifact: Path, cache):
    instruments, _contract = capability_championship_instruments(
        context, parent, str(artifact), cache, CAPABILITY)
    if not instruments:
        raise RuntimeError("ISSUE1609_CHAMPIONSHIP_PANEL_EMPTY")
    seeds = {item.source_seed for item in instruments}
    each = {item.source_each for item in instruments}
    if len(seeds) != 1 or len(each) != 1:
        raise RuntimeError("ISSUE1609_CHAMPIONSHIP_PANEL_SOURCE_DRIFT")
    return tuple(item.source_row for item in instruments), seeds.pop(), each.pop()


def _mlx_memory_sample() -> dict:
    return {
        "active_bytes": int(mx.get_active_memory()),
        "cache_bytes": int(mx.get_cache_memory()),
        "peak_bytes": int(mx.get_peak_memory()),
    }


def _accepted_context(base, source, target, parent):
    context = AcceptedRuntimeHost(target).source_context(
        graph=base.graph, source_root=source)
    feature = bind_accepted_execution_feature_context(target, parent, None)
    object.__setattr__(context, "_accepted_feature_context", feature)
    return context, feature.feature_artifact_path


def _retention_attempt(args, target, parent, context, feature_path, artifact,
                       panel_seed, panel_each, attempt, report):
    cache = bind_accepted_execution_cache(target)
    bind_current_retention_protection_plan(context, parent, cache)
    bound, train_rows, steps = real_candidate_training_horizon(
        target, parent, context, feature_path, artifact,
        learning_rate=args.learning_rate, horizon=args.steps_per_candidate,
        capability=CAPABILITY, source_each=panel_each,
        source_seed=panel_seed, retain_step_history=False)
    transaction = steps[-1].transaction
    report["memory_samples"].append({
        "stage": f"candidate_{attempt}_horizon_complete", **_mlx_memory_sample()})
    feature = bind_accepted_execution_feature_context(target, parent, None)
    object.__setattr__(context, "_accepted_feature_context", feature)
    evaluation = evaluate_factory_retention_candidate(
        context, transaction, str(artifact), CAPABILITY, run_dir=target,
        accepted_parent=parent, execution_cache=cache)
    decision = issue_factory_retention_decision(evaluation)
    scores = evaluation.decision.outcome_scores
    target_scores = tuple(item for item in scores if item[0] == CAPABILITY)
    entry = {
        "attempt": attempt, "steps": transaction.update_steps,
        "accepted": decision.accepted, "reason": decision.reason,
        "outcome_scores": [list(item) for item in scores],
        "training_row_ids": [row["id"] for row in train_rows],
        "target_delta": (target_scores[0][2] - target_scores[0][1]
                         if len(target_scores) == 1 else None),
        "protected_regressions": [
            list(item) for item in scores
            if item[0] != CAPABILITY and item[2] < item[1]],
    }
    return cache, bound, train_rows, transaction, evaluation, decision, entry


def _publish_attempt(target, parent, context, artifact, panel_rows, panel_seed,
                     cache, bound, train_rows, transaction, evaluation, decision,
                     entry, attempt, report):
    retained = resolve_candidate(transaction, accepted=True)
    successor = derive_c03_successor_bundle(
        target, retained, bound,
        next_seed=bound.identity.selection_seed + C03_FIXTURE_SEED_OFFSET,
        cursor=train_rows[0]["id"],
        delivery_events=({"event": "ISSUE1609_DISPOSABLE_RETENTION",
                          "optimizer_step": retained.optimizer_step},),
        candidate_transaction=transaction)
    successor = bind_factory_baseline_successor(evaluation, successor)
    qualification_score = _assessment(
        context, successor, artifact, panel_rows, panel_seed)
    entry["qualification_score"] = list(qualification_score)
    if _qualifies(qualification_score):
        successor = bind_accepted_championship_successor(
            target, parent, cache, successor, context, str(artifact), CAPABILITY,
            evaluation, checkpoint_origin_group="A",
            training=_training_exclusions(transaction),
            evidence_stage=CURRENT_EVIDENCE_STAGE,
            boundary_capabilities=(CAPABILITY,), local_panels=True)
    published = accept_and_publish(
        target, successor, retained, decision=decision,
        feature_sha256=successor.extents.factor_map_digest,
        training_authorities=transaction.training_authorities)
    report["memory_samples"].append({
        "stage": f"candidate_{attempt}_published", **_mlx_memory_sample()})
    entry["generation"] = published["generation"]


def _qualification_phase(args, base, source, target, parent, context, feature_path,
                         artifact, panel_rows, panel_seed, panel_each, report):
    initial_generation = parent.generation
    initial_optimizer_step = parent.retained_state.optimizer_step
    qualification_started = time.perf_counter()
    attempts = []
    for attempt in range(1, args.candidates + 1):
        state = _retention_attempt(
            args, target, parent, context, feature_path, artifact,
            panel_seed, panel_each, attempt, report)
        cache, bound, train_rows, transaction, evaluation, decision, entry = state
        attempts.append(entry)
        if not decision.accepted:
            break
        _publish_attempt(
            target, parent, context, artifact, panel_rows, panel_seed,
            cache, bound, train_rows, transaction, evaluation, decision,
            entry, attempt, report)
        parent = load_accepted_generation(target)
        context, feature_path = _accepted_context(base, source, target, parent)
        entry["panel_score"] = list(_assessment(
            context, parent, artifact, panel_rows, panel_seed))
        roles = (parent.championship_state or {}).get("active_roles", {})
        qualified_role = roles.get(CAPABILITY)
        del state, cache, bound, train_rows, transaction, evaluation, decision
        quiescent = capture_quiescent_memory_sample(attempt, mx=mx)
        report["memory_samples"].append({
            "stage": f"candidate_{attempt}_quiescent", **asdict(quiescent)})
        if qualified_role is not None:
            report["qualified_role"] = qualified_role
            break
    report["candidates"] = attempts
    report["qualification_wall_seconds"] = time.perf_counter() - qualification_started
    report["accepted_candidate_count"] = sum(1 for item in attempts if item["accepted"])
    report["retained_generation_count"] = parent.generation - initial_generation
    report["retained_optimizer_steps"] = (
        parent.retained_state.optimizer_step - initial_optimizer_step)
    report["protected_regressions"] = [
        item for attempt in attempts for item in attempt["protected_regressions"]]
    return parent, context, feature_path


def _adviser_phase(target, parent, context, artifact, panel_rows, panel_seed,
                   panel_each, before, report):
    roles = (parent.championship_state or {}).get("active_roles", {})
    if CAPABILITY not in roles:
        report["result"] = "NO_QUALIFIED_ROLE"
        return
    adviser_started = time.perf_counter()
    cache = bind_accepted_execution_cache(target)
    pool = prepare_championship_adviser_pool(
        target, parent, context, str(artifact), cache, reserve_gib=0.0)
    report["adviser_pool_wall_seconds"] = time.perf_counter() - adviser_started
    no_op = championship_mentor_supervision(
        pool, panel_rows[:panel_each], source_seed=panel_seed,
        teacher_strategy={"distill": 0.0})
    inference_started = time.perf_counter()
    advice = championship_mentor_supervision(
        pool, panel_rows[:panel_each], source_seed=panel_seed,
        teacher_strategy={"distill": 1.0})
    report["adviser_inference_wall_seconds"] = time.perf_counter() - inference_started
    after = _assessment(context, parent, artifact, panel_rows, panel_seed)
    adviser_rows = [row.to_record() for row in advice.rows]
    report.update({
        "result": "PASS" if advice.physical_inference_launches > 0 else "NO_ADVISER_LAUNCH",
        "foundation_score_after": list(after),
        "foundation_correct_delta": after[0] - before[0],
        "adviser_pool": {"direct": len(pool.direct), "soups": len(pool.soups),
                         "eligible_roles": pool.eligible_roles},
        "zero_distill_no_op": no_op is None,
        "adviser_physical_inference_launches": advice.physical_inference_launches,
        "adviser_logical_direct_votes": advice.logical_direct_votes,
        "adviser_logical_soup_votes": advice.logical_soup_votes,
        "adviser_eligible_rows": len(adviser_rows),
        "adviser_influenced_rows": sum(
            1 for row in adviser_rows if row["influence"] > 0.0),
        "adviser_rows": adviser_rows,
    })


def run(args):
    started = time.perf_counter()
    root = Path(args.run_root).resolve()
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    artifact = Path(args.artifact).resolve()
    if not (artifact / "atlas.json").is_file():
        raise SystemExit("A01 atlas artifact is required")
    mx.reset_peak_memory()
    report = {"schema": "bilqis.issue1609-native-qualification/v1", "capability": CAPABILITY}
    with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(root / "plane.sqlite3")}), \
            training_memory_policy(mx) as memory_policy, host_source_authority_patch(), \
            evidence_mode(strict=False), championship_adviser_session():
        report["memory_policy"] = memory_policy
        report["memory_samples"] = [{"stage": "policy_entered", **_mlx_memory_sample()}]
        foundation_started = time.perf_counter()
        base, source, target, parent, context, feature_path = _foundation(root, artifact)
        report["foundation_wall_seconds"] = time.perf_counter() - foundation_started
        panel_cache = bind_accepted_execution_cache(target)
        panel_rows, panel_seed, panel_each = _championship_panel(
            context, parent, artifact, panel_cache)
        before = _assessment(context, parent, artifact, panel_rows, panel_seed)
        report["foundation_score_before"] = list(before)
        report["qualification_panel_row_ids"] = [row["id"] for row in panel_rows]
        report["training_source_seed"] = panel_seed
        report["training_source_each"] = panel_each
        parent, context, feature_path = _qualification_phase(
            args, base, source, target, parent, context, feature_path, artifact,
            panel_rows, panel_seed, panel_each, report)
        _adviser_phase(
            target, parent, context, artifact, panel_rows, panel_seed,
            panel_each, before, report)
    report["wall_seconds"] = time.perf_counter() - started
    report["peak_mlx_bytes"] = int(mx.get_peak_memory())
    report["sovereign_run_touched"] = False
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["result"] == "PASS" else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--candidates", type=int, default=8)
    parser.add_argument("--steps-per-candidate", type=int, default=64)
    parser.add_argument("--learning-rate", type=float, default=C05_TRAINING_LEARNING_RATE)
    args = parser.parse_args()
    if args.candidates < 1 or args.steps_per_candidate < 1 or args.learning_rate <= 0:
        parser.error("candidate count, step count and learning rate must be positive")
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
