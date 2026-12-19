"""OUR OUTPUT RE-SAVED BY ANOTHER PROGRAM (issue #2367) — the D9 row of
``backup_state`` and ``derived_dsf``'s mapping of split-body rows back to
their source objects.

Synthetic packs only: DSF "files" here are their own text (the mapping is
pure text; :func:`mend`'s DSFTool steps are stood in for by a copy), so no
X-Plane install and no DSFTool are touched.  The real-pack replay (KSEZ
+34-112, 88 body rows -> 58 source rows, equal to the owner's hand-repaired
DSF row for row) is the lane's evidence, not a test."""
from __future__ import annotations

import shutil

import pytest
from auto_patch_v2.airport import backup_state as B
from auto_patch_v2.airport import derived_dsf as D
from auto_patch_v2.airport import dsf_write as W
from auto_patch_v2.geom.place_matrix import authored_ll
from auto_patch_v2.model.placement import CUT_MARK

LAT, LON, HDG = 34.8479, -111.7915, 136.144656
#: two placements of objects/a.obj, 30 m apart, and one of objects/b.obj
A1 = (LAT, LON)
A2 = authored_ll(LAT, LON, 0.0, 30.0, 0.0)
OFF0, OFF1 = (3.55, 0.1, 6.307), (-4.0, 0.0, -2.0)
B0 = "objects/a__b0_0f04e319.obj"
B1 = "objects/a__b1_7dbe2691.obj"

ORIGINAL = ("PROPERTY sim/west -112\n"
            "OBJECT_DEF objects/a.obj\n"
            "OBJECT_DEF objects/b.obj\n"
            f"OBJECT 0 {A1[1]:.9f} {A1[0]:.9f} {HDG:.6f}\n"
            f"OBJECT 1 -111.79 34.85 90.000000\n"
            f"OBJECT 0 {A2[1]:.9f} {A2[0]:.9f} {HDG:.6f}\n")


def _body(anchor, off):
    lat, lon = authored_ll(anchor[0], anchor[1], HDG, off[0], off[2])
    return f"{lon:.9f} {lat:.9f} {HDG:.6f}"


def _resaved(extra: str = "") -> str:
    """What WED writes from our output: the bodies placed as objects, the
    author's ``a.obj`` no longer placed, one row the user added."""
    return ("PROPERTY sim/west -112\n"
            "OBJECT_DEF objects/b.obj\n"
            f"OBJECT_DEF {B0}\n"
            f"OBJECT_DEF {B1}\n"
            f"OBJECT 1 {_body(A1, OFF0)}\n"
            f"OBJECT 2 {_body(A1, OFF1)}\n"
            "OBJECT 0 -111.79 34.85 90.000000\n"
            f"OBJECT 1 {_body(A2, OFF0)}\n"
            f"OBJECT 2 {_body(A2, OFF1)}\n"
            "OBJECT 0 -111.80 34.86 45.000000\n" + extra)


def _source(pack):
    (pack / "objects").mkdir(parents=True, exist_ok=True)
    (pack / "objects" / "a.obj").write_text(newline="\n", encoding="utf-8", data=
        "I\n800\nOBJ\n\nVT 12 0 9 0 1 0 0 0\nVT -12 0 -9 0 1 0 0 0\n")


def _write_body(pack, name, off, mark=True):
    (pack / name).write_text(newline="\n", encoding="utf-8", data=
        "I\n800\nOBJ\n\nPOINT_COUNTS 0 0 0 0\n"
        + (f"{CUT_MARK}a body 0 offset {off[0]:.3f} {off[1]:.3f} {off[2]:.3f}\n"
           if mark else ""))


def _rows(text):
    return [ln.split() for ln in text.splitlines() if ln.startswith("OBJECT ")]


def _defs(text):
    return [ln.split(None, 1)[1] for ln in text.splitlines()
            if ln.startswith("OBJECT_DEF")]


# ── the mapping ─────────────────────────────────────────────────────────

def test_missing_bodies_go_back_on_the_reference_rows(tmp_path):
    """The KSEZ case: the body files are gone; every row of one body NAME
    shares one offset, solved from the reference; each placement's bodies
    collapse into ONE row of the source, at the author's own coordinates;
    the user's added row is kept."""
    _source(tmp_path)
    new, u = D._unsplit_text(_resaved(), str(tmp_path), ORIGINAL)
    assert (u.mapped, u.from_reference, u.sources, u.unresolved,
            u.defs_dropped) == (4, 4, 2, (), 2)
    assert _defs(new) == ["objects/b.obj", "objects/a.obj"]
    a_rows = sorted(r[2:] for r in _rows(new) if r[1] == "1")
    want = sorted(r[2:] for r in _rows(ORIGINAL) if r[1] == "0")
    assert a_rows == want                       # the author's rows, verbatim
    assert ["0", "-111.80", "34.86", "45.000000"] in [r[1:] for r in _rows(new)]
    assert len(_rows(new)) == 4


def test_a_body_file_gives_the_offset_of_a_moved_object(tmp_path):
    """The user moved the object in WED (bodies 40 m off every reference
    row): the body files still there give the offset, and the source goes
    where the bodies say."""
    _source(tmp_path)
    _write_body(tmp_path, B0, OFF0)
    _write_body(tmp_path, B1, OFF1)
    moved = authored_ll(LAT, LON, 0.0, 0.0, -40.0)
    text = ("OBJECT_DEF objects/b.obj\n"
            f"OBJECT_DEF {B0}\nOBJECT_DEF {B1}\n"
            f"OBJECT 1 {_body(moved, OFF0)}\nOBJECT 2 {_body(moved, OFF1)}\n")
    new, u = D._unsplit_text(text, str(tmp_path), ORIGINAL)
    assert (u.mapped, u.from_reference, u.sources) == (2, 0, 1)
    (row,) = _rows(new)
    assert row[1] == "1" and _defs(new) == ["objects/b.obj", "objects/a.obj"]
    assert D._metres(float(row[3]), float(row[2]), *moved) < 0.01


def test_nothing_to_trace_is_left_as_it_is(tmp_path):
    """No reference and no body file: the rows stay (the missing-art check
    names them), never a silent drop."""
    new, u = D._unsplit_text(_resaved(), str(tmp_path), None)
    assert new == _resaved()
    assert not u.changed and len(u.unresolved) == 4


def test_a_vendor_file_on_the_body_name_is_not_ours(tmp_path):
    """A pack's own ``x__b1_<hex>.obj`` without the writer's mark is the
    pack's object: nothing is mapped."""
    _source(tmp_path)
    _write_body(tmp_path, B0, OFF0, mark=False)
    _write_body(tmp_path, B1, OFF1, mark=False)
    new, u = D._unsplit_text(_resaved(), str(tmp_path), ORIGINAL)
    assert new == _resaved() and not u.changed


def test_a_source_row_already_there_is_not_written_twice(tmp_path):
    _source(tmp_path)
    keep = f"OBJECT 3 {A1[1]:.9f} {A1[0]:.9f} {HDG:.6f}\n"
    text = _resaved().replace("OBJECT_DEF " + B1 + "\n",
                              "OBJECT_DEF " + B1 + "\nOBJECT_DEF objects/a.obj\n")
    new, u = D._unsplit_text(text + keep, str(tmp_path), ORIGINAL)
    assert u.mapped == 4 and u.sources == 1
    assert len([r for r in _rows(new) if _defs(new)[int(r[1])] == "objects/a.obj"]) == 2


# ── the D9 row ──────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clean_memo():
    B.invalidate_memo()
    yield
    B.invalidate_memo()


def _pack(tmp_path, live: str, backup: "str | None"):
    pack = tmp_path / "pack"
    nav = pack / "Earth nav data" / "+30-120"
    nav.mkdir(parents=True)
    _source(pack)
    dsf = nav / "+34-112.dsf"
    dsf.write_text(newline="\n", encoding="utf-8", data=live)
    if backup is not None:
        (nav / "+34-112.dsf.anchor_bak").write_text(newline="\n", encoding="utf-8", data=backup)
    return pack, dsf


def test_d9_a_resave_of_our_output_is_derived_not_replaced(tmp_path):
    _pack_, dsf = _pack(tmp_path, _resaved(), ORIGINAL)
    v = B.classify_dsf(str(dsf))
    assert (v.state, v.row, v.read_path, v.may_write) == (
        B.State.DERIVED, "D9", str(dsf) + ".anchor_bak", True)


def test_d9_with_no_backup(tmp_path):
    _pack_, dsf = _pack(tmp_path, _resaved(), None)
    v = B.classify_dsf(str(dsf))
    assert (v.state, v.row) == (B.State.DERIVED, "D9")


def test_our_own_marked_output_stays_ours(tmp_path):
    marked = _resaved().replace(
        "PROPERTY sim/west -112\n",
        f"PROPERTY sim/west -112\nPROPERTY {B.OWNERSHIP_PROPERTY} 1.0\n")
    _pack_, dsf = _pack(tmp_path, marked, ORIGINAL)
    assert B.classify_dsf(str(dsf)).state is B.State.OURS


# ── the files ───────────────────────────────────────────────────────────

@pytest.fixture
def _text_tool(monkeypatch):
    """DSFTool stood in for: a "DSF" here is its own text."""
    monkeypatch.setattr(D, "_read_dump",
                        lambda dsf, out, tool: open(dsf, encoding="utf-8").read())

    def encode(text_path, dsf_out, tool):
        shutil.copyfile(text_path, dsf_out)
        return dsf_out
    monkeypatch.setattr(W, "encode", encode)


def test_mend_a_resave(tmp_path, _text_tool):
    """Row D9: the re-save is kept, the old backup retired, and the mapped
    file becomes BOTH the original and the live DSF (row D3)."""
    pack, dsf = _pack(tmp_path, _resaved(), ORIGINAL)
    m = D.mend(str(pack), str(dsf), "tool")
    assert m is not None and m.which == "resaved" and m.unsplit.mapped == 4
    names = sorted(p.name for p in dsf.parent.iterdir())
    assert any(n.startswith("+34-112.dsf.resaved-") for n in names)
    assert any(n.startswith("+34-112.dsf.anchor_bak.superseded-") for n in names)
    v = B.classify_dsf(str(dsf))
    assert v.state is B.State.PRISTINE
    assert "__b" not in dsf.read_text(encoding="utf-8")
    assert open(m.superseded, encoding="utf-8").read() == ORIGINAL
    assert D.mend(str(pack), str(dsf), "tool") is None      # once


def test_mend_a_backup_adopted_from_a_resave(tmp_path, _text_tool):
    """The KSEZ install of 2026-12-01: the BACKUP names the bodies (it was
    adopted from the re-save), the live DSF is ours; the reference is the
    newest retired backup that names none."""
    pack, dsf = _pack(tmp_path, "PROPERTY o4/placement_rewrite 1\n",
                      _resaved())
    retired = dsf.parent / "+34-112.dsf.anchor_bak.superseded-20261122T150700Z"
    retired.write_text(newline="\n", encoding="utf-8", data=ORIGINAL)
    m = D.mend(str(pack), str(dsf), "tool")
    assert m is not None and m.which == "backup" and not m.preserved
    assert "__b" not in (dsf.parent / "+34-112.dsf.anchor_bak").read_text(encoding="utf-8")
    assert dsf.read_text(encoding="utf-8") == "PROPERTY o4/placement_rewrite 1\n"
    assert retired.read_text(encoding="utf-8") == ORIGINAL                  # never touched
    assert open(m.superseded, encoding="utf-8").read() == _resaved()          # kept, renamed
