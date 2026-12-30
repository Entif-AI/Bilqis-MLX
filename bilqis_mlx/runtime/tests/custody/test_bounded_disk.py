"""Separate genuine host headroom from bounded disk-image capacity."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime import disk

RESERVE = disk.RETAINED_DISK_RESERVE_BYTES


def _fake_location(tmp_path):
    image = tmp_path / "storage.sparsebundle"
    image.mkdir()
    mounted = tmp_path / "mounted"
    mounted.mkdir()
    return SimpleNamespace(backing_image=image, mount_point=mounted, write_location=mounted, intermediate_locations=(), image_chain=(image,), verify_current=lambda: None)


@pytest.mark.parametrize("host_free,run_free,expected", (
    (RESERVE + 120, 120, True),
    (RESERVE + 119, 120, False),
    (RESERVE + 120, 119, False),
))
def test_bounded_snapshot_independently_checks_each_real_observation(tmp_path, host_free, run_free, expected):
    binding = _fake_location(tmp_path)
    def observed(path):
        return SimpleNamespace(free=host_free if path == binding.backing_image else run_free)
    with patch.object(disk, "bounded_disk_location", return_value=binding), \
            patch.object(disk.shutil, "disk_usage", side_effect=observed):
        report = disk.headroom_snapshot(binding.write_location, required_bytes=120)
        assert report["sufficient"] is expected
        assert report["host_free_bytes"] == report["free_bytes"] == host_free
        assert report["run_free_bytes"] == run_free
        assert report["reserve_bytes"] == RESERVE
        assert report["estimated_write_bytes"] == 120
        if not expected:
            with pytest.raises(disk.DiskBudgetExhausted) as failure:
                disk.assert_headroom(binding.write_location, required_bytes=120)
            assert failure.value.report == report


def test_bounded_mode_rejects_lowered_host_reserve(tmp_path):
    binding = _fake_location(tmp_path)
    with patch.object(disk, "bounded_disk_location", return_value=binding):
        with pytest.raises(BilqisError) as failure:
            disk.headroom_snapshot(binding.write_location, reserve_gib=99)
    assert failure.value.context["reason"] == "BAMF_BOUNDED_DISK_RESERVE_BELOW_FLOOR"


def test_ordinary_snapshot_keeps_existing_shape_and_reserve(tmp_path):
    with patch.object(disk, "bounded_disk_location", return_value=None), \
            patch.object(disk.shutil, "disk_usage", return_value=SimpleNamespace(free=RESERVE+8)):
        assert disk.headroom_snapshot(tmp_path, required_bytes=8) == {
            "free_bytes": RESERVE+8, "reserve_bytes": RESERVE,
            "estimated_write_bytes": 8, "sufficient": True,
        }


def test_bounded_backing_rejects_unrelated_or_unmounted_actual_write_root(tmp_path, monkeypatch):
    from bilqis_mlx.runtime import disk_budget as bounded_disk
    image = tmp_path / "image.sparsebundle"
    image.mkdir()
    mount = tmp_path / "mount"
    mount.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv(bounded_disk.BOUNDED_IMAGE_ENV, str(image))
    with patch.object(bounded_disk.sys, "platform", "darwin"), patch.object(
            bounded_disk, "_attached_images", return_value=({
                "image-path": str(image), "image-type": "sparse bundle disk image",
                "system-entities": [{"mount-point": str(mount), "dev-entry": "/dev/nonexistent"}],
            },)):
        for location in (other, mount):
            with pytest.raises(BilqisError) as failure:
                bounded_disk.bounded_disk_location(location)
            assert failure.value.context["reason"] == "BAMF_BOUNDED_DISK_BACKING_AUTHORITY_INVALID"


def test_bound_payload_amount_uses_exact_allocated_block_and_copy_count(tmp_path):
    binding = _fake_location(tmp_path)
    with patch("bilqis_mlx.runtime.disk_budget.bounded_disk_configured", return_value=True), \
            patch.object(disk, "bounded_disk_location", return_value=binding), \
            patch.object(disk.os, "statvfs", return_value=SimpleNamespace(f_frsize=4096)), \
            patch.object(disk, "assert_headroom") as gate:
        disk.assert_bounded_payload_headroom(
            tmp_path, (1, 4097, 8192), reserve_gib=100, copies=3)
    gate.assert_called_once_with(tmp_path, required_bytes=61440, reserve_gib=100)


def test_nested_capacity_blocks_even_when_run_and_host_have_room(tmp_path):
    binding = _fake_location(tmp_path)
    inner_host = tmp_path / "workspace"
    inner_host.mkdir()
    binding.intermediate_locations = ((inner_host, inner_host),)
    binding.image_chain = (inner_host / "inner.sparsebundle", binding.backing_image)

    def observed(path):
        return SimpleNamespace(free={binding.backing_image: RESERVE + 120,
            binding.write_location: 120, inner_host: 119}[path])

    with patch.object(disk, "bounded_disk_location", return_value=binding), \
            patch.object(disk.shutil, "disk_usage", side_effect=observed):
        report = disk.headroom_snapshot(binding.write_location, required_bytes=120)
    assert report["host_reserve_sufficient"]
    assert report["run_capacity_sufficient"]
    assert not report["intermediate_capacity_sufficient"]
    assert not report["sufficient"]
    assert report["intermediate_volume_free_bytes"] == {str(inner_host): 119}
