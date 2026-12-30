"""Whole replayable source draws for ordinary taught reference panels."""
from functools import lru_cache
import warnings

from bilqis_mlx.factory.adapters import instructional_panel_sizes as SIZES, covers_instruction as covers
from bilqis_mlx.runtime._factory_retention_support import C05_PROBE_EACH, _fresh_rows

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
