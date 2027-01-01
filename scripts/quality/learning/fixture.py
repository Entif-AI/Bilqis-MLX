"""Disposable C09 worker authority for the native learning-safety witness."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
from unittest.mock import patch

from scripts.quality.native_verification.safety_guard import enforce_if_scoped

enforce_if_scoped()

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from bilqis_mlx.runtime.atlas_source_authority import (
    SourceAuthorityKey, SourceAuthorityRegistry, SourceAuthorityScope,
)
from bilqis_mlx.runtime.bamf_bundle import _darwin_source_authority as boundary
from bilqis_mlx.semantics.cognitive_dependencies import DependencyKind
from scripts.authority_store import io as authority_io
from scripts.authority_store.lifecycle import AuthorityStoreOperator


FIXTURE_RESERVE_GIB = 2.0


def fixture_root(root: Path) -> Path:
    """Confine the witness to its private, disposable student directory."""
    root = Path(root)
    parent = root.parent
    info = parent.stat()
    if (root.name != "student" or root.is_symlink()
            or not parent.name.startswith("bilqis-learning-safety-")
            or parent.is_symlink() or info.st_uid != os.geteuid()
            or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077):
        raise ValueError("Learning-safety witness requires a private fixture root")
    return parent


def fixture_account(root: Path):
    home = fixture_root(root) / "account"
    if home.is_symlink() or not home.is_dir():
        raise ValueError("Missing learning-safety fixture account")
    # Substitute only OS account discovery. The real fixed-path reader still
    # opens, validates, digests and rechecks its independently provisioned root.
    return patch.object(
        boundary, "_effective_account_home", return_value=(os.geteuid(), str(home)))


def provision_fixture_account(root: Path) -> str:
    home = fixture_root(root) / "account"
    home.mkdir(mode=0o700)
    public = Ed25519PrivateKey.generate().public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw).hex()
    registry = SourceAuthorityRegistry((SourceAuthorityKey(
        "fixture:learning-safety", public,
        (SourceAuthorityScope(DependencyKind.ARTIFACT, "learning-safety:"),),
    ),))
    approval = home / ".entif-ai" / authority_io.APPROVAL_FILE
    approval.parent.mkdir(mode=0o700)
    authority_io.write_exact(approval, json.dumps({
        "schema": authority_io.APPROVAL_SCHEMA,
        "operation": "install",
        "role": authority_io.ROLE_WORKER,
        "registry_sha256": registry.digest,
        "current_registry_sha256": None,
        "signer_owner_id": None,
        "signer_public_key_hex": None,
    }).encode())
    with fixture_account(root):
        status = AuthorityStoreOperator().install(json.dumps(registry.to_record()).encode())
    if status.registry_sha256 != registry.digest or status.signer_present:
        raise AssertionError("Learning-safety fixture authority provisioning failed")
    return registry.digest


def fixture_publication_budget(root: Path):
    """Retain real write-byte checks with a disposable-run disk reserve."""
    from bilqis_mlx.runtime import bamf_first_student as foundation

    fixture_root(root)
    publish = foundation.publish_initial_generation

    def publish_fixture(target, prepared):
        if Path(target).resolve() != root.resolve():
            raise ValueError("Learning-safety publication escaped its fixture")
        return publish(target, prepared, reserve_gib=FIXTURE_RESERVE_GIB)

    # The workstation reserve is independent of the disposable CI witness.
    # Only the fixture genesis call is rebound; publication and its guards run.
    return patch.object(foundation, "publish_initial_generation", publish_fixture)


def checked_create_args(root: Path, args: list[str]):
    from bilqis_mlx.presentation.operator_cli.parser import parse_args

    fixture_root(root)
    argv = ["train", "--human-run", "--run-dir", str(root), *args]
    parsed = parse_args(argv)
    if root.exists() or parsed.resume or parsed.dry_run or parsed.run_dir != root:
        raise ValueError("Learning-safety witness may only create its disposable student")
    return argv, parsed


def create_student(root: Path, args: list[str]) -> int:
    from bilqis_mlx.cli import main
    from bilqis_mlx.runtime.trainer_resource_governor import governor_active

    if not governor_active():
        raise RuntimeError("Learning-safety fixture requires its resource governor")
    argv, _ = checked_create_args(root, args)
    with fixture_account(root), fixture_publication_budget(root):
        return main(argv)


def governed_create(root: Path, args: list[str]) -> int:
    from bilqis_mlx.runtime import trainer_resource_governor as governor
    from bilqis_mlx.runtime.memory_safety import (
        TrainerMemoryPolicy, TRAINER_MEMORY_CEILING_ENV,
    )

    parent = fixture_root(root)
    _, parsed = checked_create_args(root, args)
    ceiling = parsed.memory_ceiling_gib
    policy = TrainerMemoryPolicy.from_environment(
        ceiling, default_sample_ms=governor.HUMAN_TRAIN_SAMPLE_MS)
    environment = dict(os.environ)
    environment[TRAINER_MEMORY_CEILING_ENV] = str(ceiling)
    environment.setdefault("BILQIS_TRAINER_MEMORY_SAMPLE_MS", str(governor.HUMAN_TRAIN_SAMPLE_MS))
    environment["BILQIS_DATA_PLANE"] = str(parent / "plane.sqlite3")
    result = governor.run_governed_command(
        [sys.executable, "-B", "-m", "scripts.quality.learning.fixture",
         "worker", str(root), *args], policy=policy, env=environment,
        receipt_path=parent / ".student.trainer-resource-governor.json")
    if result.status != "EXITED":
        print(f"Learning-safety resource governor blocked: {result.guard_reason}", file=sys.stderr)
        return 1
    return int(result.returncode or 0)


if __name__ == "__main__":
    mode, raw_root, *arguments = sys.argv[1:]
    root = Path(raw_root)
    if mode == "worker":
        raise SystemExit(create_student(root, arguments))
    if mode == "governed":
        raise SystemExit(governed_create(root, arguments))
    raise ValueError("Unknown learning-safety fixture mode")
