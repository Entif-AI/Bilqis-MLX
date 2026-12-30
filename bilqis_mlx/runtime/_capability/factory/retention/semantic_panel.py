"""Whole replayable source draws for ordinary taught reference panels."""
from collections import Counter
from functools import lru_cache
from types import MappingProxyType
import warnings

from bilqis_mlx.runtime._factory_retention_support import C05_PROBE_EACH, _fresh_rows

# The predicate and connective providers already stratify their six-row draws
# by world size and polarity, or by the complete outer operand truth table.
SIZES = MappingProxyType({"A.LINK": 8, "B.COMPOSITE": 8, "B.IDBOOLOPS": 12})
OPS = frozenset(("NOT", "AND", "OR", "XOR", "IMPLIES", "IFF"))


def covers(cap, rows):
    if cap == "A.LINK":
        directions = set()
        for row in rows:
            if row["gold"] == "TRUE":
                record = row["record"]
                a, b = (arg["name"] for arg in record["query"]["args"])
                directions.add((row["universe_size"], ["LINK", a, b] in record["world"]["facts"]))
        return directions == {(n, forward) for n in (3, 4) for forward in (True, False)}
    if cap == "B.IDBOOLOPS":
        return Counter(row["gold"] for row in rows) == dict.fromkeys(OPS, 2)
    if cap == "B.COMPOSITE":
        for width, count in ((2, 3), (3, 1)):
            group = [r for r in rows if r["composition_width"] == width]
            if (Counter(r["gold"] for r in group) != {"TRUE": count, "FALSE": count}
                    or {op for r in group for op in r["operators"]} != OPS):
                return False
    return True


@lru_cache(maxsize=32)
def _choice(release, cap, seed):
    # Cache a seed only. Never retain a run, graph, or source batch.
    return {}


def reference_draw(context, cap, seed, enabled):
    def draw(value, each):
        return _fresh_rows(context, (cap,), seed=value, training=((), ()),
                           require_independent=False, each=each)

    if not enabled or cap not in SIZES:
        return draw(seed, C05_PROBE_EACH)
    choice = _choice(context.release.release_sha256, cap, seed)
    if choice:
        return draw(choice["seed"], SIZES[cap])
    for offset in range(64):
        batch = draw((seed + offset) % (1 << 64), SIZES[cap])
        if covers(cap, batch.rows):
            choice["seed"] = batch.seed
            return batch
    warnings.warn(f"{cap}: incomplete semantic coverage, using the last replayable draw",
                  RuntimeWarning, stacklevel=2)
    choice["seed"] = batch.seed
    return batch
