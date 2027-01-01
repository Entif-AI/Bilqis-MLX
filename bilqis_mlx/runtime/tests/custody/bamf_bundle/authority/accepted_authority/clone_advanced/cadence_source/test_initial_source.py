"""Independent actual native genesis root, confined to the private clone group."""
from unittest import TestCase

from bilqis_mlx.factory.schedule import schedule_program_from_executable_release
from bilqis_mlx.learning._atlas_candidate.identity_binding import candidate_identity_for_canonical_consumer
from bilqis_mlx.runtime.accepted_priority_visit import accepted_priority_school
from bilqis_mlx.runtime.active_generated_grade import read_active_generated_grade
from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
from bilqis_mlx.runtime.bamf_operator.session import _execution_context
from bilqis_mlx.runtime.foundation_teacher_owner import select_foundation_priority_visit
from bilqis_mlx.runtime.tests.operator.pre_neural.pre_neural_journey_support import (
    PreNeuralJourneySupport, journey_source, portable_atlas_snapshot, wide_shape_patch,
)
from .support import assert_initial_cadence_source


class InitialCadenceSourceTests(PreNeuralJourneySupport, TestCase):
    def test_native_original_bootstrap_cadence_source_no_numerics_or_recovery(self):
        self.current, self.parent_graph = self.historical_release_for_case()
        snapshot = portable_atlas_snapshot()
        schema, features, selection = journey_source(snapshot)
        with wide_shape_patch(len(snapshot.abi_entries)):
            pointer = self.publish_matching_genesis(snapshot, schema, features)
            before = load_accepted_generation(self.run)
            with self.journey_mounts(snapshot, schema, features, selection,
                                     patch_active_generated_grade=False):
                parent, context, atlas_path, _feature_path = _execution_context(self.run)
                program = schedule_program_from_executable_release(context.release)
                school = accepted_priority_school(parent, program)
                selected = select_foundation_priority_visit(self.run, context, atlas_path,
                                                            program=program, school=school)
                active = read_active_generated_grade(self.run)
            after = load_accepted_generation(self.run)
            self.assertEqual(pointer["generation"], 0)
            self.assertEqual(selected.status, "TEACHER_SELECTED")
            self.assertEqual(active.transition_kind, "BOOTSTRAP")
            self.assertEqual((before.retained_state.optimizer_step, after.retained_state.optimizer_step), (0, 0))
            self.assertEqual(before.generation, after.generation)
            assert_initial_cadence_source(self, active, context.release,
                                          candidate_identity_for_canonical_consumer(before.retained_state))
