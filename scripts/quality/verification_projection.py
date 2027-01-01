"""Isolated source view for the Python-only BAMF readiness predicate."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

from .verification_ledger import fingerprint, full_requested
from .native_verification.owner_scopes import OWNER_PROFILES, omitted_owner_path


EXCLUDED = ("apps/mission-control", "docs/evidence/development")
READINESS_PROFILE = "readiness-projected"
SAFETY_PROFILE = "learning-safety-production/v1"
SOURCE_PROFILES = (READINESS_PROFILE, SAFETY_PROFILE, *OWNER_PROFILES)
EDITABLE_METADATA = "bilqis_mlx_private.egg-info"
ROOT = Path(__file__).resolve().parents[2]


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root)


def _excluded(path: str, profile=READINESS_PROFILE) -> bool:
    if any(path == directory or path.startswith(directory + "/") for directory in EXCLUDED):
        return True
    if profile == SAFETY_PROFILE:
        parts = Path(path).parts
        owner = parts[:1] in (("bilqis_mlx",), ("scripts",)) or parts[:2] == ("lib", "ithkuil")
        return owner and "tests" in parts[:-1] and path.endswith(".py")
    return omitted_owner_path(path, profile)


def _entries(root: Path, profile=READINESS_PROFILE) -> dict[str, tuple[str, str]]:
    entries = {}
    for row in _git(root, "ls-tree", "-r", "-z", "HEAD").split(b"\0"):
        if row:
            header, name = row.split(b"\t", 1)
            mode, kind, oid = header.decode().split()
            path = os.fsdecode(name)
            if _excluded(path, profile):
                continue
            if kind != "blob":
                raise ValueError("unsupported projected Git entry")
            entries[path] = (mode, oid)
    return entries


def excluded_ancestors(root: Path, profile: str) -> tuple[str, ...]:
    # File contents in omitted test code cannot affect the production command.
    # Their directory topology can affect recursive discovery, so bind and
    # prohibit enumeration where the narrower view may differ.
    omitted = set(_entries(root, READINESS_PROFILE)) - set(_entries(root, profile))
    directories = {str(parent) for name in omitted for parent in Path(name).parents}
    directories.update(str(parent) for name in EXCLUDED for parent in Path(name).parents)
    return tuple(sorted(directories))


def safety_excluded_ancestors(root: Path) -> tuple[str, ...]:
    return excluded_ancestors(root, SAFETY_PROFILE)


def _object_id(path: Path, mode: str, algorithm: str) -> str | None:
    if mode == "120000":
        if not path.is_symlink():
            return None
        raw = os.fsencode(os.readlink(path))
        return hashlib.new(algorithm, f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if path.is_symlink() or not path.is_file():
        return None
    info = path.stat()
    if bool(info.st_mode & 0o111) != (mode == "100755"):
        return None
    digest = hashlib.new(algorithm, f"blob {info.st_size}\0".encode())
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_projection(root: Path, source: Path, *, profile=READINESS_PROFILE) -> str | None:
    """Accept only the exact archived tree plus editable install metadata."""
    try:
        if (profile not in SOURCE_PROFILES
                or source == root or not source.is_dir() or (source / ".git").exists()
                or (profile != READINESS_PROFILE and
                    (source.resolve()!=source or source.is_relative_to(root)))):
            return None
        expected = _entries(root, profile)
        algorithm = _git(root, "rev-parse", "--show-object-format").decode().strip()
        expected_directories = {
            str(parent) for name in expected for parent in Path(name).parents
            if str(parent) != "."
        }
        omitted_directories = ()
        if profile != READINESS_PROFILE:
            full = _entries(root, READINESS_PROFILE)
            full_directories = {str(parent) for name in full for parent in Path(name).parents}
            omitted_directories = full_directories - expected_directories - {"."}
        actual = set()
        directories = set()
        for path in source.rglob("*"):
            name = path.relative_to(source).as_posix()
            if (name == EDITABLE_METADATA or name.startswith(EDITABLE_METADATA + "/")):
                if not path.is_symlink():
                    continue
            if path.is_symlink() or path.is_file():
                actual.add(name)
            elif path.is_dir():
                directories.add(name)
        if actual != expected.keys() or directories != expected_directories:
            return None
        for name, (mode, oid) in expected.items():
            path = source / name
            resolved = path.resolve()
            if not resolved.is_relative_to(source):
                return None
            if profile != READINESS_PROFILE and path.is_symlink():
                target = resolved.relative_to(source).as_posix()
                if _excluded(target, profile) or target in omitted_directories:
                    return None
            if _object_id(path, mode, algorithm) != oid:
                return None
        if profile != READINESS_PROFILE:
            return fingerprint(profile, EXCLUDED, expected, excluded_ancestors(root, profile))
        return fingerprint("readiness-projection/v1", EXCLUDED, expected)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def prepare(root: Path, destination: Path, *, profile=READINESS_PROFILE) -> bool:
    if (profile not in SOURCE_PROFILES
            or destination.exists() or destination.is_symlink()):
        return False
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            base = Path(temporary)
            archive = base / "source.tar"
            view = base / "view"
            view.mkdir()
            with archive.open("wb") as stream:
                subprocess.run(
                    ["git", "--no-replace-objects", "archive", "--format=tar", "HEAD",
                     "--", ".", *(f":(exclude){name}" for name in EXCLUDED)],
                    cwd=root, stdout=stream, check=True,
                )
            with tarfile.open(archive) as stream:
                if profile != READINESS_PROFILE:
                    selected = _entries(root, profile)
                    members = (item for item in stream if item.name in selected)
                    stream.extractall(view, members=members, filter="data")
                else:
                    stream.extractall(view, filter="data")
            if validate_projection(root, view, profile=profile) is None:
                return False
            view.rename(destination)
        return True
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError):
        return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    destination = args.output.resolve()
    ready = not full_requested() and prepare(ROOT, destination)
    source = destination if ready else ROOT
    print(f"READINESS_SOURCE {'PROJECTED' if ready else 'FULL'} {source}")
    if environment := os.environ.get("GITHUB_ENV"):
        with Path(environment).open("a", encoding="utf-8") as stream:
            stream.write(f"BILQIS_READINESS_SOURCE={source}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
