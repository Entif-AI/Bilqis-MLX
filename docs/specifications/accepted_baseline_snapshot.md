# Accepted-generation baseline evidence

Issue [#1693](https://github.com/Entif-AI/Bilqis-MLX/issues/1693), exact owner-bound decode and digest reuse slice.

## Owner and currentness

The B13 process-local accepted hydration owner captures an immutable typed
`BaselineLedger` and its existing digest only after original accepted-generation
load and exact candidate identity proof. It freezes the native record, validates
a private thaw of that same content, and checks the raw record again before
issuing the snapshot. The owner retains the snapshot in the existing hydration
entry, not a new caller-controlled cache or persisted field. Its read accessor
requires the exact live owned execution-cache object, current corresponding
hydration, original hydrated parent object, run, generation, manifest, candidate
identity and execution generation binding; an active transaction must still
bind the same parent and cache. Superseded or retired owners cannot reuse it.
Cold restore constructs a fresh owner projection through the existing B13 path.

On every read the current raw baseline record must match the frozen native tree:
exact dict/list/text/integer/null types, key sets and values, and original list
order. Numeric booleans and custom string subclasses do not take the native
fast path. Non-identical representations follow the original parser and digest;
for a real owner snapshot genuine ledger digest drift fails closed, while
lawfully equivalent representations (including absent vs explicit empty) use
the freshly parsed equivalent ledger. Unsupported non-native hydration input
and non-owner compatibility callers follow the original path. The snapshot is
never refreshed from a caller's changed record. Known owned cache or parent
mismatch is an error, not a compatibility fallback.

The ordinary C05 protection-plan compiler, prospective target preflight and
candidate target stage use this same projection. Existing release, policy,
correction frontier, evaluation contract, source authority and protection-plan
drift checks remain in place. No assessment, scheduler, C05 acceptance, candidate
or publication rule is changed. Other broad/strict/historical baseline readers
retain their existing validation. There is no persisted schema or checkpoint
migration, training flag, or user learner operation.

## Work and evidence

Warm unchanged reads compare the exact full native record in O(H) work and
O(H) generation-local immutable storage for H history records. They avoid
reconstructing validated measurement objects and rehashing the typed baseline
ledger on every call; they are not O(1) authority shortcuts. A cold hydration
pays for one typed snapshot. The deterministic three-history-scale fixture
(H=32,128,512) requires three matching warm reads with zero extra parses and
digests. Additional tests cover each comparison field, malformed types and
record shapes, history/order/append drift, raw mutation during and after capture,
lawful equivalent and nonnative representations, owner mismatch and cold owner
retirement. The older sample remains too small to infer end-to-end trainer
throughput. A real native source-owned nonempty accepted baseline qualification
remains required before marking this slice Ready.
