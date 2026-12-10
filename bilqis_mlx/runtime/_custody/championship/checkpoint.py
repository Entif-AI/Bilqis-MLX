"""Typed availability facts for optional championship checkpoint custody."""
from __future__ import annotations


class OptionalChampionshipCheckpointUnavailable(Exception):
    """An authenticated active-title checkpoint has an absent tensor payload."""

    def __init__(
            self, *, checkpoint_sha256: str, generation_locator: str,
            optimizer_step: int, tensor_object_sha256: str,
            accepted_manifest_sha256: str | None = None,
            factory_semantic_graph_sha256: str | None = None,
            reason: str = "DATA_PLANE_OBJECT_MISSING"):
        self.checkpoint_sha256 = checkpoint_sha256
        self.generation_locator = generation_locator
        self.optimizer_step = optimizer_step
        self.tensor_object_sha256 = tensor_object_sha256
        self.accepted_manifest_sha256 = accepted_manifest_sha256
        self.factory_semantic_graph_sha256 = factory_semantic_graph_sha256
        self.reason = reason
        super().__init__(
            f"Optional championship checkpoint unavailable: {generation_locator} "
            f"({checkpoint_sha256}); missing tensor object {tensor_object_sha256}"
        )

    def as_record(
            self, *, capability: str | None = None,
            consequence: str = "optional_championship_checkpoint_unavailable") -> dict:
        return {
            "capability": capability,
            "checkpoint_sha256": self.checkpoint_sha256,
            "generation_locator": self.generation_locator,
            "optimizer_step": self.optimizer_step,
            "tensor_object_sha256": self.tensor_object_sha256,
            "reason": self.reason,
            "consequence": consequence,
        }
