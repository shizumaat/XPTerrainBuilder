"""The ground at a pack's walls where nobody drew any (owner 2026-12-29 22:24Z, his
answers "3B" and "4B" on the wall heights): between two close walls it stands at the
FRONT wall's top, and before a wall's open end it has come down to the low side's.

Made-up walls 0.5 m thick along y = 0..60 over an apron, carried through the readers the
build runs: the two sides, the strips, the rows between the stages, and the heights those
rows give."""
from __future__ import annotations

from types import SimpleNamespace as N

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport.road_ramp import wall_pieces, wall_terraces
from auto_patch_v2.airport.wall_class import WallComponent
from auto_patch_v2.airport.wall_sides import SideGround, sides_on_ground
from auto_patch_v2.constraints import road_ramp as RR
from auto_patch_v2.law import Law
from auto_patch_v2.model.constraints import ConstraintSet
from auto_patch_v2.planar.wall_slope import wall_slopes

LAW = Law.for_airport("TEST")
LOW, HIGH = 10.0, 16.0


def _wall(x, top, y0=0.0, y1=60.0, foot=LOW):
    return WallComponent((shapely.box(x, y0, x + 0.5, y1),), top - foot, f"w{x:g}", 0,
                         top_y=top - foot, seat_z=foot)


def _survey(x0, x1, ends=False):
    """``LOW`` west of ``x0``, ``HIGH`` east of ``x1``, the step smeared between; ``ends``:
    the low ground lies round both ends of the walls."""
    def z_many(x, y):
        z = LOW + (HIGH - LOW) * np.clip((np.asarray(x, float) - x0) / (x1 - x0), 0.0, 1.0)
        return np.where((np.asarray(y) < 0.0) | (np.asarray(y) > 60.0), LOW, z) if ends else z
    return N(z_many=z_many)


def _graded(walls, cells, dem, stated=False):
    """``(the walls that hold ground, [(x, y, height)] of their strips, those strips)``:
    ``cells`` ``(role, plan, its height)``."""
    held, _rows = sides_on_ground(walls, [SideGround(
        "airside" if role == "apron" else "road", g, None if role == "apron" else (
            lambda p, z=z: np.full(len(np.atleast_2d(p)), z))) for role, g, z in cells],
        dem, 0.5, 1.0)
    plans = [g for _r, g, _z in cells]
    strips = wall_slopes(held, [], plans, 1.0, 0.02, weld=[
        g for r, g, _z in cells if r == "apron"], step_m=1.0)
    at, xy, faces, levels = {}, {}, {}, {}
    for f, (role, ref, g, z) in enumerate([
            *((r, r, g, z) for r, g, z in cells), *(("graded_strip", r, g, None)
                                                   for r, g in strips)]):
        ring = []
        for p in g.exterior.coords[:-1]:
            v = at.setdefault(tuple(np.round(p, 3)), len(at))
            xy[v] = p
            ring.append(v)
            if z is not None:
                levels[v] = z
        faces[f] = N(role=role, ref=ref, ring=tuple(ring), holes=(), side="airside",
                     road_by_proportions=False)
    pm = N(faces=faces, edges={}, structures=(), ring_vertices=lambda r: r,
           authored_ground=N(stated=stated), vertices={v: N(
               xy=p, dem_z=float(dem.z_many(*p)), incident_faces=tuple(
                   f for f, q in faces.items() if v in q.ring)) for v, p in xy.items()})
    pm.road_terrace = {"wall": wall_terraces(pm, LAW, wall_pieces(
        N(retaining_walls=held, partition=None)), {}, 20.0)}
    cs, _rep = RR.wall_release(pm, LAW, ConstraintSet(), levels)
    z = dict(levels)
    z.update({b.v: b.lo for b in cs.bands})
    for r in cs.linears:
        z[r.follows] = r.lo - sum(c * levels[u] for u, c in r.terms if u != r.follows)
    return held, [(*xy[v], z[v]) for v in sorted(z) if v not in levels], strips


APRON = ("apron", shapely.segmentize(shapely.box(0.0, -10.0, 38.0, 70.0), 10.0), LOW)


def _between(got, x0, x1):
    return [z for x, y, z in got if x0 <= x <= x1 and 7.0 < y < 53.0]


@pytest.mark.parametrize("stated", [False, True])
def test_the_ground_between_two_close_walls_stands_at_the_front_walls_top(stated):
    """3B: a terrace 4 m wide between a wall to 13 m and one to 16 m."""
    walls = (_wall(40.0, 13.0), _wall(45.0, HIGH, foot=13.0))
    held, got, strips = _graded(walls, [APRON], _survey(37.0, 49.0), stated)
    assert sorted(w.resource for w in held) == ["w40", "w45"]
    shelf = _between(got, 40.6, 45.1)
    assert shelf and shelf == pytest.approx([13.0] * len(shelf), abs=0.01)
    assert _between(got, 0.0, 40.1) == pytest.approx([LOW] * len(_between(got, 0.0, 40.1)))
    top = _between(got, 45.6, 60.0)
    assert top and min(top) > 15.0
    # (no strip lies on both sides of a wall, and the two sides share no point)
    assert not any(g.intersection(shapely.box(x + 0.1, 0.0, x + 0.4, 60.0)).area > 0.1
                   for _r, g in strips for x in (40.0, 45.0))


def test_it_goes_with_the_apron_as_solved():
    """The apron solved 0.4 m off the survey takes the terrace with it: the wall's height
    is what the rows hold."""
    walls = (_wall(40.0, 13.0), _wall(45.0, HIGH, foot=13.0))
    _h, got, _s = _graded(walls, [(*APRON[:2], LOW - 0.4)], _survey(37.0, 49.0))
    assert set(np.round(_between(got, 40.6, 45.1), 2)) == {12.6}
    assert set(np.round(_between(got, 45.6, 46.4), 2)) == {HIGH - 0.4}


@pytest.mark.parametrize("why, walls, cells", [
    ("a road between them keeps its height", ((40.0, 13.0), (45.0, HIGH)),
     [("service_road", shapely.box(41.5, -10.0, 44.0, 70.0), 11.0)]),
    ("two walls of one height", ((40.0, HIGH), (45.0, HIGH)), []),
    ("the survey reads between them", ((40.0, 13.0), (52.0, HIGH)), [])])
def test_elsewhere_the_ground_between_two_walls_is_as_it_was(why, walls, cells):
    held, _got, _s = _graded([_wall(x, z) for x, z in walls], [APRON, *cells],
                             _survey(37.0, 49.0))
    assert held and all(w.terrace is None for w in held), why


def test_a_ramp_down_between_two_walls_is_no_terrace():
    """The ground outside both is up at their tops, the ground between them down."""
    def z_many(x, y):
        x = np.asarray(x, float)
        return np.where((x > 40.0) & (x < 45.5), LOW, np.where(x < 42.0, 13.0, HIGH))
    held, _rows = sides_on_ground((_wall(40.0, 13.0), _wall(45.0, HIGH)), [], N(z_many=z_many),
                                  0.5, 1.0)
    assert all(w.terrace is None for w in held)


def test_two_walls_with_no_room_between_them_have_each_its_own_ground():
    """0.4 m apart, of different heights (owner 2026-12-29 23:28Z): the low side is graded to
    the lower wall, the high side to the higher, and no strip lies between or over them."""
    walls = (_wall(40.0, 13.0), _wall(40.9, HIGH, foot=13.0))
    held, got, strips = _graded(walls, [APRON], _survey(37.0, 47.0))
    assert len(held) == 2
    assert not any(g.intersection(shapely.box(40.0, 0.0, 41.4, 60.0)).area > 0.1
                   for _r, g in strips)
    assert _between(got, 0.0, 40.1) and max(_between(got, 0.0, 40.1)) == pytest.approx(LOW)
    assert set(np.round(_between(got, 41.4, 42.4), 2)) == {HIGH}


def _behind(got, x=41.0):
    """``{y: height}`` of the ground along the back of the wall."""
    return {round(y, 1): float(z) for px, y, z in got if abs(px - x) < 0.1}


@pytest.mark.parametrize("stated", [False, True])
def test_the_high_ground_has_come_down_where_a_wall_ends(stated):
    """4B: 6 m of drop, so the slope is 12 m long before either end of 60 m of wall."""
    held, got, _s = _graded((_wall(40.0, HIGH),), [APRON], _survey(37.0, 44.0, ends=True), stated)
    back = _behind(got)
    assert back[0.0] == back[60.0] == pytest.approx(LOW)
    assert back[5.0] == pytest.approx(LOW + 2.5) and back[55.0] == pytest.approx(LOW + 2.5)
    assert all(back[y] > 15.0 for y in back if 12.0 <= y <= 48.0)
    assert set(_between(got, 37.9, 40.1)) == {LOW}
    assert held[0].ends == ((0.0, 12.0, 0.0), (60.0, 12.0, 0.0))


@pytest.mark.parametrize("why, walls, cells, own, round_it, open_", [
    ("the wall runs into the hill", [(0.0, 60.0)], [], None, False, 0),
    ("another wall goes on from it", [(0.0, 60.0), (60.3, 100.0)], [], None, True, 1),
    ("a building stands there", [(0.0, 60.0)], [], (39.0, 60.2, 60.0, 90.0), True, 1),
    ("an apron runs to its end", [(0.0, 60.0)], [("apron", (45.0, 30.0, 70.0, 60.0), HIGH)],
     None, True, 1),
    ("a road runs to its end", [(0.0, 60.0)], [("service_road", (42.0, 30.0, 47.0, 60.0), HIGH)],
     None, True, 1),
    ("an apron farther off than the slope is long", [(0.0, 60.0)],
     [("apron", (54.0, 0.0, 70.0, 60.0), HIGH)], None, True, 2)])
def test_only_an_open_end_with_nothing_behind_it_has_the_slope(
        why, walls, cells, own, round_it, open_):
    dem = _survey(37.0, 44.0, ends=round_it)
    if "hill" in why:
        dem = N(z_many=lambda x, y: np.where((np.asarray(y) < 0.0) | (np.asarray(y) > 60.0),
                                             HIGH, _survey(37.0, 44.0).z_many(x, y)))
    ground = [SideGround("airside", APRON[1])] + [SideGround(
        "airside" if r == "apron" else "road", shapely.box(*g), None if r == "apron" else (
            lambda p: np.full(len(np.atleast_2d(p)), HIGH))) for r, g, _z in cells]
    if own:
        ground.append(SideGround("author", shapely.box(*own),
                                 lambda p: np.full(len(np.atleast_2d(p)), LOW), True))
    held, _rows = sides_on_ground([_wall(40.0, HIGH, *y) for y in walls], ground, dem, 0.5, 1.0)
    assert len(held[0].ends) == open_, why


def test_where_the_slope_goes_on_past_the_end_the_ground_comes_down_to_it():
    """The survey past the end is half way up: the ground behind ends there, no pit."""
    held, got, _s = _graded((_wall(40.0, HIGH),), [APRON], _survey(37.0, 44.0))
    (at, run, left), _other = held[0].ends
    past = float(_survey(37.0, 44.0).z_many(40.5, -3.0))
    assert (at, run) == (0.0, pytest.approx(2.0 * (HIGH - past)))
    assert _behind(got)[0.0] == pytest.approx(past, abs=0.01) and 0.4 < left < 0.6


def test_pavement_that_runs_to_a_walls_end_keeps_its_height():
    road = ("service_road", shapely.segmentize(shapely.box(41.0, 0.0, 47.0, 60.0), 10.0), HIGH)
    _h, got, strips = _graded((_wall(40.0, HIGH),), [APRON, road], _survey(37.0, 44.0, ends=True))
    assert not any(g.bounds[0] > 40.4 and g.intersection(road[1]).area > 0.1 for _r, g in strips)
    assert all(z >= HIGH - 0.01 for x, y, z in got if 40.6 < x < 47.0 and 0.0 <= y <= 60.0)


def test_a_short_wall_holds_its_height_along_the_middle_of_it():
    held, got, _s = _graded((_wall(40.0, HIGH, 20.0, 35.0),), [APRON],
                            N(z_many=lambda x, y: np.where(
                                (np.asarray(y) < 20.0) | (np.asarray(y) > 35.0), LOW,
                                _survey(37.0, 44.0).z_many(x, y))))
    assert held[0].ends == ((0.0, 5.0, 0.0), (15.0, 5.0, 0.0))
    back = _behind(got)
    assert back[20.0] == back[35.0] == pytest.approx(LOW)
    assert max(back.values()) == pytest.approx(HIGH)


def test_the_ground_between_two_walls_comes_down_with_them():
    walls = (_wall(40.0, 13.0), _wall(45.0, HIGH, foot=13.0))
    _h, got, _s = _graded(walls, [APRON], _survey(37.0, 49.0, ends=True))
    for x in (41.0, 45.0, 46.0):
        back = _behind(got, x)
        assert back[0.0] == back[60.0] == pytest.approx(LOW), x
    assert max(_behind(got, 45.0).values()) == pytest.approx(13.0)
    assert max(_behind(got, 46.0).values()) == pytest.approx(HIGH)


def test_the_share_of_its_height_a_wall_holds():
    from auto_patch_v2.model.wall_reach import end_share
    ends = ((0.0, 12.0, 0.0), (60.0, 4.0, 0.5))
    assert [end_share(ends, s) for s in (0.0, 6.0, 12.0, 30.0, 58.0, 60.0)] == [
        0.0, 0.5, 1.0, 1.0, 0.75, 0.5]
    assert end_share((), 0.0) == 1.0


def test_a_wall_is_seated_by_the_ground_it_holds_not_by_its_slopes(monkeypatch):
    """Of 15 m of wall two thirds are slope: its top stands at the middle's ground."""
    from auto_patch_v2.constraints import authored_ground as CG
    wall = _wall(40.0, HIGH, 20.0, 35.0)
    held, _rows = sides_on_ground((wall,), [SideGround("airside", APRON[1])], N(
        z_many=lambda x, y: np.where((np.asarray(y) < 20.0) | (np.asarray(y) > 35.0), LOW,
                                     _survey(37.0, 44.0).z_many(x, y))), 0.5, 1.0)
    monkeypatch.setattr(CG, "_ours", lambda _pm, _z, xy, _dem: LOW + 6.0 * np.clip(
        np.minimum(xy[:, 1] - 20.0, 35.0 - xy[:, 1]) / 5.0, 0.0, 1.0))
    placed = N(name=wall.resource, z=wall.seat_z, xy=(40.2, 27.0), size=20.0, over=np.inf,
               group=1, agl=0.0)
    got = CG._walls_stood(None, N(retaining=held, stood=(wall,), placed=(placed,)), None, None,
                          [LOW])
    assert got == {1: [pytest.approx(0.0)]}
