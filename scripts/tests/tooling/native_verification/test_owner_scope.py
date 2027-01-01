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
            f"{CLONE}/destination/qualification.py",
            f"{TESTS}/clone_advanced/test_perfect_skip_source.py",
            f"{TESTS}/study/test_study_learning_step.py",
            f"{TESTS}/test_clone_stage.py",
        )
        retained = (
            f"{CLONE}/__init__.py", f"{CLONE}/payload.py",
            f"{CLONE}/destination/allocation.py",
            f"{STUDY}/contracts.py", f"{STUDY}/typed/numerical.py",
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

    def test_journey_omits_unrelated_tests_but_retains_all_production(self):
        from scripts.quality.native_verification.owner_scopes import JOURNEY_PROFILE
        self.assertTrue(projection._excluded(f"{TESTS}/study/test_study_learning_step.py",
                                             JOURNEY_PROFILE))
        self.assertFalse(projection._excluded(f"{CLONE}/perfect_skip_source.py",
                                              JOURNEY_PROFILE))
        self.assertFalse(projection._excluded(
            "bilqis_mlx/runtime/tests/operator/pre_neural/test_pre_neural_journey.py",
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
