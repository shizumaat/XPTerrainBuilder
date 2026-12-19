"""A PACK WRITE IS ALL OR NOTHING, AND A TORN PACK MENDS ITSELF.

Owner 2026-11-04 (app 1.0.465): "PAKT built and the terrain looks right
but I don't see any objects".  The pack's DSF named 156 split bodies the
pack no longer held — a write had removed the previous bodies, written
new ones and then failed to encode, so X-Plane loaded none of its
objects; the build "continued".  Pinned here:

* the encode refusal itself: an ``OBJECT_MSL`` seat below the dump's
  ``HEIGHTS`` base (a ferry ramp at -0.08 m) — the base is lowered to
  cover it (``dsf_heights.cover_row_elevations``);
* ``placement_write.apply_plan`` failing after its restore and body
  writes leaves the pack byte-identical (``pack_journal.transaction``);
* a pack whose live DSF names missing bodies is put back on its
  ``.anchor_bak`` original and the stale record row dropped
  (``torn_pack.repair``) — also when the DSF already IS the original
  beside a stale record;
* the round-trip verifier pairs a dense cluster of one object by a
  maximum matching (KLGB: 9,012 grass rows failed an untouched round
  trip, "heading drift 106.6 deg");
* an airport losing its patch, and two DSFs of one pack sharing a body
  file, leave no DSF naming a file that is gone (``row_owner``,
  ``body_files.other_dsf_files``).
"""
from __future__ import annotations

import os

import pytest
from auto_patch_v2.airport import backup_state as B
from auto_patch_v2.airport import dsf_heights as DH
from auto_patch_v2.airport import dsf_write as DW
from auto_patch_v2.airport import placement_write as PW
from auto_patch_v2.airport import torn_pack as TP
from auto_patch_v2.airport import unpatched_pack as UP
from auto_patch_v2.model import placement as PM
from test_backup_state import DUMP4, _Cut, _plan, _split, _tncm  # noqa: E402
from test_pack_journal import _bytes  # noqa: E402
from test_unpatched_pack import _clean_memo, seated  # noqa: E402,F401


@pytest.fixture
def world(seated):  # noqa: F811
    """``test_unpatched_pack``'s seated pack (TNCM + TFFG, one DSF)."""
    return seated

# ── the encode refusal ──────────────────────────────────────────────────

_TEXT = ("HEIGHTS 0.03125 0.0  # max encodeable 2047.96875\n"
         "PROPERTY sim/overlay 1\n"
         "OBJECT_MSL 0 -131.71 55.35 {z} 0.000000\n"
         "OBJECT 1 -131.70 55.36 10.0\n")


def test_a_seat_under_the_heights_base_lowers_the_base():
    out = DH.cover_row_elevations(_TEXT.format(z="-0.0790"))
    assert out.splitlines()[0] == ("HEIGHTS 0.03125 -1.0  # max encodeable "
                                   "2046.96875")
    assert out.splitlines()[1:] == _TEXT.format(z="-0.0790").splitlines()[1:]


def test_seats_at_or_over_the_base_leave_the_text_byte_identical():
    for z in ("0.0000", "12.5000"):
        text = _TEXT.format(z=z)
        assert DH.cover_row_elevations(text) is text


# ── the round-trip matcher ──────────────────────────────────────────────

def test_a_cluster_greedy_nearest_first_could_not_pair_is_paired():
    # a1 is nearest to b1, the ONLY counterpart a2 has inside tolerance:
    # nearest-first gave b1 to a1 and left a2 with nothing
    a = [(0.5, 0.0, 10.0), (0.0, 0.0, 10.0)]
    b = [(0.6, 0.0, 10.0), (1.4, 0.0, 10.0)]
    unmatched, pairs = DW._match(a, b, 1.0, True, tol_heading=1.0)
    assert unmatched == 0
    assert sorted(pairs) == [((0.0, 0.0, 10.0), (0.6, 0.0, 10.0)),
                             ((0.5, 0.0, 10.0), (1.4, 0.0, 10.0))]


def test_a_row_with_no_counterpart_is_still_unmatched():
    a = [(0.0, 0.0, 10.0), (5.0, 0.0, 10.0)]
    b = [(0.1, 0.0, 10.0), (9.0, 0.0, 10.0)]
    unmatched, pairs = DW._match(a, b, 1.0, True, tol_heading=1.0)
    assert unmatched == 1 and pairs == [((0.0, 0.0, 10.0), (0.1, 0.0, 10.0))]


# ── all or nothing ──────────────────────────────────────────────────────

def test_a_failed_encode_leaves_the_seated_pack_byte_identical(
        world, monkeypatch):
    world.write(_tncm, "w1")
    before = _bytes(world.pack)

    def refused(*_a, **_k):
        raise DW.DsfToolError("ERROR: could not place object 1, 2, 0.0")

    monkeypatch.setattr(DW, "encode", refused)
    # a new cut: the restore removes b__b0/b__b1, the write mints b__c0
    plan = _plan(world.pack, world.dsf, icao="TNCM",
                 conversions=(PM.Conversion(0, "objects/a.obj", -63.1, 18.04,
                                            10.0, "OBJECT_MSL", 5.0),),
                 splits=(_split(1, "objects/b.obj", -63.11, 18.041, 20.0,
                                ["objects/b__c0.obj"]),))
    files = [_Cut("objects/b__c0.obj")]
    with pytest.raises(DW.DsfToolError):
        PW.apply_plan(plan, files, world.tool, patch_dir=world.patch,
                      work_dir=str(world.tmp / "w2"))
    assert _bytes(world.pack) == before


# ── the torn pack ───────────────────────────────────────────────────────

def _tear(world) -> str:
    """Remove one body the live DSF names — the PAKT state."""
    gone = world.pack / "objects" / "b__b0.obj"
    gone.unlink()
    return "objects/b__b0.obj"


def test_a_torn_pack_is_put_back_on_its_original(world):
    world.write(_tncm, "w1")
    missing = _tear(world)
    assert B.classify_dsf(str(world.dsf)).state is B.State.OURS

    got = TP.repair(str(world.pack), str(world.dsf))

    assert got is not None and got.restored_original
    assert got.missing == (missing,) and got.airports == ("TNCM",)
    assert world.dsf.read_text(encoding="utf-8") == DUMP4
    assert not (world.pack / "objects" / "b__b1.obj").exists()
    assert TP.missing_bodies(str(world.pack), str(world.dsf)) == {}
    assert TP.repair(str(world.pack), str(world.dsf)) is None


def test_the_next_write_of_a_torn_pack_seats_it_again(world):
    world.write(_tncm, "w1")
    seated_once = _bytes(world.pack)
    _tear(world)

    world.write(_tncm, "w2")

    after = _bytes(world.pack)
    assert sorted(n for n in after if "__b" in n) == [
        "objects/b__b0.obj", "objects/b__b1.obj"]
    assert after[os.path.relpath(str(world.dsf), str(world.pack)).replace(
        os.sep, "/")] == seated_once[os.path.relpath(
            str(world.dsf), str(world.pack)).replace(os.sep, "/")]


def test_an_original_dsf_beside_a_stale_record_only_loses_the_row(world):
    world.write(_tncm, "w1")
    _tear(world)
    backup = str(world.dsf) + B.BACKUP_SUFFIX
    with open(backup, "rb") as fh:
        world.dsf.write_bytes(fh.read())        # restored by hand
    B.invalidate_memo()

    got = TP.repair(str(world.pack), str(world.dsf))

    assert got is not None and not got.restored_original
    assert world.dsf.read_text(encoding="utf-8") == DUMP4
    assert TP.missing_bodies(str(world.pack), str(world.dsf)) == {}


def test_a_whole_pack_is_left_alone(world):
    world.write(_tncm, "w1")
    before = _bytes(world.pack)
    assert TP.repair(str(world.pack), str(world.dsf)) is None
    assert _bytes(world.pack) == before


def _tncm_recut(pack, dsf):
    """TNCM again, its split cut differently: one body kept by name, one new."""
    plan = _plan(pack, dsf, icao="TNCM",
                 conversions=(PM.Conversion(0, "objects/a.obj", -63.1, 18.04,
                                            10.0, "OBJECT_MSL", 5.0),),
                 splits=(_split(1, "objects/b.obj", -63.11, 18.041, 20.0,
                                ["objects/b__b0.obj", "objects/b__c1.obj"]),))
    return plan, [_Cut("objects/b__b0.obj"), _Cut("objects/b__c1.obj")]


def test_a_rewrite_with_a_new_cut_writes_its_bodies(world):
    # 1.0.468: the restore removed the previous bodies and the write laid
    # the new ones; write_pack's own torn check then read the PREVIOUS
    # record (b__b1 now gone) as a torn pack and removed the new bodies
    # that share its names -> "REFUSING to write a DSF naming N body
    # file(s) that do not exist in the pack" at nearly every airport
    world.write(_tncm, "w1")

    world.write(_tncm_recut, "w2")

    after = _bytes(world.pack)
    assert sorted(n for n in after if "__" in n) == [
        "objects/b__b0.obj", "objects/b__c1.obj"]
    assert TP.missing_bodies(str(world.pack), str(world.dsf)) == {}
    text = world.dsf.read_text(encoding="utf-8")
    assert "objects/b__c1.obj" in text and "objects/b__b1.obj" not in text


# ── one owner per row: the restore, and two DSFs sharing a body ─────────

def _tffg_takes_row_1(pack, dsf):
    """TFFG splits TNCM's row 1 as well, into TNCM's own first body."""
    plan = _plan(pack, dsf, icao="TFFG", conversions=(), splits=(
        _split(1, "objects/b.obj", -63.11, 18.041, 20.0,
               ["objects/b__b0.obj", "objects/b__t1.obj"]),))
    return plan, [_Cut("objects/b__b0.obj"), _Cut("objects/b__t1.obj")]


def _absent(world, dsf=None) -> list:
    text = (dsf or world.dsf).read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line.startswith("OBJECT_DEF")
            and "__" in line and not (world.pack / line.split()[1]).is_file()]


@pytest.mark.parametrize("leaves, kept", [("TNCM", "TFFG"), ("TFFG", "TNCM")])
def test_an_airport_losing_its_patch_leaves_no_absent_file(world, leaves, kept):
    # on base TNCM's restore removed b__b0, which TFFG's rows still name
    world.write(_tncm, "w1")
    world.write(_tffg_takes_row_1, "w2")

    out = UP.restore_airport(str(world.pack), str(world.dsf), leaves, world.tool)

    assert out.state == UP.RECOMPOSED and out.kept == (kept,)
    assert _absent(world) == []
    assert TP.missing_bodies(str(world.pack), str(world.dsf)) == {}
    text = world.dsf.read_text(encoding="utf-8")
    assert ("objects/b__t1.obj" in text) is (kept == "TFFG")


def test_two_dsfs_of_one_pack_sharing_a_body_file(world):
    """A body is named for its object and baked offset, so two tiles' DSFs
    can name one file: neither write, restore, repair nor rollback of one
    may remove what the other names."""
    far = world.dsf.parent / "+18-065.dsf"
    far.write_text(DUMP4, encoding="utf-8", newline="")

    def far_tncm(pack, _dsf):
        return _tncm(pack, far)

    def none_left(pack, dsf):
        return _plan(pack, dsf, icao="TNCM", splits=()), []

    world.write(_tncm, "w1")
    world.write(far_tncm, "w2")
    world.write(none_left, "w3")                  # this tile cuts nothing now
    assert _absent(world, far) == []
    assert TP.missing_bodies(str(world.pack), str(far)) == {}

    world.write(_tncm, "w4")
    UP.restore_airport(str(world.pack), str(world.dsf), "TNCM", world.tool)
    assert _absent(world, far) == []

    world.write(_tncm_recut, "w5")                # b__b0 shared, b__c1 its own
    (world.pack / "objects" / "b__c1.obj").unlink()
    assert TP.repair(str(world.pack), str(world.dsf)) is not None
    assert _absent(world, far) == []

    UP.restore_airport(str(world.pack), str(far), "TNCM", world.tool)
    assert not [n for n in _bytes(world.pack) if "__" in n], "nobody names them"


def test_a_failed_write_keeps_the_body_another_dsf_names(world, monkeypatch):
    far = world.dsf.parent / "+18-065.dsf"
    far.write_text(DUMP4, encoding="utf-8", newline="")
    world.write(lambda pack, _dsf: _tncm(pack, far), "w1")
    before = _bytes(world.pack)

    def refused(*_a, **_k):
        raise DW.DsfToolError("ERROR: no")

    monkeypatch.setattr(DW, "encode", refused)
    with pytest.raises(DW.DsfToolError):
        world.write(_tncm, "w2")
    after = _bytes(world.pack)
    assert {n: b for n, b in after.items() if "__" in n} == \
        {n: b for n, b in before.items() if "__" in n}
