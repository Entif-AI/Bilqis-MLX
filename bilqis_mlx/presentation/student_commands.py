"""Human-friendly BAMF lifecycle entry points, without changing core CLI flags."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

from bilqis_mlx.paths import REPO_ROOT
from bilqis_mlx.errors import BilqisError, ErrorBus, SCHOOL
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock, bamf_operator_lock_held

DEFAULT_ROOT = Path.home() / "Code" / "bilqis-mlx-runs"
CREATE_DEFAULTS = (
    "--model-topology", str(REPO_ROOT / "configs/models/bamf-0.2.json"),
    "--run-seed", "543", "--learning-rate", "0.0007",
    "--adam-beta1", "0.88", "--adam-beta2", "0.97",
    "--adam-eps", "1e-7", "--weight-decay", "0.03",
    "--source-prefetch-workers", "2",
)


def _invalid_run(reason):
    ErrorBus.Raise(SCHOOL.BAMF_RUN_AUTHORITY.INVALID, reason=reason)


def _run_dir(root: Path, name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        _invalid_run("Run name must be a single directory name.")
    path = root / name
    if path.is_symlink():
        _invalid_run("Refusing to operate on a symlinked run directory.")
    return path


def _pointer(path: Path):
    try:
        pointer = path / "bamf-state.json"
        if pointer.is_symlink():
            return None
        data = json.loads(pointer.read_text())
        if (data.get("schema") == "bilqis.mlx.bamf-generation-pointer/v2"
                and isinstance(data.get("run_id"), str)
                and type(data.get("generation")) is int):
            return data
    except (OSError, ValueError):
        pass
    return None


def _normalize_location(root: Path, name: str | None):
    """Accept both a collection root and the legacy RUN_DIR=student convention."""
    is_student = (_pointer(root) is not None
                  or (root / ".bamf-staging").is_dir())
    if is_student or (name is not None and name == root.name and not root.exists()):
        return root.parent, name or root.name
    return root, name


def _run_cli(arguments, *, env=None):
    return subprocess.run(
        [sys.executable, "-m", "bilqis_mlx.cli", "train", *arguments],
        cwd=REPO_ROOT, env=env, check=False).returncode


def initialize_student(root: Path, name: str) -> int:
    path = _run_dir(root, name)
    from bilqis_mlx.runtime.disk import validate_bounded_runtime_paths
    validate_bounded_runtime_paths(path, reserve_gib=100.0)
    backup = None
    if path.exists():
        if not path.is_dir() or (_pointer(path) is None
                and not (path / ".bamf-staging").is_dir() and any(path.iterdir())):
            _invalid_run(f"Not an identifiable BAMF run: {path}")
        if input(f"Delete and replace student at {path}? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Cancelled; existing student unchanged.")
            return 0
        if bamf_operator_lock_held(path) is not False:
            _invalid_run("Run is active or its writer lock is unsafe; stop it first.")
        # Preserve the old directory until creation succeeds; refuse an active writer.
        with bamf_operator_lock(path):
            backup = root / f".{name}.replaced-{uuid.uuid4().hex}"
            path.rename(backup)
    # Run IDs are immutable data-plane identities, not directory names.
    # A replacement must never reuse the deleted student's protected tip.
    run_id = f"{name}-{uuid.uuid4().hex[:12]}"
    arguments = ["--run-dir", str(path), "--run-id", run_id, *CREATE_DEFAULTS]
    try:
        code = _run_cli(["--human-run", *arguments])
        if code == 0 and _pointer(path) is None:
            code = 1
        if code != 0 and backup is not None:
            if path.exists():
                path.rename(root / f".{name}.failed-{uuid.uuid4().hex}")
            backup.rename(path)
            print("Initialization failed; previous student restored.", file=sys.stderr)
    except BaseException:
        if backup is not None and backup.exists():
            if path.exists():
                path.rename(root / f".{name}.failed-{uuid.uuid4().hex}")
            backup.rename(path)
        raise
    if code == 0 and backup is not None:
        try:
            shutil.rmtree(backup)
        except OSError:
            print(f"New student created; could not remove old directory {backup}.", file=sys.stderr)
    return code


def choose_student(root: Path) -> str:
    choices = [(path.name, pointer) for path in sorted(root.iterdir())
               if not path.name.startswith(".") and path.is_dir() and not path.is_symlink()
               and (pointer := _pointer(path)) is not None] if root.is_dir() else []
    if not choices:
        _invalid_run(f"No initialized students in {root}")
    for index, (name, pointer) in enumerate(choices, 1):
        print(f"{index}. {name} (generation {pointer['generation']})")
    selection = input("Resume student (number, Enter to cancel): ").strip()
    if not selection:
        return ""
    if not selection.isdecimal() or not 1 <= int(selection) <= len(choices):
        _invalid_run("Invalid run selection.")
    return choices[int(selection) - 1][0]


def resume_student(root: Path, args) -> int:
    name = args.name or choose_student(root)
    if not name:
        return 0
    path = _run_dir(root, name)
    if _pointer(path) is None:
        _invalid_run(f"No accepted student at {path}; initialize it first.")
    env = os.environ.copy()
    for key, value in (
            ("BILQIS_REDUCED_LEARNING_RATE", "1"),
            ("BILQIS_TAUGHT_REFERENCE_PANEL", "1"),
            ("BILQIS_REFERENCE_REHEARSAL", "0")):
        env.setdefault(key, value)
    flags = ["--human-run", "--resume", "--run-dir", str(path)]
    if args.profile_sampling:
        flags.append("--profile-sampling")
    for key in ("minutes", "steps_per_visit", "batch_size", "reserve_gib",
                "memory_ceiling_gib", "retention_mastery_debt_min_utility",
                "source_prefetch_workers"):
        flags.extend(("--" + key.replace("_", "-"), str(getattr(args, key))))
    if args.strict_mode:
        flags.append("--strict-mode")
    return _run_cli(flags, env=env)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="Create generation zero")
    resume = sub.add_parser("resume", help="Resume an existing student")
    for command in (init, resume):
        command.add_argument("name", nargs="?")
        command.add_argument("--run-dir", type=Path,
                             default=Path(os.environ.get("RUN_DIR") or DEFAULT_ROOT),
                             help="Parent directory containing runs, or an individual student directory")
    resume.add_argument("--minutes", type=int, default=5)
    resume.add_argument("--steps-per-visit", type=int, default=16)
    resume.add_argument("--batch-size", type=int, default=32)
    resume.add_argument("--reserve-gib", type=float, default=100)
    resume.add_argument("--memory-ceiling-gib", type=float, default=12)
    resume.add_argument("--source-prefetch-workers", type=int, default=2)
    resume.add_argument("--retention-mastery-debt-min-utility", type=float, default=0)
    resume.add_argument("--profile-sampling", action=argparse.BooleanOptionalAction, default=True)
    resume.add_argument("--strict-mode", action="store_true")
    args = parser.parse_args(argv)
    root = args.run_dir.expanduser().resolve()
    root, args.name = _normalize_location(root, args.name)
    try:
        if args.action == "init":
            name = args.name or input("New student name (Enter to cancel): ").strip()
            return initialize_student(root, name) if name else 0
        return resume_student(root, args)
    except BilqisError as exc:
        print(exc.context.get("reason", exc.code), file=sys.stderr)
        return 1
    except (ValueError, OSError, EOFError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
