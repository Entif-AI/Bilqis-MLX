# Certified successor: missing Atlas lease

Issue [#1765](https://github.com/Entif-AI/Bilqis-MLX/issues/1765), a bounded part of
[#1739](https://github.com/Entif-AI/Bilqis-MLX/issues/1739).

## Admission and terminal contract

A legitimately certified grade may activate a successor already in the accepted
assessment release without requesting a new Atlas delta. The existing historical
pre-selector certification compatibility policy can also certify a retained
learner that has not enrolled a C07 v2 lease. Certification and permission to
adopt a previously unadmitted source-qualified successor are separate authorities.

When the packaged assessment release cannot supply the next certified grade, the
native coordinator requests one advance through the accepted Atlas flywheel. Its
state loader verifies the accepted C07 lease before any successor planning,
realization persistence or autonomy-ledger reconciliation. An absent lease emits
`SCHOOL.BAMF_ATLAS_ADMISSION.ACCEPTED_LEASE_REQUIRED` at that owner boundary.

At the certified successor transition, this exact typed absence produces the
native `ADMISSION_LEASE_REQUIRED` normal stop. The command publishes no newly
admitted generation and no training attempt, acceptance or rejection for that
held transition. The normal-stop receipt records `admission_status: LEASE_REQUIRED`,
zero admission advances, the unchanged accepted generation/checkpoint and
optimizer step, `safe_resume_available: false` and `resume_disposition: ACTION_REQUIRED`.
Already produced certification and learner evidence is preserved. The operator
receives explicit enrollment guidance, and the command does not repeatedly retry.

An existing invalid, corrupt or mismatched lease reference, an unrelated state
or source authority failure, and other unverified custody fail according to their
own typed contracts. They are not reclassified as a missing lease. Existing
same-release activation and valid source-qualified successor admission remain
unchanged. A compatibility certification policy never grants Atlas source rights.

## Operator action

Use a legitimately approved, source-bound C07 v2 enrollment request for the
existing learner. The [training guide](../operations/BAMF_0_2_TRAINING.md) gives
the first-enrollment and ordinary resume procedure:

```sh
npm run train -- --human-run --resume --run-dir /absolute/path/to/bamf-run \
  --admission-policy atlas-release \
  --atlas-admission-scope /absolute/path/to/enrollment-request.json
```

Expected enrollment result: `ENROLLED`, `ready_for_training: false`,
`neural_updates: 0`. Request data does not itself grant authority; accepted B13/C09
custody and signed source approval govern enrollment. Once the real owner has
completed and verified enrollment, issue the normal resume without re-supplying
the scope. Do not alter lease or learner artifacts manually.

## Verification boundary

The deterministic regression executes the certified hold, actual unleased
flywheel, native visit and session coordinator, and durable normal-stop readback
against an isolated fixture. It verifies zero successor/learner publication,
rejection or cadence writes, exact checkpoint/optimizer preservation, and one
operator-action stop. The integrity-negative case proves a corrupted lease
reference remains an error. The existing historical compatibility, packaged
successor and valid signed flywheel cases retain their existing semantics.
