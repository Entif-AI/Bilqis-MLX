"""Process-isolated orchestration for the disposable #1670 native witness."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any


def run_arm_process(
        worker_script: Path,
        stage: Path,
        arm: str,
        *,
        capability: str,
        direct_each: int,
        miss_each: int,
        horizon: int,
) -> dict[str, Any]:
    """Run one heavy MLX arm in a fresh child process and return its JSON result."""
    if arm not in {"control", "treatment"}:
        raise ValueError(f"unsupported witness arm: {arm}")
    stage = stage.resolve()
    stage.mkdir(parents=True, exist_ok=True)
    output = stage / "arm-result.json"
    command = [
        sys.executable,
        "-B",
        str(worker_script.resolve()),
        "--arm",
        arm,
        "--stage",
        str(stage),
        "--capability",
        capability,
        "--direct-each",
        str(direct_each),
        "--miss-each",
        str(miss_each),
        "--horizon",
        str(horizon),
        "--output",
        str(output),
    ]
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        raise subprocess.CalledProcessError(completed.returncode, command)
    if not output.is_file():
        raise RuntimeError(f"native witness arm did not write result: {arm}")
    payload = json.loads(output.read_text())
    if payload.get("arm") != arm:
        raise RuntimeError(f"native witness arm identity mismatch: expected {arm}")
    return payload
