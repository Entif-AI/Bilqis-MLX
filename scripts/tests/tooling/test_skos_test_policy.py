import json
from pathlib import Path
import tempfile
import unittest

from scripts import skos_test_policy


class SkosTestPolicyTests(unittest.TestCase):
    def _root(self, temporary):
        root = Path(temporary)
        (root / "lib/ithkuil/src/skos").mkdir(parents=True)
        (root / "lib/ithkuil/_data").mkdir(parents=True)
        (root / "lib/ithkuil/tests/fixtures").mkdir(parents=True)
        (root / "scripts").mkdir(exist_ok=True)
        (root / "skills/ithkuil-ingestion").mkdir(parents=True)
        (root / "docs/evidence/development").mkdir(parents=True)
        (root / ".github/workflows").mkdir(parents=True)

        (root / "lib/ithkuil/src/__init__.py").write_text("")
        (root / "lib/ithkuil/src/skos/__init__.py").write_text("")
        (root / "lib/ithkuil/src/skos/shared.py").write_text("VALUE = 1\n")
        (root / "lib/ithkuil/src/skos/notation.py").write_text(
            "from .shared import VALUE\nNOTATION = VALUE\n")
        (root / "lib/ithkuil/tests/test_skos_notation.py").write_text(
            "from lib.ithkuil.src.skos.notation import NOTATION\n"
            "FIXTURE = 'fixtures/notation.json'\n")
        for name in ("canonical", "identity", "shapes", "alpha", "beta", "gamma"):
            (root / f"lib/ithkuil/tests/test_skos_{name}.py").write_text(
                f"VALUE = '{name}'\n")
        (root / "lib/ithkuil/tests/helpers.py").write_text("from lib.ithkuil.src.skos.shared import VALUE\n")
        (root / "lib/ithkuil/tests/test_skos_alpha.py").write_text(
            "from lib.ithkuil.tests.helpers import VALUE\n")
        (root / "lib/ithkuil/tests/fixtures/notation.json").write_text('{"ok": true}\n')
        (root / "lib/ithkuil/_data/source.csv").write_text("id,value\n1,x\n")
        (root / "scripts/run_tests.py").write_text("RUNNER = 1\n")
        (root / "scripts/skos_test_policy.py").write_text("POLICY = 1\n")
        (root / ".github/workflows/quality.yml").write_text("name: test\n")
        return root

    def _write_current_receipt(self, root):
        digest, files, total_bytes = skos_test_policy.bundle_fingerprint(root)
        receipt = root / skos_test_policy.RECEIPT_PATH
        receipt.write_text(json.dumps({
            "schema": skos_test_policy.RECEIPT_SCHEMA,
            "sha256": digest,
            "file_count": files,
            "byte_count": total_bytes,
        }))
        return digest

    def test_receipt_checks_digest_file_count_and_byte_count(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            digest = self._write_current_receipt(root)
            status = skos_test_policy.bundle_status(root)
            self.assertTrue(status.verified)
            self.assertEqual(status.sha256, digest)

            receipt = json.loads((root / skos_test_policy.RECEIPT_PATH).read_text())
            receipt["file_count"] += 1
            (root / skos_test_policy.RECEIPT_PATH).write_text(json.dumps(receipt))
            status = skos_test_policy.bundle_status(root)
            self.assertFalse(status.verified)
            self.assertEqual(status.reason, "BUNDLE_FILE_COUNT_CHANGED")

            self._write_current_receipt(root)
            receipt = json.loads((root / skos_test_policy.RECEIPT_PATH).read_text())
            receipt["byte_count"] += 1
            (root / skos_test_policy.RECEIPT_PATH).write_text(json.dumps(receipt))
            status = skos_test_policy.bundle_status(root)
            self.assertFalse(status.verified)
            self.assertEqual(status.reason, "BUNDLE_BYTE_COUNT_CHANGED")

    def test_unrelated_change_skips_even_if_receipt_is_stale(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            (root / skos_test_policy.RECEIPT_PATH).write_text(json.dumps({
                "schema": skos_test_policy.RECEIPT_SCHEMA,
                "sha256": "stale",
                "file_count": 0,
                "byte_count": 0,
            }))
            plan = skos_test_policy.plan_for_changes(
                root, ("bilqis_mlx/runtime/foo.py",))
            self.assertEqual(plan.action, "SKIP")
            self.assertEqual(plan.reason, "NO_SEMANTIC_PROFILE_CHANGES")

    def test_omnibus_ci_and_package_changes_do_not_force_semantic_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            plan = skos_test_policy.classify_changes(
                root, ("package.json", ".github/workflows/quality.yml"))
            self.assertEqual(plan.action, "SKIP")
            self.assertEqual(plan.reason, "NO_SEMANTIC_PROFILE_CHANGES")

    def test_semantic_change_requires_current_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            (root / skos_test_policy.RECEIPT_PATH).write_text(json.dumps({
                "schema": skos_test_policy.RECEIPT_SCHEMA,
                "sha256": "stale",
                "file_count": 0,
                "byte_count": 0,
            }))
            plan = skos_test_policy.plan_for_changes(
                root, ("lib/ithkuil/src/skos/notation.py",))
            self.assertEqual(plan.action, "ERROR")
            self.assertIn("SEMANTIC_RECEIPT_NOT_CURRENT", plan.reason)

    def test_direct_and_transitive_source_changes_select_owners_plus_canaries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            self._write_current_receipt(root)
            direct = skos_test_policy.classify_changes(
                root, ("lib/ithkuil/src/skos/notation.py",))
            transitive = skos_test_policy.classify_changes(
                root, ("lib/ithkuil/src/skos/shared.py",))
            for plan in (direct, transitive):
                self.assertEqual(plan.action, "DIFF")
                self.assertIn("lib/ithkuil/tests/test_skos_notation.py", plan.tests)
                for canary in skos_test_policy.CANARY_TESTS:
                    self.assertIn(canary, plan.tests)
            self.assertIn("lib/ithkuil/tests/test_skos_alpha.py", transitive.tests)

    def test_fixture_and_test_support_changes_select_consumers(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            fixture = skos_test_policy.classify_changes(
                root, ("lib/ithkuil/tests/fixtures/notation.json",))
            helper = skos_test_policy.classify_changes(
                root, ("lib/ithkuil/tests/helpers.py",))
            self.assertEqual(fixture.action, "DIFF")
            self.assertIn("lib/ithkuil/tests/test_skos_notation.py", fixture.tests)
            self.assertEqual(helper.action, "DIFF")
            self.assertIn("lib/ithkuil/tests/test_skos_alpha.py", helper.tests)

    def test_cross_cutting_harness_corpus_unknown_and_receipt_only_changes_are_full(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            (root / "lib/ithkuil/src/skos/new_surface.py").write_text("")
            cases = {
                "lib/ithkuil/_data/source.csv": "CANONICAL_CORPUS_CHANGED",
                "lib/ithkuil/src/skos/canonical.py": "CROSS_CUTTING_MODULE_CHANGED:canonical",
                ".github/workflows/semantic-profile-full.yml": "TEST_POLICY_CHANGED",
                str(skos_test_policy.RECEIPT_PATH): "RECEIPT_ONLY_CHANGED",
                "lib/ithkuil/src/skos/new_surface.py": "UNKNOWN_SKOS_OWNER:lib/ithkuil/src/skos/new_surface.py",
            }
            for path, reason in cases.items():
                with self.subTest(path=path):
                    plan = skos_test_policy.classify_changes(root, (path,))
                    self.assertEqual(plan.action, "FULL")
                    self.assertEqual(plan.reason, reason)

    def test_current_receipt_allows_bounded_semantic_diff(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            self._write_current_receipt(root)
            plan = skos_test_policy.plan_for_changes(
                root, ("lib/ithkuil/src/skos/notation.py",))
            self.assertEqual(plan.action, "DIFF")
            self.assertIn("lib/ithkuil/tests/test_skos_notation.py", plan.tests)

    def test_policy_code_change_uses_focused_policy_tests_not_semantic_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            self._write_current_receipt(root)
            plan = skos_test_policy.plan_for_changes(
                root, ("scripts/skos_policy/impact.py",))
            self.assertEqual(plan.action, "SKIP")
            self.assertEqual(plan.reason, "SEMANTIC_POLICY_CODE_ONLY")

    def test_forced_exhaustive_ignores_differential_classification(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            plan = skos_test_policy.plan_for_changes(
                root, ("bilqis_mlx/runtime/foo.py",), force_full=True)
            self.assertEqual(plan.action, "FULL")
            self.assertEqual(plan.reason, "FORCED_EXHAUSTIVE")

    def test_full_shards_are_deterministic_complete_and_non_overlapping(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            first = skos_test_policy.full_test_shards(root, 3)
            second = skos_test_policy.full_test_shards(root, 3)
            self.assertEqual(first, second)
            flattened = [test for shard in first for test in shard]
            expected = list(skos_test_policy.semantic_test_files(root))
            self.assertEqual(sorted(flattened), expected)
            self.assertEqual(len(flattened), len(set(flattened)))
            self.assertTrue(all(shard for shard in first))


    def test_expensive_determinism_file_is_partitioned_without_omissions(self):
        from scripts.skos_policy.shard_targets import (DETERMINISM_TEST, resolve_targets)

        with tempfile.TemporaryDirectory() as temporary:
            root = self._root(temporary)
            (root / DETERMINISM_TEST).write_text("import unittest\n")
            first = skos_test_policy.full_test_shards(root, 8)
            self.assertEqual(first, skos_test_policy.full_test_shards(root, 8))
            all_targets = tuple(target for shard in first for target in shard)
            self.assertEqual(len(all_targets), len(set(all_targets)))
            occurrences = []
            ordinary = []
            selected = []
            expected = None
            for shard in first:
                paths, selections = resolve_targets(shard)
                self.assertEqual(len(paths), len(set(paths)))
                ordinary.extend(path for path in paths if path != DETERMINISM_TEST)
                if DETERMINISM_TEST in selections:
                    occurrences.append(shard)
                    selection = selections[DETERMINISM_TEST]
                    selected.extend(selection["selected"])
                    if expected is not None:
                        self.assertEqual(expected, selection["expected"])
                    expected = selection["expected"]
            self.assertEqual(len(occurrences), 2)
            self.assertEqual(sorted(ordinary), sorted(
                path for path in skos_test_policy.semantic_test_files(root)
                if path != DETERMINISM_TEST))
            self.assertEqual(sorted(selected), sorted(expected))
            self.assertEqual(len(selected), 7)
            self.assertEqual(len(selected), len(set(selected)))
            one = skos_test_policy.full_test_shards(root, 1)[0]
            paths, selections = resolve_targets(one)
            self.assertEqual(paths.count(DETERMINISM_TEST), 1)
            self.assertEqual(selections[DETERMINISM_TEST]["selected"], expected)

    def test_split_and_whole_file_cannot_overlap(self):
        from scripts.skos_policy.shard_targets import (DETERMINISM_TEST, resolve_targets)
        with self.assertRaises(ValueError):
            resolve_targets((DETERMINISM_TEST, DETERMINISM_TEST + "::repeat"))
        with self.assertRaises(ValueError):
            resolve_targets((DETERMINISM_TEST + "::unknown",))
        with self.assertRaises(ValueError):
            resolve_targets((DETERMINISM_TEST + "::repeat",) * 2)


    def test_invalid_group_declaration_refuses_before_scheduling_or_resolution(self):
        from unittest.mock import patch
        from scripts.skos_policy import shard_targets

        groups = shard_targets._DETERMINISM_GROUPS
        invalid = (
            (groups[0], groups[0]),
            (groups[0], ("other", 1, groups[0][2])),
            (("other", 0, groups[0][2]),),
            (("other", 1, ()),),
        )
        for candidate in invalid:
            with self.subTest(candidate=candidate), patch.object(
                    shard_targets, "_DETERMINISM_GROUPS", candidate):
                with self.assertRaises(ValueError):
                    shard_targets.weighted_targets(Path("."), (shard_targets.DETERMINISM_TEST,))
                with self.assertRaises(ValueError):
                    shard_targets.resolve_targets((shard_targets.DETERMINISM_TEST + "::repeat",))


    def test_exhaustive_workflow_cold_runs_have_distinct_concurrency_authority(self):
        root = Path(__file__).resolve().parents[3]
        workflow = (root / ".github/workflows/semantic-profile-full.yml").read_text()
        concurrency = workflow.split("\nconcurrency:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(concurrency.splitlines(), [
            "  group: bilqis-semantic-exhaustive-${{ github.event_name == 'push' "
            "&& format('push-{0}', github.ref) || format('cold-{0}', github.run_id) }}",
            "  cancel-in-progress: ${{ github.event_name == 'push' }}",
        ])


if __name__ == "__main__":
    unittest.main()
