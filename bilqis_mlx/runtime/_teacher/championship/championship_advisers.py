"""Native R05 championship advisers over already-lawful Factory source rows."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import math

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.learning._championship.adviser_supervision import (
    MentorRowInfluence, issue_mentor_supervision, mentor_policy_binding,
)
from bilqis_mlx.learning._championship.champion_confidence import MAX_INFLUENCE
from bilqis_mlx.learning._championship.cohort_soup import (
    POLICY_ID, cohort_vote_count,
)
from bilqis_mlx.runtime.factory_complete_solver import (
    factory_complete_solver, factory_evaluation_instruments,
)
from bilqis_mlx.semantics.domains import contract_digest

from bilqis_mlx.runtime.bamf_operator._championship_replay import _accepted_ancestor
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled
from bilqis_mlx.runtime.championship_adviser_pool import (
    ChampionshipAdviserPool, prepare_adviser_pool,
)


def _invalid(reason):
    ErrorBus.Raise(SCHOOL.MODEL_TOPOLOGY.INVALID, reason=reason)


def _answer_identity(answer):
    return (answer.type_name, answer.state, answer.semantic_release,
            contract_digest(answer.value))


_SESSION_ADVISERS = ContextVar("bamf_session_advisers", default=None)
_MAX_CACHED_LESSONS = 2


@contextmanager
def championship_adviser_session():
    token = _SESSION_ADVISERS.set({})
    try:
        yield
    finally:
        _SESSION_ADVISERS.reset(token)


def prepare_championship_adviser_pool(
        run_dir: Path, parent, source_context, atlas_artifact_path: str, cache, *,
        reserve_gib: float) -> ChampionshipAdviserPool | None:
    """Load each native champion once and materialize immutable cohort soups."""
    session = None if strict_mode_enabled() else _SESSION_ADVISERS.get()
    return prepare_adviser_pool(
        run_dir, parent, source_context, atlas_artifact_path, cache,
        reserve_gib=reserve_gib, session=session,
        accepted_ancestor=_accepted_ancestor,
        strict_mode_enabled=strict_mode_enabled, invalid=_invalid)


def _evaluate(adviser, pool, instruments):
    solver, generation = factory_complete_solver(
        pool.source_context, pool.parent, pool.atlas_artifact_path,
        instruments, parameters=adviser.weights,
        execution_binding=adviser.execution_binding,
        authenticated=pool.authenticated_feature_context)
    measured = solver.evaluate_cases(
        tuple(item.case.goal for item in instruments), generation)
    telemetry = solver.telemetry_for() if solver.telemetry_for is not None else {}
    launches = int(telemetry.get("shared_backbone_launches", 0)) + int(
        telemetry.get("scalar_neural_launches", 0))
    return tuple(_answer_identity(result.answer) == _answer_identity(item.case.gold)
                 for item, (result, _tools) in zip(instruments, measured, strict=True)), launches


def _lesson_cache_key(rows, source_seed):
    from bilqis_mlx.runtime.source_execution import source_content_digest
    return source_seed, source_content_digest(rows)


def prepare_championship_mentor_instruments(
        pool, rows, *, source_seed: int, prepared_source_inputs):
    """Compile exact C05 instruments from the candidate lane's prepared rows."""
    if pool is None or strict_mode_enabled():
        return None
    rows = tuple(rows)
    if (not pool.direct and not pool.soups
            or _lesson_cache_key(rows, source_seed) in pool.lesson_cache):
        return None
    prepared_rows = tuple(getattr(prepared_source_inputs, "source_rows", ()))
    by_identity = {id(item.row): item for item in prepared_rows}
    try:
        mentor_prepared_rows = tuple(by_identity[id(row)] for row in rows)
    except KeyError:
        _invalid("BAMF_ADVISER_PREPARED_SOURCE_ROW_MISSING")
    return factory_evaluation_instruments(
        pool.source_context, pool.parent, pool.atlas_artifact_path, rows,
        seed=source_seed, release_prevalidated=True,
        authenticated=pool.authenticated_feature_context,
        # Preparation counts enrichment even though mentors score only direct rows.
        each=prepared_source_inputs.source_each,
        prepared_source_rows=mentor_prepared_rows)


def _lesson_advice(pool, rows, source_seed, *, prepared_instruments=None):
    strict = strict_mode_enabled()
    if not strict:
        key = _lesson_cache_key(rows, source_seed)
        cached = pool.lesson_cache.get(key)
        if cached is not None:
            instruments, direct, soups, pending_launches = cached
            if pending_launches:
                pool.lesson_cache[key] = (instruments, direct, soups, 0)
            return instruments, direct, soups, pending_launches
    if prepared_instruments is None:
        instruments = factory_evaluation_instruments(
            pool.source_context, pool.parent, pool.atlas_artifact_path, rows,
            seed=source_seed, release_prevalidated=True,
            authenticated=pool.authenticated_feature_context)
    else:
        instruments = tuple(prepared_instruments)
        if (len(instruments) != len(rows)
                or any(item.source_row is not row
                       for item, row in zip(instruments, rows))):
            _invalid("BAMF_ADVISER_PREPARED_INSTRUMENT_DRIFT")
    results = {}
    launches = 0
    direct, soups = [], []
    capabilities = {item.case.capability_id for item in instruments}
    for adviser in (*pool.direct, *pool.soups):
        identity = id(adviser.weights)
        if not strict and adviser.kind == "DIRECT" and not capabilities.intersection(adviser.capabilities):
            accepted = (False,) * len(instruments)
        elif not strict and identity in results:
            accepted = results[identity]
        else:
            accepted, count = _evaluate(adviser, pool, instruments)
            launches += count
            results[identity] = accepted
        (direct if adviser.kind == "DIRECT" else soups).append((adviser, accepted))
    if not strict:
        pool.lesson_cache[key] = (instruments, direct, soups, 0)
        # Reused pools may survive many rejected visits; keep lesson tensors bounded.
        while len(pool.lesson_cache) > _MAX_CACHED_LESSONS:
            pool.lesson_cache.pop(next(iter(pool.lesson_cache)))
    return instruments, direct, soups, launches


def championship_mentor_supervision(
        pool: ChampionshipAdviserPool | None, rows, *, source_seed: int,
        teacher_strategy: dict, prepared_instruments=None) -> object | None:
    """Gold-gate frozen advisers and return bounded HOW-only row influence."""
    if pool is None:
        return None
    distill = teacher_strategy.get("distill", 0.0) if isinstance(teacher_strategy, dict) else None
    if type(distill) not in (int, float) or not math.isfinite(distill) or not 0 <= distill <= 1:
        _invalid("BAMF_ADVISER_DISTILL_INVALID")
    if distill == 0 or (not pool.direct and not pool.soups):
        return None
    rows = tuple(rows)
    instruments, direct_results, soup_results, launches = _lesson_advice(
        pool, rows, source_seed, prepared_instruments=prepared_instruments)
    capability_map = pool.source_context.release.execution_plan.capability_map
    influence_rows = []
    soup_total = 0.0
    for index, (row, instrument) in enumerate(zip(rows, instruments, strict=True)):
        target_cohort = capability_map[instrument.case.capability_id].grade_id
        direct_records, soup_records = [], []
        direct_votes, soup_votes, influence = 0, 0.0, 0.0
        for adviser, accepted in direct_results:
            correct = bool(accepted[index])
            eligible = instrument.case.capability_id in adviser.capabilities
            logical_votes = int(eligible)
            direct_records.append({
                "kind": "DIRECT", "adviser_id": adviser.adviser_id,
                "logical_votes": logical_votes,
                "accepted": bool(correct and eligible),
                "capabilities": list(adviser.capabilities),
            })
            if correct and eligible:
                direct_votes += logical_votes
                influence += (
                    MAX_INFLUENCE * float(distill)
                    * logical_votes / pool.eligible_roles)
        for adviser, accepted in soup_results:
            breadth = cohort_vote_count(
                adviser.soup_snapshot, target_cohort, pool.cohort_count)
            correct = bool(accepted[index])
            soup_records.append({
                "kind": "SOUP", "adviser_id": adviser.adviser_id,
                "cohort_id": adviser.soup_snapshot["cohort_id"],
                "logical_votes": breadth, "accepted": correct,
            })
            if correct:
                soup_votes += breadth
                influence += MAX_INFLUENCE * float(distill) * breadth / pool.eligible_roles
        influence = min(float(MAX_INFLUENCE), float(influence))
        soup_total += soup_votes
        source_row = dict(row)
        from bilqis_mlx.runtime.source_execution import source_content_digest
        influence_rows.append(MentorRowInfluence(
            source_row["id"], instrument.case.capability_id,
            source_content_digest((source_row,)), influence, direct_votes, soup_votes,
            tuple(direct_records), tuple(soup_records)))
    return issue_mentor_supervision(
        pool.accepted_manifest_sha256, pool.epoch_sha256, POLICY_ID,
        mentor_policy_binding(POLICY_ID, teacher_strategy),
        source_seed, tuple(influence_rows),
        physical_inference_launches=launches,
        logical_direct_votes=sum(adviser.breadth for adviser in pool.direct),
        logical_soup_votes=soup_total)


__all__ = (
    "ChampionshipAdviserPool", "championship_mentor_supervision",
    "prepare_championship_adviser_pool", "championship_adviser_session",
    "prepare_championship_mentor_instruments",
)
