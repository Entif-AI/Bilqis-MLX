"""Qualify the production-only learning-safety command in an exact isolated source."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from ..verification_frontier import clean_tracked_tree, hosted_runner
from ..verification_ledger import full_requested
from ..verification_projection import SAFETY_PROFILE, prepare, safety_excluded_ancestors, validate_projection

ROOT = Path(__file__).resolve().parents[3]
SANDBOX = "/usr/bin/sandbox-exec"
SAFETY_MODULE = "scripts.quality.learning.safety"
VIOLATION_ENV = "BILQIS_NATIVE_SAFETY_VIOLATION"
PROFILE_ENV = "BILQIS_NATIVE_SAFETY_PROFILE"
DIRECTORIES_ENV = "BILQIS_NATIVE_SAFETY_BLOCKED_DIRECTORIES"
ORIGINAL_SOURCE_ENV = "BILQIS_NATIVE_SAFETY_ORIGINAL_SOURCE"

# The OS policy denies the original checkout and broader executable projection,
# including raw descriptor access in governed child processes. The exact group
# projection is read-only; fixture scratch remains available.
def sandbox_profile(root: Path, original: Path, group: Path) -> str:
    forbidden = tuple(dict.fromkeys((root, original)))
    return "(version 1)(allow default)" + "".join(
        f"(deny file-read* (subpath {json.dumps(str(path))}))"
        f"(deny file-write* (subpath {json.dumps(str(path))}))"
        for path in forbidden
    ) + f"(deny file-write* (subpath {json.dumps(str(group))}))"


def scoped_command(root: Path, original: Path, group: Path) -> list[str]:
    return [SANDBOX, "-p", sandbox_profile(root, original, group),
            sys.executable, "-B", "-m", SAFETY_MODULE]


def scope_launch_valid(root: Path, group: Path, command: list[str]) -> bool:
    """Only the exact prepared native safety scope can authorize a scoped command."""
    try:
        original = Path(os.environ[ORIGINAL_SOURCE_ENV]).resolve(strict=True)
        marker = Path(os.environ[VIOLATION_ENV])
        return (os.environ.get(PROFILE_ENV) == SAFETY_PROFILE
                and Path(os.environ["GITHUB_WORKSPACE"]).resolve() == root
                and Path(os.environ["RUNNER_TEMP"]).resolve() == group.parent
                and group.name == "bilqis-learning-safety-source"
                and original != root and group != original
                and original.parent == group.parent and original.name == "bilqis-readiness-source"
                and validate_projection(root, original) is not None
                and os.environ.get(DIRECTORIES_ENV) == json.dumps(safety_excluded_ancestors(root))
                and Path(SANDBOX).is_file() and not sys.flags.optimize
                and not os.environ.get("PYTHONOPTIMIZE")
                and not group.is_relative_to(root) and not group.is_relative_to(original)
                and marker == group.parent / "bilqis-learning-safety-violation"
                and not marker.exists() and not marker.is_symlink()
                and command == scoped_command(root, original, group))
    except (OSError, KeyError, ValueError):
        return False


_ESCAPE_PROBE = r"""
import errno,os,subprocess,sys
from pathlib import Path
group,*original=sys.argv[1:]
def require(condition):
    if not condition: raise RuntimeError('native safety source probe failed')
require(not sys.flags.optimize and bool(Path(group).read_bytes()))
def denied(call):
    try:
        call()
    except OSError as error:
        require(error.errno in (errno.EACCES,errno.EPERM))
    else:
        raise RuntimeError('scope escaped')
for path in original:
    denied(lambda:os.open(path,os.O_RDONLY))
    child=subprocess.run([sys.executable,'-B','-c',
        'import errno,os,sys\ntry: os.open(sys.argv[1],os.O_RDONLY)\nexcept OSError as error: sys.exit(0 if error.errno in (errno.EACCES,errno.EPERM) else 1)\nelse: sys.exit(1)',
        path],capture_output=True,close_fds=True)
    require(child.returncode==0)
denied(lambda:os.open(group,os.O_WRONLY))
"""

_INSTALL_PROBE = r"""
import importlib.metadata as metadata,importlib.util,json,sys
from pathlib import Path
from urllib.parse import unquote,urlparse
def require(condition):
    if not condition: raise RuntimeError('native safety editable probe failed')
require(not sys.flags.optimize)
group=Path(sys.argv[1]).resolve()
forbidden=tuple(Path(p).absolute() for p in sys.argv[2:])
matches=[d for d in metadata.distributions()
         if d.metadata['Name'].lower().replace('_','-')=='bilqis-mlx-private']
editable=[d for d in matches if d.read_text('direct_url.json')]
require(len(editable)==1)
receipt=json.loads(editable[0].read_text('direct_url.json'))
require(receipt['dir_info']['editable'] is True)
require(Path(unquote(urlparse(receipt['url']).path)).resolve()==group)
for dist in matches:
    if dist is not editable[0]:
        require(Path(dist.locate_file('')).resolve().is_relative_to(group))
for entry in sys.path:
    path=Path(entry or '.').resolve()
    require(not any(path==p or path.is_relative_to(p) for p in forbidden))
for name in ('bilqis_mlx','scripts.quality.learning.safety'):
    spec=importlib.util.find_spec(name)
    require(spec is not None and spec.origin and Path(spec.origin).resolve().is_relative_to(group))
"""


def _invoke_probe(command, group, probe, arguments):
    try:
        return subprocess.run(
            [*command, sys.executable, "-B", "-c", probe, *arguments],
            cwd=group, capture_output=True, timeout=15, close_fds=True,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _run_probe(root, original, group, *, installed=False) -> bool:
    if sys.flags.optimize or os.environ.get("PYTHONOPTIMIZE"):
        return False
    command = scoped_command(root, original, group)[:3]
    if installed:
        return _invoke_probe(command, group, _INSTALL_PROBE, [str(group), str(root), str(original)])
    paths = tuple(dict.fromkeys((root, original)))
    if not all((path / "pyproject.toml").is_file() for path in (*paths, group)):
        return False
    with tempfile.TemporaryDirectory(prefix="bilqis-safety-probe-", dir=group.parent) as temp:
        aliases = tuple(Path(temp) / f"source-{index}" for index in range(len(paths)))
        for alias, path in zip(aliases, paths, strict=True):
            alias.symlink_to(path, target_is_directory=True)
        arguments = [str(group / "pyproject.toml"),
                     *(str(path / "pyproject.toml") for path in (*paths, *aliases))]
        return _invoke_probe(command, group, _ESCAPE_PROBE, arguments)


def _install(path: Path) -> bool:
    # Rebind only the repository editable after ordinary dependencies have been
    # installed. Never reinstall other distributions or touch learner data.
    try:
        return subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-deps", "--no-compile",
             "--force-reinstall", "-e", str(path)],
            check=False, timeout=120,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _fresh_original(root, *, restore=None) -> int:
    if restore is not None:
        if restore != root and validate_projection(root, restore) is None:
            restore = root
        if (restore == root and not clean_tracked_tree(root, command=[])) or not _install(restore):
            print("NATIVE_SAFETY_ORIGINAL_EDITABLE_UNAVAILABLE", flush=True)
            return 1
    started = time.perf_counter()
    result = subprocess.run([sys.executable, "-B", "-m", SAFETY_MODULE], cwd=root).returncode
    print("VERIFICATION_COMMAND_DURATION check=native-learning-safety "
          f"evidence=fresh-scope-unavailable seconds={time.perf_counter()-started:.3f}", flush=True)
    return result


def main() -> int:
    started = time.perf_counter()
    # A scheduled/manual/retry run preserves an independent full cold command.
    if not hosted_runner():
        return _fresh_original(ROOT)
    if full_requested():
        return subprocess.run(
            [sys.executable, "-B", "-m", "scripts.quality.run_verified",
             "--check", "native-learning-safety", "--full", "--full-source",
             "--", sys.executable, "-B", "-m", SAFETY_MODULE], cwd=ROOT,
        ).returncode
    original = Path(os.environ.get("BILQIS_READINESS_SOURCE", str(ROOT))).resolve()
    if original == ROOT:
        return _fresh_original(ROOT)
    if validate_projection(ROOT, original) is None:
        return _fresh_original(ROOT, restore=ROOT)
    temp = os.environ.get("RUNNER_TEMP")
    if not temp:
        return _fresh_original(ROOT)
    group = Path(temp).resolve() / "bilqis-learning-safety-source"
    if (group.is_relative_to(ROOT) or group.is_relative_to(original)
            or not prepare(ROOT, group, profile=SAFETY_PROFILE)
            or not _run_probe(ROOT, original, group)):
        return _fresh_original(ROOT)
    marker = group.parent / "bilqis-learning-safety-violation"
    if marker.exists() or marker.is_symlink():
        return _fresh_original(ROOT)
    if not _install(group) or not _run_probe(ROOT, original, group, installed=True):
        return _fresh_original(ROOT, restore=original)
    print(f"VERIFICATION_SCOPE_SETUP check=native-learning-safety seconds={time.perf_counter()-started:.3f}", flush=True)
    env = dict(os.environ, BILQIS_READINESS_SOURCE=str(group))
    env[ORIGINAL_SOURCE_ENV] = str(original)
    env[PROFILE_ENV] = SAFETY_PROFILE
    env[DIRECTORIES_ENV] = json.dumps(safety_excluded_ancestors(ROOT))
    env[VIOLATION_ENV] = str(marker)
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "scripts.quality.run_verified",
             "--check", "native-learning-safety", "--source-profile", SAFETY_PROFILE,
             "--", *scoped_command(ROOT, original, group)], cwd=ROOT, env=env,
        )
        if result.returncode == 0 and not marker.exists():
            return 0
    except OSError:
        pass
    print("NATIVE_SAFETY_SCOPE_REJECTED executing original fresh", flush=True)
    return _fresh_original(ROOT, restore=original)


if __name__ == "__main__":
    raise SystemExit(main())
