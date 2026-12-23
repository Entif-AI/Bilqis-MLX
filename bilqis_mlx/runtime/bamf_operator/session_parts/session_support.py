"""Visit context, evidence and resource helpers for the BAMF operator."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import math
import shutil
from bilqis_mlx.profiling import diagnostic_clock

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.paths import LEGACY_SOURCE
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import (
    bind_accepted_execution_feature_context,
)
from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
from ..evidence_parts.validation import validate_candidate_horizon_event



def _invalid(reason: str):
    ErrorBus.raise_(SCHOOL.BAMF_FIRST_STUDENT.INVALID, reason=reason)


@dataclass(frozen=True)
class BamfPreparedVisit:
    """One owner-composed candidate with no rejection/publication side effect."""

    status: str
    parent: object
    selection: object | None = None
    step: object | None = None
    steps: tuple = ()
    decision: object | None = None
    retained: object | None = None
    capability: str | None = None
    successor: object | None = None
    identity_metrics: dict | None = None
    resource: dict | None = None
    candidate_evidence: dict | None = None
    how_outcome: dict | None = None
    structural_weaknesses: tuple = ()
    exact_misses: tuple = ()
    exact_miss_authority: object | None = None
    exact_replay_delivered: tuple = ()
    exact_replay_attempted: tuple = ()
    learning_health: dict | None = None
    rejection_journal_ordinal: int | None = None
    rejection_attempt_ordinal: int | None = None
    preflight: object | None = None


@dataclass(frozen=True)
class BamfOperatorResult:
    status: str
    visits: int
    accepted: int
    rejected: int
    generation: int
    optimizer_step: int
    source_prefetch_workers: int = 0
    source_prefetch_wait_seconds: float = 0.0
    source_prefetch_overlap_seconds: float = 0.0
    source_prefetch_prepared_steps: int = 0
    source_prefetch_serial_steps: int = 0
    pipeline_submitted_steps: int = 0
    pipeline_prepared_steps: int = 0
    pipeline_discarded_steps: int = 0
    pipeline_discarded_preparation_seconds: float = 0.0
    pipeline_host_preparation_seconds: float = 0.0
    pipeline_host_overlap_seconds: float = 0.0
    pipeline_host_wait_seconds: float = 0.0
    pipeline_accelerator_wait_for_host_seconds: float = 0.0
    admission_status: str | None = None
    admission_advances: int = 0
    elapsed_seconds: float = 0.0
    stop_receipt_sha256: str | None = None
    skipped: int = 0


def _execution_context(
        run_dir: Path, *, currentness_metrics=None, performance_metrics=None):
    started = diagnostic_clock() if performance_metrics is not None else None
    host = AcceptedRuntimeHost(run_dir, currentness_metrics=currentness_metrics)
    if performance_metrics is not None:
        performance_metrics["accepted_runtime_host_wall_seconds"] = max(
            0.0, diagnostic_clock() - started)
    started = diagnostic_clock() if performance_metrics is not None else None
    parent = load_accepted_generation(run_dir)
    if performance_metrics is not None:
        performance_metrics["accepted_generation_load_wall_seconds"] = max(
            0.0, diagnostic_clock() - started)
    from .evidence_mode import strict_mode_enabled
    if not strict_mode_enabled():
        from bilqis_mlx.runtime.bamf_bundle.currentness_transaction import (
            bind_accepted_currentness_transaction,
        )
        bind_accepted_currentness_transaction(
            run_dir, parent, host._accepted_cache, metrics=currentness_metrics)
    started = diagnostic_clock() if performance_metrics is not None else None
    context = host.source_context(source_root=LEGACY_SOURCE.resolve())
    # A resumed visit may draw from any admitted provider before a predicate draw.
    if getattr(context, "source_root", None) == LEGACY_SOURCE.resolve():
        from bilqis_mlx.grade_a_probe import read_sources
        read_sources(context.source_root)
    if performance_metrics is not None:
        performance_metrics["accepted_source_context_wall_seconds"] = max(
            0.0, diagnostic_clock() - started)
    if strict_mode_enabled():
        for event in getattr(parent, "outbox", ()):
            if (isinstance(event, dict)
                    and event.get("event") == "BAMF_C16_3_ACCEPTED"
                    and isinstance(event.get("candidate_evidence"), dict)):
                validate_candidate_horizon_event(run_dir, event, context.release)
    started = diagnostic_clock() if performance_metrics is not None else None
    authenticated = bind_accepted_execution_feature_context(
        run_dir, parent, None)
    if performance_metrics is not None:
        performance_metrics["accepted_feature_authentication_wall_seconds"] = max(
            0.0, diagnostic_clock() - started)
    object.__setattr__(context, "_accepted_feature_context", authenticated)
    return (
        parent, context, authenticated.selection.path,
        authenticated.feature_artifact_path,
    )


def _step_seed(visit_id: str, ordinal: int = 1) -> int:
    if type(ordinal) is not int or ordinal < 1:
        _invalid("BAMF_C16_3_STEP_ORDINAL_INVALID")
    suffix = "" if ordinal == 1 else f"|step={ordinal}"
    return int.from_bytes(sha256(
        f"bilqis.bamf.c16.3-step-seed/v1|{visit_id}{suffix}".encode()).digest()[:8], "big")


_IDENTITY_INTEGER_FIELDS = (
    "candidate_identity_full_computations",
    "candidate_identity_numerical_bytes_hashed",
    "candidate_identity_binding_issues",
    "candidate_identity_binding_reuses",
    "candidate_identity_require_calls",
)
_IDENTITY_FLOAT_FIELDS = (
    "candidate_identity_full_hash_wall_seconds",
    "candidate_identity_require_wall_seconds",
)


def _validated_identity_metrics(identity: dict, identity_metrics) -> dict:
    if identity_metrics is not None:
        if not isinstance(identity_metrics, dict):
            _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
        identity = {
            name: identity_metrics.get(name, 0)
            for name in _IDENTITY_INTEGER_FIELDS + _IDENTITY_FLOAT_FIELDS
        }
    if (any(type(identity[name]) is not int or identity[name] < 0
            for name in _IDENTITY_INTEGER_FIELDS)
            or any(type(identity[name]) not in (int, float)
                   or type(identity[name]) is bool
                   or not math.isfinite(identity[name]) or identity[name] < 0
                   for name in _IDENTITY_FLOAT_FIELDS)):
        _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
    return identity


def _validated_source_metrics(source_metrics) -> tuple[int, int, int]:
    if source_metrics is None:
        return 0, 0, 0
    from bilqis_mlx.runtime.source_execution import SourcePreparationMetrics
    if type(source_metrics) is not SourcePreparationMetrics:
        _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
    values = (
        source_metrics.provider_draws,
        source_metrics.source_context_builds,
        source_metrics.compiled_source_builds,
    )
    if any(type(value) is not int or value < 0 for value in values):
        _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
    return values


def _resource_observation(
        run_dir: Path, step, source_metrics=None, *, identity_metrics=None) -> dict:
    """Capture only resource facts the accepted visit can truthfully support."""
    steps = step if type(step) is tuple else (step,)
    if not steps:
        _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
    budget, wall_seconds = None, 0.0
    atlas_reloads = feature_rebuilds = 0
    visit_atlas_reloads = visit_feature_rebuilds = None
    identity = {name: 0 for name in _IDENTITY_INTEGER_FIELDS}
    identity.update({name: 0.0 for name in _IDENTITY_FLOAT_FIELDS})
    for ordinal, item in enumerate(steps, 1):
        cost = getattr(item, "realized_cost", None)
        if not isinstance(cost, dict):
            _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
        current_budget = cost.get("c08_memory_budget_bytes")
        current_wall = cost.get("wall_seconds")
        current_atlas = cost.get("atlas_reload_count", 0)
        current_features = cost.get("feature_manifest_rebuild_count", 0)
        current_visit_atlas = cost.get("visit_atlas_reload_count", current_atlas)
        current_visit_features = cost.get(
            "visit_feature_manifest_rebuild_count", current_features)
        if (type(current_budget) is not int or current_budget <= 0
                or (budget is not None and current_budget != budget)
                or type(current_wall) not in (int, float) or type(current_wall) is bool
                or not math.isfinite(current_wall) or current_wall <= 0
                or cost.get("optimizer_steps") != 1
                or cost.get("candidate_optimizer_steps", ordinal) != ordinal
                or type(current_atlas) is not int or current_atlas < 0
                or type(current_features) is not int or current_features < 0
                or type(current_visit_atlas) is not int or current_visit_atlas < 0
                or type(current_visit_features) is not int or current_visit_features < 0
                or (visit_atlas_reloads is not None
                    and current_visit_atlas != visit_atlas_reloads)
                or (visit_feature_rebuilds is not None
                    and current_visit_features != visit_feature_rebuilds)):
            _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
        budget = current_budget
        wall_seconds += float(current_wall)
        atlas_reloads += current_atlas
        feature_rebuilds += current_features
        for name in _IDENTITY_INTEGER_FIELDS + _IDENTITY_FLOAT_FIELDS:
            identity[name] += cost.get(name, 0)
        visit_atlas_reloads = current_visit_atlas
        visit_feature_rebuilds = current_visit_features
    final_transaction = getattr(steps[-1], "transaction", None)
    optimizer_steps = getattr(final_transaction, "update_steps", len(steps))
    if optimizer_steps != len(steps):
        _invalid("BAMF_C16_3_RESOURCE_OBSERVATION_INVALID")
    identity = _validated_identity_metrics(identity, identity_metrics)
    provider_draws, source_context_builds, compiled_source_builds = (
        _validated_source_metrics(source_metrics))
    disk_used = shutil.disk_usage(Path(run_dir)).used
    return {
        "schema": "bilqis.bamf.c16.3-resource-observation/v2",
        "memory_budget_bytes": budget,
        "disk_used_bytes": disk_used,
        "optimizer_steps": optimizer_steps,
        "wall_seconds": float(wall_seconds),
        "atlas_reload_count": atlas_reloads,
        "feature_manifest_rebuild_count": feature_rebuilds,
        "visit_atlas_reload_count": visit_atlas_reloads,
        "visit_feature_manifest_rebuild_count": visit_feature_rebuilds,
        **identity,
        "provider_draw_count": provider_draws,
        "source_context_build_count": source_context_builds,
        "compiled_source_build_count": compiled_source_builds,
    }
