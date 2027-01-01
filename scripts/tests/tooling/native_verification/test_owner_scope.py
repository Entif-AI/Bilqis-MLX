"""The C08 selected source excludes only qualified unrelated private owner leaves."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest

from scripts.quality import verification_projection as projection

C08 = "native-microbatch-clone-isolated/v1"
CLONE = "bilqis_mlx/runtime/_custody/bamf_bundle/publication/clone"
STUDY = "bilqis_mlx/runtime/_custody/bamf_bundle/publication/study"
TESTS = "bilqis_mlx/runtime/tests/custody/bamf_bundle/authority/accepted_authority"


class OwnerScopeSourceTests(unittest.TestCase):
    def test_only_named_private_owner_leaves_are_omitted(self):
        omitted = (
            f"{CLONE}/event_lineage.py",
            f"{CLONE}/perfect_skip_source.py",
            f"{CLONE}/cadence/__init__.py", f"{CLONE}/cadence/initial_source.py",
            f"{TESTS}/clone_advanced/cadence_source/test_initial_source.py",
            f"{CLONE}/destination/qualification.py",
            f"{TESTS}/clone_advanced/test_perfect_skip_source.py",
            f"{TESTS}/study/test_study_learning_step.py",
            f"{TESTS}/test_clone_stage.py",
            f"{STUDY}/readonly_stage.py",
            f"{STUDY}/learning/study_runtime.py",
            f"{STUDY}/panel/fixed_panel.py",
            "scripts/tests/tooling/test_quality_workflow_evidence.py",
            "lib/ithkuil/tests/test_semantic.py",
            "docs/specifications/bamf_run_scoped_checkpoint_clone.md",
            "scripts/quality/ci_checks.sh",
            "bilqis_mlx/runtime/tests/operator/pre_neural/test_pre_neural_journey.py",
        )
        retained = (
            f"{CLONE}/__init__.py", f"{CLONE}/payload.py",
            f"{CLONE}/destination/allocation.py",
            f"{STUDY}/contracts.py", f"{STUDY}/typed/numerical.py", f"{STUDY}/__init__.py",
            "scripts/quality/run_verified.py", "README.md", "docs/provenance/GRADE_A_CANDIDATE_MANIFEST_V2.json",
            f"{TESTS}/clone_advanced/specimen.json",
            "bilqis_mlx/runtime/tests/batch/factory/factory_training_bridge_support.py",
            "bilqis_mlx/runtime/_custody/bamf_bundle/publication/authority.py",
        )
        for name in omitted:
            with self.subTest(name=name):
                self.assertTrue(projection._excluded(name, C08))
        for name in retained:
            with self.subTest(name=name):
                self.assertFalse(projection._excluded(name, C08))

    def test_actual_git_omitted_change_reuses_selected_source_but_shared_changes_miss(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            root = base / "checkout"
            root.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)

            def commit(path, content):
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content)
                subprocess.run(["git", "add", path], cwd=root, check=True)
                subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                                "user.email=fixture@example.invalid", "commit", "-qm", "fixture"],
                               cwd=root, check=True)

            omitted = f"{CLONE}/perfect_skip_source.py"
            shared = f"{STUDY}/contracts.py"
            commit(omitted, "first")
            commit(shared, "shared")
            group = base / "scope"
            self.assertTrue(projection.prepare(root, group, profile=C08))
            self.assertFalse((group / omitted).exists())
            old = projection.validate_projection(root, group, profile=C08)
            self.assertIsNotNone(old)
            commit(omitted, "second")
            self.assertEqual(projection.validate_projection(root, group, profile=C08), old)
            commit(shared, "changed")
            self.assertIsNone(projection.validate_projection(root, group, profile=C08))
            next_group = base / "next"
            self.assertTrue(projection.prepare(root, next_group, profile=C08))
            self.assertNotEqual(projection.validate_projection(root, next_group, profile=C08), old)

    def test_existing_dangling_link_is_not_an_omitted_owner_alias(self):
        with TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / "checkout"
            root.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "historic-link").symlink_to("missing.py")
            target = root / CLONE / "perfect_skip_source.py"
            target.parent.mkdir(parents=True)
            target.write_text("private")
            def commit():
                subprocess.run(["git", "add", "."], cwd=root, check=True)
                subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                                "user.email=fixture@example.invalid", "commit", "-qm", "fixture"],
                               cwd=root, check=True)
            commit()
            self.assertTrue(projection.prepare(root, base / "scope", profile=C08))
            (root / "hidden-alias").symlink_to(target.relative_to(root))
            commit()
            self.assertFalse(projection.prepare(root, base / "alias", profile=C08))

    def test_journey_omits_unrelated_owners_but_retains_shared_production(self):
        from scripts.quality.native_verification.owner_scopes import JOURNEY_PROFILE
        self.assertTrue(projection._excluded(f"{TESTS}/study/test_study_learning_step.py",
                                             JOURNEY_PROFILE))
        self.assertTrue(projection._excluded(f"{CLONE}/perfect_skip_source.py",
                                             JOURNEY_PROFILE))
        self.assertTrue(projection._excluded(f"{CLONE}/cadence/initial_source.py", JOURNEY_PROFILE))
        self.assertTrue(projection._excluded(
            f"{TESTS}/clone_advanced/cadence_source/test_initial_source.py", JOURNEY_PROFILE))
        self.assertFalse(projection._excluded(f"{STUDY}/contracts.py", JOURNEY_PROFILE))
        self.assertFalse(projection._excluded(f"{CLONE}/payload.py", JOURNEY_PROFILE))
        self.assertFalse(projection._excluded(
            "bilqis_mlx/runtime/tests/operator/pre_neural/test_pre_neural_journey.py",
            JOURNEY_PROFILE))
        self.assertTrue(projection._excluded(
            "bilqis_mlx/runtime/tests/batch/factory/training/test_factory_training_microbatch.py",
            JOURNEY_PROFILE))


class OwnerOrchestrationTests(unittest.TestCase):
    def test_original_editable_restored_after_success_or_refusal(self):
        import os
        from unittest.mock import patch
        from scripts.quality.native_verification import owner_group as owner

        for code in (0, 2):
            with self.subTest(code=code), TemporaryDirectory() as directory:
                root = Path(directory) / "checkout"
                original = Path(directory) / "bilqis-readiness-source"
                group = Path(directory) / owner.projection_name(C08)
                root.mkdir()
                original.mkdir()
                installs = []
                commands = []

                def run(command, **kwargs):
                    commands.append((command, kwargs))
                    return subprocess.CompletedProcess(command, code if
                        "scripts.quality.run_verified" in command else 0)

                with patch.object(owner, "hosted_runner", return_value=True), patch.object(
                        owner, "full_requested", return_value=False), patch.object(
                        owner, "validate_projection", return_value="exact"), patch.object(
                        owner, "prepare", return_value=True), patch.object(
                        owner, "_run_probe", return_value=True), patch.object(
                        owner, "excluded_ancestors", return_value=(".",)), patch.object(
                        owner, "_install", side_effect=lambda path: not installs.append(path)), patch.object(
                        owner.subprocess, "run", side_effect=run), patch.dict(
                        os.environ, {"BILQIS_READINESS_SOURCE": str(original),
                                     "RUNNER_TEMP": directory}):
                    self.assertEqual(owner.run_scope(root, C08), 0)
                self.assertEqual(installs, [group, original])
                self.assertEqual(len(commands), 1 if not code else 2)
                self.assertIn("--source-profile", commands[0][0])
                if code:
                    self.assertEqual(commands[1][0], owner.original_command(C08))
                    self.assertEqual(commands[1][1]["cwd"], original)

    def test_guard_declines_unqualified_child(self):
        from unittest.mock import Mock
        from scripts.quality.native_verification.safety_guard import _SourceGuard
        guard = _SourceGuard.__new__(_SourceGuard)
        guard.profile = C08
        guard.refuse = Mock()
        guard._owner_child("/usr/bin/hdiutil", ("/usr/bin/hdiutil", "info", "-plist"), None)
        guard.refuse.assert_not_called()
        guard._owner_child("/usr/bin/hdiutil", ("/usr/bin/hdiutil", "attach", "unknown"), None)
        guard.refuse.assert_called_once_with("unqualified-owner-child")
        guard.refuse.reset_mock()
        guard._owner_child("/usr/bin/python3", ("/usr/bin/python3", "-c", "pass"), None)
        guard.refuse.assert_called_once_with("unqualified-owner-child")

    def test_journey_builder_only_allows_exact_guarded_child(self):
        import sys
        from unittest.mock import Mock
        from scripts.quality.native_verification.owner_scopes import JOURNEY_PROFILE
        from scripts.quality.native_verification.safety_guard import _SourceGuard
        guard = _SourceGuard.__new__(_SourceGuard)
        guard.profile = JOURNEY_PROFILE
        guard.group = Path.cwd()
        guard.refuse = Mock()
        guard._builder_environment_current = Mock(return_value=True)
        guard._owner_child(sys.executable, guard._guarded_builder_argv(), None)
        guard.refuse.assert_not_called()
        guard._owner_child(sys.executable, (sys.executable, "-c", "pass"), None)
        guard.refuse.assert_called_once_with("unqualified-owner-child")
        guard.refuse.reset_mock()
        guard._builder_environment_current.return_value = False
        guard._owner_child(sys.executable, guard._guarded_builder_argv(), None)
        guard.refuse.assert_called_once_with("unqualified-owner-child")

    def test_named_diagnostics_do_not_expose_a_separate_configuration_digest(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from scripts.quality import run_verified as verified
        old = {"schema": 1, "source_mode": "full"} | {
            name: "a" * 64 for name in verified._COMPONENT_DIGESTS}
        self.assertTrue(verified._valid_components(old))
        self.assertFalse(verified._valid_components(old | {"included_configuration": "b" * 64}))
        self.assertFalse(verified._valid_components(old | {"SECRET": "value"}))
        output = StringIO()
        with redirect_stdout(output):
            verified._report_current_components("native-study", old)
        self.assertIn("installed_distributions=" + "a" * 64, output.getvalue())
        self.assertNotIn("included_configuration=", output.getvalue())
        self.assertNotIn("SECRET", output.getvalue())

    def test_scope_entrypoint_does_not_accept_wrong_contract(self):
        import os
        from unittest.mock import patch
        from scripts.quality.native_verification.owner_entrypoint import main
        with patch.dict(os.environ, {"BILQIS_NATIVE_SAFETY_PROFILE": "unrelated"}):
            self.assertEqual(main([C08]), 2)
        self.assertEqual(main(["unknown"]), 2)
        self.assertEqual(main([C08, "other-command"]), 2)


class ReadinessPartitionTests(unittest.TestCase):
    def test_partition_is_exact_and_cold_does_not_split(self):
        from unittest.mock import patch
        from scripts.quality.native_verification import readiness_group as group
        targets = group.BAMF_READINESS_TARGETS
        selected = group.readiness_partition(targets)
        self.assertEqual(len(selected), 12)
        self.assertEqual(set(selected) | {group.JOURNEY_TARGET}, set(targets))
        self.assertNotIn(group.JOURNEY_TARGET, selected)
        self.assertIsNone(group.readiness_partition((*targets, group.JOURNEY_TARGET)))
        with patch.object(group, "hosted_runner", return_value=True), patch.object(
                group, "full_requested", return_value=True), patch.object(
                group, "run_scope", side_effect=AssertionError("cold split")), patch.object(
                group.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(group.main(), 0)
        self.assertIn("--bamf-readiness", run.call_args.args[0])

    def test_normal_runs_selected_journey_then_every_remaining_exact_target(self):
        from unittest.mock import patch
        from scripts.quality.native_verification import readiness_group as group
        with patch.object(group, "hosted_runner", return_value=True), patch.object(
                group, "full_requested", return_value=False), patch.object(
                group, "run_scope", return_value=0) as scoped, patch.object(
                group.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(group.main(), 0)
        scoped.assert_called_once_with(group.ROOT, group.JOURNEY_PROFILE)
        command = run.call_args.args[0]
        self.assertIn("bamf-readiness-remaining", command)
        self.assertIn("--exact-pass", command)
        self.assertEqual(tuple(command[command.index("--exact-pass")+1:]),
                         group.readiness_partition(group.BAMF_READINESS_TARGETS))
