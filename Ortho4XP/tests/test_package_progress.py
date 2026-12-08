"""#2407: a package save reports its progress, stops on Cancel, writes its
file outside the destination and moves it in under its final name (a
synced folder's provider undid the old in-folder rename), leaves nothing
when it fails or is cancelled, retries a refused move, refuses a file that
is gone a moment later, and is refused while its tile builds.  Synthetic
packages; no wall-time assert."""
from __future__ import annotations

import errno
import json
import os
import sys
import tarfile
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from o4_engine import library as LIB  # noqa: E402
from o4_engine.events import CAPABILITIES, PackageProgress  # noqa: E402
from tile_bundle import BundleRefused  # noqa: E402
from tile_bundle import landing as LANDING  # noqa: E402
from tile_bundle import package as PKG  # noqa: E402
from tile_bundle import progress as PROGRESS  # noqa: E402

WAIT_S = 10.0
MANIFEST = {"format": "xptb-2", "tiles": [{"tile": "+52-002"}], "sources": [],
            "licence": "ODbL-1.0", "warning": ""}
BLOBS = {"data/a.bin": os.urandom(300_000), "data/b.bin": b"b" * 200_000}


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    """The engine's scratch folder, apart from the destination ``tmp_path/out``."""
    folder = tmp_path / "scratch"
    monkeypatch.setenv(LANDING.SCRATCH_ENV, str(folder))
    (tmp_path / "out").mkdir()
    return folder


def test_a_save_reports_every_byte_written_and_names_the_file(tmp_path, scratch):
    seen, during = [], []

    def send(**kw):
        seen.append(kw)
        during.append(sorted(os.listdir(tmp_path / "out")))
    reporter = PROGRESS.Reporter(send, every=0.0)
    out = str(tmp_path / "out" / "XPTerrainBuilder_+52-002.xptb")
    with PROGRESS.reporting(reporter):
        assert PKG.write(out, MANIFEST, BLOBS) == out
    assert os.listdir(tmp_path / "out") == ["XPTerrainBuilder_+52-002.xptb"]
    assert set(map(tuple, during)) == {()}     # nothing in the folder while writing
    assert os.listdir(scratch) == []
    assert {kw["phase"] for kw in seen} == {PROGRESS.WRITING}
    last = seen[-1]
    assert last["done"] == last["total"] >= sum(map(len, BLOBS.values()))
    assert last["files_done"] == last["files_total"] == len(BLOBS) + 2
    dones = [kw["done"] for kw in seen]
    assert dones == sorted(dones)
    with tarfile.open(out, "r:xz") as tar:
        assert json.load(tar.extractfile("manifest.json"))["tiles"] == MANIFEST["tiles"]
        assert tar.extractfile("data/a.bin").read() == BLOBS["data/a.bin"]


def test_cancel_stops_the_write_and_removes_the_scratch(tmp_path, scratch):
    stop = threading.Event()

    def send(**kw):
        if kw["done"] > 0:
            stop.set()                 # the user's Cancel, mid-write
    out = str(tmp_path / "out" / "p.xptb")
    with PROGRESS.reporting(PROGRESS.Reporter(send, stop, every=0.0)):
        with pytest.raises(BundleRefused, match="cancelled"):
            PKG.write(out, MANIFEST, BLOBS)
    assert os.listdir(tmp_path / "out") == [] and os.listdir(scratch) == []


def test_a_refused_move_is_retried_then_named_with_its_cause(tmp_path, monkeypatch, scratch):
    monkeypatch.setattr(LANDING, "RENAME_WAIT_S", 0.0)
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(src)
        if len(calls) < 3:
            raise PermissionError(1, "Operation not permitted")
        real(src, dst)
    monkeypatch.setattr(LANDING.os, "replace", flaky)
    out_dir = tmp_path / "out"
    PKG.write(str(out_dir / "p.xptb"), MANIFEST, BLOBS)
    assert os.listdir(out_dir) == ["p.xptb"] and len(calls) == 3
    assert not os.path.dirname(calls[0]).startswith(str(out_dir))

    def never(src, dst):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(LANDING.os, "replace", never)
    with pytest.raises(BundleRefused, match="could not be saved as q.xptb.*Operation "
                       "not permitted.*Dropbox or iCloud"):
        PKG.write(str(out_dir / "q.xptb"), MANIFEST, BLOBS)
    assert os.listdir(out_dir) == ["p.xptb"] and os.listdir(scratch) == []


def test_a_file_a_sync_app_takes_away_is_not_saved(tmp_path, monkeypatch, scratch):
    """The 1.0.616 report: the move succeeds, then the file is gone (or
    another size) — refused with the cause, never "Saved"."""
    real = os.replace

    def undone(src, dst):
        real(src, dst)
        os.rename(dst, dst + ".tmp")           # the provider puts the old name back
    monkeypatch.setattr(LANDING.os, "replace", undone)
    out = str(tmp_path / "out" / "p.xptb")
    with pytest.raises(BundleRefused, match="gone a moment later.*sync app"):
        PKG.write(out, MANIFEST, BLOBS)

    def truncated(src, dst):
        real(src, dst)
        with open(dst, "r+b") as handle:
            handle.truncate(10)
    monkeypatch.setattr(LANDING.os, "replace", truncated)
    with pytest.raises(BundleRefused, match="held 10 of its"):
        PKG.write(out, MANIFEST, BLOBS)
    assert os.listdir(scratch) == []


def test_across_volumes_the_bytes_are_copied_to_the_final_name(tmp_path, monkeypatch, scratch):
    def cross(src, dst):
        raise OSError(errno.EXDEV, "Cross-device link")
    monkeypatch.setattr(LANDING.os, "replace", cross)
    out = tmp_path / "out" / "p.xptb"
    PKG.write(str(out), MANIFEST, BLOBS)
    assert os.listdir(out.parent) == ["p.xptb"] and os.listdir(scratch) == []
    with tarfile.open(out, "r:xz") as tar:
        assert tar.extractfile("data/a.bin").read() == BLOBS["data/a.bin"]


def test_the_scratch_is_on_the_destinations_volume_when_it_can_be(tmp_path, monkeypatch):
    monkeypatch.delenv(LANDING.SCRATCH_ENV)
    monkeypatch.setattr(LANDING.FNAMES, "Tmp_dir", str(tmp_path / "engine_tmp"))
    path = LANDING.scratch_path(str(tmp_path / "out" / "p.xptb"))
    assert path.startswith(str(tmp_path / "engine_tmp" / "package_export"))
    assert os.path.basename(path) == "p.xptb"
    LANDING.discard(path)
    assert os.listdir(tmp_path / "engine_tmp" / "package_export") == []


def test_an_export_of_a_building_tile_is_refused():
    with pytest.raises(ValueError, match=r"Tile \+52-002 is building"):
        LIB.start(lambda e: None, "package_save", request=1,
                  building_tiles=lambda: {"+52-002"},
                  tiles=[[52, -2]], working_dir="", out="/nowhere")
    with pytest.raises(ValueError, match="building"):
        LIB.start(lambda e: None, "library_export_bundle", request=2,
                  building_tiles=lambda: {"+52-002"},
                  lat=52, lon=-2, working_dir="", out_dir="/nowhere")


def test_the_engine_streams_progress_and_cancel_ends_the_run(monkeypatch):
    """``library.start`` installs the reporter; ``library_cancel`` with the
    command's id stops the save; LibraryReady carries the cancel sentence."""
    events, started, ended = [], threading.Event(), threading.Event()

    def fake_save(**_kw):
        report = PROGRESS.current()
        report.report(PROGRESS.READING, 1, 10, 1, 10, force=True)
        started.set()
        for _ in range(int(WAIT_S * 100)):      # bounded: cancel ends it
            report.report(PROGRESS.WRITING, 1, 10, 1, 10)
            threading.Event().wait(0.01)
        return {"path": "never"}

    def emit(event):
        events.append(event)
        if type(event).__name__ == "LibraryReady":
            ended.set()
    monkeypatch.setitem(LIB._COMMANDS, "package_save", (fake_save, None))
    assert LIB.start(emit, "package_save", request=77, tiles=[[1, 2]]) == {
        "status": "started"}
    assert started.wait(WAIT_S)
    assert LIB.cancel(request=77) == {"cancelling": True}
    assert ended.wait(WAIT_S)
    progress = [e for e in events if isinstance(e, PackageProgress)]
    assert progress[0].request == 77 and progress[0].phase == PROGRESS.READING
    assert events[-1].error == PROGRESS.CANCELLED and events[-1].request == 77
    assert LIB.cancel(request=77) == {"cancelling": False}


def test_the_capability_is_announced():
    assert "package_progress" in CAPABILITIES
