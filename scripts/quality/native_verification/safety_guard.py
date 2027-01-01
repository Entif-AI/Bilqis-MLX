"""Process-local fail-closed observation of excluded repository test imports/reads."""
from __future__ import annotations

import fcntl
import importlib.machinery
import json
import os
from pathlib import Path
import stat
import shutil
import subprocess
import sys
import tempfile
from functools import wraps

from ..verification_projection import SAFETY_PROFILE, _excluded
from .owner_scopes import (OWNER_PROFILES, JOURNEY_PROFILE, JOURNEY_BUILDER, BUILDER_PATH,
                           OWNER_ENTRYPOINT, marker_name)


_PROFILE = SAFETY_PROFILE
_ACTIVE = False


def _project_module(name):
    return (name.split(".")[0] in ("bilqis_mlx", "scripts")
            or name=="lib" or name.startswith("lib.ithkuil"))


class _ProductionModules:
    def __init__(self, group, refuse, profile=SAFETY_PROFILE):
        self.group = group
        self.refuse = refuse
        self.profile = profile

    def find_spec(self, fullname, path=None, target=None):
        if not _project_module(fullname):
            return None
        if self.profile == SAFETY_PROFILE and "tests" in fullname.split("."):
            self.refuse("test-module", fullname)
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None:
            self.refuse("unknown-project-module", fullname)
        origins = ([spec.origin] if spec.origin is not None else []) + list(
            spec.submodule_search_locations or ())
        if not origins or any(not Path(origin).resolve().is_relative_to(self.group)
                              for origin in origins):
            self.refuse("foreign-module-origin", fullname)
        if any(_excluded(Path(origin).resolve().relative_to(self.group).as_posix(), self.profile)
               for origin in origins):
            self.refuse("excluded-module-origin", fullname)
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
        self.profile = os.environ["BILQIS_NATIVE_SAFETY_PROFILE"]
        self.group = Path(os.environ["BILQIS_READINESS_SOURCE"]).resolve()
        original = Path(os.path.abspath(os.environ["BILQIS_NATIVE_SAFETY_ORIGINAL_SOURCE"]))
        checkout = Path(os.path.abspath(os.environ["GITHUB_WORKSPACE"]))
        self.marker = Path(os.environ["BILQIS_NATIVE_SAFETY_VIOLATION"])
        self.forbidden = (original, checkout)
        self.original_lstat = os.lstat
        self.original_open = os.open
        marker = ("bilqis-learning-safety-violation" if self.profile == SAFETY_PROFILE
                  else marker_name(self.profile))
        if (self.marker.parent != self.group.parent
                or self.marker.name != marker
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
                if self.profile == SAFETY_PROFILE and "tests" in name.split("."):
                    self.refuse("preloaded-test-module", name)
                origin = getattr(module, "__file__", None)
                if origin:
                    path = Path(origin).resolve()
                    if not path.is_relative_to(self.group):
                        self.refuse("preloaded-foreign-module", name)
                    if _excluded(path.relative_to(self.group).as_posix(), self.profile):
                        self.refuse("preloaded-excluded-module", name)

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
        if (_excluded(relative.as_posix(), self.profile)
                or (self.profile == SAFETY_PROFILE and "tests" in relative.parts
                    and (directory or not path.suffix))):
            self.refuse("excluded-source-path", relative.as_posix())

    def check_path(self, raw, *, directory=False, dir_fd=None):
        path = self._absolute_path(raw, dir_fd)
        if path is None:
            return
        if any(path.is_relative_to(item) for item in self.forbidden):
            self.refuse("broader-source-read")
        if path.is_relative_to(self.group):
            self._check_relative(path, directory)

    def _builder_environment_current(self, env):
        if env is None:
            env = os.environ
        keys = ("BILQIS_READINESS_SOURCE", "BILQIS_NATIVE_SAFETY_PROFILE",
                "BILQIS_NATIVE_SAFETY_ORIGINAL_SOURCE", "BILQIS_NATIVE_SAFETY_VIOLATION",
                "BILQIS_NATIVE_SAFETY_BLOCKED_DIRECTORIES", "GITHUB_WORKSPACE",
                "GIT_DIR", "GIT_WORK_TREE")
        if any(env.get(key) != os.environ.get(key) for key in keys):
            return False
        if any(env.get(key) for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE")):
            return False
        output = env.get("BILQIS_CURRICULUM_FRONTIER_OUT")
        if not output or not Path(output).is_absolute():
            return False
        target = Path(output).resolve()
        return (target.is_relative_to(Path(tempfile.gettempdir()).resolve())
                and not any(target.is_relative_to(path) for path in (*self.forbidden, self.group)))

    def _guarded_builder_argv(self):
        return (sys.executable, "-B", "-m", OWNER_ENTRYPOINT, JOURNEY_BUILDER)

    def _owner_child(self, executable, argv, environment, cwd=None):
        # New owner scopes do not allow arbitrary uninstrumented interpreters
        # to observe absent source. The only admitted external child reads are
        # native OS resource facts; the journey's exact source builder is
        # explicitly re-entered with this guard active.
        command = tuple(os.fsdecode(item) for item in argv) if isinstance(argv, (list, tuple)) else ()
        name = os.fsdecode(executable) if isinstance(executable, (str, bytes, os.PathLike)) else ""
        if (self.profile == JOURNEY_PROFILE and name == sys.executable
                and command == self._guarded_builder_argv()
                and (cwd is None or Path(cwd).resolve() == self.group)
                and self._builder_environment_current(environment)):
            return
        path = (environment or os.environ).get("PATH")
        if ((name == "/usr/bin/hdiutil" and command == (name, "info", "-plist"))
                or (name in ("ps", "/bin/ps") and command == (name, "-axo", "pid=,ppid=")
                    and shutil.which(name, path=path) == "/bin/ps")):
            return
        self.refuse("unqualified-owner-child")

    def _wrap_owner_builder(self):
        original = subprocess.Popen.__init__

        @wraps(original)
        def guarded(process, args, *positional, **kwargs):
            original_argv = (sys.executable, str(self.group / BUILDER_PATH))
            if isinstance(args, (list, tuple)) and tuple(args) == original_argv:
                # Preserve the actual production caller and all process
                # arguments, substituting only the guarded interpreter entry.
                if (positional or kwargs.get("shell") or kwargs.get("executable")
                        or (kwargs.get("cwd") is not None
                            and Path(kwargs["cwd"]).resolve() != self.group)
                        or not self._builder_environment_current(kwargs.get("env"))):
                    self.refuse("unqualified-owner-builder")
                args = list(self._guarded_builder_argv())
            return original(process, args, *positional, **kwargs)
        subprocess.Popen.__init__ = guarded

    def audit(self, event, args):
        if self.profile in OWNER_PROFILES:
            if event == "subprocess.Popen":
                self._owner_child(args[0], args[1], args[3], args[2])
            elif event == "os.posix_spawn":
                self._owner_child(args[0], args[1], args[2])
            elif event in ("os.exec", "os.fork", "os.forkpty", "os.system"):
                self.refuse("unqualified-owner-child")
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
        sys.meta_path.insert(0, _ProductionModules(self.group, self.refuse, self.profile))
        # Existence checks can observe omitted inputs without audit events.
        for name in ("stat", "lstat", "access", "readlink", "open"):
            setattr(os, name, self.wrap(getattr(os, name)))
        sys.addaudithook(self.audit)
        if self.profile == JOURNEY_PROFILE:
            self._wrap_owner_builder()


def enforce_if_scoped() -> None:
    global _ACTIVE
    if _ACTIVE or os.environ.get("BILQIS_NATIVE_SAFETY_PROFILE") not in (_PROFILE, *OWNER_PROFILES):
        return
    _SourceGuard().install()
    _ACTIVE = True
