"""Run an original native unittest/pytest command with a separate receipt witness."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest


RESULT_ENV = "BILQIS_NATIVE_RESULT_WITNESS"
RESULT_SCHEMA = "bilqis.native-required-result/v1"


def _write_witness(tests: int) -> None:
    path = os.environ.get(RESULT_ENV)
    if path:
        try:
            with Path(path).open("x", encoding="utf-8") as stream:
                json.dump({"schema": RESULT_SCHEMA, "tests": tests, "result": "PASS"}, stream)
        except OSError:
            print("VERIFICATION_NATIVE_RESULT_UNAVAILABLE", flush=True)


def _unittest(arguments) -> int:
    # Same default loader/runner and exit semantics as python -m unittest.
    timing = ["--durations", "0"] if sys.version_info >= (3, 12) else []
    result = unittest.main(module=None, argv=["unittest", *timing, *arguments], exit=False).result
    if (result.wasSuccessful() and result.testsRun > 0 and not result.skipped
            and not result.expectedFailures and not result.unexpectedSuccesses):
        _write_witness(result.testsRun)
    return 0 if result.wasSuccessful() else 1


class _PytestWitness:
    def __init__(self, top_level_report):
        self.top_level_report = top_level_report
        self.passed_calls = 0
        self.ineligible = False
        self.selected = 0

    def pytest_collectreport(self, report):
        if report.skipped or report.failed:
            self.ineligible = True

    def pytest_runtest_logreport(self, report):
        if report.skipped or report.failed or hasattr(report, "wasxfail"):
            self.ineligible = True
        # Pytest 9 also emits SubtestReport instances for individual
        # unittest subtests. They still disqualify on fail/skip/xfail above,
        # but only the actual top-level selected item counts toward coverage.
        if type(report) is self.top_level_report and report.when == "call" and report.passed:
            self.passed_calls += 1

    def pytest_deselected(self, items):
        if items:
            self.ineligible = True

    def pytest_sessionfinish(self, session, exitstatus):
        self.selected = session.testscollected


def _pytest(arguments) -> int:
    import pytest

    witness = _PytestWitness(pytest.TestReport)
    status = int(pytest.main(arguments, plugins=[witness]))
    if (status == 0 and not witness.ineligible and witness.selected > 0
            and witness.passed_calls == witness.selected):
        _write_witness(witness.selected)
    return status


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:2] == ["-m", "unittest"]:
        return _unittest(arguments[2:])
    if arguments[:2] == ["-m", "pytest"]:
        return _pytest(arguments[2:])
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
