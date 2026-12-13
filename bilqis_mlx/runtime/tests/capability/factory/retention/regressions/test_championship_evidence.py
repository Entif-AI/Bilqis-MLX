"""Championship evidence stays separate from ordinary local C05 retention evidence."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from bilqis_mlx.runtime.capability_retention import EvidenceStage
from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import _cases, _solver
import bilqis_mlx.runtime.retention.championship_evidence as championship_evidence


class ChampionshipEvidenceTests(unittest.TestCase):
    def test_measurement_is_complete_for_target_without_peer_school_scope(self):
        cases, contexts = _cases("future:first", "future", 2, "first")
        solver = _solver(contexts, {case.case_id for case in cases})
        instruments = tuple(NS(case=case) for case in cases)
        contract = NS(
            rubric_sha256="1" * 64, source_sha256="2" * 64,
            factory_release_sha256="3" * 64,
            semantic_catalog_sha256="4" * 64)
        source_context = NS(
            execution_for=lambda capability: NS(grade_id="future")
            if capability == "future:first" else None)
        observed = []

        with patch.object(
                championship_evidence, "capability_championship_instruments",
                return_value=(instruments, contract)), patch.object(
                championship_evidence, "championship_solver",
                return_value=(solver, "4" * 64)):
            cohort, assessment = championship_evidence.capability_championship_evidence(
                source_context, object(), "artifact", object(), "future:first",
                ((), ()), EvidenceStage.FOUNDATION_ACQUISITION,
                observer=observed.append)

        self.assertEqual(cohort.capability_groups, (("future:first", "future"),))
        self.assertEqual({case.capability_id for case in cohort.cases}, {"future:first"})
        self.assertEqual(assessment.score("future:first"), (2, 2))
        profile = {}
        for event in observed:
            profile.update(event)
        for field in (
                "championship_prepare_wall_seconds",
                "championship_solver_wall_seconds",
                "championship_candidate_wall_seconds"):
            self.assertIsInstance(profile[field], float)
            self.assertGreaterEqual(profile[field], 0.0)


if __name__ == "__main__":
    unittest.main()


def test_championship_authentication_is_local_to_candidate_artifact_and_decision():
    from pathlib import Path
    from bilqis_mlx.runtime.bamf_bundle import feature_authority as authority

    candidate = object.__new__(authority.BamfBundleCandidate)
    incumbent = object.__new__(authority.BamfBundleCandidate)
    for bundle in (candidate, incumbent):
        object.__setattr__(bundle, 'extents', NS(factor_map_digest='a'))
        object.__setattr__(bundle, 'provenance', NS(release_digest='b'))
        object.__setattr__(bundle, 'compiler_features', {'schema': 'a'})
    read = authority.authenticate_bamf_execution_feature_context
    root = Path('/run')
    with patch.object(authority, 'authenticate_bamf_candidate_feature_context',
                      side_effect=lambda *_: object()) as authenticate:
        with authority.candidate_feature_scope():
            first = read(candidate, 'atlas', root)
            assert read(candidate, 'atlas', root) is first
            assert read(incumbent, 'atlas', root) is not first
            assert read(candidate, 'other', root) is not first
            assert read(candidate, 'atlas', Path('/other')) is not first
            candidate.compiler_features['schema'] = 'b'
            assert read(candidate, 'atlas', root) is not first
        assert read(candidate, 'atlas', root) is not first
        assert authenticate.call_count == 6


def test_championship_solver_binds_restorable_weights_even_in_learning_first_mode():
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode

    parameters = object()
    candidate = NS(topology=object(), extents=object(),
                   retained_state=NS(optimizer=NS(parameters=parameters)))
    binding = object()
    with evidence_mode(strict=False), patch(
            'bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding',
            return_value=binding) as issue, patch.object(
            championship_evidence, 'factory_complete_solver') as solver:
        championship_evidence.championship_solver('context', candidate, 'path', ('case',))
    issue.assert_called_once_with(parameters, spec=candidate.topology, extents=candidate.extents)
    solver.assert_called_once_with('context', candidate, 'path', ('case',),
                                   execution_binding=binding)
