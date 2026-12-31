# Detached C05 source-draw diagnostic fixture

Issue [#1788](https://github.com/Entif-AI/Bilqis-MLX/issues/1788).

The non-authorizing Factory C05 target and lesson diagnostics, throughput
preflight diagnostic, and adversarial source-draw tests consume the existing
canonical `_fresh_rows` implementation in the private Factory retention
support owner. The production Factory retention owner no longer re-exports
that implementation. Importing it through the previous facade prevented the
detached native source-owned C05 witness from even loading.

The fixture correction migrates only those four stale test/diagnostic imports
to the existing implementation. It does not change source row selection,
independence/exclusion semantics, redraw limit, source provenance, gold,
scoring, candidate execution, teacher/retention policy or authority. No
production compatibility export is added. The real-source adversarial test
uses the existing canonical repository and pinned legacy source root rather
than an incorrect ancestor which silently skipped a mounted fixture.

The required native-witness gate runs the source-draw adversarial suite,
including real pinned B.IDBOOLOPS source-family overlap, malformed and duplicate
provider rows, family/episode/identity exclusion, Foundation overlap behavior,
non-scored redraw selection and actual diagnostic overlap exclusion. The
lesson diagnostic is also checked for importability. The tracked pinned source
root is required; a missing or wrong path fails rather than skips the witness. The suite can be invoked
independently in a native checkout:

```sh
python3 -B -m unittest -v \
  bilqis_mlx.runtime.tests.capability.factory.owner.test_factory_source_draw_adversarial
```

No ordinary trainer flag, runtime state, checkpoint migration, or learner action
is involved. The detached native C05 acceptance witness still requires the
mounted Atlas Factory fixture and its separately tracked owner dependencies.

The corrected detached C05 owner witness imports and executes its one source-owned
step. The separately tracked [#1789](https://github.com/Entif-AI/Bilqis-MLX/issues/1789)
initial-condition failure stops before C05 acceptance because the selected parent
answer is already correct. The fixture import and source-draw repair does not
change that acquisition assertion or imply a retained learning result.
