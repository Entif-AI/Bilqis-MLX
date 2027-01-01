# Cold semantic-profile partition contract

The exhaustive semantic profile always executes the complete discovered local
unittest inventory. The scheduled and manual workflow continues to use eight
cold workers; portable FULL uses the same partition. DIFF keeps its selected
whole-file owner closure and canaries. Unsharded FULL still executes every
semantic test file. Source-bundle integrity verification is unchanged.

## Partition

`scripts/skos_policy/shard_targets.py` declares two execution groups within
`lib/ithkuil/tests/test_skos_determinism.py`: the same-process repeat-build case,
and its six remaining cases, containing reordered CSV, fresh processes/hash
seeds, forged reference receipt, Unicode/insertion order, semantic mutation,
and typed lexical forms. These are the original source tests, not simplified
substitutes. Other files stay whole. The planner deterministically assigns
largest estimated work first to the lowest currently assigned weight, breaking
ties by target name and shard index. Estimated cost is a scheduling hint only.

Five daily hosted logs measured the module at approximately 156–233 seconds;
the repeat-build case took approximately 74–110 seconds. The old byte-only
planner left that module on the critical shard in eight consecutive observed
daily/push runs (median 217 seconds vs 16 seconds for shard 3). Two groups use
115,000 and 125,000 weight units: approximate milliseconds including one extra
class setup for a separate worker. Other files retain source byte weights, using
the approximate observed non-determinism aggregate scale of one millisecond
per byte. Avoid further grouping unless measurements demonstrate a need,
because independently scheduled groups repeat the class's reference corpus
compilation. This is a timing heuristic, not a measured post-change speedup.

## Cold workflow concurrency isolation

The exhaustive workflow gives change-triggered pushes a ref-scoped
`bilqis-semantic-exhaustive-push-<ref>` concurrency group. A newer push may
supersede an older push on the same ref. Scheduled and manually dispatched
runs instead use `bilqis-semantic-exhaustive-cold-<run_id>`, with cancellation
disabled. GitHub's [workflow concurrency semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#concurrency)
permit replacement of a pending run within the same group even when
in-progress cancellation is disabled. The [run identity](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#github-context)
is unique to an individual workflow run in the repository, so a cold lane is
distinct from all pushes and other cold runs, including those on the same
ref. Reruns retain their original run ID.

This changes only workflow concurrency, not event triggers, permissions,
matrix, dependencies, or the forced FULL command. Scheduled/manual work
continues to schedule all original test identities and honor existing
explicit-live-only conditions. Post-adoption evidence should compare
actual overlapping workflow runs and the full cold result; do not manufacture
extra scheduled/manual runs merely to exercise cancellation.

## Exact execution and failure behavior

The plan emits a path plus group identifier for the split file. Each shard
resolves group membership to the original file path and the complete expected
native local case inventory plus its selected subset. A shard containing both
groups loads that file once. The repository runner loads the original local
module using the same relative-path SHA-256 module identity as unsharded
discovery, then filters the original TestCase objects in native discovery
order. This preserves normal unittest fixture and class setup/teardown behavior.
The complete declared case set must equal the runtime discovered local case set
before any selected case executes. Missing, added, duplicate, unknown or
empty cases, invalid group declarations, overlapping whole/partial targets, or
module import failure fail the verification. New cases in this specific
partitioned module require an explicit group assignment before cold shards
can pass. No test result reuse, assertion skip, source hash inventory or
bundle receipt change is introduced by this partition.

Inspect and run the exact cold plan:

```sh
python3 -B scripts/skos_test_policy.py shards --shard-count 8
python3 -B scripts/skos_test_policy.py run --force-full --full-shard-index 0 --full-shard-count 8
```

Run indexes 0–7 for the full cold profile. In manifest output, `tests` is the
list of execution targets (whole paths or path/group identifiers), `test_count`
counts those targets, `source_file_count` counts distinct source files within
the shard, and `file_case_selections` records exact native case sets for the
split file. Source byte totals are per shard; the split file appears in both
independent shards. Source-bundle status remains a separate check.

The #1798 result-reuse slice is separate from this cold partition. A verified
passing receipt may never suppress the independent scheduled/manual execution.
Compare an actual hosted cold profile against the cited historical runs before
claiming elapsed or total-runner-time improvement.
