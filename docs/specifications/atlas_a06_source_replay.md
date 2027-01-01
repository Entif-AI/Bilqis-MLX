# Operation-local A01/A03/A06 source replay (#1810)

A06 rebuilds the source-owned feature schema from the independently registered
A01 Atlas and the three existing released A03 schema families (Boolean, micro,
numeric). The feature manifest, source bindings, schema/role ordering and
ordinary B13/C02 acceptance are unchanged.

## Native owner currentness

One A06 source replay always begins with the actual repository A01 source pin
and a fresh fully authenticated immutable native snapshot, independently of any
caller's process-local snapshot reuse. The internal operation retains the exact
selection and original resolved directory/member file identities (device,
inode, size, modification/change timestamps and link count), and no persistent
cache. The snapshot is local to that operation.

Before each of the three A03 lookups, the A01 owner independently rechecks the
registered pin and the exact original source identity, reads the actual
canonical Atlas manifest and every declared artifact member, verifies the
complete file set, lengths and content digests, and confirms the original
bundle/release, shape policy and active-set identities. Exact file identities
are checked before and after the raw content proof. The already authenticated
local immutable semantic snapshot then enters the existing private
snapshot-aware A03 owner lookup. Each family still separately verifies its
repository registry, exact manifest/body hashes, schema map, source identity
and released adapter. A06 constructs the same canonical feature schema.

The successful operation checks A01 source identity and full raw content a
final time before returning. A changed source selection, mutated/removed
bytes, alias, replacement even with the same bytes, wrong pin, registry or
manifest drift fails closed. No caller-provided snapshot is admitted at this
boundary; a new operation authenticates independently. Existing public A01
and A03 load behavior and their independently governed scopes remain
unchanged. The change introduces no trainer launch flag, accepted publication
shortcut or cross-arm learner-state reuse.

## Actual native evidence

For the repo-pinned A01 artifact containing 24,527,513 payload bytes, the
unchanged source-owned schema has 8 roles, 18 schemas and 18 source bindings,
and the independently built feature manifest is identical before and after.
One local operation measured 2.092s before and 0.477s after; fresh semantic
materializations decreased from four to one, with four additional full raw
A01 proofs (one before each family and one final). Raw content authentication
is not replaced by file stamps. Native tests cover exact old/new feature
parity, poisoned caller context, current pin registry and A03 registry/body
drift, raw member corruption with unchanged stamps, actual owned-copy
same-size/restored-mtime mutation, member disappearance/alias/replacement and
final-boundary mutation.

In the unchanged complete native fixed B.NOT panel case, actual source
initialization used 12 A06 operations: fresh Atlas loads fell from 48 to 12
there (61 to 25 overall), with 60 full raw authentications inside
initialization (12 initial + 48 family/final), 108 exact file identity checks
and 85 total source pin checks. Native B13 census and C09 registry resolution
counts stayed 74 and 195. The case passed in 66.010s after the #1809-only
105.411s; other phases also ran faster on the host, so the observed difference
is not attributable in full to this change. No hosted latency or durable
learning claim is made. Independently admitted synthetic fixture boundaries
substitute A01 alone where source artifacts were already synthetic, preserving
actual A03/A06 validation; the existing unrelated legacy C07 conformance
fixture defect is tracked in #1811.
