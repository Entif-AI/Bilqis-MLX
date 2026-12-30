# Read-only accepted Atlas enrollment proposal

[#1766](https://github.com/Entif-AI/Bilqis-MLX/issues/1766) is an operator-side
proposal surface supporting the separate progression/enrollment work in
[#1739](https://github.com/Entif-AI/Bilqis-MLX/issues/1739).

## Operator command

Use an existing accepted BAMF learner and the exact existing data-plane database
that owns its protected B13 accepted tip. Pass the canonical absolute database
path, with no symbolic-link ancestors; for macOS temporary paths use the actual
`/private/var/...` path rather than its `/var/...` alias. Resolution is the
operator's explicit path selection; the inspection never follows an alias on the
operator's behalf. Stop at a normal operator boundary and
ensure all users of that data plane have closed their ordinary SQLite connections.
The command requires a quiescent database; it refuses an existing `-wal`, `-shm`
or `-journal`, a missing database or schema, an unsafe path, or an observed change
during inspection. It never closes another process, creates or migrates a data
plane, replays recovery, or guesses the correct database path.

```sh
python3 -B -m scripts.bamf.enrollment.proposal \
  --run-dir /absolute/path/to/accepted-bamf-run \
  --data-plane /absolute/path/to/existing-data-plane.sqlite3 \
  --approval-id prospective-source-approval-id
```

The JSON output is `bilqis.c07.atlas-enrollment-proposal/v1` with
`authority: NON_AUTHORITATIVE_PROPOSAL_ONLY`. It names the accepted birth run ID,
seed, initial topology and source release; current accepted generation, manifest,
optimizer step and registry digest; concrete `atlas-approval:<approval-id>`
dependency, exact eligible public signer metadata and matching scope prefixes;
existing lease disposition and digest; and the canonical approval, delta budget,
resource ceiling and enrollment-request field names. A missing eligible signer is
an actionable proposal blocking reason, not a grant.

An absent v2 lease (`ABSENT`), verified current v2 lease (`PRESENT_VALID`), and
verified but distinct legacy v1 lease (`LEGACY_V1_PRESENT`) have distinct
outcomes. Invalid/corrupt or inconsistent authority produces an error, not an
absent-lease result. A valid existing v2 lease requires no new enrollment. Scope
eligibility alone does not establish source rights, audit approval or signature.
The command neither reads nor emits private signing material, signs a request,
sets rights/audit claims or resource consent, creates a lease, nor starts training.
The appropriate external source owner signs the exact source approval. The human
operator then supplies the complete approved enrollment request using the
[training guide's existing first-enrollment procedure](../operations/BAMF_0_2_TRAINING.md#2-source-extension-is-an-admission-operation).

## Read-only custody

Use a narrow quiescent SQLite inspection (`mode=ro&immutable=1`, query-only) after
checking the existing regular database and absence of active journal sidecars;
check database inode, size, change and modification stamps and sidecar absence
again before returning. Immutable-read mode must never be used on an active WAL.
The reader uses validated content-addressed node/object owner reads, existing
read-only shared archive locks and bounded metadata decompression (64 MiB per
record). It exposes no writer and creates no archive lock/cache. The existing
B13 shared pointer lock, manifest node and accepted-tip, acceptance bytes and
exact immutable run-identity/correction-frontier sidecars are independently
compared. Current C09 public trust material is resolved via the owner using an
existing lock only; no private signer path is opened. B13 accepted generation,
initial source-release and trusted registry must agree. C07 checks the exact
current lease and signature against that immutable lineage and current registry,
with bounded lease reads (4 MiB), before rechecking accepted and lease metadata.
The procedure does not hydrate model/optimizer state or assert numerical execution
readiness; actual enrollment independently verifies all ordinary B13/C09/C07
production authority again. Historical state missing a protected accepted tip,
current trusted source registry, or existing required lock needs normal owner
reconciliation outside this read-only command. No automatic fallback writes.

The C09 owner matches the concrete dependency kind and prefix with the same
predicate used during detached-signature verification. A broad `atlas-approval:`
scope and a narrower `atlas-approval:owner/` scope can both authorize the scope
of a prospective `owner/one` approval; a sibling prefix or non-artifact kind
cannot. The existing C13 broad discovery proposal remains a separate compatible
surface. Neither discovery nor an exact scope match is a signature.

## Verification

A real isolated native generation-zero fixture with synthetic public authority
exercises absent and valid v2 lease proposal readback, exact accepted lineage,
zero optimizer steps, registry/signers, and CLI output. The fixture obtains its
synthetic lease through the normal accepted owner path; the proposal itself does
not sign or enroll. Before/after file digests and identity/modification stamps of
all fixture files match during proposal reads. Corrupt lease reference and
accepted-tip mismatch remain typed errors with no writes. Additional controls
cover exact scope positives/negatives, old broad-vs-specific behavior, missing
and live database refusal, archive lock absence, bounded decompression, and a
fixture writer arriving while a read is in progress. A separate host-root fixture
proves missing existing lock refusal and existing-lock registry read without
provisioning or accessing a signer. No real learner, authority store or data plane
is used in these tests.
