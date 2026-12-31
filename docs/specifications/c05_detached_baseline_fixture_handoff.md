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
