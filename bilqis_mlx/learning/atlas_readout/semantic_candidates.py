"""Fixed, typed candidate features. Source handles remain routing identities."""
from functools import lru_cache
import math

import mlx.core as mx
import numpy as np

from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2

_WIDTH = ModelTopologySpecV2.width
_BOOLEAN_OPERATORS = ("NOT", "AND", "OR", "XOR", "IMPLIES", "IFF")


def literal_candidate_key(typed):
    value = typed.value
    if typed.type_name == "Boolean" and type(value) is bool:
        return "Boolean", "TRUE" if value else "FALSE"
    if typed.type_name == "Number" and type(value) is int:
        handle = typed.source_handle or ""
        if handle.startswith("source:c13:") and ":duration:" in handle:
            actor, ordinal = handle.rsplit(":", 2)[-2:]
            return "EpisodeDuration", f"{actor}:{ordinal}:{value}"
        return "Number", str(value)
    if typed.type_name == "OperatorId" and type(value) is str:
        return "OperatorId", value
    return None


@lru_cache(maxsize=64)
def _host_vector(key):
    """At most 192 KiB of FP32 features, never checkpoint or graph tensors."""
    kind, value = key
    result = np.zeros(_WIDTH, dtype=np.float32)
    if kind == "Boolean":
        result[:64] = 1 if value == "TRUE" else -1
    elif kind == "OperatorId" and value in _BOOLEAN_OPERATORS:
        start = 64 + 64 * _BOOLEAN_OPERATORS.index(value)
        result[start:start + 64] = 1
    elif kind in ("Number", "EpisodeDuration"):
        if kind == "EpisodeDuration":
            actor, ordinal, value = value.split(":", 2)
            # Preserve the stable actor/temporal role, even for equal durations.
            if actor in ("A", "B", "C") and ordinal in ("0", "1"):
                start = 64 + 64 * (2 * ("A", "B", "C").index(actor) + int(ordinal))
                result[start:start + 64] = 1
        number = int(value)
        result[448] = -1 if number < 0 else 1
        bits = bin(abs(number))[2:]
        for index, bit in enumerate(reversed(bits[-(_WIDTH - 450):])):
            result[450 + index] = 1 if bit == "1" else -1
        result[449] = math.log2(1 + abs(number).bit_length())
    else:
        # Stable textual operator identifiers, not specimen-specific hashes.
        raw = value.encode("utf-8")
        result[64] = 1
        for index, bit in enumerate(np.unpackbits(
                np.frombuffer(raw[:(_WIDTH - 65) // 8], dtype=np.uint8))):
            result[65 + index] = 1 if bit else -1
    # Preserve the approximate norm of the previous structural vectors.
    result /= math.sqrt(3 * float(np.dot(result, result)))
    result.flags.writeable = False
    return result


def semantic_candidate_vector(key):
    return mx.array(_host_vector(key), dtype=mx.float32)
