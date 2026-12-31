"""The ground at a pack's walls where nobody drew any (owner 2026-12-29 22:24Z, his
answers "3B" and "4B" on the wall heights): between two close walls it stands at the
FRONT wall's top.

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
    return [z for x, y, z in got if x0 <= x <= x1 and 1.0 < y < 59.0]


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
