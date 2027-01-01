"""Exact private cold study owner and process-local numerical lifecycle."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import os
import threading

from bilqis_mlx.bootstrap_assets import ROOT
from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.runtime.atlas_study_provenance import (
    _STUDY_MIN_BATCH_ROWS, _STUDY_MAX_BATCH_ROWS, _BOOLEAN_LABEL_COUNT,
)
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning._atlas_candidate.transaction import _begin_learning_first_candidate
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode, strict_evidence_enabled
from bilqis_mlx.semantics.domains import contract_digest

from ....records import invalid
from ..contracts import PrivateStudyRuntimeCapability, StagedQuiescentTargetStudy, STUDY_TARGET_CAPABILITY_ID
from ..panel.fixed_panel import _fixture_source_payload, _frozen_native_context, _vendor_import_scope
from ..qualification import _require_private_seed_layout
from ..readonly_qualification import _load_private_quiescent_numerical_seed, _require_source_receipt
from ..readonly_target import _owned_files, _verify_target_scope, _require_unchanged_private_target
from .study_policy_panel import fixed_policy_panel


@dataclass(frozen=True)
class _PrivateRuntime:
    token: PrivateStudyRuntimeCapability
    stage: StagedQuiescentTargetStudy
    qualified: object
    student: object
    materialized: tuple
    context: object
    plan: object
    target: object
    fixed: object
    fixed_rows: tuple
    policy_panel: object
    expected_policy_panel_sha256: str
    policy_draws: tuple
    registry_digest: str | None
    transaction: object
    study_identity: str
    each: int
    steps: int
    rate: float
    memory_cap: int
    pid: int
    thread_id: int
    final_allocated_bytes: int | None = None


_ACTIVE=ContextVar("bilqis_private_study_runtime",default=None)
_STUDY_MAX_STEPS = 12
_STUDY_MEMORY_CAP_BYTES = 12_000_000_000
_STUDY_FIXED_TARGET_ROWS = 6
_STUDY_MATCHED_RATES = (8e-5, 4e-5)


def _require_runtime_target(runtime):
    target = runtime.plan.for_target(STUDY_TARGET_CAPABILITY_ID)
    if (runtime.target is not target
            or target.target_capability_id != STUDY_TARGET_CAPABILITY_ID
            or runtime.fixed.capability_id != target.target_capability_id
            or runtime.fixed != runtime.stage.target.cohort
            or not runtime.policy_panel.cohorts
            or runtime.policy_panel.cohorts[0] != runtime.fixed):
        invalid("BAMF_STUDY_RUNTIME_TARGET_DRIFT")


def require_private_study_runtime(token):
    runtime=_ACTIVE.get()
    if (strict_evidence_enabled() or type(token) is not PrivateStudyRuntimeCapability
            or runtime is None or runtime.token is not token
            or runtime.pid!=os.getpid() or runtime.thread_id!=threading.get_ident()
            or runtime.context.run_dir is not None
            or getattr(runtime.context,"_accepted_runtime_host",None) is not None
            or getattr(runtime.context,"_accepted_feature_context",None) is not None):
        invalid("BAMF_STUDY_RUNTIME_REQUIRED")
    _require_runtime_target(runtime)
    return runtime


def _advance_private_study_transaction(token, previous, successor):
    runtime = require_private_study_runtime(token)
    if (runtime.transaction is not previous or successor.parent is not previous.parent
            or successor.update_steps != previous.update_steps + 1):
        invalid("BAMF_STUDY_ACTUAL_UPDATE_REQUIRED")
    object.__setattr__(runtime, "transaction", successor)


@contextmanager
def _qualified_private_study_runtime(stage, *, each, steps, rate, memory_cap, max_policy_rows, expected_policy_panel_sha256):
    """Open one native exact cold private source and confine its study transaction."""
    if (type(stage) is not StagedQuiescentTargetStudy or _ACTIVE.get() is not None
            or type(each) is not int or not _STUDY_MIN_BATCH_ROWS <= each <= _STUDY_MAX_BATCH_ROWS
            or each % _BOOLEAN_LABEL_COUNT or type(steps) is not int or not 1 <= steps <= _STUDY_MAX_STEPS
            or rate not in _STUDY_MATCHED_RATES or type(memory_cap) is not int
            or not 0 < memory_cap <= _STUDY_MEMORY_CAP_BYTES
            or type(max_policy_rows) is not int or max_policy_rows < _STUDY_FIXED_TARGET_ROWS
            or type(expected_policy_panel_sha256) is not str or len(expected_policy_panel_sha256) != SHA256_HEX_LENGTH
            or os.environ.get("BILQIS_REDUCED_LEARNING_RATE")=="1"):
        invalid("BAMF_STUDY_RUNTIME_SCOPE_INVALID")
    numeric=stage.numerical_stage
    tip=_require_source_receipt(numeric,target_stage=stage)
    _require_private_seed_layout(numeric,numeric.source,semantic_root_identity=stage.semantic_root_identity)
    owned,payload=_owned_files(stage,tip)
    qualified,student,numeric_payload=_load_private_quiescent_numerical_seed(numeric,target_stage=stage)
    release,materialized,graph,plan,atlas_payload,registry_digest=_verify_target_scope(student,qualified,stage,tip,owned,payload)
    target=plan.for_target(STUDY_TARGET_CAPABILITY_ID)
    vendor_root=ROOT.parent.parent/"vendor"/"legacy-v16"
    vendor_payload,digest=_fixture_source_payload(vendor_root)
    if digest!=stage.target.source_tree_sha256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    with _vendor_import_scope(vendor_root):
        with evidence_mode(strict=True):
            context=_frozen_native_context(release,graph,vendor_root,target)
            policy_panel,policy_draws=fixed_policy_panel(context,release,qualified.stage.source,plan,target,
                                                        max_rows=max_policy_rows)
            fixed,rows=policy_draws[0]
        if (fixed!=stage.target.cohort or policy_panel.digest!=expected_policy_panel_sha256
                or context.run_dir is not None):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        identity=contract_digest(("matched-private-learning-first/v2",stage.target.source.checkpoint_sha256,
                                  policy_panel.digest,each,steps,memory_cap))
        parent=qualified.stage.source
        if parent.raw_optimizer_snapshot_sha256!=optimizer_snapshot_digest(student.retained_state.optimizer,
                                                                            student.retained_state.optimizer_step):
            invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
        transaction=_begin_learning_first_candidate(student.retained_state,parent.numerical_identity_sha256)
        token=object.__new__(PrivateStudyRuntimeCapability)
        runtime=_PrivateRuntime(token,stage,qualified,student,materialized,context,plan,target,fixed,rows,
                                policy_panel,expected_policy_panel_sha256,policy_draws,registry_digest,transaction,identity,each,steps,rate,memory_cap,os.getpid(),threading.get_ident())
        try:
            with evidence_mode(strict=False):
                active=_ACTIVE.set(runtime)
                try:
                    yield token
                finally:
                    _ACTIVE.reset(active)
        finally:
            vendor_payload.require_unchanged()
            final_allocated = _require_unchanged_private_target(
                stage, tip, qualified, student, payload, atlas_payload, numeric_payload)
            object.__setattr__(runtime, "final_allocated_bytes", final_allocated)
