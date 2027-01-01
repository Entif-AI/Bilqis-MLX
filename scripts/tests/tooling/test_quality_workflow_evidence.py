"""CI cannot reuse an unproven expensive-suite result."""
from pathlib import Path
import io
import re
import unittest


ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github/workflows/quality.yml"


class QualityWorkflowEvidenceTests(unittest.TestCase):
    def test_expensive_suite_reuse_is_disabled_until_proof_bound(self):
        text = WORKFLOW.read_text(encoding="utf-8")

        self.assertIn(
            "EXPENSIVE_SUITE_REUSE_DISABLED_UNTIL_PROOF_BOUND", text)
        self.assertNotIn("reusing prior passing evidence", text)
        self.assertNotIn("Record reused passing test evidence", text)
        self.assertNotIn("expensive_tests=false", text)
        self.assertNotIn("semantic=${SKOS_ACTION:-REUSED}", text)

    def test_native_microbatch_is_independently_verified_and_pytest_cache_disabled(self):
        checks = (ROOT / "scripts/quality/ci_checks.sh").read_text()
        native = checks.split("  native-witness)", 1)[1].split("  readiness)", 1)[0]
        self.assertIn("native_original native-pytest -m pytest -q -p no:cacheprovider", native)
        self.assertIn(
            "scripts.quality.native_verification.owner_group native-microbatch-clone-isolated/v1",
            native)
        from scripts.quality.native_verification.owner_scopes import MICROBATCH_PROFILE, OWNER_CHECKS
        self.assertEqual(OWNER_CHECKS[MICROBATCH_PROFILE], "native-microbatch")
        self.assertIn("scripts.quality.native_verification.readiness_group", checks)
        self.assertIn("test_python scripts/run_required_tests.py --bamf-readiness", checks)
        self.assertIn("native_microbatch_witness", native)
        self.assertIn("BILQIS_LOCAL_CI", native)
        workflow = WORKFLOW.read_text()
        self.assertIn("pip install --no-compile -e", workflow)
        self.assertIn('PYTHONDONTWRITEBYTECODE: "1"', workflow)
        for group in ("native-source-draw", "native-contracts", "native-clone",
                      "native-sampling", "native-study", "native-pytest"):
            self.assertIn(f"native_original {group} ", native)
        self.assertIn("scripts.quality.native_verification.result", checks)
        self.assertIn("test_python -m scripts.quality.learning.safety", native)
        self.assertIn("scripts.quality.native_verification.safety_group", native)
        self.assertIn("bash scripts/quality/ci_checks.sh native-safety", workflow)
        from scripts.quality.pre_push import NATIVE_GROUPS
        self.assertIn("native-safety", NATIVE_GROUPS)


    def test_native_microbatch_result_requires_exact_real_pass(self):
        from bilqis_mlx.runtime.tests.batch.factory.training.native_microbatch_witness import (
            run_exact_suite,
        )

        class Case(unittest.TestCase):
            def test_pass(self):
                self.assertTrue(True)

            def test_skip(self):
                self.skipTest("no fixture")

            @unittest.expectedFailure
            def test_expected_failure(self):
                self.fail("no passing witness")

        for name, expected in (("test_pass", 0), ("test_skip", 1),
                               ("test_expected_failure", 1)):
            result = run_exact_suite(unittest.TestSuite([Case(name)]), stream=io.StringIO())
            self.assertEqual(result, expected)
        self.assertEqual(run_exact_suite(unittest.TestSuite(), stream=io.StringIO()), 1)

    def test_bamf_readiness_allows_for_macos_runner_queueing(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        match = re.search(
            r"(?ms)^  bamf-readiness:\n.*?^    timeout-minutes: (\d+)$",
            text,
        )
        self.assertIsNotNone(match)
        self.assertGreaterEqual(int(match.group(1)), 90)


if __name__ == "__main__":
    unittest.main()
