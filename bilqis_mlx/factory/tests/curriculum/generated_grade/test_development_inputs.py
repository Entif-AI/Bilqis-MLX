"""Production developmental coverage metrics stay distinct and authority-derived."""
import unittest

from bilqis_mlx.factory.generated_grade.development_inputs import (
    _minimal_contrast_value,
    _reusable_constituent_values,
)


class GeneratedGradeDevelopmentInputTests(unittest.TestCase):
    def test_reusable_constituent_value_counts_transitive_compiled_dependents(self):
        graph = {
            "root": set(),
            "middle": {"root"},
            "leaf": {"middle"},
            "peer": set(),
        }

        self.assertEqual(_reusable_constituent_values(graph),
                         {"root": 2, "middle": 1, "leaf": 0, "peer": 0})

    def test_shared_paths_and_cycles_count_each_other_dependent_once(self):
        graph = {"a": {"b"}, "b": {"a"}, "c": {"a", "b"}, "d": {"c", "external"}}
        self.assertEqual(_reusable_constituent_values(graph),
                         {"a": 3, "b": 3, "c": 1, "d": 0})

    def test_minimal_contrast_value_counts_mastered_family_overlap(self):
        families = {
            "mastered-a": {"identity", "relation"},
            "mastered-b": {"quantity"},
            "candidate": {"identity", "quantity", "new-factor"},
        }

        self.assertEqual(
            _minimal_contrast_value(
                "candidate", families, {"mastered-a", "mastered-b"}),
            2,
        )
        self.assertEqual(
            _minimal_contrast_value("candidate", families, set()),
            0,
        )


if __name__ == "__main__":
    unittest.main()
