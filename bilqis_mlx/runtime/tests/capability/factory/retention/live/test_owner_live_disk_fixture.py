"""Bounded C05 fixture admission never substitutes a codec headroom stub."""
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest

from bilqis_mlx.runtime import disk
from bilqis_mlx.runtime.bamf_bundle import codec
from bilqis_mlx.runtime.tests.capability.factory.retention.live import (
    owner_live_disk_fixture as fixture,
)


@pytest.fixture
def bound_fixture(tmp_path, monkeypatch):
    root = tmp_path / "owned"
    root.mkdir()
    db = root / "fixture.sqlite3"
    run = root / "run"
    run.mkdir()
    monkeypatch.setenv("BILQIS_BOUNDED_RUN_IMAGE", str(tmp_path / "image.sparsebundle"))
    monkeypatch.setenv("TMPDIR", str(root))
    monkeypatch.setenv("BILQIS_DATA_PLANE", str(db))
    return root, db, run


def test_bound_fixture_uses_native_headroom_and_explicit_temp_root(bound_fixture):
    root, db, run = bound_fixture
    original = codec.assert_headroom
    previous_temp = tempfile.tempdir
    with patch.object(fixture, "assert_headroom") as native:
        with fixture.bounded_fixture_environment():
            assert tempfile.gettempdir() == str(root)
            with fixture.fixture_publication_budget(run, ordinary_reserve_gib=0.) as reserve:
                assert reserve == 100.
                assert codec.assert_headroom is original
                with tempfile.TemporaryDirectory() as work:
                    assert Path(work).parent == root
        assert tempfile.tempdir == previous_temp
    assert [call.args[0] for call in native.call_args_list] == [root, db, root, db, run]
    assert all(call.kwargs == {"reserve_gib": 100.} for call in native.call_args_list)


@pytest.mark.parametrize("legacy_reserve", (0., 100.))
def test_unbound_fixture_preserves_original_budget(legacy_reserve, tmp_path, monkeypatch):
    monkeypatch.delenv("BILQIS_BOUNDED_RUN_IMAGE", raising=False)
    original = codec.assert_headroom
    with patch.object(fixture, "assert_headroom") as native:
        with fixture.bounded_fixture_environment():
            with fixture.fixture_publication_budget(tmp_path, ordinary_reserve_gib=legacy_reserve) as reserve:
                assert reserve == legacy_reserve
                assert codec.assert_headroom is not original
        native.assert_not_called()
    assert codec.assert_headroom is original


@pytest.mark.parametrize("damage", ("missing-db", "foreign-db", "noncanonical-temp", "linked-db", "foreign-run"))
def test_bound_fixture_refuses_unowned_paths_before_publication(bound_fixture, monkeypatch, damage):
    root, db, run = bound_fixture
    if damage == "missing-db":
        monkeypatch.delenv("BILQIS_DATA_PLANE")
    elif damage == "foreign-db":
        monkeypatch.setenv("BILQIS_DATA_PLANE", str(root.parent / "elsewhere.sqlite3"))
    elif damage == "noncanonical-temp":
        monkeypatch.setenv("TMPDIR", str(root / ".." / root.name))
    elif damage == "linked-db":
        other = root / "other.sqlite3"
        other.touch()
        db.hardlink_to(other)
    else:
        run = root.parent
    with patch.object(fixture, "assert_headroom"), pytest.raises(ValueError, match="C05_BOUND_FIXTURE"):
        with fixture.bounded_fixture_environment():
            with fixture.fixture_publication_budget(run, ordinary_reserve_gib=0.):
                pytest.fail("invalid fixture reached publication")


def test_bound_fixture_refusal_precedes_temporary_directory(bound_fixture):
    previous_temp = tempfile.tempdir
    refusal = disk.DiskBudgetExhausted({"sufficient": False})
    with patch.object(fixture, "assert_headroom", side_effect=refusal):
        with pytest.raises(disk.DiskBudgetExhausted):
            with fixture.bounded_fixture_environment():
                pytest.fail("insufficient disk reached fixture")
    assert tempfile.tempdir == previous_temp

@pytest.mark.parametrize("kind", ("database", "wal", "cas", "archive"))
def test_bound_fixture_requires_fresh_database_custody(bound_fixture, kind):
    root, db, _ = bound_fixture
    if kind == "database":
        db.touch()
    elif kind == "wal":
        Path(f"{db}-wal").touch()
    else:
        Path(f"{db}.{('objects' if kind == 'cas' else 'archive')}").mkdir()
    with patch.object(fixture, "assert_headroom") as native:
        with pytest.raises(ValueError, match="C05_BOUND_FIXTURE_DATABASE_NOT_PRIVATE"):
            with fixture.bounded_fixture_environment():
                pytest.fail("existing database was admitted")
        native.assert_not_called()


@pytest.mark.parametrize("redirect", ("remove-image", "other-image", "other-db", "temp-root"))
def test_bound_admission_cannot_fall_back_or_redirect(bound_fixture, monkeypatch, redirect):
    root, db, run = bound_fixture
    original = codec.assert_headroom
    with patch.object(fixture, "assert_headroom"), fixture.bounded_fixture_environment():
        if redirect == "remove-image":
            monkeypatch.delenv("BILQIS_BOUNDED_RUN_IMAGE")
        elif redirect == "other-image":
            monkeypatch.setenv("BILQIS_BOUNDED_RUN_IMAGE", str(root.parent / "other.sparsebundle"))
        elif redirect == "other-db":
            monkeypatch.setenv("BILQIS_DATA_PLANE", str(db.with_name("other.sqlite3")))
        else:
            monkeypatch.setattr(tempfile, "tempdir", str(root.parent))
        with pytest.raises(ValueError, match="C05_BOUND_FIXTURE"):
            with fixture.fixture_publication_budget(run, ordinary_reserve_gib=0.):
                pytest.fail("redirected scope reached publication")
        assert codec.assert_headroom is original


def test_bound_publication_requires_admission_and_pins_created_database(bound_fixture):
    root, db, run = bound_fixture
    with pytest.raises(ValueError, match="C05_BOUND_FIXTURE_ADMISSION_REQUIRED"):
        with fixture.fixture_publication_budget(run, ordinary_reserve_gib=0.):
            pytest.fail("unadmitted bound publication")
    with patch.object(fixture, "assert_headroom"), fixture.bounded_fixture_environment():
        db.touch()
        with fixture.fixture_publication_budget(run, ordinary_reserve_gib=0.) as reserve:
            assert reserve == 100.
        db.rename(root / "retired.sqlite3")
        db.touch()
        with pytest.raises(ValueError, match="C05_BOUND_FIXTURE_DATABASE_CHANGED"):
            with fixture.fixture_publication_budget(run, ordinary_reserve_gib=0.):
                pytest.fail("replacement database reached publication")
