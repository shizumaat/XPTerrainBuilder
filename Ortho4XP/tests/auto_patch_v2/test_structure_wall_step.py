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


def test_no_row_is_held_across_the_authors_wall():
    """A wall of a model through one apron (x 9.5..10.5,
    y 0..20): the rows measured straight across it go, whoever minted them;
    a row round its end, along its edge, over a deck, measured on a route or
    of a building pad stays."""
    xy = {0: (9.5, 0.0), 1: (10.5, 0.0), 2: (10.5, 20.0), 3: (9.5, 20.0),
          4: (5.0, 10.0), 5: (15.0, 10.0), 6: (5.0, 25.0), 7: (15.0, 25.0),
          8: (5.0, 2.0), 9: (15.0, 2.0), 10: (9.5, 10.0)}
    band = SimpleNamespace(role="retaining_wall", ref="wall_body#2",
                           ring=(0, 1, 2, 3), holes=())
    deck = SimpleNamespace(polygon=box(0.0, 0.0, 20.0, 4.0))
    planar = SimpleNamespace(
        vertices={v: SimpleNamespace(xy=p) for v, p in xy.items()}, faces={0: band},
        ring_vertices=lambda r: list(r),
        authored_ground=SimpleNamespace(of=lambda _k: [deck]))
    apron, pads = Source("apron", "x"), Source("pads", "x")
    across = [Diff(4, 5, 0.01, 10.0, apron), Diff(10, 5, 0.05, 5.5, Source("no_step", "x")),
              Linear(((4, 1.0), (5, -0.5), (7, -0.5)), -0.1, 0.1, apron)]
    kept = [Diff(6, 7, 0.01, 10.0, apron), Diff(0, 3, 0.01, 20.0, apron),
            Diff(2, 3, 0.05, 1.0, apron), Diff(8, 9, 0.01, 10.0, apron),
            Diff(4, 5, 0.01, 40.0, Source("no_step", "x")), Diff(4, 5, 0.0, 10.0, pads)]
    counts = {}
    assert sws.authored_wall_release([*across, *kept], planar, counts) == kept
    assert counts == {"authored_wall_released": 3, "authored_pair_withdrawn": 0}
    # the readers of the surface ask the same function, from the sidecar's ring
    (ref, plan), = sws.author_wall_bands(planar)
    pairs, spans = [[xy[r.a], xy[r.b]] for r in across[:2] + kept], [
        r.d for r in across[:2] + kept]
    for records, seen in (([{"resource": ref, "outline_ll": [list(plan.exterior.coords)]}], 3),
                          ([{"resource": "a_pack_wall.obj", "outline_ll": [
                              list(plan.exterior.coords)]}], 0), ([], 0)):
        walls = sws.AuthorWalls.published(records, lambda a, b: (a, b))
        # (the pad's own row crosses it too: the readers leave a pad's out)
        assert walls.across(pairs, spans).sum() == seen
    planar.faces = {}
    assert sws.authored_wall_release(across, planar, {}) == across
    # his ramp is his, however steep: no row between two of his heights, none
    # of a face of his; what leads on from it is ours and is held
    ours = Source("roads", "x", ("face:3", "small_roads:-1"))
    his = [Diff(4, 5, 0.1, 10.0, ours),
           Diff(4, 7, 0.1, 10.0, Source("roads", "x", ("face:4", "object_floor:ag1.16#2")))]
    on = [Diff(4, 7, 0.1, 10.0, ours)]
    assert sws.authored_wall_release([*his, *on], planar, counts, {4, 5}) == on
    assert counts["authored_pair_withdrawn"] == 2
    # with no ground of the pack's own (and no deck of it) a wall parts its sides all the same
    planar.faces, planar.authored_ground = {0: band}, None
    assert sws.authored_wall_release([*across, *kept], planar, {}) == [
        r for r in kept if r is not kept[3]]
    # and from its front to its back round its end face (KBIL 45.802252,-108.539331)
    import numpy as np
    from auto_patch_v2.planar.wall_bodies import WallBodies
    planar.walls = SimpleNamespace(toward=np.array([[1.0, 0.0]]), behind=lambda q: (
        np.zeros(len(q), int), q[:, 0] > 10.0),
        end_bars=lambda pm: WallBodies.end_bars(pm.walls, pm))
    assert sws.authored_wall_release([*across, *kept], planar, {}) == [
        r for r in kept if r not in (kept[2], kept[3])]
