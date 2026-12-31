# Exact comparable-baseline coverage

Issue [#1693](https://github.com/Entif-AI/Bilqis-MLX/issues/1693), coverage-index slice.

## Contract

The C05 owner computes the measured and unmeasured capability partitions from a validated
`BaselineLedger` and the current `BaselineComparisonEpoch`. A capability is measured
only if at least one accepted ledger measurement has an equal complete
`BaselineComparisonIdentity`: capability, Factory release, semantic catalog, rubric,
scope, policy, source, source-authority registry, correction frontier, evaluation
contract, fixed cohort, evidence stage, and identity schema. Older incompatible
evidence, including readable legacy comparison records, contributes no current
coverage. Several measurements of the same identity still count as one measured
capability. Requested capability order, each group denominator, and the epoch digest
are unchanged.

After validating the inputs, multi-capability `baseline_coverage` indexes the
requested native-text capability IDs, routing each historical comparison identity
to its corresponding bucket in one pass. Each query compares the same complete
identities in its bucket, in historical order, using the ledger's existing exact
equality. Other capabilities cannot match their native-text capability ID. For
history length H and Q distinct requested capabilities, expected index/lookup
work is O(H + Q) rather than O(H × Q), with at most H complete identity
comparisons and O(H + Q) transient index storage. No complete identity is hashed.
Single-capability coverage continues to use the existing equality scan directly.
If an in-memory caller supplies a non-native string subclass as a historical or
query capability ID, the original scan preserves its existing equality behavior.
Group aggregation and ledger construction/validation work are separate. The
index exists only within this coverage call. Every new call builds from its
supplied exact ledger; no mutable accepted-generation cache, persisted index,
pointer or identity digest changes are involved. `BaselineLedger.state_for`
continues to distinguish unmeasured, established and comparable history as before.

This applies automatically wherever the existing C05 coverage owner is invoked.
There is no trainer launch or operation change, no change to assessment or retention
thresholds, and no checkpoint migration. Repeated accepted-generation ledger decode
and digest reuse remain separate work in #1693.

## Verification

The deterministic required complexity contract queries 16 capabilities against
32, 128 and 512 accepted historical measurements, including duplicate comparison
identities and unrelated capabilities. It checks exact measured/unmeasured order,
group denominators and total counts, and requires at most H historical measurement-identity reads and at most H + Q
combined identity equality and hash operations. The prior algorithm performed
512, 2,048 and 8,192 equality operations respectively. Complementary behavioral
tests exercise every non-capability comparability field, repeated calls on
different immutable ledgers, empty and cold-reloaded ledgers, unhashable nested
text, and noncanonical historical/query capability equality. These are
identity-operation counts, not an end-to-end trainer throughput estimate.
