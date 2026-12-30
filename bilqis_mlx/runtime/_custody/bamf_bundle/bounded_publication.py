"""Known serialized publication budget before changing accepted custody."""
from pathlib import Path

from bilqis_mlx.runtime.disk_budget import bounded_disk_configured
from bilqis_mlx.runtime.disk import (
    assert_bounded_payload_headroom, FILE_AND_DATABASE_WRITE_COPIES,
)
from .records import canonical


def assert_bounded_publication_headroom(
        run_dir: Path, stage: Path, authority, prepared, *, reserve_gib: float):
    """Recheck staged metadata, acceptance and genesis release at commit boundary."""
    if not bounded_disk_configured():
        return
    # These are actual serialized sizes. The manifest also covers the digest-heavy
    # pointer/trust/authority receipts; outbox publication is separate from staging.
    payloads = [
        (stage / "manifest.json").stat().st_size,
        (stage / "outbox.json").stat().st_size,
        len(canonical(authority.to_record())),
    ]
    if prepared is not None:
        release = prepared.release
        payloads.append(len(canonical({
            "factory_release_sha256": release.release_sha256, **release.manifest(),
        })))
    assert_bounded_payload_headroom(
        run_dir, payloads, reserve_gib=reserve_gib,
        copies=FILE_AND_DATABASE_WRITE_COPIES)
