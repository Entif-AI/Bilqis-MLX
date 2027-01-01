"""Independently isolate and restore editable native owner test inputs."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from ..verification_frontier import clean_tracked_tree, hosted_runner
from ..verification_ledger import full_requested
from ..verification_projection import excluded_ancestors, prepare, validate_projection
from .owner_scopes import (
    JOURNEY_PROFILE, MICROBATCH_PROFILE, OWNER_CHECKS, OWNER_PROFILES,
    marker_name, projection_name,
)
from .owner_entrypoint import JOURNEY_TARGET
from .safety_group import (
    DIRECTORIES_ENV, ORIGINAL_SOURCE_ENV, PROFILE_ENV, VIOLATION_ENV,
    SANDBOX, _install, _run_probe, sandbox_profile,
)

ROOT = Path(__file__).resolve().parents[3]
_MICROBATCH_MODULE = "bilqis_mlx.runtime.tests.batch.factory.training.native_microbatch_witness"


def original_command(profile: str) -> list[str]:
    if profile == MICROBATCH_PROFILE:
        return [sys.executable, "-B", "-m", _MICROBATCH_MODULE]
    return [sys.executable, "-B", "scripts/run_required_tests.py", "--exact-pass", JOURNEY_TARGET]


def scoped_command(root: Path, original: Path, group: Path, profile: str) -> list[str]:
    return [SANDBOX, "-p", sandbox_profile(root, original, group),
            sys.executable, "-B", "-m", "scripts.quality.native_verification.owner_entrypoint", profile]


def scope_launch_valid(root: Path, group: Path, command: list[str], profile: str, check: str) -> bool:
    try:
        original = Path(os.environ[ORIGINAL_SOURCE_ENV]).resolve(strict=True)
        marker = Path(os.environ[VIOLATION_ENV])
        return (OWNER_CHECKS.get(profile) == check
                and os.environ.get(PROFILE_ENV) == profile
                and Path(os.environ["GITHUB_WORKSPACE"]).resolve() == root
                and Path(os.environ["RUNNER_TEMP"]).resolve() == group.parent
                and group.name == projection_name(profile)
                and original != root and group != original
                and original.parent == group.parent and original.name == "bilqis-readiness-source"
                and validate_projection(root, original) is not None
                and os.environ.get(DIRECTORIES_ENV) == json.dumps(excluded_ancestors(root, profile))
                and Path(SANDBOX).is_file() and not sys.flags.optimize
                and not os.environ.get("PYTHONOPTIMIZE")
                and not group.is_relative_to(root) and not group.is_relative_to(original)
                and marker == group.parent / marker_name(profile)
                and not marker.exists() and not marker.is_symlink()
                and command == scoped_command(root, original, group, profile))
    except (OSError, KeyError, ValueError):
        return False


def _fresh(root: Path, profile: str, *, restore: Path | None = None) -> int:
    # Fresh original predicate only, never a scoped receipt on fallback.
    # Rebind to the exact original executable source rather than leaving a
    # partially installed or narrower editable for subsequent checks.
    source = root
    if restore is not None:
        if restore != root and validate_projection(root, restore) is not None:
            source = restore
        if (source == root and not clean_tracked_tree(root, command=[])) or not _install(source):
            print("NATIVE_OWNER_ORIGINAL_EDITABLE_UNAVAILABLE", flush=True)
            return 1
        if source != root:
            prior_group = source.parent / projection_name(profile)
            if prior_group.exists() and not _run_probe(root, prior_group, source, installed=True):
                print("NATIVE_OWNER_ORIGINAL_EDITABLE_UNAVAILABLE", flush=True)
                return 1
    elif os.environ.get("BILQIS_READINESS_SOURCE"):
        original = Path(os.environ["BILQIS_READINESS_SOURCE"]).resolve()
        if original != root and validate_projection(root, original) is not None:
            source = original
    started = time.perf_counter()
    env = dict(os.environ)
    if source != root:
        env.update(GIT_DIR=str(source / ".unavailable-git"), GIT_WORK_TREE=str(source))
    result = subprocess.run(original_command(profile), cwd=source, env=env).returncode
    print(f"VERIFICATION_COMMAND_DURATION check={OWNER_CHECKS[profile]} "
          f"evidence=fresh-scope-unavailable seconds={time.perf_counter()-started:.3f}", flush=True)
    return result


def run_scope(root: Path, profile: str) -> int:
    started = time.perf_counter()
    if profile not in OWNER_PROFILES:
        return 2
    if not hosted_runner() or full_requested():
        return _fresh(root, profile)
    original = Path(os.environ.get("BILQIS_READINESS_SOURCE", str(root))).resolve()
    if original == root:
        return _fresh(root, profile)
    if validate_projection(root, original) is None:
        return _fresh(root, profile, restore=root)
    temp = os.environ.get("RUNNER_TEMP")
    if not temp:
        return _fresh(root, profile)
    group = Path(temp).resolve() / projection_name(profile)
    marker = group.parent / marker_name(profile)
    if (group.is_relative_to(root) or group.is_relative_to(original)
            or marker.exists() or marker.is_symlink()
            or not prepare(root, group, profile=profile)
            or not _run_probe(root, original, group)):
        return _fresh(root, profile)
    if not _install(group) or not _run_probe(root, original, group, installed=True):
        return _fresh(root, profile, restore=original)
    check = OWNER_CHECKS[profile]
    print(f"VERIFICATION_SCOPE_SETUP check={check} seconds={time.perf_counter()-started:.3f}", flush=True)
    env = dict(os.environ, BILQIS_READINESS_SOURCE=str(group))
    env.update({ORIGINAL_SOURCE_ENV: str(original), PROFILE_ENV: profile,
                DIRECTORIES_ENV: json.dumps(excluded_ancestors(root, profile)),
                VIOLATION_ENV: str(marker)})
    result = None
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "scripts.quality.run_verified",
             "--check", check, "--source-profile", profile,
             "--", *scoped_command(root, original, group, profile)], cwd=root, env=env,
        ).returncode
    except OSError:
        pass
    if result == 0 and not marker.exists():
        restored = (validate_projection(root, original) is not None and _install(original)
                    and _run_probe(root, group, original, installed=True))
        if not restored:
            print("NATIVE_OWNER_ORIGINAL_EDITABLE_UNAVAILABLE", flush=True)
            return 1
        return 0
    print(f"NATIVE_OWNER_SCOPE_REJECTED check={check} executing original fresh", flush=True)
    return _fresh(root, profile, restore=original)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=OWNER_PROFILES)
    args = parser.parse_args(argv)
    return run_scope(ROOT, args.profile)


if __name__ == "__main__":
    raise SystemExit(main())
