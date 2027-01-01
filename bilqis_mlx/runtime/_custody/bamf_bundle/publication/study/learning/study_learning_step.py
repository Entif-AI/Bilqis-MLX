"""Private native C02/B11/B12 learning-first step; no accepted continuation."""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import os

from bilqis_mlx.factory.teaching import describe_delivered_teaching
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning._atlas_candidate.step import learning_first_candidate_step
from bilqis_mlx.learning._atlas_candidate.transaction import CandidateTransaction
from bilqis_mlx.runtime.atlas_model_contracts import (
    BamfCompiledBatch, BamfLearningParticipationExecution, BamfLossExecution, require_bamf_loss_execution,
)
from bilqis_mlx.runtime.atlas_optimizer import _StudyNumericObservation
from bilqis_mlx.runtime.atlas_resources import MemoryBudget
from bilqis_mlx.runtime.atlas_study_provenance import (
    BamfStudyStepProvenance, StudyAnswerSupervision, _private_study_step_scope, require_private_study_step,
)
from bilqis_mlx.runtime.atlas_training_contracts import BamfLearningRowMetadata, BamfTrainingBatch
from bilqis_mlx.runtime.backbone_identity import issue_execution_generation_binding
from bilqis_mlx.runtime.bamf_bundle.admission import derive_participation_inputs
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_evidence_enabled
from bilqis_mlx.runtime.c08_gradient_contracts import require_logical_batch_gradient_execution
from bilqis_mlx.runtime.factory_candidate_components import _resource_plan
from bilqis_mlx.runtime.factory_candidate_microbatch import execute_factory_logical_batch
from bilqis_mlx.runtime.factory_training_preparation import _learning_first_source_inputs
from bilqis_mlx.runtime.factory_training_source import _bind_learning_first_rows
from bilqis_mlx.runtime.learning_first_compiler import compile_learning_first_training_batch
from bilqis_mlx.runtime.model_topology_v2 import bamf_parameter_census
from bilqis_mlx.runtime.source_execution import source_content_digest

from ....feature.context import AuthenticatedCandidateFeatureContext
from ....records import invalid
from ..panel.panel_scoring import _private_target_context
from ..contracts import StudyLearningArmWitness
from .study_runtime import (
    _advance_private_study_transaction, _qualified_private_study_runtime,
    require_private_study_runtime,
)
from .study_fixed_policy import measure_private_fixed_policy


@dataclass(frozen=True)
class _PreparedPrivateStudyBatch:
    training_batch: BamfTrainingBatch
    compiled_rows: tuple[BamfCompiledBatch, ...]
    semantic_context: AuthenticatedCandidateFeatureContext
    learning_first_cache: object = None

    def __post_init__(self):
        if (strict_evidence_enabled() or type(self.training_batch) is not BamfTrainingBatch
                or type(self.semantic_context) is not AuthenticatedCandidateFeatureContext
                or self.learning_first_cache is not None
                or type(self.compiled_rows) is not tuple or len(self.compiled_rows)!=len(self.training_batch.rows)
                or not self.compiled_rows):
            invalid("BAMF_STUDY_PREPARED_BATCH_REQUIRED")
        self.training_batch.__post_init__()
        self.semantic_context.__post_init__()
        for row,compiled in zip(self.training_batch.rows,self.compiled_rows,strict=True):
            if (type(row.provenance) is not BamfLearningRowMetadata
                    or type(row.provenance.visit) is not BamfStudyStepProvenance
                    or type(compiled) is not BamfCompiledBatch
                    or compiled.study_provenance is not row.provenance.visit
                    or row.provenance.row_id!=compiled.sources[0].source_row.get("id")):
                invalid("BAMF_STUDY_PREPARED_BATCH_REQUIRED")
            require_private_study_step(compiled.study_provenance,row=compiled.sources[0].source_row,
                                       generation=self.training_batch.generation_binding)


@dataclass(frozen=True)
class StudyLearningStepWitness:
    study_identity: str
    step: int
    source_seed: int
    optimizer_step_seed: int
    ordered_row_ids: tuple[str, ...]
    source_rows_sha256: str
    parent_rows_sha256: str
    delivered_content_sha256: str
    input_generation_sha256: str
    plan_sha256: str
    memory_cap: int
    resource_groups: tuple[tuple[int,...],...]
    supervision: tuple[StudyAnswerSupervision, ...]
    training_source_families: tuple[str,...]
    reference_family_overlap: tuple[str,...]
    actual_learning_rate: float
    mean_native_loss: float
    output_optimizer_sha256: str
    update_steps: int


def _prepare_step(student, source_context, materialized, rows, authority, scope, *, source_seed):
    capability_id = scope.provenance.capability_id
    if (source_context.run_dir is not None or authority.seed != source_seed
            or authority.each != len(rows) or authority.capability_id != capability_id):
        invalid("BAMF_STUDY_PREPARED_BATCH_REQUIRED")
    source_context.require_bound_rows(rows,authority)
    candidate,authenticated=_private_target_context(student,materialized)
    delivery = describe_delivered_teaching(
        source_context.release, capability_id, f"source.direct/{capability_id}", rows)
    source_rows,model_sources,ahead_used,ahead_discarded=_learning_first_source_inputs(
        source_context,authenticated,rows,source_seed=source_seed,source_each=len(rows),learning_first_cache=None)
    if ahead_used or ahead_discarded:
        invalid("BAMF_STUDY_PREPARED_BATCH_REQUIRED")
    step=scope.provenance
    training=compile_learning_first_training_batch(
        rows,source_context,student.topology,delivery_capability=capability_id,
        teacher_strategy={"study": f"matched-direct-{capability_id}", "source": f"source.direct/{capability_id}"},
        requested_count=len(rows),optimizer_step_seed=step.optimizer_step_seed,visit_provenance=step,
        rehearsal_by_id={},fresh_support_by_id={},generation_binding=step.generation_binding,
        prepared_model_sources=model_sources,delivered_content_sha256=delivery.specimen_content_sha256)
    compiled=_bind_learning_first_rows(source_context,candidate,authenticated,training,source_rows,None,
                                      source_seed=source_seed,source_each=len(rows))
    return _PreparedPrivateStudyBatch(training,compiled,authenticated)


def _require_native_gradient(gradient, plan, scope):
    gradient=require_logical_batch_gradient_execution(gradient)
    if (gradient.generation_binding!=scope.provenance.generation_binding
            or gradient.source_digest!=plan.source_digest or gradient.plan_digest!=plan.digest
            or gradient.distributed_metadata is not None
            or len(gradient.loss_executions)!=len(scope.source_rows)
            or scope.supervision is None or len(scope.supervision)!=len(scope.source_rows)):
        invalid("BAMF_STUDY_NATIVE_GRADIENT_REQUIRED")
    for execution in gradient.loss_executions:
        if type(execution) is BamfLearningParticipationExecution:
            execution.__post_init__()
            generation=execution.generation_binding
        elif type(execution) is BamfLossExecution:
            require_bamf_loss_execution(execution)
            generation=execution.output.generation_binding
        else:
            invalid("BAMF_STUDY_NATIVE_GRADIENT_REQUIRED")
        if generation!=scope.provenance.generation_binding:
            invalid("BAMF_STUDY_NATIVE_GRADIENT_REQUIRED")
    return gradient


def _coordinates(prepared):
    primary=[]
    for row in prepared.training_batch.rows:
        meta=row.provenance
        if (not meta.source_family_id or not meta.episode_id or not meta.source_row_content_sha256
                or meta.rehearsal is not None or meta.auxiliary_role is not None):
            invalid("BAMF_STUDY_SOURCE_COORDINATES_REQUIRED")
        primary.append((meta.capability_id,meta.source_family_id,meta.episode_id,meta.row_id,meta.source_row_content_sha256))
    return tuple(primary),tuple(sorted(set(row[:3] for row in primary)))


def _native_step(student,transaction,source_context,materialized,rows,authority,scope,*,source_seed,rate,memory_cap):
    prepared=_prepare_step(student,source_context,materialized,rows,authority,scope,source_seed=source_seed)
    budget=MemoryBudget(bamf_parameter_census(student.topology,student.extents),allocation_bytes=memory_cap)
    plan,_=_resource_plan(prepared,student,budget)
    if plan.estimated_peak_bytes>memory_cap:
        invalid("BAMF_STUDY_RESOURCE_PLAN_BOUND_EXCEEDED")
    gradient,_authorities,_targets=execute_factory_logical_batch(
        transaction.optimizer.parameters,prepared,source_context,materialized[1],
        scope.provenance.generation_binding,None,plan)
    gradient=_require_native_gradient(gradient,plan,scope)
    if any(item is not None for item in _authorities):
        invalid("BAMF_STUDY_ACCEPTED_AUTHORITY_FORBIDDEN")
    primary,coordinates=_coordinates(prepared)
    group_eligible,_active=derive_participation_inputs(student)
    observations = _StudyNumericObservation()
    successor=learning_first_candidate_step(
        transaction,gradient.gradients,gradient.loss_executions,group_eligible,
        replace(student.optimizer_hyperparameters,learning_rate=rate),
        primary_delivery=primary,training_source_coordinates=coordinates,
        spec=student.topology,extents=student.extents,max_norm=1.0,numeric_observation=observations)
    if (successor.parent is not transaction.parent or successor.update_steps!=transaction.update_steps+1
            or observations.get("applied_learning_rate")!=rate):
        invalid("BAMF_STUDY_ACTUAL_UPDATE_REQUIRED")
    loss=float(gradient.weighted_mean_loss.item())
    if not math.isfinite(loss):
        invalid("BAMF_STUDY_NATIVE_GRADIENT_REQUIRED")
    runtime=require_private_study_runtime(scope.runtime_token)
    families=tuple(sorted({row[1] for row in primary}))
    overlap=tuple(sorted(set(families)&{row.family_id for row in runtime.fixed.ordered_rows}))
    witness=StudyLearningStepWitness(
        scope.provenance.study_identity,scope.provenance.step,source_seed,scope.provenance.optimizer_step_seed,
        tuple(row["id"] for row in rows),source_content_digest(rows),scope.parent_rows_sha256,
        prepared.training_batch.delivered_content_sha256,scope.provenance.generation_binding,plan.digest,
        memory_cap,tuple(tuple(group) for group in plan.groups),scope.supervision,families,overlap,
        observations["applied_learning_rate"],loss,
        optimizer_snapshot_digest(successor.optimizer,student.retained_state.optimizer_step+successor.update_steps),
        successor.update_steps)
    return successor,witness


def _execute_private_study_step(runtime_token):
    runtime=require_private_study_runtime(runtime_token)
    student,transaction,context=runtime.student,runtime.transaction,runtime.context
    step=transaction.update_steps+1
    if (strict_evidence_enabled() or type(transaction) is not CandidateTransaction
            or not transaction.learning_first or transaction.parent is not student.retained_state
            or not 1<=step<=runtime.steps or os.environ.get("BILQIS_REDUCED_LEARNING_RATE")=="1"):
        invalid("BAMF_STUDY_STEP_SCOPE_INVALID")
    generation=issue_execution_generation_binding(transaction.optimizer.parameters,
                                                  spec=student.topology,extents=student.extents)
    with _private_study_step_scope(runtime_token,generation_binding=generation,step=step) as scope:
        successor,witness=_native_step(student,transaction,context,runtime.materialized,
                                       scope.selected_rows,scope.source_authority,scope,source_seed=scope.source_authority.seed,rate=runtime.rate,memory_cap=runtime.memory_cap)
    _advance_private_study_transaction(runtime_token, transaction, successor)
    return witness


def measure_private_quiescent_learning_arm(stage, *, each, steps, rate, memory_cap,
                                           max_policy_rows, expected_policy_panel_sha256):
    """One exact nonpublishing native arm plus fixed-panel C05 would-pass observation."""
    with _qualified_private_study_runtime(stage,each=each,steps=steps,rate=rate,memory_cap=memory_cap,
                                          max_policy_rows=max_policy_rows,
                                          expected_policy_panel_sha256=expected_policy_panel_sha256) as token:
        runtime=require_private_study_runtime(token)
        step_witnesses=tuple(_execute_private_study_step(token) for _ in range(steps))
        fixed_policy=measure_private_fixed_policy(token)
        generation=fixed_policy.candidate_generation_sha256
        assessment=fixed_policy.target_assessment_sha256s[1]
        margins=fixed_policy.candidate_target_margins
        _target,_before,correct,total=fixed_policy.outcome_scores[0]
        terminal_optimizer=optimizer_snapshot_digest(runtime.transaction.optimizer,
                               runtime.student.retained_state.optimizer_step+runtime.transaction.update_steps)
        if terminal_optimizer!=step_witnesses[-1].output_optimizer_sha256 or runtime.transaction.update_steps!=steps:
            invalid("BAMF_STUDY_ACTUAL_UPDATE_REQUIRED")
    return StudyLearningArmWitness(runtime.qualified.cold,runtime.study_identity,stage.target,step_witnesses,
                                   generation,assessment,margins,correct,total,terminal_optimizer,
                                   runtime.final_allocated_bytes,fixed_policy)
