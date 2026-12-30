"""Historical readout projects the visible states without prefix centering."""
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.learning.atlas_readout.decoder import math as decoder


def test_shared_signal_survives_projection_and_padding_is_excluded():
    memory = SimpleNamespace(hidden=mx.array([[2., 3.], [2., 3.], [99., 99.]]),
                             compiled=SimpleNamespace(positions=(0, 1)))
    params = {"readout.key": mx.eye(2), "readout.value": 2 * mx.eye(2)}
    with patch.object(decoder, "validate_parameters"):
        result = decoder.prepare_memory(memory, params, None)
    assert result.keys.tolist() == [[2., 3.], [2., 3.]]
    assert result.values.tolist() == [[4., 6.], [4., 6.]]
