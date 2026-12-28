"""Verify same-size reference-primary substitution against real source authority."""
from types import SimpleNamespace as NS

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.source_batch_authority import (
    bind_reference_primary_rows, draw_bound_rows, require_bound_rows,
)


def _context():
    cap = "B.X"
    execution = NS(capability_id=cap, provider_id="fixture",
                   provider_implementation_sha256="a" * 64)
    release = NS(release_sha256="b" * 64, execution_plan=NS(capability_map={cap: execution}))
    return NS(release=release, require_capabilities=lambda _: None,
              draw_rows=lambda *, seed, capability, each: tuple(
                  {"id": f"{seed}:{i}", "capability": capability,
                   "gold": "TRUE" if i % 2 else "FALSE"} for i in range(each)))


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_full_panel_replaces_primary_rows_without_increasing_batch(seed):
    context = _context()
    direct, authority = draw_bound_rows(context, seed=seed, capability="B.X", each=32)
    panel, reference = draw_bound_rows(context, seed=0, capability="B.X", each=6)
    mixed, receipt, returned_seed = bind_reference_primary_rows(
        context, direct, authority, panel, reference)
    assert len(mixed) == len({r["id"] for r in mixed}) == 32
    assert set(r["id"] for r in panel) <= set(r["id"] for r in mixed)
    assert mixed[:6] == direct[:6]
    assert sum(r["gold"] == "TRUE" for r in mixed) == 16
    assert returned_seed == seed
    assert require_bound_rows(context, mixed, receipt) is receipt
    with pytest.raises(BilqisError):
        bind_reference_primary_rows(context, direct, authority, panel[::-1], reference)


def test_short_batch_preserves_original_taught_offer_when_panel_cannot_fit():
    context = _context()
    direct, authority = draw_bound_rows(context, seed=1, capability="B.X", each=8)
    panel, reference = draw_bound_rows(context, seed=0, capability="B.X", each=6)
    assert bind_reference_primary_rows(context, direct, authority, panel, reference) == (
        direct, authority, 1)
