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

## Remaining clone qualification

The separate B12 object, signed/historical C09 dependency, feature/factory,
path-bound correction/cadence/event and destination custody contracts must be
qualified before an import or a clone-capable command exists. Start with a
synthetic owner-published generation-zero fixture: authenticate exact bundle
manifest, sidecars, detached tensor object and immutable current feature/factory
artifacts; select only the run-associated transitive references; retain the exact
owner-issued existing genesis trust (never construct new trust from supplied
bytes). Stage an independent bounded destination data plane and file custody,
verify exact bytes/optimizer/authority before any publication, then prove ordinary
native cold resume in the separate destination process. Source and receiver use
explicit data-plane identities; writable source and destination paths cannot
alias. No machine-wide database/archive/trust copy, fabricated protected rows,
source mutation, historical rollback or partial published destination.

Incremental accepted history and path-bound correction/event authority require
additional owner-native proof. A source beyond the qualified profile must be
refused, not silently reduced to genesis or an incomplete dependency graph.
Actual external learner clone, A/B launch and any training remain separate
operator-authorized activities requiring exact source and destination admission,
real host and owned capacity and native process memory safeguards. A synthetic
structural proof needs no real learner update.
