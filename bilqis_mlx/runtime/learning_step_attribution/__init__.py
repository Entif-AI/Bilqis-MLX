"""Explicit owner-configured diagnostic profile, never curriculum dispatch."""
from dataclasses import dataclass


@dataclass(frozen=True)
class AttributionProfile:
    flag: str
    capability_id: str
    case_count: int
    schema: str


PROFILE = AttributionProfile("BILQIS_BNOT_STEP_ATTRIBUTION", "B.NOT", 6,
                             "bilqis.trainer.bnot-first-step-attribution/v1")
