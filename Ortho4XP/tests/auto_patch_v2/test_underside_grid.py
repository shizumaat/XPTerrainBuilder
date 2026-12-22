"""The map of undersides where a pack's author shaped no ground (owner RULINGS
2026-12-21c): made-up models in made-up dumps."""
from __future__ import annotations

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport.authored_ground import FREE_PAD, buildings
from auto_patch_v2.airport.underside_grid import undersides_of, with_pads
from auto_patch_v2.geom.authored_ground import Ground, Shape


def model(path, *slabs, lod=None):
    """An OBJ8 of level slabs ``(x0, z0, x1, z1, y)`` with walls from each down
    to ``y`` 0 where a sixth value asks for them."""
    v, idx = [], []

    def quad(a, b, c, d):
        k = len(v)
        v.extend((a, b, c, d))
        idx.extend((k, k + 1, k + 2, k, k + 2, k + 3))
    for x0, z0, x1, z1, y, *walls in slabs:
        quad((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))       # seen from above
        if walls:
            for (a, b), (c, d) in (((x0, z0), (x1, z0)), ((x1, z0), (x1, z1)),
                                   ((x1, z1), (x0, z1)), ((x0, z1), (x0, z0))):
                quad((a, y, b), (c, y, d), (c, 0.0, d), (a, 0.0, b))
    lines = ["I", "800", "OBJ", "", f"POINT_COUNTS {len(v)} 0 0 {len(idx)}"]
    lines += [f"VT {x} {y} {z} 0 1 0 0 0" for x, y, z in v]
    lines += [f"IDX {i}" for i in idx]
    if lod:
        lines.append(f"ATTR_LOD {lod} 9000")
    lines.append(f"TRIS 0 {len(idx)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def areas(tmp_path, rows, ground=None, **models):
    for name, slabs in models.items():
        model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    dump = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT {names.index(n)} {e} {no} 0" if over is None else
        f"OBJECT_AGL {names.index(n)} {e} {no} {over} 0" for n, e, no, over in rows])
    ground = ground or Ground("", "", "", (), {}, outlines=())
    return ground, undersides_of(str(tmp_path), [dump], ground, lambda lon, lat: (lon, lat))


HALL = [(0, 0, 40, 20, 8.0, "walls")]
ROAD = [(0, 0, 60, 10, 0.0)]


class Dem:
    def z_many(self, x, y):
        return 100.0 + 0.0 * np.asarray(x)


def test_a_hall_stands_on_one_level_and_a_deck_beside_it_holds_the_ground_down(tmp_path):
    """The hall's walls stand on the level and are filled; the deck at 6 m
    touching it is the same area; a road 30 m off is another."""
    g, got = areas(tmp_path, [("hall", 0, 0, None), ("deck", 40, 0, 6.0), ("road", 0, 40, None)],
                   hall=HALL, deck=ROAD, road=ROAD)
    assert len(got) == 2
    hall = max(got, key=lambda a: len(a.origins))
    assert len(hall.origins) == 2
    assert hall.stands.area == pytest.approx(800.0, rel=0.15)
    under = {round(h): p.area for h, p in hall.over if p.area > 20.0}
    assert under[6] == pytest.approx(600.0, rel=0.15)
    flat = with_pads(g, got, Dem())
    pads = flat.of("pad")
    assert len(pads) == 2 and not flat.added and not flat.ground()      # building pads of ours
    assert [b.source for b in buildings(flat, [])] == [FREE_PAD] * 2
    assert flat.limits() == ()                              # nothing of ours is near it

    class Hill:
        def z_many(self, x, y):
            return np.where((np.asarray(x) > 45.0) & (np.asarray(y) < 20.0), 107.0, 100.0)
    assert min(s.z2[0] for s in with_pads(g, got, Hill()).limits()) == pytest.approx(106.0)


def test_a_sunken_road_is_kept_clear_and_a_cellar_under_a_floor_is_not_dug(tmp_path):
    g, got = areas(tmp_path, [("cut", 0, 0, None), ("house", 0, 60, None)],
                   cut=[(0, 0, 60, 10, -3.0)], house=[(0, 0, 30, 20, 0.0), (0, 0, 30, 20, -3.0)])
    low = {round(h) for a in got for h, p in a.over if p.area > 20.0}
    assert low == {-3}
    assert sum(p.area for a in got for h, p in a.over if h < -1) == pytest.approx(600.0, rel=0.2)


def test_only_large_models_off_the_author_s_ground_are_read(tmp_path):
    """A model whose origin is on his ground, one narrower than 8 m, a stand-in
    for afar and a row at a fixed height are none of this map."""
    his = Ground("", "", "", (Shape("pad", 0, 0, ((-5, -5), (5, -5), (5, 5), (-5, 5)),
                                    (90.0,) * 4),), {}, outlines=())
    model(tmp_path / "far.obj", *HALL, lod=500)
    names = {"hall": HALL, "hut": [(0, 0, 5, 5, 3.0, "walls")]}
    assert areas(tmp_path, [("hall", 0, 0, None), ("hut", 90, 0, None)], his, **names)[1] == ()
    dump = "OBJECT_DEF far.obj\nOBJECT_DEF hall.obj\nOBJECT 0 200 0 0\nOBJECT_MSL 1 300 0 95 0"
    assert undersides_of(str(tmp_path), [dump], his, lambda a, b: (a, b)) == ()


def test_an_area_beside_the_author_s_ground_stands_at_it_and_moves_with_him(tmp_path):
    his = Ground("", "", "", (Shape("pad", 7, 0, ((41, -30), (90, -30), (90, 10), (41, 10)),
                                    (90.0,) * 4),), {}, outlines=())
    g, got = areas(tmp_path, [("hall", 0, 0, None)], his, hall=HALL)
    g = with_pads(g, got, Dem())
    (pad,) = [s for s in g.ground() if s.n in g.added]
    assert (pad.structure, pad.z[0]) == (7, 90.0)
    assert shapely.Polygon(pad.pts).contains(shapely.Point(0.0, 0.0))        # its origin
