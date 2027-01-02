"""Imagery is never deleted on an error that does not prove corruption.

Reference incident (2026-08-12): the app ran while a macOS TCC
volume-access dialog was killed unanswered; in the permission-denied
window the engine treated healthy orthophotos as missing, failed to
re-fetch them, and the cleanup path deleted the KCLT imagery.

Per site, two twins:
  (a) a PermissionError during the read leaves the artifact intact and
      says so loudly;
  (b) the re-run with permission restored finds the preserved artifact
      byte-for-byte and does not re-download it.

Headless: tmp_path only, no network, no X-Plane install.  Reads are made
to fail by monkeypatching ``os.stat`` / ``Image.save`` rather than by
chmod, so the test is deterministic and root-proof.
"""
from __future__ import annotations

import errno
import os
import sys

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import O4_File_Names as FNAMES  # noqa: E402
import O4_Imagery_Utils as IMG  # noqa: E402
import O4_UI_Utils as UI  # noqa: E402

TIL_X, TIL_Y, ZL, PROVIDER = 18720, 8144, 16, "TEST"
ATTRS = (TIL_X, TIL_Y, ZL, PROVIDER)


class _StubTile:
    def __init__(self, build_dir: str) -> None:
        self.lat, self.lon = 35, -81      # KCLT's tile
        self.mask_zl = 14
        self.build_dir = build_dir


def _tiny_jpeg(path, colour=(3, 5, 7)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (8, 8), colour).save(path)
    return path


@pytest.fixture
def imagery(tmp_path, monkeypatch):
    """A tile whose orthophoto for ATTRS already exists on disk."""
    monkeypatch.setattr(FNAMES, "Imagery_dir", str(tmp_path / "Orthophotos"))
    monkeypatch.setitem(
        IMG.providers_dict,
        PROVIDER,
        {"code": PROVIDER, "imagery_dir": "normal", "color_filters": "none"},
    )
    monkeypatch.setattr(UI, "red_flag", 0)
    tile = _StubTile(str(tmp_path / "pack"))
    file_name = FNAMES.jpeg_file_name_from_attributes(*ATTRS)
    file_dir = FNAMES.jpeg_file_dir_from_attributes(
        tile.lat, tile.lon, ZL, IMG.providers_dict[PROVIDER]
    )
    path = _tiny_jpeg(os.path.join(file_dir, file_name))
    return tile, file_dir, file_name, path


def _deny_stat(monkeypatch, denied_path):
    real_stat = os.stat

    def fake_stat(path, *args, **kwargs):
        if str(path) == str(denied_path):
            raise PermissionError(errno.EACCES, "Operation not permitted")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", fake_stat)


def _whole_download(monkeypatch):
    """Every part of the fetch arrives; the save is the test's."""
    monkeypatch.setattr(
        IMG,
        "build_texture_from_tilbox",
        lambda *a, **k: (1, Image.new("RGB", (64, 64), "green")),
    )
    monkeypatch.setattr(
        IMG,
        "build_texture_from_bbox_and_size",
        lambda *a, **k: (1, Image.new("RGB", (64, 64), "green")),
    )


# ---------------------------------------------------------------------------
# artifact_state: the third answer os.path.isfile cannot give
# ---------------------------------------------------------------------------
def test_artifact_state_distinguishes_absent_from_unreadable(
    tmp_path, monkeypatch
):
    present = _tiny_jpeg(str(tmp_path / "a.jpg"))
    assert IMG.artifact_state(present) == "present"
    assert IMG.artifact_state(str(tmp_path / "gone.jpg")) == "absent"
    _deny_stat(monkeypatch, present)
    assert IMG.artifact_state(present) == "unreadable"
    # The pre-hardening probe collapses the two — this is the amplifier.
    # Posed through the os.stat patch, which only POSIX isfile routes
    # through; Windows' os.path.isfile is the C builtin nt._path_isfile and
    # never sees the patch (#92) — the law above holds on both.
    if sys.platform != "win32":
        assert os.path.isfile(present) is False


# ---------------------------------------------------------------------------
# S1/S2 twin (a): a denied read/write never queues a deletion
# ---------------------------------------------------------------------------
def test_unreadable_orthophoto_is_not_redownloaded(imagery, monkeypatch):
    tile, _, _, path = imagery
    before = open(path, "rb").read()
    _deny_stat(monkeypatch, path)

    def _must_not_download(*a, **k):
        raise AssertionError("re-downloaded over an unreadable orthophoto")

    monkeypatch.setattr(IMG, "download_jpeg_ortho", _must_not_download)
    assert IMG.build_jpeg_ortho(tile, *ATTRS) == 0
    assert open(path, "rb").read() == before


def test_denied_save_keeps_the_file(
    imagery, monkeypatch
):
    tile, file_dir, file_name, path = imagery
    before = open(path, "rb").read()
    _whole_download(monkeypatch)
    monkeypatch.setattr(
        Image.Image,
        "save",
        lambda self, *a, **k: (_ for _ in ()).throw(
            PermissionError(errno.EACCES, "Operation not permitted")
        ),
    )
    assert (
        IMG.download_jpeg_ortho(file_dir, file_name, *ATTRS) == 0
    )
    assert os.path.isfile(path)
    assert open(path, "rb").read() == before


# ---------------------------------------------------------------------------
# S1 twin (b): the re-run with permission restored finds it intact
# ---------------------------------------------------------------------------
def test_restored_permission_rerun_reuses_the_preserved_artifact(
    imagery, monkeypatch
):
    tile, file_dir, file_name, path = imagery
    before = open(path, "rb").read()

    # Arm 1: the permission-denied window.
    _whole_download(monkeypatch)
    monkeypatch.setattr(
        Image.Image,
        "save",
        lambda self, *a, **k: (_ for _ in ()).throw(
            PermissionError(errno.EACCES, "Operation not permitted")
        ),
    )
    assert IMG.download_jpeg_ortho(file_dir, file_name, *ATTRS) == 0

    # Arm 2: permission restored (the stat succeeds again), nothing else
    # changed — the preserved orthophoto is found and reused.
    monkeypatch.setattr(
        IMG,
        "download_jpeg_ortho",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("re-downloaded a preserved orthophoto")
        ),
    )
    assert IMG.build_jpeg_ortho(tile, *ATTRS) == 1
    assert open(path, "rb").read() == before
