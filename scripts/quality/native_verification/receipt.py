"""Bound a raw native command's reuse to its actual nonempty unskipped result."""
from __future__ import annotations

import json
from pathlib import Path
import stat
import subprocess
import tempfile

from .result import RESULT_ENV, RESULT_SCHEMA

RAW_NATIVE_CHECKS = (
    "native-source-draw", "native-contracts", "native-clone",
    "native-sampling", "native-study", "native-pytest",
)
ROOT_NATIVE_CHECKS = (*RAW_NATIVE_CHECKS, "native-learning-safety")


def valid_result(value) -> bool:
    return (isinstance(value, dict) and set(value) == {"schema", "tests", "result"}
            and value["schema"] == RESULT_SCHEMA and value["result"] == "PASS"
            and type(value["tests"]) is int and 0 < value["tests"] <= 1_000_000)


def _read_result(path: Path):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 1024:
            return None
        result = json.loads(path.read_bytes())
        return result if valid_result(result) else None
    except (OSError, ValueError):
        return None


def invoke(check, command, source, env):
    if check not in RAW_NATIVE_CHECKS:
        return subprocess.run(command, cwd=source, env=env).returncode, None
    with tempfile.TemporaryDirectory(prefix="bilqis-native-result-") as directory:
        witness = Path(directory) / "result.json"
        result = subprocess.run(command, cwd=source,
                                env=dict(env, **{RESULT_ENV: str(witness)})).returncode
        return result, _read_result(witness) if result == 0 else None
