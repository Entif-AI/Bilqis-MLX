"""Verify source-relative attention preserves per-question gradient signal."""
import mlx.core as mx
from bilqis_mlx.learning.atlas_readout.decoder.route_memory import route_memory


def test_route_memory_removes_shared_activation_without_batch_or_padding_leaks():
    a = mx.array([[1., 2., 3.], [4., 2., 1.]])
    b = mx.array([[1., 2., 3.], [1., 4., 2.]])
    shift = mx.array([30., -12., 8.])
    batch = mx.stack((mx.concatenate((a + shift, mx.ones((1, 3)) * 999)),
                      mx.concatenate((b - shift, mx.ones((1, 3)) * -999))))
    valid = mx.array([[True, True, False], [True, True, False]])
    centered, normalized = route_memory(batch, valid)
    for i, row in enumerate((a, b)):
        individual = route_memory(row, mx.array([True, True]))
        assert bool(mx.allclose(centered[i, :2], individual[0], atol=1e-5))
        assert bool(mx.allclose(normalized[i, :2], individual[1], atol=1e-5))
    assert not bool(mx.allclose(normalized[0], normalized[1]))
    assert not bool(mx.any(normalized[:, 2]))

    # Use a nonuniform positional weight; a sum of antisymmetric states
    # would deliberately cancel and would not exercise the gradient.
    def directed_loss(h):
        return mx.sum(route_memory(h, valid)[1][:, 0] * mx.array([1., 2., 4.]))
    grad = mx.grad(directed_loss)(batch)
    assert bool(mx.all(mx.isfinite(grad)))
    assert bool(mx.any(grad[:, :2] != 0))
    assert not bool(mx.any(grad[:, 2]))


def test_single_position_prefix_retains_semantic_content():
    hidden = mx.array([[1., 2., 3.]])
    centered, normalized = route_memory(hidden, mx.array([True]))
    assert bool(mx.array_equal(centered, hidden))
    assert bool(mx.any(normalized))
