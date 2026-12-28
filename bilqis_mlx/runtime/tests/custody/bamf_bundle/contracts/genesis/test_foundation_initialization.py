"""Active semantic rows must be initialized before the first training visit."""
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.runtime.atlas_optimizer import AdamWStateTree
from bilqis_mlx.runtime.bamf_bundle.genesis.foundation import initialize_foundation_optimizer
from bilqis_mlx.runtime.model_topology_v2 import Initializer, ParameterGroup, ParameterSpec, ModelTopologySpecV2


def test_active_foundation_rows_are_distinct_and_inactive_rows_remain_zero():
    name = "identity.bank.0"
    spec = ParameterSpec(name, (ModelTopologySpecV2.semantic_bank_rows, 768), Initializer.IDENTITY_BANK,
                         ParameterGroup.IDENTITY_ROW_AGE, True)
    zero = mx.zeros(spec.shape)
    optimizer = AdamWStateTree({name: zero}, {name: zero}, {name: zero},
                               {name: mx.zeros((spec.shape[0],), dtype=mx.uint64)})
    entries = tuple(SimpleNamespace(active=i < 2, bank=0, row=i,
                                    semantic_id=f"semantic:{i}") for i in range(4))
    authority = SimpleNamespace(snapshot=SimpleNamespace(abi_entries=entries))
    with patch("bilqis_mlx.runtime.atlas_optimizer._create_unbound_bamf_optimizer",
               return_value=(optimizer, None, None)), patch(
                   "bilqis_mlx.runtime.model_topology_v2.expected_bamf_shapes",
                   return_value=(spec,)):
        first = initialize_foundation_optimizer(None, None, run_seed=42, authority=authority)
        second = initialize_foundation_optimizer(None, None, run_seed=42, authority=authority)
        other = initialize_foundation_optimizer(None, None, run_seed=43, authority=authority)
    bank = first.parameters[name]
    assert not bool(mx.array_equal(bank, other.parameters[name]))
    norms = mx.linalg.norm(bank[:2], axis=1)
    assert bool(mx.all(mx.abs(norms - 1) < 0.15))
    assert abs(float((bank[0] @ bank[1]) / (norms[0] * norms[1]))) < 0.15
    assert bool(mx.array_equal(bank, second.parameters[name]))
    assert not bool(mx.array_equal(bank[0], bank[1]))
    assert bool(mx.all(bank[:2] != 0))
    assert not bool(mx.any(bank[2:]))
    assert not bool(mx.any(first.m[name]))
    assert not bool(mx.any(first.v[name]))
    assert not bool(mx.any(first.update_counts[name]))
