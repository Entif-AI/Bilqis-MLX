"""Candidate scope for a certified learner within one verified Factory release."""
from bilqis_mlx.factory.atlas_frontier_contracts import _fail


def _assessment_extension(grades, certified_capabilities):
    """Find one exact extension by membership, independent of release ordering."""
    certified = frozenset(certified_capabilities)
    if not certified or not any(
            frozenset(grade.cumulative_scope) == certified for grade in grades):
        return None
    matches = []
    for grade in grades:
        added = frozenset(grade.capabilities)
        if (added and added.isdisjoint(certified)
                and certified | added == frozenset(grade.cumulative_scope)):
            matches.append(grade)
    if len(matches) > 1:
        _fail("BAMF_GENERATED_GRADE_ASSESSMENT_EXTENSION_AMBIGUOUS")
    return matches[0] if matches else None


def verified_assessment_extension(release, certified_capabilities):
    """Return candidate evidence only. Activation requires a sealed proposal."""
    release.verify()
    grade = _assessment_extension(release.execution_plan.grades, certified_capabilities)
    if grade is None:
        return None
    return next(seal for seal in release.verification.assessments
                if seal.grade_id == grade.grade_id)
