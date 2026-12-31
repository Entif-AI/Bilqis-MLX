import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.presentation import student_commands as commands


def _student(path, identity="prior", generation=0):
    path.mkdir(exist_ok=True)
    (path / "bamf-state.json").write_text(json.dumps({
        "schema": "bilqis.mlx.bamf-generation-pointer/v2",
        "run_id": identity, "generation": generation,
    }))


class StudentCommandsTests(TestCase):
    def test_decline_preserves_student_and_never_creates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _student(root / "ascendant")
            with patch("builtins.input", return_value="n"), patch.object(commands, "_run_cli") as cli:
                self.assertEqual(commands.initialize_student(root, "ascendant"), 0)
                cli.assert_not_called()
            self.assertEqual(commands._pointer(root / "ascendant")["run_id"], "prior")

    def test_failed_replacement_restores_prior_student(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _student(root / "ascendant")
            with patch("builtins.input", return_value="y"), patch.object(commands, "_run_cli", return_value=1):
                self.assertEqual(commands.initialize_student(root, "ascendant"), 1)
            self.assertEqual(commands._pointer(root / "ascendant")["run_id"], "prior")

    def test_successful_replacement_uses_unique_identity(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "ascendant"
            _student(path)
            def create(args):
                self.assertFalse(path.exists())
                identity = args[args.index("--run-id") + 1]
                self.assertNotEqual(identity, "prior")
                _student(path, identity)
                return 0
            with patch("builtins.input", return_value="y"), patch.object(commands, "_run_cli", side_effect=create):
                self.assertEqual(commands.initialize_student(root, "ascendant"), 0)
            self.assertEqual(list(root.iterdir()), [path])

    def test_resume_menu_excludes_nonruns_and_keeps_defaults(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _student(root / "aspirant", generation=354)
            (root / "unrelated").mkdir()
            with patch("builtins.input", return_value="1"), patch.object(commands, "_run_cli", return_value=0) as cli:
                self.assertEqual(commands.main(["resume", "--run-dir", tmp]), 0)
            flags = cli.call_args.args[0]
            self.assertEqual(flags[flags.index("--run-dir") + 1], str(root.resolve() / "aspirant"))
            self.assertEqual(flags[flags.index("--minutes") + 1], "5")


    def test_reference_rehearsal_default_and_opt_out(self):
        with TemporaryDirectory() as tmp:
            _student(Path(tmp) / "aspirant")
            for env, expected in (({}, "1"), ({"BILQIS_REFERENCE_REHEARSAL": "0"}, "0")):
                with patch.dict("os.environ", env, clear=True), patch.object(
                        commands, "_run_cli", return_value=0) as cli:
                    commands.main(["resume", "aspirant", "--run-dir", tmp])
                    self.assertEqual(cli.call_args.kwargs["env"]["BILQIS_REFERENCE_REHEARSAL"], expected)

    def test_legacy_run_dir_and_explicit_name_do_not_duplicate_path(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "ascendant"
            _student(path)
            with patch.dict("os.environ", {"RUN_DIR": str(path)}), patch.object(
                    commands, "_run_cli", return_value=0) as cli:
                self.assertEqual(commands.main(["resume", "ascendant"]), 0)
                flags = cli.call_args.args[0]
                self.assertEqual(flags[flags.index("--run-dir") + 1], str(path.resolve()))
                self.assertEqual(commands.main(["resume"]), 0)

    def test_legacy_run_dir_can_select_a_sibling_and_init_existing(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "ascendant"
            other = root / "aspirant"
            _student(path)
            _student(other)
            with patch.dict("os.environ", {"RUN_DIR": str(path)}), patch.object(
                    commands, "_run_cli", return_value=0) as cli:
                self.assertEqual(commands.main(["resume", "aspirant"]), 0)
                flags = cli.call_args.args[0]
                self.assertEqual(flags[flags.index("--run-dir") + 1], str(other.resolve()))
                with patch("builtins.input", return_value="n") as confirm:
                    self.assertEqual(commands.main(["init", "ascendant"]), 0)
                    self.assertIn(str(path.resolve()), confirm.call_args.args[0])
