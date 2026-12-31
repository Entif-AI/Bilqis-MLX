"""Versioned numerical readout contract for comparable outcome observations."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path


SCHEMA = "bilqis.bamf.readout-regime/v1"
_SHA256_HEX_LENGTH = hashlib.sha256().digest_size * 2
# Change the declared regime whenever candidate encoding or readout equations
# change. This is the current ADR-166/167 semantic, source-relative regime.
VERSION = "atlas-semantic-source-relative/v1"

# Readout implementation owners. A code change partitions observation regimes
# conservatively even when the declared semantic version was not changed.
_SOURCE_OWNERS = (
    "learning/atlas_readout/semantic_candidates.py",
    "learning/atlas_readout/causal_training.py",
    "learning/atlas_readout/plan.py",
    "learning/atlas_readout/parameters.py",
    "learning/atlas_readout/decoder/heads.py",
    "learning/atlas_readout/decoder/inputs.py",
    "learning/atlas_readout/decoder/math.py",
    "learning/atlas_readout/decoder/feedback.py",
    "learning/atlas_readout/decoder/execution.py",
    "learning/atlas_readout/decoder/prediction.py",
    "learning/atlas_readout/decoder/losses.py",
    "runtime/_model/backbone/microbatch/route_kernel.py",
    "runtime/_model/backbone/microbatch/route_loss.py",
    "runtime/_model/backbone/microbatch/route_evidence.py",
    "runtime/_model/backbone/microbatch/boolean_contrast.py",
    "source_adapters/_task_goals/answer_choice_task_goal.py",
)


def semantic_head_frozen() -> bool:
    """The existing output-only semantic-head diagnostic mode."""
    return os.environ.get("BILQIS_FROZEN_SEMANTIC_HEAD", "0") == "1"


def _digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def _digest_sources(package_root):
    return _digest({path: hashlib.sha256((package_root / path).read_bytes()).hexdigest()
                    for path in _SOURCE_OWNERS})


@lru_cache(maxsize=1)
def _readout_source_digest():
    # Source-bound authority is sampled once per process; never read code on
    # every candidate or relabel previous checkpoint evidence. Missing source
    # material leaves the observation unknown rather than blocking learning.
    try:
        return _digest_sources(Path(__file__).resolve().parents[1])
    except OSError:
        return None


def bind_readout_source():
    """Capture the source identity as the numerical readout owner loads."""
    _readout_source_digest()


def current_readout_regime() -> dict | None:
    """Describe observed readout source and mode, not prior checkpoint training."""
    source = _readout_source_digest()
    if source is None:
        return None
    body = {"schema": SCHEMA, "version": VERSION, "source_sha256": source,
            "semantic_head_frozen": semantic_head_frozen()}
    return {**body, "regime_sha256": _digest(body)}


def is_sha256(value) -> bool:
    return (isinstance(value, str) and len(value) == _SHA256_HEX_LENGTH
            and all(char in "0123456789abcdef" for char in value))


def readout_regime_id(record) -> str | None:
    """Historical absence or malformed identity is unknown, never backfilled."""
    if (not isinstance(record, dict)
            or set(record) != {"schema", "version", "source_sha256", "semantic_head_frozen", "regime_sha256"}
            or record["schema"] != SCHEMA
            or not isinstance(record["version"], str) or not record["version"]
            or type(record["semantic_head_frozen"]) is not bool
            or not is_sha256(record["source_sha256"])):
        return None
    body = {key: value for key, value in record.items() if key != "regime_sha256"}
    expected = _digest(body)
    return expected if record["regime_sha256"] == expected else None
