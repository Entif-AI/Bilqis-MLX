"""Replay the first documented teaching panel for each capability, without answer keys."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

from bilqis_mlx.semantics.domains import contract_digest
from .grade_certification_common import _invalid
from .grade_certification_custody_common import _immutable, _root


@dataclass(frozen=True)
class TaughtPanel:
    seed: int
    each: int
    ids: tuple
    digest: str
    visit: str

    def draw(self, context, capability):
        from bilqis_mlx.runtime.source_execution import source_content_digest
        rows = tuple(context.draw_rows(
            seed=self.seed, capability=capability, each=self.each))[:len(self.ids)]
        if (tuple(row["id"] for row in rows) != self.ids
                or any(row["capability"] != capability for row in rows)
                or source_content_digest(rows) != self.digest):
            _invalid("BAMF_GRADE_CERTIFICATION_ENROLLMENT_DRIFT")
        return rows


def _lesson(event, release):
    from bilqis_mlx.runtime.state import _fingerprint
    from bilqis_mlx.runtime._factory_retention_support import C05_PROBE_EACH
    if event.get("event") not in ("BAMF_C16_3_ACCEPTED", "BAMF_CANDIDATE_REJECTED"):
        return None
    evidence = event.get("evidence", event)
    outcome = evidence.get("how_outcome") or {}
    panel = outcome.get("target_panel") or {}
    cap = evidence.get("capability")
    if (not panel or outcome.get("context", {}).get("factory_release_sha256") != release
            or panel.get("capability") != cap or outcome.get("attempted_steps", 0) < 1
            or panel.get("kind") not in ("reference", "teaching")
            or panel.get("reason") == "missing_coverage"
            or outcome.get("outcome_sha256") != _fingerprint(
                {k: v for k, v in outcome.items() if k != "outcome_sha256"})):
        return None
    ids = tuple(panel["case_ids"])
    from bilqis_mlx.runtime.retention.semantic_panel import SIZES
    if (len(ids) != C05_PROBE_EACH and not (
            panel["kind"] == "reference" and len(ids) == SIZES.get(cap)
            and panel["source_each"] == len(ids))) or len(set(ids)) != len(ids):
        return None
    return cap, TaughtPanel(panel["source_seed"], panel["source_each"], ids,
                            panel["source_sha256"], outcome["attempt_id"])


@lru_cache(maxsize=2)
def _index(path, device, inode, release):
    # Append-only run journal. Keep one compact descriptor per capability.
    return {"offset": 0, "panels": {}, "last": None}


def taught_panels(run_dir, release, members):
    """Require a later completed lesson before recall. Never select by score."""
    path = Path(run_dir) / "events.jsonl"
    if not path.is_file():
        return {}
    stat = path.stat()
    index = _index(path, stat.st_dev, stat.st_ino, release)
    if stat.st_size < index["offset"]:
        index.update(offset=0, panels={}, last=None)
    with path.open("rb") as stream:
        stream.seek(index["offset"])
        while line := stream.readline():
            if not line.endswith(b"\n"):
                break
            event = json.loads(line)
            lesson = _lesson(event, release)
            if lesson:
                cap, panel = lesson
                prior = index["panels"].setdefault(cap, panel)
                if len(panel.ids) > len(prior.ids):
                    # Upgrade incomplete first lessons only before certification.
                    record = event.get("evidence", event)["how_outcome"]["target_panel"]
                    if not any(isinstance(row, list) and row and row[0] == cap
                               for row in record.get("parent_baseline") or ()):
                        index["panels"][cap] = panel
                index["last"] = panel.visit
            index["offset"] = stream.tell()
    panels = index["panels"]
    if any(cap not in panels or panels[cap].visit == index["last"] for cap in members):
        return {}
    return {cap: panels[cap] for cap in members}


def recall_rows(context, panels):
    from bilqis_mlx.factory.evidence import EvidenceSourceDraw
    rows, draws = [], []
    for cap, panel in panels.items():
        group = panel.draw(context, cap)
        rows.extend(group)
        draws.extend(EvidenceSourceDraw(row["id"], panel.seed, panel.each) for row in group)
    return tuple(rows), tuple(draws)


def measure_recall(context, parent, artifact_path, panels):
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import _accepted_predictions
    rows, draws = recall_rows(context, panels)
    predictions = _accepted_predictions(context, parent, artifact_path, rows, draws)
    correct = Counter(row["capability"] for row in rows
                      if predictions[row["id"]] == row["gold"])
    return tuple((cap, correct[cap], len(panel.ids)) for cap, panel in panels.items())


def record_panel(run_dir, request, panels):
    record = {"schema": "bilqis.bamf.taught-recall/v1",
              "request_sha256": request.request_sha256,
              "components": [[cap, p.seed, p.each, list(p.ids), p.digest, p.visit]
                             for cap, p in panels.items()]}
    digest = contract_digest(record)
    root = _root(run_dir) / "enrollments"
    directory = root / request.attempt_sha256
    if root.is_symlink() or directory.is_symlink():
        _invalid("BAMF_GRADE_CERTIFICATION_CUSTODY_UNSAFE")
    _immutable(directory / f"{digest}.json", record,
               "BAMF_GRADE_CERTIFICATION_ENROLLMENT_DRIFT")
    return digest
