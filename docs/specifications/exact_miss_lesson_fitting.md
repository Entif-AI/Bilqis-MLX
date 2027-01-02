# Exact-miss replay through bounded lesson fitting

Issue [#1821](https://github.com/Entif-AI/Bilqis-MLX/issues/1821) corrects the
handoff from native remedial specimen reconstruction to ordinary lesson fitting.
The current [provider-directed structural weakness search](structural_weakness_source_search.md)
and rejected-horizon exact-miss policy remain independent.

## Contract

R14 selects at most one exact miss per horizon under existing active source,
retention-policy and accepted-generation authority. After `budget_plan` allocates
one exact-replay slot, the native exact-miss owner reconstructs and authenticates
the requested specimen. The source row may coincide with an already offered
primary or enrichment row. Deduplication requires the same row ID **and** full
source-owned row digest (including gold and declared family/episode identity,
excluding derived reporting fields by the existing source digest contract).
Neither an ID collision nor a similarly shaped question proves this overlap.

An exact match is represented as `BAMF_EXACT_MISS_REPLAY_ALREADY_IN_LESSON` and
carries an attempt-local row-ID plus source-content witness. It does not create a
second copy, a second source authority, or an `exact_miss_replay` delivery role.
When the matched row is primary, the fitter preserves it using the existing
exact-replay reservation rather than adding to the row budget. The first six
primary rows and admitted taught reference panel keep their existing precedence.
The fitted primary/enrichment union must contain exactly one matching source
occurrence after presentation shuffling, before binding and dispatch. A mismatch
at reconstruction is the typed optional `BAMF_EXACT_MISS_REPLAY_OVERLAP_DRIFT`;
missing or changed realized overlap evidence refuses the request with
`BAMF_SOURCE_PREFETCH_EXACT_REPLAY_OVERLAP_DRIFT`. Unavailable specimens otherwise
keep existing behavior. The normal exact-replay role remains for a separately
delivered, source-authority-bound specimen, with its existing role weight.

No learning objective, optimizer rate, C05 target/protected scoring, retention
acceptance, source range, launch switch, batch total or checkpoint schema changes.
At batch 32, reserving the existing prefix and taught panel still leaves the
normal support allocation within 32 delivered rows. No duplicate row or new
optimizer update is added. This corrects the claimed overlap's actual source
presence, not the candidate's subsequent accuracy or retention.

## Evidence and acceptance

The native regression reconstructs the B.NOT specimen from the actual packaged
Factory source (seed 17, row 2), also present at seed 624, row 21 of a 32-row
primary draw. A disposable native accepted-generation source fixture and eleven
actual bound prior/support rows reproduce the pre-fix omission: the source
match was reported already present, yet the 21 remaining primary rows excluded
it. The repaired packet retains the exact specimen once, the protected prefix,
and all eleven supplementary rows within 32; ordinary shuffling preserves the
same occurrence. This is source-delivery qualification, without a learner update
or a claim of historical B.NOT retention improvement. Focused controls verify
fixed-panel preservation, identical reserved-row deduplication, rejection of
altered gold/family/episode/content matches, and refusal of a changed overlap
before dispatch. The launch-critical source-delivery suite includes a fast
bounded-packet regression with the already-authenticated match at the owner
boundary; the native reconstruction fixture independently qualifies that boundary.
