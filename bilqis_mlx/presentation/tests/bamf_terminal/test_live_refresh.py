"""BAMF live dashboard refresh and execution-local header counters."""
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch import (
    _bamf_progress,
    _finish_bamf_resume,
    _prepare_bamf_resume_board,
    _live_bamf_dashboard_refresh,
)
from bilqis_mlx.presentation.school_telemetry import LETTER_TABLES, SchoolTelemetry
from bilqis_mlx.presentation.spiral_dashboard import Dashboard


def _visit(capability, visit, step, *, outcome="ACCEPTED", candidate_step=4):
    return {
        "observation_id": f"observed-{visit}", "revision": 7,
        "run_id": "aspirant", "visit_index": visit,
        "capability_id": capability, "phase": "COMPLETED", "outcome": outcome,
        "candidate_optimizer_step": step, "candidate_step": candidate_step,
        "candidate_horizon": 4, "candidate_steps": [],
        "visit_evidence": {"state": "PARTIAL", "grade_id": "A",
                           "capability_id": capability},
    }


class BamfLiveRefreshTests(unittest.TestCase):
    def test_resume_cockpit_uses_interactive_stderr_when_stdout_is_captured(self):
        class Stream(io.StringIO):
            def __init__(self, tty):
                super().__init__()
                self._tty = tty

            def isatty(self):
                return self._tty

        stdout = Stream(False)
        stderr = Stream(True)
        board = Mock()
        board.state = {"prefix": "A", "step": 753}
        board.school_telemetry = Mock()
        args = Mock(reserve_gib=100)

        with patch("bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch.sys.stdout", stdout), \
                patch("bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch.sys.stderr", stderr), \
                patch("bilqis_mlx.presentation.dashboard.build", return_value=board) as build, \
                patch("bilqis_mlx.presentation.bamf_terminal.accounting.begin_bamf_command_accounting"):
            result = _prepare_bamf_resume_board(args, Path("/tmp/aspirant"))

        self.assertIs(result, board)
        build.assert_called_once_with(Path("/tmp/aspirant"), stream=stderr, reserve_gib=100)
        board.draw.assert_called_once_with()

    def test_resume_cockpit_prefers_interactive_stdout(self):
        stdout = Mock()
        stdout.isatty.return_value = True
        stderr = Mock()
        stderr.isatty.return_value = True
        board = Mock()
        board.state = {"prefix": "A", "step": 753}
        board.school_telemetry = Mock()
        args = Mock(reserve_gib=100)

        with patch("bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch.sys.stdout", stdout), \
                patch("bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch.sys.stderr", stderr), \
                patch("bilqis_mlx.presentation.dashboard.build", return_value=board) as build, \
                patch("bilqis_mlx.presentation.bamf_terminal.accounting.begin_bamf_command_accounting"):
            result = _prepare_bamf_resume_board(args, Path("/tmp/aspirant"))

        self.assertIs(result, board)
        build.assert_called_once_with(Path("/tmp/aspirant"), stream=stdout, reserve_gib=100)

    def test_resume_cockpit_stays_suppressed_when_no_stream_is_interactive(self):
        stdout = Mock()
        stdout.isatty.return_value = False
        stderr = Mock()
        stderr.isatty.return_value = False

        with patch("bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch.sys.stdout", stdout), \
                patch("bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch.sys.stderr", stderr):
            result = _prepare_bamf_resume_board(Mock(reserve_gib=100), Path("/tmp/aspirant"))

        self.assertIsNone(result)

    def test_final_dashboard_rebuild_keeps_the_selected_terminal_stream(self):
        stream = io.StringIO()
        prior = Mock()
        prior.stream = stream
        prior._bamf_session_visit_baseline = {"visit:1"}
        rebuilt = Mock()
        rebuilt.state = {}
        args = Mock(reserve_gib=100)
        report = {"status": "VISIT_LIMIT", "visits": 1, "accepted": 0,
                  "rejected": 1, "generation": 71, "optimizer_step": 753,
                  "elapsed_seconds": 1.0}

        with patch("bilqis_mlx.presentation.dashboard.build", return_value=rebuilt) as build, \
                patch("bilqis_mlx.presentation.bamf_terminal.accounting.transfer_bamf_command_accounting"), \
                patch("bilqis_mlx.presentation.bamf_terminal.accounting.finalize_bamf_command_accounting"), \
                patch("builtins.print"):
            handled, code, payload = _finish_bamf_resume(
                prior, args, Path("/tmp/aspirant"), report)

        self.assertEqual((handled, code, payload), (True, 0, None))
        build.assert_called_once_with(Path("/tmp/aspirant"), stream=stream, reserve_gib=100)
        self.assertEqual(rebuilt._bamf_session_visit_baseline, {"visit:1"})
        rebuilt.draw.assert_called_once_with()

    def test_progress_mutates_board_without_drawing_on_training_thread(self):
        import threading
        board = Mock()
        board._draw_lock = threading.RLock()
        board.rows = {"SYSTEM & QUALIFICATION": []}
        board.state = {}

        _bamf_progress(board, "executing candidate step 1/12")

        board.draw.assert_not_called()
        self.assertEqual(
            board.rows["SYSTEM & QUALIFICATION"][-1],
            {"kind": "TRAINER", "detail": "executing candidate step 1/12"},
        )
        self.assertEqual(board.mode, "BAMF | LIVE")
        self.assertEqual(board.state["stop"], "RUNNING")

    def test_refreshes_without_waiting_for_progress_event(self):
        board = Mock()
        with _live_bamf_dashboard_refresh(board, interval=0.01):
            time.sleep(0.025)
        self.assertGreaterEqual(board.draw.call_count, 1)

    def test_projection_tracks_current_session_attempts_and_retention(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "bamf-state.json").write_text(json.dumps({
                "run_id": "aspirant", "generation": 13,
            }))
            observed = run / "trainer-observed.json"
            prior = _visit("A.MEMBER", 12, 46)
            observed.write_text(json.dumps({
                "schema": "bilqis.bamf.trainer-observed/v7", "visits": [prior],
            }))
            board = Dashboard(stream=io.StringIO(), tables=LETTER_TABLES,
                              compact_header=True, show_all_panels=True)
            board.school_telemetry = SchoolTelemetry(board, active_grades=("A",))
            board.log_hint = str(run / "events.jsonl")
            board.draw()

            current = _visit("A.LINK", 13, 50, outcome="RUNNING", candidate_step=2)
            current["revision"] = 8
            observed.write_text(json.dumps({
                "schema": "bilqis.bamf.trainer-observed/v7", "visits": [prior, current],
            }))
            board.draw()
            self.assertEqual((board.state["visits"], board.state["retained_visits"]), (0, 0))
            self.assertEqual(board.state["attempted_steps"], 2)

            current.update(outcome="ACCEPTED", candidate_step=4, revision=9)
            observed.write_text(json.dumps({
                "schema": "bilqis.bamf.trainer-observed/v7", "visits": [prior, current],
            }))
            board.draw()
            self.assertEqual((board.state["visits"], board.state["retained_visits"]), (1, 1))
            self.assertEqual(board.state["attempted_steps"], 4)


if __name__ == "__main__":
    unittest.main()


def test_certification_progress_shows_previous_result_and_live_threshold():
    from bilqis_mlx.presentation.bamf_terminal.rows import system_rows
    rows = system_rows(dict(phase="CERTIFICATION", activity_elapsed_ms=2100,
                            activity="CERT | Sweep 3/6 A.LINK  last A.PARENT 6/6 | "
                                     "Active mean 94.4%  required 87%"), ())
    assert [row["detail"] for row in rows] == [
        "Sweep 3/6 A.LINK  last A.PARENT 6/6", "Active mean 94.4%  required 87%",
        "This stage 2.1s"]
