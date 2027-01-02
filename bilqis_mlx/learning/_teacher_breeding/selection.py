"""Selection and filtering of effective teacher policies."""
from __future__ import annotations
from ..teacher_strategy_population import (
    ACTIVE_EFFECTIVE_STRATEGY_LIMIT, active_effective_strategy_keys,
    checkpoint_active_effective_strategy_keys,
    BAMF_SUCCESSOR_SELECTION,
)
from .mutation import mint_bespoke_effective_strategy

UNPROVEN_BESPOKE_PER_CAPABILITY = 8

def _numeric_scope_family(scope: str) -> str | None:
    """Return the stable release family for a numeric-scope revision."""
    if not isinstance(scope, str):
        return None
    family, separator, leaf = scope.rpartition("/")
    return family if separator and family and leaf.isdigit() else None


def portable_retained_challenger(teacher: dict, *, capability: str, phase: str,
                                 curriculum_scope: str, inventory: dict[str, list[str]]):
    """Retry one proven same-capability policy after a numeric scope revision.

    Prior-scope reward remains prior-scope evidence. This helper uses retention
    only to prioritize one fresh trial in the new scope; it never copies the old
    contextual record forward.
    """
    family = _numeric_scope_family(curriculum_scope)
    if family is None:
        return None
    channel = teacher.get("causal_experiment", {})
    strategies = teacher.get("strategies", {})
    effective_by_policy = {
        member: effective for effective, members in inventory.items() for member in members
    }
    live = set(channel.get("live_effective_strategies", inventory))
    current = channel.get("contexts", {}).get(
        capability + "|" + phase + "|" + curriculum_scope, {})
    tried = {
        effective_by_policy[key]
        for key in current if key in strategies
    }
    candidates = {}
    for context_key, records in channel.get("contexts", {}).items():
        try:
            context_capability, _context_phase, context_scope = context_key.split("|", 2)
        except ValueError:
            continue
        if (context_capability != capability or context_scope == curriculum_scope or
                _numeric_scope_family(context_scope) != family or
                not isinstance(records, dict)):
            continue
        for policy_key, record in records.items():
            policy = strategies.get(policy_key)
            if policy is None or not isinstance(record, dict):
                continue
            retained = int(record.get("retained", 0))
            trials = int(record.get("trials", 0))
            if retained < 1 or trials < retained:
                continue
            effective = effective_by_policy[policy_key]
            if effective not in live or effective in tried:
                continue
            target = candidates.setdefault(effective, {
                "retained": 0, "trials": 0, "reward_sum": 0.,
                "members": [], "source_scopes": set(),
            })
            target["retained"] += retained
            target["trials"] += trials
            target["reward_sum"] += float(record.get("reward_sum", 0.))
            target["members"].append(policy_key)
            target["source_scopes"].add(context_scope)
    if not candidates:
        return None

    def rank(item):
        effective, record = item
        return (
            record["retained"] / record["trials"], record["retained"],
            record["reward_sum"] / record["trials"], record["trials"], effective,
        )

    effective, record = max(candidates.items(), key=rank)
    member = max(
        record["members"],
        key=lambda key: (
            int(teacher.get("global_stats", {}).get(key, {}).get("trials", 0)), key))
    return member, strategies[member], {
        "portable_effective_policy_key": effective,
        "portable_prior_retained": record["retained"],
        "portable_prior_trials": record["trials"],
        "portable_source_scopes": sorted(record["source_scopes"]),
    }


def pressure_challenger(engine, teacher: dict, rng, *, capability: str, phase: str,
                        curriculum_scope: str, diagnostic_key: str | None,
                        total_capabilities: int, inventory: dict[str, list[str]],
                        prefer_teaching_mix=True):
    portable = portable_retained_challenger(
        teacher, capability=capability, phase=phase,
        curriculum_scope=curriculum_scope, inventory=inventory)
    if portable is not None:
        return (*portable[:2], "PORTABLE_RETAINED_CHALLENGER", portable[2])
    novel = mint_bespoke_effective_strategy(
        engine, teacher, rng, capability=capability,
        curriculum_scope=curriculum_scope, diagnostic_key=diagnostic_key,
        total_capabilities=total_capabilities, inventory=inventory,
        prefer_teaching_mix=prefer_teaching_mix)
    return ((*novel[:2], "FRESH_MUTATED_CHALLENGER", novel[2])
            if novel is not None else None)


def selection_population(teacher: dict, *, grade: str, capability: str,
                         curriculum_scope: str, scope: dict, channel: dict,
                         context_key: str, student_checkpoint_sha256: str | None,
                         total_capabilities: int | None,
                         checkpoint_retirement_policy: str | None = None,
                         legacy_unscoped_replacements: bool = False):
    active, inventory = active_effective_strategy_keys(
        teacher, grade, scope, total_capabilities=total_capabilities)
    filter_eligible = _locality_filter(
        teacher, grade=grade, capability=capability,
        curriculum_scope=curriculum_scope, inventory=inventory)
    active = filter_eligible(active, inventory)
    checkpoint_kwargs = ({"checkpoint_retirement_policy": checkpoint_retirement_policy}
                         if checkpoint_retirement_policy is not None else {})
    def scoped_replacements(excluded):
        # Apply the same birth, live and compatible-archive rules to every
        # remaining candidate, including the all-cooled recovery population.
        remaining = {key: members for key, members in inventory.items()
                     if key not in excluded}
        return filter_eligible(tuple(remaining), remaining)

    active, retired = checkpoint_active_effective_strategy_keys(
        teacher, grade, scope, channel, context_key, active, inventory,
        student_checkpoint_sha256, replacement_population=(
            None if legacy_unscoped_replacements else scoped_replacements),
        **checkpoint_kwargs)
    return active, inventory, retired


def selection_metadata(teacher: dict, *, channel: dict, inventory: dict,
                       active_effective, checkpoint_retired,
                       total_capabilities: int | None,
                       diagnostic_context_consumed: bool,
                       diagnostic_context_key: str | None,
                       selection_reason: str, selection_policy: str,
                       selection_detail: dict | None = None) -> dict:
    live = channel.get("live_effective_strategies")
    live_count = len(live) if isinstance(live, list) else len(inventory)
    result = {
        "diagnostic_context_consumed": diagnostic_context_consumed,
        "diagnostic_context_key": diagnostic_context_key,
        "selection_reason": selection_reason, "selection_policy": selection_policy,
        "active_effective_strategy_count": len(active_effective),
        "dormant_effective_strategy_count": live_count - len(active_effective),
        "live_effective_strategy_count": live_count,
        "retired_effective_strategy_count": len(channel.get("retired_effective_strategies", ())),
        "strategy_archive_count": len(teacher.get("strategies", {})),
        "realized_action_ecology_count": len(
            channel.get("realized_action_ecology", {})),
        "checkpoint_retired_effective_strategy_count": len(checkpoint_retired),
    }
    if total_capabilities is not None:
        from ..teacher_population_control import population_limits
        limits = population_limits(total_capabilities)
        active_capacity = (
            ACTIVE_EFFECTIVE_STRATEGY_LIMIT
            if teacher.get("selection_contract") == BAMF_SUCCESSOR_SELECTION
            else limits.active_effective)
        result.update(strategy_population_capacity=limits.max_effective,
                      active_effective_strategy_capacity=active_capacity)
    if selection_detail:
        result.update(selection_detail)
    return result


def _locality_filter(teacher, *, grade, capability, curriculum_scope, inventory):
    """Bind one selection's birth and live eligibility, shared across cooldown."""
    births = teacher.get("causal_experiment", {}).get("strategy_births", {})
    local_unproven = sorted(
        ((int(birth.get("birth_event", 0)), key)
         for key, birth in births.items()
         if isinstance(birth, dict) and not birth.get("proven_retained") and
         birth.get("origin_capability") == capability and
         birth.get("curriculum_scope") == curriculum_scope),
        reverse=True)
    current_unproven = {key for _, key in local_unproven[:UNPROVEN_BESPOKE_PER_CAPABILITY]}

    def allowed(key):
        birth = births.get(key)
        if not isinstance(birth, dict):
            return True
        if birth.get("proven_retained"):
            if teacher.get("selection_contract") == BAMF_SUCCESSOR_SELECTION:
                return birth.get("curriculum_scope") == curriculum_scope
            return birth.get("origin_grade") == grade
        if birth.get("curriculum_scope") != curriculum_scope:
            return False
        return (birth.get("origin_capability") == capability and
                key in current_unproven)

    live = set(teacher.get("causal_experiment", {}).get(
        "live_effective_strategies", inventory))
    ordered_live = tuple(sorted(live))

    def filter_eligible(active_effective, inventory):
        eligible = [key for key in active_effective if key in live and allowed(key)]
        eligible_set = set(eligible)
        for key in ordered_live:
            if len(eligible) >= len(active_effective):
                break
            if key in inventory and key not in eligible_set and allowed(key):
                eligible.append(key)
                eligible_set.add(key)
        if not eligible:
            def recovery_rank(key):
                birth = births.get(key)
                if isinstance(birth, dict) and birth.get("proven_retained"):
                    return (0, key)
                return (1 if not isinstance(birth, dict) else 2, key)

            archived = sorted(
                (key for key in inventory if key not in live and allowed(key)),
                key=recovery_rank)
            eligible.extend(archived[:max(1, len(active_effective))])
        return tuple(eligible)
    return filter_eligible


def filter_active_effective(teacher: dict, *, grade: str, capability: str,
                            curriculum_scope: str, active_effective, inventory):
    """Keep newborn bespoke policies local until retention proves them."""
    return _locality_filter(teacher, grade=grade, capability=capability,
        curriculum_scope=curriculum_scope, inventory=inventory)(active_effective, inventory)
