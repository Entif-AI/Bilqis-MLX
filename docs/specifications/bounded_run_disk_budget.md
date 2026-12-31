# Bounded run-volume disk budget

Issue [#1759](https://github.com/Entif-AI/Bilqis-MLX/issues/1759), preserving
[#1325](https://github.com/Entif-AI/Bilqis-MLX/issues/1325) and ADR-017.

## Independent capacity constraints

Native training's protected host reserve is 100 GiB (107,374,182,400 bytes).
The ordinary single-filesystem disk guard is unchanged. An operator may
explicitly select the bounded disk-image mode on macOS. In that mode the
physical backing filesystem and the bounded run volume have separate measured
free capacities:

- Host: `host_free_bytes >= reserve_bytes + estimated_write_bytes`.
- Run volume: `run_free_bytes >= estimated_write_bytes`.

Both constraints must hold. When the run image is itself stored inside a bounded workspace image, every verified intermediate filesystem must independently accommodate the estimated write. The host reserve cannot be lowered below 100 GiB
in this mode; higher requested reserves remain valid. The run volume does not
need an additional 100 GiB of capacity. The bounded image's total capacity and
any operator aggregate allocation limits are separate from both free-space
observations.

## Backing authority

Set `BILQIS_BOUNDED_RUN_IMAGE` to the canonical absolute path of an attached
macOS sparsebundle or sparse disk image that contains the run. Each budget
witness resolves the image and any backing-image chain through the native
`hdiutil info -plist` attachment inventory. The
mount point, block device and filesystem device identity must agree, and the
proposed write location must resolve within the mounted image on that same
filesystem. Each backing image must actually exist on a different filesystem. When it
resides on another attached image's actual mounted device, the runtime follows
that image until it reaches the genuine backing host filesystem. Every link is
revalidated; missing, ambiguous or cyclic backing chains, stale mounts,
unresolved paths, unrelated locations, and non-Darwin use of this opt-in mode
fail closed. An arbitrary
caller-provided host path or free-space number is not a backing authority.

The runtime calls the filesystem's actual free-space measurement for both
locations. Existing `free_bytes` retains the host-reserve meaning in bounded
mode; explicit `host_free_bytes`, `run_free_bytes`, backing image, run volume
and both sufficiency flags accompany the witness. The verified image chain and
actual intermediate volume free-space readings/combined sufficiency flag are
explicit. The ordinary snapshot format
and existing same-volume guard remain intact.

## Write boundaries and custody

The same guard serves native genesis, resume, tensor staging, content-addressed
tensor adoption and read-adoption, serialized sidecar/manifest writes, and the
locked accepted-generation publication boundary. Genesis still requires human
authorization and publishes zero optimizer steps. The data-plane database and
write destinations must live on the admitted bounded run filesystem. The
operator launch checks both run and data-plane paths before binding custody.

Existing tensor size estimates and A02-sealed vocabulary staging requirements
are preserved. A02 compares its protected reserve against actual host free
space and independently tests the non-reserve portion against actual run-volume
capacity before staging and first publication; no historical contract or
resource receipt is rewritten. Serialized payloads are charged at the real
filesystem allocation block size, including simultaneous file, database and
WAL copies where applicable. The locked publication check uses actual staged
manifest/outbox and acceptance sizes, plus the prepared Factory release when
publishing genesis, as a conservative estimate of remaining metadata writes.

An insufficient preflight or committed-boundary write budget fails before
accepted publication. Native resume translates a typed disk-budget exhaustion
into the existing durable `DISK_RESERVE_REACHED` stop, preserves the last
accepted checkpoint, and records the measured shortfall; no failed visit is
counted as accepted. Missing or unverified backing authority remains an
operator error rather than a resource-exhaustion receipt.

Disk budget snapshots measure actual free space at the write boundary. The
operating system continues to arbitrate concurrent writers. The bounded image
itself is the hard volume-cap mechanism; any separate aggregate ownership limit
must remain enforced by the operator's admission and monitoring system.

## Launch example

Use an already attached, explicitly provisioned bounded run image and isolated
data-plane location. Its backing image may reside inside a separately mounted
bounded workspace; choose the innermost image for this setting. On the native
macOS witness, a host-side read-only mount anchor allowed a nested image to
mount while preventing unmounted fallback writes. The actual backing images
and mounted data remain subject to the operator's ownership and allocation
policy. Replace these example paths with the actual mount and its
backing image. Never point the bounded mode at an unrelated live student's
custody.

~~~sh
BILQIS_BOUNDED_RUN_IMAGE=/absolute/host/path/student-storage.sparsebundle BILQIS_DATA_PLANE=/absolute/mount/path/custody/data-plane.sqlite3 RUN_DIR=/absolute/mount/path/runs npm run student:init -- disposable-example
~~~

Once a student has been explicitly initialized, the same environment applies to
a human-authorized resume:

~~~sh
BILQIS_BOUNDED_RUN_IMAGE=/absolute/host/path/student-storage.sparsebundle BILQIS_DATA_PLANE=/absolute/mount/path/custody/data-plane.sqlite3 RUN_DIR=/absolute/mount/path/runs npm run student:resume -- disposable-example --reserve-gib 100
~~~

Keep both environment settings associated with the run. Do not set this bounded
mode on ordinary same-filesystem runs. Normal reserve-stop behavior and memory
governor configuration remain separate. Starting actual training continues to
require the normal human authorization; a filesystem witness is not a learning
or optimizer-update receipt.

## Proof

- Unit coverage distinguishes adequate host/insufficient volume, insufficient
  host/adequate volume, and both sufficient; rejects an unrelated or unmounted
  path and a reduced bounded-mode host reserve.
- On an existing attached 80 GiB sparsebundle, and independently on a nested
  2 GiB run sparsebundle backed by that workspace, a disposable native
  generation-zero fixture published an actual accepted checkpoint at optimizer
  step zero while the inner volume had less than 100 GiB free. The actual host free-space reading
  satisfied the protected 100 GiB reserve. The nested witness also recorded
  the actual intermediate workspace capacity. No capacity observation was mocked.
- On that same mounted image, a higher requested host reserve prevented genesis
  with no accepted pointer; the native session coordinator emitted a durable
  `DISK_RESERVE_REACHED` receipt before any visit and preserved the accepted
  generation-zero pointer. A write estimate above measured inner capacity failed
  with adequate host reserve; a unit witness rejects inadequate intermediate
  capacity even when both endpoints are adequate. The nested image and read-only
  mount anchor were detached and retired after the disposable proof. All
  temporary fixtures were isolated from actual student data.

## Disposable native owner-live C05 witness

The detached native owner-live C05/B13 fixture accepts the existing bounded
image setting. For this test, provision a fresh disposable fixture directory
on that image. Set `TMPDIR` to its canonical absolute path and
`BILQIS_DATA_PLANE` to a canonical, previously unused database path directly in that directory.
The directory must be owned by the current user and must not permit group or
world writes. Use a fresh database/sidecar/CAS location per test invocation. The
fixture checks the actual image and host headroom before using that temporary
root, pins Python's temporary-file selection to it, and rechecks the run and
database before genesis, accepted C05 successor, and disposable successor
publication. An absent explicit location, pre-existing database, unrelated or redirected
location, or hard-linked database fails before publication. The bound admission
cannot fall back to the ordinary fixture branch if its environment changes. Choose a dedicated fixture directory and
database, never an existing learner's custody.

The bounded branch uses the native 100 GiB host reserve and actual write
budgets throughout, including tensor, CAS, sidecar, database and accepted
publication checks. It does not use the historical ordinary fixture's
codec-only stub or zero-reserve genesis/disposable shortcut. Ordinary
unbound test fixture behavior is unchanged.

For the mounted source-owned witness, with the real pinned canonical A01
fixture and pinned legacy source present in the reviewed checkout, a bounded
test invocation can use:

~~~sh
BILQIS_BOUNDED_RUN_IMAGE=/absolute/host/path/disposable.sparsebundle \
TMPDIR=/absolute/mount/path/disposable-fixture \
BILQIS_DATA_PLANE=/absolute/mount/path/disposable-fixture/plane.sqlite3 \
BILQIS_A01_ATLAS_BUNDLE=/absolute/path/to/pinned/atlas \
python3 -B -m unittest bilqis_mlx.runtime.tests.capability.factory.owner.test_factory_retention_owner_live.FactoryRetentionOwnerLiveTests.test_accepted_c05_candidate_materializes_capability_support
~~~

Use the project's native memory/resource containment when running this
detached fixture. The underlying host reserve and per-volume staging
capacity are measured independently; the test does not allocate a new image
or authorize a production learner launch.

Actual combined native C05/B13 acceptance passed under this fixture path; see
[the exact qualification receipt and scope](c05_detached_baseline_fixture_handoff.md#actual-bounded-native-qualification-2026-12-31).
