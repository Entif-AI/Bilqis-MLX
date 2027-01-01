"""Exact cold-profile groups for the measured expensive determinism module."""

from __future__ import annotations

from pathlib import Path


DETERMINISM_TEST = "lib/ithkuil/tests/test_skos_determinism.py"

# Observed five scheduled profiles: repeat-build 74–110s; other cases
# and shared setup 71–123s. Allocate ~20s of additional class setup
# to the independently scheduled repeat group. For ordinary files,
# one byte is approximately one millisecond of observed aggregate work.
_DETERMINISM_GROUPS = (
    ("repeat", 115_000, (
        "DeterminismTests.test_repeat_build_same_process_matches_literal_digest",
    )),
    ("remaining", 125_000, (
        "DeterminismTests.test_bundle_receipt_digest_mismatch_is_not_accepted",
        "DeterminismTests.test_fresh_processes_temp_dirs_and_hash_seeds_match",
        "DeterminismTests.test_reordered_csv_rows_and_columns_preserve_canonical_graph",
        "DeterminismTests.test_semantic_mutation_changes_digest_and_reports_first_delta",
        "DeterminismTests.test_unicode_heavy_graph_is_insertion_order_invariant",
        "TypedLexicalBundleTests.test_exact_typed_lexical_forms_survive_bundle_readback",
    )),
)


def _validated_groups() -> dict[str, tuple[str, ...]]:
    groups = {}
    all_cases = []
    for group, weight, cases in _DETERMINISM_GROUPS:
        if (not isinstance(group, str) or not group.isidentifier() or group in groups
                or type(weight) is not int or weight <= 0 or not cases
                or not all(isinstance(case, str) and case for case in cases)):
            raise ValueError("invalid semantic shard group declaration")
        groups[group] = cases
        all_cases.extend(cases)
    if not all_cases or len(set(all_cases)) != len(all_cases):
        raise ValueError("invalid semantic shard case declaration")
    return groups


def weighted_targets(root: Path, files: tuple[str, ...]) -> tuple[tuple[int, str], ...]:
    _validated_groups()
    targets = []
    for file in files:
        if file == DETERMINISM_TEST:
            targets.extend((weight, f"{file}::{group}")
                           for group, weight, _cases in _DETERMINISM_GROUPS)
        else:
            targets.append(((root / file).stat().st_size, file))
    return tuple(targets)


def resolve_targets(targets: tuple[str, ...]) -> tuple[tuple[str, ...], dict]:
    """Combine same-file groups before execution; prove the native case set at load."""
    if len(set(targets)) != len(targets):
        raise ValueError("duplicate semantic shard target")
    declared = _validated_groups()
    names = sorted(case for cases in declared.values() for case in cases)
    whole = set()
    selected = {}
    for target in targets:
        path, separator, group = target.partition("::")
        if not separator:
            whole.add(path)
        elif path == DETERMINISM_TEST and group in declared:
            selected.setdefault(path, []).extend(declared[group])
        else:
            raise ValueError(f"unknown semantic shard target: {target}")
    if whole.intersection(selected):
        raise ValueError("whole and split semantic shard targets overlap")
    selections = {
        path: {"expected": names, "selected": sorted(cases)}
        for path, cases in selected.items()
    }
    return tuple(sorted(whole | selected.keys())), selections
