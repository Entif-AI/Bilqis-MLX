"""One native source-owned accepted synthetic peer, no fabricated baseline."""
from contextlib import contextmanager
import os
from unittest.mock import patch

from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.runtime.accepted_teacher_custody import derive_c03_successor_bundle
from bilqis_mlx.runtime.baseline.lifecycle import BaselineLedger
from bilqis_mlx.runtime.bamf_bundle import _darwin_source_authority
from bilqis_mlx.runtime.bamf_bundle.records import canonical
from bilqis_mlx.runtime.bamf_bundle.admission import accept_and_publish, load_accepted_generation
from bilqis_mlx.runtime.factory_retention_owner import (bind_current_retention_protection_plan, bind_factory_baseline_successor, evaluate_factory_retention_candidate)
from bilqis_mlx.runtime._factory_identity_evaluation import _finalize_factory_generation_authority
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_operator.session_parts.session_support import _execution_context
from bilqis_mlx.runtime.tests.capability.factory.owner.bamf_c16_2c_witness_support import (
    CAPABILITY, C03_FIXTURE_SEED_OFFSET, real_candidate_training_step,
)
from bilqis_mlx.runtime.tests.capability.factory.retention.factory_retention_live_support import C05_TRAINING_LEARNING_RATE
from bilqis_mlx.runtime.tests.capability.factory.retention.live.owner_live_disk_fixture import fixture_publication_budget
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY


@contextmanager
def fixture_peer_host_registry(root):
    """Bind both native registry reads and currentness to one synthetic file."""
    home = root / "fixture-account"
    directory = home / ".entif-ai" / "bilqis"
    directory.mkdir(parents=True, mode=0o700)
    registry = directory / "source-authority-registry.json"
    registry.write_bytes(canonical(AUTHORITY.to_record()))
    registry.chmod(0o600)
    lock = directory / ".authority-store-lifecycle.lock"
    lock.touch(mode=0o600)
    with patch.object(_darwin_source_authority, "_effective_account_home",
                      return_value=(os.geteuid(), str(home))):
        yield


def establish_measured_peer(root,run,parent,context,atlas):
    """One genuine C03/B12/C05/B13 attempt at the existing fixture seed/rate."""
    with evidence_mode(strict=False):
        accepted,context,artifact,feature=_execution_context(run)
        if accepted.generation!=parent.generation or str(artifact)!=str(atlas.path):
            raise AssertionError("native peer setup drift")
        return _establish(run,accepted,context,artifact,feature)


def _establish(run,parent,context,artifact,feature):
    cache=context._accepted_runtime_host._accepted_cache
    bind_current_retention_protection_plan(context,parent,cache)
    bound,rows,step=real_candidate_training_step(
        run,parent,context,feature,artifact,learning_rate=C05_TRAINING_LEARNING_RATE)
    evaluation=evaluate_factory_retention_candidate(
        context,step.transaction,str(artifact),CAPABILITY,run_dir=run,
        accepted_parent=parent,execution_cache=cache)
    decision=issue_factory_retention_decision(evaluation)
    if (not decision.accepted or evaluation.baseline_transition is None
            or evaluation.baseline_transition.measurement.comparison.capability_id!=CAPABILITY):
        raise AssertionError(f"native synthetic peer was not established: {decision.reason}")
    retained=evaluation.candidate_state
    successor=derive_c03_successor_bundle(
        run,retained,bound,next_seed=bound.identity.selection_seed+C03_FIXTURE_SEED_OFFSET,
        cursor=rows[0]["id"],delivery_events=({"event":"BAMF_GENERATION_ACCEPTED",
                                               "optimizer_step":retained.optimizer_step},),
        candidate_transaction=step.transaction)
    successor=bind_factory_baseline_successor(evaluation,successor)
    decision=_finalize_factory_generation_authority(evaluation,decision,parent,step.transaction,successor)
    with fixture_publication_budget(run, ordinary_reserve_gib=0.) as reserve:
        receipt = accept_and_publish(
            run, successor, retained, decision=decision,
            feature_sha256=successor.extents.factor_map_digest, reserve_gib=reserve,
            training_authorities=step.transaction.training_authorities)
    accepted=load_accepted_generation(run)
    ledger=BaselineLedger.from_optional_record(accepted.baseline_evidence)
    if (receipt["generation"]!=1 or accepted.generation!=1
            or evaluation.baseline_transition.measurement not in ledger.measurements):
        raise AssertionError("native accepted synthetic peer baseline not preserved")
    return accepted
