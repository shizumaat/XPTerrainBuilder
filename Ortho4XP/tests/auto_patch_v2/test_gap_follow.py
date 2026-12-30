"""Twins of ``constraints/gap_follow`` (owner RULINGS 2026-12-12c / 12f /
12h / 12j / 12n): a pavement vertex within reach of a FIXED holder is bound to
its level at the tighter cap, from the set-back beside a pad; a pad binds only
the pavement a road enters it through or no road touches; two pavements meet
two-way across the stand-off; two holders that
disagree keep a row each; a declared step's far side binds nothing."""
from __future__ import annotations

import types

import pytest
from auto_patch_v2.constraints import gap_follow as gf
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import role_cap, snap_margin_m
from auto_patch_v2.solve.design_roles import hard_rulings, ruling_head

LAW = Law.for_airport("HECA")


def _all(_road, _block) -> bool:
    return True


def _none(_road, _block) -> bool:
    return False


def _rows(pm, fixed, enters=_all, **kw):
    """``contact_rows`` and, by vertex, its one-term rows."""
    rows, rep = gf.contact_rows(pm, LAW, fixed, enters, **kw)
    one: dict = {}
    for r in rows:
        if len(r.terms) == 1:
            one.setdefault(r.terms[0][0], []).append(r)
    return rows, rep, one


def _pm(coords, faces):
    eid, ends = {}, {}

    def edge(a, b):
        k = frozenset((a, b))
        if k not in eid:
            eid[k] = 1000 + len(eid)
            ends[eid[k]] = types.SimpleNamespace(a=a, b=b)
        return eid[k]
    fs = {}
    for i, (role, ref, ring) in enumerate(faces):
        n = len(ring)
        fs[i] = types.SimpleNamespace(id=i, role=role, ref=ref, holes=(),
                                      ring=tuple(edge(ring[k], ring[(k + 1) % n]) for k in range(n)))
    return types.SimpleNamespace(
        vertices={i: types.SimpleNamespace(xy=xy, incident_faces=tuple(
            q for q, f in enumerate(faces) if i in f[2])) for i, xy in enumerate(coords)},
        faces=fs, edges=ends,
        ring_vertices=lambda cyc: tuple(v for e in cyc for v in (ends[e].a, ends[e].b)))


# a piece (4..7) 1.45 m east of a road (0..3)
COORDS = [(0.0, 0.0), (10.0, 0.0), (10.0, 40.0), (0.0, 40.0),
          (11.45, 0.0), (40.0, 0.0), (40.0, 40.0), (11.45, 40.0)]


APRON = ("apron", "pav37", (0, 1, 2, 3))
PIECE = ("groundside_pavement", "gap:7", (4, 5, 6, 7))


def test_a_piece_vertex_is_bound_to_the_fixed_ring_at_the_tighter_cap():
    pm = _pm(COORDS, [APRON, PIECE])
    fixed = {0: 96.0, 1: 96.0, 2: 100.0, 3: 100.0}
    rows, rep, one = _rows(pm, fixed)
    cap = min(role_cap(LAW, "apron").longitudinal, role_cap(LAW, "groundside_pavement").longitudinal)
    assert sorted(one) == [4, 7] and rep["rows"] == 2 == len(rows)
    assert one[4][0].lo == pytest.approx(96.0 - cap * 1.45)
    assert one[4][0].hi == pytest.approx(96.0 + cap * 1.45)
    assert one[7][0].lo == pytest.approx(100.0 - cap * 1.45)
    assert all(ruling_head(r) in hard_rulings(LAW) for r in rows)
    # an UNFIXED ring binds nothing; a solved vertex takes no row
    assert _rows(pm, {})[0] == []
    assert sorted(_rows(pm, {**fixed, 4: 96.0})[2]) == [7]


PAD = ("building", "building26", (0, 1, 2, 3))


def test_beside_a_pad_the_distance_counts_from_the_set_back():
    """Spec §62 (3) R-D rule 1: the pad's reach covers the stand-off."""
    from auto_patch_v2.law.tables import gap_standoff_m
    ident = LAW.tables.emit.identity.min_distinct_spacing_m
    plain, pad = gf.reach_m(LAW), gf.reach_m(LAW, pad=True)
    assert pad == pytest.approx(gap_standoff_m(LAW) + snap_margin_m(LAW) + 2 * ident)
    assert plain < 2.6 < pad
    coords = COORDS[:4] + [(12.6, 0.0), (40.0, 0.0), (40.0, 40.0), (12.6, 40.0)]
    knife = LAW.tables.structures.building_pad.groundside_cutback_m + snap_margin_m(LAW)
    _r, _rep, one = _rows(_pm(coords, [PAD, PIECE]), dict.fromkeys(range(4), 90.0))
    cap = one[4][0].hi - 90.0
    assert sorted(one) == [4, 7]
    own = min(role_cap(LAW, "groundside_pavement").longitudinal, role_cap(LAW, "building").longitudinal)
    assert cap == pytest.approx(own * (2.6 - knife))
    # the same vertex 2.6 m off airside pavement takes no row
    assert _rows(_pm(coords, [APRON, PIECE]), dict.fromkeys(range(4), 90.0))[0] == []


def test_a_piece_meets_the_road_the_lot_and_the_piece_beside_it_two_ways():
    """12f: every connected pavement is an unknown of the one solve; the row
    is the same bound from either side and names no follower."""
    for other in (("service_road", "small_roads:-7"), ("parking_lot", "dsf:pol10"),
                  ("groundside_pavement", "gap:2")):
        pm = _pm(COORDS, [(*other, (0, 1, 2, 3)), PIECE])
        rows, rep, one = _rows(pm, {})
        assert rows and not one and len(rep["meets"]) == len(rows)
        cap = min(role_cap(LAW, other[0]).longitudinal,
                  role_cap(LAW, "groundside_pavement").longitudinal)
        for r in rows:
            assert not r.follows and r.source.ruling == gf.MEETS_RULING
            assert sum(w for _v, w in r.terms) == pytest.approx(0.0)
            assert r.hi == -r.lo == pytest.approx(cap * 1.45)
        assert ruling_head(rows[0]) in hard_rulings(LAW)


def test_two_lots_meet_through_the_narrow_road_between_them_never_across_it():
    """The road's far kerb is the road's own surface: no contact at a lot's
    cap binds it, nor the two lots across it."""
    coords = [(0.0, 0.0), (1.0, 0.0), (1.0, 40.0), (0.0, 40.0),
              (30.0, 0.0), (30.0, 40.0), (-30.0, 0.0), (-30.0, 40.0)]
    road = ("service_road", "small_roads:-1", (0, 1, 2, 3))
    east = ("parking_lot", "dsf:pol1", (1, 4, 5, 2))
    west = ("groundside_pavement", "gap:7", (6, 0, 3, 7))
    assert _rows(_pm(coords, [road, east, west]), {})[1]["meets"] == []


# a pad (0..3), the piece (4..7) 2 m east of it, a road (5, 8, 9, 6) beyond,
# sharing the piece's far rim
WITH_ROAD = [(0.0, 0.0), (10.0, 0.0), (10.0, 40.0), (0.0, 40.0),
             (12.0, 0.0), (15.0, 0.0), (15.0, 40.0), (12.0, 40.0), (21.0, 0.0), (21.0, 40.0)]
ROAD = ("service_road", "small_roads:-7", (5, 8, 9, 6))


def test_a_pad_the_road_only_passes_holds_nothing():
    """12n: a road 5 m beside a fixed pad, a piece between them.  The road
    does not enter the pad: the piece runs alongside, no row, and the edge is
    told.  The same road entering it: the piece meets the pad."""
    pm = _pm(WITH_ROAD, [PAD, PIECE, ROAD])
    fixed = dict.fromkeys(range(4), 100.0)
    rows, rep, _one = _rows(pm, fixed, _none)
    assert rows == [] and rep["touches"] == [] and {c.v for c in rep["alongside"]} == {4, 7}
    rows, rep, one = _rows(pm, fixed, lambda road, block: (road.ref, block) == (ROAD[1], PAD[1]))
    assert sorted(one) == [4, 7] and rep["alongside"] == []
    assert {h[1] for h in rep["holds"]} == {100.0}
    # no road touches the pavement: the pad is its only neighbour, and holds it
    assert sorted(_rows(_pm(WITH_ROAD, [PAD, PIECE]), fixed, _none)[2]) == [4, 7]


def test_a_pad_stage_one_did_not_solve_is_touched_without_a_row():
    rows, rep, _one = _rows(_pm(WITH_ROAD, [PAD, PIECE, ROAD]), {}, _all)
    assert rows == [] and {c.v for c in rep["touches"]} == {4, 7}


def test_two_fixed_holders_that_disagree_keep_a_row_each():
    """Never split between them: the conflict is the solve's to name."""
    coords = COORDS + [(11.45, -5.0), (20.0, -5.0), (20.0, -1.45), (11.45, -1.45)]
    pm = _pm(coords, [APRON, PIECE, ("apron", "pav38", (8, 9, 10, 11))])
    _r, _rep, one = _rows(pm, {**dict.fromkeys(range(4), 96.0), **dict.fromkeys(range(8, 12), 92.0)})
    lo, hi = sorted(one[4], key=lambda r: r.lo)
    assert lo.hi < 92.1 and hi.lo > 95.9
    _r, _rep, one = _rows(pm, {**dict.fromkeys(range(4), 96.0), **dict.fromkeys(range(8, 12), 96.02)})
    assert len(one[4]) == 1


def test_no_contact_crosses_a_declared_walls_line():
    pm = _pm(COORDS, [("service_road", "small_roads:-7", (0, 1, 2, 3)), PIECE])
    pm.road_terrace = {"wall": {"w": {"line": [(10.4, -5), (10.8, -5), (10.8, 45), (10.4, 45)]}}}
    assert _rows(pm, {})[0] == []


@pytest.mark.parametrize("authored", [True, False])
def test_a_street_at_the_top_of_a_wall_does_not_follow_the_foot_along_it(authored):
    """KPHX 33.434886,-112.007143: past the street's edge no ground lies behind the wall of
    his trench, so the wall's rim stands on the level at its foot, and the street followed
    it 4 m down.  A wall of a pit of ours stands on the survey there: it is followed."""
    from auto_patch_v2.pipeline.connected_pavement import BEHIND_STEP
    # the street x 0..10 behind the wall y -1..0, which goes on to x 20 with none behind it
    coords = [(0.0, 0.0), (10.0, 0.0), (10.0, 20.0), (0.0, 20.0),
              (0.0, -1.0), (20.0, -1.0), (20.0, 0.0), (11.0, 0.0)]
    pm = _pm(coords, [("groundside_pavement", "gap:7", (0, 1, 2, 3)),
                      ("retaining_wall", "object_floor_wall:ag0.6", (4, 5, 6, 7, 1, 0))])
    if authored:
        object.__setattr__(pm, "authored_ground", object())
    holds = _rows(pm, {4: 5.0, 5: 5.0, 6: 5.0, 7: 5.0}, behind_step=BEHIND_STEP)[1]["holds"]
    assert (1 in {h[0] for h in holds}) is not authored


def test_no_contact_crosses_a_walls_own_face():
    """The strip between his pad and a road at another level: no row ties the two
    across it, whichever of them asks.  With no wall there they meet, and so do
    they past its ends and the pavements on one side of it."""
    from auto_patch_v2.pipeline.connected_pavement import BEHIND_STEP
    # road 0..5 | wall between 1 and 4 | pad 6..11; a piece 1.4 m north of the road
    coords = [(0.0, 0.0), (10.0, 0.0), (10.0, 20.0), (10.0, 40.0), (0.0, 40.0), (0.0, 20.0),
              (11.0, 0.0), (40.0, 0.0), (40.0, 40.0), (11.0, 40.0), (11.0, 20.0),
              (0.0, 41.4), (10.0, 41.4), (10.0, 80.0), (0.0, 80.0)]
    faces = [("service_road", "small_roads:-7", (0, 1, 2, 3, 4, 5)),
             ("groundside_pavement", "object_floor:ag0.6", (6, 7, 8, 9, 10)),
             ("groundside_pavement", "gap:7", (11, 12, 13, 14))]
    wall = ("retaining_wall", "object_floor_wall:ag0.6", (1, 6, 10, 9, 3, 2))

    def met(faces):
        return {(c.v, c.other) for c in _rows(
            _pm(coords, faces), {}, behind_step=BEHIND_STEP)[1]["meets"]}
    open_, walled = met(faces), met([*faces, wall])
    assert open_ - walled == {(2, 1), (10, 0)}
    assert walled <= open_ and {(3, 1), (6, 0), (12, 0)} <= walled


def test_a_lot_behind_a_wall_is_not_tied_to_the_street_before_it_at_the_wall_s_end():
    """KBIL 45.802252,-108.539331: across the end face of a wall 0.35 m thick."""
    import numpy as np
    from auto_patch_v2.model.structures import WALL_BODY_REF
    from auto_patch_v2.pipeline.connected_pavement import BEHIND_STEP
    from auto_patch_v2.planar.wall_bodies import WallBodies
    coords = [(0.0, -5.0), (40.0, -5.0), (40.0, 0.0), (0.0, 0.0),
              (0.0, 0.5), (40.0, 0.5), (40.0, 20.0), (0.0, 20.0)]
    pm = _pm(coords, [("service_road", "small_roads:-7", (0, 1, 2, 3)),
                      ("parking_lot", "lot", (4, 5, 6, 7)),
                      ("retaining_wall", WALL_BODY_REF, (3, 2, 5, 4))])

    def met():
        return {(c.v, c.other) for c in _rows(pm, {}, behind_step=BEHIND_STEP)[1]["meets"]}
    assert met()
    pm.walls = types.SimpleNamespace(toward=np.array([[0.0, 1.0]]), behind=lambda xy: (
        np.zeros(len(xy), int), xy[:, 1] > 0.25),
        end_bars=lambda pm: WallBodies.end_bars(pm.walls, pm))
    assert not met()


def test_a_wall_thinner_than_a_vertex_spacing_parts_its_sides():
    """KPHX 33.435974,-112.007147: 0.24 m thick; the lot behind came down to the yard."""
    pm = _pm([(0.0, 0.0), (40.0, 0.0), (40.0, 0.24), (0.0, 0.24)],
             [("retaining_wall", "wall_body", (0, 1, 2, 3))])
    import shapely
    from auto_patch_v2.constraints.gap_follow import _wall_tree
    tree = _wall_tree(pm, "retaining_wall", 0.5)
    assert len(tree.query(shapely.LineString([(20, 0), (20, 0.24)]), predicate="intersects"))
    assert not len(tree.query(shapely.LineString([(20, 0), (20, -1)]), predicate="intersects"))


def test_ground_at_a_walls_foot_holds_nothing_behind_it():
    """KPHX 33.436010,-112.008039: round the wall's end, 4.6 m down."""
    import numpy as np
    from auto_patch_v2.planar.wall_bodies import WallBodies
    walls = types.SimpleNamespace(
        nearest=lambda q: (np.zeros(len(q), int), np.array([0.2, 0.2, 9.0]),
                           np.array([0.3, 0.0, 0.3])),
        thick=np.array([0.3]), low=np.array([338.9]), high=np.array([344.5]),
        moved=lambda pm: np.array([1.0]))
    got = WallBodies.half_way(walls, None, [(0, 0)] * 3)
    assert got[0] == pytest.approx(342.7) and np.isnan(got[1:]).all()


def test_a_piece_beside_a_basin_follows_the_rim_never_the_floor_or_the_wall_foot():
    """Spec §60 (9) R1: the cells behind a declared step (the floor / ramp
    roles and the wall void) are never follow neighbours; the wall void's rim
    edge at ground binds.  A floor 13 m down, 1.9 m from the piece."""
    from auto_patch_v2.emit import graded
    from auto_patch_v2.pipeline.connected_pavement import BEHIND_STEP
    from auto_patch_v2.planar import basins
    # the rewrite reads the two existing sets, no list of its own
    assert BEHIND_STEP == (frozenset(graded.FLOOR_ROLES), basins.WALL_ROLE)
    assert basins.WALL_ROLE == graded.VOID_ROLE
    # floor 0..3 | wall void 1,8,9,2 (two parts, split at 12,13) | piece 4..7
    # stands 1.2 m off the rim 8-9 and 1.7 m off the foot 1-2
    coords = [(0.0, 0.0), (10.0, 0.0), (10.0, 40.0), (0.0, 40.0),
              (11.7, 0.0), (40.0, 0.0), (40.0, 40.0), (11.7, 40.0),
              (10.5, 0.0), (10.5, 40.0), (10.0, 20.0), (10.5, 20.0)]
    faces = [("tunnel_trench", "basin_floor:4", (0, 1, 10, 2, 3)),
             ("retaining_wall", "basin_wall:4", (1, 8, 11, 10)),
             ("retaining_wall", "basin_wall:4#1", (10, 11, 9, 2)),
             ("groundside_pavement", "gap:1", (4, 5, 6, 7))]
    floor, ground = -9.68, 3.96
    fixed = {0: floor, 1: floor, 2: floor, 3: floor, 10: floor, 8: ground, 9: ground, 11: ground}
    _r, _rep, one = _rows(_pm(coords, faces), fixed, behind_step=BEHIND_STEP)
    assert sorted(one) == [4, 7]
    cap = role_cap(LAW, "groundside_pavement").longitudinal
    for v in (4, 7):                       # the rim's level, the rim's ring alone
        (r,) = one[v]
        assert (r.lo, r.hi) == (pytest.approx(ground - cap * 1.2), pytest.approx(ground + cap * 1.2))
        assert set(r.source.inputs) == {"retaining_wall:basin_wall:4"}
    # every floor role is behind the step: a piece beside a ramp alone takes no row
    for role in graded.FLOOR_ROLES:
        pm = _pm(COORDS, [(role, "ramp:0", (0, 1, 2, 3)), PIECE])
        assert _rows(pm, {0: -3.0, 1: -3.0, 2: 0.0, 3: 0.0}, behind_step=BEHIND_STEP)[0] == []


def test_nothing_follows_a_ring_across_a_wall():
    """KBIL ``dsf:pol69``: a car park at a wall's top is not tied to the apron
    at its foot."""
    import shapely
    from auto_patch_v2.constraints.gap_follow import _StandingRings
    from shapely.strtree import STRtree
    line = shapely.linestrings([[(0.0, 0.0), (10.0, 0.0)]])
    def near(*walls):
        rings = _StandingRings(line, [("r", 5.0, 5.0, 0.1, False)], [], [], [], 0.0,
                               STRtree(list(walls)))
        return rings.bounds(shapely.Point(5.0, 3.0), 10.0, 10.0, STRtree(line), None)
    assert near()["r"][:2] == (3.0, 5.0)
    assert near(shapely.box(0.0, 1.0, 10.0, 1.5)) == {}
    assert "r" in near(shapely.box(6.0, 1.0, 10.0, 1.5))        # past its end


def test_a_road_and_the_lot_beside_a_groups_ground_sheet_meet_it():
    """RULINGS 2026-12-09l Q1: the ground and the service roads rise to the
    sheet a seated group draws; an unpinned one holds nothing, and a collar
    (another bank) never does."""
    coords = COORDS[:4] + [(12.6, 0.0), (40.0, 0.0), (40.0, 40.0), (12.6, 40.0)]
    sheet = ("building", "building1/p2#sheet", (0, 1, 2, 3))
    fixed = dict.fromkeys(range(4), 90.0)
    road = ("service_road", "small_roads:-4", (4, 5, 6, 7))
    _r, rep, one = _rows(_pm(coords, [sheet, road]), fixed, _none)
    assert sorted(one) == [4, 7] and {h[1] for h in rep["holds"]} == {90.0}
    assert one[4][0].lo < 90.0 < one[4][0].hi
    assert _rows(_pm(coords, [sheet, road]), {})[0] == []
    collar = ("building", "building1#collar", (0, 1, 2, 3))
    assert _rows(_pm(coords, [collar, road]), fixed)[2] == {}
