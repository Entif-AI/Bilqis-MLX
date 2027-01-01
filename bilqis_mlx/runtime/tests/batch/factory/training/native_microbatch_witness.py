"""Required exact mounted native microbatch witness for CI receipt reuse."""
import importlib
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

TARGET = (
    "bilqis_mlx.runtime.tests.batch.factory.training.test_factory_training_microbatch."
    "FactoryTrainingMicrobatchTests.test_b_and_exact_row_owner_executes_as_one_vectorized_microbatch"
)


def run_exact_suite(suite, *, stream=None) -> int:
    if suite.countTestCases() != 1:
        print("NATIVE_MICROBATCH_REQUIRED_COUNT_INVALID", file=stream or sys.stderr)
        return 1
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    if (result.testsRun != 1 or not result.wasSuccessful()
            or result.skipped or result.expectedFailures or result.unexpectedSuccesses):
        print("NATIVE_MICROBATCH_REQUIRED_PASS_MISSING", file=stream or sys.stderr)
        return 1
    return 0


def _local_module(module, root: Path) -> bool:
    origin = getattr(module, "__file__", None)
    return origin is not None and Path(origin).resolve().is_relative_to(root)


def _local_imports(root: Path) -> bool:
    for name, module in tuple(sys.modules.items()):
        if name == "bilqis_mlx" or name.startswith(("bilqis_mlx.", "lib.ithkuil.", "scripts.")):
            if getattr(module, "__file__", None) is not None and not _local_module(module, root):
                return False
    return True


def main() -> int:
    root = Path.cwd().resolve()
    bootstrap = importlib.import_module("bilqis_mlx.bootstrap_assets")
    manifest = bootstrap.ATLAS_MANIFEST.resolve()
    if (not Path(__file__).resolve().is_relative_to(root)
            or not _local_module(bootstrap, root)
            or not manifest.is_relative_to(root / "bilqis_mlx/bootstrap_assets")
            or not manifest.is_file()):
        print("NATIVE_MICROBATCH_SOURCE_INVALID", file=sys.stderr)
        return 1
    with patch.dict(os.environ, {"BILQIS_A01_ATLAS_BUNDLE": str(manifest.parent)}):
        module = importlib.import_module(TARGET.rsplit(".", 2)[0])
        if not _local_module(module, root) or not _local_imports(root):
            print("NATIVE_MICROBATCH_IMPORT_SOURCE_INVALID", file=sys.stderr)
            return 1
        result = run_exact_suite(unittest.defaultTestLoader.loadTestsFromName(TARGET))
    return result if _local_imports(root) else 1


if __name__ == "__main__":
    raise SystemExit(main())
