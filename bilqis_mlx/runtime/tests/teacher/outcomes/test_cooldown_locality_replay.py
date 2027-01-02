"""Compact teacher replay preserves the original and corrected cooldown rules."""
from copy import deepcopy
import random
from types import SimpleNamespace as NS
import unittest

from bilqis_mlx.compatibility import historical_teacher_policy as engine
from bilqis_mlx.learning._learning_experiment_decision import VERSION
from bilqis_mlx.learning._teacher_breeding.mutation import (
    LOCALITY_WEIGHTED_CHALLENGER_REPLAY_POLICY, WEIGHTED_CHALLENGER_REPLAY_POLICY,
)
from bilqis_mlx.learning.learning_experiment import Settings
from bilqis_mlx.learning.teacher_breeding import selection_population
from bilqis_mlx.learning.teacher_strategy_population import (
    BAMF_SUCCESSOR_SELECTION, TARGET_FAILURE_CHECKPOINT_RETIREMENT_POLICY,
    effective_policy_key, record_checkpoint_policy_outcome,
)
from bilqis_mlx.runtime import state
from bilqis_mlx.runtime.outcomes import replay
from bilqis_mlx.runtime.outcomes.issuance import context_for_selection
from bilqis_mlx.runtime.outcomes.observations import apply_outcome
from bilqis_mlx.runtime.teacher_policy_selection import select_visit_policy
from bilqis_mlx.runtime.tests.teacher.outcomes.test_outcome_credit import teacher_fixture, outcome


_CAP = "B.NOT"
_SCOPE = "factory/foundation"
_CONTEXT = _CAP + "|MAIN|" + _SCOPE
_CHECKPOINT = "a" * 64
# Read-only pre-repair execution of the weighted-v1 selector on this frozen
# synthetic teacher. The compact original contains no selected-teacher object.
_OLD_PARENT = "c06e88e40f37c2b8ba3d4782d842e4165a4b20151c10e66e846642caa24d64b5"
_OLD_SELECTED = "485cee27f48477aebb75e52f84c3a8b82c90e6140f0a406961741bb66ad0d7e9"
_OLD_KEY = "882cf944a2aa"
_OLD_POLICY_ITEMS = (("lr", .00004), ("old", 4), ("preview", 0), ("depth", 4),
                     ("contrast", 0.), ("distill", 0.))


def _teacher():
    teacher = teacher_fixture()
    teacher["selection_contract"] = BAMF_SUCCESSOR_SELECTION
    teacher["strategies"]["foreign"] = {**teacher["strategies"]["policy"], "lr": .00004}
    teacher["strategies"]["safe"] = {**teacher["strategies"]["policy"], "lr": .00030, "old": 12}
    for key in ("foreign", "safe"):
        teacher["global_stats"][key] = engine._stats()
    teacher["events"] = 12
    for key in ("policy", "safe"):
        teacher["global_stats"][key].update(trials=5, reward_sum=1., reward_ema=.2, latest=.2)
    teacher["global_stats"]["foreign"].update(trials=2, reward_sum=.5, reward_ema=.25, latest=.25)
    effective = {key: effective_policy_key(policy) for key, policy in teacher["strategies"].items()}
    channel = {"version": VERSION, "negative_archetypes": [], "events": 12, "contexts": {
        _CONTEXT: {
            "policy": {"trials": 2, "retained": 0, "reward_sum": -1., "unsafe": 2,
                       "latest": -.5, "no_target_gain_streak": 2},
            "foreign": {"trials": 2, "retained": 1, "reward_sum": .5, "unsafe": 1,
                        "latest": .25, "no_target_gain_streak": 0},
        }}, "live_effective_strategies": list(effective.values()), "strategy_births": {
        effective["foreign"]: {"origin_capability": "B.AND", "origin_grade": "B",
            "curriculum_scope": _SCOPE, "birth_event": 11, "proven_retained": False}},
        "capability_stagnation": {_CAP + "|" + _SCOPE: {"rejection_streak": 8,
            "no_target_gain_streak": 2, "attempts_since_retained": 8,
            "total_rejections": 9, "total_retained": 1}}}
    teacher["causal_experiment"] = channel
    for _ in range(2):
        record_checkpoint_policy_outcome(channel, _CONTEXT, effective["policy"], _CHECKPOINT,
            no_target_gain=True, target_failure=True, target_positive=False, retained=False)
    return teacher


def _context_fields():
    return {"grade": "B", "phase": "MAIN", "curriculum_scope": _SCOPE,
            "rubric_sha256": "d" * 64, "factory_release_sha256": "f" * 64}


def _compact(teacher, key, policy, teacher_digest, context):
    receipt = outcome(teacher, 13, capability=_CAP, grade="B")
    receipt.pop("selected_teacher")
    receipt["teacher_visit"].update(policy_key=key, selection_seed=1, student_sha256=_CHECKPOINT)
    receipt["context"].update(context)
    receipt["selected_policy"] = deepcopy(policy)
    receipt["effective_policy_key"] = effective_policy_key(policy)
    receipt["selected_teacher_sha256"] = teacher_digest
    return _reseal(receipt)


def _reseal(receipt):
    receipt["outcome_sha256"] = state._fingerprint({name: value for name, value in receipt.items()
                                                   if name != "outcome_sha256"})
    return receipt


class CooldownLocalityReplayTests(unittest.TestCase):
    def test_original_weighted_receipt_and_untagged_compatibility_are_exact(self):
        teacher = _teacher()
        self.assertEqual(state._fingerprint(teacher), _OLD_PARENT)
        context = {**_context_fields(), "diagnostics": {"warnings": [],
            "unresolved_misses": False, "champion_candidates": False,
            "rejection_pressure": True, "dominant_rejection_reason": None},
            "diagnostic_context_key": "dfa60ed29b312e03", "total_capabilities": 21,
            "checkpoint_retirement_policy": TARGET_FAILURE_CHECKPOINT_RETIREMENT_POLICY,
            "challenger_replay_policy": WEIGHTED_CHALLENGER_REPLAY_POLICY}
        old_policy = dict(_OLD_POLICY_ITEMS)
        old = _compact(teacher, _OLD_KEY, old_policy, _OLD_SELECTED, context)
        self.assertEqual(old["outcome_sha256"],
                         "7ac919f2038c7e469154a65a20ccbee2080ed3d18c78f84ebe6c7d4fddf1f0d8")
        for version in (WEIGHTED_CHALLENGER_REPLAY_POLICY, None):
            original = deepcopy(old)
            if version is None:
                original["context"].pop("challenger_replay_policy")
            recovered = replay._recover_selected_teacher("unused", teacher, _reseal(original))
            self.assertEqual(state._fingerprint(recovered), _OLD_SELECTED)
            self.assertEqual(recovered["strategies"][_OLD_KEY], old_policy)
            credited = apply_outcome(teacher, original, selected_teacher_override=recovered)
            self.assertEqual(credited["global_stats"][_OLD_KEY]["trials"], 1)
            self.assertEqual(apply_outcome(credited, original), credited)
        for wrong in (LOCALITY_WEIGHTED_CHALLENGER_REPLAY_POLICY, "unrecognized"):
            modified = deepcopy(old)
            modified["context"]["challenger_replay_policy"] = wrong
            with self.assertRaises(replay.UnreplayableTeacherSelection):
                replay._recover_selected_teacher("unused", teacher, _reseal(modified))
        self.assertEqual(state._fingerprint(teacher), _OLD_PARENT)

    def test_current_issued_receipt_replays_the_exact_locality_qualified_mutation(self):
        teacher = _teacher()
        selected = deepcopy(teacher)
        school = NS(stage="MAIN", current_student=NS(sha256=_CHECKPOINT))
        key, policy, metadata = select_visit_policy(engine, selected, _CAP, school,
            random.Random(1), Settings(), _SCOPE, {}, "B", total_capabilities=21)
        self.assertEqual(metadata["selection_reason"], "FRESH_MUTATED_CHALLENGER")
        self.assertNotEqual(key, _OLD_KEY)  # old foreign credit changes the weighted RNG path
        context = context_for_selection(None, None, "B", school, NS(), selected,
            metadata, 21, prepared_context=_context_fields())
        self.assertEqual(context["challenger_replay_policy"], LOCALITY_WEIGHTED_CHALLENGER_REPLAY_POLICY)
        receipt = _compact(selected, key, policy, state._fingerprint(selected), context)
        recovered = replay._recover_selected_teacher("unused", teacher, receipt)
        self.assertEqual(recovered, selected)
        credited = apply_outcome(teacher, receipt, selected_teacher_override=recovered)
        self.assertEqual(credited["global_stats"][key]["trials"], 1)
        self.assertEqual(apply_outcome(credited, receipt), credited)
        receipt["context"]["challenger_replay_policy"] = WEIGHTED_CHALLENGER_REPLAY_POLICY
        with self.assertRaises(replay.UnreplayableTeacherSelection):
            replay._recover_selected_teacher("unused", teacher, _reseal(receipt))
        self.assertEqual(state._fingerprint(teacher), _OLD_PARENT)

    def test_existing_policy_population_recovery_obeys_versioned_exact_identity(self):
        teacher = _teacher()
        for version, legacy in ((WEIGHTED_CHALLENGER_REPLAY_POLICY, True),
                                (LOCALITY_WEIGHTED_CHALLENGER_REPLAY_POLICY, False)):
            selected = deepcopy(teacher)
            channel = selected["causal_experiment"]
            selection_population(selected, grade="B", capability=_CAP, curriculum_scope=_SCOPE,
                scope=channel["contexts"][_CONTEXT], channel=channel, context_key=_CONTEXT,
                student_checkpoint_sha256=_CHECKPOINT, total_capabilities=21,
                legacy_unscoped_replacements=legacy)
            receipt = _compact(selected, "safe", selected["strategies"]["safe"],
                state._fingerprint(selected), {**_context_fields(), "total_capabilities": 21,
                "checkpoint_retirement_policy": TARGET_FAILURE_CHECKPOINT_RETIREMENT_POLICY,
                "challenger_replay_policy": version})
            self.assertEqual(replay._recover_selected_teacher("unused", teacher, receipt), selected)
            receipt["context"]["challenger_replay_policy"] = "unknown"
            with self.assertRaises(replay.UnreplayableTeacherSelection):
                replay._recover_selected_teacher("unused", teacher, _reseal(receipt))
