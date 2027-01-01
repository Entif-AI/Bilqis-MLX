"""The asserted input owners for confined native predicates.

A scope declaration is not sufficient to reuse a receipt: execution must
also pass the independent source, installation and observation boundary.
"""
from __future__ import annotations

from types import MappingProxyType

MICROBATCH_PROFILE = "native-microbatch-clone-isolated/v1"
JOURNEY_PROFILE = "bamf-readiness-journey-isolated/v1"

_CLONE = "bilqis_mlx/runtime/_custody/bamf_bundle/publication/clone"
_ACCEPTED_TESTS = "bilqis_mlx/runtime/tests/custody/bamf_bundle/authority/accepted_authority"
_PRIVATE_HISTORY = (
    "c09_history.py", "cadence_history.py", "event_lineage.py",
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
    if path in PRIVATE_TEST_FILES or (
            path.endswith(".py") and
            any(path.startswith(directory + "/") for directory in PRIVATE_TEST_DIRS)):
        return True
    return profile == MICROBATCH_PROFILE and path in PRIVATE_HISTORY_FILES
