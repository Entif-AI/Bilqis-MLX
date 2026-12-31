# C08/B11 causal route dependency indexing

First independently reviewable slice of [#1704](https://github.com/Entif-AI/Bilqis-MLX/issues/1704).

## Scope and authority

Native route preparation obtains the existing deterministic execution order
from the source-bound AnswerPlan. For each logical row, build a single index
from exact decision ID to execution position. Duplicate IDs are invalid. For
each active decision, resolve every declared predecessor against that index;
a missing ID, the current ID, or a later position fails with the existing
`B11_MICROBATCH_ROUTE_DEPENDENCY_INVALID` error before numerical evaluation.
Set precisely the corresponding Boolean bits in the existing prefix mask.
Ragged absent rows and decisions without dependencies produce all-false rows.
The route evidence materializer and ordinary compact postflight likewise index
the plan's decisions once before gathering its declared execution order.

The existing dense MLX mask array shapes, device causal feedback reducer,
model-owned stopped-gradient choices, target masks, weighting, loss, gradient,
source/accepted authority and optimizer semantics remain unchanged. The
implementation does not add an inference, checkpoint, launch flag, telemetry,
or retention behavior. No dense-mask storage or device throughput improvement
is claimed by this first slice.

## Deterministic work and native parity

The previous prefix-mask implementation built a new position map from each
prior prefix and reconstructed a dependency set for each mask position. An
actual two-row single-edge chain fixture at native limits observed the
following decision-identity reads in the production helper, excluding other
route-preparation work:

| Decisions per row | Old prefix identity reads | Indexed identity reads | Dense Boolean mask cells (unchanged) |
| ---: | ---: | ---: | ---: |
| 16 | 240 | 32 | 240 |
| 32 | 992 | 64 | 992 |
| 64 | 4032 | 128 | 4032 |

The indexed position construction and dependency lookup work is O(decisions
+ actual edges), with O(decisions) temporary indexing space. Prefix Boolean
cells still require O(batch × decisions²) in the worst case. The mandatory
trainer-complexity gate exercises ragged chain scales 16/32/64 with operation
counts for one identity read per actual decision, one dependency access per
actual decision, and one predecessor lookup per actual edge, and tests exactly
the same dense bits. Separate evidence order tests prove one identity read
per decision. Negative tests refuse missing, self, future and duplicate
positions. Real native uncompiled C08/B11 route evaluation uses ragged rows,
multiple and empty dependency sets, and nonuniform source supervision weights;
compared with literal predecessor masks, trajectory indices, logits, loss and
all parameter gradient leaves must be exactly equal. Existing compiled-route
and feedback tests remain applicable.

The rest of #1704 is distinct: qualify a sparse causal device feedback
representation against actual native trajectory, loss and gradients,
including ragged/padded routes and compilation. The current dense numerical
feedback path is intentionally retained until that qualification; no claim of
production step/min or training improvement is made by this indexing slice.
