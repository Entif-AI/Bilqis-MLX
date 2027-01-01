"""Execute one canonical confined native owner witness."""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys

from .owner_scopes import MICROBATCH_PROFILE, JOURNEY_PROFILE, JOURNEY_BUILDER, BUILDER_PATH

JOURNEY_TARGET = (
    "bilqis_mlx/runtime/tests/operator/pre_neural/test_pre_neural_journey.py"
)


def main(argv=None) -> int:
    profile, *unexpected = list(sys.argv[1:] if argv is None else argv) or [""]
    if unexpected or profile not in (MICROBATCH_PROFILE, JOURNEY_PROFILE, JOURNEY_BUILDER):
        return 2
    expected = JOURNEY_PROFILE if profile == JOURNEY_BUILDER else profile
    if os.environ.get("BILQIS_NATIVE_SAFETY_PROFILE") != expected:
        return 2
    from .safety_guard import enforce_if_scoped
    enforce_if_scoped()
    if profile == JOURNEY_BUILDER:
        # Execute the exact original script, preserving its argv[0] and
        # script-directory import precedence after installing the guard.
        builder = Path.cwd() / BUILDER_PATH
        sys.argv[:] = [str(builder)]
        sys.path[:] = [str(builder.parent), *sys.path[1:]]
        runpy.run_path(str(builder), run_name="__main__")
        return 0
    if profile == MICROBATCH_PROFILE:
        from bilqis_mlx.runtime.tests.batch.factory.training.native_microbatch_witness import main as witness
        return witness()
    from scripts.run_required_tests import main as required
    return required([JOURNEY_TARGET], exact_pass=True)


if __name__ == "__main__":
    raise SystemExit(main())
