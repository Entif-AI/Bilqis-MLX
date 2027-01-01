"""Required deterministic trainer-work contracts; no trainer sampling or updates."""
from __future__ import annotations
import os

_ROUTE_ADMISSION = "bilqis_mlx/runtime/tests/model/execution/microbatch/test_compiled_route_admission.py"
_ROUTE_NUMERICS = "bilqis_mlx/runtime/tests/model/execution/test_atlas_model_compile.py"
_BASELINE_REUSE = (
    "bilqis_mlx/runtime/tests/capability/factory/owner/comparable_baseline/"
    "test_accepted_baseline_snapshot.py"
)
_AUTONOMY = "bilqis_mlx/factory/tests/autonomy/test_planning.py"
_TEACHER = "bilqis_mlx/runtime/tests/teacher"
_HOW = f"{_TEACHER}/outcomes/test_incremental_replay.py"
_REJECTION = f"{_TEACHER}/priority/rejection_projection/test_priority_rejection_projection_state.py"
_CADENCE = f"{_TEACHER}/priority/cadence/test_active_grade_cadence_projection_store.py"
_EVENT_COUNT = "bilqis_mlx/runtime/tests/custody/data_plane/test_event_index_count.py"
_ROUTE_DEPENDENCY = ("bilqis_mlx/runtime/tests/model/execution/microbatch/test_route_dependency_index.py")
_BASELINE_COVERAGE = (
    "bilqis_mlx/runtime/tests/capability/factory/owner/comparable_baseline/"
    "test_baseline_coverage_lookup_work.py"
)

# Explicit node IDs make removal, accidental deselection, and omitted scales fail.
REQUIRED = (
    *(f"{_ROUTE_DEPENDENCY}::test_dependency_identity_and_edge_reads_are_linear_at_native_scales[{n}]"
      for n in (16, 32, 64)),
    *(f"{_ROUTE_DEPENDENCY}::test_route_evidence_order_reads_each_identity_once[{n}]"
      for n in (16, 32, 64)),
    *(f"{_ROUTE_DEPENDENCY}::test_invalid_causal_dependency_fails_closed[{kind}]"
      for kind in ("missing", "self", "future")),
    f"{_ROUTE_DEPENDENCY}::test_duplicate_causal_positions_fail_closed",
    f"{_ROUTE_DEPENDENCY}::test_indexed_causal_masks_preserve_native_trajectory_loss_and_gradients",
    *(f"{_ROUTE_ADMISSION}::test_unique_cold_key_metadata_is_bounded_independently_of_history[{n}]"
      for n in (128, 256, 512)),
    f"{_ROUTE_ADMISSION}::test_recent_admission_and_compiled_cache_have_independent_lru_lifecycles",
    f"{_ROUTE_NUMERICS}::test_cold_reentry_after_both_evictions_matches_uncompiled_loss_and_gradients",
    *(f"{_BASELINE_REUSE}::test_exact_warm_baseline_does_not_reparse_or_hash[{n}]"
      for n in (32, 128, 512)),
    f"{_AUTONOMY}::AutonomyPlannerTests::test_mastery_projection_verifies_release_once",
    f"{_HOW}::test_incremental_replay_reuses_only_unchanged_authenticated_prefix",
    *(f"{_HOW}::test_cursor_reads_only_new_rows_and_never_retains_a_receipt_copy[{n}]"
      for n in (64, 128, 256)),
    *(f"{_REJECTION}::test_portable_checkpoint_writes_are_amortized_and_cold_tail_is_recovered[{n}]"
      for n in (16, 32, 64)),
    f"{_REJECTION}::test_legacy_and_strict_checkpoint_persistence_stay_eager",
    *(f"{_CADENCE}::test_v3_migration_indexes_history_once_and_ignores_exact_delayed_duplicates[{n}]"
      for n in (16, 32, 64)),
    *(f"{_EVENT_COUNT}::test_event_index_refresh_work_is_independent_of_history[{n}]"
      for n in (128, 256, 512)),
    f"{_EVENT_COUNT}::test_cardinality_counts_only_distinct_valid_identifiers_and_rebuilds",
    f"{_EVENT_COUNT}::test_pre_count_database_hydrates_once_without_invalidating_projection",
    f"{_EVENT_COUNT}::test_tail_transaction_rolls_back_cardinality_with_frontier_and_index",
    *(f"{_BASELINE_COVERAGE}::test_baseline_coverage_identity_work_is_linear_in_history[{n}]"
      for n in (32, 128, 512)),
)

class RequiredContracts:
    """Require every named case to execute and pass, without skip/xfail credit."""

    def __init__(self):
        self.collected = set()
        self.passed = set()
        self.invalid = set()

    def pytest_collection_finish(self, session):
        self.collected = {item.nodeid for item in session.items}

    def pytest_runtest_logreport(self, report):
        if report.skipped or getattr(report, "wasxfail", None):
            self.invalid.add(report.nodeid)
        if report.when == "call" and report.passed:
            self.passed.add(report.nodeid)

    def complete(self):
        required = set(REQUIRED)
        return self.collected == self.passed == required and not self.invalid


def main():
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ.pop("PYTEST_ADDOPTS", None)
    os.environ.pop("PYTEST_PLUGINS", None)
    import pytest

    contracts = RequiredContracts()
    status = pytest.main([
        "-q", "--tb=short", "-o", "addopts=", "-p", "no:cacheprovider",
        *REQUIRED,
    ], plugins=[contracts])
    if status or not contracts.complete():
        print("TRAINER_COMPLEXITY_FAILED",
              f"required={len(REQUIRED)} passed={len(contracts.passed)}",
              f"skipped_or_xfailed={len(contracts.invalid)}")
        return 1
    print(f"TRAINER_COMPLEXITY_OK contracts={len(REQUIRED)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
