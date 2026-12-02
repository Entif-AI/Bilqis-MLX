"""Public facade for exact failed-specimen replay."""

from .exact_replay.authority import (
    ExactMissAuthority,
    issue_exact_miss_authority,
    require_exact_miss_authority,
    validate_exact_miss_authority_record,
)
from .exact_replay.identity import (
    EXACT_MISS_SCHEMA,
    EXACT_REPLAY_ROLE,
    AcceptedParentExactMissCapture,
    capture_accepted_parent_exact_misses,
    require_accepted_parent_exact_miss_capture,
    validate_exact_miss_record,
)
from .exact_replay.materialization import materialize_exact_miss


__all__ = (
    "EXACT_MISS_SCHEMA", "EXACT_REPLAY_ROLE", "AcceptedParentExactMissCapture",
    "ExactMissAuthority", "capture_accepted_parent_exact_misses",
    "require_accepted_parent_exact_miss_capture", "validate_exact_miss_record",
    "issue_exact_miss_authority", "require_exact_miss_authority",
    "validate_exact_miss_authority_record", "materialize_exact_miss",
)
