"""#2366: the pack row's Adjust… opened again on an unchanged pack reads no
OBJ, DDS, DSF or dump body -- the report is kept between opens, keyed by
the identity of its inputs (``adjust_edit._report_inputs``) -- and says
exactly what a fresh read says; any change to the pack or to the
remembered answers reads it again.  The checks run for real on the
Optimise twins' synthetic pack (``pack_optimise_fixture``)."""
from __future__ import annotations

import builtins
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import O4_UI_Utils as UI  # noqa: E402
import pack_optimise_fixture as FX  # noqa: E402
from auto_patch import adjust_edit as AE  # noqa: E402
from auto_patch import adjust_stage as AS  # noqa: E402
from auto_patch import object_stage as OST  # noqa: E402
from auto_patch import optimise_stage as OS  # noqa: E402
from auto_patch_v2.airport import pack_choice as PC  # noqa: E402

BODIES = (".obj", ".dds", ".dsf", ".txt", ".anchor_bak")


@pytest.fixture
def rp(tmp_path, monkeypatch):
    monkeypatch.setattr(PC, "store_path",
                        lambda name: str(tmp_path / "prefs" / name))
    (tmp_path / "prefs").mkdir()
    rp = FX.make_pack(tmp_path, monkeypatch)
    (rp.pack / "objects" / "car.dds").write_bytes(b"DDS " + b"\0" * 124)
    for name in ("pack_adjust", "pack_optimise", "pack_old_forests"):
        monkeypatch.setattr(UI, name, lambda **f: None)
    from auto_patch_v2.airport.dsf_write import pristine_dsf_path

    def fake_dump(pack_root, lat, lon, *, read_only):
        if (lat, lon) != (25, 51):
            return None
        pristine = pristine_dsf_path(str(rp.dsf))
        return OST._PackDump(rp.pack.name, str(rp.dsf), pristine, pristine,
                             str(tmp_path))
    monkeypatch.setattr(OST, "pack_dump", fake_dump)
    AE._forget_reports()
    yield rp
    AE._forget_reports()


def _opened(monkeypatch) -> list[str]:
    """Every file body opened from now on (OBJ, DDS, DSF, dumps)."""
    seen: list[str] = []
    real = builtins.open

    def counting(file, *a, **k):
        if isinstance(file, (str, os.PathLike)) and str(file).lower().endswith(BODIES):
            seen.append(str(file))
        return real(file, *a, **k)
    monkeypatch.setattr(builtins, "open", counting)
    monkeypatch.setattr(io, "open", counting)
    return seen


def _adjust(rp) -> dict:
    return AS.adjust_choice(str(rp.pack), "adjust", 25, 51)


def test_a_second_open_reads_no_body_and_says_the_same(rp, monkeypatch):
    first = _adjust(rp)
    assert first["state"] == "adjust" and first["steps"], \
        "the twin's pack has Optimise steps to report"
    AE._forget_reports()
    opened = _opened(monkeypatch)
    fresh = _adjust(rp)
    assert any(p.endswith(".obj") for p in opened), "a fresh read reads the OBJs"
    del opened[:]
    again = _adjust(rp)
    assert opened == [], "the second open reads no OBJ, DDS, DSF or dump"
    assert again == fresh == first, "the kept report is the fresh one"


def test_the_caller_cannot_change_the_kept_report(rp):
    first = _adjust(rp)
    first["items"].append({"key": "x"})
    for row in first["steps"]:
        row["checked"] = "changed"
    again = _adjust(rp)
    assert {"key": "x"} not in again["items"]
    assert all(r["checked"] != "changed" for r in again["steps"])


def test_a_changed_object_is_read_again(rp, monkeypatch):
    _adjust(rp)
    (rp.pack / "objects" / "car.obj").write_text(FX.OBJ.format(idx=90000),
                                                 encoding="utf-8", newline="")
    opened = _opened(monkeypatch)
    _adjust(rp)
    assert any(p.endswith("car.obj") for p in opened), \
        "an object edited: the report is read again"


def test_a_new_answer_is_read_again(rp, monkeypatch):
    _adjust(rp)
    OS.STORE.remember(str(rp.pack), "never")
    opened = _opened(monkeypatch)
    _adjust(rp)
    assert opened, "a remembered answer changed: the report is read again"


def test_a_sibling_airport_is_part_of_the_key(rp):
    before = AE._report_inputs(str(rp.pack), 25, 51)
    other = rp.pack.parent / "Other Airport" / "Earth nav data"
    other.mkdir(parents=True)
    (other / "apt.dat").write_text("I\n1100\n", encoding="utf-8",
                                    newline="\n")
    assert AE._report_inputs(str(rp.pack), 25, 51) != before
