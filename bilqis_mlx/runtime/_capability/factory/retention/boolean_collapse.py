"""Observe completed candidate panels only. Never participate in retention."""
from collections import deque
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
import tempfile
from threading import local

from bilqis_mlx.semantics.cognitive_operators import ValueState


WINDOW = 8
_session = local()


@dataclass
class _Streak:
    run: tuple
    answer: bool
    panels: deque = field(default_factory=lambda: deque(maxlen=WINDOW))
    warned: bool = False


def _boolean(value):
    if (value.type_name == "Boolean" and value.state is ValueState.VALUE
            and type(value.value) is bool):
        return value.value
    return None


def _record(root, report):
    path = Path(root) / "boolean-collapse.json"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(report, stream)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _observe(cache, target, assessment):
    run = (cache.run_id, cache._run_dir)
    cases = assessment.cohort.cases
    gold = [_boolean(case.gold) for case in cases]
    answers = {_boolean(result.answer) for result in assessment.results}
    if (not gold or None in gold or gold.count(True) != gold.count(False)
            or len(assessment.results) != len(gold) or None in answers or len(answers) != 1):
        _session.streak = None
        return
    answer = answers.pop()
    streak = getattr(_session, "streak", None)
    if streak is None or streak.run != run or streak.answer != answer:
        streak = _session.streak = _Streak(run, answer)
    if streak.warned:
        return
    streak.panels.append(dict(capability=target, parent_generation=cache.generation,
                              candidate=assessment.generation_digest,
                              cases=[(case.case_id, label)
                                     for case, label in zip(cases, gold, strict=True)]))
    if len(streak.panels) == WINDOW:
        streak.warned = True
        print(f"WARNING: candidate answered {str(answer).upper()} throughout "
              f"{WINDOW} balanced Boolean panels. Training continues.", file=sys.stderr)
        _record(run[1], dict(run_id=run[0], answer=answer, panels=list(streak.panels)))


def observe_boolean_collapse(cache, target, assessment):
    """Best-effort diagnostic, including on read-only or full filesystems."""
    try:
        _observe(cache, target, assessment)
    except (AttributeError, TypeError, ValueError, OSError) as error:
        _session.streak = None
        if not getattr(_session, "reported_error", False):
            _session.reported_error = True
            try:
                print(f"Boolean diagnostic unavailable: {error}", file=sys.stderr)
            except (OSError, ValueError):
                pass
