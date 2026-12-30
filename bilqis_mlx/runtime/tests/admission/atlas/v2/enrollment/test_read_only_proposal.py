"""Production genesis custody, synthetic signer, and real read-only proposal receipts."""
from contextlib import redirect_stdout
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
import unittest
from unittest.mock import patch

from bilqis_mlx.data_plane import close_data_planes
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost
from bilqis_mlx.runtime.atlas_admission import (
    ResourceCeilingV2, issue_atlas_lease_v2, persist_accepted_atlas_lease_v2,
)
from bilqis_mlx.runtime.atlas_enrollment_proposal.inspection import build_accepted_atlas_enrollment_proposal
from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import _reset_execution_cache_owner_for_tests
from bilqis_mlx.runtime.jit_adoption import _accepted_lease_run_identity
from bilqis_mlx.runtime.tests.admission.atlas.test_atlas_admission import _REGISTRY, _scope
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import publish_genesis, shape_patch
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import host_source_authority_patch
from bilqis_mlx.runtime.tests.custody.data_plane.base import DataPlaneCase
from bilqis_mlx.learning.tests.test_atlas_salience import _signed
from scripts.bamf.enrollment.proposal import main
import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint


def _stamps(root):
    return {str(p.relative_to(root)): (p.stat().st_ino, p.stat().st_size,
            p.stat().st_mtime_ns, p.stat().st_ctime_ns, sha256(p.read_bytes()).hexdigest())
            for p in root.rglob('*') if p.is_file()}


class ReadOnlyAtlasProposalTests(DataPlaneCase):
    def tearDown(self):
        _reset_execution_cache_owner_for_tests()
        super().tearDown()

    def _proposal(self, run, path, approval='fixture-approved-atlas'):
        before = _stamps(self.root)
        with host_source_authority_patch(_REGISTRY), patch(
                'bilqis_mlx.runtime.bamf_bundle.accepted_runtime.load_accepted_generation',
                side_effect=AssertionError('proposal must not hydrate learner')):
            report = build_accepted_atlas_enrollment_proposal(run, path, approval)
        self.assertEqual(_stamps(self.root), before)
        return report

    def test_real_genesis_absent_and_valid_lease_readback_without_writes(self):
        root = self.root.resolve(strict=True)
        run = root / 'run'
        path = root / 'plane.sqlite3'
        with shape_patch(), patch.object(mlx_checkpoint, 'assert_headroom'):
            pointer = publish_genesis(run, run_seed=543, source_authority_registry=_REGISTRY)
        close_data_planes()
        absent = self._proposal(run, path)
        self.assertEqual(absent['authority'], 'NON_AUTHORITATIVE_PROPOSAL_ONLY')
        self.assertEqual(absent['requested_run_seed'], 543)
        self.assertEqual(absent['accepted_manifest_sha256'], pointer['manifest_sha256'])
        self.assertEqual(absent['accepted_generation'], 0)
        self.assertEqual(absent['optimizer_step'], 0)
        self.assertEqual(absent['source_authority_registry_sha256'], _REGISTRY.digest)
        self.assertEqual(absent['existing_lease'], {'status': 'ABSENT', 'lease_sha256': None})
        self.assertEqual([key['owner_id'] for key in absent['eligible_atlas_approval_signers']],
                         [_REGISTRY.keys[0].owner_id])
        with shape_patch(), host_source_authority_patch(_REGISTRY):
            student = load_accepted_generation(run)
            identity = _accepted_lease_run_identity(student.run_identity)
            approval = _signed(replace(_scope(), atlas_release_sha256=student.run_identity.initial_release_digest))
            lease = issue_atlas_lease_v2('fixture-lease', identity, approval,
                ResourceCeilingV2(2, 4, 16_384, 2_000_000_000, 150_000_000_000),
                requested_at='fixture-time', human_command_sha256='f' * 64,
                human_started=True, registry=_REGISTRY)
            persist_accepted_atlas_lease_v2(run, lease, source_authority=AcceptedRuntimeHost(run).source_authority())
        _reset_execution_cache_owner_for_tests()
        close_data_planes()
        before = _stamps(self.root)
        stdout = StringIO()
        with host_source_authority_patch(_REGISTRY), redirect_stdout(stdout):
            self.assertEqual(main(['--run-dir', str(run), '--data-plane', str(path),
                                   '--approval-id', 'fixture-approved-atlas']), 0)
        present = json.loads(stdout.getvalue())
        self.assertEqual(present['existing_lease'], {'status': 'PRESENT_VALID', 'lease_sha256': lease.digest()})
        self.assertEqual(present['accepted_manifest_sha256'], absent['accepted_manifest_sha256'])
        self.assertEqual(_stamps(self.root), before)
        self.assertNotIn(approval.signature_hex, stdout.getvalue())
        reference = run / 'autonomy' / 'atlas-admission' / 'v2' / 'current.json'
        corrupt = json.loads(reference.read_text())
        corrupt['run_identity_digest'] = '0' * 64
        reference.write_text(json.dumps(corrupt))  # isolated negative fixture only
        before = _stamps(self.root)
        with host_source_authority_patch(_REGISTRY), self.assertRaises(BilqisError) as error:
            build_accepted_atlas_enrollment_proposal(run, path, 'fixture-approved-atlas')
        self.assertEqual(error.exception.context['reason'], 'BAMF_ATLAS_LEASE_V2_READ_FAILED')
        self.assertEqual(_stamps(self.root), before)
        pointer_path = run / 'bamf-state.json'
        invalid_pointer = json.loads(pointer_path.read_text())
        invalid_pointer['generation'] = 1
        pointer_path.write_text(json.dumps(invalid_pointer))  # isolated negative fixture only
        before = _stamps(self.root)
        with host_source_authority_patch(_REGISTRY), self.assertRaises(BilqisError) as error:
            build_accepted_atlas_enrollment_proposal(run, path, 'fixture-approved-atlas')
        self.assertEqual(error.exception.context['reason'], 'BAMF_ENROLLMENT_PROPOSAL_ACCEPTED_TIP_DRIFT')
        self.assertEqual(_stamps(self.root), before)
