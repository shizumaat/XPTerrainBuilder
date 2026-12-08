"""#2407: a package save reports its progress, stops on Cancel, leaves no
``.tmp`` when it fails or is cancelled, retries a refused rename, and is
refused while its tile builds.  Synthetic packages; no wall-time assert."""
from __future__ import annotations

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
from tile_bundle import package as PKG  # noqa: E402
from tile_bundle import progress as PROGRESS  # noqa: E402

WAIT_S = 10.0
MANIFEST = {"format": "xptb-2", "tiles": [{"tile": "+52-002"}], "sources": [],
            "licence": "ODbL-1.0", "warning": ""}
BLOBS = {"data/a.bin": os.urandom(300_000), "data/b.bin": b"b" * 200_000}


def test_a_save_reports_every_byte_written_and_names_the_file(tmp_path):
    seen = []
    reporter = PROGRESS.Reporter(lambda **kw: seen.append(kw), every=0.0)
    out = str(tmp_path / "XPTerrainBuilder_+52-002.xptb")
    with PROGRESS.reporting(reporter):
        assert PKG.write(out, MANIFEST, BLOBS) == out
    assert os.listdir(tmp_path) == ["XPTerrainBuilder_+52-002.xptb"]
    assert {kw["phase"] for kw in seen} == {PROGRESS.WRITING}
    last = seen[-1]
    assert last["done"] == last["total"] >= sum(map(len, BLOBS.values()))
    assert last["files_done"] == last["files_total"] == len(BLOBS) + 2
    dones = [kw["done"] for kw in seen]
    assert dones == sorted(dones)
    with tarfile.open(out, "r:xz") as tar:
        assert json.load(tar.extractfile("manifest.json"))["tiles"] == MANIFEST["tiles"]
        assert tar.extractfile("data/a.bin").read() == BLOBS["data/a.bin"]


def test_cancel_stops_the_write_and_removes_the_tmp(tmp_path):
    stop = threading.Event()

    def send(**kw):
        if kw["done"] > 0:
            stop.set()                 # the user's Cancel, mid-write
    out = str(tmp_path / "p.xptb")
    with PROGRESS.reporting(PROGRESS.Reporter(send, stop, every=0.0)):
        with pytest.raises(BundleRefused, match="cancelled"):
            PKG.write(out, MANIFEST, BLOBS)
    assert os.listdir(tmp_path) == []


def test_a_refused_rename_is_retried_then_named_with_its_cause(tmp_path, monkeypatch):
    monkeypatch.setattr(PKG, "RENAME_WAIT_S", 0.0)
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(src)
        if len(calls) < 3:
            raise PermissionError(1, "Operation not permitted")
        real(src, dst)
    monkeypatch.setattr(PKG.os, "replace", flaky)
    out = str(tmp_path / "p.xptb")
    PKG.write(out, MANIFEST, BLOBS)
    assert os.listdir(tmp_path) == ["p.xptb"] and len(calls) == 3

    def never(src, dst):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(PKG.os, "replace", never)
    with pytest.raises(BundleRefused, match="could not be named q.xptb.*Operation "
                       "not permitted.*Dropbox or iCloud"):
        PKG.write(str(tmp_path / "q.xptb"), MANIFEST, BLOBS)
    assert sorted(os.listdir(tmp_path)) == ["p.xptb"]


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
