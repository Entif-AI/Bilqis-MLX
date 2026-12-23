"""Bounded, invocation-local indices over already approved source envelopes."""
from contextlib import contextmanager
from contextvars import ContextVar
import os

FLAG = "BILQIS_FRAME_SOURCE_INDEX"
_MAX_ENVELOPES = 4096
_ACTIVE = ContextVar("frame_source_lookup", default=None)


def source_lookup_enabled():
    return os.environ.get(FLAG) == "1"


def source_lookup_active():
    return _ACTIVE.get() is not None


@contextmanager
def source_lookup_scope():
    scope = _SourceIndices()
    token = _ACTIVE.set(scope)
    try:
        yield
    finally:
        _ACTIVE.reset(token)
        scope.projections.clear()


def projection_indices(projection):
    scope = _ACTIVE.get()
    return None if scope is None else scope.indices_for(projection)


class _SourceIndices:
    def __init__(self):
        self.projections = {}
        self.envelope_count = 0

    def indices_for(self, projection):
        key = id(projection)
        existing = self.projections.get(key)
        if existing is not None:
            return existing[1]
        envelopes = projection.envelopes
        if not envelopes or len(envelopes) > _MAX_ENVELOPES - self.envelope_count:
            return None  # Linear fallback, with no retained overflow entries.
        by_handle, by_occurrence = {}, {}
        for item in envelopes:
            by_handle.setdefault(item.frame_handle, item)
            occurrence = item.frame.occurrence_id
            by_occurrence[occurrence] = None if occurrence in by_occurrence else item
        indices = by_handle, by_occurrence
        # Retain the exact owner until scope exit, preventing identity reuse.
        self.projections[key] = projection, indices
        self.envelope_count += len(envelopes)
        return indices
