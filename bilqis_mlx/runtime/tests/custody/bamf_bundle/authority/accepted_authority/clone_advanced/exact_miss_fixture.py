"""Native C05 gold-blind exact-miss custody on the synthetic accepted donor."""
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.runtime._factory_identity_evaluation import _raw_issue_owner_evaluation
from bilqis_mlx.runtime.baseline.lifecycle import BaselineLedger
from bilqis_mlx.runtime.capability_retention import Decision, DecisionStatus
from bilqis_mlx.runtime.exact_miss_replay import (
    capture_accepted_parent_exact_misses, issue_exact_miss_authority,
)
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import next_accepted_step
from bilqis_mlx.runtime.tests.teacher.priority.exact_replay.test_exact_miss_replay import _fixture


CAPABILITY = "Z.C0"  # The synthetic donor's actual sealed Factory release.


def publish_exact_miss(fixture, *, portable=True, ordinal=1, attempted=(), delivered=(),
                       factory_release_sha256=None, capability=CAPABILITY, attempt_ordinal=None):
    evidence = fixture._evidence(capability=capability, grade="Z")
    assessment, instruments, _rows = _fixture(capability, "Z")
    capture = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id=fixture.tip.run_id,
        accepted_generation=fixture.tip.generation,
        accepted_manifest_sha256=fixture.tip.manifest_sha256,
        factory_release_sha256=factory_release_sha256 or fixture.tip.factory_release_sha256,
        retention_policy_epoch_sha256="a" * 64)
    parent = fixture.parent.retained_state
    candidate = next_accepted_step(parent, fixture.parent.extents)
    decision = Decision(DecisionStatus.REJECT, evidence["retention_reason"],
                        assessment.generation_digest, "b" * 64, "c" * 64, "d" * 64)
    evaluation = _raw_issue_owner_evaluation(
        decision, candidate_identity_digest(parent), candidate_identity_digest(candidate), None,
        parent_state=parent, candidate_state=candidate, baseline_ledger=BaselineLedger.empty(),
        accepted_parent_exact_miss_capture=capture)
    evidence.update(
        decision=issue_factory_retention_decision(evaluation).to_record(),
        exact_misses=list(capture), exact_miss_authority=issue_exact_miss_authority(evaluation),
        exact_replay_attempted=list(attempted), exact_replay_delivered=list(delivered),
        rejection_attempt_ordinal=ordinal if attempt_ordinal is None else attempt_ordinal,
        rejection_journal_ordinal=ordinal)
    receipt, _ = fixture._publish_rejection(evidence, portable=portable)
    return receipt, tuple(capture)
