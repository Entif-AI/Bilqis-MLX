"""The asserted input owners for confined native predicates.

A scope declaration is not sufficient to reuse a receipt: execution must
also pass the independent source, installation and observation boundary.
"""
from __future__ import annotations

from types import MappingProxyType

MICROBATCH_PROFILE = "native-microbatch-clone-isolated/v1"
JOURNEY_PROFILE = "bamf-readiness-journey-isolated/v1"
JOURNEY_BUILDER = "journey-frontier-builder"
BUILDER_PATH = "lib/ithkuil/src/build_curriculum_frontier.py"
OWNER_ENTRYPOINT = "scripts.quality.native_verification.owner_entrypoint"

_CLONE = "bilqis_mlx/runtime/_custody/bamf_bundle/publication/clone"
_STUDY = "bilqis_mlx/runtime/_custody/bamf_bundle/publication/study"
_ACCEPTED_TESTS = "bilqis_mlx/runtime/tests/custody/bamf_bundle/authority/accepted_authority"
_PRIVATE_HISTORY = (
    "c09_history.py", "cadence_history.py", "event_lineage.py",
    "cadence/__init__.py", "cadence/initial_source.py",
    "historical_feature_factory.py", "historical_payload.py",
    "normal_stop_history.py", "perfect_skip_source.py", "rejection_history.py",
    "destination/authority.py", "destination/qualification.py",
    "destination/staging.py",
)
_CLONE_TEST_FILES = ("test_clone_census.py", "test_clone_payload.py", "test_clone_stage.py")
_PRIVATE_TEST_DIRS = ("clone_advanced", "study")
PRIVATE_TEST_FILES = tuple(f"{_ACCEPTED_TESTS}/{name}" for name in _CLONE_TEST_FILES)
PRIVATE_TEST_DIRS = tuple(f"{_ACCEPTED_TESTS}/{name}" for name in _PRIVATE_TEST_DIRS)
PRIVATE_HISTORY_FILES = tuple(f"{_CLONE}/{name}" for name in _PRIVATE_HISTORY)
PRIVATE_STUDY_FILES = tuple(f"{_STUDY}/{name}.py" for name in (
    "qualification", "readonly_qualification", "readonly_semantic", "readonly_source",
    "readonly_stage", "readonly_target", "source", "staging", "target_margin",
    "transfer_descriptor",
))
PRIVATE_STUDY_DIRS = (f"{_STUDY}/learning", f"{_STUDY}/panel")
NONEXECUTED_OWNER_DOCS = (
    "docs/specifications/bamf_run_scoped_checkpoint_clone.md",
    "docs/specifications/nonpublishing_candidate_study.md",
    "scripts/quality/ci_checks.sh",
)
UNRELATED_TEST_DIRS = ("scripts/tests", "lib/ithkuil/tests")

OWNER_PROFILES = (MICROBATCH_PROFILE, JOURNEY_PROFILE)
OWNER_CHECKS = MappingProxyType({
    MICROBATCH_PROFILE: "native-microbatch",
    JOURNEY_PROFILE: "bamf-readiness-journey",
})
OWNER_NAMES = MappingProxyType({
    MICROBATCH_PROFILE: "bilqis-native-microbatch",
    JOURNEY_PROFILE: "bilqis-readiness-journey",
})


def marker_name(profile: str) -> str:
    return OWNER_NAMES[profile] + "-violation"


def projection_name(profile: str) -> str:
    return OWNER_NAMES[profile] + "-source"


def omitted_owner_path(path: str, profile: str) -> bool:
    if profile not in OWNER_PROFILES:
        return False
    if path in (*PRIVATE_TEST_FILES, *PRIVATE_HISTORY_FILES, *PRIVATE_STUDY_FILES,
                *NONEXECUTED_OWNER_DOCS):
        return True
    other_owner = ("bilqis_mlx/runtime/tests/operator/pre_neural"
                   if profile == MICROBATCH_PROFILE else
                   "bilqis_mlx/runtime/tests/batch/factory")
    return path.endswith(".py") and any(
        path.startswith(directory + "/") for directory in (
            *PRIVATE_TEST_DIRS, *PRIVATE_STUDY_DIRS, *UNRELATED_TEST_DIRS, other_owner))
