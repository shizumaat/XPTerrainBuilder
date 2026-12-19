"""The airside checks report only real faults and lose none: a wall's step is
read in the wall's own plan between its own foot and top (``auto_patch_v2.
verify.steps.WallPlans``), along the strip as across it, and a runway-end grade
change is the middle station's height, not the outer two's."""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace as NS

import pytest
from shapely.geometry import LineString, box

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, "tools"), os.path.join(_ROOT, "src"), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_grade as cg  # noqa: E402
from auto_patch_v2.verify import steps  # noqa: E402
from auto_patch_v2.verify.no_step import rate_excess_m  # noqa: E402
from auto_patch_v2.verify.strips import portal_foot_ids  # noqa: E402
from tests.test_rsa_strip_law import _write_patch  # noqa: E402


def _xy(lat, lon):
    return (lon, lat)


def _plan(y0=0.0, y1=4.0, top=110.0, foot=100.0, x1=100.0, **more):
    """A wall ``y0``..``y1`` thick along x, records as the sidecar states them."""
    ring = [[y0, 0.0], [y0, x1], [y1, x1], [y1, 0.0], [y0, 0.0]]
    return {"outline_ll": [ring], "top": [[y1, 0.0, top], [y1, x1, top]],
            "foot": [[y0, 0.0, foot], [y0, x1, foot]], **more}


@pytest.fixture(params=["census", "verify"])
def walls(request):
    cls = cg.DeclaredWallSteps if request.param == "census" else steps.WallSteps
    return lambda *plans: cls([], _xy, list(plans))


# -- the wall's plan, its own foot and top ---------------------------------

def test_a_step_in_the_walls_plan_between_its_foot_and_top_is_the_walls(walls):
    w = walls(_plan())
    assert w.covers((50, -1), 100.0, (50, 5), 110.0)         # across it, foot to top
    assert w.covers((50, 1.5), 108.0, (52, 2.5), 101.0)      # wholly inside its plan
    assert w.covers((50, 5), 110.01, (50, -1), 99.99)        # the written centimetre
    assert walls(_plan(), _plan(top=90.0, foot=80.0)).covers((50, -1), 100.0, (50, 5), 110.0)


def test_what_the_wall_does_not_cover_stays_a_fault(walls):
    w = walls(_plan())
    assert not w.covers((50, -1), 100.0, (50, 5), 110.2)     # ground over the wall's top
    assert not w.covers((50, 1), 116.8, (50, 3), 103.0)      # ... inside its plan too
    assert not w.covers((50, -1), 99.7, (50, 5), 105.0)      # ground under its foot
    assert not w.covers((50, 4.6), 108.0, (50, 8), 102.0)    # a drop beside the plan
    assert not w.covers((100.2, -1), 100.0, (100.2, 5), 110.0)      # past its end
    assert not w.covers((50, 4), 110.0, (50, 9), 102.0)      # only touching the outline
    # a wall that states no level there, or none at all, covers nothing
    none = _plan(foot=None)
    assert not walls(none).covers((50, -1), 100.0, (50, 5), 110.0)
    assert not walls({"outline_ll": _plan()["outline_ll"]}).covers((50, -1), 100.0, (50, 5), 101.0)
    # the opening in a closed wall is ground
    ring = _plan(y1=40.0, holes_ll=[[[4.0, 4.0], [4.0, 96.0], [36.0, 96.0], [36.0, 4.0],
                                     [4.0, 4.0]]])
    assert not walls(ring).covers((50, 18), 101.0, (50, 20), 109.0)


def test_the_level_is_read_at_that_spot(walls):
    p = _plan()
    p["top"] = [[4.0, 0.0, 102.0], [4.0, 100.0, 112.0]]
    assert walls(p).covers((90, -1), 100.0, (90, 5), 111.0)
    assert not walls(p).covers((10, -1), 100.0, (10, 5), 111.0)


@pytest.mark.parametrize("cls", [cg.DeclaredWallSteps, steps.WallSteps])
def test_a_wall_line_covers_a_step_never_a_slope_across_it(cls):
    """The line states a height and no foot or top."""
    w = cls([{"kind": "wall_terrace", "points": [[0.0, 0.0], [0.0, 100.0]], "step_m": 11.0}], _xy)
    assert w.covers((50, -1), 100.0, (50, 1), 104.0)
    assert not w.covers((50, -1), 100.0, (50, 1), 111.5)
    assert w.covers((50, -19), 100.0, (50, 19), 101.3)       # a step reader's: its own bar
    assert not w.covers((50, -19), 100.0, (50, 19), 101.3, steps.STEP_MIN_GRADE)
    assert w.covers((50, -1), 100.0, (50, 1), 104.0, steps.STEP_MIN_GRADE)


def test_the_census_reads_the_plan_inside_one_strip_and_across_two():
    """``adjacent_ground_step``: two nodes inside a wall's footprint."""
    nodes = {"a": (1.5, 50.0), "b": (2.5, 52.0)}

    def rows(za, zb, plan):
        way = NS(ref="adjacent_ground:taxi:F:zone1#1", nids=["a", "b"], elevs=[za, zb], tags={})
        return cg._check_adjacent_ground_steps(
            [way], nodes, _xy, 0.5, 0.5, cg.DeclaredWallSteps([], _xy, [plan]))
    assert rows(108.0, 101.0, _plan()) == []
    assert len(rows(116.8, 103.0, _plan())) == 1
    assert len(rows(108.0, 101.0, _plan(y0=20.0, y1=24.0))) == 1


# -- what the build publishes ----------------------------------------------

def test_a_retaining_wall_publishes_its_foot_and_top():
    from auto_patch_v2.pipeline.wing_wall_joints import retaining_levels

    def to_ll(x, y):
        return (y, x)
    up, low = LineString([(0, 4), (10, 4)]), LineString([(10, 0), (0, 0)])
    wall = NS(upper_face=up, lower_face=low, height_m=6.0, poly=box(0, 0, 10, 4),
              top_profile=((0.0, 110.0), (5.0, None), (10.0, 111.0)), foot_profile=None)
    got = retaining_levels(wall, to_ll)
    assert [r[2] for r in got["top"]] == [110.0, None, 111.0]
    assert [r[2] for r in got["foot"]] == [104.0, None, 105.0]       # its own height under it
    wall.foot_profile = ((0.0, 103.0), (10.0, None))
    assert retaining_levels(wall, to_ll)["foot"] == [[0.0, 10.0, 103.0], [0.0, 0.0, None]]
    wall.top_profile = None
    assert retaining_levels(wall, to_ll) == {}


@pytest.mark.parametrize("hi, stays", [(106.0, False), (106.3, True)])
def test_a_wing_wall_is_declared_at_its_own_foot_and_top(monkeypatch, hi, stays):
    """A wing cut with no ``walls`` (not a ramp's) declared nothing: every
    chord over its wall read as a torn seam."""
    from auto_patch_v2.model.wing_cut import WallLine, WingCut
    from auto_patch_v2.pipeline import ribbon_steps
    from auto_patch_v2.pipeline.wing_wall_joints import wing_wall_joints, wing_walls
    monkeypatch.setattr(ribbon_steps, "_to_ll", lambda pm: lambda x, y: (y, x))
    line = WallLine("w", ((0.0, 0.0), (20.0, 0.0)), ((0.0, 1.0), (20.0, 1.0)), (1.0, 1.0),
                    (6.0, 6.0), (1.0, 1.0))
    pm = NS(wing_cuts=(WingCut("p", "wing_cut:p", (), (line,), floor_z=100.0),),
            faces={}, vertices={})
    assert wing_wall_joints(pm, None) == []
    (rec,) = wing_walls(pm, None, [0.0])
    w = cg.DeclaredWallSteps([], _xy, [rec])
    assert w.covers((10, -2), 101.0, (10, 2), hi) is not stays
    assert wing_walls(pm, None, None) == []


def test_a_deck_seated_wing_stands_at_the_decks_solved_floor(monkeypatch):
    from auto_patch_v2.constraints import wing_cut as W
    from auto_patch_v2.model.wing_cut import WingCut
    cut = WingCut("d", "wing_cut:d", (), (), floor_y=-7.5, tops=(0.2, 0.4),
                  seats=(((0.0, 0.0), (0.0, 5.0)), ((9.0, 0.0),)))
    at = {(0.0, 0.0): 0, (0.0, 5.0): 1, (9.0, 0.0): 2}
    monkeypatch.setattr(W, "_seat_vertex_fn", lambda pm, law, cuts: lambda x, y: at[(x, y)])
    (zero,) = W.floor_zeros(None, None, (cut,), [167.0, 168.0, 168.5])
    assert zero == pytest.approx(0.5 * 167.5 + 0.5 * 168.5 - 0.3 - 7.5)


# -- along the strip -------------------------------------------------------

def _strip(tmp_path, alts, ref=None, plans=()):
    path = _write_patch(tmp_path, alts, step=5.0)
    nodes, ways = cg._parse_osm(path, feature_out={})
    for w in ways:
        if ref and w.role == "graded_strip":
            w.ref = ref
    to_m = cg._ll_to_m_factory(nodes)
    inv = {to_m(*ll): ll for ll in nodes.values()}
    walls = cg.DeclaredWallSteps([], lambda la, lo: (lo, la), plans(inv) if plans else ())
    return (cg._check_strip_longitudinal_grade(ways, nodes, to_m, None, walls)[0],
            cg._check_strip_arc_rate(ways, nodes, to_m, None, walls)[0])


@pytest.mark.parametrize("top, covered", [(104.0, True), (103.0, False)])
def test_along_the_strip_reads_the_wall_it_crosses(tmp_path, top, covered):
    def plans(inv):
        xs = sorted({round(x, 6) for x, _y in inv})
        ys = [y for _x, y in inv]
        strip = sorted({x for x, y in inv if abs(y - max(ys)) < 1.0}
                       - {x for x, y in inv if abs(y - min(ys)) < 1.0})
        assert xs and len(strip) >= 2
        a, b = strip[1] + 1.0, strip[2] - 1.0          # between the two stepped stations
        return [{"outline_ll": [[[-99, a], [99, a], [99, b], [-99, b], [-99, a]]],
                 "top": [[-99, b, top], [99, b, top]], "foot": [[-99, a, 100.0], [99, a, 100.0]]}]
    bare_long, bare_arc = _strip(tmp_path, [100.0, 100.0, 104.0, 104.0])
    assert bare_long and bare_arc
    grade, arc = _strip(tmp_path, [100.0, 100.0, 104.0, 104.0], plans=plans)
    assert (grade == []) is covered and (arc == []) is covered


def test_a_steep_leg_beside_the_wall_still_reads_as_a_change():
    """Only the leg the wall covers is read level."""
    w = cg.DeclaredWallSteps([], _xy, [_plan(y0=1.0, y1=3.0)])
    pts = ((50.0, 0.0), (50.0, 4.0), (50.0, 8.0))
    assert steps.covered_rate(w, pts, (100.0, 110.0, 110.0), (4.0, 4.0), 0.01)
    assert not steps.covered_rate(w, pts, (100.0, 110.0, 112.0), (4.0, 4.0), 0.01)
    assert not steps.covered_rate(w, pts, (100.0, 100.0, 102.0), (4.0, 4.0), 0.01)


def test_only_ground_a_portals_wall_foot_alone_carries_is_skipped(tmp_path):
    assert portal_foot_ids([("portal_foot:a#0", (1, 2, 3)), ("adjacent_ground:x", (3, 4)),
                            (None, (2,))]) == {1}
    alts = [100.0, 100.0, 104.0, 104.0]
    assert _strip(tmp_path, alts, ref="portal_foot:dsf:obj1#0") == ([], [])
    assert all(_strip(tmp_path, alts, ref="adjacent_ground:taxi:F:zone1#1"))


# -- the runway end's grade change -----------------------------------------

def test_a_grade_change_is_the_middle_stations_height():
    # 60 m down an even 5 % and level for 40 m: 5 m between the outer two,
    # the middle 1.2 m off their chord, 1.0 m of it over the allowance
    change, allowed = 0.05, 0.05 - 1.0 * 100.0 / (60.0 * 40.0)
    assert rate_excess_m(change, allowed, 60.0, 40.0) == pytest.approx(1.0)
    assert rate_excess_m(change, 0.0, 60.0, 40.0) == pytest.approx(0.05 * 24.0)


def test_the_runway_end_row_carries_it_and_a_kink_still_reports():
    import inspect

    from auto_patch_v2.verify import strips
    for src in (inspect.getsource(cg._check_runway_end_skirt_edges),
                inspect.getsource(strips.runway_end_skirt)):
        assert "rate_excess_m(change, allowed, dp, dn)" in src
    # the band's road wall forgives by the step between a row's ENDS, never
    # by the middle's height it reports
    joint = {"kind": "wall_terrace", "shapes": [cg.BAND_ROAD_WALL_LABEL], "step_m": 1.0,
             "points": [[-5.0, 5.0], [5.0, 5.0]]}
    v = NS(de_m=0.4, elev_a=100.0, elev_b=102.0, pt_a=(0.0, 0.0), pt_b=(10.0, 0.0))
    assert cg._band_road_walls_forgive([v], [joint], _xy) == [v]
    v.elev_b = 100.9
    assert cg._band_road_walls_forgive([v], [joint], _xy) == []
