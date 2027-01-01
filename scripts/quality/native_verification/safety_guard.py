"""Process-local fail-closed observation of excluded repository test imports/reads."""
from __future__ import annotations

import importlib.machinery
import os
from pathlib import Path
import sys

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
            self.refuse()
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None:
            self.refuse()
        origins = ([spec.origin] if spec.origin is not None else []) + list(
            spec.submodule_search_locations or ())
        if not origins or any(not Path(origin).resolve().is_relative_to(self.group)
                              for origin in origins):
            self.refuse()
        return spec


def enforce_if_scoped() -> None:
    global _ACTIVE
    if _ACTIVE or os.environ.get("BILQIS_NATIVE_SAFETY_PROFILE") != _PROFILE:
        return
    group = Path(os.environ["BILQIS_READINESS_SOURCE"]).resolve()
    original = Path(os.path.abspath(os.environ["BILQIS_NATIVE_SAFETY_ORIGINAL_SOURCE"]))
    checkout = Path(os.path.abspath(os.environ["GITHUB_WORKSPACE"]))
    marker = Path(os.environ["BILQIS_NATIVE_SAFETY_VIOLATION"])

    if (marker.parent != group.parent or marker.name != "bilqis-learning-safety-violation"
            or marker.is_symlink()):
        os._exit(94)

    def refuse():
        # A child can fail separately from the parent. Preserve a bounded marker
        # outside the executable projection even if a caller ignores its status.
        try:
            descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                 | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                os.write(descriptor, b"NATIVE_SAFETY_SCOPE_VIOLATION\n")
            finally:
                os.close(descriptor)
        finally:
            os._exit(94)

    if Path.cwd().resolve() != group or marker.parent != group.parent:
        refuse()
    forbidden = (original, checkout)
    for name, module in tuple(sys.modules.items()):
        if _project_module(name):
            if "tests" in name.split("."):
                refuse()
            origin = getattr(module, "__file__", None)
            if origin and not Path(origin).resolve().is_relative_to(group):
                refuse()
    sys.meta_path.insert(0, _ProductionModules(group, refuse))

    def audit(event, args):
        if event not in ("open", "os.listdir", "os.scandir", "glob.glob", "glob.glob/2") or not args:
            return
        raw = args[0]
        if not isinstance(raw, (str, bytes, os.PathLike)):
            return
        path = Path(os.path.abspath(os.fsdecode(raw)))
        if any(path.is_relative_to(item) for item in forbidden):
            refuse()
        if path.is_relative_to(group):
            relative = path.relative_to(group)
            if (_excluded(relative.as_posix(), SAFETY_PROFILE)
                    or ("tests" in relative.parts and event != "open")):
                refuse()

    sys.addaudithook(audit)
    _ACTIVE = True
