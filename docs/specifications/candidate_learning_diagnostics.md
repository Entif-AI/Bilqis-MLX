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
