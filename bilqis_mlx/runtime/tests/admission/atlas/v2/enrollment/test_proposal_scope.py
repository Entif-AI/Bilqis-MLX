"""Atlas proposal eligibility uses the exact C09 dependency scope."""
import unittest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.atlas_lease_contracts import atlas_approval_scope_matches
from bilqis_mlx.runtime.atlas_revalidation import (
    SourceAuthorityKey, SourceAuthorityRegistry, SourceAuthorityScope,
)
from bilqis_mlx.semantics.cognitive_dependencies import DependencyKind, DependencyRef


def _registry():
    records = (
        ('broad', '1', DependencyKind.ARTIFACT, 'atlas-approval:'),
        ('other', '2', DependencyKind.ARTIFACT, 'atlas-approval:other/'),
        ('specific', '3', DependencyKind.ARTIFACT, 'atlas-approval:owner/'),
        ('wrong-kind', '4', DependencyKind.SOURCE, 'atlas-approval:owner/'),
    )
    return SourceAuthorityRegistry(tuple(
        SourceAuthorityKey(owner, key * 64, (SourceAuthorityScope(kind, prefix),))
        for owner, key, kind, prefix in records))


class ProposalScopeTests(unittest.TestCase):
    def test_concrete_id_matches_broad_and_specific_scope_only(self):
        registry = _registry()
        dependency, matches = atlas_approval_scope_matches(registry, 'owner/one')
        self.assertEqual(dependency, DependencyRef(DependencyKind.ARTIFACT, 'atlas-approval:owner/one'))
        self.assertEqual([entry[0].owner_id for entry in matches], ['broad', 'specific'])
        for key, scopes in matches:
            registry.require_claimed_authority(key.owner_id, dependency, key.public_key_hex)
            self.assertTrue(all(dependency.key.startswith(scope.key_prefix) for scope in scopes))
        for key in registry.keys:
            if key.owner_id not in {'broad', 'specific'}:
                with self.assertRaises(BilqisError):
                    registry.require_claimed_authority(key.owner_id, dependency, key.public_key_hex)

    def test_no_matching_scope_is_empty_not_a_grant(self):
        registry = SourceAuthorityRegistry((_registry().keys[2],))
        _, matches = atlas_approval_scope_matches(registry, 'other/one')
        self.assertEqual(matches, ())

    def test_missing_id_and_untyped_registry_rejected(self):
        for registry, identifier in ((_registry(), ''), ({}, 'owner/one')):
            with self.subTest(identifier=identifier), self.assertRaises(BilqisError):
                atlas_approval_scope_matches(registry, identifier)
