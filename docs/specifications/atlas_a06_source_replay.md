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

## C02/B11 projection-local formal feature derivation (#1813)

C02 source input and B11 motif source binding derive every formal feature in
the original projection traversal order. C02 retains alternative concepts;
B11 retains exact frame and source-member handles, schema/membership checks,
and excludes the same absent concepts. Repeated rows remain repeated. The
ordinary single-row owner remains on its independent cold path.

A projection enters the private A01 replay lazily at its first qualified
formal row. It fully authenticates the original selection, materializes a
fresh immutable source snapshot independent of caller-local reuse, and
retains it only inside that projection. Before every subsequent formal type
derivation and every discrete A03 schema lookup, the A01 owner checks the
registered source pin, exact original directory/member identities and actual
raw manifest and every member's bytes and digest. Each formal row separately
derives its native source graph type, validates its semantic reference,
release, ABI index, selected schema revision and permitted role/type, and
runs the existing independent A03 registry, manifest, schema-map and body
qualification against that exact already-authenticated snapshot. Graph and
factor/overflow computation remain unchanged. Full raw authentication is
repeated at successful projection exit; no partial feature tuple is returned
on failure. Empty and nonformal-only derivation never open an A01 replay.
There is no global snapshot cache, caller-supplied replay, cross-projection
or cross-arm authority, and no source read added to gradient execution.

The same original mounted C08 B.AND four-row native vectorized witness
measured 53.993s before and 22.264s after. Both C02 and B11 each derived 27
formal features in four projections: the 54 fresh Atlas materializations
per owner became four full fresh materializations plus 54 full raw
source checks, including projection exit. Across the two owners, there were
still exactly 54 source graph lookups, source type derivations and
independent A03 schema lookups. Strict preparation measured 34.396s before
and 4.727s after (86.3% lower); C02 source preparation 16.376s versus
1.962s, and B11 authority binding 17.306s versus 2.097s. Accepted B13
custody, delivered row identities/source digest, native resource plan and
gradient launch/authority/target receipts were byte-equivalent under their
canonical serialization. These are actual local cold measurements, not a
claim that hosted CI now meets a particular latency target.

The unchanged native fixed B.NOT panel source-parity/no-scheduler/no-
acceptance case also passed in 64.268s. The mounted formal replay controls
cover original ordered cold-row parity and independent A01 despite poisoned
caller-local context, lexical-only/empty fallback, actual owned artifact
mutation before A03/next-row/final, unregistered selection, forged source
reference, wrong graph/type/role/schema revision, and mid-projection A03
source registry drift. The native mounted retained-source case and the
existing gradient source-read traps remain in their original CI groups.
