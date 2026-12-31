# Sample-weighted native route geometry

Refs [#1704](https://github.com/Entif-AI/Bilqis-MLX/issues/1704) and
[#1707](https://github.com/Entif-AI/Bilqis-MLX/issues/1707).

## Operator contract

Use the existing live trainer `--profile-sampling` option. The bounded Python
wall-clock sampler writes its existing JSON report in `.trainer-profiles/`
beside the run directory. There are no new flags, neural updates, assessments,
ordinary-profile-off instrumentation, or user checkpoint writes. The report's
schema remains `bilqis.trainer.python-wall-sampling/v1`; the new fields are
additive. The existing `gradient_batch_samples` and `compiled_route_cache`
retain their meanings and shapes. Omit profiling for ordinary throughput
acceptance measurements.

`route_geometry_samples` is a sample-weighted histogram of observed active
ordinary vectorized B11 gradient frames with canonical already-loaded native
route plans; each row contains:

| Field | Meaning |
| --- | --- |
| `physical_rows` | Count of rows in the matched active vectorized gradient. |
| `min_decisions`, `max_decisions` | Smallest and largest actual plan decision counts, excluding absent padding. |
| `actual_decisions` | Sum of actual decision counts across these rows. |
| `dependency_edges` | Sum of declared predecessor edges across actual decisions. |
| `max_fan_in` | Largest declared predecessor count on any decision. |
| `uniform_chain` | Every row is a single uniquely ordered chain and all row decision counts agree. A singleton is a chain; inspect `max_decisions` for meaningful length. |
| `all_empty_dependencies` | Every decision in every row has zero declared predecessors, including ragged rows. |
| `compile_state` | Existing active route compile state when observed, otherwise null. |
| `samples` | Number of matching wall-clock samples, not number of batches, unique routes, optimizer steps, or training visits. |

`route_geometry_unmeasured_samples` counts sampled ordinary vector gradients
whose exact geometry could not be observed. An unmeasured sample is distinct
from a measured zero-edge route. Scalar and strict-evidence routes are not
included. Only the current ordinary gradient/vector-owner stack path is
observed; other operator time is not a route sample. Use the observed rows
plus the unmeasured count to assess coverage. Older reports lack these fields;
absence is not a measured zero or a retrospective classification.

These fields support deciding whether a proposed homogeneous causal-feedback
optimization has real route coverage. `uniform_chain` and
`all_empty_dependencies` identify two exact conservative shape classes; they
do not classify all possible shared-singleton ancestry shapes or establish
qualifying throughput. The output contains no decision IDs, semantic source
rows, answer values, tensors, gradient contents, or accepted-learning claims.

## Bounded implementation and proof

Sample on the already-running profile thread. Inspect only canonical loaded
`AnswerPlan` objects from the existing active ordinary microbatch frame, with
2–32 physical rows and 1–64 decisions per row. The native plan owns DAG
validation; the observer reads immutable decision IDs and predecessor tuples
for aggregate counts and a chain's unique-root/single-parent/single-child
structure. It never recomputes the native execution order, reads a tensor,
imports MLX, or constructs an alternative plan. Cache one batch using weak
object identity and primitive aggregate results, so repeated samples do not
revisit the graph, and no plan, frame, local dictionary, or model object is
retained by the observer. New identities are measured independently. Unknown,
out-of-bound, mismatched, or malformed geometry is unmeasured. A synthetic
canonical 32-row × 64-decision dense DAG (2,048 decisions, 64,512 edges)
measured 4.16 ms median fresh census and 2.33 µs median cache-hit cost over
10 trials on the native development host. These are sampler-local costs and
not end-to-end trainer timing or a promise of a fixed overhead.

Existing real profile reports expose only logical/physical batch geometry and
compile counters. They cannot establish actual dependency geometry or whether
the separately qualified common-chain feedback optimization would be useful.
Use aggregate route geometry in a later shortest sufficient ordinary sample;
this change does not enable that optimization or claim steps/min improvement.

Required portable sampler tests cover actual frame matching, scalar/unknown
omission, weak identity reuse and release, bounded shape/malformed refusal,
chain/empty/ragged/branching counts, sample-weighted report compatibility,
and live opt-in behavior. The native required witness constructs canonical
validated `AnswerPlan` records on a synthetic source snapshot without learner
or model execution.
