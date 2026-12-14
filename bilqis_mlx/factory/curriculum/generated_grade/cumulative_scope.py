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


def _bound_members(release, seal, certified):
    from .definition import GeneratedGradeMember
    members = []
    for key in seal.cumulative_scope:
        spec = release.curriculum.capability_map[key]
        binding = release.source_bindings.by_capability[key]
        roots = set(spec.taught_roots)
        if not roots or not set(spec.examined_roots) <= roots or not binding.source_anchor:
            _fail("BAMF_GENERATED_GRADE_ASSESSMENT_ROOT_DRIFT")
        for root in sorted(roots):
            members.append(GeneratedGradeMember(
                root, key, binding.source_anchor, (),
                "SELECTED_BRIDGE" if key in certified else "SELECTED_TARGET",
                ("VERIFIED_CUMULATIVE_ASSESSMENT",)))
    return tuple(members)


def synthesize_assessment_extension(release, request, receipt, predecessor):
    """Compile source-bound pairs from a certified scope within the same release."""
    from dataclasses import replace
    import hashlib
    from bilqis_mlx.factory.atlas_frontier_contracts import _bytes
    from .definition import GeneratedGradeDefinition, GENERATED_GRADE_DEFINITION_V3
    from .proposal_contracts import GeneratedGradeProposal, GENERATED_GRADE_PROPOSAL_V2

    request.verify()
    receipt.verify()
    predecessor.verify()
    certified = {item.obligation_key for item in receipt.scores}
    if (receipt.request_sha256 != request.request_sha256
            or receipt.attempt_sha256 != request.attempt_sha256
            or receipt.predecessor_activation_sha256 != predecessor.activation_sha256
            or request.active_grade_activation_sha256 != predecessor.activation_sha256
            or receipt.predecessor_definition_sha256 != predecessor.definition.definition_sha256
            or request.active_grade_definition_sha256 != predecessor.definition.definition_sha256
            or request.factory_release_sha256 != release.release_sha256
            or request.semantic_catalog_sha256 != release.semantic_catalog_sha256
            or certified != set(request.assessment_capabilities)):
        _fail("BAMF_GENERATED_GRADE_ASSESSMENT_CERTIFICATION_DRIFT")
    seal = verified_assessment_extension(release, certified)
    if seal is None:
        return None
    members = _bound_members(release, seal, certified)
    evidence = hashlib.sha256(_bytes((
        request.request_sha256, receipt.receipt_sha256, seal.seal_sha256, members,
    ))).hexdigest()
    # The existing atlas is unchanged. The assessment seal supplies the new
    # membership evidence independently of any A09 delta decision.
    draft = GeneratedGradeProposal(
        snapshot_sha256=predecessor.a09_snapshot_sha256,
        closure_sha256=predecessor.a09_closure_sha256,
        current_release_sha256=release.release_sha256,
        learner_foot_sha256=request.request_sha256,
        learner_evidence_epoch=request.learner_evidence_epoch,
        policy_epoch=request.policy_epoch, policy_sha256=request.policy_sha256,
        input_sha256=evidence, a09_progress_sha256=None,
        a09_status="VERIFIED_CUMULATIVE_ASSESSMENT",
        a09_handoff_sha256=None, a09_proposal_sha256=None,
        member_semantic_ids=tuple(dict.fromkeys(m.semantic_id for m in members)),
        decisions=(), source_holds=(), proposal_sha256="0" * 64,
        predecessor_certification_sha256=receipt.receipt_sha256,
        schema=GENERATED_GRADE_PROPOSAL_V2)
    proposal = replace(draft, proposal_sha256=draft.expected_digest())
    proposal.verify()
    definition = GeneratedGradeDefinition(
        release.release_sha256, (release.release_sha256,),
        hashlib.sha256(_bytes(release.verification)).hexdigest(),
        proposal.proposal_sha256, proposal.learner_foot_sha256,
        proposal.learner_evidence_epoch, proposal.policy_epoch, proposal.policy_sha256,
        members, "0" * 64, receipt.receipt_sha256, GENERATED_GRADE_DEFINITION_V3)
    definition = replace(definition, definition_sha256=definition.expected_digest())
    definition.verify()
    return proposal, definition
