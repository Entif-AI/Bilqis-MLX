# Opt-in ordinary candidate learning diagnostics (#1770)

A rejected training visit can have real optimizer steps but no newly correct
questions on its paired target panel. The ordinary HOW outcome already reports
the exact target panel and native retention reason; its nominal teacher rate and
final aggregate loss cannot establish the rate actually applied or the
signed answer margin. This diagnostic adds a small, independently verifiable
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
covering at most 24 completed optimizer steps and 64 target cases per visit.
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
  learning. Delivered source coordinates establish coverage, not that the
  answer decision received positive unmasked supervision weight. This receipt
  does not observe per-row loss masks or weights; interpret that separately
  from the existing training evidence when available.
- `retention_decision`, `attempted_steps`, and `retained_steps` are copied
  from native HOW. The fixed taught-panel scores remain acquisition evidence,
  not held-out generalization. Read protection outcomes in the native HOW;
  no additional protected cases are evaluated here.

The file can support a matched candidate experiment with a pinned parent,
teacher policy, exact target cases, source rows, optimizer moments, and
single-variable learning-rate setting. A signed margin shift is diagnostic
evidence; C05 target gains and protected-peer retention remain the actual
acceptance rules.
