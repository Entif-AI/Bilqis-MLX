# Event ledger index cardinality (#1733)

## Authority and scope

The append-only `events.jsonl` remains the event evidence authority. The
workstation data-plane SQLite index is its recoverable query projection.
`sync_event_ledger(run_dir)` continues to report `indexed_events`, the number
of distinct identifiers in `event_index` for that run. This is different from
ledger record count, occurrence count per identifier, and the number of events
returned by a filtered tail query.

Persist the cardinality in `event_ledgers.indexed_events`, alongside the
existing durable indexed-byte frontier. The count and frontier commit in the
same SQLite transaction as the index and stream updates. Each newly inserted
index identity contributes one; duplicate and conflicting occurrences update
the existing row and contribute zero. A ledger row without an admissible
identifier still enters the ordered evidence stream but contributes no index
identity. Existing event-ID eligibility, digest, occurrence, conflict and
projection semantics are unchanged.

When the ledger is unchanged, use the count read with the frontier, with no
historical index count. On append, read the persisted cardinality and add only
the number of distinct new identifiers encountered in that suffix. When ledger
identity/size/stat or the durable stream frontier requires rebuilding, clear
the existing index and dependent projections, start from zero and calculate
cardinality from the rebuilt source. A missing ledger clears its count with its
projection. An indexing failure before transaction commit rolls back the suffix, leaving
the previous frontier, stream, index and cardinality unchanged; the next successful sync consumes the
uncommitted suffix from the previous frontier.

## Compatibility and operations

The count is an additive nullable SQLite column, with a non-negative check.
On opening an existing schema, the data-plane owner adds the column if absent.
An existing count-less frontier is hydrated transactionally with one exact
count of its existing index; this does not invalidate its authorized projection
or advance its byte frontier. An old writer's explicit six-column frontier
replacement leaves the new optional field null, so the next new owner hydrates
it once from the old index, including when first consuming a new suffix. A
modern owner reopening a persisted counted frontier performs no rehydration.

No new dependency, separate cache, training/environment flag, command-line
option, evidence format or checkpoint migration is required. Continue using
the normal data-plane location and trainer launch/resume procedure. Explicit
`stats()` remains a global diagnostic query rather than an ordinary per-run
refresh. The change does not train a learner or change the curriculum,
retention criteria, or accepted model state.

## Executable complexity budget and proof

The existing project's required `trainer-complexity` predicate runs actual
SQLite-backed, neural-inert fixtures with 128, 256 and 512 distinct historical
identifiers, exercising unchanged sync and one new event. Each returns exact
cardinality, scans zero unchanged ledger bytes or exactly the appended bytes,
and issues no full per-run `COUNT(*)`. SQLite virtual-machine operation caps
are 160 for a warm sync and 512 for an append of one event, independent of the
history sizes (not wall-clock thresholds). Legacy cold hydration is separately
allowed exactly one full count. Lifecycle coverage includes duplicates,
conflicts, non-indexable entries, independent run isolation, truncation,
removal, old schema and old writer compatibility, and interrupted transaction
rollback with cold-resume reapplication.

Measured on the isolated source baseline and this implementation, using
SQLite progress callbacks to count virtual-machine operations:

| Prior distinct events | Before warm | After warm | Before append | After append |
| ---: | ---: | ---: | ---: | ---: |
| 128 | 429 | 34 | 556 | 173 |
| 256 | 813 | 34 | 940 | 173 |
| 512 | 1,581 | 34 | 1,708 | 173 |

Before, every refresh executed a full count; after, neither warm refresh nor
one-event append did. These counts establish removal of the repeated history
scan, not an end-to-end training throughput measurement. Verify with:

~~~sh
python3 -B -m pytest -q bilqis_mlx/runtime/tests/custody/data_plane/test_event_index_count.py
bash scripts/quality/ci_checks.sh trainer-complexity
~~~
