# Detached C05 baseline successor fixture handoff

Issue [#1792](https://github.com/Entif-AI/Bilqis-MLX/issues/1792).

The existing disposable source-owned C05 acquisition fixture evaluates the
candidate through the ordinary Factory retention owner and issues the native
C05 decision. Its stale publication helper derived a B13 candidate successor
but never attached the C05-owned baseline ledger projection to that candidate.
B13 correctly refused the native accepted decision/candidate mismatch under
BAMF_C05_BASELINE_PUBLICATION_DRIFT.

The fixture consumes the existing production C05 owner function
bind_factory_baseline_successor after deriving the exact candidate successor
and before accept_and_publish. This function verifies the exact candidate
run, generation, accepted parent and candidate identity against the owner
transition and projects its existing immutable ledger; the fixture does not
assign a ledger itself. Native B13 acceptance remains the sole publication
boundary, including the original required digest check. The fixture reads
the actual accepted generation afterward and verifies its baseline ledger
equals the C05 evaluation's ledger, emitting exact synthetic accepted
generation, manifest, ledger digest and count. No production owner, model,
source, teacher, training, scheduler, assessment, policy or resource behavior
is changed.

The initial-condition fixture [#1789](https://github.com/Entif-AI/Bilqis-MLX/issues/1789)
qualified actual source seed and pinned row and one original teacher-selected
update with the existing wrong-to-right/margin assertions. One real native C05
acceptance qualified from those unchanged attempts is necessary; no alteration
of baseline expectation, response-driven seed selection or relaxed B13 checks
is allowed. The actual nonempty owner projection also supplies the native
witness for the separate [#1693](https://github.com/Entif-AI/Bilqis-MLX/issues/1693)
accepted-generation baseline reuse scope. No ordinary trainer option or
checkpoint migration is introduced.

## Actual bounded native qualification (2026-12-31)

One real detached synthetic witness passed in 74.099 seconds, with no skips,
on the independently reviewed local integration f5593771f6a9c65ebd9708badd939306cd6e6af0
including the current #1787 fixture, owner-merged #1791, the three scoped
fixture repairs and the independently scoped #1693 snapshot optimization.
The exact bound-disk qualification and governor receipt are recorded in
[#1793's result](https://github.com/Entif-AI/Bilqis-MLX/issues/1793#issuecomment-8258094445).
The pinned, originally wrong row's signed margin moved from −0.0571400411 to
+0.3876679987 with one actual teacher-selected update at 0.0003. C05 accepted;
B13 published generation 1, optimizer step 1, manifest
f957e5e41630a3de2e5cf327c8460063daa65b88beace402d0c80f51b2df4f41 and
owner ledger ac13a3b71710f764466542b75d48919f212f63d9ccf2d38aadf82e436ffce13e
containing one measurement. The native 100 GiB host reserve was retained;
the external memory governor observed a 6.276 GB maximum footprint.
This scoped fixture branch does not include #1693's production snapshot
optimization; the combined result is identified as its integrated source.
