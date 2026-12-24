"""Bounded ordinary-mode HOW projection; the authenticated journal owns truth."""
from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from threading import RLock

from bilqis_mlx.runtime.priority_rejection_projection import RejectionRows
from bilqis_mlx.runtime.state import _fingerprint
from .replay_fold import PORTABLE_TEACHER_AUTHORITY

_MAX_REPLAY_SNAPSHOTS = 4


def _compact(rows):
    return all(
        evidence.get(PORTABLE_TEACHER_AUTHORITY) is True
        and evidence.get("candidate_evidence") is None
        for _, _, _, _, evidence in rows)


@dataclass
class _Snapshot:
    cursor_token: object | None = None
    count: int = 0
    teacher: dict | None = None
    lock: object = field(default_factory=RLock, repr=False)

    def replay(self, base, rows, fold):
        with self.lock:
            warm = (self.teacher is not None
                    and self.cursor_token is rows.cursor_token
                    and self.count <= len(rows))
            start = self.count if warm else 0
            tail = rows[start:]
            if not _compact(tail):
                # Historical or strict custody must still be replayed in full.
                self.teacher = None
                self.cursor_token = None
                self.count = 0
                return fold(base, rows)
            if not warm or tail:
                # fold_rejections owns a private tree for every nonempty fold.
                self.teacher = fold(self.teacher if warm else base, tail)
                self.count = len(rows)
                self.cursor_token = rows.cursor_token
            return deepcopy(self.teacher)


@lru_cache(maxsize=_MAX_REPLAY_SNAPSHOTS)
def _snapshot(_binding):
    return _Snapshot()


def replay_ordinary(run_dir, cache, teacher, rows, fold):
    """Reuse a cursor only from the authenticated append-only projection.

    Reset, replacement, shortening and a new accepted base rebuild the fold.
    Unowned sequences and historical candidate evidence are replayed in full.
    No second copy of the receipt history is retained.
    """
    if (not rows or type(rows) is not RejectionRows or rows.cursor_token is None):
        return fold(teacher, rows)
    binding = (
        str(Path(run_dir).absolute()), cache.generation,
        cache.accepted_manifest_sha256, _fingerprint(teacher),
    )
    return _snapshot(binding).replay(teacher, rows, fold)
