"""Source-relative route memory; no cross-question statistics or new parameters."""
import mlx.core as mx
from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2


def route_memory(hidden, valid):
    """Strip the shared within-prefix activation before readout attention.

    Returns the raw centered states for anchors and RMS-normalized states
    for keys/values. Only visible positions enter the mean; padding cannot
    affect another question or its gradients.
    """
    mask = valid[..., None]
    count = mx.maximum(mx.sum(mask, axis=-2, keepdims=True), 1)
    mean = mx.sum(mx.where(mask, hidden, 0), axis=-2, keepdims=True) / count
    # A one-position prefix has no internal contrast to center.
    centered = mx.where(mask, hidden - mx.where(count > 1, mean, 0), 0)
    normalized = centered * mx.rsqrt(
        mx.mean(centered * centered, axis=-1, keepdims=True)
        + ModelTopologySpecV2.rms_norm_epsilon)
    return centered, normalized
