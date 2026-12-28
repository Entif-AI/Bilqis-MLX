"""Inference-only Factory measurement backend for #1334 certification."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
import hashlib
from pathlib import Path

from bilqis_mlx.factory import assessment_scope_contract
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.learning.atlas_readout import ExecutionMode
from bilqis_mlx.runtime.atlas_model import forward_bamf
from bilqis_mlx.runtime.backbone_identity import issue_execution_generation_binding
from bilqis_mlx.runtime.factory_evaluation_batching import (
    PreparedFactoryEvaluation, batched_factory_outputs,
)
from bilqis_mlx.runtime.bamf_bundle import (
    BamfBundleCandidate,
    authenticate_bamf_execution_feature_context,
)
from bilqis_mlx.runtime.factory_evaluation_compiler import (
    compile_factory_evaluation_batch,
)
from bilqis_mlx.runtime.factory_task_authority import (
    factory_task_authority,
    factory_task_training_goal,
)
from bilqis_mlx.runtime.task_goal_readout import (
    task_goal_route_plan,
    task_goal_training_targets,
)

from .grade_certification_contracts import (
    CertificationObligationScore,
    GradeCertificationRequest,
)
from .grade_certification_common import _invalid
from .grade_certification_execution import CertificationMeasurement


def _seed(request: GradeCertificationRequest, purpose: str) -> int:
    raw = hashlib.sha256(
        f"{request.attempt_sha256}:{purpose}".encode()).digest()
    return int.from_bytes(raw[:8], "big") & ((1 << 63) - 1)


class GradeCertificationMeasurementBackend:
    """Measure one immutable accepted learner without optimizer mutation."""

    def __init__(
        self,
        run_dir: Path,
        request: GradeCertificationRequest,
        source_context,
        accepted_student: BamfBundleCandidate,
        artifact_path: str,
    ):
        self.run_dir = Path(run_dir)
        self.request = request
        self.source_context = source_context
        self.student = accepted_student
        self.artifact_path = artifact_path
        scope = assessment_scope_contract(
            source_context.release, request.assessment_capabilities)
        if (
            accepted_student.run_id != request.run_id
            or accepted_student.generation != request.accepted_generation
            or candidate_identity_digest(accepted_student.retained_state)
               != request.learner_checkpoint_sha256
            or accepted_student.retained_state.optimizer_step
               != request.optimizer_step
            or source_context.release.release_sha256
               != request.factory_release_sha256
            or scope.capabilities != request.assessment_capabilities
            or scope.rubric_sha256 != request.assessment_rubric_sha256
            or scope.source_sha256 != request.assessment_source_sha256
            or scope.generator_version != request.assessment_generator_version
            or scope.semantic_catalog_sha256 != request.semantic_catalog_sha256
        ):
            _invalid("BAMF_GRADE_CERTIFICATION_MEASUREMENT_AUTHORITY_DRIFT")
        source_context.release.verify()
        source_context.release.verify_semantic_catalog(source_context.graph)
        self.execution_binding = issue_execution_generation_binding(
            accepted_student.retained_state.optimizer.parameters,
            spec=accepted_student.topology,
            extents=accepted_student.extents,
        )
        self.feature_context = authenticate_bamf_execution_feature_context(
            accepted_student, artifact_path, self.run_dir)

    def _enrollment_seeds(self):
        from .grade_certification_enrollment import enrollment_seeds
        return enrollment_seeds(self.run_dir, self.request)

    def _draw(self, capabilities, purpose):
        from .grade_certification_enrollment import draw_enrollment
        from .grade_certification_execution_support import _attempt_path
        from .grade_certification_custody_common import _root
        directory = _root(self.run_dir) / "enrollments" / self.request.attempt_sha256
        # Preserve the draw protocol of an already-started historical sweep.
        if directory.exists() or not _attempt_path(self.run_dir, self.request).exists():
            return draw_enrollment(
                self.run_dir, self.request, self.source_context,
                capabilities, self._enrollment_seeds())
        return self._legacy_draw(capabilities, purpose)

    def _legacy_draw(self, capabilities, purpose):
        from bilqis_mlx.runtime.assessment import (
            _draw_executable_scope_cohort,
            _persist_executable_cohort,
        )
        cohort, contract = _draw_executable_scope_cohort(
            self.source_context.source_root,
            self.source_context.graph,
            self.source_context.release,
            self.source_context.source_registry,
            capabilities=tuple(capabilities),
            seed=_seed(self.request, purpose),
        )
        _persist_executable_cohort(
            self.run_dir,
            {"manifest_sha256": self.request.accepted_manifest_sha256},
            contract,
            cohort,
        )
        return cohort

    def _prepare(self, row, cohort_seed: int) -> PreparedFactoryEvaluation:
        capability = row["capability"]
        source_each = self.source_context.execution_for(
            capability).exam_item_count
        compiled = compile_factory_evaluation_batch(
            self.source_context,
            self.student,
            self.artifact_path,
            row,
            source_seed=cohort_seed,
            source_each=source_each,
            _authenticated=self.feature_context,
            _release_prevalidated=True,
        )
        authority = factory_task_authority(
            self.source_context,
            compiled,
            generation_binding=self.execution_binding.generation_digest,
        )
        plan = task_goal_route_plan(
            authority.goal,
            compiled,
            self.feature_context.snapshot,
            self.execution_binding.generation_digest, binding=authority.binding,
        )
        return PreparedFactoryEvaluation(
            replace(compiled, task_authority=authority), plan, authority)

    def _correct_rows(self, rows, seed):
        prepared = tuple(self._prepare(
            row, seed[row["capability"]] if isinstance(seed, dict) else seed) for row in rows)
        parameters = self.student.retained_state.optimizer.parameters
        outputs = batched_factory_outputs(
            parameters, prepared, execution_binding=self.execution_binding)
        results = []
        for item, output in zip(prepared, outputs, strict=True):
            if output is None:
                output = forward_bamf(
                    parameters, item.batch, item.plan, ExecutionMode.INFERENCE,
                    None, execution_binding=self.execution_binding)
            results.append(self._score(item, output))
        return tuple(results)

    def _score(self, item, output):
        compiled, authority = item.batch, item.authority
        resolved = factory_task_training_goal(
            self.source_context, compiled, authority)
        targets, _mask = task_goal_training_targets(
            authority.goal, resolved)
        expected = {item.decision_id: item.value for item in targets}
        actual = {
            item.decision_id: item.value for item in output.committed
            if item.decision_id in expected
        }
        return actual == expected

    def _measure(self, capabilities, purpose, owner_by_capability):
        cohort = self._draw(capabilities, purpose)
        correct = Counter()
        total = Counter()
        seeds = getattr(cohort, "seeds", None)
        results = self._correct_rows(cohort.rows, seeds if seeds is not None else cohort.seed)
        for row, passed in zip(cohort.rows, results, strict=True):
            capability = row["capability"]
            total[capability] += 1
            if passed:
                correct[capability] += 1
        scores = tuple(
            CertificationObligationScore(
                owner_by_capability[capability],
                capability,
                correct[capability],
                total[capability],
            )
            for capability in capabilities
        )
        return CertificationMeasurement(cohort.digest, scores)

    def trigger(self) -> CertificationMeasurement:
        owners = {
            capability: (
                "ACTIVE"
                if capability in self.request.active_obligations
                else "PROTECTED")
            for capability in self.request.assessment_capabilities
        }
        return self._measure(
            self.request.assessment_capabilities,
            "TRIGGER",
            owners,
        )

    def obligation(self, capability: str) -> CertificationMeasurement:
        if capability not in self.request.active_obligations:
            _invalid("BAMF_GRADE_CERTIFICATION_ACTIVE_OBLIGATION_REQUIRED")
        return self._measure(
            (capability,),
            f"OBLIGATION:{capability}",
            {capability: "ACTIVE"},
        )


__all__ = ("GradeCertificationMeasurementBackend",)
