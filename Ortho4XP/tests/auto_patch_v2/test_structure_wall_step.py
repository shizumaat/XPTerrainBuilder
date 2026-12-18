"""RULINGS 2026-12-18c: a road / pavement row from a structure's floor to a
vertex off it, through the structure's wall face, is bounded at the wall's
height; a row through the mouth, a row of another generator and a row
already looser than the wall stay."""
from types import SimpleNamespace

from shapely.geometry import box

from auto_patch_v2.constraints import structure_wall_step as sws
from auto_patch_v2.law import Law
from auto_patch_v2.model.constraints import ConstraintSet, Diff, Linear, Source

LAW = Law.for_airport("")
#: a wall face along x = 10 (y 0..20) between the floor (x > 10.2) and the
#: ground above (x < 9.8); the mouth is open at y > 20
_FLOOR = frozenset({1, 3, 4})
_XY = {0: (5.0, 10.0), 1: (15.0, 10.0), 2: (5.0, 25.0), 3: (15.0, 25.0), 4: (15.0, 5.0),
       5: (9.8, 0.0), 6: (10.2, 0.0), 7: (5.0, 12.0)}


def _run(rows, monkeypatch):
    wall = (box(9.8, 0.0, 10.2, 20.0), _FLOOR, 5.1)
    monkeypatch.setattr(sws, "_walls", lambda planar, law: [wall])
    faces = {0: SimpleNamespace(role="junction", ring=(7,))}
    planar = SimpleNamespace(vertices={v: SimpleNamespace(xy=p) for v, p in _XY.items()},
                             faces=faces, ring_vertices=lambda r: list(r))
    return sws.structure_wall_step(planar, LAW, ConstraintSet.from_rows(rows))


def test_a_road_pair_through_the_wall_takes_the_walls_height(monkeypatch):
    road = Source("roads", "common.roles longitudinal")
    cs, rep = _run([Diff(0, 1, 0.08, 10.0, road, follows=(0,))], monkeypatch)
    (r,) = cs.diffs
    assert abs(r.cap * r.d - 5.1) < 1e-9 and r.follows == (0,) and r.source is road
    assert rep == {"walls": 1, "bounded": 1}


def test_the_mouth_the_floor_airside_and_a_looser_row_stay(monkeypatch):
    rows = [Diff(2, 3, 0.08, 10.0, Source("roads", "x")),          # through the mouth
            Diff(1, 4, 0.08, 5.0, Source("roads", "x")),           # floor to floor
            Diff(0, 1, 0.08, 10.0, Source("junction_mesh", "x")),  # airside is king
            Diff(0, 1, 0.9, 10.0, Source("roads", "x")),           # already 9 m
            Diff(7, 1, 0.08, 10.0, Source("roads", "x"))]          # an airside end
    cs, rep = _run(rows, monkeypatch)
    assert cs.diffs == tuple(rows) and rep["bounded"] == 0


def test_a_linear_row_through_the_wall_is_widened_to_the_wall(monkeypatch):
    r = Linear(((0, 1.0), (1, -1.0)), -0.2, 0.2, Source("pavement_ceiling", "x"))
    cs, rep = _run([r], monkeypatch)
    (got,) = cs.linears
    assert (got.lo, got.hi) == (-5.1, 5.1) and rep["bounded"] == 1
