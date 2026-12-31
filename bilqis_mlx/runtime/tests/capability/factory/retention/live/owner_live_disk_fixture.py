"""Use actual bound disk admission for disposable owner-live C05 fixtures."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV, bounded_disk_configured


def _explicit_path(name: str) -> Path:
    raw = os.environ.get(name, "").strip()
    value = Path(raw)
    if not raw or not value.is_absolute() or value.resolve() != value:
        raise ValueError(f"C05_BOUND_FIXTURE_PATH_INVALID: {name}")
    return value


def _identity(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino


def _bound_paths() -> tuple[Path, Path, Path]:
    root = _explicit_path("TMPDIR")
    database = _explicit_path("BILQIS_DATA_PLANE")
    image = _explicit_path(BOUNDED_IMAGE_ENV)
    if (not root.is_dir() or root.stat().st_uid != os.getuid()
            or root.stat().st_mode & 0o022 or database.parent != root):
        raise ValueError("C05_BOUND_FIXTURE_CUSTODY_INVALID")
    return root, database, image


@dataclass
class _FixtureScope:
    root: Path
    database: Path
    image: Path
    root_identity: tuple[int, int]
    database_identity: tuple[int, int] | None = None


_SCOPE: ContextVar[_FixtureScope | None] = ContextVar("c05_bound_fixture", default=None)


def _database_paths(scope: _FixtureScope):
    return (scope.database, *(Path(f"{scope.database}{suffix}") for suffix in (
        "-wal", "-shm", "-journal", ".objects", ".archive")))


def _assert_database_custody(scope: _FixtureScope, *, fresh: bool):
    for path in _database_paths(scope):
        if path.is_symlink() or (fresh and path.exists()):
            raise ValueError("C05_BOUND_FIXTURE_DATABASE_NOT_PRIVATE")
        if path.exists():
            info = path.stat()
            is_directory = path in (Path(f"{scope.database}.objects"),
                                    Path(f"{scope.database}.archive"))
            if (info.st_uid != os.getuid() or info.st_dev != scope.root_identity[0]
                    or (not path.is_dir() if is_directory else
                        not path.is_file() or info.st_nlink != 1)):
                raise ValueError("C05_BOUND_FIXTURE_DATABASE_INVALID")
    identity = _identity(scope.database) if scope.database.exists() else None
    if scope.database_identity is not None and identity != scope.database_identity:
        raise ValueError("C05_BOUND_FIXTURE_DATABASE_CHANGED")
    scope.database_identity = identity


def _assert_bound_paths(scope: _FixtureScope, run_dir: Path | None = None, *,
                        fresh: bool = False):
    if (_bound_paths() != (scope.root, scope.database, scope.image)
            or _identity(scope.root) != scope.root_identity):
        raise ValueError("C05_BOUND_FIXTURE_ADMISSION_CHANGED")
    _assert_database_custody(scope, fresh=fresh)
    paths = (scope.root, scope.database)
    if run_dir is not None:
        if (run_dir.resolve() != run_dir or not run_dir.is_dir()
                or not run_dir.is_relative_to(scope.root) or run_dir == scope.root
                or tempfile.tempdir != str(scope.root)):
            raise ValueError("C05_BOUND_FIXTURE_RUN_INVALID")
        paths += (run_dir,)
    for path in paths:
        assert_headroom(path, reserve_gib=100.)


@contextmanager
def bounded_fixture_environment():
    """Admit fresh test custody and pin temporary paths before fixture operations."""
    if _SCOPE.get() is not None:
        raise ValueError("C05_BOUND_FIXTURE_ALREADY_ADMITTED")
    if not bounded_disk_configured():
        yield
        return
    root, database, image = _bound_paths()
    scope = _FixtureScope(root, database, image, _identity(root))
    _assert_bound_paths(scope, fresh=True)
    token = _SCOPE.set(scope)
    try:
        # Pin Python's temporary-directory selection; no fallback to host temp.
        with patch.object(tempfile, "tempdir", str(root)):
            yield
    finally:
        _SCOPE.reset(token)


@contextmanager
def fixture_publication_budget(run_dir: Path, *, ordinary_reserve_gib: float):
    """Use the admitted native bound law or the unchanged ordinary fixture."""
    scope = _SCOPE.get()
    if scope is not None:
        _assert_bound_paths(scope, run_dir)
        yield 100.
        return
    if bounded_disk_configured():
        raise ValueError("C05_BOUND_FIXTURE_ADMISSION_REQUIRED")
    with patch("bilqis_mlx.runtime.bamf_bundle.codec.assert_headroom", return_value=None):
        yield ordinary_reserve_gib
