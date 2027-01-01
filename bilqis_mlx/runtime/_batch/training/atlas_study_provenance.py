"""Process-live, nonpublishing B.NOT study coordinates; never C03 provenance."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import os
import threading

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode, strict_evidence_enabled
from bilqis_mlx.runtime.source_execution import SourceBatchAuthority, SourceExecutionContext, source_content_digest
from bilqis_mlx.semantics.domains import contract_digest


def _invalid(reason):
    ErrorBus.raise_(SCHOOL.BAMF_TRAINING_ADAPTER.INVALID, reason=reason)


def _digest(value):
    return isinstance(value, str) and len(value)==64 and all(c in "0123456789abcdef" for c in value)


@dataclass(frozen=True, init=False)
class BamfStudyStepProvenance:
    """One private native study step, deliberately not an accepted teacher visit."""
    study_identity: str
    run_seed: int
    visit_id: str
    capability_id: str
    generation_binding: str
    optimizer_step_seed: int
    step: int
    rows_sha256: str
    schema: str

    def __init__(self, *args, **kwargs):
        _invalid("BAMF_STUDY_STEP_CALLER_CONSTRUCTION_FORBIDDEN")

    def __reduce__(self):
        _invalid("BAMF_STUDY_STEP_SERIALIZATION_FORBIDDEN")


@dataclass(frozen=True)
class StudyAnswerSupervision:
    """Actual native bound Boolean answer decision and positive supervision."""
    row_id: str
    row_content_sha256: str
    gold: str
    decision_id: str
    unmasked: bool
    source_loss_multiplier: float
    logical_batch_weight: float
    positive_answer_decisions: int


@dataclass
class _StepScope:
    provenance: BamfStudyStepProvenance
    source_rows: tuple[tuple[str, str], ...]
    runtime_token: object
    transaction: object
    pid: int
    thread_id: int
    selected_rows: tuple[dict, ...]
    source_authority: SourceBatchAuthority
    parent_rows_sha256: str
    supervision: tuple[StudyAnswerSupervision, ...] | None = None


# The pinned native B.NOT provider has three operand families, seven depths
# and two truth labels. Draw its whole balanced pool once with native authority.
_STUDY_POOL_ROWS = 42
_STUDY_MIN_BATCH_ROWS = 4
_STUDY_MAX_BATCH_ROWS = 32
_BOOLEAN_LABELS = ("TRUE", "FALSE")
_BOOLEAN_LABEL_COUNT = len(_BOOLEAN_LABELS)
_ACTIVE = ContextVar("bilqis_native_private_study_step", default=None)


def _select_disjoint_study_rows(parent_rows, parent_episode_ids, fixed_rows, each, *, target_capability_id):
    parent_rows=tuple(parent_rows)
    identities={row["id"] for row in parent_rows}
    if (len(parent_rows)!=_STUDY_POOL_ROWS or len(identities)!=_STUDY_POOL_ROWS
            or len(parent_episode_ids)!=len(parent_rows)
            or any(row.get("capability") != target_capability_id or row.get("gold") not in _BOOLEAN_LABELS
                   for row in parent_rows)
            or any(sum(row["gold"]==label for row in parent_rows)!=_STUDY_POOL_ROWS // _BOOLEAN_LABEL_COUNT for label in _BOOLEAN_LABELS)):
        _invalid("BAMF_STUDY_NATIVE_POOL_DRIFT")
    if type(each) is not int or not _STUDY_MIN_BATCH_ROWS <= each <= _STUDY_MAX_BATCH_ROWS or each % _BOOLEAN_LABEL_COUNT:
        _invalid("BAMF_STUDY_STEP_SCOPE_INVALID")
    excluded={item.row_id for item in fixed_rows}|{item.episode_id for item in fixed_rows}
    counts={"TRUE":0,"FALSE":0}
    selected=[]
    for row,episode in zip(parent_rows,parent_episode_ids,strict=True):
        label=row["gold"]
        if (row["id"] in excluded or episode in excluded
                or counts[label] >= each // _BOOLEAN_LABEL_COUNT):
            continue
        counts[label]+=1
        selected.append(row)
    if len(selected)!=each:
        _invalid("BAMF_STUDY_DISJOINT_BALANCED_ROWS_UNAVAILABLE")
    return tuple(selected)


@contextmanager
def _private_study_step_scope(runtime_token, *, generation_binding, step):
    """Issue one token from the exact live private B13 study owner and native B11 generation proof."""
    from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_runtime import require_private_study_runtime
    from bilqis_mlx.runtime.backbone_identity import ExecutionGenerationBinding, require_execution_generation_binding
    runtime=require_private_study_runtime(runtime_token)
    source_context=runtime.context
    target_capability_id = runtime.target.target_capability_id
    if (strict_evidence_enabled() or _ACTIVE.get() is not None
            or runtime.fixed.capability_id != target_capability_id
            or runtime.target != runtime.plan.for_target(target_capability_id)
            or type(source_context) is not SourceExecutionContext or source_context.run_dir is not None
            or type(generation_binding) is not ExecutionGenerationBinding
            or type(step) is not int or step!=runtime.transaction.update_steps+1 or step>runtime.steps):
        _invalid("BAMF_STUDY_STEP_SCOPE_INVALID")
    source_seed=int(contract_digest((runtime.study_identity,"native-source-step",step))[:16],16)
    optimizer_step_seed=int(contract_digest((runtime.study_identity,"native-optimizer-step",step))[:16],16)
    # The scope itself owns the one strict native draw. It admits no caller
    # batch, delivery authority, or alternate seed.
    with evidence_mode(strict=True):
        parent_rows,parent_authority=source_context.draw_bound_rows(
            seed=source_seed,capability=target_capability_id,each=_STUDY_POOL_ROWS)
        source_context.require_bound_rows(parent_rows,parent_authority)
    if (type(parent_authority) is not SourceBatchAuthority or parent_authority.capability_id != target_capability_id
            or parent_authority.each!=_STUDY_POOL_ROWS or parent_authority.seed!=source_seed):
        _invalid("BAMF_STUDY_STEP_SEED_DRIFT")
    binding=require_execution_generation_binding(generation_binding,runtime.transaction.optimizer.parameters,
                                                  spec=runtime.student.topology,extents=runtime.student.extents)
    study_identity=runtime.study_identity;run_seed=runtime.student.run_identity.run_seed
    generation_binding=binding.generation_digest
    source_context.require_bound_rows(parent_rows,parent_authority)
    fixed=tuple(row for cohort in runtime.policy_panel.cohorts for row in cohort.ordered_rows)
    rows = _select_disjoint_study_rows(
        parent_rows, parent_authority.episode_ids, fixed, runtime.each,
        target_capability_id=target_capability_id)
    authority=source_context.bind_authorized_subset_rows(parent_rows,rows,parent_authority)
    source_context.require_bound_rows(rows,authority)
    coordinates=tuple((row["id"],source_content_digest((row,))) for row in rows)
    if len({identity for identity,_ in coordinates})!=len(rows):
        _invalid("BAMF_STUDY_STEP_SCOPE_INVALID")
    provenance=object.__new__(BamfStudyStepProvenance)
    for name,value in (
            ("study_identity",study_identity),("run_seed",run_seed),
            ("visit_id",contract_digest(("nonpublishing-study-visit/v1",study_identity,run_seed,target_capability_id))),
            ("capability_id",target_capability_id),("generation_binding",generation_binding),
            ("optimizer_step_seed",optimizer_step_seed),("step",step),
            ("rows_sha256",source_content_digest(rows)),("schema","bilqis.mlx.nonpublishing-study-step/v1")):
        object.__setattr__(provenance,name,value)
    scope=_StepScope(provenance,coordinates,runtime_token,runtime.transaction,os.getpid(),threading.get_ident(),
                     rows,authority,source_content_digest(parent_rows))
    token=_ACTIVE.set(scope)
    try:
        yield scope
    finally:
        _ACTIVE.reset(token)


def require_private_study_step(provenance, *, row=None, generation=None):
    scope=_ACTIVE.get()
    if (strict_evidence_enabled() or type(provenance) is not BamfStudyStepProvenance
            or scope is None or scope.provenance is not provenance
            or scope.pid!=os.getpid() or scope.thread_id!=threading.get_ident()
            or (generation is not None and generation!=provenance.generation_binding)
            or (row is not None and (row.get("id"),source_content_digest((row,))) not in scope.source_rows)):
        _invalid("BAMF_STUDY_STEP_PROVENANCE_REQUIRED")
    from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_runtime import require_private_study_runtime
    if require_private_study_runtime(scope.runtime_token).transaction is not scope.transaction:
        _invalid("BAMF_STUDY_STEP_PROVENANCE_REQUIRED")
    return scope


def _answer_supervision(batch, plan, targets, mask, multiplier,logical_weight):
    from bilqis_mlx.learning.atlas_readout import DecisionKind
    row=batch.sources[0].source_row
    require_private_study_step(batch.study_provenance,row=row,generation=plan.generation_binding)
    if (not plan.route_only or len(plan.decisions)!=1 or len(targets)!=1 or multiplier!=1.0):
        _invalid("BAMF_STUDY_DIRECT_BOOLEAN_SUPERVISION_REQUIRED")
    decision=plan.decisions[0];target=targets[0]
    if (decision.kind is not DecisionKind.OPERAND or len(decision.legal_values) != _BOOLEAN_LABEL_COUNT
            or len(decision.semantic_candidates) != _BOOLEAN_LABEL_COUNT
            or set(decision.semantic_candidates)!={("Boolean","TRUE"),("Boolean","FALSE")}
            or target.decision_id!=decision.decision_id or target.value not in decision.legal_values):
        _invalid("BAMF_STUDY_DIRECT_BOOLEAN_SUPERVISION_REQUIRED")
    label=dict(zip(decision.legal_values,decision.semantic_candidates,strict=True))[target.value][1]
    if label!=row.get("gold") or mask.get(decision.decision_id) is not True:
        _invalid("BAMF_STUDY_DIRECT_BOOLEAN_SUPERVISION_REQUIRED")
    return StudyAnswerSupervision(row["id"],source_content_digest((row,)),label,
                                  decision.decision_id,True,multiplier,logical_weight,1)


def record_private_study_supervision(batches, plans, targets, masks, multipliers,resource_plan):
    """Observe the actual C08→B11 native loss arguments; no choice of output."""
    scope=require_private_study_step(batches[0].study_provenance)
    if scope.supervision is not None:
        _invalid("BAMF_STUDY_SUPERVISION_ALREADY_OBSERVED")
    resource_plan.__post_init__()
    if (resource_plan.logical_row_ids!=tuple(row[0] for row in scope.source_rows)
            or resource_plan.generation_binding!=scope.provenance.generation_binding
            or tuple(index for group in resource_plan.groups for index in group)!=tuple(range(len(batches)))):
        _invalid("BAMF_STUDY_SUPERVISION_ROW_DRIFT")
    logical_weight=1./len(batches)
    observed=tuple(_answer_supervision(b,p,t,m,w,logical_weight) for b,p,t,m,w in
                   zip(batches,plans,targets,masks,multipliers,strict=True))
    if tuple((x.row_id,x.row_content_sha256) for x in observed)!=scope.source_rows:
        _invalid("BAMF_STUDY_SUPERVISION_ROW_DRIFT")
    scope.supervision=observed
