"""#1139 twin: a pack retaining wall splits the adjacent ground
(``constraints/wall_zone``)."""
from __future__ import annotations


import pytest
from auto_patch_v2.constraints import wall_zone as wz
from auto_patch_v2.model.constraints import Linear, Source
from shapely.geometry import box

SRC = Source("zones", "zones.adjacent_ground (2026-08-01)", ())
# a 5 m wall along x = -2 .. 0 (reach 20 m, smear 5 m); upper side west
WALL = wz.RetainingLine(box(-2.0, 0.0, 0.0, 100.0), 20.0, 5.0,
                        {100: "upper", 101: "lower"})
XY = {100: (-12.0, 50.0), 101: (25.0, 50.0)}


def _row(g, feet, lo=-0.6, hi=-0.2):
    return Linear(((g, 1.0), *((v, -w) for v, w in feet)), lo, hi, SRC, follows=g)


def _split(r, xy, pave=None, refs=None):
    refs = refs or {}
    return wz.split(r, {**XY, **xy}, [WALL], lambda v: refs.get(v, frozenset()),
                    lambda _r: pave)


def test_an_overhanging_edge_releases_its_zone():
    # the pavement runs 3 m past the wall's face; the zone beyond is below
    pave = box(-30.0, 0.0, 3.0, 100.0)
    side, _ = _split(_row(1, [(2, 1.0)]), {1: (10.0, 50.0), 2: (3.0, 50.0)}, pave)
    assert side == "beyond"


def test_a_wall_under_the_far_edge_keeps_the_upper_zone():
    # the same pavement's WEST zone stands on the upper side: kept as it is
    pave = box(-5.0, 0.0, 10.0, 100.0)
    r = _row(1, [(2, 1.0)])
    side, kept = _split(r, {1: (-10.0, 50.0), 2: (-5.0, 50.0)}, pave)
    assert side is None and kept is r


def test_ground_between_the_pavement_and_the_wall_is_flat():
    # the wall AT the pavement edge (4 m out, within BEHIND_SHARE x reach)
    pave = box(-16.0, 0.0, -6.0, 100.0)
    side, kept = _split(_row(1, [(2, 1.0)]), {1: (-4.0, 50.0), 2: (-6.0, 50.0)}, pave)
    assert side == "before" and kept.lo == 0.0 and kept.hi == 0.0


def test_a_wall_far_from_the_pavement_keeps_the_band_law():
    # #1633 round 3 spec §3 (2): 28 m out the wall is met by the band's own
    # law (the band stops short of it in ``planar/zones``), never a plane
    pave = box(-40.0, 0.0, -30.0, 100.0)
    r = _row(1, [(2, 1.0)])
    side, kept = _split(r, {1: (-10.0, 50.0), 2: (-30.0, 50.0)}, pave)
    assert side is None and kept is r


def test_the_lower_side_runs_flat_to_the_foot_from_afar():
    # ...while below the wall (east, the lower side) the ground between a
    # far pavement and the wall's foot stays one plane (#1600's "front")
    pave = box(30.0, 0.0, 40.0, 100.0)
    side, kept = _split(_row(1, [(2, 1.0)]), {1: (10.0, 50.0), 2: (30.0, 50.0)}, pave)
    assert side == "before" and kept.lo == 0.0 and kept.hi == 0.0


def test_a_floor_only_row_never_becomes_the_plane():
    pave = box(-40.0, 0.0, -30.0, 100.0)
    r = _row(1, [(2, 1.0)], lo=None, hi=-0.2)
    side, kept = _split(r, {1: (-10.0, 50.0), 2: (-30.0, 50.0)}, pave)
    assert side is None and kept is r


def test_a_blended_foot_below_the_wall_is_dropped():
    # feet: a taxiway edge west (same side) and a pad rim east, below the wall
    xy = {1: (-4.0, 50.0), 2: (-6.0, 50.0), 3: (8.0, 50.0)}
    r = _row(1, [(2, 0.5), (3, 0.5)])
    side, kept = _split(r, xy, box(-16.0, 0.0, -6.0, 100.0),
                        {2: frozenset({"pav14"}), 3: frozenset()})
    assert side == "before"
    assert [v for v, _c in kept.terms] == [1, 2]
    assert abs(sum(c for _v, c in kept.terms)) < 1e-9


def test_a_pavement_straddling_the_wall_releases_the_ground_past_it():
    xy = {1: (10.0, 50.0), 2: (5.0, 50.0), 3: (-6.0, 50.0)}
    r = _row(1, [(2, 0.5), (3, 0.5)])
    side, _ = _split(r, xy, box(-30.0, 0.0, 5.0, 100.0),
                     {2: frozenset({"pav14"}), 3: frozenset({"pav14"})})
    assert side == "beyond"


def test_the_lower_level_runs_flat_to_the_foot():
    # the DEM smears the step 2 m out; the level there is the ground past it
    xy = {1: (2.0, 50.0), 2: (9.0, 50.0), 3: (-4.0, 50.0)}
    out = wz.foot_ground({1: 298.0, 2: 290.0, 3: 301.0}, xy, [WALL])
    assert out[1] == 290.0 and out[2] == 290.0
    assert out[3] == 301.0          # nothing past the smear on its side


def test_the_ground_beside_a_wall_goes_on_to_its_face():
    """Owner 2026-12-23: flush on either side.  The pavement's edge runs 4 m
    off the upper face, a road's 6 m off the lower: a vertex on a face is tied to
    the ground on its own side, between that ground's own vertices."""
    import shapely
    from auto_patch_v2.constraints.wall_heights import _carry as carried
    wall = shapely.STRtree([shapely.box(0.0, 0.0, 1.0, 40.0)])
    ends = [(1, 2), (3, 4)]
    edges = shapely.STRtree(shapely.linestrings([[(-4.0, 0.0), (-4.0, 40.0)],
                                                 [(7.0, 0.0), (7.0, 40.0)]]))
    up = carried(9, (0.0, 10.0), wall, ends, edges, 20.0, "src")
    assert dict(up.terms) == {9: 1.0, 1: -0.75, 2: -0.25} and (up.lo, up.hi) == (0.0, 0.0)
    low = carried(9, (1.2, 40.0 - 1e-3), wall, ends, edges, 20.0, "src")
    assert dict(low.terms)[4] == pytest.approx(-1.0, abs=1e-3) and low.follows == 9
    # (off the wall's very end it is the point in the vertex's own strip that sees its side)
    assert carried(9, (-30.0, 10.0), wall, ends, edges, 20.0, "src") is None
