#!/usr/bin/env python3
"""Run an existing CI gate or reuse an exact trusted passing receipt."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import time

from .verification_frontier import (
    execution_identity, receipt_command_environment, report_identity_unavailable, trusted_producer,
)
from .verification_ledger import VerificationLedger, full_requested, ledger_path
from .verification_projection import READINESS_PROFILE, SAFETY_PROFILE, SOURCE_PROFILES, validate_projection
from .native_verification.owner_scopes import OWNER_PROFILES
from .native_verification.receipt import RAW_NATIVE_CHECKS, ROOT_NATIVE_CHECKS, invoke, valid_result

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ("bamf-readiness", "bamf-readiness-journey", "bamf-readiness-remaining",
          "native-microbatch", "native-learning-safety", *RAW_NATIVE_CHECKS)
_COMPONENT_DIGESTS = (
    "source", "command", "platform_image", "installed_tools",
    "installed_distributions", "editable_metadata", "environment",
)


def _valid_components(value) -> bool:
    return (isinstance(value, dict)
            and set(value) == {"schema", "source_mode", *_COMPONENT_DIGESTS}
            and value["schema"] == 1 and type(value["schema"]) is int
            and value["source_mode"] in ("full", *SOURCE_PROFILES)
            and all(isinstance(value[name], str)
                    and re.fullmatch(r"[0-9a-f]{64}", value[name]) is not None
                    for name in _COMPONENT_DIGESTS))


def _report_current_components(check, components):
    if _valid_components(components):
        # Named source/model/tool/distribution metadata aggregates and the
        # existing overall environment identity; no standalone configuration
        # digest or individual secret-bearing fingerprint.
        fields = ("source_mode", *_COMPONENT_DIGESTS)
        print(f"VERIFICATION_IDENTITY_COMPONENTS check={check} "
              + " ".join(f"{name}={components[name]}" for name in fields), flush=True)

def _report_identity_comparison(check, ledger, components):
    if not _valid_components(components):
        return
    previous = ledger.trusted_diagnostic_candidate(check, validate=valid_pass)
    old = previous.get("identity_components") if previous else None
    if not _valid_components(old):
        print(f"VERIFICATION_IDENTITY_COMPARISON check={check} status=unavailable", flush=True)
        return
    names = ("source_mode", *_COMPONENT_DIGESTS)
    changed = [name for name in names if old[name] != components[name]]
    if "environment" in changed and not set(changed) & {
            "platform_image", "installed_tools", "installed_distributions", "editable_metadata"}:
        changed.append("included-configuration-or-unclassified-environment")
    print(f"VERIFICATION_IDENTITY_COMPARISON check={check} run={previous['run_id']} "
          f"attempt={previous['run_attempt']} head={previous['verified_head']} "
          f"changed={','.join(changed) or 'none'}", flush=True)


def valid_pass(payload) -> bool:
    return (isinstance(payload, dict) and payload.get("result") == "PASS"
            and payload.get("repository") == os.environ.get("GITHUB_REPOSITORY")
            and payload.get("producer_event") in ("push", "schedule")
            and isinstance(payload.get("verified_head"), str)
            and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", payload["verified_head"]) is not None
            and isinstance(payload.get("run_id"), str) and payload["run_id"].isdigit()
            and isinstance(payload.get("run_attempt"), str) and payload["run_attempt"].isdigit()
            and type(payload.get("duration_seconds")) in (float, int)
            and payload["duration_seconds"] >= 0)


@dataclass(frozen=True)
class _Execution:
    root: Path
    check: str
    command: list[str]
    source: Path
    projected: str | None
    rejected: bool
    editable_source: Path | None
    source_profile: str
    command_env: dict[str, str]
    artifact_channels_isolated: bool

    @property
    def scoped(self):
        return self.source_profile != READINESS_PROFILE

    def scope_current(self):
        if self.source == self.root or self.rejected:
            return False
        if self.source_profile == SAFETY_PROFILE:
            from .native_verification.safety_group import scope_launch_valid
            return (self.check == "native-learning-safety"
                    and scope_launch_valid(self.root, self.source, self.command))
        if self.source_profile in OWNER_PROFILES:
            from .native_verification.owner_group import scope_launch_valid
            return scope_launch_valid(self.root, self.source, self.command,
                                      self.source_profile, self.check)
        return False

    def run(self):
        original_environment = dict(self.command_env, GIT_NO_REPLACE_OBJECTS="1")
        environment = original_environment if self.source == self.root else dict(
            original_environment, GIT_DIR=str(self.source / ".unavailable-git"),
            GIT_WORK_TREE=str(self.source))
        result, witness = invoke(self.check, self.command, self.source, environment)
        if result and self.source != self.root and not self.scoped:
            print(f"VERIFICATION_PROJECTION_REJECTED check={self.check}; executing original full source",
                  flush=True)
            return subprocess.run(self.command, cwd=self.root, env=original_environment).returncode, False, None
        return result, True, witness


def _resolve_execution(root, check, command, full, full_source, source_profile):
    source, projected, rejected = root, None, False
    name = os.environ.get("BILQIS_READINESS_SOURCE")
    candidate = Path(name).resolve() if name else root
    if not (full_source or check in RAW_NATIVE_CHECKS):
        if candidate != root:
            if not (full or full_requested()):
                projected = validate_projection(root, candidate, profile=source_profile)
            if projected is not None:
                source = candidate
            else:
                # An editable installation may point into this invalid view.
                # Never attest a whole-tree identity for it.
                rejected = True
    command_env, isolated = receipt_command_environment(os.environ)
    return _Execution(root, check, command, source, projected, rejected,
                      candidate if candidate != root else None, source_profile,
                      command_env, isolated)


def _capture_identity(execution, *, post=False):
    components = {}
    current_env, isolated = receipt_command_environment(os.environ)
    if current_env != execution.command_env or isolated != execution.artifact_channels_isolated:
        report_identity_unavailable(execution.check, "command-environment-drift")
        return None, components
    if execution.rejected:
        report_identity_unavailable(execution.check, "projection-rejected")
        return None, components
    if (execution.source == execution.root and execution.editable_source is not None
            and validate_projection(execution.root, execution.editable_source) is None):
        report_identity_unavailable(execution.check, "raw-editable-projection-rejected")
        return None, components
    try:
        identity = execution_identity(
            execution.root, execution.check, execution.command, execution_root=execution.source,
            command_environment=execution.command_env,
            artifact_channels_isolated=execution.artifact_channels_isolated,
            projected_digest=None if post else execution.projected, components=components,
            source_profile=execution.source_profile)
        components["schema"] = 1
        return identity, components
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        report_identity_unavailable(execution.check, "identity-exception")
        return None, components


def _valid_receipt(check, payload):
    return valid_pass(payload) and (check not in RAW_NATIVE_CHECKS
                                    or valid_result(payload.get("native_result")))


def _record_pass(execution, ledger, identity, components, post_components, duration, native_result):
    head, key = identity
    receipt = dict(result="PASS", verified_head=head, run_id=os.environ.get("GITHUB_RUN_ID", ""),
                   run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT", ""),
                   duration_seconds=round(duration, 6), repository=os.environ.get("GITHUB_REPOSITORY"),
                   producer_event=os.environ.get("GITHUB_EVENT_NAME"))
    if native_result is not None:
        receipt["native_result"] = native_result
    if _valid_receipt(execution.check, receipt):
        if _valid_components(components) and post_components == components:
            receipt["identity_components"] = components
        ledger.record(execution.check, key, receipt)


def _fresh_verified(execution, ledger, identity, components, started):
    check = execution.check
    _report_identity_comparison(check, ledger, components)
    print(f"VERIFICATION_LEDGER {check} FRESH frontier={identity[1]}", flush=True)
    command_started = time.perf_counter()
    result, qualified, native_result = execution.run()
    duration = time.perf_counter() - command_started
    print(f"VERIFICATION_COMMAND_DURATION check={check} evidence=fresh seconds={duration:.3f}", flush=True)
    if execution.scoped and (result or not execution.scope_current()):
        return 2
    if result == 0 and qualified and (execution.scoped or trusted_producer()):
        post_started = time.perf_counter()
        current, post_components = _capture_identity(execution, post=True)
        print(f"VERIFICATION_POST_IDENTITY_DURATION check={check} "
              f"seconds={time.perf_counter()-post_started:.3f}", flush=True)
        if current != identity:
            if execution.scoped:
                return 2
            print(f"VERIFICATION_LEDGER {check} NO_RECORD post-check-identity-changed", flush=True)
        elif trusted_producer():
            _record_pass(execution, ledger, identity, components, post_components, duration, native_result)
    if result == 0 and check in RAW_NATIVE_CHECKS and native_result is None:
        print(f"VERIFICATION_LEDGER {check} NO_RECORD native-result-unqualified", flush=True)
    ledger.report(check, time.perf_counter() - started)
    return result


def _fresh_unavailable(execution):
    if execution.scoped:
        return 2
    check = execution.check
    print(f"VERIFICATION_LEDGER {check} FRESH identity-unavailable", flush=True)
    started = time.perf_counter()
    result = execution.run()[0]
    print(f"VERIFICATION_COMMAND_DURATION check={check} evidence=fresh-unavailable "
          f"seconds={time.perf_counter() - started:.3f}", flush=True)
    return result


def execute(root: Path, check: str, command: list[str], *, full: bool = False,
            full_source: bool = False, source_profile=READINESS_PROFILE) -> int:
    started = time.perf_counter()
    execution = _resolve_execution(root, check, command, full, full_source, source_profile)
    if execution.scoped and (full or full_requested() or not execution.scope_current()):
        return 2
    identity, components = _capture_identity(execution)
    _report_current_components(check, components)
    print(f"VERIFICATION_IDENTITY_DURATION check={check} seconds={time.perf_counter()-started:.3f}",
          flush=True)
    if identity is None:
        return _fresh_unavailable(execution)
    with VerificationLedger(ledger_path(root), full=full or full_requested()) as ledger:
        receipt = ledger.lookup(check, identity[1], validate=lambda value: _valid_receipt(check, value))
        if receipt is not None:
            print(f"TEST_EVIDENCE_REUSED check={check} tested_head={receipt['verified_head']} "
                  f"run={receipt['run_id']} attempt={receipt['run_attempt']} "
                  f"previous_seconds={receipt['duration_seconds']:.3f}", flush=True)
            ledger.report(check, time.perf_counter() - started)
            return 0
        return _fresh_verified(execution, ledger, identity, components, started)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=CHECKS, required=True)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--full-source", action="store_true")
    parser.add_argument("--source-profile", choices=SOURCE_PROFILES, default=READINESS_PROFILE)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command is required after --")
    if args.full_source and args.check not in ROOT_NATIVE_CHECKS:
        parser.error("full-source is reserved for canonical original-root native commands")
    return execute(ROOT, args.check, command, full=args.full, full_source=args.full_source,
                   source_profile=args.source_profile)


if __name__ == "__main__":
    raise SystemExit(main())
