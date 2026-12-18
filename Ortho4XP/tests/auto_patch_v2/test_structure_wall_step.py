"""RULINGS 2026-12-18c: a road / pavement row through a structure's own wall
face is bounded at the wall's height; a row through the mouth, a row of the
structure's own generator and a row already looser than the wall stay."""
from types import SimpleNamespace

from shapely.geometry import box

from auto_patch_v2.constraints import structure_wall_step as sws
from auto_patch_v2.model.constraints import ConstraintSet, Diff, Linear, Source


def _planar():
    # a wall face along x = 10 (y 0..20); the mouth is open at y > 20
    xy = {0: (5.0, 10.0), 1: (15.0, 10.0), 2: (5.0, 25.0), 3: (15.0, 25.0)}
    return SimpleNamespace(vertices={v: SimpleNamespace(xy=p) for v, p in xy.items()})


def _run(rows, monkeypatch):
    monkeypatch.setattr(sws, "_walls", lambda planar, law: [(box(9.8, 0.0, 10.2, 20.0), 5.1)])
    return sws.structure_wall_step(_planar(), None, ConstraintSet.from_rows(rows))


def test_a_road_pair_through_the_wall_takes_the_walls_height(monkeypatch):
    road = Source("roads", "common.roles longitudinal")
    cs, rep = _run([Diff(0, 1, 0.08, 10.0, road, follows=(0,))], monkeypatch)
    (r,) = cs.diffs
    assert abs(r.cap * r.d - 5.1) < 1e-9 and r.follows == (0,) and r.source is road
    assert rep == {"walls": 1, "bounded": 1}


def test_the_mouth_the_structure_and_a_looser_row_stay(monkeypatch):
    rows = [Diff(2, 3, 0.08, 10.0, Source("roads", "x")),          # through the mouth
            Diff(0, 1, 0.08, 10.0, Source("structures", "x")),     # the wall's own law
            Diff(0, 1, 0.9, 10.0, Source("roads", "x"))]           # already 9 m
    cs, rep = _run(rows, monkeypatch)
    assert cs.diffs == tuple(rows) and rep["bounded"] == 0


def test_a_linear_row_through_the_wall_is_widened_to_the_wall(monkeypatch):
    r = Linear(((0, 1.0), (1, -1.0)), -0.2, 0.2, Source("pavement_ceiling", "x"))
    cs, rep = _run([r], monkeypatch)
    (got,) = cs.linears
    assert (got.lo, got.hi) == (-5.1, 5.1) and rep["bounded"] == 1
