from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.runtime.championship.checkpoint import (
    OptionalChampionshipCheckpointUnavailable,
)
import bilqis_mlx.runtime.bamf_operator._championship_adjudication as _championship_adjudication


class OptionalCheckpointTestCase(TestCase):
    def _adjudicate_with_missing_primary_incumbent(self, correct):
        capability = "A.MISSING_INCUMBENT"
        checkpoint_sha = "b" * 64
        epoch = {"active_roles": {
            capability: {"checkpoint": {"sha256": checkpoint_sha}},
        }}
        missing = OptionalChampionshipCheckpointUnavailable(
            checkpoint_sha256=checkpoint_sha,
            generation_locator="bamf-generations/5",
            optimizer_step=50,
            tensor_object_sha256="d" * 64,
        )
        seen = {}
        records = []

        def capture(*_args, **kwargs):
            seen.update(kwargs)
            return epoch

        with patch.object(
                _championship_adjudication, "_current_binding",
                return_value=object()), patch.object(
                _championship_adjudication, "assessment_exam",
                return_value={"scores": {capability: {
                    "correct": correct, "total": 12,
                }}}), patch.object(
                _championship_adjudication, "needed_incumbents",
                return_value=(checkpoint_sha,)), patch.object(
                _championship_adjudication, "_incumbent_binding",
                side_effect=missing), patch.object(
                _championship_adjudication, "_adjudicate_group",
                side_effect=capture):
            result = _championship_adjudication.adjudicate_measured_capability(
                Path("/synthetic/run"), object(), object(), object(),
                SimpleNamespace(release=object()), "atlas", epoch,
                {"A": (capability,)}, capability,
                SimpleNamespace(capability_groups=((capability, "A"),)),
                object(), "A", on_title_deferral=records.append)

        self.assertIs(result, epoch)
        return capability, seen, records
