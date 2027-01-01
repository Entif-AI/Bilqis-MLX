"""Reuse independently qualified readiness work, preserving the exhaustive cold suite."""
from __future__ import annotations

import subprocess
import sys

from scripts.run_required_tests import BAMF_READINESS_TARGETS
from ..verification_frontier import hosted_runner
from ..verification_ledger import full_requested
from .owner_entrypoint import JOURNEY_TARGET
from .owner_group import ROOT, run_scope
from .owner_scopes import JOURNEY_PROFILE


def readiness_partition(targets):
    if len(targets) != len(set(targets)) or targets.count(JOURNEY_TARGET) != 1:
        return None
    remaining = tuple(path for path in targets if path != JOURNEY_TARGET)
    return remaining if remaining else None


def main() -> int:
    # Daily/manual/retry and local paths preserve the single exhaustive
    # original command. Only normal hosted execution may partition.
    original = [sys.executable, "-B", "scripts/run_required_tests.py", "--bamf-readiness"]
    remaining = readiness_partition(BAMF_READINESS_TARGETS)
    if not hosted_runner() or full_requested() or remaining is None:
        return subprocess.run(original, cwd=ROOT).returncode
    if result := run_scope(ROOT, JOURNEY_PROFILE):
        return result
    return subprocess.run(
        [sys.executable, "-B", "-m", "scripts.quality.run_verified",
         "--check", "bamf-readiness-remaining", "--", sys.executable, "-B",
         "scripts/run_required_tests.py", "--exact-pass", *remaining], cwd=ROOT,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
