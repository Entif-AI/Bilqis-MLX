# Teacher checkpoint cooldown and bespoke locality

Issue [#1824](https://github.com/Entif-AI/Bilqis-MLX/issues/1824) enforces
[ADR-104](https://github.com/Entif-AI/Bilqis-MLX/blob/main/ADR.md#adr-104--2026-10-27--bespoke-hereditary-exploration-with-scalable-live-strategy-ecology)
through the existing checkpoint cooldown selection (related #1738). This is a
correction to the active selection boundary, not a new teacher policy.

## Selection contract

The contextual teacher owner establishes one eligibility projection per
selection: an unproven bespoke birth is local to its originating capability and
curriculum scope, with the existing newest-eight probation limit. A proven
birth remains eligible only under the current selection contract's scope/grade
rules. Existing inherited/base strategies and compatible archive recovery keep
their existing eligibility. Strategy custody, ancestry and outcome history stay
in the immutable archive.

Previously checkpoint cooldown could replace a retired key with any member of
the full inventory, including one already excluded by the eligibility owner.
The current owner reuses that same birth and live projection on the remaining
nonretired inventory before ranking replacements. Existing noncooled eligible
members retain their order, and the existing replacement rank remains
unchanged. Do not refill a working set from foreign or ineligible archived
births. If no compatible nonretired live strategy remains, the existing
compatible archive recovery applies. If all compatible strategies are cooled,
choose the existing least-checkpoint-failure/key fallback from the compatible
recovery population only; refuse selection when no compatible policy exists.

No extra birth census is needed for replacement: the eligibility projection
is bound once for the selection, including the no-cooldown path. The selection
weights, weighted pressure and RNG rule, durable/checkpoint cooldown thresholds,
ancestry, mutation knobs, population limits, retention gates and learner state
remain unchanged. The contextual selector and its vNext canary use the same
corrected population. No new launch flag or checkpoint-data migration.

## Compact rejection replay

Current HOW issuance marks `challenger_replay_policy` as
`weighted-teaching-mix/locality-v2`. It identifies the corrected candidate
population, not a change to weighting or the mutation algorithm.

Historical tagged `weighted-teaching-mix/v1` records replay their original
unscoped cooldown rule. Existing untagged records retain both deterministic
historical weighted and earlier unweighted variants. For current v2, apply the
corrected scope both at the initial selection and the population checkpoint pass;
for historical records keep the exact old rule in both locations. An existing-key
checkpoint reconstruction follows the same receipt version. All variants must
still authenticate the full selected-teacher digest and selected policy; unknown
versions cannot reconstruct a missing selected teacher. No old outcome, receipt
or learner state is rewritten. The actual observation and exact credit rules
remain unchanged.

## Qualification

The deterministic native selection witness uses the BAMF successor selection
contract, B.NOT, an unproven B.AND-born policy in the same scope and two actually
recorded fixture target failures at one checkpoint. The pre-fix contextual
selector chooses the foreign policy with seed 17 after the previously eligible
local strategy cools. The corrected selector chooses the remaining lawful base
policy. Included controls exercise compatible archived recovery, the all-cooled
fallback, no-compatible refusal, same-capability and proven same-scope births,
proven other-scope refusal and the newest-eight probation rule.

Before the change, the real weighted-v1 selector also generated a compact
mutation receipt from a synthetic teacher with an historically recorded foreign
policy outcome (selected teacher digest
`485cee27f48477aebb75e52f84c3a8b82c90e6140f0a406961741bb66ad0d7e9`). The historical
receipt still reconstructs that exact teacher under its recorded or untagged
weighted rule; the current v2 first excludes the foreign policy and generates a
different valid deterministic mutation. Both exact compact receipts are credited
once; wrong or unknown replay tags cannot reconstruct the missing teacher.
These are actual native teacher-control and compact replay qualifications, not
learner-training or retained-competence measurements. No claim is made about the
cause of historical B.NOT learning behavior.
