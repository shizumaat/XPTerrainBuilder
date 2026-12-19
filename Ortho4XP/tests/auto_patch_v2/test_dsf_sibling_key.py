"""#1584: a #25 sibling record names its pristine dump by a key that the
printed ``HEIGHTS`` row does not move (``dsf_dump_key``).

DSFTool's ``--dsf2text`` prints that row from memory it over-reads
(``dsf_heights``), so two dumps of one DSF can differ in it alone.  Keyed
on the printed text, a multi-airport DSF (TNCM + TFFG) read its
sibling's edits as stale and dropped them.  Rows recorded before the key
existed are re-keyed, never silently dropped.

Then ONE OWNER PER ROW (``row_owner``): what the sibling records may keep
when two airports claim one row or a body file is gone."""
from __future__ import annotations

import dataclasses
import json
import sys

import pytest

from auto_patch_v2.airport import backup_state as B
from auto_patch_v2.airport import dsf_dump_key as K
from auto_patch_v2.airport import dsf_write as W
from auto_patch_v2.airport import placement_write as PW
from auto_patch_v2.airport import row_owner as RO
from auto_patch_v2.model import placement as PM
from tests.auto_patch_v2.test_backup_state import (
    DUMP4, _Cut, _objs, _pack, _plan, _record_doc, _split, _stand_in_dsftool,
    _tffg, _tncm)


@pytest.fixture(autouse=True)
def _clean_memo():
    B.invalidate_memo()
    yield
    B.invalidate_memo()


def _redumping_dsftool(tmp_path, monkeypatch):
    """``--dsf2text`` prints a DIFFERENT ``HEIGHTS`` row on every call
    (DSFTool's over-read); ``--text2dsf`` is a byte copy."""
    tool = tmp_path / "dsftool.py"
    count = tmp_path / "dumps"
    tool.write_text(
        "import pathlib, shutil, sys\n"
        f"c = pathlib.Path({str(count)!r})\n"
        "n = int(c.read_text()) + 1 if c.exists() else 0\n"
        "if sys.argv[1] == '--dsf2text':\n"
        "    c.write_text(str(n))\n"
        "    body = ''.join(l for l in pathlib.Path(sys.argv[2]).read_text()\n"
        "                   .splitlines(True) if not l.startswith('HEIGHTS'))\n"
        "    pathlib.Path(sys.argv[3]).write_text(\n"
        "        f'HEIGHTS 1.00000 -{n}.0  # max encodeable 1.0\\n' + body)\n"
        "else:\n"
        "    shutil.copyfile(sys.argv[2], sys.argv[3])\n",
        encoding="utf-8", newline="")
    real_run = W.subprocess.run

    def fake_run(args, **kw):
        return real_run([sys.executable, str(tool)] + list(args[1:]), **kw)

    monkeypatch.setattr(W.subprocess, "run", fake_run)
    return str(tool)


def _write(dsf, doc) -> None:
    (dsf.parent / "o4_placement_provenance.json").write_text(
        json.dumps(doc), encoding="utf-8", newline="")
    B.invalidate_memo()


def test_two_dumps_differing_only_in_the_heights_row_share_one_key():
    a = "HEIGHTS 1.00000 -1.0  # max encodeable 65534.0\n" + DUMP4
    b = "HEIGHTS 1.00000 0.0  # max encodeable 65535.0\r\n" + DUMP4
    assert K.printed_sha(a) != K.printed_sha(b)
    assert K.dump_key(a) == K.dump_key(b) == K.dump_key(DUMP4)
    assert K.dump_key(DUMP4.replace("OBJECT_MSL 3", "OBJECT_MSL 2")) != K.dump_key(a)


def test_a_siblings_edits_survive_a_redump(tmp_path, monkeypatch):
    """RED ON BASE: TFFG's dump printed another HEIGHTS row than TNCM's,
    so TNCM's row (keyed on the printed text) read as stale."""
    pack, dsf = _pack(tmp_path, dsf_text=DUMP4, name="+18-064.dsf")
    tool = _redumping_dsftool(tmp_path, monkeypatch)
    patch = str(tmp_path / "patch")
    p1, f1 = _tncm(pack, dsf)
    PW.apply_plan(p1, f1, tool, patch_dir=patch, work_dir=str(tmp_path / "w1"))
    first = _record_doc(dsf)["dsfs"]["+18-064.dsf"]["airports"]["TNCM"]
    p2, f2 = _tffg(pack, dsf)
    second = PW.apply_plan(p2, f2, tool, patch_dir=patch,
                           work_dir=str(tmp_path / "w2"))
    assert second.dsf.composed_airports == ("TNCM",)
    assert _objs(pack) == ["b__b0.obj", "b__b1.obj", "d__b0.obj"]
    rows = _record_doc(dsf)["dsfs"]["+18-064.dsf"]["airports"]
    assert rows["TFFG"]["dump_sha256"] != first["dump_sha256"], \
        "the two dumps printed different HEIGHTS rows"
    assert rows["TFFG"][K.KEY_FIELD] == rows["TNCM"][K.KEY_FIELD] \
        == K.dump_key(DUMP4)


def test_an_old_keyed_record_is_migrated_not_dropped(tmp_path, monkeypatch):
    """A row from before the key (printed hash only, from a dump whose
    HEIGHTS row this dump does not repeat) against the SAME backup is
    re-applied and re-keyed."""
    pack, dsf = _pack(tmp_path, dsf_text=DUMP4, name="+18-064.dsf")
    tool = _redumping_dsftool(tmp_path, monkeypatch)
    patch = str(tmp_path / "patch")
    p1, f1 = _tncm(pack, dsf)
    PW.apply_plan(p1, f1, tool, patch_dir=patch, work_dir=str(tmp_path / "w1"))
    doc = _record_doc(dsf)
    entry = doc["dsfs"]["+18-064.dsf"]
    row = entry["airports"]["TNCM"]
    del row[K.KEY_FIELD]
    row["dump_sha256"] = entry["dump_sha256"] = "a" * 64
    _write(dsf, doc)
    p2, f2 = _tffg(pack, dsf)
    second = PW.apply_plan(p2, f2, tool, patch_dir=patch,
                           work_dir=str(tmp_path / "w2"))
    assert second.dsf.composed_airports == ("TNCM",)
    assert _objs(pack) == ["b__b0.obj", "b__b1.obj", "d__b0.obj"]
    tncm = _record_doc(dsf)["dsfs"]["+18-064.dsf"]["airports"]["TNCM"]
    assert tncm[K.KEY_FIELD] == K.dump_key(DUMP4)


def test_an_old_keyed_record_of_another_backup_is_dropped_with_a_note(
        tmp_path, monkeypatch):
    pack, dsf = _pack(tmp_path, dsf_text=DUMP4, name="+18-064.dsf")
    tool = _redumping_dsftool(tmp_path, monkeypatch)
    patch = str(tmp_path / "patch")
    p1, f1 = _tncm(pack, dsf)
    PW.apply_plan(p1, f1, tool, patch_dir=patch, work_dir=str(tmp_path / "w1"))
    doc = _record_doc(dsf)
    entry = doc["dsfs"]["+18-064.dsf"]
    del entry["airports"]["TNCM"][K.KEY_FIELD]
    entry["airports"]["TNCM"]["dump_sha256"] = "a" * 64
    _write(dsf, doc)
    p2, f2 = _tffg(pack, dsf)
    second = PW.apply_plan(p2, f2, tool, patch_dir=patch,
                           work_dir=str(tmp_path / "w2"))
    assert second.dsf.composed_airports == ()
    assert any(n.startswith("TNCM: its recorded edits") for n in second.dsf.notes)


# ── one owner per row (``row_owner``): the KSEA pack's KBFI/KPAE/KRNT ──
#
# Three airports, one DSF.  AA and ZZ both split row 1 and share one body
# file (``b__s``: the same object, the same baked offset); row 0 is AA's,
# 2 BB's, 3 ZZ's.  On base every later write that re-applied AA was
# refused: its record still split row 1 into ``b__a1``, gone as an orphan.

_ROWS = (("objects/a.obj", -63.1, 18.04, 10.0), ("objects/b.obj", -63.11, 18.041, 20.0),
         ("objects/c.obj", -63.15, 18.1, 30.0), ("objects/d.obj", -63.16, 18.11, 40.0))
OLD = {"AA": {1: ["s", "a1"], 0: ["a0"]}, "BB": {2: ["b0"]},
       "ZZ": {1: ["s", "z1"], 3: ["z0"]}}
NEW = {"AA": {0: ["a0n"]}, "BB": {2: ["b0n"]}, "ZZ": {1: ["z1n"], 3: ["z0n"]}}


class _Shared:
    """The pack, and one airport's write of it."""

    def __init__(self, tmp_path, monkeypatch, text=DUMP4):
        self.tmp, self.n = tmp_path, 0
        self.pack, self.dsf = _pack(tmp_path, dsf_text=text, name="+18-064.dsf")
        self.tool = _stand_in_dsftool(tmp_path, monkeypatch)

    def plan(self, icao, rows=None, **kw):
        splits = tuple(_split(i, *_ROWS[i], [f"objects/b__{n}.obj" for n in names])
                       for i, names in (rows or {}).items())
        kw.setdefault("conversions", ())
        return _plan(self.pack, self.dsf, icao=icao, splits=splits, **kw)

    def write(self, icao, rows=None, **kw):
        plan = self.plan(icao, rows, **kw)
        files = [_Cut(r) for r in (*plan.new_resources(), *plan.new_facades(),
                                   *plan.new_agps())]
        self.n += 1
        got = PW.apply_plan(plan, files, self.tool, patch_dir=str(self.tmp / "patch"),
                            work_dir=str(self.tmp / f"w{self.n}"))
        self.holds()
        return got

    def build(self, plans):
        return {k: self.write(k, plans[k]) for k in ("AA", "BB", "ZZ")}

    def rewrite(self, **kw):
        """A write with no airport (3D trees, optimise, drapes, an undo)."""
        got = W.write_pack(str(self.pack), self.plan(""), self.tool, **kw)
        self.holds()
        return got

    def entry(self):
        return B.dsf_entry(B.read_record(str(self.dsf)), self.dsf.name)

    def rows(self):
        """``{airport: the rows its recorded edits claim}``."""
        return {k: {r[1] for r in RO.claims(PM.PlacementPlan.from_dict(v["edits"]), {})}
                for k, v in self.entry()["airports"].items()}

    def drawn(self):
        return sorted(line.split()[1].split("__")[1][:-4] for line in
                      self.dsf.read_text(encoding="utf-8").splitlines()
                      if "_DEF " in line and "__" in line)

    def holds(self):
        """THE INVARIANT (module doc of ``row_owner``)."""
        for line in self.dsf.read_text(encoding="utf-8").splitlines():
            if "_DEF " in line and "__" in line:
                assert (self.pack / line.split()[1]).is_file(), line
        seen: set = set()
        for icao, row in self.entry()["airports"].items():
            plan = PM.PlacementPlan.from_dict(row["edits"])
            named = {*plan.new_resources(), *plan.new_facades(), *plan.new_agps()}
            assert named <= set(row["body_files"]), icao
            assert all((self.pack / n).is_file() for n in row["body_files"]), icao
            mine = RO.claims(plan, {})
            assert not mine & seen, f"{icao} claims a row another airport owns"
            seen |= mine


@pytest.fixture
def shared(tmp_path, monkeypatch):
    return _Shared(tmp_path, monkeypatch)


def _before_row_owner(world) -> None:
    """The record as 1.0.629 wrote it after ``OLD``: AA still edits row 1,
    naming ``b__a1``, whose file went as an orphan of ZZ's write."""
    doc = _record_doc(world.dsf)
    row = doc["dsfs"][world.dsf.name]["airports"]["AA"]
    row["edits"] = world.plan("AA", OLD["AA"]).edit_rows()
    row["body_files"] = ["objects/b__a0.obj", "objects/b__s.obj"]
    row.pop(RO.YIELDED, None)
    _write(world.dsf, doc)


def test_a_row_two_airports_split_has_one_owner_and_the_drop_is_said(shared):
    got = shared.build(OLD)
    assert shared.rows() == {"AA": {0}, "BB": {2}, "ZZ": {1, 3}}
    assert shared.drawn() == ["a0", "b0", "s", "z0", "z1"]
    assert _objs(shared.pack) == [f"b__{n}.obj" for n in shared.drawn()]
    said = [n for n in got["ZZ"].dsf.notes if n.startswith("WARNING -- AA: 1 ")]
    assert len(said) == 1 and "another airport writes now (row 1)" in said[0]
    assert RO.released(shared.entry(), "AA") == 0, "ZZ draws the row"


def test_the_same_build_twice_and_one_earlier_airport_alone(shared):
    shared.build(OLD)
    text, objs = shared.dsf.read_text(encoding="utf-8"), _objs(shared.pack)
    shared.build(OLD)
    assert shared.dsf.read_text(encoding="utf-8") == text
    assert _objs(shared.pack) == objs
    shared.write("BB", OLD["BB"])
    assert shared.rows() == {"AA": {0}, "BB": {2}, "ZZ": {1, 3}}
    shared.write("AA", OLD["AA"])            # AA alone takes the row it splits
    assert shared.rows() == {"AA": {0, 1}, "BB": {2}, "ZZ": {3}}
    assert shared.drawn() == ["a0", "a1", "b0", "s", "z0"]


@pytest.mark.parametrize("first", [OLD, NEW], ids=["old record", "clean pack"])
def test_new_plans_over_any_record_twice(shared, first):
    shared.build(first)
    if first is OLD:
        _before_row_owner(shared)
    for _ in range(2):
        shared.build(NEW)
        assert shared.drawn() == ["a0n", "b0n", "z0n", "z1n"]
        assert _objs(shared.pack) == [f"b__{n}.obj" for n in shared.drawn()]


def test_a_rewrite_with_no_airport_mends_a_record_naming_absent_files(shared):
    """RED ON BASE: the 3D trees, optimise, drapes and undo writes were
    refused.  The row stays with its last writer, as the live DSF draws it."""
    shared.build(OLD)
    doc = _record_doc(shared.dsf)
    for k, t in (("AA", "20261201T000000Z"), ("ZZ", "20261202T000000Z")):
        doc["dsfs"][shared.dsf.name]["airports"][k]["time"] = t
    _write(shared.dsf, doc)
    _before_row_owner(shared)
    text = shared.dsf.read_text(encoding="utf-8")
    for kw in ({}, {"forests": {}}, {"optimise": {}}, {"drapes": ()}):
        got = shared.rewrite(**kw)
        assert sorted(got.composed_airports) == ["AA", "BB", "ZZ"]
        assert shared.rows() == {"AA": {0}, "BB": {2}, "ZZ": {1, 3}}
    assert shared.drawn() == ["a0", "b0", "s", "z0", "z1"]
    assert sorted(text.splitlines())[-4:] == sorted(
        shared.dsf.read_text(encoding="utf-8").splitlines())[-4:]


def test_an_edit_whose_file_is_gone_waits_for_its_airport(shared):
    """Nobody else claims the row: it is drawn as authored, said, and named
    as released until AA is written again."""
    shared.build(NEW)
    doc = _record_doc(shared.dsf)
    row = doc["dsfs"][shared.dsf.name]["airports"]["AA"]
    row["edits"], row["body_files"] = shared.plan("AA", {0: ["lost"]}).edit_rows(), []
    _write(shared.dsf, doc)
    got = shared.rewrite()
    assert any("naming a file the pack does not hold" in n and "(row 0)" in n
               for n in got.notes)
    assert "OBJECT_DEF objects/a.obj\n" in shared.dsf.read_text(encoding="utf-8")
    assert RO.released(shared.entry(), "AA") == 1
    shared.write("AA", NEW["AA"])
    assert RO.released(shared.entry(), "AA") == 0
    assert shared.drawn() == ["a0n", "b0n", "z0n", "z1n"]


def test_the_owner_written_without_the_row_releases_it(shared):
    shared.build(OLD)
    shared.write("ZZ", {3: ["z0"]})
    assert RO.released(shared.entry(), "AA") == 1
    assert "OBJECT_DEF objects/b.obj\n" in shared.dsf.read_text(encoding="utf-8")
    shared.write("AA", OLD["AA"])
    assert RO.released(shared.entry(), "AA") == 0 and shared.rows()["AA"] == {0, 1}


_ART = DUMP4.replace("OBJECT_MSL 0 ", (
    "POLYGON_DEF objects/f.fac\nOBJECT_MSL 0 "), 1).replace(
    "OBJECT_DEF objects/d.obj", "OBJECT_DEF objects/g.agp").replace(
    "OBJECT_MSL 3 -63.16 18.11 8.0 40.0", "OBJECT 3 -63.16 18.11 40.0") + (
    "BEGIN_POLYGON 0 10 2\nBEGIN_WINDING\nPOLYGON_POINT -63.1 18.04\n"
    "END_WINDING\nEND_POLYGON\n")


def _art(tag):
    return {"facade_seats": (PM.FacadeSeat(0, "objects/f.fac", f"objects/f__{tag}.fac",
                                           -1.0, -63.1, 18.04, 5.0, 4.0),),
            "agp_seats": (PM.AgpSeat(3, "objects/g.agp", f"objects/g__{tag}.agp", 1.0,
                                     0, -63.16, 18.11, 7.0, 8.0),)}


def test_lowered_facades_and_lifted_agps_have_one_owner_too(tmp_path, monkeypatch):
    w = _Shared(tmp_path, monkeypatch, _ART)
    w.write("AA", {0: ["a0"]}, **_art("aa"))
    w.write("ZZ", {}, **_art("zz"))
    assert _objs(w.pack) == ["b__a0.obj", "f__zz.fac", "g__zz.agp"]
    assert w.rows() == {"AA": {0}, "ZZ": {0, 3}}, "ZZ: polygon 0 and row 3"
    (w.pack / "objects" / "g__zz.agp").unlink()   # ... and a file that is gone
    doc = _record_doc(w.dsf)
    row = doc["dsfs"][w.dsf.name]["airports"]["ZZ"]
    row["body_files"] = ["objects/f__zz.fac"]
    _write(w.dsf, doc)
    w.write("AA", {0: ["a0"]})
    assert _objs(w.pack) == ["b__a0.obj", "f__zz.fac"]
    assert w.rows()["ZZ"] == {0}


def test_a_split_owns_the_duplicates_of_its_row(tmp_path, monkeypatch):
    """§15 (4): a split deletes the duplicate rows of its placement; a
    sibling's edit of one failed the whole write."""
    w = _Shared(tmp_path, monkeypatch, DUMP4 + "OBJECT_MSL 1 -63.11 18.041 6.0 20.0\n")
    w.write("AA", {0: ["a0"]}, conversions=(
        PM.Conversion(4, "objects/b.obj", -63.11, 18.041, 20.0, "OBJECT_MSL", 6.0),))
    w.write("ZZ", {1: ["z1"]})
    assert w.rows() == {"AA": {0}, "ZZ": {1}}
    assert RO.released(w.entry(), "AA") == 0


def test_guest_rows_of_one_home_placement_have_one_owner(tmp_path, monkeypatch):
    """#1884: two airports of one home tile route the same placement here;
    a guest body with no file makes the whole guest row stale (its home DSF
    goes back: the placement is drawn by neither tile otherwise)."""
    w = _Shared(tmp_path, monkeypatch)
    guest = (_split(7, *_ROWS[1], ["objects/b__g.obj"]),)
    w.write("AA@+18-065", guests=guest)
    w.write("ZZ@+18-065", guests=guest)
    assert w.dsf.read_text(encoding="utf-8").count("OBJECT_DEF objects/b__g.obj\n") == 1
    assert PM.PlacementPlan.from_dict(
        w.entry()["airports"]["AA@+18-065"]["edits"]).guests == ()
    w.write("ZZ@+18-066", guests=guest)                 # another home tile's row 7
    (w.pack / "objects" / "b__g.obj").unlink()
    stale: list = []
    plans, keep = W._sibling_plans(w.entry(), w.plan("CC"),
                                   DUMP4, B.sha256_file_or_none(f"{w.dsf}.anchor_bak"),
                                   stale=stale)
    assert sorted(stale) == ["ZZ@+18-065", "ZZ@+18-066"] and list(keep) == ["AA@+18-065"]


def test_a_re_applied_body_keeps_the_seat_on_its_row(shared):
    """The compact edit set dropped ``Body.row_agl`` (stage 5, V5): every
    later write of the DSF put the sibling's bodies on the ground."""
    plan = shared.plan("AA", {0: ["a0"]})
    body = dataclasses.replace(plan.splits[0].bodies[0], row_agl=1.25)
    plan = dataclasses.replace(plan, splits=(
        dataclasses.replace(plan.splits[0], bodies=(body,)),))
    PW.apply_plan(plan, [_Cut("objects/b__a0.obj")], shared.tool,
                  patch_dir=str(shared.tmp / "patch"), work_dir=str(shared.tmp / "wa"))
    row = [line.split(" ", 2)[2] for line in shared.dsf.read_text(encoding="utf-8")
           .splitlines() if line.startswith("OBJECT_AGL")]
    assert len(row) == 1 and " 1.2500 " in row[0]
    shared.write("BB", NEW["BB"])
    assert [line.split(" ", 2)[2] for line in shared.dsf.read_text(encoding="utf-8")
            .splitlines() if line.startswith("OBJECT_AGL")] == row
