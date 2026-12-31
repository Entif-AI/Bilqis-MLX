# Mounted Atlas Factory microbatch fixture (#1781)

The real mounted A01 source/backbone suite uses the current extracted
`SourceEncodingFixture` as its shared fixture owner. `SourceBackboneTestBase`
subclasses it and calls its normal `setUp`, rather than invoking a deleted
concrete test class. The existing source, pinned Atlas, feature schema,
numerical parameters and depth inputs remain the actual native fixtures.

## Current accepted training owner

The mounted Factory C02→B11 microbatch witnesses need an **accepted current
parent**, not an unaccepted detached `BamfBundleCandidate`. Their explicit
`requires_accepted_training_parent` fixture scope uses the existing
`production_genesis()` source/Factory owner, `publish_initial_generation` in a
unique disposable test directory, `load_accepted_generation`, and
`AcceptedRuntimeHost.source_context`. The native accepted execution feature
authentication binds the exact current parent and loaded Atlas. It refreshes
fixture generation and feature receipt from that actual accepted context.
Other tests intentionally needing a detached numerical candidate retain that
separate fixture path. This selection is test-fixture setup only; it does not
change any production training or authority policy.

The fixture uses the repository synthetic reserve (2 GiB); native publication
still checks actual disk headroom. Each fixture's data-plane database and
native generation-zero run are independently owned temporary directories and
are disposed through their normal test cleanup. No operator learner,
checkpoint, user data-plane, or production trainer is used. Inference and
native gradient assertions retain their original intended behavior; no
skip/weakening is introduced. The existing source-bound operand route custody
owner correction (#1779, PR #1780) is a prerequisite for the strict Boolean
route witness.

## Running the real mounted verification

From the repository root, mount the packaged canonical A01 fixture explicitly:

```sh
ATLAS_FIXTURE="$(python3 -B -c 'from bilqis_mlx.bootstrap_assets import ATLAS_MANIFEST; print(ATLAS_MANIFEST.parent)')"
BILQIS_A01_ATLAS_BUNDLE="$ATLAS_FIXTURE" python3 -B -m unittest -v \
  bilqis_mlx.runtime.tests.batch.factory.training.test_factory_training_microbatch
```

All five tests must execute: three actual mounted Factory microbatch witnesses
(the weighted mentor loss, exact four-row Boolean owner, and four distinct
Factory rows) and two contract checks. The normal native CI group mounts the
same canonical package and selects one real strict B.AND microbatch witness
so a silently skipped missing-source fixture cannot recreate this gap. The
full five-test command remains the focused repair acceptance run. If the
fixture manifest is missing in CI, verification fails before the test, rather
than silently skipping an owner-required witness.
