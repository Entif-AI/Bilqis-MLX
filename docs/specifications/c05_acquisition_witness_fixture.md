# Detached C05 acquisition witness fixture

Issue [#1789](https://github.com/Entif-AI/Bilqis-MLX/issues/1789).

The disposable native Factory C05 acquisition witness tests one historical
teacher-selected source-owned candidate update, a wrong-to-right taught-row
prediction, positive gold margin, qualified C05 decision and accepted B13
capability support. Its previous fixed seed 46117 already yields an initially
correct B.IDBOOLOPS answer on the current canonical synthetic genesis fixture.
The original test therefore rejects the initial condition, before publishing
any accepted generation.

A bounded native frozen-parent calibration used the predeclared source seeds
46117, 46118, 46119, 46120 with zero optimizer updates and unchanged pointer.
It used native source draws, exact compiled gold-blind forward inputs and
source-authorized scorer gold separately. The first two AND rows were correct
(signed gold margin +0.0578379 and +0.0341405); the first wrong row was seed
46119, IFF, identity
`2b853d45e7d3a04d39a419714eddbeecb3db28bd92416c2c83a2a029b5abf9cf`,
signed margin −0.0571400. No candidate result was used in this selection, and
46120 was not drawn.

Only the one acquisition witness pins this new fixture seed and exact row
identity. Other fixture callers retain their old defaults. The witness checks
this source identity and genuinely wrong finite parent margin **before** the
existing teacher-owned optimizer step, uses the same source seed for native
delivery and both evaluations, verifies identical delivered row and target,
preserves the actual teacher-selected rate and existing one-step check, and
retains the original wrong-to-right, positive candidate margin, C05 decision
and B13 capability-support assertions. No trainer change, dynamic score-driven
production selection, policy change, new assessment objective, or live user
learner is involved. The initial-condition probe alone does not establish
candidate learning or acceptance; actual one-step native qualification is
required.

Related prerequisite fixture repairs: #1781/#1787 and #1788/#1791. Use the
packaged A01 Atlas fixture and disposable native test environment. The existing
detached witness is
`bilqis_mlx.runtime.tests.capability.factory.owner.test_factory_retention_owner_live.FactoryRetentionOwnerLiveTests.test_accepted_c05_candidate_materializes_capability_support`.

The actual pinned one-step acquisition and accepted generation witness passed
on the bounded qualified integration; see
[exact source, margins, and accepted ledger](c05_detached_baseline_fixture_handoff.md#actual-bounded-native-qualification-2026-12-31).
