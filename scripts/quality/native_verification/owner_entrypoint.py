"""Execute one canonical confined native owner witness."""
from __future__ import annotations

import os
import sys

from .owner_scopes import MICROBATCH_PROFILE, JOURNEY_PROFILE

JOURNEY_TARGET = (
    "bilqis_mlx/runtime/tests/operator/pre_neural/test_pre_neural_journey.py"
)


def main(argv=None) -> int:
    profile, *unexpected = list(sys.argv[1:] if argv is None else argv) or [""]
    if unexpected or profile not in (MICROBATCH_PROFILE, JOURNEY_PROFILE):
        return 2
    if os.environ.get("BILQIS_NATIVE_SAFETY_PROFILE") != profile:
        return 2
    from .safety_guard import enforce_if_scoped
    enforce_if_scoped()
    if profile == MICROBATCH_PROFILE:
        from bilqis_mlx.runtime.tests.batch.factory.training.native_microbatch_witness import main as witness
        return witness()
    from scripts.run_required_tests import main as required
    return required([JOURNEY_TARGET], exact_pass=True)


if __name__ == "__main__":
    raise SystemExit(main())
