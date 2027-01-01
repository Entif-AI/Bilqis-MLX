"""Exact native PASS evidence and non-authoritative component diagnostics."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from contextlib import redirect_stdout
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.quality.run_verified import execute
from scripts.quality.verification_ledger import fingerprint
from scripts.quality.native_verification import result as native_result


class NativeReceiptFixtureTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {k:v for k,v in os.environ.items()
                                                if not k.startswith("GIT_")}, clear=True))
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "repo"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.database = self.base / "ledger.sqlite3"
        self.marker = self.base / "calls"
        self.commit("scripts/quality/native_verification/result.py",
                    Path(native_result.__file__).read_text())
        self.commit("tests/__init__.py", "")
        self.commit("tests/test_gate.py",
                    f"import unittest\nfrom pathlib import Path\nclass Case(unittest.TestCase):\n"
                    f"    def test_pass(self):\n        Path({str(self.marker)!r}).open('a').write('x')\n"
                    f"    @unittest.skip('fixture')\n    def test_skip(self): pass\n")
        self.enterContext(patch.dict(os.environ,{
            "GITHUB_ACTIONS":"true","RUNNER_ENVIRONMENT":"github-hosted","ImageOS":"fixture",
            "ImageVersion":"1","PYTHONPATH":"","PYTHONHOME":"","RUNNER_OS":"fixture",
            "RUNNER_ARCH":"ARM64","GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"push",
            "GITHUB_RUN_ID":"101","GITHUB_SHA":self.git("rev-parse","HEAD"),
            "GITHUB_RUN_ATTEMPT":"1","GITHUB_REPOSITORY":"Entif-AI/Bilqis-MLX",
            "BILQIS_VERIFICATION_LEDGER":str(self.database),"BILQIS_VERIFICATION_FULL":"0",
            "BILQIS_VERIFICATION_TRUSTED_LEDGER":"","BILQIS_VERIFICATION_TRUSTED_SHA256":"",
        }))
        def installed(*_args, components=None, **_kwargs):
            if components is not None:
                components.update(installed_tools=fingerprint("tools"),
                                  installed_distributions=fingerprint("dist"))
            return fingerprint("aggregate-installed")
        self.enterContext(patch("scripts.quality.verification_frontier.installed_identity",side_effect=installed))

    def git(self, *args):
        return subprocess.check_output(["git",*args],cwd=self.root,text=True).strip()

    def commit(self, name, text):
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text)
        self.git("add",name);self.git("commit","-qm","fixture")

    def check(self, target, *, full=False):
        command=[sys.executable,"-B","-m","scripts.quality.native_verification.result",
                 "-m","unittest",target]
        log=io.StringIO()
        with redirect_stdout(log):
            result=execute(self.root,"native-contracts",command,full=full,full_source=True)
        return result,log.getvalue()

    def restored(self):
        path=self.base/"trusted.sqlite3"
        shutil.copyfile(self.database,path)
        return patch.dict(os.environ,{
            "GITHUB_REF":"refs/pull/3/merge","GITHUB_EVENT_NAME":"pull_request","GITHUB_RUN_ID":"102",
            "BILQIS_VERIFICATION_TRUSTED_LEDGER":str(path),
            "BILQIS_VERIFICATION_TRUSTED_SHA256":hashlib.sha256(path.read_bytes()).hexdigest(),
        })

    def test_native_pass_warm_and_changed_environment_diagnosis(self):
        target="tests.test_gate.Case.test_pass"
        self.assertEqual(self.check(target)[0],0)
        with sqlite3.connect(self.database) as ledger:
            payload=json.loads(ledger.execute("SELECT payload FROM receipt_v1").fetchone()[0])
        self.assertEqual(payload["native_result"]["tests"],1)
        self.assertIn("identity_components",payload)
        with self.restored():
            code,log=self.check(target)
            self.assertEqual(code,0)
            self.assertIn("TEST_EVIDENCE_REUSED",log)
            self.assertEqual(self.marker.read_text(),"x")
            with patch.dict(os.environ,{"ImageVersion":"2","EXAMPLE_CREDENTIAL":"private-fixture-token"}):
                code,log=self.check(target)
            self.assertEqual(code,0)
            self.assertNotIn("TEST_EVIDENCE_REUSED",log)
            self.assertIn("platform_image",log)
            self.assertIn("environment",log)
            self.assertNotIn("private-fixture-token",log)
            with patch.dict(os.environ,{"EXAMPLE_CREDENTIAL":"another-secret"}):
                code,log=self.check(target)
            self.assertEqual(code,0)
            self.assertIn("included-configuration-or-unclassified-environment", log)
            self.assertNotIn("EXAMPLE_CREDENTIAL", log)
            self.assertNotIn("another-secret",log)
            self.assertEqual(self.marker.read_text(),"xxx")

    def test_skipped_raw_suite_passes_fresh_but_cannot_record(self):
        target="tests.test_gate.Case"
        result,log=self.check(target)
        self.assertEqual(result,0)
        self.assertIn("native-result-unqualified",log)
        with sqlite3.connect(self.database) as ledger:
            self.assertEqual(ledger.execute("SELECT count(*) FROM receipt_v1").fetchone()[0],0)

    def test_ordinary_raw_failure_is_not_hidden(self):
        result,log=self.check("tests.test_gate.Case.test_missing")
        self.assertNotEqual(result,0)
        with sqlite3.connect(self.database) as ledger:
            self.assertEqual(ledger.execute("SELECT count(*) FROM receipt_v1").fetchone()[0],0)

    def test_scope_unrelated_test_change_warms_and_production_change_misses(self):
        from scripts.quality.verification_projection import SAFETY_PROFILE, prepare

        self.commit("bilqis_mlx/production.py","value = 1\n")
        self.commit("bilqis_mlx/tests/test_unrelated.py","value = 1\n")
        group=self.base/"bilqis-learning-safety-source"
        self.assertTrue(prepare(self.root,group,profile=SAFETY_PROFILE))
        os.environ["GITHUB_SHA"]=self.git("rev-parse","HEAD")
        command=[sys.executable,"-B","-c",
                 f"from pathlib import Path; Path({str(self.marker)!r}).open('a').write('y')"]
        # Model the hosted source-qualification seam; the actual archive,
        # identity, ledger publication, validation, lookup and execution run.
        with patch("scripts.quality.native_verification.safety_group.scope_launch_valid",return_value=True), patch.dict(
                os.environ,{"BILQIS_READINESS_SOURCE":str(group)}):
            self.assertEqual(execute(self.root,"native-learning-safety",command,source_profile=SAFETY_PROFILE),0)
            with self.restored():
                self.commit("bilqis_mlx/tests/test_unrelated.py","value = 2\n")
                os.environ["GITHUB_SHA"]=self.git("rev-parse","HEAD")
                log=io.StringIO()
                with redirect_stdout(log):
                    self.assertEqual(execute(self.root,"native-learning-safety",command,
                                             source_profile=SAFETY_PROFILE),0)
                self.assertIn("TEST_EVIDENCE_REUSED",log.getvalue())
                self.assertEqual(self.marker.read_text(),"y")
                self.commit("bilqis_mlx/production.py","value = 2\n")
                os.environ["GITHUB_SHA"]=self.git("rev-parse","HEAD")
                self.assertNotEqual(execute(self.root,"native-learning-safety",command,
                                            source_profile=SAFETY_PROFILE),0)
                self.assertEqual(self.marker.read_text(),"y")
                shutil.rmtree(group) # exact disposable fixture projection only
                self.assertTrue(prepare(self.root,group,profile=SAFETY_PROFILE))
                with redirect_stdout(io.StringIO()) as log:
                    self.assertEqual(execute(self.root,"native-learning-safety",command,
                                             source_profile=SAFETY_PROFILE),0)
                self.assertNotIn("TEST_EVIDENCE_REUSED",log.getvalue())
                self.assertEqual(self.marker.read_text(),"yy")

    def test_diagnostic_seeded_rows_numeric_newest_and_ambiguous(self):
        from scripts.quality.run_verified import valid_pass
        from scripts.quality.verification_ledger import VerificationLedger

        def payload(run,head):
            return {"result":"PASS","producer_event":"push","run_id":run,"run_attempt":"1",
                    "duration_seconds":1,"verified_head":head,
                    "repository":"Entif-AI/Bilqis-MLX"}
        def row(key,run):
            value=payload(run,"a"*40)
            return ("native-contracts",key,json.dumps(value),fingerprint("native-contracts",key,json.dumps(value)))
        with VerificationLedger(self.database) as ledger:
            ledger.connection.executemany("INSERT INTO receipt_v1 VALUES (?,?,?,?)",
                                          [row("0"*64,"999"),row("1"*64,"1000")])
            ledger.connection.commit()
        with self.restored():
            with VerificationLedger(self.database) as ledger:
                self.assertEqual(ledger.trusted_diagnostic_candidate("native-contracts",validate=valid_pass)["run_id"],"1000")
        with sqlite3.connect(self.database) as ledger:
            ledger.execute("INSERT INTO receipt_v1 VALUES (?,?,?,?)",row("2"*64,"1000"))
        with self.restored():
            with VerificationLedger(self.database) as ledger:
                self.assertIsNone(ledger.trusted_diagnostic_candidate("native-contracts",validate=valid_pass))

    def test_raw_root_refuses_invalid_external_editable_and_post_drift(self):
        from scripts.quality.verification_projection import prepare

        self.commit("subject.py","value = 1\n")
        projection=self.base/"readiness-source"
        self.assertTrue(prepare(self.root,projection))
        os.environ["GITHUB_SHA"]=self.git("rev-parse","HEAD")
        (projection/"subject.py").write_text("stale\n")
        with patch.dict(os.environ,{"BILQIS_READINESS_SOURCE":str(projection)}):
            code,log=self.check("tests.test_gate.Case.test_pass")
            self.assertEqual(code,0)
            self.assertIn("raw-editable-projection-rejected",log)
            self.assertFalse(self.database.exists())

        self.commit("tests/test_drift.py",
                    "import os,unittest\nfrom pathlib import Path\nclass Drift(unittest.TestCase):\n"
                    "    def test_drift(self):\n"
                    "        (Path(os.environ['BILQIS_READINESS_SOURCE'])/'subject.py').write_text('drift')\n")
        shutil.rmtree(projection)
        self.assertTrue(prepare(self.root,projection))
        os.environ["GITHUB_SHA"]=self.git("rev-parse","HEAD")
        with patch.dict(os.environ,{"BILQIS_READINESS_SOURCE":str(projection)}):
            code,log=self.check("tests.test_drift.Drift.test_drift")
            self.assertEqual(code,0)
            self.assertIn("post-check-identity-changed",log)
            with sqlite3.connect(self.database) as ledger:
                self.assertEqual(ledger.execute("SELECT count(*) FROM receipt_v1").fetchone()[0],0)


class SafetyOrchestrationTests(TestCase):
    def test_failed_scope_restores_original_and_runs_fresh(self):
        from scripts.quality.native_verification import safety_group

        with TemporaryDirectory() as temporary:
            base=Path(temporary).resolve()
            root=base/"checkout"
            root.mkdir()
            original=base/"bilqis-readiness-source"
            original.mkdir()
            group=base/"bilqis-learning-safety-source"
            installs=[]
            calls=[]
            def run(command, **kwargs):
                calls.append((command,kwargs))
                return subprocess.CompletedProcess(command, 2 if "scripts.quality.run_verified" in command else 0)
            with patch.object(safety_group,"ROOT",root), patch.object(
                    safety_group,"hosted_runner",return_value=True), patch.object(
                    safety_group,"full_requested",return_value=False), patch.object(
                    safety_group,"validate_projection",return_value="fixture"), patch.object(
                    safety_group,"prepare",return_value=True), patch.object(
                    safety_group,"_run_probe",return_value=True), patch.object(
                    safety_group,"safety_excluded_ancestors",return_value=(".",)), patch.object(
                    safety_group,"_install",side_effect=lambda path: not installs.append(path)), patch.object(
                    safety_group.subprocess,"run",side_effect=run), patch.dict(
                    os.environ,{"BILQIS_READINESS_SOURCE":str(original),"RUNNER_TEMP":str(base)}):
                self.assertEqual(safety_group.main(),0)
            self.assertEqual(installs,[group,original])
            self.assertEqual(len(calls),2)
            self.assertIn("scripts.quality.run_verified",calls[0][0])
            self.assertIn("--source-profile",calls[0][0])
            self.assertEqual(calls[1][0],[sys.executable,"-B","-m",safety_group.SAFETY_MODULE])
            self.assertEqual(calls[1][1]["cwd"],root)

    def test_cold_schedule_does_not_prepare_or_reuse_narrow_scope(self):
        from scripts.quality.native_verification import safety_group

        with patch.object(safety_group,"hosted_runner",return_value=True), patch.object(
                safety_group,"full_requested",return_value=True), patch.object(
                safety_group,"prepare",side_effect=AssertionError("cold scope attempted")), patch.object(
                safety_group.subprocess,"run",return_value=subprocess.CompletedProcess([],0)) as run:
            self.assertEqual(safety_group.main(),0)
        command=run.call_args.args[0]
        self.assertIn("--full",command)
        self.assertIn("--full-source",command)
        self.assertNotIn("--source-profile",command)
