# Bilqis MLX setup and operator guide

This is the canonical human entrypoint for setting up and operating the current Bilqis MLX BAMF-0.2 system.

Older documents often mix three different jobs. This guide keeps them separate:

1. setting up a developer or inspection clone;
2. operating an existing accepted BAMF learner;
3. creating a new BAMF lineage on a host whose source authority and source lineage have already been provisioned.

That distinction is part of the safety model. A repository clone contains code and public source material. It does not contain live model state, private signing material, or the production source-authority trust root.

## Supported environment

### Native training host

The current BAMF-0.2 native baseline is:

- macOS 14 or newer;
- Apple Silicon;
- Python 3.11 or newer, with Python 3.14 as the current known-good environment;
- Node.js 22.12 or newer;
- Git;
- enough local storage for the trainer's protected reserve plus the next complete model and optimizer checkpoint.

The native environment used by current BAMF verification includes:

~~~text
mlx 0.32.4
mlx-metal 0.32.4
numpy 2.5.4
rdflib 7.6.0
cryptography 50.0.2
pyshacl 0.40.1
~~~

Portable source, semantic, control-plane, GUI, and other neural-inert tests can run without a supported MLX training device. Portable CI is not evidence of Linux MLX-training support.

## Clone and install

From a clean checkout:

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

The editable install supplies the repository's declared Python dependencies. The explicit MLX and NumPy packages supply the current native runtime stack, which is not yet encoded as one package extra.

Verify the command surfaces before touching a run:

~~~bash
python -m bilqis_mlx.cli train --help
python -m bilqis_mlx.control_plane --help
npm run bamf:test
npm run bamf:security:test
~~~

These commands do not start neural training.

## Know which setup you have

### Developer or inspection clone

A plain clone can:

- run portable and native tests when its dependencies are installed;
- inspect CLI help and documentation;
- launch Model Forensics;
- run a local control plane;
- inspect an accepted run if its run data is available;
- exercise disposable fixtures and neural-inert dry-runs.

It cannot invent missing production custody.

### Existing accepted learner

If you have an accepted BAMF run directory, keep the entire directory intact. Its accepted pointer, generation manifests, model state, AdamW state, source identities, event history, and receipts form one custody chain.

Use that exact run directory for inspection, Model Forensics, resume, and recovery.

### New production lineage

The repository packages the source and Atlas inputs needed for a normal fresh BAMF generation-zero preflight:

- `bilqis_mlx/bootstrap_assets/source-run/` provides the read-only current-format A/B/C Factory source seed;
- `bilqis_mlx/bootstrap_assets/atlas/` provides the pinned A01 Atlas manifest and immutable artifact;
- `configs/models/bamf-0.2.json` provides the current versioned topology input.

The source seed is bootstrap authority, not a resumable historical learner. It contains no historical model weights or optimizer state. The packaged Factory release includes its signed `foundation_capability_ids` and is compiled through the current Factory owner rather than patched from an old release.

A fresh host still requires the production source-authority registry at the fixed ordinary-user Darwin location:
  <account-home>/.entif-ai/bilqis/source-authority-registry.json;
The matching source-authority signer must be present beside it when the selected authority path requires signing. These files are host custody and are intentionally not committed to Git.

The runtime does not provision or repair those authority files. BAMF-0.3 #1034 adds
`python3 scripts/authority_store/cli.py` as a separate operator surface for the fixed
account-scoped store. It does **not** derive or approve authority from a repository
clone. Before any install, restore, rotation, or migration, an external trusted host
operator or fleet-provisioning system must place a private approval record at the fixed
caller-nonselectable location
`<account-home>/.entif-ai/bilqis-authority-approval.json`. Bilqis has no command that
creates this record. The record fixes the approved operation, host role, registry
digest, and, for rotation/migration, the exact current digest. For an authority host it
also fixes the exact signer owner and public-key identity inside that registry. The
lifecycle command then verifies supplied registry/signer bytes against that independent
approval. A secret provider may supply private bytes for the pinned public identity but
cannot choose another registry-valid principal. Do not copy a registry into a new run
directory or manufacture one from test fixtures.

For an authority-owning host, the external approval uses role `authority-host` and the
install supplies the already approved registry plus its matching signer. For a
distributed or asynchronous worker, the external approval uses role `worker`; the
operator lifecycle then rejects any signer bytes or signer provider. The CLI itself
cannot choose or promote the role. Worker provisioning therefore grants no curriculum,
optimizer, retained-generation, teacher, or semantic mutation authority. It only gives
the worker the fixed C09 public trust material needed to verify bounded work under the
existing #558/#559 execution rules.

The approval record has this exact public shape; its contents contain no signer secret:

~~~json
{
  "schema": "bilqis.mlx.authority-store-approval/v1",
  "operation": "install",
  "role": "worker",
  "registry_sha256": "<approved-c09-registry-digest>",
  "current_registry_sha256": null,
  "signer_owner_id": null,
  "signer_public_key_hex": null
}
~~~

`rotate` and `migrate` approvals use role `authority-host` and must set
`current_registry_sha256` to the exact currently accepted registry digest. A `restore`
approval identifies the exact digest and role to recover. Authority-host approvals also
set `signer_owner_id` and `signer_public_key_hex` to the exact approved C09 principal;
worker approvals require both fields to remain `null`. The operator tool refuses an
operation whose fixed approval names a different operation or whose signer material
does not derive to the pinned owner/key identity.

This lifecycle inherits #1031's **ordinary-user account trust boundary**. It protects
against supported caller/API/path selection, symlink/path substitution, stale or wrong
approval material, signer substitution, and interrupted publication. It does not claim
to defend the authority store from arbitrary hostile code or processes that already
have unrestricted filesystem control as the same effective OS account. Such control
can replace the #1031 store itself and is host/account compromise under the inherited
threat model, not a worker capability granted by this tool. Operators who require
hostile same-account isolation must provide a stronger OS-account, keychain, managed
device, or separate-process custody boundary outside this user-space lifecycle.

This distinction does not make a #559 public worker authoritative. A remote worker is
still untrusted at the canonical-school boundary: worker-role provisioning carries no
signer, and returned work remains a proposal/evidence artifact subject to the existing
canonical source, retention, optimizer, and admission checks. Compromise of a worker's
local account therefore does not transfer canonical-school authority.

The lifecycle commands are deliberately explicit:

~~~text
python3 scripts/authority_store/cli.py verify
python3 scripts/authority_store/cli.py recover
python3 scripts/authority_store/cli.py install --registry <approved.json>
python3 scripts/authority_store/cli.py install --registry <approved.json> --signer <private-signer.json>
python3 scripts/authority_store/cli.py backup
python3 scripts/authority_store/cli.py restore
python3 scripts/authority_store/cli.py rotate --registry <approved.json> --signer <private-signer.json>
python3 scripts/authority_store/cli.py migrate --registry <approved.json> --signer <private-signer.json>
~~~

Install publication is transaction-marked and fail-closed. If the process is
interrupted after staging begins, ordinary runtime reads reject the incomplete store;
`recover` converges the staged transaction before the marker is removed. Runtime reads
share a fixed flock with the operator writer, so marker inspection plus registry/signer
open cannot race publication. `restore` never silently rebinds an existing store to a
different registry. `rotate` and `migrate` are the only rebind operations and their
fixed approvals require the exact current digest as a fence.

`backup` accepts no destination. It writes an exact private snapshot only under
`<account-home>/.entif-ai/bilqis-authority-backups/<registry-digest>/`; `restore`
selects that snapshot from its approved digest and accepts no caller-selected snapshot
path. Authority-host backups contain private signer material and therefore must never
be copied into Git, GitHub, logs, receipts, or public artifacts.

Secret-manager or keychain integration may implement the operator-only
`SignerMaterialProvider` seam. Such a provider supplies private bytes only; it does not
select the registry, change the fixed location, or become a new authority source.

If the host has not been provisioned, use the developer/inspection path and stop before fresh production creation.

## Run and storage locations

Bilqis stores mutable runs outside Git.

The default storage root is:

~~~text
<repository>/runs
~~~

The historical default active/source run fallback is:

~~~text
<repository>/runs/school-mlx-v1
~~~

`BILQIS_STORAGE_ROOT` deliberately relocates that default root. Fresh BAMF creation accepts `--source-run-dir`; use that explicit source path instead of relying on the historical `school-mlx-v1` fallback when the accepted source lives elsewhere.

For ordinary BAMF operation, use an explicit target directory:

~~~bash
export RUN_DIR=/absolute/path/to/bamf-run
~~~

Do not point two live trainers at the same run. Do not copy another model or optimizer over an accepted run to satisfy a guard.

## Inspect an existing run without learning

Always preflight before an owner training session:

~~~bash
npm run train -- --dry-run --resume --run-dir "$RUN_DIR"
~~~

A valid accepted BAMF run reports its saved run identity, topology, Atlas identity, optimizer settings, and admission policy. Dry-run resume performs no neural update.

Capture a read-only operator snapshot:

~~~bash
npm run dashboard -- --run-dir "$RUN_DIR" --once --atlas-details
~~~

Read the BAMF-aware status surface when needed:

~~~bash
npm run status -- --run-dir "$RUN_DIR"
~~~

The npm diagnostics command is retained for the historical state.json/events.jsonl trainer. It is not the BAMF-native inspection path.

For a typed error or stop reason:

~~~bash
python -m bilqis_mlx.cli explain CODE
~~~

If preflight reports a blocker, preserve the run and follow the [Operator Field Manual](OPERATOR_FIELD_MANUAL.md). Do not edit state.json, bamf-state.json, optimizer steps, manifests, or receipts to get around the blocker.

## Start the local control plane

Model Forensics does not start CP01 for you. Run the control plane as a separate local process.

Do this only after the target contains an accepted `bamf-state.json`. Starting CP01 against a fresh pointerless directory is safe, but its learner state is `learner-unavailable` and Model Forensics has no accepted learner to operate.

Choose an explicit socket so the GUI and service cannot disagree about which run they are using:

~~~bash
export BILQIS_CONTROL_PLANE_SOCKET="$(dirname "$RUN_DIR")/.$(basename "$RUN_DIR").control-plane.sock"

python -m bilqis_mlx.control_plane \
  --run-dir "$RUN_DIR" \
  --socket "$BILQIS_CONTROL_PLANE_SOCKET"
~~~

The service prints a startup record and serves the local Unix socket. Leave it running while Model Forensics is open.

Ctrl-C stops the control-plane service. Stopping CP01 does not itself stop or mutate the learner. Likewise, closing or quitting Model Forensics disconnects the UI; it does not stop a detached trainer. Stop the trainer first when you intend to end a training session.

## Launch Model Forensics

Model Forensics discovers an active human BAMF trainer automatically and starts
the local CP01 service for that exact run. From the trainer checkout:

~~~bash
cd /path/to/Bilqis-MLX
source .venv/bin/activate

npm run bamf
~~~

Model Forensics keeps filesystem, subprocess, credentials, and raw control-plane sessions outside the renderer. The renderer receives bounded validated projections.

The major operator surfaces are:

- **Home:** current run state and operator attention;
- **School:** curriculum and capability evidence;
- **Lineage:** accepted generations and recovery forks;
- **Resources:** resource observations;
- **Evidence:** exact receipts and provenance;
- **Operate:** read-only previews and human-authorized commands.

If Model Forensics is already open before the trainer starts, it retries local
discovery automatically and moves from the passive inspection target to the
new active operator run. To inspect a specific inactive run instead, set
`RUN_DIR=/absolute/path/to/bamf-run` before launching Model Forensics.
`BILQIS_CONTROL_PLANE_SOCKET` remains available as an explicit advanced socket
override; normal operation no longer requires a separately managed CP01
terminal.

## Start or resume through Model Forensics

Use **Operate**.

For a real mutating Resume:

1. choose **Resume**. Model Forensics initially selects the final dry-run posture;
2. run Preflight and inspect the target identity with no neural mutation permitted;
3. turn **Final dry-run** off; this clears the old preview;
4. run Preflight again and confirm that the exact run, generation, topology, and consequence are still the ones you intend;
5. type `AUTHORIZE RESUME`, the exact phrase displayed for that reviewed request;
6. submit once.

Owner Launch follows the same preview, dry-run-off, re-preview, authorization sequence. The authorization text is not a reusable password or global switch. It binds the reviewed request. Stop does not have a dry-run posture: after selecting Stop, review its exact active operation target, type `AUTHORIZE STOP`, and submit once.

When a command is accepted, Operate retains its exact operation identity and can inspect the receipt and bounded command log tail.

**Pause is not implemented.** Use **Stop** for a GUI-launched active trainer. First generation-zero Create is currently a CLI workflow: the production shell requires a healthy accepted learner context before it enables mutation, so a pointerless fresh target cannot yet be created from Model Forensics.

Model Forensics's safe Stop flow is bound to the active operation retained by the current renderer session. Do not close and reopen Model Forensics during a GUI-launched training session and assume Stop ownership will be reconstructed. Reconnect-safe Stop recovery is deferred work.

## Start or resume from the CLI

The CLI equivalent for a conservative first owner session is:

~~~bash
npm run train -- --human-run --resume --run-dir "$RUN_DIR" \
  --minutes 90 --reserve-gib 100 --max-visits 1
~~~

Important controls:

- `--human-run` is the current CLI's explicit operator confirmation for mutation. It is not authentication or a security boundary.
- --minutes 90 bounds the session by wall clock.
- --reserve-gib 100 preserves the production disk floor. Do not reduce it simply to make a run continue.
- --max-visits 1 gives a bounded first session. Later sessions may use another finite choice or rely on time plus disk reserve.
- Primary teaching specimens are selected once per visit and reused for its
  `--steps-per-visit` steps. Rehearsal, support and assessment keep their own
  existing lifecycles. For a controlled comparison with the former per-step
  primary refresh policy, prefix the launch with `BILQIS_FRESH_PRIMARY_PER_STEP=1`.
  Unset the variable (or set it to `0`) to restore the default. This comparison
  switch applies to ordinary learning-first training; strict-mode behavior is
  unchanged. See ADR-163.

A staged accepted BAMF run can enter the native operator. An atlas-release run first reconciles its accepted admission state before entering the learner. Ambiguous held authority stops before learning.

For a terminal-launched run, Ctrl-C uses the trainer's normal interrupt path.

## Stop safely

### Model Forensics launch

Use **Operate → Stop**. Stop is sent only after the control plane rechecks the exact operation, accepted lineage, and recorded trainer process identity. The trainer receives its normal SIGINT boundary.

### CLI launch

Use Ctrl-C in the trainer terminal.

In both cases, the goal is an ordinary interrupted operator exit that leaves the last accepted checkpoint as the resume point. Do not use a hard kill as routine shutdown.

After a stop, run a neural-inert preflight before resuming:

~~~bash
npm run train -- --dry-run --resume --run-dir "$RUN_DIR"
~~~

## Verify the checkpoint and recover

Model Forensics exposes a read-only **Checkpoint Verify** action in Operate. It validates the accepted generation without starting the trainer.

The CLI recovery posture is:

~~~bash
npm run train -- --dry-run --resume --run-dir "$RUN_DIR"
npm run dashboard -- --run-dir "$RUN_DIR" --once --atlas-details
~~~

If those checks are clean, resume through Model Forensics or the human CLI command.

If a fresh generation-zero create was interrupted before its accepted pointer was installed, do not switch to ordinary resume. The CLI reports BAMF_OPERATOR_INTERRUPTED_GENESIS_REQUIRES_CREATE_RETRY. Repeat the original create command with exactly the same identity, topology, manifest, and optimizer inputs. The generation-zero custody owner decides whether that exact retry can converge safely.

## Short student commands

From the checkout root:

```sh
npm run student:init -- ascendant
npm run student:resume -- ascendant
npm run student:resume
```

The default run root is `$HOME/Code/bilqis-mlx-runs`. Set `RUN_DIR` or use
`--run-dir /absolute/parent/directory` to choose another root. Both also
accept an individual student directory: an explicit name then identifies a
sibling in the same collection; without a name, resume selects that student.
Resume against a collection without a name lists initialized runs and prompts
for a selection. Initialization creates
generation zero only. If the named directory is an existing student, it prompts
before replacement, refuses active writers, and restores the old directory if
creation fails. Each replacement has a new immutable internal run ID; the
directory name stays the same.

Creation defaults: BAMF-0.2 topology, seed 543, AdamW learning rate 0.0007,
betas 0.88/0.97, epsilon 1e-7, weight decay 0.03, two source-prefetch workers.
Fresh teacher initialization uses four packaged seed policies with zero trials
and requires no external legacy trainer or historical teacher evidence.
Existing accepted teacher lineages remain unchanged.

See [Trainer switches](../../README.md#trainer-switches) for both launchers,
including question shuffling, operand swaps and explicit opt-outs.

Resume defaults: five minutes, 16 steps per visit, batch 32, reserve 100 GiB,
memory ceiling 12 GiB, two prefetch workers, profiling enabled, and the
current experimental recovery settings (reduced learning rate, taught reference
panel, reference rehearsal enabled (opt out with `BILQIS_REFERENCE_REHEARSAL=0`), mastery-debt minimum utility 0).
These are convenience-command defaults, not changes to the underlying trainer
or retention policy. Override the corresponding BILQIS environment variables
or resume CLI options explicitly. For example:

```sh
npm run student:resume -- ascendant --minutes 90 --no-profile-sampling
```

## Creating a new BAMF lineage

Only use this section on a host whose production source-authority store has been provisioned. The normal path uses the source seed and Atlas artifact packaged in the repository.

Choose the new run location:

~~~bash
export RUN_DIR="$HOME/Code/bilqis-mlx-runs/aspirant"
~~~

Use an absolute path or `$HOME`-anchored path for `RUN_DIR`. Do not derive the run path from the current worktree with `../...`.

Verify the fixed host authority store before the creation preflight:

~~~bash
python3 scripts/authority_store/cli.py verify
~~~

First run the neural-inert creation preflight:

~~~bash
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

Expected disposition: `READY_TO_CREATE`, zero neural updates, and no created target directory. This is preflight only. Do not run `status`, `dashboard`, CP01, Model Forensics, or `--resume` against the new target yet because no accepted lineage exists.

After reviewing that identity, create generation zero with the same inputs and the explicit human boundary:

~~~bash
npm run train -- --human-run \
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

Creation publishes accepted generation zero at optimizer step 0. It does not by itself perform a learner optimizer update. Confirm the accepted pointer before continuing:

~~~bash
test -f "$RUN_DIR/bamf-state.json"
npm run train -- --dry-run --resume --run-dir "$RUN_DIR"
~~~

Only after those commands succeed should you start CP01, Model Forensics, or the persistent `--resume` training command.

### Bootstrap overrides

The packaged source seed and Atlas are defaults, not hidden global authority. A separately provisioned deployment may override them explicitly:

~~~bash
export SOURCE_RUN=/absolute/path/to/accepted-source-run
export ATLAS_MANIFEST=/absolute/path/to/admitted-atlas-release-manifest.json
export BILQIS_ATLAS_ARTIFACT_ROOT=/absolute/path/to/atlas-artifact-root

npm run train -- --dry-run \
  --source-run-dir "$SOURCE_RUN" \
  --atlas-release-manifest "$ATLAS_MANIFEST" \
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

Explicit paths take precedence over the packaged defaults. `BILQIS_ATLAS_ARTIFACT_ROOT` must contain the immutable content-addressed bundle named by the selected manifest and checked-in source pin.

The default admission policy is staged. If the lineage must enroll in an atlas-release policy, use the versioned enrollment request described in the [BAMF-0.2 runbook](BAMF_0_2_RUNBOOK.md#preflight-launch-and-resume-boundary). The request file is not source authority by itself.

After creation and any required enrollment, inspect with a dry-run resume before starting persistent learning.

## Observe a session

For one complete read-only snapshot:

~~~bash
npm run dashboard -- --run-dir "$RUN_DIR" --once --atlas-details
~~~

For a following terminal display:

~~~bash
npm run dashboard -- --run-dir "$RUN_DIR" --atlas-details
~~~

Do not infer a learning result from activity alone. Source coverage, staged work, retained optimizer steps, capability gain, debt, mastery, and transfer are separate observations.

Model Forensics gives the same operating workflow a graphical surface. When data is missing or stale, the UI should say so rather than convert missing evidence into a healthy zero.

## Storage, checkpoints, and backups

Full model and matching AdamW checkpoints are kept together. Accepted historical state is immutable.

Useful neural-inert storage commands include:

~~~bash
npm run storage:plan
npm run storage:dag-status -- --run-dir "$RUN_DIR"
~~~

When training is stopped, older immutable JSON state may be compacted through the supported storage command:

~~~bash
npm run storage:compact -- --run-dir "$RUN_DIR" --max-files 0
~~~

Do not delete model bundles or optimizer state because disk is low. The trainer has explicit role and custody references that determine what is safe to retire.

Backups should go to a distinct volume and must be verified before any original custody is removed.

## Troubleshooting order

When something fails:

1. preserve the run directory;
2. run neural-inert resume preflight;
3. read the exact error code and failed predicate;
4. run python -m bilqis_mlx.cli explain CODE;
5. consult the [Operator Field Manual](OPERATOR_FIELD_MANUAL.md);
6. inspect the [Error Field Manual](ERROR_FIELD_MANUAL.md) when deeper error inventory is needed;
7. repair the owning boundary, then preflight again before human training.

Do not fix an operator failure by weakening source validation, custody identity, retention, checkpoint matching, or disk reserve.

## Current limitations

The current operator surface intentionally has some sharp edges:

- Native learner execution targets a single Apple Silicon training host.
- Production source-authority provisioning is external to the runtime. The #1034 operator tool can install already approved, digest-pinned authority material at the fixed account location, but a clean clone cannot derive or approve a trust root.
- Fresh BAMF creation consumes an already accepted source lineage; it is not a from-scratch bootstrap wizard.
- Model Forensics requires the CP01 control-plane process to be started separately.
- Model Forensics implements Stop, not Pause. Fresh generation-zero Create is currently CLI-only because the GUI mutation posture requires an accepted learner context.
- GUI Stop ownership is retained for the active GUI operation; reconnect-safe Stop recovery is not yet a complete workflow.
- Multi-user authorization, remote hosting, and generalized production observability are later work.
- Model weights, AdamW state, and live authority material are local artifacts, not downloadable repository contents.

These limitations should be visible before a session starts, not discovered from an error halfway through one.

## Deeper reference

Use these documents when you need the contract behind a procedure:

- [BAMF-0.2 runbook](BAMF_0_2_RUNBOOK.md): exact lifecycle commands and result semantics.
- [BAMF-0.2 first student](BAMF_0_2_FIRST_STUDENT.md): generation-zero and source-authority custody.
- [BAMF-0.2 continuing training](BAMF_0_2_TRAINING.md): source extension and daily observation.
- [Operator Field Manual](OPERATOR_FIELD_MANUAL.md): hard-stop diagnosis and recovery.
- [Error Field Manual](ERROR_FIELD_MANUAL.md): complete operator-visible error catalog.
- [Model topology](MODEL_TOPOLOGY.md): model topology contract.
- [Learning qualification](LEARNING_QUALIFICATION.md): controlled qualification runs.
- [BAMF packages](BAMF_0_2_PACKAGES.md): cognitive package staging and source-rights boundary.
- [Factory teacher observations](FACTORY_TEACHER_OBSERVATIONS.md): teacher observation capture and replay.
- [BAMF-0.2 architecture](../architecture/BAMF_0_2.md): complete system architecture.

For development rules and repository authority, use [AGENTS.md](../../AGENTS.md), [ADR.md](../../ADR.md), and the numbered specifications rather than this operator guide.
