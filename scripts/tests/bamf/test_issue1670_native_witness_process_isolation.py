from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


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
