"""Process-local, one-step observation joined to exact source and ordinary HOW."""
from __future__ import annotations

from dataclasses import dataclass
import math

from bilqis_mlx.runtime.learning_supervision_diagnostics import _native_role
from bilqis_mlx.runtime.source_execution import source_content_digest

from . import PROFILE
from .refusal import RefusalReason, Unavailable

SCHEMA = PROFILE.schema
MAX_CASES = PROFILE.case_count
MAX_ROWS = 32


@dataclass(frozen=True)
class Reference:
    identity: str
    family: str
    episode: str
    content: str
    gold: str
    margin: float


class Attribution:
    """Only ephemeral native input references and bounded scalar output."""

    def __init__(self, preflight, parent_margins, evaluation_routes, *, target=PROFILE.capability_id,
                 row_direction_requested=False):
        self.target = target
        cohort = preflight.assessment.cohort
        self.generation = preflight.assessment.generation_digest
        self.cohort = cohort.expected_case_digest
        self.rubric = cohort.rubric_sha256
        self.manifest = preflight.visit.accepted_manifest_sha256
        self.visit = preflight.visit.visit_id
        self.student = preflight.visit.student_sha256
        self.binding = preflight.binding
        self.references = tuple(Reference(case.case_id, case.source_family_id, case.episode_id,
                                          source_content_digest((row,)), row["gold"], float(margin))
                                for case, row, margin in zip(cohort.cases, preflight.rows, parent_margins, strict=True))
        if (len(self.references) != MAX_CASES or len({r.identity for r in self.references}) != MAX_CASES
                or any(case.case_id != row["id"] or case.capability_id != self.target
                       or row["capability"] != self.target or row["gold"] not in ("TRUE", "FALSE")
                       or type(case.gold.value) is not bool or case.gold.value != (row["gold"] == "TRUE")
                       or not math.isfinite(ref.margin)
                       for case, row, ref in zip(cohort.cases, preflight.rows, self.references, strict=True))):
            raise Unavailable(RefusalReason.REFERENCE_PANEL_UNAVAILABLE)
        self.case_ids = tuple(ref.identity for ref in self.references)
        self.plan = self.metadata = self.parameters = None
        self.routes = tuple(evaluation_routes)
        coordinates = tuple(row for route in self.routes for row in route.rows)
        expected = tuple((ref.identity, ref.family, ref.episode, ref.content, ref.gold) for ref in self.references)
        if (len(coordinates) != len(expected) or set(coordinates) != set(expected)
                or any(route.cohort != self.cohort or route.generation != self.generation for route in self.routes)
                or any(route.parameters is not self.routes[0].parameters for route in self.routes)):
            raise Unavailable(RefusalReason.PARENT_EVALUATION_GEOMETRY_UNAVAILABLE)
        self.parameters = self.routes[0].parameters
        self.evaluation_activation_bytes = sum(item.activation_bytes for item in self.routes)
        self.evaluation_groups = [list(row[0] for row in item.rows) for item in self.routes]
        self.result = None
        self.reason = RefusalReason.LOCAL_STEP_UNAVAILABLE.value
        self.computed = False
        self.completed = False
        self.row_capture = None
        if row_direction_requested:
            from .row_capture import RowDirectionCapture
            self.row_capture = RowDirectionCapture()

    def begin(self, training_batch, plan, *, enabled, previous_steps):
        if previous_steps != 0:
            return
        if self.computed:
            # The retry owner did not finish the preceding dispatch. Never
            # reuse observed scalars from it or run a second attribution.
            self.result = None
            self.completed = False
            self.reason = RefusalReason.FIRST_STEP_RETRIED.value
            return
        self.plan = self.metadata = None
        if not enabled or training_batch.delivery_capability != self.target or plan is None:
            self.reason = RefusalReason.ORDINARY_LOCAL_BATCH_REQUIRED.value
            return
        metadata = tuple(row.provenance for row in training_batch.rows)
        if (not MAX_CASES <= len(metadata) <= MAX_ROWS
                or tuple(row.row_id for row in metadata) != plan.logical_row_ids
                or tuple(index for group in plan.groups for index in group) != tuple(range(len(metadata)))
                or training_batch.generation_binding != plan.generation_binding):
            self.reason = RefusalReason.EXACT_LOGICAL_BATCH_REQUIRED.value
            return
        from bilqis_mlx.runtime.atlas_training_contracts import BamfLearningRowMetadata
        if any(type(meta) is not BamfLearningRowMetadata for meta in metadata):
            self.reason = RefusalReason.ROW_METADATA_REQUIRED.value
            return
        for ref in self.references:
            meta = next((meta for meta in metadata if meta.row_id == ref.identity), None)
            if (meta is None or meta.capability_id != self.target or meta.source_family_id != ref.family
                    or meta.episode_id != ref.episode or meta.source_row_content_sha256 != ref.content
                    or _native_role(meta, self.target) != "direct_target"):
                self.reason = RefusalReason.TAUGHT_REFERENCE_ROW_DRIFT.value
                return
        self.plan, self.metadata = plan, metadata

    def _require_step(self, before, supervision):
        if self.plan is None or self.parameters is not before.parameters:
            raise Unavailable(RefusalReason.PARENT_IDENTITY_DRIFT)
        from bilqis_mlx.runtime.candidate.step_authority import require_learning_first_step_authority
        from bilqis_mlx.errors import BilqisError
        try:
            authority = require_learning_first_step_authority(self.plan.generation_binding, parameters=before.parameters)
        except BilqisError as error:
            raise Unavailable(RefusalReason.FIRST_STEP_AUTHORITY_UNAVAILABLE) from error
        run_id, generation, optimizer_step, manifest, accepted_binding, release, *_ = self.binding
        # Evaluation generation and ordinary training execution token are
        # deliberately different domains. The native owner binds them here.
        if (authority.speculative or authority.candidate_step != 0 or authority.optimizer is not before
                or (authority.accepted_run_id, authority.accepted_generation, authority.optimizer_step,
                    authority.accepted_manifest_sha256, authority.accepted_generation_binding,
                    authority.release_sha256) != (run_id, generation, optimizer_step, manifest, accepted_binding, release)
                or authority.accepted_manifest_sha256 != self.manifest
                or authority.accepted_candidate_identity_sha256 != self.student):
            raise Unavailable(RefusalReason.FIRST_STEP_AUTHORITY_DRIFT)
        if supervision is None or supervision[0] != self.target:
            raise Unavailable(RefusalReason.SUPERVISION_UNAVAILABLE)
        rows = supervision[1]
        if tuple(row[0] for row in rows) != self.plan.logical_row_ids:
            raise Unavailable(RefusalReason.SUPERVISION_ROW_DRIFT)
        by_id = {row[0]: row for row in rows}
        for ref in self.references:
            _, _, capability, family, episode, content, role, gold, status, multiplier = by_id[ref.identity]
            if ((capability, family, episode, content, role, gold, status) != (self.target, ref.family, ref.episode, ref.content, "direct_target", ref.gold, "positive")
                    or not math.isfinite(multiplier) or multiplier <= 0):
                raise Unavailable(RefusalReason.REFERENCE_SUPERVISION_DRIFT)
        return authority

    def observe_optimizer(self, before, after, gradients, masks, hp, decay, authority, supervision):
        """Consume one actual optimizer step without obtaining new source or numerical authority."""
        if self.computed:
            return
        self.computed = True
        try:
            if self.plan is None:
                return
            try:
                step = self._require_step(before, supervision)
            except Unavailable as error:
                self.reason = error.reason.value
                return
            from .numerics import project_margins, ProjectionPartition
            index = {ref.identity: ordinal for ordinal, ref in enumerate(self.references)}
            partitions = tuple(ProjectionPartition(tuple(index[identity] for identity, *_rest in route.rows),
                                                   route.function) for route in self.routes)
            expected = tuple(ref.margin * (1.0 if ref.gold == "TRUE" else -1.0) for ref in self.references)
            try:
                observed = project_margins(None, expected, self.plan, before, after,
                                           gradients, masks, hp, decay, authority,
                                           evaluation_activation_bytes=self.evaluation_activation_bytes,
                                           partitions=partitions, row_capture=self.row_capture,
                                           supervision=supervision, case_ids=self.case_ids)
            except Unavailable as error:
                self.reason = error.reason.value
                return
            rows = observed.pop("rows")
            self.result = {**observed, "learning_rate": float(hp.learning_rate),
                           "betas": list(hp.betas), "eps": float(hp.eps), "weight_decay": float(hp.weight_decay),
                           "plan_sha256": self.plan.digest, "training_execution_token": step.token,
                           "source_rows_sha256": self.plan.source_digest,
                           "parent_optimizer_step": step.optimizer_step,
                           "evaluation_groups": self.evaluation_groups,
                           "rows": [{"case_id": ref.identity, "gold": ref.gold, **values}
                                    for ref, values in zip(self.references, rows, strict=True)]}
        finally:
            self.routes, self.parameters, self.metadata = (), None, None
            self.row_capture = None

    def complete(self, *, previous_steps, completed_steps, rate):
        if previous_steps == 0 and completed_steps == 1:
            self.completed = True
            if self.result is not None and self.result["learning_rate"] != rate:
                self.result = None
                self.reason = RefusalReason.EFFECTIVE_RATE_DRIFT.value
        elif self.result is not None and not self.completed:
            self.result = None
            self.reason = RefusalReason.STEP_IDENTITY_DRIFT.value

    def finish(self, how, pair, supervision):
        panel = how.get("target_panel") or {}
        visit = how.get("teacher_visit") or {}
        header = {"schema": SCHEMA, "step": 1, "capability": self.target,
                  "parent_execution_generation": self.generation, "cohort_sha256": self.cohort,
                  "assessment_rubric_sha256": self.rubric, "case_ids": list(self.case_ids),
                  "margin_semantics": "gold_signed_true_minus_false_logit_first_order_native_c05_inference"}
        if (not self.completed or visit.get("visit_id") != self.visit
                or visit.get("accepted_manifest_sha256") != self.manifest
                or visit.get("capability_id") != self.target
                or visit.get("student_sha256") != self.student
                or panel.get("kind") != "reference" or panel.get("reason") != "reference"
                or panel.get("requested") is not True or panel.get("capability") != self.target
                or tuple(panel.get("case_ids") or ()) != self.case_ids
                or panel.get("cohort_sha256") != self.cohort or pair is None
                or pair.get("parent_execution_generation") != self.generation
                or pair.get("assessment_rubric_sha256") != self.rubric
                or tuple(pair.get("case_ids") or ()) != self.case_ids
                or [(row["case_id"], row["gold"], row["parent_margin"]) for row in pair["cases"]]
                   != [(ref.identity, ref.gold == "TRUE", ref.margin) for ref in self.references]):
            return {**header, "status": "unavailable", "reason": RefusalReason.COMPLETED_REFERENCE_SCOPE_UNVERIFIED.value}
        first = next((item for item in supervision["steps"] if item["step"] == 1), None)
        if (not first or first.get("status") != "observed"
                or {(identity, gold, status) for identity, gold, status, _multiplier, _weight in first["reference_rows"]}
                != {(ref.identity, ref.gold, "positive") for ref in self.references}):
            return {**header, "status": "unavailable", "reason": RefusalReason.COMPLETED_SUPERVISION_UNVERIFIED.value}
        if self.result is None:
            return {**header, "status": "unavailable", "reason": self.reason}
        return {**header, "status": "observed", "row_manifest_sha256": first["row_manifest_sha256"],
                **self.result}
