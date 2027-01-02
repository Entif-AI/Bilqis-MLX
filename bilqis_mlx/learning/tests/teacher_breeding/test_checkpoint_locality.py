"""ADR-104 locality must survive actual native checkpoint cooldown selection."""
import random
import unittest

from bilqis_mlx.compatibility import historical_teacher_policy as engine
from bilqis_mlx.learning._learning_experiment_decision import VERSION
from bilqis_mlx.learning.learning_experiment import contextual_pick
from bilqis_mlx.learning.teacher_breeding import filter_active_effective, selection_population
from bilqis_mlx.learning.teacher_strategy_population import (
    BAMF_SUCCESSOR_SELECTION, effective_policy_key, effective_strategy_inventory,
    record_checkpoint_policy_outcome,
)
from bilqis_mlx.learning.tests.teacher_strategy.support import teacher_fixture


_SCOPE = "factory/foundation"
_CAPABILITY = "B.NOT"
_CONTEXT = _CAPABILITY + "|MAIN|" + _SCOPE
_CHECKPOINT = "a" * 64


def _fixture():
    teacher, strong, foreign = teacher_fixture()
    other = effective_policy_key(teacher["strategies"]["p-other"])
    teacher.update(selection_contract=BAMF_SUCCESSOR_SELECTION, events=11, grade_stats={})
    teacher["global_stats"] = {key: engine._stats() for key in teacher["strategies"]}
    for key in ("p-strong", "p-other"):
        teacher["global_stats"][key].update(trials=20, reward_sum=3., reward_ema=.15, latest=.15)
    channel = teacher["causal_experiment"]
    channel.update(version=VERSION, contexts={}, negative_archetypes=[],
                   live_effective_strategies=[strong, foreign, other], strategy_births={
        foreign: {"origin_capability": "B.AND", "origin_grade": "B",
                  "curriculum_scope": _SCOPE, "birth_event": 12, "proven_retained": False},
    })
    return teacher, strong, foreign, other


def _cool(teacher, key):
    for _ in range(2):
        record_checkpoint_policy_outcome(
            teacher["causal_experiment"], _CONTEXT, key, _CHECKPOINT,
            no_target_gain=True, target_failure=True, target_positive=False, retained=False)


def _active(teacher):
    return selection_population(
        teacher, grade="B", capability=_CAPABILITY, curriculum_scope=_SCOPE, scope={},
        channel=teacher["causal_experiment"], context_key=_CONTEXT,
        student_checkpoint_sha256=_CHECKPOINT, total_capabilities=21)


class CheckpointLocalityTests(unittest.TestCase):
    def test_cooldown_never_reintroduces_foreign_unproven_birth(self):
        teacher, strong, foreign, other = _fixture()
        inventory = effective_strategy_inventory(teacher)
        pre = filter_active_effective(teacher, grade="B", capability=_CAPABILITY,
            curriculum_scope=_SCOPE, active_effective=tuple(inventory), inventory=inventory)
        self.assertNotIn(foreign, pre)
        _cool(teacher, strong)
        active, _, retired = _active(teacher)
        self.assertIn(strong, retired)
        self.assertEqual(active, (other,))
        key, _, metadata = contextual_pick(
            engine, teacher, _CAPABILITY, "MAIN", random.Random(17),
            curriculum_scope=_SCOPE, student_checkpoint_sha256=_CHECKPOINT,
            total_capabilities=21, return_metadata=True, lesson_grade="B")
        self.assertEqual(key, "p-other")
        self.assertEqual(metadata["selection_reason"], "INHERITED_NO_CONTEXT")

    def test_archive_recovery_and_all_cooled_fallback_remain_compatible(self):
        teacher, strong, foreign, other = _fixture()
        channel = teacher["causal_experiment"]
        channel["live_effective_strategies"] = [strong, foreign]
        _cool(teacher, strong)
        active, _, _ = _active(teacher)
        self.assertEqual(active, (other,))  # legal archived baseline, not foreign live birth
        _cool(teacher, other)
        active, _, _ = _active(teacher)
        self.assertEqual(len(active), 1)
        self.assertIn(active[0], (strong, other))
        self.assertNotIn(foreign, active)

    def test_same_capability_or_proven_same_scope_birth_remains_eligible(self):
        for update in ({"origin_capability": _CAPABILITY}, {"proven_retained": True}):
            teacher, strong, foreign, other = _fixture()
            teacher["causal_experiment"]["strategy_births"][foreign].update(update)
            _cool(teacher, strong)
            active, _, _ = _active(teacher)
            self.assertEqual(set(active), {foreign, other})

    def test_proven_other_scope_is_not_eligible_in_native_bamf(self):
        teacher, strong, foreign, other = _fixture()
        teacher["causal_experiment"]["strategy_births"][foreign].update(
            proven_retained=True, curriculum_scope="factory/old")
        _cool(teacher, strong)
        active, _, _ = _active(teacher)
        self.assertEqual(active, (other,))

    def test_cooldown_does_not_promote_ninth_older_unproven_birth(self):
        teacher, strong, foreign, _ = _fixture()
        channel = teacher["causal_experiment"]
        children = []
        for index in range(9):
            key = f"child-{index}"
            policy = {**teacher["strategies"]["p-other"], "lr": .00031 + index * .00001}
            teacher["strategies"][key] = policy
            teacher["global_stats"][key] = engine._stats()
            effective = effective_policy_key(policy)
            children.append(effective)
            channel["live_effective_strategies"].append(effective)
            channel["strategy_births"][effective] = {"origin_capability": _CAPABILITY,
                "origin_grade": "B", "curriculum_scope": _SCOPE,
                "birth_event": index + 20, "proven_retained": False}
        _cool(teacher, strong)
        active, _, _ = _active(teacher)
        self.assertNotIn(children[0], active)
        self.assertNotIn(foreign, active)
        self.assertTrue(set(children[1:]).issubset(active))

    def test_all_cooled_without_any_context_compatible_policy_refuses(self):
        teacher, strong, foreign, other = _fixture()
        birth = teacher["causal_experiment"]["strategy_births"][foreign]
        teacher["causal_experiment"]["strategy_births"].update({strong: dict(birth), other: dict(birth)})
        _cool(teacher, strong)
        with self.assertRaisesRegex(ValueError, "LEARNING_EXPERIMENT_POLICY_INVALID"):
            _active(teacher)
