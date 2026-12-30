"""The heights on either side of a wall (``constraints/wall_heights``): owner's answers 1B,
2A, 3B, 4B of 2026-12-29/30, on the maps ``test_wall_bodies`` cuts."""
import types

import numpy as np
import pytest
import shapely
from test_wall_bodies import HIGH, LAW, LOW, STRAIGHT, Dem, case, lot, offset, solid

from auto_patch_v2.constraints import wall_heights as wh
from auto_patch_v2.model.constraints import Band, Pin


def planar(walls, faces):
    """The map of ``faces``, as far as the rows read one."""
    ids, out = {}, {}

    def ring(r):
        return tuple(ids.setdefault(p, len(ids)) for p in list(r.coords)[:-1])
    for n, (p, region) in enumerate(faces):
        out[n] = types.SimpleNamespace(role=region.role, ref=region.ref, ring=ring(p.exterior),
                                       holes=[ring(h) for h in p.interiors])
    on = {v: set() for v in ids.values()}
    for n, f in out.items():
        for r in (f.ring, *f.holes):
            for v in r:
                on[v].add(n)
    return types.SimpleNamespace(
        vertices={v: types.SimpleNamespace(xy=p, incident_faces=on[v]) for p, v in ids.items()},
        faces=out, ring_vertices=lambda r: r, walls=walls, authored_shift=None)


def rows(line, *args, ground=None, **kw):
    """``{point: its height}, {point: its ceiling}, the map``."""
    walls, faces, _report = case(line, *args, **kw)
    pm = planar(walls, faces)
    pit = shapely.Polygon([*line, (line[-1][0], -40.0), (line[0][0], -40.0)])
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(
        dem=Dem(pit), authored_ground=ground))
    at = {v: x.xy for v, x in pm.vertices.items()}
    return ({at[r.v]: r.z for r in got if isinstance(r, Pin)},
            {at[r.v]: r.hi for r in got if isinstance(r, Band)}, pm)


def test_open_ground_behind_is_level_to_the_wall_and_never_over_its_top():
    """1B, away from the wall's ends."""
    for top in (HIGH - 1.0, HIGH + 1.0):
        pins, _c, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, top))
        behind = [z for (x, y), z in pins.items() if abs(x) < 22.1 and 0.1 < y < 0.3]
        assert behind and np.allclose(behind, min(top, HIGH), atol=0.02)


def test_open_ground_slopes_down_before_the_walls_end():
    """4B: low where the wall stops, whole twice the drop before it."""
    pins, _c, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0))
    at_wall = {x: z for (x, y), z in pins.items() if 0.1 < y < 0.3}
    assert at_wall[min(at_wall)] == pytest.approx(LOW, abs=0.05)
    assert at_wall[max(at_wall)] == pytest.approx(LOW, abs=0.05)
    start = min(at_wall, key=lambda x: abs(x - (30.0 - 2.0 * (HIGH - LOW))))
    assert abs(start - 20.0) < 0.3 and at_wall[start] == pytest.approx(HIGH, abs=0.2)


def test_pavement_behind_a_wall_comes_down_to_its_top():
    """2A: no height, a ceiling half a metre over the top at the wall alone."""
    pins, ceilings, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH - 1.0), [lot(STRAIGHT)])
    assert not pins
    assert ceilings and all(abs(y - 0.2) < 0.01 for _x, y in ceilings)
    assert np.allclose(list(ceilings.values()), HIGH - 0.5)


def test_an_apron_behind_a_wall_takes_no_height_from_it():
    pins, ceilings, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH - 1.0),
                               [lot(STRAIGHT, role="apron")])
    assert not pins and not ceilings


def test_a_shelf_between_two_walls_is_at_the_front_ones_top():
    """3B."""
    tris = solid(STRAIGHT, 0.2, LOW + 2.5) + solid(offset(STRAIGHT, 2.2), 0.2, HIGH + 1.0)
    pins, _c, _pm = rows(STRAIGHT, tris, [lot(STRAIGHT, 2.6)])
    shelf = [z for (_x, y), z in pins.items() if 0.1 < y < 2.3]
    assert shelf and np.allclose(shelf, LOW + 2.5)


def test_his_ground_between_two_walls_is_no_shelf():
    """KPHX 33.434665,-112.003938: he drew 338.9 between them; 3B is for ground nobody drew."""
    tris = solid(STRAIGHT, 0.2, LOW + 2.5) + solid(offset(STRAIGHT, 2.2), 0.2, HIGH + 1.0)
    his = types.SimpleNamespace(structure=0, polygon=shapely.box(-40, 0, 40, 3),
                                at=lambda xy: np.full(len(xy), LOW + 0.4))
    pins, _c, _pm = rows(STRAIGHT, tris, [lot(STRAIGHT, 2.6)],
                         ground=types.SimpleNamespace(stated=True, ground=lambda: [his]))
    shelf = [z for (_x, y), z in pins.items() if 0.1 < y < 2.3]
    assert shelf and np.allclose(shelf, LOW + 0.4)


def test_pavement_past_a_walls_end_keeps_its_height_there():
    """4B: no floor states a height where the two meet past the end."""
    walls, faces, _r = case(STRAIGHT, solid([(-30, 0), (0.3, 0)], 0.2, HIGH + 1.0),
                            [lot(STRAIGHT, role="service_road")])
    pm = planar(walls, faces)
    kept = [pm.vertices[v].xy for v in wh.kept_at_ends(pm, LAW)]
    assert kept and all(0.0 < x < 4.0 and abs(y) < 0.1 for x, y in kept)
