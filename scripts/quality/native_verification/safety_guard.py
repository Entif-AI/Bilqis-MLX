"""Process-local fail-closed observation of excluded repository test imports/reads."""
from __future__ import annotations

import fcntl
import importlib.machinery
import json
import os
from pathlib import Path
import stat
import sys
from functools import wraps

from ..verification_projection import SAFETY_PROFILE, _excluded


_PROFILE = SAFETY_PROFILE
_ACTIVE = False


def _project_module(name):
    return (name.split(".")[0] in ("bilqis_mlx", "scripts")
            or name=="lib" or name.startswith("lib.ithkuil"))


class _ProductionModules:
    def __init__(self, group, refuse):
        self.group = group
        self.refuse = refuse

    def find_spec(self, fullname, path=None, target=None):
        if not _project_module(fullname):
            return None
        if "tests" in fullname.split("."):
            self.refuse("test-module", fullname)
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None:
            self.refuse("unknown-project-module", fullname)
        origins = ([spec.origin] if spec.origin is not None else []) + list(
            spec.submodule_search_locations or ())
        if not origins or any(not Path(origin).resolve().is_relative_to(self.group)
                              for origin in origins):
            self.refuse("foreign-module-origin", fullname)
        return spec


def _import_resolution(relative):
    # Standard import resolution enumerates search directories, not arbitrary
    # recursive discovery. The project finder verifies the resolved origin.
    frame = sys._getframe(1)
    for _ in range(12):
        if frame is None:
            break
        module = frame.f_globals.get("__name__")
        if (module in ("_frozen_importlib_external", "importlib._bootstrap_external")
                and frame.f_code.co_name == "_fill_cache"):
            return True
        # rdflib's real import asks the standard library for distribution
        # metadata. Only the exact editable root's metadata scan is legitimate;
        # its installed/egg-info bytes are separately bound by the receipt.
        if (relative.as_posix()=="." and module=="importlib.metadata"
                and frame.f_code.co_name=="children"):
            return True
        frame = frame.f_back
    return False


class _SourceGuard:
    def __init__(self):
        self.group = Path(os.environ["BILQIS_READINESS_SOURCE"]).resolve()
        original = Path(os.path.abspath(os.environ["BILQIS_NATIVE_SAFETY_ORIGINAL_SOURCE"]))
        checkout = Path(os.path.abspath(os.environ["GITHUB_WORKSPACE"]))
        self.marker = Path(os.environ["BILQIS_NATIVE_SAFETY_VIOLATION"])
        self.forbidden = (original, checkout)
        self.original_lstat = os.lstat
        self.original_open = os.open
        if (self.marker.parent != self.group.parent
                or self.marker.name != "bilqis-learning-safety-violation"
                or self.marker.is_symlink()):
            os._exit(94)
        if Path.cwd().resolve() != self.group:
            self.refuse()
        self.blocked = self._blocked_directories()

    def refuse(self, reason="source-boundary", detail=""):
        # Child failures remain visible even if a caller ignores their exit.
        try:
            descriptor = self.original_open(self.marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                            | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                record = json.dumps({"reason": reason, "detail": detail[:240]},
                                    sort_keys=True).encode() + b"\n"
                os.write(descriptor, record)
            finally:
                os.close(descriptor)
        finally:
            os._exit(94)

    def _blocked_directories(self):
        try:
            blocked = frozenset(json.loads(os.environ["BILQIS_NATIVE_SAFETY_BLOCKED_DIRECTORIES"]))
            if "." not in blocked or any(Path(name).is_absolute() or ".." in Path(name).parts
                                         for name in blocked):
                self.refuse("invalid-directory-contract")
            return blocked
        except (ValueError, TypeError, KeyError):
            self.refuse("invalid-directory-contract")

    def _loaded_project_modules(self):
        for name, module in tuple(sys.modules.items()):
            if _project_module(name):
                if "tests" in name.split("."):
                    self.refuse("preloaded-test-module", name)
                origin = getattr(module, "__file__", None)
                if origin and not Path(origin).resolve().is_relative_to(self.group):
                    self.refuse("preloaded-foreign-module", name)

    def _descriptor_path(self, descriptor):
        # Darwin's descriptor paths close the relative openat and directory-fd
        # discovery gap. Pipe/socket descriptors cannot name repository files.
        try:
            info = os.fstat(descriptor)
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                return None
            value = fcntl.fcntl(descriptor, fcntl.F_GETPATH, b"\0" * 1024)
            return os.fsdecode(value.split(b"\0", 1)[0])
        except (AttributeError, OSError, TypeError):
            self.refuse("unknown-descriptor")

    def _absolute_path(self, raw, dir_fd):
        if type(raw) is int:
            name = self._descriptor_path(raw)
            return Path(os.path.abspath(name)) if name else None
        if not isinstance(raw, (str, bytes, os.PathLike)):
            return None
        name = os.fsdecode(raw)
        if dir_fd is not None and not os.path.isabs(name):
            parent = self._descriptor_path(dir_fd)
            if not parent:
                self.refuse("unknown-relative-descriptor")
            name = os.path.join(parent, name)
        return Path(os.path.abspath(name))

    def _check_relative(self, path, directory):
        relative = path.relative_to(self.group)
        if relative.as_posix() in self.blocked:
            if directory and not _import_resolution(relative):
                self.refuse("source-discovery", relative.as_posix())
            if not directory:
                try:
                    self.original_lstat(path)
                except OSError:
                    self.refuse("omitted-directory", relative.as_posix())
        if (_excluded(relative.as_posix(), SAFETY_PROFILE)
                or ("tests" in relative.parts and (directory or not path.suffix))):
            self.refuse("excluded-source-path", relative.as_posix())

    def check_path(self, raw, *, directory=False, dir_fd=None):
        path = self._absolute_path(raw, dir_fd)
        if path is None:
            return
        if any(path.is_relative_to(item) for item in self.forbidden):
            self.refuse("broader-source-read")
        if path.is_relative_to(self.group):
            self._check_relative(path, directory)

    def audit(self, event, args):
        if event in ("os.listdir", "os.scandir"):
            target = args[0] if args and args[0] is not None else "."
            self.check_path(target, directory=True)
        elif event in ("open", "glob.glob", "glob.glob/2") and args:
            self.check_path(args[0], directory=event != "open")

    def wrap(self, operation):
        @wraps(operation)
        def checked(path, *args, **kwargs):
            self.check_path(path, dir_fd=kwargs.get("dir_fd"))
            return operation(path, *args, **kwargs)
        return checked

    def install(self):
        self._loaded_project_modules()
        sys.meta_path.insert(0, _ProductionModules(self.group, self.refuse))
        # Existence checks can observe omitted inputs without audit events.
        for name in ("stat", "lstat", "access", "readlink", "open"):
            setattr(os, name, self.wrap(getattr(os, name)))
        sys.addaudithook(self.audit)


def enforce_if_scoped() -> None:
    global _ACTIVE
    if _ACTIVE or os.environ.get("BILQIS_NATIVE_SAFETY_PROFILE") != _PROFILE:
        return
    _SourceGuard().install()
    _ACTIVE = True
