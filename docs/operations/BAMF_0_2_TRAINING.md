# BAMF-0.2 continuing training program

Defaults in direct CLI examples differ from `student:resume`. See [Trainer switches](../../README.md#trainer-switches) for both launchers,
including question shuffling, operand swaps and explicit opt-outs.

Status: C14.2 operator contract. This document composes the already accepted BAMF
lifecycle, custody, source-admission and observation surfaces; it does not create a
second trainer, scheduler, source authority or learning gate. The durable student is
started or resumed only by the human operator.

## 1. Read the current program without learning

The continuing developmental program is the packaged
`bilqis.bamf.developmental-program/v1` manifest. Its L0-L4 labels describe semantic
complexity and optional capability packaging. They are not a grade-order scheduler.
The exact current stage intent is derived from the admitted Factory release plus the
current source-coverage/frontier evidence.

Before any owner-started session, inspect the accepted run and current observations:

```sh
npm run train -- --dry-run --resume --run-dir /absolute/path/to/bamf-run
npm run dashboard -- --run-dir /absolute/path/to/bamf-run --once --atlas-details
```

The dry-run must remain neural-inert. The dashboard snapshot is read-only. Missing
learning, mastery, debt or transfer measurements remain `NOT MEASURED`; neither
command may manufacture training results from source coverage, stage metadata or
grade names.

## 2. Source extension is an admission operation

A new source-qualified semantic release is staged through the existing C07 admission
surface. Do not edit the developmental program to smuggle in a new grade, bypass
source rights, or force scheduling precedence.

For an accepted run that needs first atlas-release enrollment, the human operator
uses the existing persisted-admission path:

```sh
npm run train -- --human-run --resume --run-dir /absolute/path/to/bamf-run \
  --admission-policy atlas-release \
  --atlas-admission-scope /absolute/path/to/enrollment-request.json
```

Expected first-enrollment boundary: `ENROLLED`, `ready_for_training: false`, and
`neural_updates: 0`. C07 derives authority from accepted B13/C09 custody; the request
file is not authority by itself. Later semantic releases remain subject to the same
source-qualified prerequisite, coverage, retained-debt and admission contracts.

## 3. Human start and resume

Only after the run is accepted and the operator deliberately chooses to begin or
continue retained learning:

```sh
npm run train -- --human-run --resume --run-dir /absolute/path/to/bamf-run \
  --minutes 90 --reserve-gib 100 --max-visits 1
```

`--minutes 90` is the default bounded wall-clock session. `--reserve-gib 100` is the
production disk floor and must not be reduced merely to make a run continue.
`--max-visits 1` is a conservative first-session bound, not a permanent curriculum
policy. The human may later choose a different finite visit bound while preserving
the same disk reserve and accepted custody.

### Frame-factor memoization (#1715)

Enabled by default: invocation-local reuse of source-qualified child, schema-query and summary
projections inside the compiled frame encoder:

```sh
BILQIS_FRAME_FACTOR_MEMO=0 python3 -m bilqis_mlx.cli train --human-run --resume \
  --run-dir /absolute/path/to/bamf-run --minutes 5 --reserve-gib 100
```

The example opts out for regression testing; source validation and gradient tracking remain in place. The
cache is capped at 256 entries, scoped to the current encoder invocation and
discarded on return or error. A full cache computes uncached rather than failing.
No checkpoint format, disk cache, or cross-visit cache is introduced. Set the
variable to `0` to return to uncached execution; this experiment does not change retention
or scheduler policy. Compare the same batch/steps and checkpoint on both arms;
whole-trainer gains are not established by a kernel benchmark.

### Accepted-parent question cache (#1722)

Enabled by default; inactive under strict mode. Reuses immutable individual
fixed-school parent solve results when the accepted checkpoint, plan, question,
source and evaluator identities are unchanged. Candidate and fresh target
evaluations still run; current scoring and cohort checks are rebuilt.
The cache is process-local, capped at 256 entries and 512 KiB of conservatively
charged Python object storage, with no tensors or disk writes. A full cache
computes uncached. Owner or authority changes clear it; grade-boundary
certification resets it. Set `BILQIS_PARENT_QUESTION_CACHE=0` to return to the original cohort cache. Both caches can be independently disabled; unset their variables or set them to `1` to enable the default behavior.

### Experimental reference preservation rehearsal (#1750)

Set `BILQIS_REFERENCE_REHEARSAL=1` to replace each existing protected-capability
retention-support specimen with a rotating, already-correct fixed-reference
specimen from the accepted parent. Enabled by default in `student:resume`,
off by default in the direct CLI and inactive in strict mode. Use
`BILQIS_REFERENCE_REHEARSAL=0` to opt out.
The visit precomputes reference answers and binds correct specimens once; no
additional training rows, retention criteria, or assessment questions are added.
On multi-step visits one existing support slot per other grade starts with
its protected capability, then rotates among established peers omitted from
the assessment. The visit seed determines the starting peer. Only peers
that fit the step budget are scored. A grade without a support slot receives
no extra row. Same-grade support, prerequisite rehearsal, retention scope
and graduation policy are unchanged. When no correct specimen
or current source authority is available, ordinary rehearsal continues. Reference
preparation may add visit overhead; evaluate net competency growth and throughput
when comparing runs. Set the flag to `0` to opt out on either launcher.

### Experimental reduced learning rate (#1750)

Set `BILQIS_REDUCED_LEARNING_RATE=1` on the ordinary training launch command to
apply one third of the selected teacher learning rate at learning-first optimizer
admission (e.g. 0.0003 becomes 0.0001). Off by default; strict mode is unaffected.
The selected policy identity, other optimizer hyperparameters, teaching specimens,
retention criteria and assessments are unchanged. Policy/displayed learning rates
remain nominal; record the flag alongside experimental run results. Unset it to
restore ordinary rates without resetting the checkpoint. This is an experimental
intervention, not an established long-run improvement: the exact generation-350
replay preserved its target gain and reduced protected losses from four to one
point. Compare sustained competency growth, delayed recall and retention throughput.

### Optional performance sampling

Add `--profile-sampling` to an ordinary human training command only when
diagnosing throughput:

```sh
npm run train -- --human-run --resume --run-dir /absolute/path/to/bamf-run \
  --minutes 5 --reserve-gib 100 --profile-sampling
```

Without this flag, detailed diagnostic phase clocks, B11 observations, and
operator CPU/RSS/disk probes are disabled. Basic progress, resource admission,
and mandatory memory-governor checks remain active. With the flag, diagnostic
phase timing remains enabled throughout the command. The governed trainer samples its operator-thread Python stack at approximately
50 ms intervals for the first 120 seconds, or until a clean stop if sooner. It
writes one diagnostic JSON report in `.trainer-profiles/` beside the run directory
(for this example, `/absolute/path/to/.trainer-profiles/`). The report contains
stack frequencies, sample count, elapsed time, and estimated missed intervals;
the latter and maximum sample gap expose sampling bias when Python cannot run the
sampler promptly. Native GPU internals and other threads are not sampled. This
report also includes a sample-weighted gradient geometry histogram
(`gradient_batch_samples`): logical row count, planned group count, active
physical gradient row count, and compiled-route state when visible. These are
sample counts, not executed-step counts. `compiled_route_cache` reports the
existing process-local compiled-route counters at profile completion, or null
if the kernel module has not loaded. `route_geometry_samples` additionally
reports observed ordinary vector-route decision counts, declared predecessor
edges, maximum fan-in, uniform-chain and empty-dependency classes;
`route_geometry_unmeasured_samples` tracks sampled vector routes whose exact
metadata was unavailable. These are sample-weighted geometry observations,
not per-step counts. See [native route geometry sampling](../architecture/ROUTE_GEOMETRY_SAMPLING.md)
for fields, scope, and coverage. The sampler reads only active-frame
metadata and counters; it adds no gradient materialization or ordinary-path
instrumentation. This is diagnostic wall-clock evidence, not a learning or
custody receipt. No
sampling thread, report directory, or profile writes occur unless the flag is
explicitly supplied on a live `--human-run`. Omit the flag for normal training
and throughput acceptance measurements.

### Cold resume with incomplete historical evidence

An ordinary human resume may report `CADENCE HISTORY DEGRADED` when a cold
cadence reconstruction encounters historical legacy rejections or perfect-target
skips whose original content-addressed authority or teacher receipt is missing.
Only records with matching identity and content digests are eligible for omission. The unavailable
attempts do not count toward cadence exposure; their journal entries and accepted
checkpoints remain unchanged. The derived projection records the omitted count.
Current-generation and portable authority failures, corrupted records, and
`--strict-mode` reconstruction still require complete valid evidence. No receipt
is manufactured to recover missing history.

The operator must never infer learning authority from L0-L4, a grade letter, source
list order, a staged release, or an attractive dashboard value. The admitted Factory,
retention and source authorities remain controlling.

For prevalidated ordinary C05 assessment cohorts, the pinned historical micro
graph is verified once during cohort compilation and once during batch binding.
Each row receives an independent graph copy. Scope is discarded on success
or failure, and the next cohort rechecks the source pins. Strict mode,
unprevalidated entry points and other source graph owners keep their original
verification behavior.

## 4. Daily outcome snapshot

After an owner-started session, capture one read-only snapshot from the exact run:

```sh
npm run dashboard -- --run-dir /absolute/path/to/bamf-run --once --atlas-details
```

Record only values actually present in accepted evidence. A daily operator note may
attach the following fields when measured:

- exact accepted generation/checkpoint and optimizer step;
- admitted Factory release and developmental-program digests;
- source-eligible denominator, source-held count, implementation-uncovered count,
  ready/staged/admitted/exposed/qualified counts;
- selected semantic target and remediation owner when a stage intent exists;
- retained mastery/capability debt already present in accepted evidence;
- delivered visit count and retained optimizer-step change;
- measured capability or retention outcome, if the accepted producer supplies one;
- wall-clock session bound, actual terminal reason, and protected disk reserve.

Unknown fields stay `NOT MEASURED`. A source-qualified implementation hole remains in
the denominator. Source-held evidence remains distinct from implementation debt.
Grade labels are descriptive metadata only and may not change eligibility, debt
visibility, retest access, teacher scoring, promotion gates or delivered workload.

## 5. Result attachment boundary

C14.2 does not initiate a real learner in order to populate this document. Before the
human starts a session, the truthful training-result state is `NOT MEASURED`.

After owner initiation, attach results only from the real accepted run and retain the
exact source receipt or checkpoint identity. Software readiness, source coverage and
green tests are not neural-learning results. If a session stops on `HELD`, disk
reserve, explicit visit/time limit, source/admission failure or another terminal,
record that terminal rather than converting it into a success claim.

Ordinary task lowering retries an operator implementation fingerprint mismatch
once against the original declaration. If the mismatch persists, the trainer
stops with `OPERATOR_RESTART_REQUIRED`, preserves accepted custody, and does
not persist the prepared-task cache or count the interrupted visit as a learning
rejection. Resume with the same command (`--resume`) from a consistent checkout;
the new process will reconstruct its registry. Unrelated errors still follow
their existing recovery policy.

The full command semantics and observation schemas remain in
`docs/operations/BAMF_0_2_RUNBOOK.md`; this C14 guide only states how the continuing
developmental program composes those existing authorities.


### Experimental taught reference panels (#1740)

Set `BILQIS_TAUGHT_REFERENCE_PANEL=1` on a normal (non-strict) training
launch to use the existing stable C05 capability reference panel as an
explicit acquisition lesson. All exact panel questions replace ordinary primary
specimens on every optimizer step, deduplicated by identity. Supplementary rows share the ordinary training batch budget. The original first
six rows are preserved for fallback; batches too small to fit both panels use
the original offer when needed. The target preflight and retention screen compare that same
panel; the ordinary protected-peer and mastery-debt rules are unchanged.
The next target visit measures delayed recall before further instruction.
C05 records comparable target scores in the existing fixed-reference outcome
fields. If reference authority or delivery does not match, the original taught
offer remains the acquisition panel. No held-out evidence becomes a gate.

The student resume command enables this mode by default. It preserves batch size.
A.LINK uses eight questions to show each link direction at both world sizes.
B.COMPOSITE uses eight for balanced two- and three-operator compositions.
B.IDBOOLOPS uses the full twelve-question source cycle, two per operator.
Other Grade A and B capabilities use six. Allow at least 18 direct primary rows
for the largest panel plus fallback. The panel recurs each step. Source
release changes can replace panel identities; do not compare across those
epochs. The flag is off by default; omit it to restore the prior behavior.


### Typed semantic readout and recovery after #1751

Answer-choice candidates now carry typed, source-visible numerical features
separate from their exact custody handles. Boolean values, operator identifiers
and numbers use stable non-hashed representations in both scalar and vectorized
training/assessment. Episode-duration choices preserve actor/temporal role and
duration without encoding the specimen seed. No additional rows or parameters
are allocated; the bounded host feature cache holds at most 192 KiB of vectors.
Boolean and recognized Boolean-operator choices with active canonical Atlas
identities now use the existing trainable full-width identity-bank rows rather
than fixed coordinate blocks. Scalar inference and batched loss use the same
semantic dot product; optimizer participation includes both answer rows.
No new switch or checkpoint migration is required.
Existing checkpoints may initially score differently because their weights
were trained against specimen-specific readout directions. Resume normally and
allow learning and teacher policy to adapt; no checkpoint rewrite is required.

For a recovery run use `--retention-mastery-debt-min-utility 0` (default:
`0.05`). This lowers the minimum normalized quadratic mastery-debt utility
for a regression-bearing trade. Utility must still be strictly positive; the
existing target-improvement, protected-budget and other acceptance conditions
remain in force. It does not disable retention, change question counts, or
introduce a generalization gate. Omit the switch to restore the default.
The legacy `--retention-mature-max-loss` option is not the live BAMF
resume utility threshold.

### Shared semantic-head stabilization trial

Set `BILQIS_FROZEN_SEMANTIC_HEAD=1` when resuming an existing student to
suppress direct output gradients into tied Boolean/operator semantic identity
rows. Their current vectors still score responses; gradients continue to
flow through the readout and backbone, and source-visible identity rows remain
eligible for their input-side updates. Output-only rows are not marked as
optimizer participants, avoiding stale-momentum updates. The default is
`0` (ordinary trainable shared readout); no retention thresholds change.

### Boolean contrast trial

Set `BILQIS_BOOLEAN_CONTRAST=1` to add an auxiliary ranking loss in ordinary
vector training without salience supervision. Default off. Within each physical
microbatch, pair single-decision Boolean rows of the same capability with
opposite supervised answers, in encounter order, without reuse. Each paired
row keeps its ordinary loss and adds softplus of the negative difference
between the positive and negative specimens’ TRUE-minus-FALSE logits.
Unpaired rows retain ordinary loss. No extra rows, held-out labels, inference
changes or retention gates. This objective changes the loss scale. Disable
`BILQIS_FROZEN_SEMANTIC_HEAD` for the initial trial.

### Boolean learning safety

The native pre-push and macOS verification step runs
`bash scripts/quality/ci_checks.sh native-witness`. It checks 16 active
identity vectors for scale, independence and alignment with a common graph
factor. In a temporary run and data plane, seed 543 must retain distinct
signals across six questions each for A.EDGE, A.IDENTITY and A.LINK.
The measured quantity is the Frobenius norm after subtracting the batch
mean divided by the original norm, over the common visible prefix. The
fixed fixture floors are 10% at encoding, 2% at each of three backbone
boundaries and 1% at readout. The regression measured under 2% at encoding
and under 0.5% at readout.

The acquisition check uses the real decision logits and cross entropy.
It updates only a disposable copy of the readout output weights on 12
A.EDGE and A.IDENTITY questions for 256 gradient steps, then applies four
updates on A.LINK. Both immediate and delayed scores must reach 8/12 and
improve by at least two over the initial score. Both must lower mean cross
entropy by at least 0.0001 to rule out near-tie flips. This isolates readout
learnability from teacher choices. It does not test full optimizer
updates, long-term retention or generalization.

During local target assessment, eight consecutive balanced Boolean
candidate panels with one unchanged answer trigger a stderr warning
and a single `boolean-collapse.json` in the run directory. This bounded
snapshot records the run, candidate digests, parent generations,
capabilities, case IDs, gold labels and common answer. A new warning
replaces the previous snapshot. Diversity, a change of answer, a change
of run or an ineligible panel resets the streak. Counts are process-local.
The warning uses already-scored answers even with profiling off.
It adds no inference or training steps and never changes retention or
graduation. Capture failure is advisory.
