"""Original genesis cadence bootstrap evidence, never a clone/launch capability."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from itertools import islice
import json
from pathlib import Path
from types import SimpleNamespace

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.factory.autonomy import initial_evidence_ledger, next_action
from bilqis_mlx.factory.executable_release import ExecutableFactoryRelease
from bilqis_mlx.learning.champions import Checkpoint
from bilqis_mlx.paths import LEGACY_SOURCE
from bilqis_mlx.runtime._autonomy_live.planning import build_live_autonomy_plan
from bilqis_mlx.runtime.active_generated_grade_contracts import (
    active_from_record, definition_from_record, definition_record,
)
from bilqis_mlx.runtime.active_generated_grade_custody import _commit_record
from bilqis_mlx.runtime.active_grade_cadence_contracts import (
    CADENCE_POINTER_SCHEMA, cadence_state_from_record,
)
from bilqis_mlx.runtime.active_grade_cadence_policy import (
    _phase_digest, deficits, member_capabilities, member_census_digest,
)
from bilqis_mlx.runtime.autonomy_state import STATE_SCHEMA, _ledger_from_json, _plan_from_json
from bilqis_mlx.runtime.initial_grade_bootstrap import (
    LEARNER_FOOT_SCHEMA, POLICY_SCHEMA, REASON, InitialGradeBootstrapProposal,
    seal_initial_grade_bootstrap,
)
from bilqis_mlx.runtime.lawful_teaching_frontier_projection import _active_member_projection
from bilqis_mlx.runtime.state import _canonical, _fingerprint

from ....feature.historical_acceptance import _validate_historical_acceptance_record
from ....records import invalid, sha
from ...study.readonly_source import (
    _authenticate_current_bundle, _locked_quiescent_study_source, _protected_chain,
    _require_registry_current, _stamp, _tip,
)
from ..c09_history import _decode_record
from ..cadence_history import _require_initial_main
from ..payload import ClonePayloadDependency


_MAX_CADENCE_STATES = 4096
_MAX_AUTONOMY_FILES = 8192
_MAX_ZERO_AUTONOMY_FILES = 128


@dataclass(frozen=True)
class InitialCadenceSourceWitness:
    """Observational original-root proof, not accepted frontier or import authority."""

    run_id: str
    current_manifest_sha256: str
    current_checkpoint_sha256: str
    genesis_manifest_sha256: str
    genesis_checkpoint_sha256: str
    initial_numerical_identity_sha256: str
    activation_sha256: str
    definition_sha256: str
    bootstrap_proposal_sha256: str
    initial_autonomy_state_sha256: str
    autonomy_plan_sha256: str
    initial_cadence_sha256: str
    member_census_sha256: str
    deficit_evidence_sha256: str
    phase_sha256: str
    member_capability_ids: tuple[str, ...]
    deficit_counts: tuple[tuple[str, int], ...]
    observed_metadata_dependencies: tuple[ClonePayloadDependency, ...]


def _wire(record):
    return (json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")


def _fail():
    invalid("BAMF_CLONE_INITIAL_CADENCE_SOURCE_DRIFT")


class _OriginalRecords:
    """Select strict native JSON and bounded directory membership under source locks."""

    def __init__(self, files):
        self.files = files
        self.dependencies = {}
        self.directories = {}

    def record(self, relative, *, selected=True):
        path = self.files.root / relative
        raw = self.files.read(path)
        record = _decode_record(raw)
        if not isinstance(record, dict) or _wire(record) != raw:
            _fail()
        dependency = ClonePayloadDependency("run-file", relative, sha(raw), len(raw))
        if selected and self.dependencies.setdefault(relative, dependency) != dependency:
            _fail()
        return record

    def names(self, relative, maximum):
        path = self.files.root / relative
        try:
            info = path.lstat()
            device = self.files.root.stat().st_dev
            for ancestor in (path, *path.parents):
                if ancestor == self.files.root:
                    break
                if (ancestor.resolve() != ancestor or not ancestor.is_dir() or ancestor.is_mount()
                        or ancestor.stat().st_dev != device):
                    _fail()
            names = tuple(sorted(item.name for item in islice(path.iterdir(), maximum + 1)))
            if len(names) > maximum or _stamp(path.lstat()) != _stamp(info):
                _fail()
        except OSError:
            _fail()
        observed = (_stamp(info), names, maximum)
        if self.directories.setdefault(relative, observed) != observed:
            _fail()
        return names

    def require_current(self):
        for relative, (_identity, _names, maximum) in tuple(self.directories.items()):
            self.names(relative, maximum)
        self.files.require_current()


def _initial_state(records, run_id, maximum):
    # Unlike ordinary cadence recovery, require the existing pointer and exact
    # complete linear structural ancestry without healing or claiming phase law.
    expected_root_names = ("current.json", "states")
    if records.names("active-grade-cadence", len(expected_root_names)) != expected_root_names:
        _fail()
    names = records.names("active-grade-cadence/states", maximum)
    states = {}
    for name in names:
        if Path(name).suffix != ".json" or len(Path(name).stem) != SHA256_HEX_LENGTH:
            _fail()
        raw = records.record("active-grade-cadence/states/" + name)
        state = cadence_state_from_record(raw)
        if (state.run_id != run_id or name != state.cadence_sha256 + ".json"
                or type(state.phase_round) is not int
                or _wire(state.to_record()) != _wire(raw) or state.revision in states):
            _fail()
        states[state.revision] = state
    if not states or set(states) != set(range(len(states))):
        _fail()
    for index in range(1, len(states)):
        if states[index].predecessor_sha256 != states[index - 1].cadence_sha256:
            _fail()
    if records.record("active-grade-cadence/current.json") != {
            "schema": CADENCE_POINTER_SCHEMA,
            "cadence_sha256": states[len(states) - 1].cadence_sha256}:
        _fail()
    initial = states[0]
    _require_initial_main((initial,))
    return initial


def _genesis_release(records, historical, genesis):
    raw = records.record("factory-releases/" + genesis.factory_release_sha256 + ".json")
    expected = raw.pop("factory_release_sha256", None)
    if expected != genesis.factory_release_sha256:
        _fail()
    release = ExecutableFactoryRelease.from_manifest(raw, expected)
    release.verify_semantic_catalog(historical.records["compiler_features"]["factory_semantic_catalog"])
    release.require_foundation_capability_ids()
    return release


def _bootstrap(records, state, genesis, historical, release):
    activation = records.record("generated-grades/activations/" + state.active_grade_activation_sha256 + ".json")
    definition_raw = records.record("generated-grades/definitions/" + state.active_grade_definition_sha256 + ".json")
    definition = definition_from_record(definition_raw)
    active = active_from_record(activation, definition)
    original = records.record("generated-grade-proposals/initial-bootstrap/" + active.proposal_sha256 + ".json")
    proposal = InitialGradeBootstrapProposal.from_record(original)
    commit = records.record("generated-grades/commits/" + active.activation_sha256 + ".json")
    if (_wire(definition_record(definition)) != _wire(definition_raw)
            or _wire(active.to_record()) != _wire(activation)
            or _wire(proposal.to_record()) != _wire(original)
            or _wire(_commit_record(active)) != _wire(commit)
            or active.activation_sha256 != state.active_grade_activation_sha256
            or definition.definition_sha256 != state.active_grade_definition_sha256
            or active.transition_kind != "BOOTSTRAP" or active.transition_reason != REASON
            or active.a09_proposal_sha256 is not None
            or active.a09_snapshot_sha256 != proposal.a09_snapshot_sha256
            or active.a09_closure_sha256 != proposal.a09_closure_sha256
            or active.transition_receipt_sha256 != proposal.proposal_sha256
            or type(proposal.generation) is not int or type(proposal.optimizer_step) is not int
            or type(active.activation_generation) is not int
            or type(proposal.learner_evidence_epoch) is not int or type(proposal.policy_epoch) is not int
            or (proposal.run_id, proposal.generation, proposal.manifest_sha256, proposal.acceptance_sha256)
               != (genesis.run_id, 0, genesis.manifest_sha256, genesis.acceptance_sha256)
            or (active.run_id, active.activation_generation, active.activation_manifest_sha256,
                active.activation_acceptance_sha256) != (genesis.run_id, 0, genesis.manifest_sha256,
                                                        genesis.acceptance_sha256)
            or proposal.optimizer_step != genesis.optimizer_step or genesis.optimizer_step != 0
            or proposal.checkpoint_sha256 != historical.run_identity.initial_candidate_identity_sha256
            or proposal.current_release_sha256 != release.release_sha256):
        _fail()
    policy = _fingerprint({"schema": POLICY_SCHEMA, "selection": "FIRST_EXECUTION_PLAN_GRADE",
                           "factory_release_sha256": release.release_sha256,
                           "capability_ids": list(release.execution_plan.grades[0].capabilities)})
    foot = _fingerprint({"schema": LEARNER_FOOT_SCHEMA, "checkpoint_sha256": proposal.checkpoint_sha256,
                         "optimizer_step": proposal.optimizer_step, "factory_release_sha256": release.release_sha256,
                         "qualification_epoch": proposal.learner_evidence_epoch})
    if (proposal.policy_sha256 != policy or proposal.learner_foot_sha256 != foot
            or seal_initial_grade_bootstrap(proposal, release) != active.definition):
        _fail()
    return active, proposal


def _original_autonomy(records, release):
    plan = build_live_autonomy_plan(release, LEGACY_SOURCE)
    ledger = initial_evidence_ledger(release, plan=plan)
    native = json.loads(_canonical({"schema": STATE_SCHEMA, "factory_release_sha256": release.release_sha256,
                                    "autonomy_plan_sha256": plan.digest(), "plan": asdict(plan),
                                    "ledger": asdict(ledger)}))
    digest = _fingerprint(native)
    expected_name = f"0000000-{digest[:16]}.json"
    zero_names = tuple(name for name in records.names("autonomy/states", _MAX_AUTONOMY_FILES)
                       if name.startswith("0000000-"))
    if len(zero_names) > _MAX_ZERO_AUTONOMY_FILES or expected_name not in zero_names:
        _fail()
    originals = []
    for name in zero_names:
        original = records.record("autonomy/states/" + name, selected=name == expected_name)
        if original.get("factory_release_sha256") == release.release_sha256:
            originals.append((name, original))
    if len(originals) != 1 or originals[0][0] != expected_name or _wire(originals[0][1]) != _wire(native):
        _fail()
    original = originals[0][1]
    if _plan_from_json(original["plan"]) != plan or _ledger_from_json(original["ledger"]) != ledger:
        _fail()
    next_action(release, ledger, plan=plan)
    return plan, ledger, digest


def _prove_source(capture, max_checkpoints, max_cadence_states):
    metadata, files, reader, current, _record, tip = capture
    genesis = _protected_chain(reader, tip, max_checkpoints)[0]
    historical, original_acceptance = _authenticate_current_bundle(files, reader, genesis)
    binding = _validate_historical_acceptance_record(
        historical, original_acceptance, expected_acceptance_sha256=genesis.acceptance_sha256,
        expected_candidate_identity_sha256=genesis.candidate_identity_sha256)
    if (genesis.kind != "GENESIS" or genesis.generation != 0
            or historical.run_identity != current.run_identity
            or binding.candidate_identity_sha256 != genesis.candidate_identity_sha256):
        _fail()
    records = _OriginalRecords(files)
    state = _initial_state(records, tip.run_id, max_cadence_states)
    release = _genesis_release(records, historical, genesis)
    active, proposal = _bootstrap(records, state, genesis, historical, release)
    plan, ledger, autonomy_digest = _original_autonomy(records, release)
    projection = _active_member_projection(release, active)
    # The existing pure policy helpers consume these structural projections;
    # no lawful frontier or cadence issuer capability is minted or returned.
    members = SimpleNamespace(capabilities=tuple(SimpleNamespace(capability_id=cap, semantic_ids=semantics)
                                               for cap, semantics in projection))
    ids = member_capabilities(members)
    census = member_census_digest(members)
    checkpoint = Checkpoint(proposal.checkpoint_sha256, f"bamf-bundles/{genesis.manifest_sha256}", 0, True)
    epoch = SimpleNamespace(evidence_ledger=ledger, current_release=release, autonomy_plan=plan, checkpoint=checkpoint)
    counts, deficit = deficits(epoch, ids)
    phase = _phase_digest(activation_sha256=active.activation_sha256, definition_sha256=active.definition.definition_sha256,
                          cadence_epoch=0, member_census_sha256=census, phase=state.phase, phase_round=0,
                          capability_ids=ids, deficit_evidence_sha256=deficit)
    if (ids != state.phase_capability_ids or census != state.member_census_sha256
            or deficit != state.deficit_evidence_sha256 or phase != state.phase_sha256):
        _fail()
    _require_registry_current(files.root, historical, genesis)
    records.require_current()
    if _tip(reader, _decode_record(files.read(files.root / "bamf-state.json"))) != tip:
        _fail()
    reader.assert_current()
    return InitialCadenceSourceWitness(
        metadata.run_id, metadata.manifest_sha256, tip.digest, genesis.manifest_sha256, genesis.digest,
        proposal.checkpoint_sha256, active.activation_sha256, active.definition.definition_sha256,
        proposal.proposal_sha256, autonomy_digest, plan.digest(), state.cadence_sha256, census,
        deficit, phase, ids, tuple(sorted(counts.items())), tuple(records.dependencies[key]
                                                                for key in sorted(records.dependencies)))


def inspect_quiescent_initial_cadence_source(
        run_dir: Path, source_database: Path, *, expected_manifest_sha256: str,
        expected_acceptance_sha256: str, max_checkpoints: int, max_metadata_bytes: int,
        max_tensor_file_bytes: int, max_cadence_states: int) -> InitialCadenceSourceWitness:
    """Prove one original generation-zero root from the protected closed source.

    Later cadence transitions, A09 historical readiness, teacher history and
    destination admission remain independently required. No numerical content
    is read and nothing is repaired, persisted, imported or resumed.
    """
    if type(max_cadence_states) is not int or not 1 <= max_cadence_states <= _MAX_CADENCE_STATES:
        _fail()
    with _locked_quiescent_study_source(
            run_dir, source_database, expected_manifest_sha256=expected_manifest_sha256,
            expected_acceptance_sha256=expected_acceptance_sha256, max_checkpoints=max_checkpoints,
            max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes) as capture:
        return _prove_source(capture, max_checkpoints, max_cadence_states)
