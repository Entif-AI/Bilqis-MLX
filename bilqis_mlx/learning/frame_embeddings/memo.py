"""Experimental, invocation-local reuse of source-qualified frame projections."""
from contextlib import contextmanager
from contextvars import ContextVar
import os

from bilqis_mlx.semantics.atlas_features import _factor_overflow
from bilqis_mlx.semantics.context_eligibility import source_lookup_active

FLAG = "BILQIS_FRAME_FACTOR_MEMO"
_MAX_ENTRIES = 256
_ACTIVE = ContextVar("frame_factor_memo", default=None)


def enabled():
    return os.environ.get(FLAG) == "1"


def active_memo(parameters, features=None):
    memo = _ACTIVE.get()
    if memo is None or memo.parameters is not parameters:
        return None
    if features is not None and memo.features is not features:
        return None
    return memo


@contextmanager
def frame_factor_memo(parameters, features):
    """Never retain an MLX graph between compiled encoder invocations."""
    memo = _FrameFactorMemo(parameters, features)
    token = _ACTIVE.set(memo)
    try:
        yield memo
    finally:
        _ACTIVE.reset(token)
        memo.values.clear()
        memo.pending = None


class _FrameFactorMemo:
    def __init__(self, parameters, features):
        self.parameters = parameters
        self.features = features
        if source_lookup_active():
            _, self.roles, self.schemas = features.factor_indices
        else:
            self.roles = dict(features.role_map)
            self.schemas = dict(features.schema_map)
        self.values = {}
        self.pending = None

    def get(self, key, build):
        if key in self.values:
            return self.values[key]
        value = build()
        if len(self.values) < _MAX_ENTRIES:
            self.values[key] = value
        return value

    def child_coordinates(self, request):
        schema, role = request.schema_id, request.role_id
        if schema not in self.schemas or role not in self.roles:
            return None
        sr, rr = self.schemas[schema], self.roles[role]
        return (
            (sr, _factor_overflow("schema", schema)
             if sr == 0 and schema != "UNKNOWN" else None),
            (rr, _factor_overflow("role", role)
             if rr == 0 and role != "UNKNOWN" else None),
        )

    def child(self, request, build):
        # Callers first run the source/categorical checks, even on hits.
        return self.get(("child", request.role_id, tuple(request.child.type_ids)), build)

    def remember(self, factors, coordinates):
        # Single-use handoff; do not keep completed frame requests or tensors.
        self.pending = (factors, coordinates) if all(c is not None for c in coordinates) else None

    def projections(self, factors):
        pending, self.pending = self.pending, None
        if pending is None or pending[0] is not factors:
            return None
        coords = pending[1]
        schema = coords[0][0]
        roles = tuple(c[1] for c in coords)
        p = self.parameters
        q = self.get(("query", schema),
                     lambda: factors.schema128 @ p["frame.query_schema"].T)
        summary = self.get(("summary", schema, roles),
                           lambda: ((factors.schema128 + factors.mean_role128) / 2)
                           @ p["frame.project_summary"].T)
        return q, summary
