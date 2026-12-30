"""Resolve a Darwin disk image to its actual backing filesystem, never an estimate."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import sys

from bilqis_mlx.errors import BilqisError, ErrorBus, SCHOOL

BOUNDED_IMAGE_ENV = "BILQIS_BOUNDED_RUN_IMAGE"
_IMAGE_TYPES = frozenset(("sparse bundle disk image", "sparse disk image"))


def _invalid(reason="BAMF_BOUNDED_DISK_BACKING_AUTHORITY_INVALID"):
    ErrorBus.raise_(SCHOOL.BAMF_RESOURCES.INVALID, reason=reason)


def bounded_disk_configured() -> bool:
    return bool(os.environ.get(BOUNDED_IMAGE_ENV, "").strip())


def _existing_location(path: Path) -> Path:
    location = Path(path).expanduser().resolve()
    while not location.exists():
        if location == location.parent:
            _invalid()
        location = location.parent
    return location


@dataclass(frozen=True)
class _ImageMountBinding:
    backing_image: Path
    mount_point: Path
    write_location: Path
    mount_device: int
    backing_device: int
    device_entry: Path

    def verify_current(self) -> None:
        try:
            device = self.device_entry.stat()
            if (not os.path.ismount(self.mount_point)
                    or not stat.S_ISBLK(device.st_mode)
                    or device.st_rdev != self.mount_device
                    or self.mount_point.stat().st_dev != self.mount_device
                    or self.write_location.stat().st_dev != self.mount_device
                    or self.backing_image.stat().st_dev != self.backing_device
                    or self.mount_device == self.backing_device):
                _invalid()
        except OSError:
            _invalid()


@dataclass(frozen=True)
class BoundedDiskLocation:
    """Verified write-to-host chain, ordered from run image to backing host."""

    links: tuple[_ImageMountBinding, ...]

    @property
    def backing_image(self) -> Path:
        return self.links[-1].backing_image

    @property
    def mount_point(self) -> Path:
        return self.links[0].mount_point

    @property
    def write_location(self) -> Path:
        return self.links[0].write_location

    @property
    def image_chain(self) -> tuple[Path, ...]:
        return tuple(link.backing_image for link in self.links)

    @property
    def intermediate_locations(self) -> tuple[tuple[Path, Path], ...]:
        return tuple((link.mount_point, link.write_location) for link in self.links[1:])

    def verify_current(self) -> None:
        for link in self.links:
            link.verify_current()


def _attached_images() -> tuple[dict, ...]:
    try:
        raw = subprocess.run(
            ["/usr/bin/hdiutil", "info", "-plist"], capture_output=True,
            check=True, timeout=5).stdout
        images = plistlib.loads(raw)["images"]
        if not isinstance(images, list) or any(not isinstance(item, dict) for item in images):
            _invalid()
        return tuple(images)
    except BilqisError:
        raise
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, plistlib.InvalidFileException):
        _invalid()


def _mounted_entities(image):
    for entity in image.get("system-entities", ()):
        if isinstance(entity, dict) and isinstance(entity.get("mount-point"), str):
            yield entity


def _resolve_binding(image, backing, location):
    if image.get("image-type") not in _IMAGE_TYPES:
        _invalid()
    matches = []
    for entity in _mounted_entities(image):
        mount = Path(entity["mount-point"]).resolve(strict=True)
        if not location.is_relative_to(mount):
            continue
        entry = entity.get("dev-entry")
        if not isinstance(entry, str) or not entry.startswith("/dev/"):
            _invalid()
        matches.append(_ImageMountBinding(
            backing, mount, location, mount.stat().st_dev,
            backing.stat().st_dev, Path(entry)))
    if len(matches) != 1:
        _invalid()
    binding = matches[0]
    binding.verify_current()
    return binding


def _parent_image(backing: Path, images: tuple[dict, ...]) -> dict | None:
    """Find the attachment whose actual mounted device houses this backing."""
    containing = []
    device = backing.stat().st_dev
    for image in images:
        for entity in _mounted_entities(image):
            mount = Path(entity["mount-point"]).resolve()
            if backing.is_relative_to(mount):
                containing.append((image, mount))
    matches = [image for image, mount in containing if mount.stat().st_dev == device]
    if len(matches) > 1 or (containing and not matches):
        _invalid("BAMF_BOUNDED_DISK_BACKING_CHAIN_AMBIGUOUS")
    return matches[0] if matches else None


def _resolve_chain(image: dict, images: tuple[dict, ...], backing: Path,
                   location: Path) -> BoundedDiskLocation:
    links = []
    seen = set()
    while True:
        if backing in seen:
            _invalid("BAMF_BOUNDED_DISK_BACKING_CHAIN_AMBIGUOUS")
        seen.add(backing)
        links.append(_resolve_binding(image, backing, location))
        parent = _parent_image(backing, images)
        if parent is None:
            return BoundedDiskLocation(tuple(links))
        location = backing
        parent_path = parent.get("image-path")
        if not isinstance(parent_path, str):
            _invalid()
        backing = Path(parent_path)
        if not backing.is_absolute() or backing.resolve(strict=True) != backing:
            _invalid()
        image = parent


def bounded_disk_location(path: Path) -> BoundedDiskLocation | None:
    """Opt-in, actual mount/device-to-image binding for a proposed write location."""
    configured = os.environ.get(BOUNDED_IMAGE_ENV, "").strip()
    if not configured:
        return None
    if sys.platform != "darwin" or not Path(configured).expanduser().is_absolute():
        _invalid()
    try:
        configured_path = Path(configured).expanduser()
        backing = configured_path.resolve(strict=True)
        if backing != configured_path:
            _invalid()
        location = _existing_location(path)
        images = _attached_images()
        matches = [image for image in images
                   if isinstance(image.get("image-path"), str)
                   and Path(image["image-path"]) == backing]
        if len(matches) != 1:
            _invalid()
        return _resolve_chain(matches[0], images, backing, location)
    except BilqisError:
        raise
    except (OSError, TypeError, ValueError):
        _invalid()
