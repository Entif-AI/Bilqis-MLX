# Incremental CI verification

Tracking: [#1653](https://github.com/Entif-AI/Bilqis-MLX/issues/1653).

## Reuse contract

The code-smell and historical ABI literal scanners retain source-local findings,
including empty findings, in a content-addressed SQLite ledger. The final
changed-path debt comparison and historical ABI source/expected-value validation
still run. A file edit, checker edit, or Python version change invalidates the
affected finding. The smell scanner uses Git blob identities for historical
source and hashes actual worktree bytes for current source.

Local worktrees share a same-account cache in the common Git directory.
Files writable by another account or group are not accepted. Local results
are performance hints within the developer account; hosted CI independently
uses only trusted main artifacts. Set
`BILQIS_VERIFICATION_LEDGER` to choose a different database.
Use `--full` on either scanner or `BILQIS_VERIFICATION_FULL=1` for a cold run.

Hosted quality jobs restore a separate read-only ledger only when the latest
completed main push or scheduled quality workflow succeeded. A newer failed run
forces fresh verification rather than resurrecting older success. The artifact is
bound to its workflow run and attempt; its restored bytes are checked before
use. Fresh writes go to a different database. Only main push/scheduled jobs
publish the result. Missing, expired, corrupted or mismatched evidence falls
back to computation. Weekly scheduled, manually dispatched, and retried workflows perform
fresh verification. The portable aggregate still requires every applicable job.

BAMF readiness has a passing receipt bound to a validated Git source view,
canonical Python test command, actual installed artifact bytes, resolved tools,
runner image, editable-install metadata and execution configuration. The
fingerprint has a 512 MiB byte budget; unavailable or larger environments run
fresh. The required runner uses the same canonical target list from npm and CI,
including its failure on any skipped case.

For normal hosted readiness, Git archives a source view without
`apps/mission-control/` or `docs/evidence/development/`. The archive contains
no Git history and is verified against the selected tree entries, including file
modes and symlink targets. Dependencies install against that view; the required
suite executes in it with Git repository discovery disabled. Frontend and
engineering-evidence edits therefore cannot change this predicate's visible
source. An invalid archive or a failed projected check falls back to the
original full source; no projected pass is minted from a fallback. Full mode,
scheduled verification and retries use the complete checkout. Changes to any
included source invalidate the readiness receipt. The other portable gates
continue to execute.

The changed-path gate finds the governance adoption merge using a logarithmic
first-parent search and uses the ordinary merge base when the branch inherited
main's existing governance. Long-lived branches that adopted governance on
their own still exclude pre-adoption debt and imported mainline changes.


## Measurements

Local M3 Ultra measured full/warm parity: 3,228 smell inspections in 5.81 s
cold and 0.30 s warm; 1,489 ABI literal inspections in 1.61 s cold and 0.31 s
warm. Both output files matched byte for byte; the combined database was
1.2 MiB. The unchanged required readiness targets completed with 37 passes
and no skips in 61.65 s using a single bounded MLX process. The canonical
runner passed all 37 tests on full source in 64.23 s and the independently
archived projected source passed all 37 in 63.23 s, with no skips in either.

The changed-file structure gate previously remained active after 35 s on this
branch; the repaired gate finished in 1.11 s. The changed-file smell gate
finished in 0.50 s with 22 hits and one miss.

Workflow restore and publication are optional accelerators; their failure does
not waive or fail a verification result. Main artifacts expire after 30 days.

## Local pre-push parity

The tracked Husky pre-push hook executes every applicable repository-owned
pull-request CI predicate before Git sends source updates. Hosted workflows
and the hook use the same command groups in `scripts/quality/ci_checks.sh`.
A parity regression checks the workflow inventory against the local gate and
exercises both branch classifications and all semantic shard selections.

The hook reads the actual Git push ref records, requires the checked-out commit
and a clean source tree, fetches the integration base, and blocks stale
candidates. An open GitHub PR supplies its base and title; new branches default
to main, or set `BILQIS_CI_BASE_BRANCH` for another integration target.
Missing pinned CI dependencies block execution rather than allowing dependency
skips. Install the semantic requirements, NumPy 2.4.4, MLX 0.31.1 and the
project dependencies in the selected local Python environment. A semantic
DIFF or FULL plan additionally requires the extraction and Falkor requirements.

The pre-push runner preserves the previous local governance checks and applies
a single-worker 12 GiB MLX limit with caching disabled for test processes.
Failure, timeout, or a changed candidate blocks the push. Hosted CI retains
independent runner-specific proof, CodeQL and GitHub-only orchestration.
Scheduled, manual and publication-only workflows remain hosted.

`npm run prepare` installs Husky and points Git to the tracked `.husky` directory.
This prevents linked worktrees from silently losing hooks when their generated
Husky shim directory is absent. Do not bypass the verification hook.

## Native witness receipt restoration (issue #1796)

On 2026-12-31, the successful
[main workflow run 53018853202](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53018853202)
spent 88 seconds in portable-core and 421 seconds in
[bamf-readiness](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53018853202/job/164167497090).
The native-witness step took 284 seconds and the launch-critical readiness
step 109 seconds. The single mounted B.AND native microbatch test reported
161.789 seconds; 49 readiness tests reported 97.050 seconds. Before that
mounted witness was included, the comparable
[52989242629 main native step](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/52989242629/job/164068064676)
took 96 seconds; the later
[53003273421 native step](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53003273421/job/164115170190)
took 261 seconds including the 156.142-second mounted witness. Queue-only
cancellations, including [53007564929](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53007564929/job/164129636963)
and [52997780724](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/52997780724/job/164096728908),
each ended at 901 seconds with no executed job steps; they are distinct from
test duration. Runner availability remains independently controlled.

The current main log also reported cold restore, a prepared source projection,
FRESH identity-unavailable and no ledger artifact. Ordinary pytest had been
creating its ignored .pytest_cache in the checked source before readiness,
while the exact clean-source predicate correctly refuses ignored paths. A
controlled Git fixture using the tracked ignore policy and production
clean-tree function demonstrated the same passing test creates that ignored
directory and refuses identity; the same test with the cache provider
disabled passes and retains the clean source. Native pytest now explicitly
disables that provider. The hosted native job disables Python bytecode
writes, and dependency installation suppresses generated compilation;
installed artifact hashing remains intact. These are output-custody changes,
not test skips or cache trust exceptions.

The exact mounted microbatch witness now has its own test-local command and
receipt scope, native-microbatch. It resolves the packaged A01 fixture inside
its actual execution source, checks imported project modules originate there,
loads the exact original B.AND method and requires precisely one actual pass
without skip or expected-failure credit. Local pre-push still runs the command
fresh with existing containment. Hosted CI may reuse only its exact matching
passing receipt from the existing trusted successful main artifact, using
the already qualified source projection (no added excluded directories),
the exact command and actual installed environment. Projection failure runs
the original full-source command without minting an identity for the rejected
projection. All other native and portable tests remain required. The existing
latest-main failure supersession, weekly and manual cold verification, and
retry rules are unchanged.

Identity refusal logs expose fixed reason codes, including dirty/ignored
source, projection, installed artifact and byte-budget failures. Source and
environment component digests distinguish actual input changes without
publishing environment values. Fresh command duration and post-check record
refusals remain observable. Hashes and receipts are derived automatically
and stored in the disposable SQLite evidence ledger outside the tracked
repository; no tracked central hash inventory or per-test manual digest
maintenance is introduced.

A successful independent hosted main receipt publication and subsequent exact
warm invocation are required to measure the realized acceleration. The
deterministic cache-poisoning regression and projected witness qualification
establish the corrected contract; a new installed-environment or source
identity refusal still correctly forces fresh work.

Local qualification on 2026-12-31: 33 focused receipt, environment,
projection, canonical-command and local-gate tests passed. The actual same
mounted B.AND witness passed 1/1 without skips in 70.540 seconds against the
validated isolated archive of e62047c4f39ae656294df93d0424be0db466ea7c. The
projection digest d3cef55c7b3277f188b4725a8557678d5151e9e1a8cb5147e2a5b12d783cf40b
was unchanged after execution, including all retained source bytes, modes and
paths. The independent actual process-tree governor observed 3.785 GB peak
with no trip. These measurements qualify the isolated predicate on the local
Mac; the realized hosted warm hit remains to be observed.

The later owner-merged stable route-admission metadata change (#1763) is
included in the current source frontier. It leaves the test-local command
and projection contract unchanged; an earlier projected witness receipt
cannot be reused for those changed runtime bytes. The current-head local
mandatory gate exercises the mounted test on the actual new base, and the
first hosted execution qualifies the current projection before any reuse.


## Independent native groups and component diagnostics (issue #1806)

The trusted quality runner retains the exact source-draw, core contracts,
clone, private study, sampling, pytest, mounted microbatch, learning-safety
and readiness commands as independent groups. The original-root unittest and
pytest commands keep their ordinary exit semantics; a successful but empty,
skipped or expected-failure suite cannot publish a passing reuse receipt.
The actual runner supplies its separate nonempty, unskipped result witness.
Native safety is its own canonical workflow and local pre-push command; every
existing target remains scheduled, and full/retry/scheduled/manual verification
does not consume a previous passing receipt. Group duration, scope and cache
hit/miss are observable without counting cached evidence as new execution.

Cache keys still bind exact source, command, actual installed content/tools,
runner image and included environment. A trusted successful main run can
attach versioned, named **diagnostic** identity components to its PASS receipt.
The bounded immutable restored ledger comparison on a miss reports the actual
prior producer and changed component names, without environment values or
individual secret-bearing fingerprints. Older receipts remain valid under
their exact original key but cannot diagnose absent component provenance.
The diagnostic is never a lookup authority, and relevant/unclassified runner
configuration still participates in the existing aggregate environment
fingerprint. No new volatile environment exclusions are assumed.

The optional native learning-safety production view removes only repository
test Python code from the existing readiness projection under the designated
bilqis_mlx, lib/ithkuil and scripts test roots; all other source and data inputs,
including non-Python test assets, remain. It is a separate Git-exact executable
view with an actual editable installation. The hosted command runs only after
an OS-level source boundary probe denies raw and child access to the original
checkout and broader projection, allows the exact production view, and denies
writes to it. The group verifies its actual installed project origin; the
production-module and file-observation guard refuses excluded dependencies in
the parent and its governed native children, including Python existence queries
and general directory discovery where the selected view differs. Omitted
directory topology is derived from the committed tree and bound separately;
standard project import resolution stays confined to the selected source,
and standard distribution-metadata lookup may enumerate the bound editable
root (not general recursive source discovery).
This is a canonical production-only predicate, not a claim that arbitrary
unobserved host inputs or unrelated production modules are independent. The sandbox executable, command,
source/profile and actual environment remain part of the exact receipt identity.
On unavailable scope, source/installation ambiguity, violation, execution
failure or post-check drift, reset the original editable installation when
needed and run the original full learning-safety command fresh, without reuse
of the narrower result. Scheduled/manual/retry runs remain independent full
cold runs. The mounted microbatch and other groups are deliberately not given
this narrower production-only profile: they use real cross-owner native test
fixtures and require separate exact dependency qualification before narrowing.

The observed [PR #1804 readiness job 164483162827](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53116812045/job/164483162827)
restored a valid trusted main artifact but spent 181.830 seconds on the mounted
microbatch and 95.041 seconds on readiness, both FRESH. The unconditional
native unittest group took 105.799 seconds and the independent learning-safety
fixture approximately 104 seconds. This is measured execution latency,
separate from queue cancellation. These groups are not parallelized on the
shared native device and no additional concurrent runner job is introduced.
An unaffected test-code edit is eligible for the narrowly qualified safety
profile only, not arbitrary unrelated production changes. Actual hosted warm
speed requires a trusted main publication followed by a matching normal
consumer; a local modeled receipt handoff or cold synthetic witness is
reported separately.

### Actual local qualification and remaining latency

On exact source head `3d63964f`, the real confined learning-safety cold
command passed in 41.211 seconds with unchanged selected source and no scope
violation. Its three native geometry traces and recall 6 → 10 → 10, losses
0.6924135983 → 0.4392818660 → 0.5548711121 exactly matched the independently
run ordinary full-source witness. Actual OS original/alias/child descriptor
denial, installed project origins and omitted test existence/import,
recursive/default-directory/descriptor discovery refusals were verified.

A separate same-account **local qualification only** used an isolated
installation of the ordinary required dependencies, actual pre/post installed
content and source identity, and the real native command. Cold execution
took 37.358 seconds, 41.804 seconds total; the actual local PASS receipt was
written mode 0600. A detached control commit `4d1c7c9` changed only omitted
test Python content, then actually rebuilt the broader Git projection in
2.425 seconds. The selected source and environment key matched the earlier
receipt, the actual identity/lookup took 1.626 seconds, and no native child
was invoked. Even including that broader rebuild, the measured local warm
path was 4.051 versus 41.804 seconds (90.3% lower total time); the actual
37.358-second native command was avoided. A second detached control
`cbd1e4ef` changed included production bytes, invalidated the old selected
projection, and produced a different source digest without an unnecessary
native rerun. These controls were not published; the exact feature checkout
was restored. The local qualification ledger is not accepted by hosted CI
and is not used by ordinary mandatory pre-push.

The observed hosted safety fixture was approximately 104 seconds; a genuine
matching hosted warm receipt could avoid that native execution, less measured
identity/setup overhead. Neither that hosted saving nor a total latency
reduction has yet been measured. At the #1807 baseline the mounted microbatch (181.830 seconds)
and readiness (95.041 seconds) still bound the broad readiness projection;
the native raw groups bind full source. Unrelated production changes can
therefore still invalidate these. Actual trusted main publication and the next
natural matching consumer must establish hosted warm timing and distinguish
source from runner/environment component mismatches.

A more powerful microbatch owner boundary was identified as the next qualification:
ordinary B13 publication directly requires the study contract owner, and the
mounted C08 witness uses real cross-owner test fixtures. A candidate scope
must retain those and shared custody/Factory/Atlas inputs, isolate only exact
unrelated private clone implementation/test owner leaves, and prove the real
mounted single-test cold boundary, omitted-source/escape negatives and
unchanged-vs-relevant-input receipt behavior before narrowing its key. The
readiness path similarly requires its own actual launch-critical closure.
No existing assertion, full cold coverage, runner protection or acceptance
threshold is removed to obtain a cache hit.

## Independent heavy native owners and cold critical path

The follow-on changes retain ordinary mandatory local fresh execution of the
full native witness and canonical 56-case readiness. On hosted normal runs,
the mounted C08 owner and four-case pre-neural journey have separate confined
source profiles. Their source selection declarations are in
`scripts/quality/native_verification/owner_scopes.py`, not a central tracked
hash inventory. These exclude exact private clone history and private study
implementation/test owner leaves, unrelated test Python, the other selected
witness's private test owner, named private owner docs and shell scheduling
text. Shared B13 authority, common clone payload/census/allocation, study
contracts/typed records, Atlas/Factory/data and real cross-owner test helpers
remain in the input view. A source-guard refusal never authorizes reuse. The
canonical source profile, command, actual editable installation, source
topology, real installed artifacts and runner identity are bound before and
after. The parent and child guard rejects omitted imports, source observations,
directory and descriptor traversal and unknown subprocesses. The journey's
actual production-requested curriculum frontier Python child re-enters the
guard through the exact builder script and retains its arguments, environment,
script path / import precedence and native source/output checks. Other child
interpreters cannot silently observe the narrower view. Restore the independently
probed broader editable before any later group or fresh fallback. Scheduled,
manual and retry execution retains the original full cold readiness command;
normal journey partition runs the exact one canonical path and remaining
twelve paths, without changing test identity or skipped-test rules.

The [actual combined #1804 macOS job](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53121156532/job/164496896805)
took 18m51s (09:46:34–10:05:25 UTC, January 1), with the combined
133-case native unittest block alone 810.711s. The
[actual #1807 macOS job](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53123507225/job/164504195084)
took 14m24s (10:09:42–10:24:06), still fully cold. Its study suite alone
was 35 cases / 491.037s (494.633s command), clone 77 / 64.838s,
mounted C08 1 / 107.387s, readiness 56 / 61.959s and confined safety
52.580s command. These are observed durations, not a matched hardware
comparison. The group identities enabled attribution but did not yet
establish trusted warm reuse. Native pytest reported 30 passing cases plus
subtests but declined its receipt due to counting passing subtest reports
as top-level selected cases. The follow-on counts only actual top-level
TestReport success, still refusing every failed, skipped or xfailed
subtest; real pytest pass/fail/skip/subtest, deselection and teardown
regressions verify the qualification. Standard-library per-test duration
reporting on Python 3.12+ does not change the native test loader or results.

Actual same-account local source qualification (not hosted producer evidence):
- At `771e31ba`, confined pre-neural journey 4/4 succeeded in 46.029s
  (50.433s command) with exact guarded real builder child, full-content
  pre/post identity and original editable restore. The 12 remaining
  readiness paths actually ran 52/52 in 6.825s, preserving the canonical
  56-case partition. The actual local scoped cold path was 67.091s total,
  warm was 11.759s including broader Git projection rebuild and editable
  reinstallation/restoration, with 2.089s lookup and no native command.
  This 82.5% local reduction used a real detached multi-owner source/test/doc
  and scheduling change; changed shared study contract bytes actually
  invalidated the selected projection instead. No local receipt is trusted
  by hosted CI.
- The mounted C08 expanded private-owner scope also actually ran the
  identical original native single test at `d0bcb233` (68.778s test,
  72.087s command; true pass, source and installed metadata verified).
  A previous separate-process local warm probe found the same source
  digest but a different environment identity and correctly refused
  reuse; its actual native PASS is not represented as a warm pass.
- Two actual runs of the readiness historical source fixture compiled the
  same exact release and canonical graph (5.121s and 2.172s); fresh
  verified manifest/graph decoding was 0.0036s. The four downstream
  pre-neural cases now hold only the class-scoped immutable wire, reconstruct
  independent verified release/graph objects and continue separate actual
  native B13 runs. An actual unrelated-donor fixture hypothesis in study
  measured only 0.0206s preparation + 0.0337s publication; the existing
  cross-run fixtures are retained instead of weakening them for immaterial
  latency savings.

Only two native macOS jobs are now scheduled when the existing expensive
verification policy requires them. The independent `native-study` job
moves (does not duplicate) the exact original seven study targets from
the main hosted native witness. The existing `native-witness` command
remains complete for local pre-push, and the hosted paired commands
execute that same command census. Both jobs declare the same pinned
runner/setup/dependency and acquisition timeout policy. The portable
aggregate requires **both** success when expensive verification applies
and both legitimate skips otherwise. A distinct study ledger artifact
is published/restored only under the existing exact successful trusted
main quality-workflow admission; no new producer authority or branch
protection bypass. The two jobs can use independent runners, not concurrent
native workloads in one MLX device/process.

The observed #1807 14m24s sequential baseline consists of roughly 8m15s
study command and a roughly 6m09s remaining runner path; one duplicate
checkout/dependency setup was around 22s in that observed job. If assigned
independent runners together, the critical path is consequently dominated
by the longer study lane rather than their sum; this is a conditional
projection, not a measured new hosted runtime. Six recent successful
macOS jobs had created-to-start delays 55–160s (median 75.5s), with two
actual concurrent runner allocations (08:05:45–08:25:20 and
08:16:04–08:24:15 UTC). Previous no-step queue cancellations remain
separate evidence that such capacity is not guaranteed. Total native test
work is unchanged; the extra job adds only duplicate setup/identity
overhead and one additional queue request, not additional native test
iterations. Verify actual overlap, total runner time, scope fallback
and trusted warm results on normal hosted runs before claiming savings.
Named current aggregate source/command/platform/tool/distribution/editable
identities and the existing overall environment fingerprint now aid
diagnosis even when the previous producer lacks named components.
No standalone hash of configuration values, environment values, variable
names or individual secret-bearing digests is logged. Actual observed
earlier main and PR jobs used the same image and named installed package
versions yet their aggregate source/environment keys differed; do not
invent an environment exclusion until actual component evidence supports
a qualified alternative.

Final mounted owner local qualification on exact `4e33f522` then passed
the original native C08 witness 1/1 (69.754s test, 73.590s command),
with actual full installed content, selected source and environment
identity matching before and after. The same-process local proof was
90.703s total cold versus 10.985s total warm including 2.418s broader Git
rebuild, real scoped editable reinstall/probe and original restoration
(1.869s identity/lookup). This was an 87.9% local reduction with no
native execution on warm. Detached control `f401f2aa` changed actual
omitted private clone and study implementation, test, owner document
and CI scheduling bytes; receipt identity still matched. Included shared
study-contract byte control `8bc5c7ea` changed the selected source digest
and actually refused the prior projection, with no unnecessary native
rerun. Changes were not published; the exact feature checkout was
restored. This local-only evidence cannot grant hosted reuse and is
separate from the prior independent 4+52 readiness proof.

At the exact final executable source, actual OS original/broader alias and
child denial plus installed-origin probes succeeded. Seven real guarded
negative probes refused omitted private source existence, public module
alias import, ancestor directory discovery, descriptor-relative omitted
access, unknown Python child, omitted other-owner test access and a
journey builder targeting forbidden source output. Each exited 94 with
the required refusal marker; no invalid execution was admitted. Both
source projections remained exact and the original editable was
independently restored.


## Canonical encoders and native study fixture proof

The strict source-contract digest retains every original canonical input and
JSON/SHA-256 wire rule. Exact built-in primitive, tuple/list and dictionary
values avoid redundant generic type dispatch; generic enums, dataclass instances,
Mapping and sequence subclasses keep their existing order, and Mapping virtual
registration remains respected. All keys and nested values are validated anew.
The Atlas frontier encoding likewise reads the actual field layout and each
field of every dataclass each time; scalar fields need no recursive type
redispatch. Neither encoder caches fields, values, serialized bytes, hashes or
prior verification across a call. Every original owner `verify()` boundary,
wire identity, source memo key, error and currentness check remains in place.

The independent full Grade A to Boolean, composite and identification course
construction was performed then discarded by the native Factory fixture. Its
complete source-cohort proof and staged course now run in the required portable
`portable-custody` command via the existing `GradeRevisionTests`, including the
actual complete replacement, scheduler preservation and staged capability
sequence. Native cases still freshly compile their actual historical minimal
Factory projection and independently verify the real successor profile, source
and answer registries and graph; each still initializes and authenticates its
own synthetic B13 run, seed, protected peer where applicable, and separate cold
candidate/negative controls. No donor, optimizer, checkpoint or runtime state is
shared across study cases. The source memo and snapshot mutation/byte-identity
regressions are also required by this unconditional portable command (not the
branch-name-dependent BAMF semantic path). No native test target,
assertion, trust policy or cold/hosted aggregate requirement is removed.

Local instrumented actual native comparison at the unchanged post-#1814 owner
source: the historical accepted candidate-preflight journey passed in 33.136s
before and 29.595s after, with all 33,708 source contract digests and 9,383
frontier encodings still executed (inclusive digest envelopes 7.034→4.055s
and 6.483→5.429s). The actual protected-peer study passed in 57.735s before
#1815, 56.263s after that isolated dual digest change, and 51.523s after this
combined encoder/fixture change. Its live Factory fixture envelope was
6.019→3.389s between the latter two profiles. Independently initialized
synthetic donor identities and numeric margins may differ; the same measured
peer, fixed row identities, target/protected outcome and custody assertions
were retained. The direct real full-Boolean and default fixture comparisons
produced identical canonical release manifests, graph, origin manifest and
registered source/answer identities before and after. These are matched local
instrumented cases, not a hosted critical-path or warm-reuse result. The final
shared mapping validator factors the identical existing key error into one
owner site; it does not alter acceptance, traversal or identity bytes. The
four-minute hosted objective remains open; verify actual natural hosted warm
results and complete cold time after owner integration, with queue time
reported independently.

## Exact hosted artifact-command input boundary (issue #1832)

[The #1830 PR run](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53316060348)
and its signed exact same-tree
[main run](https://github.com/Entif-AI/Bilqis-MLX/actions/runs/53317595001)
reported identical source, canonical command, platform image, installed tools,
distribution bytes and editable metadata for all ten native receipt groups.
Their environment digest was different for every group. The successful main
run published the trusted readiness, study and core ledgers (artifacts
18475340532, 18474137334 and 18473253111).

Both ran GitHub Actions runner 2.338.2. The pinned runner's
[file command manager](https://github.com/actions/runner/blob/d1eb12d4b115c301201de27d667284e1a80f2ab5/src/Runner.Worker/FileCommandManager.cs#L42-L74)
uses a new GUID for every step, including the registered artifact-declaration
and read-only artifact-list commands. These path identities are exported as
`GITHUB_ARTIFACTS` and `GITHUB_ARTIFACTS_LIST`, which were not in the
existing correlation exclusion. No native predicate or quality workflow
consumes either channel. Retaining them in identity consequently invalidates
a receipt even when all real executable inputs match.

The receipt wrapper qualifies the two paths only together, on a hosted
GitHub runner, with exact canonical prefixes and the same lowercase version-4
GUID as the current `GITHUB_ENV` and `GITHUB_OUTPUT`, all in the current
`RUNNER_TEMP/_runner_file_commands` namespace. The qualified pair is
removed from the actual tested child environment, and the resulting exact
execution identity binds a distinct versioned isolation boundary. A missing
or malformed pair, mismatched suffix, foreign parent, or nonhosted runner
retains the environment unchanged; this cannot be promoted to the isolated
boundary. The wrapper binds the same captured environment and isolation mode
used by the child, rechecking the live snapshot before and after execution.
A mode or effective-environment mismatch refuses receipt identity. It
preserves all other inputs, including arbitrary configuration, and does not
read or publish the artifact files, alter the parent environment, or change
the separate provider artifact upload.
It reports only the fixed disposition `VERIFICATION_ARTIFACT_CHANNELS`
(`isolated` or `bound`), never the paths or environment values.

An executable local native result fixture exercises a real Git checkout,
native unittest PASS witness, SQLite receipt producer and restored consumer.
Changing only the qualified GUID pair previously ran the child again; the
corrected wrapper reuses the actual passing receipt without executing the
child. In the matched local fixture the receipt wrapper took 0.218 s fresh
and 0.094 s warm; the actually avoided test command took 0.047 s.
This small proof is a receipt-behavior measurement, not a hosted latency
estimate. The child itself records absence of the two isolated variables
and presence of the ordinary workflow channels. Changed semantic configuration,
changed tracked source, partial/malformed pair, absent pair, and retry
remain fresh. A prior unqualified receipt is not promoted. Hosted reuse
requires the next successful trusted main publication and an exact matching
consumer; this change neither alters latest-main failure supersession
nor permits a retry, scheduled or manual run to bypass fresh coverage.
