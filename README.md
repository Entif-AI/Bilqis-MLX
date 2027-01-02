<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/Entif-AI/Bilqis-MLX/refs/heads/main/docs/architecture/assets/Bilqis_Regal_Banner.png">
    <img src="https://raw.githubusercontent.com/Entif-AI/Bilqis-MLX/refs/heads/main/docs/architecture/assets/Bilqis_Regal_Banner.png" alt="Bilqis Neuro-Symbolic AI Model: Prepaying Semantics is Cheaper">
  </picture>
</p>

# Bilqis: A Novel Neuro-Symbolic AI Model Trained at Compositional Learning via a Semantic Pasigraphy Substrate

<p>Read the research paper behind this work here: <br /><a href="https://entif.ai/tags/research/2026/09/11/prepaying-semantics/" target="_blank">Prepaying Semantics is Cheaper</a></p>

Bilqis MLX is an Apple Silicon-native cognitive learner and training system built around MLX. It combines a source-grounded semantic substrate, a generative curriculum Factory, a continually extensible neural learner, retention-aware training, durable checkpoint custody, a local control plane, and the Model Forensics desktop interface.

The current runtime is an **owner-operated BAMF-derived alpha**. Its current desired-state architecture is [BMF-0.3-SPEC v0.3.8](https://docs.google.com/document/d/1-rQ2U8RuUFNNPFdPOV0kDFMWrcIWPbzNZpNx2E9_6BM/edit), while the BAMF-0.2 documents remain historical implementation provenance. Bilqis is designed to learn source-qualified capabilities while preserving accepted knowledge and exact optimizer lineage. The repository is public; model weights, optimizer state, private source-authority signer material, and live run data are not stored in Git.

If you want to run the software rather than study its architecture, start with the [setup and operator guide](docs/operations/OPERATOR_GUIDE.md).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/Entif-AI/Bilqis-MLX/refs/heads/main/docs/architecture/mission-control-design/Bilqis%20Mission%20Control%20Dashboard.png">
    <img src="https://raw.githubusercontent.com/Entif-AI/Bilqis-MLX/refs/heads/main/docs/architecture/mission-control-design/Bilqis%20Mission%20Control%20Dashboard.png" alt="Bilqis Model Forensics Dashboard, displaying an active neurosymbolic training run.">
  </picture>
</p>

## What is in this repository

The repository contains the model and the local learning system around it:

- **BAMF neural learner:** MLX model code, typed semantic inputs, role-aware frame encoding, memory, readout, plasticity, and optimizer state.
- **Semantic and curriculum Factory:** source-qualified semantics, prerequisite-aware curriculum construction, generated lessons and assessments, and release/admission contracts.
- **Teacher and retention system:** candidate teaching, whole-student retention checks, rollback, capability evidence, and checkpoint publication.
- **Durable custody:** immutable generation manifests, matching model and AdamW state, accepted pointers, source identities, and recovery evidence.
- **Control plane:** a local service that exposes bounded status, query, event, and operator-command surfaces without giving the GUI filesystem or process privileges.
- **Model Forensics:** an Electron desktop cockpit for inspection and owner-authorized trainer operations.
- **Historical compatibility:** frozen predecessor code and source-oracle material under vendor/legacy-v16. New development belongs in bilqis_mlx.

The current desired-state contract is **BMF-0.3-SPEC v0.3.8**. The checked-in [BAMF-0.2 architecture](docs/architecture/BAMF_0_2.md) and its ADRs remain useful historical evidence but are not the current design target by default. Numbered specifications under [docs/specifications](docs/specifications/) and live accepted repository authorities govern implemented behavior where they are more specific.

## What runs today

BAMF-0.2 currently supports:

- neural-inert create and resume preflight;
- creation of accepted generation zero on a correctly provisioned host;
- human-authorized persistent training and cold resume;
- source/admission validation and retained candidate publication;
- read-only dashboard and diagnostic inspection;
- a local control plane with bounded command execution;
- Model Forensics views for live state, evidence, resources, curriculum, lineage, and operator actions;
- owner-authorized launch/resume, safe Stop, checkpoint verification, bounded command logs, and recovery through the accepted checkpoint path.

Actual neural optimizer updates are deliberately human-initiated. The CLI requires --human-run for mutating operation. Model Forensics requires a reviewed authorization phrase before it submits a mutating command.

The native training baseline is a single Apple Silicon Mac. Portable tests and many read-only tools run elsewhere, but MLX training is not a Linux or x86 runtime target. Strict native assessment also verifies that B11 route and augmented answer plans retain the exact source-bound operand semantics; see the [B11 task-plan custody contract](docs/specifications/b11_task_plan_custody.md). No additional launch switch is required.

**FOUNDATION_EVIDENCE_POLICY_ACTIVE:** Foundation-stage acceptance currently permits teacher-forced acquisition, exact taught recall, memorization/replay, and taught-composition replication. Bilqis is expected to acquire and retain semantics that have actually been taught before transfer to untaught semantics becomes an expected competence. Independent assessment requires source-authorized truth and honest scoring, not unseen inputs: the learner/solver receives no answer gold, while the scorer retains source-authorized gold to evaluate the returned answer. Taught semantics and previously shown specimens may be scored independently, while novelty/generalization remains `MEASURE_ONLY`. A future fixed generalization gate requires explicit human admission. ADR-157 is the current retention-recovery clarification. The machine-readable policy is [developmental_evidence_policy.json](docs/specifications/developmental_evidence_policy.json); the retention-recovery interpretation and pinned-v1 behavioral map are in [retention_recovery_learning_contract.md](docs/specifications/retention_recovery_learning_contract.md).

## Quick student commands

After completing the [operator setup](docs/operations/OPERATOR_GUIDE.md),
initialize a fresh student and resume it from the repository root:

```sh
npm run student:init -- ascendant
npm run student:resume -- ascendant
```

See [Trainer switches](#trainer-switches) for shuffle, operand swaps, rehearsal,
profiling, resource limits and the differences between launch commands.

Initialization creates generation zero; it does not start training. If the
student already exists, confirm replacement with Y (or N to keep it). Active
students cannot be replaced.

Fresh students initialize active semantic identities independently with expected
unit norm. The encoder adds structural features once. Resuming preserves the
existing learned identity rows.

Resume without a name to choose an initialized student interactively:

```sh
npm run student:resume
```

The default run collection is `$HOME/Code/bilqis-mlx-runs`. Set `RUN_DIR`
or pass `--run-dir` to choose a collection or a specific student. An individual
student path resumes that student when no name is supplied; an explicit name
selects that student in the same collection.

```sh
RUN_DIR="$HOME/Code/bilqis-mlx-runs" npm run student:resume
npm run student:resume -- --run-dir "$HOME/Code/bilqis-mlx-runs"
RUN_DIR="$HOME/Code/bilqis-mlx-runs/ascendant" npm run student:resume -- ascendant
npm run student:resume -- ascendant --minutes 90 --no-profile-sampling
```

## Trainer switches

`npm run student:resume` is the short launcher. The **direct CLI** below means
`npm run train -- --human-run --resume --run-dir "$RUN_DIR"` or the equivalent
`python3 -m bilqis_mlx.cli train` with those arguments. For direct commands,
`RUN_DIR` must name the **student directory**. For student commands it normally
names the **parent directory**, defaulting to `~/Code/bilqis-mlx-runs`.

### Training experiments

Prefix the launch command with environment variables. Use `1` to enable or
`0` to disable, including when overriding a launcher default. A prefix applies
to that invocation. Exported variables persist in your shell and take
precedence over the student launcher defaults. Record them with each sample.

```sh
# Shuffle only
BILQIS_SHUFFLE_QUESTIONS=1 npm run student:resume -- ascendant

# Both presentation experiments plus reference rehearsal
BILQIS_SHUFFLE_QUESTIONS=1 BILQIS_SWAP_OPERANDS=1 \
  npm run student:resume -- ascendant --minutes 20 --steps-per-visit 8

# Restore the nominal teacher rate and disable both performance caches
BILQIS_REDUCED_LEARNING_RATE=0 BILQIS_FRAME_FACTOR_MEMO=0 BILQIS_PARENT_QUESTION_CACHE=0 \
  npm run student:resume -- ascendant --no-profile-sampling
```

| Environment variable | student:resume | Direct CLI | Effect when enabled |
|---|---:|---:|---|
| `BILQIS_SHUFFLE_QUESTIONS` | 0 | 0 | Permute primary questions each step. Keep the same questions and answers. |
| `BILQIS_SWAP_OPERANDS` | 0 | 0 | Randomly swap operands of AND, OR, XOR and IFF in training inputs, including eligible nested expressions. Leave NOT and IMPLIES argument order intact. Adds input compilation work. |
| `BILQIS_REFERENCE_REHEARSAL` | **1** | 0 | Use parent-correct questions in existing support slots. One slot per other grade rotates through established capabilities across steps, starting with its protected capability. Fall back to ordinary rehearsal when unavailable. Adds preparation work without enlarging the batch. |
| `BILQIS_TAUGHT_REFERENCE_PANEL` | **1** | **0** | Include the fixed assessment questions in every primary lesson by replacing other rows. The panel can exceed six questions for semantic coverage. |
| `BILQIS_FRESH_PRIMARY_PER_STEP` | 0 | 0 | Request fresh primary draws each eligible step instead of reusing the visit draw. This changes specimen selection. Shuffling alone only changes order. |
| `BILQIS_REDUCED_LEARNING_RATE` | **1** | **0** | Apply one third of the teacher-selected rate in learning-first updates. The displayed policy rate stays nominal. |
| `BILQIS_FROZEN_SEMANTIC_HEAD` | 0 | 0 | Suppress direct output gradients to tied semantic identity rows. Input-side updates and backbone gradients remain possible. |
| `BILQIS_BOOLEAN_CONTRAST` | 0 | 0 | Add a ranking loss for opposite-answer Boolean pairs within a capability. Changes the loss scale. |
| `BILQIS_FRAME_FACTOR_MEMO` | 1 | 1 | Reuse frame factors within one invocation. Set to 0 for uncached execution. |
| `BILQIS_PARENT_QUESTION_CACHE` | 1 | 1 | Reuse accepted-parent evaluations per question until generation change or certification reset. Set to 0 for the original cohort cache. |
| `BILQIS_MLX_COMPILE_STABLE_KERNEL` | 1 | 1 | Use the compiled MLX route for eligible stable kernels. Set to 0 to disable compilation on that route. |
| `BILQIS_LEARNING_DIAGNOSTICS` | 0 | 0 | Record bounded applied rates, actual role/gold supervision weights, and signed Boolean target margins from existing ordinary learning execution. Disabled in strict mode. |
| `BILQIS_BNOT_STEP_ATTRIBUTION` | 0 | 0 | With learning diagnostics enabled, observe one eligible ordinary local B.NOT first-step C05 margin derivative against the actual clipped gradient and AdamW displacement. Additional bounded derivative work; no extra update or acceptance change. |
| `BILQIS_BNOT_ROW_DIRECTION` | 0 | 0 | With both learning diagnostics and first-step attribution enabled, attribute the fragile correct B.NOT reference’s actual current-moment direction to the exact native weighted lesson rows. One bounded diagnostic only; no optimizer or acceptance change. |

For bounded learning diagnosis, prefix `BILQIS_LEARNING_DIAGNOSTICS=1` to
`npm run student:resume -- ascendant --minutes 5`. See
[candidate learning diagnostics](docs/specifications/candidate_learning_diagnostics.md)
for the private receipt location, bounds, and interpretation. No additional
inference or assessment is requested by that flag alone. For a one-visit B.NOT
interference diagnosis, also set `BILQIS_BNOT_STEP_ATTRIBUTION=1`; see the same
specification for the eligibility, resource limit and scalar attribution receipt. It also documents the optional row-direction discriminator and real-clock native diagnostic verification command.

The first two switches use repeatable step seeds in ordinary training. Strict
mode, assessment and recall retain canonical presentation. Reference rehearsal,
taught-panel acquisition and reduced learning rate also require ordinary mode.
[Provider-directed weakness rehearsal](docs/specifications/structural_weakness_source_search.md)
runs automatically and is separate from reference rehearsal. Across all capabilities,
each weakness slot prefers a fresh match, then permits a previously taught match
if the bounded search runs out. Rows already in the lesson remain excluded.

Ordinary training reserves the first six primary questions and the taught
panel. Support rows replace other primary rows. A selected exact miss already
present in the offer [remains in the fitted lesson](docs/specifications/exact_miss_lesson_fitting.md)
without a duplicate or larger batch. Weakness rehearsal rotates
through at most one quarter of the batch each step (eight at batch 32),
subject to remaining space. Unavailable slots revert to primary questions.
Use `BILQIS_REFERENCE_REHEARSAL=0 npm run student:resume -- ascendant` to
disable reference substitution while retaining the batch budget.

### Resume options

Place options **after** `npm run student:resume -- NAME`. The short launcher
also accepts `--run-dir PATH` to override `RUN_DIR`. Both student commands
support `--help`. Use `npm run train -- --help` for the direct parser.

| Option | student:resume | Direct CLI | Meaning |
|---|---:|---:|---|
| `--minutes N` | 5 | 90 | Session window. An in-flight candidate can finish after the deadline. |
| `--steps-per-visit N` | 16 | 16 | Candidate step ceiling, 1–24. The teacher may shorten a visit. |
| `--batch-size N` | 32 | 32 | Total row budget in ordinary training, including rehearsal and enrichment. |
| `--source-prefetch-workers N` | 2 | 2 | Host lesson workers, 0, 1 or 2. |
| `--reserve-gib N` | 100 | 100 | Free disk reserve in GiB. |
| `--memory-ceiling-gib N` | 12 | 12 | Memory governor ceiling in GiB, maximum 16. |
| `--retention-mastery-debt-min-utility X` | 0 | 0.05 | A regression-bearing trade must exceed this normalized utility. Zero still requires positive utility. |
| `--profile-sampling` | on | off | Enable diagnostic probes and sample stacks every 50 ms for up to 120 seconds, including [sample-weighted route geometry](docs/architecture/ROUTE_GEOMETRY_SAMPLING.md). Use `--no-profile-sampling` on the short launcher or omit the flag on the direct CLI. Memory protection stays active. |
| `--strict-mode` | off | off | Enable additional custody, provenance and currentness checks. Held-out generalization remains measurement only. |

### Direct CLI and advanced settings

`student:init` uses BAMF-0.2, seed 543, AdamW rate 0.0007, betas 0.88/0.97,
epsilon 1e-7, weight decay 0.03 and two prefetch workers. For custom creation
use the [direct initialization example](#quick-start). Use `--dry-run` for
preflight, `--human-run` for live authorization and `--resume` for an existing
student. Creation inputs belong to the new lineage.

The direct parser also recognizes the following options. Availability depends
on the training path and admitted release. Legacy options do not override
a pinned BAMF curriculum.

| Scope | Direct CLI options |
|---|---|
| Foundation | `--model-topology`, `--run-id`, `--run-seed`, `--learning-rate`, `--adam-beta1`, `--adam-beta2`, `--adam-eps`, `--weight-decay` |
| Admission | `--admission-policy staged` (default) or `--admission-policy atlas-release` with the authorized lease request in `--atlas-admission-scope PATH`. |
| Provisioning | `--source-run-dir`, `--atlas-release-manifest`, `--factory-profile-release`, `--legacy-code-root`, `--champion-checkpoint`, `--verify-source` |
| Scheduling | `--max-visits N` caps completed visits (0 disables the cap). `--timing-trace` requests timing markers. `--flash-mode` requests deferred assessments. `--strict-evidence` aliases `--strict-mode`. |
| Curriculum | `--autonomous-curriculum`, `--source-teaching-enrichment` (alias `--boolean-association-bridge`), `--issue-349-experiment-root` |
| Recovery | `--stagnation-grace-grade` and `--stagnation-grace-steps` request temporary quarantine relief. `--admit-next-grade-with-debt` requests one-time admission. |
| Legacy grade selection | `--full-grade-b`, `--reduced-grade-b` (alias `--minimal-grade-b`), `--numeric-staircase`, `--boolean-composite`, `--boolean-idboolops`, `--triplets` (alias `--triples`) |
| Retention compatibility | `--retention-probe-each`, `--retention-mature-max-loss`, `--retention-introduction-extra-loss`, `--retention-protected-cap-limit` and the utility option above accept equivalent `--experiment-*` spellings. `--experimental-retention` is a compatibility flag. `--no-retention` is for a separate legacy run only. |

The retention aliases are `--experiment-probe-each`, `--experiment-mature-max-loss`,
`--experiment-introduction-extra-loss`, `--experiment-protected-cap-limit` and
`--experiment-mastery-debt-min-utility`.

For human training, `BILQIS_TRAINER_MEMORY_SAMPLE_MS` defaults to 500.
`BILQIS_TRAINER_MEMORY_WARNING_MARGIN_MIB` and
`BILQIS_TRAINER_MEMORY_TRIP_MARGIN_MIB` default to 2048 and 1024 MiB below
the ceiling. Use the CLI to set the ceiling. The launcher manages
`BILQIS_TRAINER_MEMORY_CEILING_GIB` and `BILQIS_TRAINER_RESOURCE_GOVERNOR`
for child processes. Distributed workers receive `BILQIS_C08_BACKEND` from
their execution profile.

`BILQIS_INTEGER_MAX` bounds Grade C lesson operands before admission (default 3).
The saved release pins the range. See [Runtime data](#runtime-data) for
`BILQIS_STORAGE_ROOT`, [clone assets](#what-a-clean-clone-supplies) for
`BILQIS_ATLAS_ARTIFACT_ROOT`, and the [operator guide](docs/operations/OPERATOR_GUIDE.md)
for `BILQIS_CONTROL_PLANE_SOCKET` (socket override).
`BILQIS_ACTIVE_CONTROL_PLANE_DIR` relocates active endpoint discovery. For experimental rationale and recovery examples see
[BAMF continuing training](docs/operations/BAMF_0_2_TRAINING.md).

### Initialization defaults

BAMF-0.2 topology, seed 543, AdamW learning rate 0.0007, betas 0.88/0.97,
epsilon 1e-7, weight decay 0.03, and two source-prefetch workers.

### Resume defaults

Five minutes, 16 steps per visit, batch 32, reserve 100 GiB, memory ceiling
12 GiB, two source-prefetch workers, sampling on, reduced learning rate and
taught reference panel on, reference rehearsal on, and mastery-debt minimum
utility 0.

See the operator guide for details and overrides.

Structural weakness rehearsal uses [bounded, provider-directed source
search](docs/specifications/structural_weakness_source_search.md) automatically;
no new launch flags or checkpoint migration are required. For an explicitly
attached macOS bounded disk image, see the
[bounded run-volume disk budget](docs/specifications/bounded_run_disk_budget.md)
for isolated launch settings, the independently protected host reserve, and
the explicitly isolated native owner-live C05 fixture invocation.

Stable MLX route compilation retains at most eight compiled routes and 128 recent admission keys. A forgotten key follows the ordinary uncompiled path until repeated. The existing `BILQIS_MLX_COMPILE_STABLE_KERNEL=0` override remains available; no new flags are needed. See [stable route admission](docs/architecture/STABLE_ROUTE_ADMISSION.md).

Native causal route preparation indexes each plan's decision identities once and resolves only declared predecessors; the existing dense numerical feedback, training and launch settings remain unchanged. See [route dependency indexing](docs/architecture/ROUTE_DEPENDENCY_INDEX.md) for the bounded work and parity contract.

## Requirements

For the current native operator environment:

- macOS 14 or newer on Apple Silicon;
- Python 3.11 or newer. Python 3.14 is the current known-good native environment;
- Node.js 22.12 or newer and npm;
- Git;
- enough local storage for immutable model and optimizer checkpoints. The trainer protects a 100 GiB disk reserve by default.

The repository package declares the portable Python base. Native training also needs MLX and NumPy. The following environment is tested against the current BAMF lifecycle:

~~~bash
git clone https://github.com/Entif-AI/Bilqis-MLX.git
cd Bilqis-MLX

python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[test]' \
  mlx==0.32.4 mlx-metal==0.32.4 numpy==2.5.4 pyshacl==0.40.1

npm ci
~~~

Sanity-check the install without starting a learner:

~~~bash
python -m bilqis_mlx.cli train --help
python -m bilqis_mlx.control_plane --help
npm run bamf:test
npm run bamf:security:test
~~~

For the complete setup matrix, including the one host-level authority prerequisite that is deliberately not committed to Git, see [Setup and operation](docs/operations/OPERATOR_GUIDE.md).

## Quick start

First determine whether the target is new or already contains an accepted BAMF lineage.

For a **new** target, use an absolute path such as:

~~~bash
export RUN_DIR="$HOME/Code/bilqis-mlx-runs/aspirant"
~~~

The repository now includes the source seed and pinned Atlas artifact needed for a fresh foundation. You do not need a historical Bilqis worktree, `SOURCE_RUN`, `ATLAS_MANIFEST`, or `BILQIS_ATLAS_ARTIFACT_ROOT` for the normal path. The fixed host source-authority store must still be provisioned because it is host custody, not repository data.

Verify that host prerequisite, then run the neural-inert creation preflight:

~~~bash
python3 scripts/authority_store/cli.py verify

npm run train -- --dry-run \
  --model-topology configs/models/bamf-0.2.json \
  --run-dir "$RUN_DIR" \
  --run-id example-run \
  --run-seed 543 \
  --learning-rate 0.0007 \
  --adam-beta1 0.88 \
  --adam-beta2 0.97 \
  --adam-eps 1e-7 \
  --weight-decay 0.03 \
  --source-prefetch-workers 0
~~~

Expected result: `READY_TO_CREATE`, zero neural updates, and no created target directory. Do not use `--resume`, start CP01, or launch Model Forensics until generation zero has been created. Follow [Creating a new BAMF lineage](docs/operations/OPERATOR_GUIDE.md#creating-a-new-bamf-lineage) for the creation step and optional bootstrap overrides.

For an **existing accepted** BAMF run, use the exact run directory. A dry-run resume is neural-inert:

~~~bash
export RUN_DIR=/absolute/path/to/bamf-run

npm run train -- --dry-run --resume --run-dir "$RUN_DIR"
npm run status -- --run-dir "$RUN_DIR"
npm run dashboard -- --run-dir "$RUN_DIR" --once --atlas-details
~~~

Do not hand-edit checkpoint state to bypass a failed preflight. The accepted generation, model, AdamW state, source identities, and receipts are one custody chain. The internal [run-scoped checkpoint clone contract](docs/specifications/bamf_run_scoped_checkpoint_clone.md) qualifies the B13 source-authority census, tensor-thin accepted-history and signed-correction/rejection journal source profiles (including authenticated exact-miss availability), and independently bounded private native staging and cold-hydration fixtures for qualified source profiles. No external learner clone/import or experiment launch command is provided. The [nonpublishing candidate-study contract](docs/specifications/nonpublishing_candidate_study.md) provides internal, source-bound fixed-row learning-rate and C05 would-pass evidence without ordinary learner continuation or accepted publication. The live existing-source witness authenticates full native numerical state once per exact owner qualification, rechecking immutable source data, B13 custody and host trust on every use; it refuses drift without reusing model or optimizer state across arms. At each individual study identity boundary, unbound raw-v2 candidate and optimizer digests share one fresh byte stream; legacy streams remain distinct, and live bindings still require guard and fresh raw verification. The [A06 source replay](docs/specifications/atlas_a06_source_replay.md) freshly authenticates one pinned Atlas per operation or formal C02/B11 feature projection, retains complete raw A01 currentness at each original boundary, independently verifies every A03 schema and source graph/type/role, and introduces no trainer flag or persistent cache. External study execution requires separate exact source and bounded guard admission; no new trainer launch switch is added.

The clone journal's post-genesis normal-stop receipts are historical observations bound to the accepted checkpoint and exact line occurrence; they do not grant resume or reuse an old disk witness. See the linked clone specification.

The [original generation-zero cadence bootstrap source witness](docs/specifications/bamf_run_scoped_checkpoint_clone.md#original-generation-zero-cadence-bootstrap-source-1819) checks the original native grade, empty autonomy plan and MAIN root without opening numerical content or admitting later cadence history.

Its separate perfect-target-skip source witness requires original native C05/C03 objects in an existing closed data plane; it does not repair source custody or admit cadence, destination publication, or resume.

Event-ledger indexing persists exact distinct event cardinality with its durable byte frontier; ordinary unchanged and append refreshes do not recount prior event rows. Existing data-plane databases upgrade automatically at open, with one-time count hydration per legacy frontier. No launch flags or learner checkpoint changes are required. See [event ledger index cardinality](docs/architecture/EVENT_LEDGER_CARDINALITY.md).

Teacher checkpoint cooldown preserves the [native bespoke capability/scope locality contract](docs/specifications/teacher_checkpoint_locality.md). The current selector and canary refill only from eligible live or compatible recovery policies; existing compact rejection receipts retain their exact historical replay rule. No launch switch or checkpoint migration is required.

The native terminal's `H(RET)` and `HIST` teacher health fields describe unqualified historical policy evidence. `REGIME G/R` shows positive measured target gains relative to measured pairs and actual retentions relative to terminal visits within the same recorded readout/source/policy context. Unknown older readout provenance is `N/M`. See [readout-regime teacher evidence](docs/architecture/READOUT_REGIME_TEACHER_EVIDENCE.md); no new launch option or model update is required by this reporting change.

## Launch Bilqis Model Forensics (BAMF)

Model Forensics talks to the local Python control plane over a Unix socket. These commands assume `RUN_DIR/bamf-state.json` already exists. A pointerless fresh target reports `learner-unavailable`; create generation zero first.

Model Forensics automatically discovers an active human BAMF trainer and owns
the local CP01 service for that run. For the common case, start or resume the
trainer and launch Model Forensics from the same checkout:

~~~bash
npm run bamf
~~~

If Bilqis Model Forensics is already open when a trainer starts, it retries discovery
and reattaches automatically. `RUN_DIR` remains useful when opening BAMF for a
specific inactive run; `BILQIS_CONTROL_PLANE_SOCKET` is an advanced explicit
override rather than a routine startup requirement.

Bilqis Model Forensics can inspect the run without neural updates.
Mutating actions remain behind preview and explicit human authorization.
The [operator guide](docs/operations/OPERATOR_GUIDE.md) walks through Resume,
Owner Launch, Stop, checkpoint verification, logs, and recovery.

## Championship and retention safeguards

**Reject-only retention canary (ADR-145):** A long candidate may spend a calibrated intermediate rung scoring the same source-oracled target probe used by final retention. Until its independent shadow history qualifies, that signal is telemetry only. Once qualified, a no-gain target canary may stop the remaining disposable candidate steps, but it cannot author a retention result: the stopped candidate must still be rejected by the ordinary target-first retention evaluator on that same authoritative target scope. Passing the canary means only that training may continue. Every candidate that reaches its configured horizon still runs the full applicable peer/protected/fixed/replay/frontier proof before any promotion or custody transfer.

**Capability championships:** Titles are capability-local, grade-isolated and defended, not historical high-water trophies. After a title field is cleared, an empty capability slot stays vacant until one checkpoint scores **strictly above 90%** on that capability; use exact integer comparison `10 * correct > 9 * total`, so 11/12 qualifies and 10/12 does not. Subthreshold measurements remain score/provenance evidence only: they do not mint a live role or pin a whole checkpoint solely for championship. Once the capability crosses that threshold it may earn championship custody and source-gold-gated teaching influence without waiting for full graduation of its grade. Its first defense battery is exactly the questions it got right on that threshold-crossing exam. A later contender that improves the current same-grade comparison or reaches the capability ceiling earns one lifetime title fight against that incumbent checkpoint for that capability; both checkpoints infer again, and cached model answers never decide the belt. The same checkpoint pair never rematches for that capability. A successful takeover may trigger one non-recursive same-grade sweep for sibling title fights. **Championship custody is active-title-only:** after an ordinary championship change, any old checkpoint that owns no active capability title is released from championship custody, and archived title history does not pin its weights. **Introducing new semantics is stronger: it clears the entire championship epoch. No prior champion role, soup, or championship checkpoint custody survives the boundary.** Other independent custody roles, such as the causal current student or explicit recovery state, may still keep shared bytes until those separate obligations end. Quarantine of another capability does not suppress a complete source-valid title challenge. Full grade graduation remains separate. See [`SPEC-0002`](docs/specifications/0002_CHAMPIONSHIP_LIFECYCLE_V1.md).

**Champion and soup teaching scope:** Each active capability role that has crossed the strict >90% championship threshold contributes one direct source-gold-gated advisory vote in its permitted teaching geography; a shared checkpoint may be inferred once but still contributes one vote per qualifying role. Subthreshold measurements contribute no role vote and no soup ingredient. Frozen grade soups are a separate aggregate adviser built only from threshold-qualified active roles, using full base votes in their own grade and the existing diluted foreign-grade voice. All such authority is valid only inside one unchanged holistic school identity. A change to the admitted course/question inventory, semantic graph, model parameter-shape geometry or executable factory release archives and clears **all** active champions and soups before further advice or title defense; the causal student+own AdamW and immutable historical receipts remain intact.

**BAMF foundation retention correction (ADR-142):** Admission is curriculum authority, not proof of an earned retention baseline. A capability first becomes protected after retained learning targeting that capability; its first retained measurement establishes the baseline. A brand-new admitted capability therefore has no pre-earned veto over the first learning update. Foundation tradeoffs use one-vote-per-capability normalized quadratic mastery debt, `(1-a)^2`, rather than a fixed raw-answer loss allowance: raw losses may trade only when the affected measured scope has positive mastery-debt utility. This is distinct from championship authority and from full-grade graduation. Exact [comparable-baseline coverage](docs/specifications/comparable_baseline_coverage.md) indexes the validated ledger once per multi-capability coverage calculation; no launch flag, additional persisted state, or change to retention criteria.

**Accepted-generation baseline evidence:** The ordinary C05 protection and local target paths reuse the exact B13-owned validated baseline ledger when the live raw record still matches the original immutable snapshot. See [accepted-generation baseline evidence](docs/specifications/accepted_baseline_snapshot.md); no new trainer flag or checkpoint migration.

When a comparable full-school examination includes B.OR and B.XOR, candidate screening also replays their 24 source-oracled, truth-balanced fixed-cohort questions. Any newly wrong answer on these already-correct compositions rejects the trial, without evaluating all school capabilities. Teacher feedback still records the rejection. The dashboard's **LESSON%** column measures fresh instructional examples; cumulative qualification is reported separately under **GRADES & MASTERY**.

The [detached C05 source-draw diagnostics](docs/specifications/c05_source_draw_diagnostic_fixture.md) verify source-family/episode isolation against the canonical fresh-draw owner; they issue no retention authority.

The [detached C05 baseline successor handoff](docs/specifications/c05_detached_baseline_fixture_handoff.md) verifies the ordinary owner-issued ledger through the native accepted publication boundary in a disposable fixture.

## Human training boundary

The [detached native C05 acquisition witness](docs/specifications/c05_acquisition_witness_fixture.md) pins an initially wrong source-owned fixture row before its single teacher-selected candidate step; this is a disposable structural verification, not an ordinary trainer option.

For an already accepted BAMF lineage, a conservative first owner session is:

~~~bash
npm run train -- --human-run --resume --run-dir "$RUN_DIR" \
  --minutes 90 --reserve-gib 100 --max-visits 1
~~~

The current CLI requires `--human-run` as an explicit operator confirmation before mutating training. It is not authentication or a security boundary. `--max-visits 1` is a useful first-session bound, not a permanent training policy. Do not lower the 100 GiB reserve simply to keep a run alive.

Before authorizing a new Atlas source scope, use the [read-only accepted enrollment proposal](docs/specifications/atlas_enrollment_proposal.md) to inspect exact lineage, signer eligibility and existing lease without starting training.

A terminal-launched run stops through its normal interrupt path with Ctrl-C. A run launched through Model Forensics should use **Stop** in Operate so the control plane can bind the interrupt to the exact accepted operation.

## What a clean clone supplies

A clean clone now carries the immutable bootstrap material that used to live only on the original development machine:

- `bilqis_mlx/bootstrap_assets/source-run/` is a small read-only foundation source seed. It contains a current-format Factory release for the A/B/C school, its semantic catalog, and the authenticated predecessor checkpoint identity. It contains no predecessor model weights or AdamW state.
- `bilqis_mlx/bootstrap_assets/atlas/` contains the pinned A01 Atlas bundle and manifest used by the foundation feature authority.

Fresh creation uses those packaged assets by default. An explicit `--source-run-dir`, `--atlas-release-manifest`, or `BILQIS_ATLAS_ARTIFACT_ROOT` still overrides the packaged input for a separately provisioned deployment.

The repository does **not** package a host's private source-authority signer, accepted learner checkpoints, optimizer state, or live run data. A host that creates a new lineage must have its fixed source-authority store provisioned at `<account-home>/.entif-ai/bilqis/`. Verify it with:

~~~bash
python3 scripts/authority_store/cli.py verify
~~~

That host store is a current custody boundary, not a dependency on the original developer's legacy worktree. See [Creating a new BAMF lineage](docs/operations/OPERATOR_GUIDE.md#creating-a-new-bamf-lineage) for the normal packaged-bootstrap path and the explicit override path.

## Runtime data

By default, mutable run data lives under runs/ and is ignored by Git.

| Path | Purpose |
| --- | --- |
| bilqis_mlx/ | Active implementation |
| configs/ | Versioned runtime configuration, including the BAMF topology |
| lib/ithkuil/ | Imported New Ithkuil semantic source corpus and tooling |
| apps/mission-control/ | Electron Model Forensics application |
| runs/ | Local model, AdamW, generation, event, teacher, and run state |
| vendor/legacy-v16/ | Frozen predecessor implementation and source-oracle compatibility material |
| docs/ | Specifications, architecture, operations, evidence, provenance, tasks, and history |

BILQIS_STORAGE_ROOT changes the default run root. Model bundles and optimizer state must never be committed to Git.

## Where to read next

- **Set up and operate Bilqis:** [Operator guide](docs/operations/OPERATOR_GUIDE.md)
- **Recover from a hard stop:** [Operator Field Manual](docs/operations/OPERATOR_FIELD_MANUAL.md)
- **Look up an error:** python -m bilqis_mlx.cli explain CODE and the [Error Field Manual](docs/operations/ERROR_FIELD_MANUAL.md)
- **Exact BAMF CLI semantics:** [BAMF-0.2 runbook](docs/operations/BAMF_0_2_RUNBOOK.md)
- **Generated-grade admission:** [Recovering an `ADMISSION_LEASE_REQUIRED` certified successor stop](docs/specifications/certified_successor_lease_stop.md) explains the one-time authorized Atlas enrollment and ordinary resume.
- **Current desired-state architecture:** [BMF-0.3-SPEC v0.3.8](https://docs.google.com/document/d/1-rQ2U8RuUFNNPFdPOV0kDFMWrcIWPbzNZpNx2E9_6BM/edit)
- **Historical implementation architecture:** [BAMF-0.2](docs/architecture/BAMF_0_2.md)
- **Normative specifications:** [docs/specifications](docs/specifications/)
- **Documentation map:** [docs/README.md](docs/README.md)
- **Contributing and development:** [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md)
- **Architecture decisions:** [ADR.md](ADR.md)

The former integration-trunk README is preserved at
[docs/history/README_PRE_HUMAN_FRONT_DOOR_20261114.md](docs/history/README_PRE_HUMAN_FRONT_DOOR_20261114.md).
Current development and agent governance remains in AGENTS.md, ADR.md, numbered specifications, tasks, and live issue authority rather than in this landing page.

## Development guardrails

Repository structure rules remain binding even though this README is no longer the full agent-governance ledger. If ordinary work encounters a project-authored code file over the **>360** trigger, preserve the active task in **@Entif Work Stack** and refactor the production file and companion tests to **<240** before resuming. If an encountered directory reaches the **>=18** direct-code-file trigger, reorganize that directory to **<=12** direct code files. The full interruption contract and authority live in [AGENTS.md](AGENTS.md).

## Development

The [cold semantic-profile partition contract](docs/evidence/development/SEMANTIC_PROFILE_SHARDS.md)
preserves exhaustive Ithkuil/SKOS test discovery while distributing the slow
determinism cases across independent workers.

Common neural-inert checks:

~~~bash
npm run quality:check
npm run bamf:test
npm run bamf:security:test
npm run release:check
~~~

Full native MLX verification requires Apple Silicon. See [CONTRIBUTING.md](CONTRIBUTING.md) before changing runtime or training behavior.

Hosted native readiness and the mounted microbatch witness use exact,
trusted-main [incremental verification receipts](docs/evidence/development/INCREMENTAL_CI_VERIFICATION.md);
local pre-push runs the canonical checks fresh. No tracked hash ledger is required.
The hosted receipt wrapper isolates the qualified per-step GitHub artifact
command paths from its tested child and identity; all unqualified or semantic
environment inputs remain bound. The runner's own publication remains separate.
Native source-draw, contract, clone, study, sampling, pytest, microbatch,
learning-safety and readiness results have separate exact receipts and
timings; missing, changed or unqualified evidence runs fresh. A qualified
production-only safety view retains all production/data inputs and excludes
repository test Python only within that one confined command. The mounted
microbatch and pre-neural journey additionally qualify exact private-owner
source isolation; the 35-case native study suite has its own required hosted
job, while local pre-push still executes the complete native witness. The
portable aggregate requires both native jobs whenever the existing expensive
verification policy applies.
The required portable custody checks also run the complete source-oracled grade revision
and strict canonical identity regressions; native study cases retain their own
actual independent Factory projection, accepted parent and cold checks. See the
[cold canonical and fixture proof](docs/evidence/development/INCREMENTAL_CI_VERIFICATION.md#canonical-encoders-and-native-study-fixture-proof).

The real mounted Atlas Factory microbatch checks use the packaged A01
fixture and a disposable native accepted training parent, without constructing unused detached model fixtures. See the
[mounted fixture verification and command](docs/specifications/mounted_atlas_factory_microbatch_fixture.md).
