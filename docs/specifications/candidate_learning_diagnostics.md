# Opt-in ordinary candidate learning diagnostics (#1770)

A rejected training visit can have real optimizer steps but no newly correct
questions on its paired target panel. The ordinary HOW outcome already reports
the exact target panel and native retention reason; its nominal teacher rate, delivery counts and
final aggregate loss cannot establish the rate actually applied, positive
answer supervision by gold label, or the signed answer margin. This diagnostic adds a small, independently verifiable
observation of existing learner and evaluator work without changing either.

## Launch and output

```sh
BILQIS_LEARNING_DIAGNOSTICS=1 npm run student:resume -- STUDENT --minutes 5
```

The environment flag defaults off, applies to the ordinary human trainer, and
is disabled in strict mode. It composes independently with profile sampling
and the existing learning-rate/rehearsal flags. No additional inference,
retention screen, source draw, optimizer update, or prospective assessment is
requested. Optional scalar readbacks of already computed two-candidate logits
occur only on the currently scored target. They have a cost; use the flag for
bounded diagnosis rather than continuous production measurement.

Look next to the student's run directory, under
`.trainer-learning-diagnostics/STUDENT-PID-UNIQUE.jsonl`. Each newline-delimited
`bilqis.trainer.candidate-learning-diagnostics/v1` record is an observation of a
completed native candidate publication/rejection, linked by the exact
`outcome_sha256`, `attempt_id`, and teacher-visit identity. Join the receipt
back to the original HOW for its native authority; the diagnostic file must
never be used to admit or reject a candidate. The receipt SHA-256 covers the
canonical sorted, compact JSON body without its own digest. The file is private
to the invoking account.

Each process emits at most 64 receipts, at most 32 KiB each (2 MiB maximum),
covering at most 24 completed optimizer steps and 64 target cases per visit,
with up to 64 native rows observed per update. Over-budget optional step
summaries are omitted from the end of the receipt with an explicit count;
existing bounded rate and margin evidence is preserved.
No tensor, checkpoint, raw model state, or whole logits array is retained.
Disk/readback errors leave training unchanged; diagnostic evidence can be
missing. No extra diagnostic output is written when the flag is off.

## Measurement contract

- `applied_rates`: observed successful ordinary optimizer advances, with
  candidate-local step number and actual effective learning rate passed to
  optimizer admission, including the existing optional divide-by-three
  reduction. No rate is invented for an uncompleted update.
- `pair`: exact target cohort, assessment rubric, case IDs, and both C04
  execution-generation identities. The native HOW target-panel case IDs and
  exact cohort census digest bind the diagnostic pair. The native decision
  separately carries native candidate identities and the receipt separately
  carries the teacher rubric from HOW; neither is in the execution-generation
  or C05 assessment-rubric identity domain. A Boolean question has gold, observed parent/candidate answer,
  and parent/candidate `TRUE logit − FALSE logit`. Candidate identity is
  established by the existing source-owned direct single `SELECT_BOOLEAN`
  route; semantic labels are mapped through the actual authorized candidate
  positions rather than assumed slot order. Margins are signed floats, not
  probabilities or correctness measures.
- Prospective parent evaluation and target retention use the existing
  evaluations. Their numerical margins are captured only from the actual
  live one-decision Boolean output used by the solver. Exact replayed
  cached/non-neural results, missing evidence, non-finite or incompatible
  outputs produce JSON `null`, never synthetic zero. Paired case census,
  assessment rubric, or scoped execution-generation drift cannot manufacture
  a paired margin; if the native panel census is absent or mismatched the whole
  optional pair is null. A zero from two equal
  observed logits is a valid measurement. A missing pair does not mean no
  learning. Delivered source coordinates alone establish coverage, not that the
  answer received positive unmasked supervision weight.
- `supervision`: a bounded observation of the already dispatched **ordinary
  local** scalar or vectorized C08 loss arguments, associated with a successful
  B12 optimizer advance and finalized only with the existing HOW. No extra
  forward pass, gradient, assessment, source draw, mentor inference, or
  parameter/tensor read is performed. The actual native row-plan partition
  supplies the denominator; a retry replaces the abandoned dispatch. Each
  step has a digest of its ordered native row identities, source coordinates,
  gradient presentation identities, observed roles/labels/masks and actual
  multipliers. No source text or model values are stored. `groups` uses the
  receipt's `group_columns`, indexed by native role (`direct_reference`,
  `direct_target`, `preservation`, `retention_support`, `prior`,
  `exact_miss_replay`, `fresh_support`, or `other`), exact native capability,
  and actual gold Boolean label (same-role target practice and peer rehearsal
  remain distinct). The reference role is assigned only to exact native HOW
  taught reference case IDs with verified primary coverage. For each group, record
  delivered row count, positive unmasked and masked direct Boolean rows,
  unmeasured rows, actual source-loss multiplier extrema and sum, logical row
  weight sum, bounded ordered family census digest, and summed positive Boolean base-loss coefficient (the actual
  source multiplier times `1 / logical_row_count` for the one-decision
  Boolean operand). A masked answer has measured zero coefficient; if any
  row's direct Boolean supervision is unmeasured, the group coefficient is
  null. Unsupported/multi-decision/non-Boolean rows have no invented label
  and are counted unmeasured. `reference_rows` uses the explicit reference
  columns for exact scored reference row identities, label/status,
  multiplier, and logical row weight. Native mentor weighting is the
  multiplier actually passed to C08; outside the authorized original direct
  row scope the native multiplier is 1 (the current native influence cap is
  0.08, not the teacher policy’s nominal mentor weight). This records the base row-mean
  coefficient, **not** a gradient norm, optimizer contribution, or isolated
  total objective (e.g. optional contrast or salience loss). The native
  optimizer and retention policy remain unchanged. A missing/mismatched
  census, over-64-row batch, distributed execution, absent successful step,
  or unavailable observation produces explicit unavailable step or absent
  evidence; it never proves zero supervision. `captured_steps` counts step
  records before serialization trimming, `observed_steps` counts full native
  censuses within those records; `omitted_steps`/`omitted_observed_steps`
  count step records/full censuses removed for the byte cap.
  `transmitted_steps`/`transmitted_observed_steps` are the serialized counts;
  `uncaptured_steps` counts native attempted steps with no associated record.
  With no transmitted rows the column metadata may be omitted, or the
  optional field reduced to `omitted_receipt_bound` (or missing under the
  cap), preserving the base rate/margin receipt. Compare with native
  `attempted_steps` for completeness.
- `retention_decision`, `attempted_steps`, and `retained_steps` are copied
  from native HOW. The fixed taught-panel scores remain acquisition evidence,
  not held-out generalization. Read protection outcomes in the native HOW;
  no additional protected cases are evaluated here.

The file can support a matched candidate experiment with a pinned parent,
teacher policy, exact target cases, source rows, optimizer moments, and
single-variable learning-rate setting. A signed margin shift is diagnostic
evidence; C05 target gains and protected-peer retention remain the actual
acceptance rules.

## First-step B.NOT directional attribution (#1790)

When the ordinary taught reference panel regresses despite actual positive
unmasked supervision, the aggregate loss and terminal signed margins cannot
separate mixed-objective interference from AdamW history/preconditioning.
Enable a separate, off-by-default diagnostic for one eligible first step:

```sh
BILQIS_LEARNING_DIAGNOSTICS=1 BILQIS_BNOT_STEP_ATTRIBUTION=1 npm run student:resume -- STUDENT --minutes 5
```

Keep the normal trainer and protected policy flags unchanged. Use the usual
external resource governor. The earliest useful stopping point is the native
completion of the first eligible B.NOT visit with a `step_attribution` receipt;
there is no need to extend the run after an observed or explicit unavailable
receipt. If no eligible B.NOT visit occurs, the diagnostic has no measurement.
Never interrupt an in-flight native candidate publication just to stop this
observation.

The ordinary C05 parent must have an issued taught-reference preflight of
exactly six B.NOT source cases with actual live two-logit Boolean margins. The
diagnostic captures the actual parent inference batches, ragged partition,
compiled input, feature/refinement/route geometry and execution binding that
produced those scores. It differentiates that same inference route at the
same accepted parameters, rather than substitute the training presentation
(which can produce different logits for the same source row). The native
learning-first step authority binds the separate ordinary training execution
token, exact accepted run/generation/manifest/model/optimizer, first step,
and source release. The same actual six source row/family/episode/content
identities must be delivered and positively unmasked in its original native
C08 batch (at most 32 rows). Additional direct, rehearsal and mentor inputs
remain in the actual aggregate gradient; separate causal effects are not
inferred from row counts. The exact logical batch and actual supervised row
manifest are recorded. No learner data, weights, moments, per-leaf gradients,
or raw tensors leave the process. The diagnostic must never be used as C05
or publication authority.

For each gold-signed margin `z = +1 × (TRUE−FALSE)` when gold is TRUE, and
`z = −1 × (TRUE−FALSE)` otherwise, the nested
`bilqis.trainer.bnot-first-step-attribution/v1` observation contains:

- `parent_gold_signed_margin`: actual native C05 reference margin, also
  verified against the derivative trace's primal result.
- `clipped_descent`: directional derivative of `z` along the negative exact
  participation-masked, globally clipped aggregate native gradient. It is not
  scaled by the optimizer's learning rate.
- `actual_displacement`: first-order response along the actual materialized
  AdamW successor minus its parent, using only genuinely updated leaves and
  rows.
- `current_first_moment`, `historical_first_moment`, `weight_decay`, and
  `arithmetic_residual`: additive directional contributions using the exact
  native selected-row update counts, effective learning rate, betas, epsilon
  and same bias-corrected second-moment denominator. Current and historical
  terms are `(1−β1)g` and `β1m` under the common actual preconditioner, not
  counterfactual moment-reset experiments. Decay is the native decoupled
  contribution; residual includes finite native arithmetic/scatter rounding.
  The components approximate the actual displacement's *local directional*
  response, not exact finite nonlinear margin movement. The differentiated
  native forward retains native stop-gradient semantics.

The original HOW and `pair` still report the actual terminal candidate, which
may involve multiple updates and therefore is not a same-step finite margin
measurement. `step_attribution` is strictly observational; one helpful
projected direction does not establish retention or generalization.

Only one eligible first ordinary local B.NOT step is observed per process.
A first-step retry invalidates a previously computed diagnostic; it does not
repeat the extra derivatives. Cached/no-output, unsupported scalar or
non-Boolean inference, absent source/case identity, failed/abandoned optimizer
step, insufficient actual memory headroom, missing native governor or
nonfinite/mismatched observation produce `unavailable` rather than synthetic
zero. Strict/distributed learning does not run this diagnostic. At most six
sequential reverse derivatives of the actual C05 parent route are evaluated.
Each case differentiates its own original inference partition; separate
chunks are never regrouped. The actual native per-leaf directional sums and
canonical-order host summation are retained, while scalar readbacks are
batched under both a 16-MiB full-leaf-byte charge and 32-leaf limit (a larger
leaf is materialized alone). Extra bounded scratch is charged by the memory
preflight. The scalar receipt distinguishes reverse and projection times and
actual projection materializations; these are measured costs, not training
time. No extra optimizer update, teacher visit, source draw, checkpoint, or
protected assessment is created. A conservative allocation estimate from
actual evaluation geometry, native training plan, parameter tree and live
process/MLX memory must fit below the existing governor warning threshold.
A cooperative 30-second diagnostic budget is checked around each reverse
projection (individual native operations cannot be preempted); the external
native memory governor remains authoritative. Scalar rows and the exact
first-step supervision digest are emitted only after the actual ordinary HOW.
If optional bytes would exceed the existing receipt bound, attribution is
omitted/degraded before dropping existing supervision evidence. No extra
output is written when this flag is off. All original retention and learner
behavior is unchanged; the opt-in diagnostic adds bounded numerical work.

### Native verification and deadline policy

The real 30-second cooperative budget and all production diagnostic admission
and refusal rules remain unchanged. On a hosted runner, elapsed scheduling and
accelerator time can vary even for identical numerical source. The full native
six-case C05/C08/AdamW/receipt integration fixture therefore uses a
fixture-local logical clock for the diagnostic budget only, with the actual
external memory governor, actual MLX gradients and exact native optimizer and
receipt comparisons. Actual wall, reverse and projection times are measured
separately and logged with the clock mode. The controlled-clock witness is a
numerical and custody proof, not a production latency guarantee.

Independent deadline regressions preserve actual native projection operations
and establish refusal before work at the limit, success immediately below it,
refusal after materialization at or beyond the limit, and no partial result
or repeated diagnostic after expiration. The identical mounted native
integration witness can be run under the real production clock for a local
measurement on a qualified Apple Silicon host:

```sh
BILQIS_TEST_NATIVE_ATTRIBUTION_REAL_CLOCK=1 python3 -B -m pytest -q -s -p no:cacheprovider \
  bilqis_mlx/runtime/tests/capability/factory/retention/diagnostics/attribution/test_native_attribution.py
```

This environment variable is read only by the test fixture, not by the
production trainer. Actual wall timings never extend the production budget.


### One fragile case: native current-loss row-direction discriminator (#1829)

The first native B.NOT attribution can distinguish current mixed-loss and
historical AdamW interference, but its aggregate current contribution alone
does not identify the current rows causing harm. An additional opt-in flag,
`BILQIS_BNOT_ROW_DIRECTION=1`, requires the existing two diagnostic flags.
The minimum eligible observation is the first completed ordinary B.NOT visit
with a taught-reference panel, not a separate training run:

```sh
BILQIS_LEARNING_DIAGNOSTICS=1 BILQIS_BNOT_STEP_ATTRIBUTION=1 BILQIS_BNOT_ROW_DIRECTION=1 npm run student:resume -- STUDENT --minutes 5
```

Choose the minimum strictly positive gold-signed parent C05 margin (canonical
case order breaks ties). Admit only the same actual, complete vectorized
C08/B11 logical group, no scalar fallbacks, strict/distributed/study modes,
salience or coupled Boolean-contrast objective. Capture the finalized native
loss owner, original ordered row IDs, actual gradient-presentation IDs and
positive/masked/unmeasured supervision/source multipliers. The actual
compiled-route cache owner supplies the exact compiled kernel on a cache hit
or miss; the cold/disabled branch supplies the exact kernel used. The
diagnostic vector is the same native, source-weighted per-row loss before
its existing mean, with exact source and route. No default compilation or
training policy is changed.

For the chosen C05 gold-signed Jacobian J, hold the admitted global clipping
factor, B12 parent's moment/count state, actual clipped gradient and shared
AdamW denominator fixed. The tangent is the actual current-moment
preconditioner times J; inactive entries and nonparticipating leaves are
zero, native selected rows are gathered and scattered. Apply the weighted-row
loss Jacobian to this tangent, divided by actual logical row count. Native
forward-mode MLX 0.31.1 rejected addmm on the real model route; the equivalent
native transposed VJP evaluates the JVP as the cotangent derivative of
the dot product of the weighted loss VJP with the tangent. The model
parameters are not updated, and no optimizer-state derivative or alternate
loss is introduced. Require the weighted-row mean to match the actual
native mean and row-share sum to match the already-observed current first
moment (FP32 reduction tolerances: absolute 2e−6, relative 2e−4; native
primal comparison absolute/relative 2e−5). Report the signed residual and
actual clipping factor, not a fitted normalization.

Emit nested `row_direction` schema `bilqis.trainer.bnot-row-current-direction/v1`
with observed/unavailable status, chosen case, actual compile state, actual
current term, replayed weighted mean, row-share sum/residual, wall time and
headroom, and compact row columns comprising original/presentation IDs,
capability, role, gold, supervision, multiplier and signed current-moment
share. Distinguish the fragile case's own reference contribution from other
rows; a positive share favors the gold-signed margin. An observed row
decomposition is a first-order local measurement, not an independently
retained learning outcome, optimizer reset counterfactual or permission to
change C05. If owner/source, scope, finite primal/sum, memory or deadline
checks fail, the row result is unavailable, not zero. Coupled objectives
remain unsupported rather than misattribute a pair loss to one source row.

Only one additional exact C05 reverse and one vector-loss JVP are admitted,
using one current tangent and external native memory governor, additional
conservative training activation/tangent headroom, and the **same** existing
30-second cooperative diagnostic deadline. The existing six-case
attribution is retained even if the narrower optional witness is refused.
The narrower row receipt is degraded before removing the original six-case
receipt on byte-budget overflow. Both default-off flags leave ordinary
learning, optimizer state, source selection and acceptance unchanged.

The mounted native parity fixture verifies the exact actual C05/B11/C08
gradient and AdamW state, row contribution sum and actual ordinary receipt.
Local additional real-clock qualification of the actual compiled route
can be selected by adding the test-only
`BILQIS_TEST_ROW_DIRECTION_COMPILED=1` to the real-clock fixture command
above. This warms the existing native route with a real gradient-only
fixture draw (no extra optimizer step), then measures the actual compiled
owner. It is not an operator training flag.
