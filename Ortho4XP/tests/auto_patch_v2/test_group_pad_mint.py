"""Twins for the G3b group pad mint (``classify/group_pad_mint``; spec
beta12-seating-core §4.2 G3b, RULINGS 2026-12-08o/p/q): a seated group no
pad holds gets its root footprint; never on the airside's frontage, never
on another pad, never under the one minimum floor area, never an excepted
class or a sloped base.  Headless: a synthetic airport namespace."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.classify import group_pad_mint as GM  # noqa: E402
from auto_patch_v2.law import Law  # noqa: E402
from auto_patch_v2.model import group_record as M  # noqa: E402

#: 1 m in degrees of latitude / longitude at the synthetic frame (identity)
_D = 1.0


def _rec(gid, x0, y0, w, h, cls="building", sloped=False):
    ring = ((y0, x0), (y0, x0 + w), (y0 + h, x0 + w), (y0 + h, x0), (y0, x0))
    root = M.Level("root", 0.0, w * h, 1, (ring,), 0.0, 0.0, 0.0, "none", True, "root:own",
                   None, (y0, x0))
    return M.GroupRecord(gid, cls, (gid,), (f"dsf:obj{gid}",), (), levels=(root,),
                         sloped_base=sloped, at=(y0, x0))


def _airport(recs):
    frame = SimpleNamespace(entry=lambda: (lambda lon, lat: (lon, lat)))
    return SimpleNamespace(group_records=tuple(recs), frame=frame)


def test_a_group_with_no_pad_gets_its_root_footprint():
    got = GM.group_pad_pieces(_airport([_rec(1, 0, 0, 20, 20)]), Law.load(), [], None)
    assert [g for g, _p in got] == [1] and abs(got[0][1].area - 400.0) < 1e-6
    assert GM.GROUP_PADS["minted"] == 1


def test_the_mint_keeps_off_the_airside_other_pads_and_small_and_excepted():
    recs = [_rec(1, 0, 0, 20, 20),            # 1 m off the apron: fronting
            _rec(2, 100, 0, 20, 20),          # under an existing pad: has one
            _rec(3, 200, 0, 5, 5),            # 25 m2: under the minimum
            _rec(4, 300, 0, 20, 20, cls="soft"),
            _rec(5, 400, 0, 20, 20, sloped=True),
            _rec(6, 500, 0, 20, 20)]          # minted
    apron = box(-10, -10, -1, 30)
    got = GM.group_pad_pieces(_airport(recs), Law.load(), [box(95, -5, 125, 25)], apron)
    assert [g for g, _p in got] == [6]
    n = GM.GROUP_PADS
    assert (n["fronting"], n["has_pad"], n["sloped"], n["minted"]) == (1, 1, 1, 1)
    assert n["groups"] == 5                   # the soft group is excepted


def test_the_seat_reads_a_g3b_pad_at_its_root_y():
    """A pad the G3b mint named for a group (its refs carried in
    ``PAD_REFUSED``) is that group's at the ROOT's own y
    (``constraints/group_pads._rooted``): never the tread a storey above
    walls coming down a slope (CYYZ g12013); a pad it did not name is not
    claimed (CYYZ building24, an apron-fronting pad, stays unowned)."""
    from auto_patch_v2.classify.evidence import PAD_REFUSED
    from auto_patch_v2.constraints import group_pads as GP
    low = _rec(7, 0, 0, 20, 20)
    low = M.GroupRecord(7, "building", (7,), ("dsf:obj7",), (),
                        levels=(M.Level("root", -6.36, 400.0, 1, low.levels[0].rings, 0.0,
                                        0.0, 0.0, "none", True, "root:thin", None, (0, 0)),),
                        at=(0, 0))
    keep = dict(PAD_REFUSED)
    try:
        PAD_REFUSED["group_pads"] = {"refs": {"building9": 7}}
        got = GP._rooted(_airport([low, _rec(8, 100, 0, 20, 20)]), frozenset())
    finally:
        PAD_REFUSED.clear()
        PAD_REFUSED.update(keep)
    assert got == {"building9": (7, -6.36)}


def test_the_mint_leaves_a_tunnel_mouths_ground_out():
    """The one shade path every pad reader takes (``pad_shade_extra``): a
    root under a tunnel mouth's walls (CYYZ g13961/g13962, roots 8 m down in
    the trench) mints nothing and is listed ``shaded``; one only clipped by
    it keeps the rest."""
    a = _airport([_rec(1, 0, 0, 20, 20), _rec(2, 100, 0, 20, 20)])
    a.entrance_shade = box(-5, -5, 25, 25).union(box(100, 0, 105, 20))
    got = GM.group_pad_pieces(a, Law.load(), [], None)
    assert [g for g, _p in got] == [2] and abs(got[0][1].area - 300.0) < 1e-6
    assert GM.GROUP_PADS["shaded"] == 1


def test_a_group_of_a_refused_cluster_gets_no_pad():
    """A group most of whose parts are in a cluster the cluster mint refused
    by an admission gate (CYYZ's underground taxiway bridges: no building
    evidence) mints none and is listed ``refused`` (12-08x: their deck
    seats them)."""
    got = GM.group_pad_pieces(_airport([_rec(1, 0, 0, 20, 20), _rec(2, 100, 0, 20, 20)]),
                              Law.load(), [], None, refused=frozenset({1}))
    assert [g for g, _p in got] == [2] and GM.GROUP_PADS["refused"] == 1


def test_one_root_piece_fronting_leaves_the_whole_group_unpadded():
    """The group's pad is all of its root or none (KATL g111208: one of two
    root pieces fronted the apron, the other was padded and the building's
    far side buried 0.88 m in the sloped lot)."""
    two = _rec(1, 0, 0, 20, 20)
    ring2 = ((0, 40), (0, 60), (20, 60), (20, 40), (0, 40))
    two = M.GroupRecord(1, "building", (1,), ("dsf:obj1",), (),
                        levels=(M.Level("root", 0.0, 800.0, 2, two.levels[0].rings + (ring2,),
                                        0.0, 0.0, 0.0, "none", True, "root:own", None, (0, 0)),),
                        at=(0, 0))
    got = GM.group_pad_pieces(_airport([two]), Law.load(), [], box(61, 0, 70, 20))
    assert got == [] and GM.GROUP_PADS["fronting"] == 1
