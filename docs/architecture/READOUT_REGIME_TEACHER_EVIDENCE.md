# Readout-regime teacher evidence (#1752)

## Why the two measurements are distinct

Selection uses the contextual policy population and historical credit keyed by
capability, learning phase, curriculum scope and effective policy. In reviewed
source `a092a18f`, `contextual_pick` obtains `effective_context_scope`, which
sums trials and retentions across context members without a readout-regime
identity. `_policy_evidence_before` reads that same evidence. HOW credit updates
that historical context using the existing selected policy and target decision.
Consequently a previously successful strategy can display a high historical
retention fraction after a numerical readout change. In #1752's observed run,
A.PARENT's historical 10/47 (21.3%) supported the `PRODUCTIVE` label while nine
current target pairs each showed 3/6 → 3/6 and no retentions. Those historical
counts alone cannot establish current productivity or explain the failures.

The historical policy evidence remains available and unmodified in existing
receipts and teacher state. Future selection receipts add the annotation
`readout_scope: UNQUALIFIED_HISTORICAL`; selection, ranking, credit, curriculum,
protection and retention calculations continue consuming their existing evidence
and apply the existing rules. This reporting feature does not reset, infer or
reassign the provenance of older trials and does not add a generalization gate.

## Receipt contract

A new live-issued HOW outcome carries the optional `readout_regime` record inside
its existing content-authenticated outcome digest. A regime identity binds:

- the versioned `bilqis.bamf.readout-regime/v1` contract, currently
  `atlas-semantic-source-relative/v1` (ADR-166/167);
- an independently computed digest of the explicitly enumerated source files
  implementing candidate identity/representation, scalar and batched numerical
  readout, loss and semantic-row behavior; these are captured once per process
  as the numerical owner loads, rather than re-read for each visit;
- the existing `BILQIS_FROZEN_SEMANTIC_HEAD` mode, using the same pure helper
  as the numerical readout.

The regime digest is computed from those fields. Code changes within that fixed
owner set conservatively start a new observation regime; amend the version when
numerical semantics change and maintain the owner set as the implementation
moves. The digest describes the declared readout implementation scope, not a
fingerprint of the entire model or experiment. Missing source material or an
untagged historical outcome has unknown regime provenance. No receipt is edited,
backdated, upgraded or assigned to the latest regime based on a checkpoint's age.
Live-issued outcome authority and cold replay retain the same digest-binding
semantics; the optional additional record is covered by the existing digest.

## Operator display

In the native `SOUP & TEACHER` panel:

- `H(RET)` is the existing historical policy retention estimate (meaning and
  numerical value unchanged). `HIST PROD`, `HIST LOW`, `HIST UNC`, and
  `HIST EXH` mark the corresponding historical health evidence. A fresh
  challenger can still display `EXPLORE`, its actual selection state rather
  than a claim of measured present productivity.
- `REGIME G/R` is an eight-character readout-regime digest prefix followed by
  `Gpositive/measured Rretained/terminal`. Each row accumulates up to that row
  in the already bounded, deduplicated terminal display window, only across
  receipts with the identical full regime, effective policy, capability, phase,
  curriculum scope, Factory release and rubric. The full identity, not its
  displayed prefix or truncated policy label, is the grouping key. The
  measurement is a count of visits with positive paired target change, not a
  competence average across differently drawn panels. `R` counts actual accepted
  terminal visits independently; a positive target gain can still be rejected by
  other protections. A receipt without a valid paired score contributes only
  to retention observations. Untagged/malformed/undelimited historical scope and
  live-only telemetry display `N/M`, not zero current productivity. A durable
  tagged row's regime scope and measured target cannot be replaced by live
  overlay telemetry.

For example, `abc12345 G2/3 R1/4` means two of three measured target pairs improved;
one of four terminal visits actually retained, with one unmeasured target pair.
It does not report current checkpoint competence, per-policy lifetime probability,
or a new learning or retention requirement. No new environment switch, data-plane
schema, checkpoint migration, forward pass, optimizer update or historical scan.
The available terminal window is used once per redraw, with one hash-table group
update per distinct qualified visit; its capacity is the existing bounded view.

## Verification

The portable required custody gate tests previously misleading 10/47 historical
health, unknown/malformed/readout-drift identity, distinct source and head mode,
separate target gain and acceptance denominators, exact-policy/context partition,
readback and dedup across actual native dashboard redraws, and durable-over-live
precedence. Native readiness includes existing authentic HOW accepted/rejected
issuance, exact issued receipt replay and cold recovery tests; measured historical
counts remain unchanged. All tests use disposable fixtures, no actual training.
