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
        native = checks.split("  native-witness|native-witness-without-study)", 1)[1].split("  readiness)", 1)[0]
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
                      "native-sampling", "native-pytest"):
            self.assertIn(f"native_original {group} ", native)
        self.assertIn("native_original native-study ", checks)
        self.assertIn('if [[ "$1" == native-witness ]]; then', native)
        self.assertIn("bash scripts/quality/ci_checks.sh native-witness-without-study", workflow)
        self.assertIn("bash scripts/quality/ci_checks.sh native-study", workflow)
        self.assertIn("scripts.quality.native_verification.result", checks)
        self.assertIn("test_python -m scripts.quality.learning.safety", native)
        self.assertIn("scripts.quality.native_verification.safety_group", native)
        self.assertIn("bash scripts/quality/ci_checks.sh native-safety", workflow)
        from scripts.quality.pre_push import NATIVE_GROUPS
        self.assertIn("native-safety", NATIVE_GROUPS)


    def test_actual_shell_partition_executes_every_native_target_once(self):
        import collections
        import json
        import os
        import subprocess
        import sys
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            base = Path(directory)
            record = base / "argv.jsonl"
            python = base / "python3"
            python.write_text(
                f"#!{sys.executable}\nimport json,os,sys\n"
                "with open(os.environ['NATIVE_COMMAND_RECORD'],'a') as stream:\n"
                "    stream.write(json.dumps(sys.argv[1:])+'\\n')\n")
            python.chmod(0o700)
            env = dict(os.environ, PATH=str(base) + os.pathsep + os.environ["PATH"],
                       BILQIS_LOCAL_CI="0", NATIVE_COMMAND_RECORD=str(record))

            def commands(group):
                record.unlink(missing_ok=True)
                subprocess.run(["bash", "scripts/quality/ci_checks.sh", group],
                               cwd=ROOT, env=env, check=True)
                return [tuple(json.loads(line)) for line in record.read_text().splitlines()]

            full = commands("native-witness")
            remaining = commands("native-witness-without-study")
            study = commands("native-study")
            self.assertEqual(len(study), 1)
            self.assertIn("native-study", study[0])
            self.assertEqual(remaining, [command for command in full if "native-study" not in command])
            self.assertEqual(collections.Counter(full), collections.Counter((*remaining, *study)))

    def test_aggregate_rejects_partial_native_job_coverage(self):
        import os
        import subprocess
        import textwrap

        workflow = WORKFLOW.read_text()
        readiness = workflow.split("  bamf-readiness:\n", 1)[1].split("  native-study:\n", 1)[0]
        study = workflow.split("  native-study:\n", 1)[1].split("  semantic-diff:\n", 1)[0]
        self.assertIn("if: needs.core.result == 'success' && needs.core.outputs.expensive_tests == 'true'", readiness)
        self.assertIn("if: needs.core.result == 'success' && needs.core.outputs.expensive_tests == 'true'", study)
        self.assertIn("verification-ledger-study-${{ github.run_attempt }}", study)
        self.assertIn("--scope study", study)
        self.assertIn("needs: [core, bamf-readiness, native-study, semantic-diff, semantic-full]", workflow)
        raw = workflow.split("  portable:\n", 1)[1].split("        run: |\n", 1)[1]
        for expensive, readiness_result, study_result, succeeds in (
                ("true", "success", "success", True),
                ("true", "success", "failure", False),
                ("true", "success", "skipped", False),
                ("true", "cancelled", "success", False),
                ("false", "skipped", "skipped", True),
                ("false", "skipped", "success", False)):
            with self.subTest(expensive=expensive, readiness=readiness_result, study=study_result):
                command = textwrap.dedent(raw).replace(
                    "${{ needs.core.outputs.expensive_tests }}", expensive)
                env = dict(os.environ, CORE_RESULT="success", SKOS_ACTION="SKIP",
                           DIFF_RESULT="skipped", FULL_RESULT="skipped",
                           BAMF_READINESS_RESULT=readiness_result, NATIVE_STUDY_RESULT=study_result)
                result = subprocess.run(["bash", "-c", command], env=env, capture_output=True)
                self.assertEqual(result.returncode == 0, succeeds, result.stdout + result.stderr)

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
