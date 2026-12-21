"""Bind foundation assessments to the same source draws used in instruction."""
from dataclasses import dataclass

from bilqis_mlx.semantics.domains import contract_digest
from .grade_certification_common import _invalid
from .grade_certification_custody_common import _immutable, _root


@dataclass(frozen=True)
class EnrollmentCohort:
    digest: str
    rows: tuple
    seeds: dict[str, int]


def enrollment_seeds(run_dir, request):
    from bilqis_mlx.runtime.active_generated_grade import read_active_generated_grade
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_seed

    active = read_active_generated_grade(run_dir, repair=False)
    reason = "BAMF_GRADE_CERTIFICATION_ENROLLMENT_DRIFT"
    if (active.run_id != request.run_id
            or active.activation_sha256 != request.active_grade_activation_sha256
            or active.definition.definition_sha256 != request.active_grade_definition_sha256
            or set(active.member_capability_ids) != set(request.active_obligations)):
        _invalid(reason)
    # Each expansion opens a new classroom for every cumulative capability.
    return {cap: enrollment_seed(active.activation_sha256, cap)
            for cap in request.assessment_capabilities}


def draw_enrollment(run_dir, request, context, capabilities, seeds):
    from bilqis_mlx.runtime.assessment import (
        _draw_executable_scope_cohort, _persist_executable_cohort,
    )
    root = _root(run_dir) / "enrollments"
    directory = root / request.attempt_sha256
    if root.is_symlink() or directory.is_symlink():
        _invalid("BAMF_GRADE_CERTIFICATION_CUSTODY_UNSAFE")
    rows, components = [], []
    for cap in capabilities:
        cohort, contract = _draw_executable_scope_cohort(
            context.source_root, context.graph, context.release, context.source_registry,
            capabilities=(cap,), seed=seeds[cap])
        if (cohort.seed != seeds[cap]
                or len(cohort.rows) != context.execution_for(cap).exam_item_count
                or any(row["capability"] != cap for row in cohort.rows)):
            _invalid("BAMF_GRADE_CERTIFICATION_ENROLLMENT_DRIFT")
        _persist_executable_cohort(
            directory, {"manifest_sha256": request.accepted_manifest_sha256},
            contract, cohort)
        components.append([cap, cohort.seed, cohort.digest])
        rows.extend(cohort.rows)
    record = {"schema": "bilqis.bamf.enrollment-assessment/v1",
              "request_sha256": request.request_sha256, "components": components}
    digest = contract_digest(record)
    _immutable(directory / f"{digest}.json", record,
               "BAMF_GRADE_CERTIFICATION_ENROLLMENT_DRIFT")
    return EnrollmentCohort(digest, tuple(rows), seeds)
