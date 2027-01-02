"""Exact native receipt reuse over provider-generated workflow command paths."""
from contextlib import redirect_stdout
import io
import os
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from scripts.quality.run_verified import _capture_identity, _resolve_execution
from scripts.quality.verification_frontier import receipt_command_environment
from scripts.quality.verification_projection import READINESS_PROFILE
from scripts.tests.tooling.native_verification import test_native_receipts as native_fixture


class RunnerArtifactChannelTests(TestCase):
    def setUp(self):
        self.fixture = native_fixture.NativeReceiptFixtureTests(methodName="runTest")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.fixture.commit(
            "tests/test_gate.py",
            f"import os, unittest\nfrom pathlib import Path\n"
            f"class Case(unittest.TestCase):\n"
            f"    def test_pass(self):\n"
            f"        assert 'GITHUB_ENV' in os.environ and 'GITHUB_OUTPUT' in os.environ\n"
            f"        channels = ('GITHUB_ARTIFACTS', 'GITHUB_ARTIFACTS_LIST', 'BILQIS_TEST_ENV_INPUT')\n"
            f"        Path({str(self.fixture.marker)!r}).open('a').write(''.join(str(int(k in os.environ)) for k in channels))\n",
        )
        os.environ["GITHUB_SHA"] = self.fixture.git("rev-parse", "HEAD")

    def file_commands(self, suffix):
        temporary = self.fixture.base / "runner"
        directory = temporary / "_runner_file_commands"
        directory.mkdir(parents=True, exist_ok=True)
        result = {
            "GITHUB_ENV": str(directory / f"set_env_{suffix}"),
            "GITHUB_OUTPUT": str(directory / f"set_output_{suffix}"),
            "GITHUB_ARTIFACTS": str(directory / f"artifacts_{suffix}"),
            "GITHUB_ARTIFACTS_LIST": str(directory / f"artifacts_list_{suffix}"),
        }
        for path in result.values():
            Path(path).touch()
        return result | {"RUNNER_TEMP": str(temporary)}

    def check(self, *, reused=False):
        result, log = self.fixture.check("tests.test_gate.Case.test_pass")
        self.assertEqual(result, 0, log)
        self.assertEqual("TEST_EVIDENCE_REUSED" in log, reused, log)
        return log

    def test_only_complete_provider_file_namespace_is_isolated(self):
        suffix = "33333333-3333-4333-8333-333333333333"
        paths = self.file_commands(suffix)
        values = paths | {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
                          "BILQIS_TEST_ENV_INPUT": "preserved"}
        effective, isolated = receipt_command_environment(values)
        self.assertTrue(isolated)
        self.assertEqual(effective, {key: value for key, value in values.items()
                                    if key not in ("GITHUB_ARTIFACTS", "GITHUB_ARTIFACTS_LIST")})
        overrides = (
            {"GITHUB_ACTIONS": "false"},
            {"RUNNER_ENVIRONMENT": "self-hosted"},
            {"RUNNER_TEMP": paths["RUNNER_TEMP"] + "/.."},
            {"GITHUB_ENV": paths["GITHUB_ENV"] + ".foreign"},
            {"GITHUB_OUTPUT": paths["GITHUB_OUTPUT"].replace("set_output_", "set_env_")},
            {"GITHUB_ARTIFACTS": str(self.fixture.base / ("artifacts_" + suffix))},
            self.file_commands("33333333-3333-1333-8333-333333333333"),
        )
        for override in overrides:
            with self.subTest(override=tuple(override)):
                foreign = values | override
                self.assertEqual(receipt_command_environment(foreign), (foreign, False))
        for missing in ("RUNNER_TEMP", "GITHUB_ENV", "GITHUB_OUTPUT",
                        "GITHUB_ARTIFACTS", "GITHUB_ARTIFACTS_LIST"):
            with self.subTest(missing=missing):
                foreign = {key: value for key, value in values.items() if key != missing}
                self.assertEqual(receipt_command_environment(foreign), (foreign, False))

    def test_captured_child_environment_drift_cannot_attest_either_mode(self):
        valid = self.file_commands("44444444-4444-4444-8444-444444444444")
        unrelated = self.file_commands("55555555-5555-4555-8555-555555555555")
        malformed = valid | {"GITHUB_ARTIFACTS_LIST": unrelated["GITHUB_ARTIFACTS_LIST"]}
        command = [sys.executable, "-B", "-c", "pass"]
        for before, after in ((valid, malformed), (malformed, valid),
                              (valid, valid | {"BILQIS_TEST_ENV_INPUT": "changed"})):
            with patch.dict(os.environ, before):
                execution = _resolve_execution(self.fixture.root, "native-contracts", command,
                                               False, True, READINESS_PROFILE)
                self.assertIsNotNone(_capture_identity(execution)[0])
                with patch.dict(os.environ, after), redirect_stdout(io.StringIO()) as log:
                    self.assertEqual(_capture_identity(execution), (None, {}))
                    self.assertEqual(_capture_identity(execution, post=True), (None, {}))
                self.assertIn("command-environment-drift", log.getvalue())

    def test_exact_pair_warms_but_changed_configuration_and_unqualified_pair_run_fresh(self):
        producer = self.file_commands("11111111-1111-4111-8111-111111111111")
        consumer = self.file_commands("22222222-2222-4222-8222-222222222222")
        marker = self.fixture.marker
        with patch.dict(os.environ, producer):
            self.check()
            self.assertEqual(os.environ["GITHUB_ARTIFACTS"], producer["GITHUB_ARTIFACTS"])
        with self.fixture.restored(), patch.dict(os.environ, consumer):
            self.check(reused=True)
            self.assertEqual(marker.read_text(), "000")
            self.assertEqual(os.environ["GITHUB_ARTIFACTS_LIST"], consumer["GITHUB_ARTIFACTS_LIST"])
            with patch.dict(os.environ, {"BILQIS_TEST_ENV_INPUT": "changed"}):
                self.check()
            self.assertEqual(marker.read_text(), "000001")
            with patch.dict(os.environ, {"GITHUB_ARTIFACTS_LIST": producer["GITHUB_ARTIFACTS_LIST"]}):
                self.check()
            self.assertEqual(marker.read_text(), "000001110")
            with patch.dict(os.environ):
                os.environ.pop("GITHUB_ARTIFACTS_LIST")
                self.check()
            self.assertEqual(marker.read_text(), "000001110100")
            with patch.dict(os.environ):
                os.environ.pop("GITHUB_ARTIFACTS")
                os.environ.pop("GITHUB_ARTIFACTS_LIST")
                self.check()
            self.assertEqual(marker.read_text(), "000001110100000")
            with patch.dict(os.environ, {"GITHUB_RUN_ATTEMPT": "2"}):
                self.check()
            self.assertEqual(marker.read_text(), "000001110100000000")
            self.fixture.commit("tests/content.txt", "changed source")
            with patch.dict(os.environ, {"GITHUB_SHA": self.fixture.git("rev-parse", "HEAD")}):
                self.check()
            self.assertEqual(marker.read_text(), "000001110100000000000")
