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
source performs no event-index/projection rebuild. Bootstrap C03 visits,
candidate horizon/strict evidence, exact-miss and exact-replay dependencies,
perfect skips, resource rejections and other unsupported event families are
refused. Every historical embedded registry must match the independently
trusted exact B13 root. Non-null separately committed teacher/cadence authority
references remain unsupported until their own owner closure.

The optional cadence source witness observes exact canonical current pointer
and existing state ancestry for the initial native MAIN phase, explaining each
consumed transition or one pending terminal with authenticated accepted or
rejection evidence. This is a **structural** chronology witness. It does not
independently establish the initial active-grade/Factory lawful frontier and
therefore any nonempty cadence requires that additional owner authority before
import. Recovery, boundary, grade/context switches and other terminal families
are refused. No source pointer healing or projection writes occur.

Journal order, identities, bytes and authority are rechecked; one cumulative
byte bound includes selected history, journal, rejection CAS dependencies and
cadence files. Missing, duplicate, noncanonical, out-of-order or unsupported
rows fail closed. This source profile does not establish full teacher/cadence,
external Atlas/source/Factory adoption or destination custody and never creates
a destination stage or launches a learner.

Synthetic proof uses a real native accepted genesis, native signed correction,
native accepted successor, exact C03-issued native portable and legacy rejection
with a strict ordinary HOW fold, and initial MAIN cadence structural evidence; old fixture tensor omission, source index drift,
missing existing lock, prepared correction transaction, foreign/duplicate/
uncommitted or unsigned records, unsafe historical acceptance and malformed
journal chronology are refused. The source journal is unchanged by a successful
census. No actual learner data is used.

## Remaining clone qualification

Live external learner clone/import requires an independently owner-authorized
staging allocation capability before any writes, exact bounded destination and
export rights, and a supported final publication/ordinary resume contract.
Incremental accepted history and signed correction source witnesses have the
limited scope above; path-bound destination correction reissue, remaining
C09/event families, cadence initial owner root/context, bootstrap and additional teacher/rejection
dependencies, external source/Factory adoption and explicit
shared reference selection still need canonical owner proof. A source beyond the qualified
first profile is refused, not truncated to genesis or an incomplete dependency
graph. Issue #1773 remains open for the advanced accepted-current-tip path; this
private synthetic slice does not make the #1770 current learner A/B runnable.
