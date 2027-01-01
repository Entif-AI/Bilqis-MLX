# Stable route compilation admission (#1712)

## Scope and authority

Stable numerical route compilation reuses pure MLX tensor computation when
the `StableRouteCompileKey` matches. The key still binds semantic release,
model topology, source extents, exact route decision and target semantics,
concrete batch/operand shapes, salience and semantic-head settings. The key
construction, validation, compiled numerical function, noncompiled path,
resource governance and training authority are unchanged.

Two separate process-local LRU structures have separate capacities:

- The existing compiled numerical route cache keeps **at most eight** routes.
  Only an exact compile-key hit returns the corresponding compiled function.
- The recent-admission index keeps **at most 128** exact observed keys. It
  stores key metadata only, not kernel objects, parameters, tensors, compiled
  functions or historical learner state. Both hits and misses refresh key
  recency. Insertion at capacity removes the least recently observed key.

The recent capacity is a fixed, conservative bound sixteen times the compiled
cache size. It covers the 91 and 71 distinct-miss sequences reported in #1712
while placing a finite limit on arbitrarily long cold-key streaks; no throughput
claim is attached to that capacity choice. Key shape size remains determined by
existing bounded input geometry, so this contract bounds the number of retained
historical keys, not total process memory. The native memory governor remains
the actual whole-session containment authority.

## Admission transitions

| Compiled entry | Recent key | Result |
| --- | --- | --- |
| Present | Either | Exact hit; refresh both LRU positions. |
| Absent | Present | Compile this exact key, insert in compiled LRU. |
| Absent | Absent | Cold miss; ordinary uncompiled numerical route. |

An admission key evicted from recent history cannot evict a compiled numerical
route. An evicted compiled route may recompile immediately if its exact key
remains in recent admission history; if both authorities are absent, it first
uses the ordinary cold path, then can compile on a repeat. These states affect
when an equivalent numerical function is compiled, not model gradients,
semantic identity, or evidence. No new persistent state or ledger is added.

## Operation

The existing default compilation policy remains enabled. The existing
`BILQIS_MLX_COMPILE_STABLE_KERNEL=0` override disables compilation and does not
mutate either cache or the existing hit/miss counters. No new launch switch,
checkpoint migration, curriculum/retention change, or default telemetry is
introduced. The existing statistics retain their `entries`, `hits`, `misses`
shape; entry count still refers to compiled functions, not admission keys.

## Verification and complexity contract

Actual stable-route admission calls with distinct, valid route keys but no
neural work or compilation produced these counts:

| Distinct route keys | Prior retained admission keys | Bounded retained admission keys | Compiled entries |
| ---: | ---: | ---: | ---: |
| 128 | 128 | 128 | 0 |
| 256 | 256 | 128 | 0 |
| 512 | 512 | 128 | 0 |

The deterministic required `trainer-complexity` cases verify the bound at
all three scale points, no accidental compilation of unique cold requests,
recent-vs-forgotten admission, independent compiled eviction/hits, and repeated
cold re-entry after both structures have forgotten a key. Native numerical
verification exercises actual MLX compilation after both evictions and compares
loss and every gradient leaf exactly against the uncompiled route on the same
input and parameter tree, without applying an optimizer or editing a learner.
The existing key-sensitivity fixture uses real `DecisionSpec` values and
explicitly checks semantic candidate identity, preserving exact routing scope.

Run the focused tests and required gate in the native verification environment:

~~~sh
python3 -B -m pytest -q bilqis_mlx/runtime/tests/model/execution/microbatch/test_compiled_route_admission.py bilqis_mlx/runtime/tests/model/execution/test_atlas_model_compile.py
bash scripts/quality/ci_checks.sh trainer-complexity
~~~
