# Run-scoped accepted-checkpoint clone contract (#1773)

An isolated comparison requires the same exact accepted BAMF student, optimizer,
seed and authority at both destinations. A filesystem manifest or tensor copy
alone is insufficient. The destination must preserve the source accepted identity
without sharing writable source custody or importing unrelated workstation data.

## Implemented source-authority census

The B13-owned `publication.clone.census.capture_current_run_authority`
selects one exact current protected accepted checkpoint and its genesis-rooted
incremental checkpoint chain. It is an internal custody primitive, not a clone or
launch command. Its inputs are the canonical run directory, exact expected current
manifest and checkpoint digests, the live native operator custody token, an
already-open current source data-plane handle, and an explicit checkpoint-count
bound between 1 and 4096. A caller cannot provide another run's pointer, a
historical accepted checkpoint, an expired/other-run operator token or a fresh
unrelated database. An audit-backfill root requires separate historical proof and
is refused by this census.

The owner validates canonical filesystem pointer/current native bundle and
acceptance, compares the protected tip's identity and exact accepted manifest,
acceptance/optimizer/factory/semantic/candidate commitments, walks only
content-addressed B13 parent checkpoint rows using the protected-tip CAS owner
relation, and verifies the existing canonical indexed genesis trust witness
against the chain's genesis checkpoint. Prepared-candidate, accepted-candidate
and later C05 parent identities retain their native distinct meanings; the
census does not manufacture equality between them. The current pointer,
acceptance/bundle identity, protected tip and genesis witness are checked again
under writer custody before return. The result orders only the selected run's
immutable checkpoint records from genesis to current, with the exact trust
witness digest. It grants no destination authority.

The data-plane owner pins the already-open source connection and its original
file device/inode for the synchronous census, rejecting configuration mismatch
or file replacement before/during the call. It cannot create or upgrade a
second database. Native verified-file integrity cache updates may occur in the
explicitly bound source plane; accepted source authority, pointer, optimizer and
other runs are not changed. This is not a cold read-only SQLite export yet.

## Implemented private genesis staging profile

The `publication.clone.payload.capture_genesis_clone_payload` and
`publication.clone.genesis_scope.qualify_genesis_clone_source_scope` primitives
select one exact native generation-zero lineage, never older accepted state or
advanced history. Before native reads, canonical selected paths and their
ancestors must be on the original volume (no symlinks or nested mounts), the
bounded manifest digest must match, and detached tensor CAS ownership must be
established. Select exactly the current manifest, sidecars, archive node/objects,
owned detached tensor file object, current feature commitment/artifact and
pinned original factory release, protected B13 checkpoint and existing genesis
trust. Each selected dependency has role, exact identifier, content digest and
byte count; deduplicate by role and identity. An explicit selected-payload byte
ceiling is not a peak-memory or destination disk guarantee.

The first profile requires only canonical generation-zero outbox delivery in
`events.jsonl`: validate native event identity and compare exact emitter bytes
(so extra events, duplicate keys, scalar type drift and stale IDs are refused).
No additional run state or nonempty publication staging, path-bound committed
correction history or pending correction transaction is supported. The source
registry is validated against the independent same-host system authority when
present; it is never copied from a run-local or unrelated trust store. The exact
source pointer, authority, layout, event evidence and payload pins are checked
again before staging can return.

`publication.clone.staging.prepare_genesis_clone_stage` is an internal **private
staging** primitive, not an operator-facing import, public clone or launch. It
requires a current live native source operator token, existing source-plane
binding, exact source manifest/current checkpoint, canonical enclosing staging
parent, explicit payload and staging ceilings and native physical-host reserve
of at least 100 GiB. The enclosing operator must independently authorize and
hard-bound the destination volume/path before *any real use*; this primitive's
conservative metadata/copy factor and accumulated per-write/final actual byte
checks are not a hard enclosing allocation. The newly created private stage
contains one new independent data plane and `run/` directory. A one-use
in-process staging custody token binds exact source run/plane/checkpoint,
destination root original device/inode, exact database open-time identity,
process/thread and private directory permissions. B12 objects are copied only
through their owner methods, large CAS files are copied to independently owned
inodes, and an owner B13 transaction transfers the exact already-authenticated
source genesis trust/checkpoint and protected tip into the empty private plane.
No caller-supplied trust bytes, directly fabricated protected records, broad
SQLite/archive copy, source tensor hydration or writable source hardlinks.

The private pointer is installed only after B12/B13 staging succeeds; it is not
an external publication or run approval. The exact source profile and data-plane
identity are checked again before success. Any failure, including final source
binding drift, removes only the positively identified private stage; a replaced
or escaped tree is not deleted. Ordinary cold hydration must independently
qualify the private stage before any future destination publication.

Synthetic proof: two separately writable private stage roots, exact same
native owner-published genesis/checkpoint/optimizer identity, ordinary native
cold hydration in separate processes, unrelated source run's node absent and
three distinct owned CAS inodes. One tiny *synthetic* accepted successor in
one stage leaves the source and other stage unchanged. The focused tests use
an explicit small fixture disk reserve only after verifying the production
caller requested at least 100 GiB; actual local host witness separately executes
the native staging path with the real 100 GiB reserve. No real learner training,
external learner clone or extra assessment is part of structural qualification.

## Advanced source-only accepted history profile

`publication.clone.historical_payload.capture_historical_clone_payload`
authenticates every genesis-rooted B13 checkpoint against native tensor-thin
historical acceptance, lineage, release and the B12 node index. It selects
exact historical manifests, sidecars, acceptance files, node and checkpoint
objects and genesis trust, each checkpoint-bound feature commitment and
artifact with exact predecessor or reuse lineage, and its sealed birth Factory
release. No external Atlas/source artifact or adopted different Factory release
is qualified by this source profile. Only the current accepted detached tensor is
selected. An obsolete ancestor tensor may be absent. A foreign or contradictory
node index, unsafe path, acceptance mismatch or payload drift is refused.

`publication.clone.c09_history.capture_current_correction_history` authenticates
the canonical signed correction event family under the existing source C09
ledger lock and independent, identical same-host registry for every accepted
checkpoint. It checks each exact path-bound committed history and refuses a
prepared transaction without recovering it. Other C09 families remain outside
this source profile. No history reference is written to the source or reissued
at a destination.

`publication.clone.event_lineage.capture_accepted_journal_lineage` composes
these source-only proofs under live B13 operator and existing pointer/C09
locks. The exact ledger includes every native accepted outbox byte in generation
and event order and every exact signed C09 correction at a complete accepted
outbox boundary for its generation. A native C16.3 rejection in that boundary
is admitted only with exact historical accepted registry and mature C03 visit
identity, native rejection receipt, native per-generation journal and attempt
ordering, and an ordinary HOW fold (when present) under strict replay. Portable
signed rejections use their inline authority and exact receipt identity; legacy
requires all three original CAS authority, rejection and visit objects. The
source performs no event-index/projection rebuild. The native inline
gold-blind C05 exact-miss recipe and replay attempt/delivery digests are also
selected through the authenticated rejection row. The exact authority binds
the C05 decision evidence and assessment-generation digest, separately from
the C03 accepted parent candidate identity. Every record is pinned to its
accepted run, generation, manifest, selected capability and sealed Factory
release; capability membership, canonical SHA identities and native
attempt/delivery identities are validated, including target-local digest ownership
across rejection rows and the native one-specimen replay horizon. A native
preflight attempt need not have an earlier journal row. Portable receipts need no additional
CAS, while the strict legacy profile still requires the original authority,
rejection and visit objects. A private native projection folds attempted and
available misses once per generation, without a source event-index write; the
census records their generation/capability, count and canonical digest. No
specimen is materialized and no future teaching/replay eligibility is claimed.

Bootstrap C03 visits, candidate horizon/strict evidence, perfect skips,
resource rejections and other unsupported event families are refused. Every
historical embedded registry must match the independently trusted exact B13
root. Non-null separately committed teacher/cadence authority references
remain unsupported until their own owner closure.

The journal also supports canonical native v1 `BAMF_RUN_STOPPED` observations
at a complete post-genesis accepted outbox boundary. Genesis numerical identity
requires separate original native genesis trust; it is not inferred from the
acceptance-side bootstrap candidate digest. Their receipt digest and repeated
header/body fields must match the exact chronological protected B13 run,
generation, manifest, retained optimizer step and accepted candidate identity.
The supported current v1 record shape includes logical batch size and skipped
visits. Each observation retains its one-based original line occurrence,
receipt digest, native checkpoint digest and exact line digest; no native
event ID is invented. Identical repeated stop receipts are distinct
observations rather than duplicate accepted events. No historical stop
resource witness or reported resume disposition authorizes a new launch,
changes guard admission, confers acceptance or credits a cadence attempt.
Normal receipt digest replay and status reporting retain their existing
behavior. Older unsupported stop schemas, foreign identities, incomplete
outbox chronology and malformed or noncanonical observations fail closed.

The optional cadence source witness observes exact canonical current pointer
and existing state ancestry for the initial native MAIN phase, explaining each
consumed transition or one pending terminal with authenticated accepted or
rejection evidence. This is a **structural** chronology witness. It does not
independently establish the initial active-grade/Factory lawful frontier and
therefore any nonempty cadence requires that additional owner authority before
import. Recovery, boundary, grade/context switches and other terminal families
are refused. No source pointer healing or projection writes occur.

### Original generation-zero cadence bootstrap source (#1819)

`publication.clone.cadence.initial_source.inspect_quiescent_initial_cadence_source`
is an observational inspector of the original MAIN root, not a clone, import,
learner execution, or acceptance capability. It takes the requested current
manifest and acceptance, explicit source database location and bounded
checkpoint, metadata, detached-current-file and cadence-state limits. The
existing quiescent source owner requires existing operator/pointer locks, a
closed read-only database, current protected B13 tip and authenticated
checkpoint chain. The inspector independently reopens the original genesis
metadata and exact acceptance and node lineage, checks the immutable run
identity and current host registry, and rechecks the source database, file
stamps, directory memberships and current tip before return. No old or current
numerical file content is opened. Current pointer and all existing cadence
state records must form a bounded, unique linear canonical **structural** chain;
no later recovery, context, grade, terminal or phase transition is authorized
by that structural observation.

The unique revision-zero, epoch-zero MAIN state selects the original generated
grade activation, definition, publication commit and initial bootstrap proposal.
All original records, including their strict canonical bytes, are required;
there is no current-pointer repair, recreation of a missing original or use of
historical mutable projection. The native owner verifies exact BOOTSTRAP,
genesis manifest/acceptance, immutable Factory release and semantic catalog,
proposal, original A09 snapshot/closure commitments, definition, policy and
learner-foot derivation. The bootstrap checkpoint is the manifest-bound native
run identity's initial *numerical* candidate identity, deliberately distinct
from the B13 generation-zero acceptance's authority candidate digest. The
source owner recompiles the current native plan against the exact historical
accepted executable release and reconstructs the original empty evidence ledger.
The original deterministic zero-event autonomy snapshot file must exist with
exact native plan/ledger/content bindings, and competing zero-event records for
that release are refused. An unrelated release is not an observed selected
dependency. The native active-member projection and cadence policy independently
reproduce the ordered member census, deficit evidence and initial phase digest.
No lawful frontier is minted and original A09 historical readiness remains a
separate proof. The witness lists root/structural metadata observations, not a
complete protected B13 export payload or authorization to clone them.

The exact real synthetic native generation-zero staged bootstrap and selected
cadence source pass positive inspection with no numerical read and unchanged
whole-fixture stamps. Native negative controls include wrong tip or byte/count
budget, missing, tampered or noncanonical original commit, altered original
plan, fully rehashed Boolean phase-round, mismatched original A09 and fully
rehashed substitution of the distinct B13 candidate identity for the initial
numerical identity, source-record symlink and exact per-refusal source stamps.
This one new required native-clone test remains outside the independent
confined microbatch and pre-neural journey; neither previous test set nor source
scope is weakened. The actual stopped source's existing genesis metadata was
also reproduced by the pure native owner calculations: original six Grade A
members and one deficit each, current recompiled original zero-event plan,
member census, deficit and phase all exact. That metadata-only observation does
not qualify the protected closed external donor; the native source-only fixture
qualification is generation zero. Nonempty cadence destination admission
remains refused until independent historical phase/terminal and full source and
destination authority is established. No learner continuation command is added.

Journal order, identities, bytes and authority are rechecked; one cumulative
byte bound includes selected history, journal, rejection CAS dependencies and
cadence files. Missing, duplicate, noncanonical, out-of-order or unsupported
rows fail closed. This source profile does not establish full teacher/cadence,
external Atlas/source/Factory adoption or destination custody and never creates
a destination stage or launches a learner.

Synthetic proof uses a real native accepted genesis, native signed correction,
native accepted successor, exact C03-issued native portable and legacy rejection
with a strict ordinary HOW fold, native gold-blind exact-miss authority and attempted/delivered replay, and initial MAIN cadence structural evidence; old fixture tensor omission, source index drift,
missing existing lock, prepared correction transaction, foreign/duplicate/
uncommitted or unsigned authoritative records, unsafe historical acceptance and
malformed journal chronology are refused. Native historical accepted generation-one
and current generation-two repeated stop observations are source-verified
separately from cadence and acceptance; a stop inside an incomplete outbox or with changed
native checkpoint/receipt identity is refused. The source journal is unchanged
by a successful census. No actual learner data is used.

## Perfect-target-skip original source object witness

The internal `publication.clone.perfect_skip_source.capture_perfect_skip_source`
primitive qualifies the **original** native C05 perfect-target-skip authority and
C03 teacher-visit objects as a separate source-side leaf. A live operator and
existing accepted-pointer read lock bind the canonical current B13 pointer and
protected checkpoint in an existing closed quiescent data-plane reader,
including the run identity. Pointer validation parses only the bounded, pinned
wire bytes. For older parents the outer source census still
owns authenticated B13 ancestry and exact event selection from the pinned
journal; the leaf does not authorize historical rollback.

The shared native perfect-target-skip owner validation checks the event identity,
accepted parent, exact teacher visit, measured baseline comparison and perfect
parent-only assessment. The source path requires both original exact
content-addressed objects, not an independently signed portable rejection.
It reads from a closed source (no SQLite sidecars or new connection capable of
writes), verifies a canonical same-device existing archive and shared archive
lock, pins selected packs and lock inodes to final source currentness, and
bounds raw and compressed metadata before reading. The caller's
cumulative ceiling is for the two selected logical original bytes; compressed
record reads have the native bounded encoding allowance. The same closed
reader retains its independently configured cumulative metadata budget, charged
only after each exact per-object bound succeeds; existing study and detached
file custody use that shared reader. The result includes
the exact original authority/teacher receipt digests and bytes. Unlike ordinary
cadence replay, this path never reconstructs missing CAS, refreshes reference
keys, opens a writable source data plane or rebuilds a derived event index.
Ordinary authenticated skip replay and its existing recovery behavior are
unchanged.

Synthetic verification separately exercises the real native skip issuance,
original C05/C03 archive read and historical metadata validation, and a
real native protected B13 current-tip/read-only root binding. Missing original
objects/lock, foreign pointer/reader identity, wrong event, too-small bound,
escaped pack and oversized legacy inline metadata fail closed without source
mutation. A mixed native exact-miss and normal-stop journal independently cold
qualifies the same source profile and both typed observations without changing
accepted state. This leaf is not yet complete perfect-skip journal/cadence replay;
the advanced source census and destination still refuse unsupported cadence,
perfect skips and independently unqualified source/export/launch authority.

## Private advanced destination stage and cold qualification

`publication.clone.destination.allocation.bounded_clone_allocation` issues a
one-use process/thread-bound **native** destination capability only on the
actual configured attached disk-image mount, with independently verified image
chain, root/device identity, real capacity, stage ceiling, and native physical
host reserve of at least 100 GiB. It never creates files or establishes an
operator's aggregate workspace/ownership permission. An enclosing operator
must independently approve and hard-bound the particular destination before
calling this owner; a directory or caller-reported capacity is insufficient.

`destination.staging.prepare_advanced_clone_stage` selects the exact supported
current source under live operator, existing pointer/C09 locks and an already
opened exact data plane, then consumes that bounded destination capability before
creating a private stage on a different owned mounted device. The stage refuses
any nonempty cadence that lacks independently qualified initial authority, and
all unsupported source profiles. It uses the selected-file and current CAS
owner methods, exact historical B12 node generation/parent metadata, independent
inodes, cumulative per-write envelopes, actual native disk checks and final size
and source recensus. It never copies a broad DB/archive or unrelated run.

Within the exact private destination custody, native B13 transfers the existing
authenticated genesis trust and every exact immutable B13 checkpoint, advancing
the protected tip by native parent-checked CAS in a single transaction. A
separate native C09 owner reissues the exact logical source commitments at the
new stable destination run path only after complete B13 transfer and exact copied
journal validation, with an independently written IDLE transaction and existing
canonical source registry. It cannot copy source reference keys or invent a
new correction. A failure leaves no successful private result; only the
positively identified private stage may be removed. The private pointer is
installed last. The stage remains at its original absolute path because C09 and
other native references depend on that location; renaming or promoting the
stage without owner rebinding is forbidden.

`destination.qualification.qualify_private_advanced_clone_stage` runs in an
independent process bound to the exact stage database and stable run path. It
reconstructs the selected native source-profile digest, ordinary cold loads the
exact B13 student/optimizer and independently rebuilds only destination-derived
cadence/event projections with strict replay. It checks the exact ordinary
current C03 HOW fold when present and independently compares current-generation
exact-miss availability with the native strict priority rejection replay on
the private destination, then rechecks the private source profile. A cold
witness is not a published external clone, experiment approval or trainer
launch permit.

The synthetic native fixture stages two independently writable destinations
with exact accepted generation-one student, optimizer, B12 lineage, signed
C09 correction and native portable C03 rejection/HOW. Independent cold
processes agree on the selected profile and retained-state/teacher digests;
source, two destinations' database, journal and current model tensor inodes
are independent. Old tensor/unrelated run absent; destination history
reissued at the destination path, source unchanged. Native fixture tests mock
only physical mount/allocation boundaries; owner authentication, staging,
reissue, actual file copies and ordinary cold qualification execute normally.
An enclosing actual-host guard witness separately verifies the native attached
image and real physical host reserve before operator use. No actual learner
training or external learner data is used.

## Remaining clone qualification

Live external learner clone/import requires an independently owner-authorized
operator allocation and export right before any writes, a qualified exact
source and stable destination, and supported final publication/launch admission.
Incremental accepted history and signed correction source witnesses have the
limited scope above, including private path-bound correction reissue. Remaining
C09/event families, full cadence historical context and phase owner replay beyond the
source-only original generation-zero bootstrap, additional teacher/rejection dependencies, external source/Factory adoption and explicit
shared reference selection still need canonical owner proof. A source beyond the qualified
first profile is refused, not truncated to genesis or an incomplete dependency
graph. Issue #1773 remains open for the advanced accepted-current-tip path; this
private synthetic slice does not make the #1770 current learner A/B runnable.
