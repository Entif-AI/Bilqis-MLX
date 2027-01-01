"""Reuse the actual native genesis bootstrap fixture; never rerun a learner."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import json
from unittest.mock import patch
import os

from bilqis_mlx.data_plane import DataPlane, close_data_planes
from bilqis_mlx._data_plane.inspection.quiescent import QuiescentDataPlaneReadError
from bilqis_mlx.runtime.active_generated_grade_contracts import definition_record, issue_active_generated_grade
from bilqis_mlx.runtime.active_generated_grade_custody import _commit_record
from bilqis_mlx.runtime.active_grade_cadence_contracts import cadence_state_from_record
from bilqis_mlx.runtime.active_grade_cadence_policy import _phase_digest
from bilqis_mlx.runtime.initial_grade_bootstrap import InitialGradeBootstrapProposal, LEARNER_FOOT_SCHEMA, seal_initial_grade_bootstrap
from bilqis_mlx.runtime.state import _fingerprint as digest_record
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.active_grade_cadence_custody import read_current_cadence
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.cadence.initial_source import inspect_quiescent_initial_cadence_source
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.data_plane.inspection.test_quiescent_reader import _fingerprint


def assert_initial_cadence_source(case, active, release, numerical_identity):
    """Proof on one real synthetic B13/BOOTSTRAP/initial cadence source."""
    # macOS hosted TMPDIR can reach the owned fixture through /var → /private/var.
    root = case.root.resolve(strict=True)
    run = case.run.resolve(strict=True)
    case.assertEqual(run.parent, root)
    tip = read_protected_accepted_authority_tip(active.run_id)
    cadence = read_current_cadence(run)
    case.assertEqual(cadence.revision, 0)
    case.assertEqual(cadence.active_grade_activation_sha256, active.activation_sha256)
    with bamf_operator_lock(run):
        pass
    close_data_planes()
    params = dict(expected_manifest_sha256=tip.manifest_sha256,
                  expected_acceptance_sha256=tip.acceptance_sha256,
                  max_checkpoints=4, max_metadata_bytes=16*1024**2,
                  max_tensor_file_bytes=32*1024**2, max_cadence_states=8)
    before = _fingerprint(case.root)
    original_open, original_os_open = Path.open, os.open
    def forbid_tensor(path, *args, **kwargs):
        if path.suffix == ".safetensors":
            case.fail("initial cadence source inspection opened tensor content")
        return original_open(path, *args, **kwargs)
    def forbid_os_tensor(path, *args, **kwargs):
        if isinstance(path, (str, Path)) and Path(path).suffix == ".safetensors":
            case.fail("initial cadence source inspection opened tensor content")
        return original_os_open(path, *args, **kwargs)
    def inspect(*, source_run=run, **overrides):
        with (case.host_registry(),
              patch.object(DataPlane, "require_file_object", side_effect=AssertionError("tensor hydrate")),
              patch.object(Path, "open", forbid_tensor), patch.object(os, "open", forbid_os_tensor)):
            return inspect_quiescent_initial_cadence_source(source_run, root / "plane.sqlite3", **(params | overrides))
    witness = inspect()
    case.assertEqual((witness.genesis_manifest_sha256, witness.genesis_checkpoint_sha256),
                     (tip.manifest_sha256, tip.digest))
    case.assertEqual(witness.current_checkpoint_sha256, tip.digest)
    case.assertEqual(witness.activation_sha256, active.activation_sha256)
    case.assertEqual(witness.definition_sha256, active.definition.definition_sha256)
    case.assertEqual(witness.initial_cadence_sha256, cadence.cadence_sha256)
    case.assertEqual(witness.member_capability_ids, release.execution_plan.grades[0].capabilities)
    case.assertEqual(witness.member_census_sha256, cadence.member_census_sha256)
    case.assertEqual(witness.deficit_evidence_sha256, cadence.deficit_evidence_sha256)
    case.assertEqual(witness.phase_sha256, cadence.phase_sha256)
    case.assertEqual(witness.initial_numerical_identity_sha256, numerical_identity)
    case.assertNotEqual(witness.initial_numerical_identity_sha256, tip.candidate_identity_sha256)
    observed = witness.observed_metadata_dependencies
    case.assertEqual({item.role for item in observed}, {"run-file"})
    case.assertIn(f"autonomy/states/0000000-{witness.initial_autonomy_state_sha256[:16]}.json",
                  {item.identifier for item in observed})
    case.assertIn(f"active-grade-cadence/states/{cadence.cadence_sha256}.json",
                  {item.identifier for item in observed})
    with case.assertRaises(BilqisError):
        inspect(expected_acceptance_sha256="f" * 64)
    with case.assertRaises(BilqisError):
        inspect(max_cadence_states=0)
    with case.assertRaisesRegex(QuiescentDataPlaneReadError, "METADATA_OUT_OF_BOUNDS"):
        inspect(max_metadata_bytes=16)
    alias = root / "aliased-run"
    alias.symlink_to(run, target_is_directory=True)
    try:
        with case.assertRaises(BilqisError) as refused:
            inspect(source_run=alias)
        case.assertEqual(refused.exception.context["reason"],
                         "BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")
    finally:
        alias.unlink()
    case.assertEqual(_fingerprint(case.root), before)
    _original_negative_controls(case, inspect, active, cadence, tip, release, witness)
    # The deliberate synthetic corruptions changed selected file timestamps;
    # each refused inspection itself preserved every exact inode/stamp/hash.
    after = _fingerprint(case.root)
    case.assertEqual({name: (detail[1], detail[4]) for name, detail in after.items()},
                     {name: (detail[1], detail[4]) for name, detail in before.items()})
    return witness


def _wire(record):
    return (json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")


@contextmanager
def _changed_files(changes):
    """Deliberate own synthetic corruption; restore original bytes afterward."""
    original = {path: path.read_bytes() if path.exists() else None for path in changes}
    try:
        for path, raw in changes.items():
            if raw is None:
                path.unlink()
            else:
                path.write_bytes(raw)
        yield
    finally:
        for path, raw in original.items():
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(raw)


def _root_changes(run, cadence, record):
    record["cadence_sha256"] = "0" * 64
    record["cadence_sha256"] = digest_record(record)
    # The ordinary structural decoder accepts the internally rehashed root.
    state = cadence_state_from_record(record)
    old = run / "active-grade-cadence/states" / (cadence.cadence_sha256 + ".json")
    new = old.parent / (state.cadence_sha256 + ".json")
    pointer = old.parent.parent / "current.json"
    pointer_record = json.loads(pointer.read_bytes())
    pointer_record["cadence_sha256"] = state.cadence_sha256
    return {old: None, new: _wire(record), pointer: _wire(pointer_record)}


def _bootstrap_changes(run, active, cadence, tip, release, *, swap_numerical):
    original_path = run / "generated-grade-proposals/initial-bootstrap" / (active.proposal_sha256 + ".json")
    proposal = InitialGradeBootstrapProposal.from_record(json.loads(original_path.read_bytes()))
    definition = active.definition
    new_proposal = proposal
    values = active.to_record()
    for key in ("schema", "definition_sha256", "activation_sha256"):
        values.pop(key)
    changes = {}
    if swap_numerical:
        foot = digest_record({"schema": LEARNER_FOOT_SCHEMA,
                              "checkpoint_sha256": tip.candidate_identity_sha256,
                              "optimizer_step": 0, "factory_release_sha256": release.release_sha256,
                              "qualification_epoch": proposal.learner_evidence_epoch})
        draft = replace(proposal, checkpoint_sha256=tip.candidate_identity_sha256,
                        learner_foot_sha256=foot, proposal_sha256="0" * 64)
        new_proposal = replace(draft, proposal_sha256=draft.expected_digest())
        definition = seal_initial_grade_bootstrap(new_proposal, release)
        values.update(generated_grade_id=definition.definition_sha256,
                      proposal_sha256=new_proposal.proposal_sha256,
                      transition_receipt_sha256=new_proposal.proposal_sha256)
        changes[original_path.parent / (new_proposal.proposal_sha256 + ".json")] = _wire(new_proposal.to_record())
        changes[run / "generated-grades/definitions" / (definition.definition_sha256 + ".json")] = _wire(definition_record(definition))
    else:
        values["a09_snapshot_sha256"] = "f" * 64
    forged = issue_active_generated_grade(**values, definition=definition)
    changes[run / "generated-grades/activations" / (forged.activation_sha256 + ".json")] = _wire(forged.to_record())
    changes[run / "generated-grades/commits" / (forged.activation_sha256 + ".json")] = _wire(_commit_record(forged))
    record = cadence.to_record()
    record.update(active_grade_activation_sha256=forged.activation_sha256,
                  active_grade_definition_sha256=definition.definition_sha256,
                  phase_sha256=_phase_digest(activation_sha256=forged.activation_sha256,
                                             definition_sha256=definition.definition_sha256,
                                             cadence_epoch=0, member_census_sha256=cadence.member_census_sha256,
                                             phase=cadence.phase, phase_round=0,
                                             capability_ids=cadence.phase_capability_ids,
                                             deficit_evidence_sha256=cadence.deficit_evidence_sha256))
    return changes | _root_changes(run, cadence, record)


def _original_negative_controls(case, inspect, active, cadence, tip, release, witness):
    run = case.run
    commit = run / "generated-grades/commits" / (active.activation_sha256 + ".json")
    original_commit = json.loads(commit.read_bytes())
    autonomy = run / "autonomy/states" / f"0000000-{witness.initial_autonomy_state_sha256[:16]}.json"
    altered_autonomy = json.loads(autonomy.read_bytes())
    altered_autonomy["autonomy_plan_sha256"] = "f" * 64
    malformed_round = {**cadence.to_record(), "phase_round": False}
    controls = (
        {commit: None},
        {commit: _wire({**original_commit, "definition_sha256": "f" * 64})},
        {commit: commit.read_bytes() + b" "},
        {autonomy: _wire(altered_autonomy)},
        _root_changes(run, cadence, malformed_round),
        _bootstrap_changes(run, active, cadence, tip, release, swap_numerical=False),
        _bootstrap_changes(run, active, cadence, tip, release, swap_numerical=True),
    )
    for index, changes in enumerate(controls):
        with case.subTest(initial_source_control=index), _changed_files(changes):
            altered = _fingerprint(case.root)
            with case.assertRaises(BilqisError):
                inspect()
            case.assertEqual(_fingerprint(case.root), altered)
    # A zero-ledger source file reached through an alias is not original custody.
    saved = autonomy.with_name(autonomy.name + ".saved-fixture")
    autonomy.rename(saved)
    try:
        autonomy.symlink_to(saved)
        misstamped = _fingerprint(case.root)
        with case.assertRaises(BilqisError):
            inspect()
        case.assertEqual(_fingerprint(case.root), misstamped)
    finally:
        autonomy.unlink(missing_ok=True)
        saved.rename(autonomy)
