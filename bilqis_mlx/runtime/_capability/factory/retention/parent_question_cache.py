"""Experimental bounded reuse of accepted-parent, fixed-school solve results."""
from dataclasses import fields, is_dataclass
from enum import Enum
import os
import sys
from threading import RLock
from weakref import ref

from bilqis_mlx.runtime.capability_retention import Assessment, CompleteSolver
from bilqis_mlx.semantics.domains import contract_digest

FLAG = "BILQIS_PARENT_QUESTION_CACHE"
_MAX_ENTRIES = 256
_MAX_BYTES = 512 * 1024
_COHORT_ONLY_FIELDS = frozenset(("fixed_cohort_sha256", "policy_sha256"))


def configured():
    return os.environ.get(FLAG, "1") == "1"


def enabled():
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_evidence_enabled
    return configured() and not strict_evidence_enabled()


def _bounded_size(value, limit):
    """Conservative Python-object charge, without following arbitrary objects/tensors."""
    pending, seen, total = [value], set(), 0
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        total += sys.getsizeof(item)
        if total > limit:
            return None
        if isinstance(item, Enum) or type(item) in (str, bytes, int, float, bool, type(None)):
            pass
        elif isinstance(item, (tuple, list, frozenset, set)):
            pending.extend(item)
        elif type(item) is dict:
            for key, val in item.items():
                pending.extend((key, val))
        elif is_dataclass(item) and not isinstance(item, type):
            total += sys.getsizeof(vars(item)) if hasattr(item, "__dict__") else 0
            pending.extend(getattr(item, field.name) for field in fields(item))
        else:
            return None
        if total > limit:
            return None
    return total


def _key(item):
    template = item.compiled_case.task_template
    return (item.compiled_case.identity_sha256, contract_digest(item.case.goal),
            template.source_binding_sha256, item.source_seed, item.source_each)


def _matches(result, key, generation):
    answer, contract = result
    return (answer.generation_digest == generation
            and answer.task_sha256 == key[1]
            and answer.source_binding_digest == key[2]
            and isinstance(contract, str))


class ParentQuestionCache:
    """One weak accepted-owner scope; never hold speculative or historical weights."""
    def __init__(self):
        self.lock = RLock()
        self.owner = None
        self.identity = None
        self.values = {}
        self.bytes = 0

    def clear(self, owner=None):
        with self.lock:
            if owner is not None and (self.owner is None or self.owner() is not owner):
                return
            self.owner = self.identity = None
            self.values.clear()
            self.bytes = 0

    def _release(self, reference):
        with self.lock:
            if self.owner is reference:
                self.clear()

    def _bind(self, owner, identity):
        if self.owner is not None and self.owner() is owner and self.identity == identity:
            return
        self.clear()
        self.owner = ref(owner, self._release)
        self.identity = identity

    def evaluate(self, owner, identity, plan_digest, cohort, generation, instruments, build_solver):
        from ..capability_evaluation import _invalid
        # Only cohort-specific scoring/provenance fields are excluded. The
        # plan digest independently qualifies the school policy and source.
        scope_identity = (plan_digest, tuple(
            getattr(identity, f.name) for f in fields(identity)
            if f.name not in _COHORT_ONLY_FIELDS))
        keys = tuple(_key(item) for item in instruments)
        with self.lock:
            self._bind(owner, scope_identity)
            missing = tuple(i for i, key in enumerate(keys)
                            if key not in self.values)
            if missing:
                subset = tuple(instruments[i] for i in missing)
                solver, bound_generation = build_solver(subset)
                if type(solver) is not CompleteSolver or bound_generation != generation:
                    _invalid("BAMF_C05_PARENT_ASSESSMENT_CACHE_INPUT_INVALID")
                measured = solver.evaluate_cases(tuple(item.case.goal for item in subset), generation)
                fresh = dict(zip(missing, measured, strict=True))
            else:
                fresh = {}
            results = tuple(fresh[i] if i in fresh else self.values[key]
                            for i, key in enumerate(keys))
            assessment = Assessment(cohort, generation, tuple(x[0] for x in results),
                                    tuple(x[1] for x in results))
            for i in missing:
                key, result = keys[i], fresh[i]
                if (key in self.values or len(self.values) >= _MAX_ENTRIES
                        or not _matches(result, key, generation)):
                    continue
                charge = _bounded_size((key, result), _MAX_BYTES - self.bytes)
                if charge is not None:
                    self.values[key] = result
                    self.bytes += charge
            return assessment


_CACHE = ParentQuestionCache()


def clear_parent_question_cache(owner=None):
    _CACHE.clear(owner)

def use_parent_question_assessment(identity, cohort, generation, *, scope,
                                   plan, instruments, build_solver):
    """Use the exact-cohort owner, with a bounded accepted-question evaluator."""
    from bilqis_mlx.runtime._factory_parent_assessment_cache import (
        _CACHE as whole, lookup_parent_assessment, use_parent_assessment,
    )
    from bilqis_mlx.runtime.bamf_bundle.execution_cache import require_accepted_execution_cache
    from bilqis_mlx.runtime._complete_solver.support import FactoryEvaluationInstrument
    from bilqis_mlx.runtime.capability_retention import EvidenceKind
    cached = lookup_parent_assessment(identity, cohort, generation, scope=scope)
    if cached is not None:
        return cached
    scope = require_accepted_execution_cache(scope)
    if (not enabled() or cohort.kind is not EvidenceKind.FIXED_SCHOOL
            or plan is None or plan is not getattr(scope, "_retention_protection_plan", None)
            or scope.generation_binding != generation
            or scope.run_id != identity.run_id
            or scope.generation != identity.accepted_generation
            or scope.accepted_manifest_sha256 != identity.accepted_manifest_sha256
            or len(instruments) != len(cohort.cases)
            or any(type(item) is not FactoryEvaluationInstrument
                   or item.case != case or not item.release_prevalidated
                   for item, case in zip(instruments, cohort.cases))):
        # An unqualified optimization is simply a full ordinary evaluation.
        solver, bound = build_solver(instruments)
        return use_parent_assessment(identity, solver, cohort, bound, scope=scope)
    return whole.use(scope, identity, None, cohort, generation, evaluation=lambda:
        _CACHE.evaluate(scope, identity, plan.digest, cohort, generation,
                           instruments, build_solver))
