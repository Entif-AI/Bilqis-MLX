from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


def _miss(case_id: str, exact_sha: str, run_id: str) -> dict:
    return {
        "case_id": case_id,
        "capability_id": "B.AND",
        "source_family_id": "family",
        "episode_id": f"episode-{case_id}",
        "source_seed": 167000,
        "source_each": 4,
        "source_row_sha256": ("1" if case_id == "case-a" else "2") * 64,
        "source_binding_sha256": "3" * 64,
        "goal_sha256": "4" * 64,
        "lowerer_sha256": "5" * 64,
        "rubric_sha256": "6" * 64,
        "source_sha256": "7" * 64,
        "policy_sha256": "8" * 64,
        "retention_policy_epoch_sha256": "9" * 64,
        "factory_release_sha256": "a" * 64,
        "run_id": run_id,
        "accepted_manifest_sha256": ("b" if run_id == "control" else "c") * 64,
        "parent_generation_sha256": "d" * 64,
        "parent_assessment_sha256": "e" * 64,
        "exact_miss_sha256": exact_sha,
    }


def test_issue1670_native_witness_runs_each_arm_in_a_fresh_process(tmp_path: Path) -> None:
    from scripts.experiments.issue1670.process_isolation import run_arm_process

    worker = tmp_path / "worker.py"
    worker.write_text(
        """
import argparse
import json
import os

parser = argparse.ArgumentParser()
parser.add_argument("--arm", required=True)
parser.add_argument("--output", required=True)
args, _ = parser.parse_known_args()

with open(args.output, "w") as handle:
    json.dump({"arm": args.arm, "worker_pid": os.getpid()}, handle)
""".lstrip()
    )

    parent_pid = os.getpid()
    control = run_arm_process(
        worker,
        tmp_path / "control",
        "control",
        capability="B.AND",
        direct_each=1,
        miss_each=1,
        horizon=1,
    )
    treatment = run_arm_process(
        worker,
        tmp_path / "treatment",
        "treatment",
        capability="B.AND",
        direct_each=1,
        miss_each=1,
        horizon=1,
    )

    assert control["arm"] == "control"
    assert treatment["arm"] == "treatment"
    assert control["worker_pid"] != parent_pid
    assert treatment["worker_pid"] != parent_pid
    assert control["worker_pid"] != treatment["worker_pid"]


def test_issue1670_native_witness_is_directly_executable_from_outside_repo(
        tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    witness = root / "scripts/experiments/issue1670/native_witness.py"

    completed = subprocess.run(
        [sys.executable, "-B", str(witness), "--help"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "Disposable matched native witness" in completed.stdout


def test_issue1670_miss_selection_is_stable_across_run_local_custody() -> None:
    from scripts.experiments.issue1670.process_isolation import select_semantic_exact_miss

    control = (
        _miss("case-a", "0" * 64, "control"),
        _miss("case-b", "f" * 64, "control"),
    )
    treatment = (
        _miss("case-a", "f" * 64, "treatment"),
        _miss("case-b", "0" * 64, "treatment"),
    )

    assert select_semantic_exact_miss(control)["case_id"] == "case-a"
    assert select_semantic_exact_miss(treatment)["case_id"] == "case-a"


def test_issue1670_matched_start_ignores_run_local_exact_miss_digest() -> None:
    from scripts.experiments.issue1670.native_witness import _matched_start
    from scripts.experiments.issue1670.process_isolation import exact_miss_semantic_identity

    base = {
        "initial_candidate_identity": "1" * 64,
        "accepted_parent_generation": 0,
        "factory_release_sha256": "2" * 64,
        "target_capability": "B.AND",
        "direct_row_ids": ["row-1", "row-2"],
        "miss_cohort_case_ids": ["case-a", "case-b"],
        "selected_exact_case_id": "case-a",
    }
    control = {
        **base,
        "selected_exact_miss_sha256": "3" * 64,
        "selected_exact_semantic_identity": exact_miss_semantic_identity(
            _miss("case-a", "3" * 64, "control")),
    }
    treatment = {
        **base,
        "selected_exact_miss_sha256": "4" * 64,
        "selected_exact_semantic_identity": exact_miss_semantic_identity(
            _miss("case-a", "4" * 64, "treatment")),
    }

    assert _matched_start(control, treatment)
