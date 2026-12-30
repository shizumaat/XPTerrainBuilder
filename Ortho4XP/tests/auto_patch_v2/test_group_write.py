"""Twins for G4, THE GROUP WRITER (spec beta12-seating-core-20261207 §5;
RULINGS 2026-12-07b/e; owner 2026-12-07T20:08Z "if they already have their
one anchor, then we just realign the anchor with the building and set the
MSL level"; architecture review 2026-12-08 I2/I3/I7, owner RULINGS
2026-12-08c): a row inside one seated body keeps its file; X-Plane's own
placement within the bar of ``z0 + Member.offset_m`` leaves it on the
ground, else it is written OBJECT_MSL there; a row spanning bodies whose
heights differ by more than the bar is cut once per partition; a
soft-only row is kept whole where it lands on its pieces' own ground, else
they leave on it (RULINGS 2026-12-10e).  Headless: synthetic plans,
one hand-built OBJ8."""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.airport import group_integrity as GI  # noqa: E402
from auto_patch_v2.airport import group_write as G  # noqa: E402
from auto_patch_v2.airport import object_defs as OD  # noqa: E402
from auto_patch_v2.model import group_record as M  # noqa: E402
from auto_patch_v2.model.placement import PlacementPlan, Provenance  # noqa: E402
from auto_patch_v2.model.rebake import Member, Part, RebakePlan, Unit  # noqa: E402
from test_v2objsplit import _box, _write_obj  # noqa: E402

_LL = (43.5, 16.3)


def _part(pid, comp=0, *, area=10.0, line=False, feet=(), dlat=0.0):
    la, lo = _LL[0] + dlat, _LL[1]
    return Part(pid, comp, la, lo, 0.0, area, (la, lo, la + 1e-4, lo + 1e-4),
                feet=feet, line=line)


def _member(row, parts, *, zero_y=0.0, path="/nonexistent/a.obj", res="a.obj"):
    return Member(f"dsf:obj{row}", res, path, path, 0.0, tuple(parts), zero_y=zero_y)


def _rec(gid, pids, cls="building", z0=100.0, off=(), source="ground"):
    """``off``: ``(row, offset_m)`` of the record's members (default: each
    row ``dsf:obj<k>`` of ``pids`` at 0)."""
    mem = tuple(M.Member(f"dsf:obj{r}", (), "rigid", "exact", o) for r, o in off)
    return M.GroupRecord(gid, cls, tuple(pids), (), mem,
                         seat=None if z0 is None else {"z0": z0, "source": source})


def _plan(units, recs):
    return RebakePlan(icao="ZZZZ", pack_name="p", pack_root="/p", units=tuple(units),
                      skipped=(), counts={}, groups=tuple(r.to_dict() for r in recs))


def _dump(n, res="a.obj"):
    return SimpleNamespace(placements=[SimpleNamespace(def_path=res, lon=_LL[1], lat=_LL[0],
                                                       heading_deg=0.0) for _ in range(n)])


def _flat(z):
    return lambda la, lo: z


def test_unit_anchor_z_round_trips():
    u = Unit("unit:0", _LL, 8.5, (), anchor_z=302.197)
    plan = _plan([u], [])
    back = RebakePlan.from_json(plan.to_json())
    assert back.units[0].anchor_z == 302.197
    bare = _plan([Unit("unit:0", _LL, 8.5, ())], [])
    assert "anchor_z" not in json.dumps(json.loads(bare.to_json())["units"][0])
    assert RebakePlan.from_json(bare.to_json()).units[0].anchor_z is None


def test_a_row_stands_at_its_bodys_zero_plus_its_record_offset():
    """I2: the row's file origin wants ``z0 + Member.offset_m`` (the
    record's ONE frame); written OBJECT_MSL there when X-Plane would stand
    it off by more than the bar."""
    ref = Unit("unit:0", _LL, 8.5, (_member(0, [_part(1, area=90.0), _part(2, 1)]),),
               anchor_z=302.2)
    low = Unit("unit:1", _LL, 0.0, (_member(1, [_part(3)], zero_y=0.5),), anchor_z=304.2)
    off = round(304.2 - 310.7 - 0.5, 4)
    plan = _plan([ref, low], [_rec(7, (1, 2, 3), z0=310.69, off=((0, 0.0), (1, off)))])
    gw = G.write_groups(plan, _dump(2), _flat(300.0), tol_m=0.25, reach_m=50.0)
    assert not gw.splits and not gw.files and gw.taken == {0, 1}
    seats = {s.index: s for s in gw.msl}
    assert seats[0].elevation == 310.69 and seats[0].why == G.MSL_WHY
    assert seats[0].resource == "a.obj"                  # the authored file, unchanged
    assert seats[1].elevation == round(310.69 + off, 4)
    assert gw.counts["g4_rows_msl"] == 2 and gw.counts["g4_rigid"] == 2
    assert G.rest_of(plan, gw).units == ()


def test_a_row_x_plane_already_stands_right_is_left_on_the_ground():
    """I7: landing (surface + AGL lift) within the bar of wanted -- not
    rewritten; a body on the airside (``isolated``) never; an OBJECT_MSL row
    always."""
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1)]), _member(1, [_part(2)]),
                                             _member(2, [_part(3)])))],
                 [_rec(1, (1,), z0=100.3, off=((0, 0.0),)),
                  _rec(2, (2,), cls="isolated", z0=97.0, off=((1, 0.0),), source="isolated"),
                  _rec(3, (3,), z0=100.0, off=((2, 0.0),))])
    dump = _dump(3)
    dump.placements[2].kind = "OBJECT_MSL"
    gw = G.write_groups(plan, dump, _flat(100.0), tol_m=0.25, reach_m=50.0)
    assert sorted((k.index, k.reason) for k in gw.kept) == [(0, "g4_on_ground"),
                                                            (1, "g4_on_ground")]
    assert [(i, land, want) for i, land, want in gw.landed] == [(0, 100.0, 100.3),
                                                               (1, 100.0, 97.0)]
    assert [s.index for s in gw.msl] == [2] and gw.taken == {2}
    # past the bar the row is written
    gw = G.write_groups(plan, _dump(3), _flat(99.0), tol_m=0.25, reach_m=50.0)
    assert sorted(s.index for s in gw.msl) == [0, 2]


def test_a_row_inside_a_group_is_never_left_on_its_own_ground():
    """RULINGS 2026-12-13f: every row inside a group's outline moves with
    the group (a car on a garage deck), so it is written at ``z0 + offset``
    even where X-Plane's own placement stands it within the bar; a lone
    object (its group's only row) sits on the ground (13f (2))."""
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1, area=90.0)]),
                                             _member(1, [_part(2)])))],
                 [_rec(1, (1, 2), z0=100.3, off=((0, 0.0), (1, 0.0)))])
    gw = G.write_groups(plan, _dump(2), _flat(100.0), tol_m=0.25, reach_m=50.0)
    assert not gw.kept and sorted((s.index, s.elevation) for s in gw.msl) == [(0, 100.3),
                                                                             (1, 100.3)]
    assert gw.counts["g4_rows_in_group"] == 2


def test_soft_only_row_is_one_row_seat_never_cut():
    """LDSP's approach-light row: one anchor, kept whole as authored."""
    parts = [_part(i, i) for i in range(1, 6)]
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, parts),))],
                 [_rec(9, (1, 2, 3, 4, 5), cls="soft", z0=None)])
    gw = G.write_groups(plan, _dump(1), _flat(20.0), tol_m=0.25, reach_m=50.0)
    assert not gw.splits and not gw.msl and not gw.taken
    assert [(k.index, k.reason) for k in gw.kept] == [(0, "g4_row_seat")]
    assert gw.counts["g4_authored"] == 1 and G.rest_of(plan, gw).units == ()


def _slope(la, lo):
    """30 m of fall over 1.5 km north of the anchor (2 %)."""
    return 100.0 - (la - _LL[0]) * 111_195.0 * 0.02


def test_soft_row_anchored_far_off_its_plates_goes_to_their_own_ground():
    """RULINGS 2026-12-10e (HECA's ground plates anchored ~1.5 km off and
    6-37 m over their ground): a soft row X-Plane would stand off its
    pieces' own ground by more than the bar is not kept whole -- pieces
    that agree are one OBJECT_MSL seat, the authored file unchanged."""
    far = 0.0135                                     # ~1.5 km north
    parts = [_part(1, 0, dlat=far), _part(2, 1, dlat=far + 1e-4)]
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, parts),))],
                 [_rec(8, (1,), cls="soft", z0=None), _rec(9, (2,), cls="soft", z0=None)])
    gw = G.write_groups(plan, _dump(1), _slope, tol_m=0.3, reach_m=100.0, storey_m=3.0,
                        touch_m=0.1, write=False)
    assert not gw.kept and not gw.splits and gw.taken == {0}
    (seat,) = gw.msl
    assert abs(seat.elevation - _slope(_LL[0] + far, _LL[1])) < 0.3
    assert seat.elevation < 100.0 - 29.0 and seat.resource == "a.obj"
    assert gw.counts["g4_authored_off_ground"] == 1
    # one plate at the anchor, one 1.5 km off: two own grounds, cut
    parts = [_part(1, 0), _part(2, 1, dlat=far)]
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, parts),))],
                 [_rec(8, (1,), cls="soft", z0=None), _rec(9, (2,), cls="soft", z0=None)])
    gw = G.write_groups(plan, _dump(1), _slope, tol_m=0.3, reach_m=100.0, storey_m=3.0,
                        touch_m=0.1, write=False)
    (s,) = gw.splits
    assert sorted(round(b.msl_z) for b in s.bodies) == [70, 100]
    assert {G.reason_of(b.anchor_reason) for b in s.bodies} == {"terrain_differs"}
    # a sign's text panel, its bottom 0.28 m up and its feet spread up its
    # face, on level ground: kept as authored (KDEN's taxi sign text)
    text = dataclasses.replace(_part(1, feet=((_LL[0], _LL[1], 0.275), (_LL[0], _LL[1], 0.578),
                                              (_LL[0], _LL[1], 1.062))), base_y=0.275)
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [text]),))],
                 [_rec(8, (1,), cls="soft", z0=None)])
    gw = G.write_groups(plan, _dump(1), _flat(20.0), tol_m=0.3, reach_m=100.0,
                        storey_m=3.0, touch_m=0.1, write=False)
    assert [(k.index, k.reason) for k in gw.kept] == [(0, "g4_row_seat")] and not gw.msl
    # a level authored 4 m under the zero on ground 4 m down: its feet are
    # on the ground (PHLI's terminal)
    low = dataclasses.replace(_part(1, dlat=0.001, feet=((_LL[0] + 0.001, _LL[1], -4.0),)),
                              base_y=-4.0)
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [low]),))],
                 [_rec(8, (1,), cls="soft", z0=None)])

    def step(la, lo):
        return 20.0 if la < _LL[0] + 5e-4 else 16.0
    gw = G.write_groups(plan, _dump(1), step, tol_m=0.3, reach_m=100.0,
                        storey_m=3.0, touch_m=0.1, write=False)
    assert [(k.index, k.reason) for k in gw.kept] == [(0, "g4_row_seat")] and not gw.msl


def test_detached_piece_far_below_leaves_on_its_own_ground():
    """RULINGS 2026-12-10e / 12-08l: a piece of another group 20 m under its
    row's building with a visible gap to it is a separate object on its own
    ground; a piece of no group authored a storey up is held however far."""
    def ground(la, lo):
        return 50.0 if la < _LL[0] + 5e-4 else 30.0

    def plan(dlat):
        plate = _part(2, 1, dlat=dlat, feet=((_LL[0] + dlat, _LL[1], 0.0),))
        return _plan([Unit("unit:0", _LL, 0.0,
                           (_member(0, [_part(1, area=90.0), plate]),))],
                     [_rec(1, (1,), z0=50.0, off=((0, 0.0),)),
                      _rec(2, (2,), cls="soft", z0=None)])
    kw = dict(tol_m=0.3, reach_m=100.0, storey_m=3.0, touch_m=0.1, write=False)
    gw = G.write_groups(plan(0.001), _dump(1), ground, **kw)       # ~110 m off
    (s,) = gw.splits
    assert [b.msl_z for b in s.bodies] == [50.0, 30.0]
    assert "g4_pieces_carried" not in gw.counts

    def low(la, lo):                 # the touching piece's own ground 20 m down
        return 30.0 if lo > _LL[1] + 5e-5 else 50.0

    def touching(height_m):
        side = dataclasses.replace(
            _part(2, 1), box=(_LL[0], _LL[1] + 1e-4, _LL[0] + 1e-4, _LL[1] + 2e-4),
            feet=((_LL[0], _LL[1] + 1.5e-4, 0.0),), height_m=height_m)
        return _plan([Unit("unit:0", _LL, 0.0, (_member(0, [
            dataclasses.replace(_part(1, area=90.0), height_m=5.0), side]),))],
            [_rec(1, (1,), z0=50.0, off=((0, 0.0),)), _rec(2, (2,), cls="soft", z0=None)])
    # another group's piece (a soft group) is never held by touching: two
    # outlines that touch are one group (RULINGS 2026-12-13a), so a piece
    # still in another group stands on its own ground
    gw = G.write_groups(touching(2.0), _dump(1), low, **kw)
    assert [b.msl_z for b in gw.splits[0].bodies] == [50.0, 30.0]
    gw = G.write_groups(touching(0.2), _dump(1), low, **kw)        # a sheet
    (s,) = gw.splits
    assert [b.msl_z for b in s.bodies] == [50.0, 30.0]
    # authored a storey up (an upper floor of the row), it is held however far
    up = dataclasses.replace(_part(2, 1, dlat=0.001, feet=((_LL[0] + 0.001, _LL[1], 6.0),)),
                             base_y=6.0, height_m=0.3)
    gw = G.write_groups(_plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1, area=90.0), up]),))],
                              [_rec(1, (1,), z0=50.0, off=((0, 0.0),))]),
                        _dump(1), ground, **kw)
    assert not gw.splits and gw.counts["g4_pieces_carried"] == 1


def test_unseated_line_and_connector_rows_stay_on_the_chain():
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, [_part(1)]), _member(1, [_part(2, line=True)]), _member(2, [_part(3)])))],
        [_rec(1, (1,), z0=None), _rec(3, (3,), cls="long_connector", z0=None)])
    gw = G.write_groups(plan, _dump(3), _flat(20.0), tol_m=0.25, reach_m=50.0)
    assert not gw.taken_ids and not gw.msl and not gw.splits
    assert gw.counts["g4_chain_unseated"] == gw.counts["g4_chain_excepted"] == 1
    assert gw.counts["g4_chain_line"] == 1
    assert G.rest_of(plan, gw) is plan


def test_a_rows_joint_piece_is_pinned_to_its_rigid_body():
    """The writer contract (review group-integrity §4.3, RULINGS 2026-12-18b
    (3)): a row holding a building group's parts and a connector's piece is
    G4's -- one row seat at the group's zero, the joint piece pinned to it;
    the chain never writes the rigid part."""
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1), _part(2, 1)]),))],
                 [_rec(1, (1,), z0=50.0, off=((0, 0.0),)),
                  _rec(2, (2,), cls="long_connector", z0=None)])
    gw = G.write_groups(plan, _dump(1), _flat(20.0), tol_m=0.25, reach_m=50.0)
    assert gw.counts["g4_rigid"] == 1 and gw.counts["g4_pieces_joint"] == 1
    assert [m.elevation for m in gw.msl] == [50.0] and not gw.splits
    assert G.rest_of(plan, gw).units == ()


def test_a_pack_cuts_frame_row_stays_on_the_chain():
    """#2432: a row the patch half seats by its frame (``object floor
    frame``: the ground was cut to that frame's zero) is the chain's, class
    pit (12-04a (6)), even where its parts are building groups -- LGAV's
    trench floor plates read the taxiway deck over them as their door line
    and were written 10 m up; another row of the same groups is G4's."""
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, [_part(1), _part(2, 1)]), _member(1, [_part(3)])))],
        [_rec(1, (1,), z0=88.25, source="airside", off=((0, 0.0),)),
         _rec(2, (2, 3), z0=78.6, off=((0, 0.0), (1, 0.0)))])
    plan = dataclasses.replace(plan, authored_seats=(
        {"id": "dsf:obj0", "resource": "a.obj", "datum": "object_floor",
         "seat": "object floor frame", "elevation": 77.352},))
    gw = G.write_groups(plan, _dump(2), _flat(66.1), tol_m=0.25, reach_m=50.0)
    assert gw.counts["g4_chain_frame"] == 1 and gw.taken_ids == {"dsf:obj1"}
    assert [m.index for m in gw.msl] == [1] and not gw.splits
    assert [m.id for u in G.rest_of(plan, gw).units for m in u.members] == ["dsf:obj0"]


def test_groups_within_the_bar_share_a_body():
    """I3: a row several buildings share is cut where their heights differ
    by more than the bar G2 fails on, whatever they stand on (owner
    2026-12-19T02:29Z: no object group comes apart)."""
    def cuts(z2, source="ground"):
        plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1), _part(2, 1)]),))],
                     [_rec(1, (1,), z0=50.0, off=((0, 0.0),), source=source),
                      _rec(2, (2,), z0=z2, off=((0, 0.0),), source=source)])
        gw = G.write_groups(plan, _dump(1), _flat(0.0), tol_m=0.25, reach_m=50.0, write=False)
        return [s.elevation for s in gw.msl], gw.cuts
    for source in ("ground", "airside"):
        assert cuts(50.0 + GI.RIGID_M / 2, source) == ([50.0], ())
        assert cuts(50.4, source) == ([], ((0, (50.0, 50.4)),))


def _ring_wall(x0, z0, x1, z1, w=0.2):
    """Four boxes' top faces: a closed wall ``w`` wide round the rectangle."""
    v, t = [], []
    for a, b, c, d in ((x0, z0, x1, z0 + w), (x0, z1 - w, x1, z1),
                       (x0, z0, x0 + w, z1), (x1 - w, z0, x1, z1)):
        k = len(v)
        v += [(a, 1.0, b), (c, 1.0, b), (c, 1.0, d), (a, 1.0, d)]
        t += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
    return v, t


@pytest.mark.parametrize(("strip", "ground", "moves"), [
    ((-20.0, -20.0, -5.1, -19.5), 48.5, True),   # along the hall's own wall
    ((-20.0, -20.0, -5.1, -19.5), 43.0, False),  # the same, 8 m under the hall
    ((-9.0, -9.0, 9.0, 9.0), 48.5, False),       # a fence in its open court
    ((-24.0, -24.0, 24.0, 24.0), 48.5, False)])  # a fence round it
def test_a_loose_piece_on_the_whole_buildings_plan_moves_with_it(tmp_path, strip, ground, moves):
    """RULINGS 2026-12-13f (1) / 13d (2) (CYYZ Jazz hangar): the hall is a
    ring round an open court drawn by ANOTHER file; the row holds one far
    part of the building and a loose piece on lower ground.  On the hall's
    plan it moves with the building; in the court or round it, or where the
    building would hold it a storey off its own ground, it stays."""
    from auto_patch_v2.airport import obj8_memo
    from auto_patch_v2.geom.place_matrix import xplane_m_per_deg
    ml, mo = xplane_m_per_deg(_LL[0])
    hv, ht = _ring_wall(-20.0, -20.0, 20.0, 20.0, w=8.0)
    hall = _write_obj(tmp_path / "hall.obj", hv, [("", ht)])
    fv, ft = _box(60.0, 60.0)                    # the row's own part, 40 m off
    x0, z0, x1, z1 = strip
    sv, st = (_ring_wall(*strip) if x0 + 1.0 < -20.0 or x0 > -20.0 else
              ([(x0, 1.0, z0), (x1, 1.0, z0), (x1, 1.0, z1), (x0, 1.0, z1)],
               [(0, 1, 2), (0, 2, 3)]))
    wall = _write_obj(tmp_path / "wall.obj", fv + sv,
                      [("", ft + [tuple(i + len(fv) for i in q) for q in st])])

    def part(pid, path, comp, dx=0.0):
        c = obj8_memo.components(obj8_memo.parse(str(path)))[comp]
        g = obj8_memo.parse(str(path)).vertices[c.tris].reshape(-1, 3)
        la, lo = _LL[0] - g[:, 2] / ml, _LL[1] + g[:, 0] / mo
        y = float(g[:, 1].min())
        return Part(pid, comp, float(la.mean()), float(lo.mean()), y, 10.0,
                    (la.min(), lo.min(), la.max(), lo.max()),
                    feet=((float(la.mean()), float(lo.mean()), y),), height_m=0.2)
    n = len(obj8_memo.components(obj8_memo.parse(str(hall))))
    far, piece = sorted((part(90 + k, wall, k) for k in range(2)), key=lambda p: p.base_y)
    halls = [part(k, hall, k) for k in range(n)]
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, halls, path=str(hall), res="hall.obj"),
        _member(1, [far, piece], path=str(wall), res="wall.obj")))],
        [_rec(1, (*range(n), far.pid), z0=50.0, off=((0, 0.0), (1, 0.0)))])
    gw = G.write_groups(plan, _dump(2), _flat(ground), tol_m=0.25, reach_m=50.0, storey_m=3.0,
                        touch_m=0.5, inside_frac=0.95, write=False)
    assert bool(gw.counts.get("g4_pieces_inside")) is moves
    assert (1 in dict(gw.cuts)) is not moves


def _bars(*bars):
    """An OBJ8 body of closed boxes ``(x0, x1, y0, y1, z0, z1)``."""
    v, t = [], []
    for x0, x1, y0, y1, z0, z1 in bars:
        k = len(v)
        v += [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        t += [tuple(k + i for i in q) for q in (
            (0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
            (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3))]
    return v, t


@pytest.mark.parametrize("fence", [None, (-40.0, -5.0, 0.0, 2.0, 0.0, 0.1)])
def test_a_piece_of_glass_stands_with_the_body_it_is_part_of(tmp_path, fence):
    """SEATING-CONTRACT item 2 (KMSO's tower): a tower and its light post in
    one file, their glass in another at the same point.  The plan lists the
    lens of the ground light alone, a line; the cab glass and the lamp pane
    are in no part.  Each takes the height of the body it lies in: the cab
    glass the tower's, pane and lens the post's.  A fence in the glass file
    that only meets the tower stands in neither and keeps the row's route."""
    from auto_patch_v2.airport import obj8_memo
    hv, ht = _bars((-5.0, 5.0, 0.0, 30.0, -5.0, 5.0), (40.0, 41.0, 0.0, 7.0, 0.0, 1.0))
    gbars = [(-5.05, 5.05, 25.0, 28.0, -5.05, 5.05), (40.2, 40.8, 6.9, 7.05, 0.2, 0.8),
             (40.2, 40.8, 0.6, 0.9, 0.2, 0.8)] + ([fence] if fence else [])
    gv, gt = _bars(*gbars)
    host = _write_obj(tmp_path / "host.obj", hv, [("", ht)])
    glass = _write_obj(tmp_path / "glass.obj", gv, [("", gt)])

    def comp(path, y0, y1):
        g = obj8_memo.parse(str(path))
        (k,) = [i for i, c in enumerate(obj8_memo.components(g))
                if (g.vertices[c.tris][:, :, 1].min().round(3),
                    g.vertices[c.tris][:, :, 1].max().round(3)) == (y0, y1)]
        return k
    far = (_LL[0] + 0.001, _LL[1], 0.0)
    parts = [dataclasses.replace(_part(1, comp(host, 0.0, 30.0), area=100.0), height_m=30.0),
             _part(2, comp(host, 0.0, 7.0), dlat=0.001, feet=(far,))]
    loose = [_part(3, comp(glass, 0.6, 0.9), line=True)]
    if fence:
        loose.append(_part(4, comp(glass, 0.0, 2.0), line=True))
    # (the glass comes first: the order of the rows decides nothing)
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, loose, path=str(glass), res="glass.obj"),
        _member(1, parts, path=str(host), res="host.obj")))],
        [_rec(1, (1,), z0=50.0, off=((1, 0.0),))])
    gw = G.write_groups(plan, _dump(2), _flat(49.0), tol_m=0.25, reach_m=50.0, storey_m=3.0,
                        touch_m=0.1, inside_frac=0.95)
    cut = {s.placement.index: s.bodies for s in gw.splits}
    assert [b.msl_z for b in cut[1]] == [50.0, 49.0]
    if fence:
        assert 0 not in cut and gw.counts["g4_mates_left_to_chain"] == 1
        assert gw.counts["g4_chain_line"] == 1 and "dsf:obj0" not in gw.taken_ids
        return
    at = {c: b.msl_z for b in cut[0] for c in b.components}
    assert at == {comp(glass, 25.0, 28.0): 50.0, comp(glass, 6.9, 7.05): 49.0,
                  comp(glass, 0.6, 0.9): 49.0}
    assert gw.guests == ((0, 1),)
    held = GI.hold(plan, gw, {"failed": [1]})
    assert {k.index for k in held.kept} == {0, 1} and not held.splits


def test_a_pane_leaving_its_row_stands_with_the_building_it_is_drawn_in(tmp_path):
    """CYYZ Terminal 3's satellite: a window file with frames of one building
    and one pane of the next, 1.1 m under it on its own ground.  The building's
    row comes last: the order of the rows decides nothing."""
    from auto_patch_v2.airport import obj8_memo
    hv, ht = _bars((40.0, 60.0, 0.0, 10.0, 0.0, 20.0))
    wv, wt = _bars((-5.0, 5.0, 0.0, 8.0, -5.0, 5.0), (39.95, 40.05, 1.0, 3.0, 5.0, 6.0))
    host = _write_obj(tmp_path / "host.obj", hv, [("", ht)])
    panes = _write_obj(tmp_path / "panes.obj", wv, [("", wt)])
    g = obj8_memo.parse(str(panes))
    small = min(range(2), key=lambda i: g.vertices[obj8_memo.components(g)[i].tris][:, :, 1].max())
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, [_part(1, 1 - small, area=100.0), _part(2, small, dlat=0.001)],
                path=str(panes), res="panes.obj"),
        _member(1, [_part(3, area=400.0)], path=str(host), res="host.obj")))],
        [_rec(1, (1,), z0=50.0, off=((0, 0.0),)), _rec(2, (3,), z0=50.1, off=((1, 0.0),))])
    gw = G.write_groups(plan, _dump(2), _flat(49.0), tol_m=0.25, reach_m=50.0, storey_m=3.0,
                        touch_m=0.1, inside_frac=0.95)
    (cut,) = gw.splits
    assert {b.components: b.msl_z for b in cut.bodies} == {(1 - small,): 50.0, (small,): 50.1}
    assert GI.check(plan, gw, 3.0)["lines"]["G2"]["n"] == 0


def test_the_glass_of_a_building_left_as_authored_is_left_with_it(tmp_path):
    """KMSO's NSJ building: no group reads it and X-Plane stands it right, so
    it stays as authored, and so does its glass."""
    host = _write_obj(tmp_path / "host.obj", *(lambda v, t: (v, [("", t)]))(
        *_bars((-5.0, 5.0, 0.0, 30.0, -5.0, 5.0))))
    glass = _write_obj(tmp_path / "glass.obj", *(lambda v, t: (v, [("", t)]))(
        *_bars((-5.05, 5.05, 25.0, 28.0, -5.05, 5.05))))
    ft = ((*_LL, 0.0),)
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, [_part(1, feet=ft)], path=str(host), res="host.obj"),
        _member(1, [_part(2, line=True)], path=str(glass), res="glass.obj")))],
        [_rec(1, (99,), z0=50.0)])
    gw = G.write_groups(plan, _dump(2), _flat(49.0), tol_m=0.25, reach_m=50.0, storey_m=3.0,
                        touch_m=0.1, inside_frac=0.95)
    assert {k.index for k in gw.kept} == {0, 1} and not gw.splits and not gw.msl


def test_a_piece_on_its_bodys_plan_moves_with_it_one_off_it_leaves():
    """RULINGS 2026-12-13a/d/f: a piece of the row in no group whose plan
    lies on the body's is IN it, whatever its own ground (nothing inside a
    group is cut from it); one off every body's plan on its own lower
    ground leaves (R2 review §4: held only a storey or more up)."""
    hang = dataclasses.replace(_part(2, 1, feet=((43.5, 16.3, 0.0),)), height_m=2.0)
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1, area=90.0), hang]),))],
                 [_rec(1, (1,), z0=50.0, off=((0, 0.0),))])
    for z in (40.0, 49.0):
        gw = G.write_groups(plan, _dump(1), _flat(z), tol_m=0.25, reach_m=50.0,
                            storey_m=3.0, write=False)
        assert [s.elevation for s in gw.msl] == [50.0] and not gw.splits
        assert gw.counts["g4_pieces_inside"] == 1
    off = dataclasses.replace(_part(2, 1, dlat=0.001, feet=((43.501, 16.3, 0.0),)),
                              height_m=2.0)
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1, area=90.0), off]),))],
                 [_rec(1, (1,), z0=50.0, off=((0, 0.0),))])
    gw = G.write_groups(plan, _dump(1), _flat(49.0), tol_m=0.25, reach_m=50.0,
                        storey_m=3.0, write=False)
    (s,) = gw.splits
    assert [b.msl_z for b in s.bodies] == [50.0, 49.0]
    assert [G.reason_of(b.anchor_reason) for b in s.bodies] == ["terrain_differs"] * 2


def test_a_buried_piece_on_its_bodys_plan_moves_with_it():
    """#2420 under RULINGS 2026-12-13d: a piece drawn wholly under the row's
    zero (an LOD file's cube 51 m down) on its body's plan is in the body,
    buried as authored, never a file of its own; so is the same piece drawn
    at its zero on ground a storey up."""
    cube = dataclasses.replace(_part(2, 1, feet=((43.5, 16.3, -51.0),)),
                               base_y=-51.0, height_m=2.0)
    up = dataclasses.replace(cube, base_y=0.0, feet=((43.5, 16.3, 0.0),))
    for piece, z in ((cube, 40.0), (up, 54.0)):
        plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1, area=90.0), piece]),))],
                     [_rec(1, (1,), z0=50.0, off=((0, 0.0),))])
        gw = G.write_groups(plan, _dump(1), _flat(z), tol_m=0.25, reach_m=50.0,
                            storey_m=3.0, write=False)
        assert [s.elevation for s in gw.msl] == [50.0] and not gw.splits
        assert gw.counts["g4_pieces_inside"] == 1


def test_two_groups_one_file_cut_once_and_reused(tmp_path):
    """A trim sheet spanning two buildings: one file per group, named by
    the partition, shared by every placement cut the same way; the counter
    lists the cut as multi_group."""
    va, ta = _box(0.0, 0.0)
    vb, tb = _box(100.0, 0.0)
    path = _write_obj(tmp_path / "a.obj", va + vb,
                      [("ATTR_LOD\t0 1000", ta + [(a + 8, b + 8, c + 8) for a, b, c in tb])])
    mem = [_member(r, [_part(1 + 2 * r), _part(2 + 2 * r, 1)], path=str(path)) for r in (0, 1)]
    plan = _plan([Unit("unit:0", _LL, 0.0, tuple(mem))],
                 [_rec(1, (1, 3), z0=50.0, off=((0, 0.0), (1, 0.0))),
                  _rec(2, (2, 4), z0=53.0, off=((0, 0.0), (1, 0.0)))])
    gw = G.write_groups(plan, _dump(2), _flat(0.0), tol_m=0.25, reach_m=50.0)
    assert len(gw.splits) == 2 and len(gw.files) == 2 and not gw.msl
    names = [[b.new_resource for b in s.bodies] for s in gw.splits]
    assert names[0] == names[1] and len(set(names[0])) == 2
    assert [b.msl_z for b in gw.splits[0].bodies] == [50.0, 53.0]
    assert {G.reason_of(b.anchor_reason) for s in gw.splits for b in s.bodies} == {"multi_group"}
    plan_out = PlacementPlan("ZZZZ", "pack", "", "x.dsf", "x.dsf.anchor_bak",
                             Provenance("", "", "", {}), splits=gw.splits)
    dump = SimpleNamespace(object_defs=("a.obj",), placements=tuple(_dump(2).placements))
    od = OD.count(plan_out, dump, plan)
    assert od["written"] == 1 + 2 and od["cut"] == {"multi_group": 2}
    assert od["unmapped_by"] == {}


def test_a_neighbour_tile_reads_its_own_record_rows():
    """#2429 (KPHX on +33-112, ``KeyError(('dsf:obj1300', 2443))``): a plan
    of a two-tile airport names the NEIGHBOUR tile's rows ``dsf:obj<i>@<tile>``
    in its members AND its group records.  ``tile_rows.for_tile`` must
    narrow both, or G4 reads the bare member id against the marked record
    row; and the origin tile's bare row of the same index never answers for
    the neighbour's."""
    from auto_patch_v2.airport.tile_rows import for_tile
    east = "@+43+017"
    u = Unit("unit:0", _LL, 0.0, (Member(f"dsf:obj0{east}", "a.obj", "/nonexistent/a.obj",
                                         "/nonexistent/a.obj", 0.0, (_part(1),)),
                                  _member(0, [_part(2)])))
    recs = [M.GroupRecord(5, "building", (1,), (f"dsf:obj0{east}",),
                          (M.Member(f"dsf:obj0{east}", (1,), "rigid", "exact", 0.25),),
                          seat={"z0": 100.0, "source": "ground"}),
            _rec(6, (2,), z0=90.0, off=((0, 0.0),))]
    plan = dataclasses.replace(_plan([u], recs), origin_tile=(43, 16))
    narrowed, _ = for_tile(plan, (), (43, 17))
    # the shape of the failure: members narrowed, records not
    import pytest
    with pytest.raises(KeyError, match="dsf:obj0"):
        G.write_groups(dataclasses.replace(narrowed, groups=plan.groups), _dump(1),
                       _flat(50.0), tol_m=0.25, reach_m=50.0)
    gw = G.write_groups(narrowed, _dump(1), _flat(50.0), tol_m=0.25, reach_m=50.0)
    assert [(s.index, s.elevation) for s in gw.msl] == [(0, 100.25)]
    assert [g["rows"] for g in narrowed.groups] == [["dsf:obj0"], []]
    west, _ = for_tile(plan, (), (43, 16))
    assert [[m["row"] for m in g["members"]] for g in west.groups] == [[], ["dsf:obj0"]]


def test_the_group_integrity_check_holds_a_torn_group(monkeypatch):
    """RULINGS 2026-12-18b (4) (``airport/group_integrity``): the check on
    G4's write passes a whole group; a group a hard line names is left as
    the pack authored it (``Kept`` ``group_integrity``, out of the chain) in
    a user's build, and a strict build fails."""
    from auto_patch_v2.airport import group_integrity as GI
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1)]), _member(1, [_part(2)])),
                       anchor_z=20.0)],
                 [_rec(1, (1, 2), z0=50.0, off=((0, 0.0), (1, 0.0)))])
    gw = G.write_groups(plan, _dump(2), _flat(20.0), tol_m=0.25, reach_m=50.0)
    card = GI.check(plan, gw, 3.0)
    assert card["verdict"] == "PASS" and card["rows"] == 2
    assert GI.hold(plan, gw, card) is gw
    # the same block at two displacements (one row 2 m off the other)
    torn = _plan(plan.units, [_rec(1, (1, 2), z0=50.0, off=((0, 0.0), (1, 2.0)))])
    gw = G.write_groups(torn, _dump(2), _flat(20.0), tol_m=0.25, reach_m=50.0)
    card = GI.check(torn, gw, 3.0)
    assert card["failed"] == [1] and card["lines"]["G1"]["n"] == 1
    monkeypatch.delenv("O4_AUTO_PATCH_STRICT", raising=False)
    held = GI.hold(torn, gw, card)
    assert not held.msl and sorted(k.index for k in held.kept) == [0, 1]
    assert {k.reason for k in held.kept} == {"group_integrity"}
    assert G.rest_of(torn, held).units == ()
    assert any("left as authored" in ln and "g1" in ln for ln in GI.lines(card))
    monkeypatch.setenv("O4_AUTO_PATCH_STRICT", "1")
    with pytest.raises(RuntimeError, match="group integrity"):
        GI.hold(torn, gw, card)


def test_a_free_standing_structure_row_of_a_mixed_group_goes_to_the_chain():
    """Owner RULINGS 2026-12-18a B4: a free-standing bridge the outline joined
    to a group (``relation`` ``structure``) is the bridge code's; the
    group's other row is G4's as before."""
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1)]), _member(1, [_part(2)])))],
                 [dataclasses.replace(_rec(1, (1, 2), z0=88.0), members=(
                     M.Member("dsf:obj0", (1,), "structure", "exact", 0.0),
                     M.Member("dsf:obj1", (2,), "rigid", "exact", 0.0)))])
    gw = G.write_groups(plan, _dump(2), _flat(80.0), tol_m=0.25, reach_m=50.0)
    assert gw.counts["g4_chain_structure"] == 1 and gw.taken_ids == {"dsf:obj1"}


def test_g3_leaves_a_free_standing_structure_row_and_no_other(monkeypatch):
    """G3 and B4 agree (owner 2026-12-19T01:17Z, KPHX's taxiway decks: the
    strict build wrote no object at all): a free-standing structure row on
    the chain is no hard line and is never held with its group; any other
    row of a seated group left to the chain still fails it."""
    from auto_patch_v2.airport import group_integrity as GI
    unit = Unit("unit:0", _LL, 0.0, (_member(0, [_part(1)]), _member(1, [_part(2)])),
                anchor_z=80.0)
    rec = _rec(1, (1, 2), z0=88.0, off=((0, 0.0), (1, 0.0)))
    free = _plan([unit], [dataclasses.replace(rec, members=(
        M.Member("dsf:obj0", (1,), "structure", "exact", 0.0),
        M.Member("dsf:obj1", (2,), "rigid", "exact", 0.0)))])
    kw = dict(tol_m=0.25, reach_m=50.0)
    gw = G.write_groups(free, _dump(2), _flat(80.0), **kw)
    assert gw.chained == (("dsf:obj0", "chain_structure"),)
    card = GI.check(free, gw, 3.0)
    assert card["verdict"] == "PASS" and card["rows"] == 1 and card["lines"]["G3"]["n"] == 0
    # its group held for another line: the bridge row stays the chain's
    monkeypatch.delenv("O4_AUTO_PATCH_STRICT", raising=False)
    held = GI.hold(free, gw, {**card, "failed": [1]})
    assert [k.index for k in held.kept] == [1] and "dsf:obj0" not in held.taken_ids
    # a pack cut's frame row of the same group, not free-standing, on the chain
    framed = dataclasses.replace(_plan([unit], [rec]), authored_seats=(
        {"id": "dsf:obj0", "elevation": 79.0, "seat": "object floor frame"},))
    gw = G.write_groups(framed, _dump(2), _flat(80.0), **kw)
    assert gw.chained == (("dsf:obj0", "chain_frame"),)
    card = GI.check(framed, gw, 3.0)
    assert card["failed"] == [1] and card["lines"]["G3"]["n"] == 1
    assert card["lines"]["G3"]["worst"][0]["off_m"] == 9.0
    # the same frame row at its group's own zero: the cut and the building agree
    near = dataclasses.replace(framed, authored_seats=(
        {"id": "dsf:obj0", "elevation": 88.002, "seat": "object floor frame"},))
    card = GI.check(near, G.write_groups(near, _dump(2), _flat(80.0), **kw), 3.0)
    assert card["verdict"] == "PASS"
    # a group of nothing but the cut's own frame rows has no building to leave
    alone = dataclasses.replace(framed, authored_seats=tuple(
        {"id": f"dsf:obj{i}", "elevation": 79.0, "seat": "object floor frame"} for i in (0, 1)))
    gw = G.write_groups(alone, _dump(2), _flat(80.0), **kw)
    assert len(gw.chained) == 2 and GI.check(alone, gw, 3.0)["verdict"] == "PASS"


def _bare(recs, *members, lift=0.0):
    """Row 0 has no part; the other rows stand at its anchor."""
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, []), *members))], recs)
    dump = _dump(len(members) + 1)
    dump.placements[0].kind, dump.placements[0].elevation = "OBJECT_AGL", lift
    for p in dump.placements[1:]:
        p.kind, p.elevation = "OBJECT_AGL", 0.0
    gw = G.write_groups(plan, dump, _flat(301.5), tol_m=0.25, reach_m=50.0, write=False)
    return plan, gw, {s.index: s.elevation for s in gw.msl}


def test_a_row_with_no_part_takes_its_anchor_mates_building_zero():
    """KATL Concourse F: four files with no solid part stood on the ground
    under the anchor, 15 m over the other 60 files of their model.  A loose
    piece's own group is no second building."""
    recs = [_rec(7, (1, 2), z0=301.5, off=((1, -15.0), (2, -15.0))),
            _rec(8, (3,), cls="isolated", z0=301.4, off=((2, -15.0),))]
    plan, gw, z = _bare(recs, _member(1, [_part(1)]), _member(2, [_part(2), _part(3, 1)]))
    assert z[0] == 286.5 and 0 in gw.taken and gw.bare == ((0, 7, 15.0),)
    assert G.rest_of(plan, gw).units == ()
    card = GI.check(plan, gw, 3.0)
    assert card["bare"] == {"with_mates": 1, "stay": 0, "stay_over_0.5": []}


def test_a_row_with_no_part_stays_with_two_buildings_none_or_another_anchor():
    one, two = _rec(7, (1,), z0=286.5, off=((1, 0.0),)), _rec(8, (2,), z0=290.0, off=((2, 0.0),))
    mates = (_member(1, [_part(1)]), _member(2, [_part(2)]))
    plan, gw, z = _bare([one, two], *mates)
    assert 0 not in z and gw.bare == ((0, -1, 11.5),)
    card = GI.check(plan, gw, 3.0)
    assert card["bare"]["stay_over_0.5"] == ["dsf:obj0 11.50 m"]
    assert any("1 as placed, 1 of them over 0.5 m" in x for x in GI.lines(card))
    soft = _rec(7, (1,), cls="long_connector", z0=None, off=((1, 0.0),))
    assert 0 not in _bare([soft], mates[0])[2]
    assert 0 not in _bare([one], mates[0], lift=4.0)[2]                # another elevation
    deck = dataclasses.replace(mates[0], plate_kind="deck")
    assert 0 not in _bare([one], deck)[2]                              # the bridge code's
