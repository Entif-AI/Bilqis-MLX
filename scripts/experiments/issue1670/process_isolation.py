"""Process-isolated orchestration for the disposable #1670 native witness."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any


_EXACT_MISS_SEMANTIC_KEYS = (
    "case_id",
    "capability_id",
    "source_family_id",
    "episode_id",
    "source_seed",
    "source_each",
    "source_row_sha256",
    "source_binding_sha256",
    "goal_sha256",
    "lowerer_sha256",
    "rubric_sha256",
    "source_sha256",
    "policy_sha256",
    "retention_policy_epoch_sha256",
    "factory_release_sha256",
)


def exact_miss_semantic_identity(record: dict[str, Any]) -> dict[str, Any]:
    """Return the source-semantic identity, excluding run-local custody bindings."""
    return {key: record[key] for key in _EXACT_MISS_SEMANTIC_KEYS}


def select_semantic_exact_miss(records) -> dict[str, Any]:
    """Select the same source-grounded miss across independently authenticated arms."""
    candidates = tuple(records)
    if not candidates:
        raise ValueError("no exact miss candidates")
    return min(
        candidates,
        key=lambda record: tuple(
            exact_miss_semantic_identity(record)[key]
            for key in _EXACT_MISS_SEMANTIC_KEYS),
    )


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
