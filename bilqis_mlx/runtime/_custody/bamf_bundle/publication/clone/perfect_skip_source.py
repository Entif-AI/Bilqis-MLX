"""Read-only original C05/C03 source objects for one historical perfect skip."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bilqis_mlx._data_plane.inspection.quiescent import QuiescentDataPlaneReader
from bilqis_mlx.learning.teacher_visit_identity import teacher_visit_receipt_sha256
from bilqis_mlx.learning._teaching.teacher_lineage_records import canonical as canonical_teacher
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers
from ...feature.historical_custody import HistoricalBamfBundle
from ...records import BAMF_POINTER_SCHEMA, canonical, invalid, sha
from ..accepted_authority_checkpoint import _load_checkpoint, _read_protected_tip
from ..storage import _pointer_read_lock
from ..pointer_storage import _parse_pointer
from .c09_history import _read_pinned
from ..preflight import _checked_evidence_visit, _perfect_skip_event_authority


_MAX_POINTER_BYTES = 64 * 1024


@dataclass(frozen=True)
class PerfectSkipSourceWitness:
    event_id: str
    generation: int
    capability_id: str
    authority_sha256: str
    authority_raw: bytes
    teacher_visit_receipt_sha256: str
    teacher_visit_receipt_raw: bytes

    @property
    def payload_bytes(self) -> int:
        return len(self.authority_raw) + len(self.teacher_visit_receipt_raw)


def _bound_source_tip(root, reader, parent, manifest_sha256):
    pointer_path = root / "bamf-state.json"
    raw, stamp = _read_pinned(pointer_path, root, _MAX_POINTER_BYTES)
    pointer = _parse_pointer(raw)
    if (pointer is None or pointer["schema"] != BAMF_POINTER_SCHEMA
            or raw != canonical(pointer) or pointer["run_id"] != parent.run_id
            or pointer["generation"] < parent.generation
            or sha(canonical(parent.manifest)) != manifest_sha256
            or parent.run_identity is None):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")
    tip = _read_protected_tip(pointer["run_id"], reader, lambda digest: _load_checkpoint(digest, reader))
    if (tip is None or tip.generation != pointer["generation"]
            or tip.manifest_sha256 != pointer["manifest_sha256"]
            or tip.acceptance_sha256 != pointer["acceptance_sha256"]
            or tip.pointer_sha256 != sha(raw) or tip.run_identity_sha256 != parent.run_identity.digest
            or (parent.generation == tip.generation and (
                manifest_sha256 != tip.manifest_sha256
                or parent.accepted_candidate_identity_sha256 != tip.candidate_identity_sha256))):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")
    return pointer, tip, stamp


def _capture_original_perfect_skip(event, parent, manifest_sha256, reader, maximum):
    authority, raw, digest = _perfect_skip_event_authority(event, parent, manifest_sha256)
    evidence = authority["evidence"]
    identity = _checked_evidence_visit(evidence, parent, manifest_sha256)
    teacher = teacher_visit_receipt_sha256(identity)
    teacher_expected = canonical_teacher(identity.to_record()).encode("utf-8")
    if len(raw) + len(teacher_expected) > maximum:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    if reader.get_object(digest, max_raw_bytes=len(raw)) != raw:
        invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")
    teacher_raw = reader.get_object(teacher, max_raw_bytes=len(teacher_expected))
    if sha(teacher_raw) != teacher or teacher_raw != teacher_expected:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    return PerfectSkipSourceWitness(event["event_id"], parent.generation, evidence["capability"],
                                    digest, raw, teacher, teacher_raw)


def capture_perfect_skip_source(
        run_dir: Path, event, parent: HistoricalBamfBundle, manifest_sha256: str, *,
        operator_custody, source_reader: QuiescentDataPlaneReader, maximum: int) -> PerfectSkipSourceWitness:
    """Read exact originals under native B13 current-tip and closed-source custody.

    The caller already authenticated older parent membership in this B13 chain
    and selected the event from its pinned journal. This is not a journal or
    cadence census, authority mint, reference renewal or destination admission.
    """
    root = Path(run_dir)
    if type(maximum) is not int or maximum <= 0:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_INVALID")
    if (type(parent) is not HistoricalBamfBundle or type(source_reader) is not QuiescentDataPlaneReader
            or root.resolve() != root or not root.is_dir()
            or not bamf_operator_lock_covers(operator_custody, root)):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_OPERATOR_CUSTODY_REQUIRED")
    with _pointer_read_lock(root):
        source_reader.assert_current()
        before = _bound_source_tip(root, source_reader, parent, manifest_sha256)
        result = _capture_original_perfect_skip(event, parent, manifest_sha256, source_reader, maximum)
        if (_bound_source_tip(root, source_reader, parent, manifest_sha256) != before
                or not bamf_operator_lock_covers(operator_custody, root)):
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        source_reader.assert_current()
        return result
