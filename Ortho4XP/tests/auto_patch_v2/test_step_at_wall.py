"""Twin for the step drawn at the walls of the pack's models (#2356; owner RULINGS
2026-12-24b; ``emit/wall_rim_out.StepAtWall`` over ``Ground.walls``, read by
``geom/cut_lines.strip_faces``): a wall that is part of a larger model, a wall's end, a
corner, three levels, and a wall with aircraft pavement over it."""
from __future__ import annotations

import dataclasses as dc
import math
from types import SimpleNamespace as NS

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.emit import wall_weld as WW
from auto_patch_v2.emit.ring_fold import ring_folds
from auto_patch_v2.emit.surface import (
    GradedSurface,
    SurfaceBreakline,
    SurfaceFace,
    SurfaceVertex,
)
from auto_patch_v2.geom.dsf_cell import cell_diagonal_m
from auto_patch_v2.law import Law
from auto_patch_v2.model.frame import Frame
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

LAW, FRAME = Law.for_airport("XXXX"), Frame("XXXX", (45.41, 7.41), 11)
S = cell_diagonal_m(45.41)
TO_XY, TO_LL = FRAME.transformers()


def _surface(faces, rims):
    """``faces``: ``(role, ref, polygon, height)``; ``rims``: ``(ref, points, height)``."""
    ids, verts = {}, []

    def ring(pts, z):
        out = []
        for p in pts:
            key = (round(p[0], 6), round(p[1], 6))
            if key not in ids:
                ids[key] = len(ids)
                verts.append(SurfaceVertex(ids[key], TO_LL(*p), z))
            out.append(ids[key])
        return tuple(out)
    fs = tuple(SurfaceFace(k, role, ref, ring(g.exterior.coords[:-1], z),
                           tuple(ring(h.coords[:-1], z) for h in g.interiors), "groundside")
               for k, (role, ref, g, z) in enumerate(faces))
    bs = tuple(SurfaceBreakline(k, "structure_rim", ref, ring(pts, z))
               for k, (ref, pts, z) in enumerate(rims))
    return GradedSurface("XXXX", "icao", FRAME.origin, FRAME.crs, FRAME.identity_dp,
                         tuple(verts), fs, bs, {})


def _wall(a, b, low, high):
    """The two triangles of an upright face ``a``-``b`` drawn to the LEFT of that way."""
    p, q, r, s = (*a, low), (*b, low), (*b, high), (*a, high)
    return [(p, q, r), (p, r, s)]


def _building(plan, low, high):
    """The outside walls of a model over ``plan``, and the floor it is one piece with."""
    ring = list(plan.exterior.coords)[::-1] if plan.exterior.is_ccw else plan.exterior.coords
    tris = [t for a, b in zip(ring, ring[1:], strict=False) for t in _wall(a, b, low, high)]
    x0, y0, x1, y1 = plan.bounds
    return [*tris, ((x0, y0, high), (x1, y0, high), (x1, y1, high))]


def _drawn(surf, tris, shift=0.0):
    steep = float(LAW.tables.structures.walled_plate.wall_normal_y_max)
    t = np.array(tris, float) - [0.0, 0.0, shift]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    t = t[np.abs(n[:, 2]) < steep * np.linalg.norm(n, axis=1)]
    said = []
    got = WW.wall_welded(surf, NS(basins=[], authored_shift={1: shift}, authored_ground=NS(
        walls=(t, np.ones(len(t), int)))), NS(icao="XXXX", frame=FRAME), LAW, said.append)
    after = got.surface
    z = {v.id: v.z for v in surf.vertices}
    assert all(v.z == z.get(v.id, v.z) for v in after.vertices) and not ring_folds(after)
    ll = {v.id: v.ll for v in surf.vertices}
    assert all(v.ll == ll.get(v.id, v.ll) for v in after.vertices)
    return got, _plans(after), said[0]


def _plans(surf):
    xy = {v.id: TO_XY(v.ll[1], v.ll[0]) for v in surf.vertices}
    return {f.id: Polygon([xy[i] for i in f.ring], [[xy[i] for i in h] for h in f.holes])
            for f in surf.faces} | {
        "rim": unary_union([LineString([xy[i] for i in b.vertices]) for b in surf.breaklines])}


FLOOR, WALL = "object_floor:ag1.0", "object_floor_wall:ag1.0@0"


def _step(upper_role="object_pad", upper_ref="object_floor:ag1.7"):
    """A floor at 0 m south of y = 0, a pad at 4 m north of y = 1, the strip between."""
    return _surface([("object_pad", FLOOR, box(0, -20, 40, 0), 0.0),
                     (upper_role, upper_ref, box(0, 1, 40, 20), 4.0)],
                    [(WALL, [(0, 0), (0, 1), (40, 1), (40, 0)], 4.0)])


def _reach(plan, x):
    """How far north ``plan`` lies along the line at ``x``."""
    return plan.intersection(LineString([(x, -30), (x, 30)])).bounds[3]


@pytest.mark.parametrize("y", [0.3, 0.8])
def test_the_floor_goes_to_a_wall_that_is_part_of_a_building(y):
    surf = _step()
    got, plans, said = _drawn(surf, _building(box(-5, y, 45, 30), -1.0, 9.0), shift=0.25)
    low = min(y + S, 1.0 - 2.0 * S)
    assert _reach(plans[0], 20.0) == pytest.approx(low, abs=2e-3)
    # (the rim stands behind the wall already: the pad keeps its edge)
    assert plans[1].equals(_plans(surf)[1]) and "1 of 1 strip(s)" in said
    assert got.lines and got.moves == {}
    assert {r["floor"] for r in got.lines} == {FLOOR} and all(r["welded"] for r in got.lines)


def test_the_rim_goes_behind_a_wall_that_stands_in_the_higher_ground():
    _got, plans, _said = _drawn(_step(), _building(box(-5, 1.6, 45, 30), -1.0, 9.0))
    assert _reach(plans[0], 20.0) == pytest.approx(1.6 + S, abs=2e-3)
    assert -_reach(Polygon([(x, -y) for x, y in plans[1].exterior.coords]), 20.0) \
        == pytest.approx(1.6 + 3.0 * S, abs=2e-3)
    assert plans["rim"].distance(Point(20.0, 1.6 + 3.0 * S)) < 2e-3


def test_a_ragged_edge_of_the_higher_ground_gives_way_whole():
    """KPHX 33.436908,-112.010627: each slanted tooth of a road in front of the wall was a
    grid cell off the strip, so it stayed, or left a slit in the floor."""
    def turned(g):
        return affinity.rotate(g, 31.0, origin=(0, 0))
    teeth = [(0.0, 1.6)] + [(1.137 + 2.713 * k, 0.6027 if k % 2 else 1.6013)
                            for k in range(14)] + [(40.0, 1.6)]
    surf = _surface(
        [("object_pad", FLOOR, turned(box(0, -20, 40, 0)), 0.0),
         ("service_road", "pav1", turned(Polygon([*teeth, (40, 20), (0, 20)])), 4.0)],
        [(WALL, turned(LineString([(0, 0), *teeth, (40, 0)])).coords, 4.0)])
    _got, plans, _said = _drawn(surf, _building(turned(box(-5, 1.2, 45, 30)), -1.0, 9.0))
    # (all but what no DSF cell tells from a line)
    bare = turned(box(1, 0, 39, 1.2)).difference(plans[0]).buffer(-S / 2.0)
    assert bare.is_empty, bare.wkt[:300]
    assert plans[1].distance(turned(LineString([(1, 1.2), (39, 1.2)]))) > 2.0 * S


def test_at_a_walls_end_the_strip_goes_on_as_it_was():
    surf = _step()
    _got, plans, _said = _drawn(surf, _building(box(-5, 0.5, 15, 30), -1.0, 9.0))
    assert _reach(plans[0], 10.0) == pytest.approx(0.5 + S, abs=2e-3)
    assert _reach(plans[0], 25.0) == pytest.approx(0.0, abs=1e-6)
    # no hole: what no face covers is one piece, all of it inside the strip as it was
    left = box(0, -20, 40, 20).difference(unary_union([plans[0], plans[1]]).buffer(1e-6))
    assert left.geom_type == "Polygon" and box(-.01, -.01, 40.01, 1.01).contains(left)


def test_round_a_corner_the_floor_follows_both_walls():
    low = box(0, 0, 40, 40).difference(box(20, 20, 40, 40))
    high = box(21, 21, 40, 40)
    surf = _surface([("object_pad", FLOOR, low, 0.0),
                     ("object_pad", "object_floor:ag1.7", high, 4.0)],
                    [(WALL, [(40, 20), (40, 21), (21, 21), (21, 40), (20, 40)], 4.0)])
    _got, plans, _said = _drawn(surf, _building(box(20.4, 20.4, 60, 60), -1.0, 9.0))
    grown = plans[0].difference(low.buffer(1e-6))
    assert grown.bounds[:2] == pytest.approx((20, 20), abs=2e-3) and grown.bounds[2] > 39.9
    assert plans[0].contains(Point(20.4 + S / 2, 20.4 + S / 2))
    assert not plans[0].intersects(box(20.4 + S + 2e-3, 20.4 + S + 2e-3, 40, 40))
    assert plans[1].equals(high) or plans[1].symmetric_difference(high).area < 1e-3


def test_three_levels_each_step_at_its_own_wall():
    mid, midwall = "object_floor:ag1.1", "object_floor_wall:ag1.1@1"
    surf = _surface(
        [("object_pad", FLOOR, box(0, -20, 40, 0), 0.0),
         ("object_pad", mid, box(0, 1, 40, 10), 3.0),
         ("object_pad", "object_floor:ag1.2", box(0, 11, 40, 20), 6.0)],
        [(WALL, [(0, 0), (0, 1), (40, 1), (40, 0)], 3.0),
         (midwall, [(0, 10), (0, 11), (40, 11), (40, 10)], 6.0)])
    _got, plans, said = _drawn(surf, [*_building(box(-5, 0.4, 45, 40), -1.0, 3.0),
                                      *_building(box(-5, 10.6, 45, 40), 2.0, 9.0)])
    assert _reach(plans[0], 20.0) == pytest.approx(0.4 + S, abs=2e-3)
    assert _reach(plans[1], 20.0) == pytest.approx(10.6 + S, abs=2e-3)
    assert "2 of 2 strip(s)" in said


def test_the_step_goes_on_into_the_open_ground_of_the_higher_level():
    """KPHX 33.435621,-112.010612: at the wall's end the higher side is a strip of its own,
    and the rim between the two stayed in front of the wall, 4.7 m high."""
    upper, upwall = "object_floor:ag1.9", "object_floor_wall:ag1.9@1"
    surf = _surface(
        [("object_pad", FLOOR, box(0, -20, 40, 0), 0.0),
         ("object_pad", upper, box(0, 2, 40, 20), 4.0)],
        [(WALL, [(0, 0), (0, 1), (40, 1), (40, 0)], 4.0),
         (upwall, [(0, 1), (0, 2)], 4.0), (upwall, [(40, 1), (40, 2)], 4.0)])
    got, plans, _said = _drawn(surf, _building(box(-5, 1.6, 45, 30), -1.0, 9.0))
    assert _reach(plans[0], 20.0) == pytest.approx(1.6 + S, abs=2e-3)
    xy = {v.id: TO_XY(v.ll[1], v.ll[0]) for v in got.surface.vertices}
    rims = unary_union([LineString([xy[i] for i in b.vertices]) for b in got.surface.breaklines])
    assert rims.intersection(LineString([(20, 0.5), (20, 1.9)])).y == pytest.approx(
        1.6 + 3.0 * S, abs=2e-3)


def _at(surf, ref, x):
    """The heights of the corners of ``ref`` near ``x``, lowest y first."""
    xyz = {v.id: (*TO_XY(v.ll[1], v.ll[0]), v.z) for v in surf.vertices}
    f = next(f for f in surf.faces if f.ref == ref)
    return [z for _y, z in sorted((xyz[i][1], xyz[i][2]) for i in f.ring
                                  if abs(xyz[i][0] - x) < 0.01)]


def test_a_level_that_bends_keeps_its_heights_as_far_as_it_goes_on():
    """KPHX 33.436303,-111.998064: a ramp's edge had a point every two metres; drawn at the
    wall it was straight from end to end, and stood 0.08 m high."""
    ramp = Polygon([(0, -20), (40, -20), (40, 0), (20, 0), (0, 0)])
    surf = _surface([("object_pad", FLOOR, ramp, 0.0),
                     ("object_pad", "object_floor:ag1.2", box(0, 1, 40, 20), 4.0)],
                    [(WALL, [(0, 0), (0, 1), (40, 1), (40, 0)], 4.0)])
    mid = next(v.id for v in surf.vertices if math.dist(TO_XY(v.ll[1], v.ll[0]), (20, 0)) < 0.01)
    surf = dc.replace(surf, vertices=tuple(
        dc.replace(v, z=-0.5) if v.id == mid else v for v in surf.vertices))
    got, plans, _said = _drawn(surf, _building(box(-5, 0.4, 45, 40), -1.0, 9.0))
    assert _reach(plans[0], 20.0) == pytest.approx(0.4 + S, abs=2e-3)
    assert _at(got.surface, FLOOR, 20.0) == pytest.approx([-0.5])


def test_a_level_that_gives_way_keeps_its_slope():
    """KPHX 33.434815,-111.993945: a floor that slopes to its far side took its edge's
    height where it was cut back, and 229 m2 of it stood up to 0.49 m high."""
    up = "object_floor:ag1.2"
    surf = _surface([("object_pad", FLOOR, box(0, -20, 40, 0), 0.0),
                     ("object_pad", up, box(0, 1, 40, 21), 4.0)],
                    [(WALL, [(0, 0), (0, 1), (40, 1), (40, 0)], 4.0)])
    surf = dc.replace(surf, vertices=tuple(
        dc.replace(v, z=6.0) if TO_XY(v.ll[1], v.ll[0])[1] > 20.0 else v for v in surf.vertices))
    got, plans, _said = _drawn(surf, _building(box(10, 1.6, 30, 30), -1.0, 9.0))
    y = plans[1].intersection(LineString([(20, -30), (20, 30)])).bounds[1]
    assert y > 1.5
    xyz = [(*TO_XY(v.ll[1], v.ll[0]), v.z) for v in got.surface.vertices]
    inside = [(q, z) for x, q, z in xyz if 1.1 < q < 20.0 and 5.0 < x < 35.0]
    assert any(abs(q - y) < 0.01 for q, _z in inside)
    assert [z for q, z in inside if q > y - 0.01] == pytest.approx(
        [4.0 + 0.1 * (q - 1.0) for q, _z in inside if q > y - 0.01], abs=2e-3)


@pytest.mark.parametrize("role", ["apron", "graded_strip"])
def test_aircraft_pavement_over_a_wall_stays(role):
    surf = _step(role, "pav0")
    got, plans, _said = _drawn(surf, _building(box(-5, 1.6, 45, 30), -1.0, 9.0))
    before, (f,) = _plans(surf), [f for f in got.surface.faces if f.id == 1]
    assert plans[1].equals(before[1]) and set(f.ring) <= {v.id for v in surf.vertices}
    # the floor goes as near as two cells: the step cannot be behind this wall
    assert _reach(plans[0], 20.0) == pytest.approx(1.0 - 2.0 * S, abs=2e-3)


def test_where_no_wall_stands_nothing_is_drawn_and_it_is_said():
    surf = _step()
    kerb = _building(box(-5, 0.5, 45, 30), -1.0, 0.8)       # (0.8 m of a 4 m step)
    got, _plans_, said = _drawn(surf, kerb)
    assert got.surface is surf and "0 of 1 strip(s)" in said and "no wall stands there 1" in said


def test_an_airport_with_no_rim_has_no_step():
    """(No floor, no rim: nothing to read, and the build goes on.)"""
    surf = _surface([("apron", "pav1", box(0, 0, 40, 30), 4.0)], [])
    got, _plans_, _said = _drawn(surf, _building(box(5, 5, 20, 20), 0.0, 9.0))
    assert got.surface is surf


def test_the_walls_kept_are_the_upright_faces_where_a_level_ends():
    """``airport/authored_ground.with_walls``: a face inside a level is no step's."""
    tris = np.array([*_wall((0, 0.5), (40, 0.5), -1.0, 9.0), *_wall((0, 9), (40, 9), -1, 9),
                     *_wall((0, 0.7), (40, 0.7), 0.0, 0.1), ((0, 0, 3), (9, 0, 3), (9, 1, 3))])
    placed = NS(dsf="a.dsf", rows=(4,), z=2.0, group=7)
    models = NS(read=lambda of: list(of), faces=lambda dsf, row, zero: (
        tris.reshape(-1, 3) + [0, 0, zero], np.arange(len(tris) * 3).reshape(-1, 3)))
    ground = AG.Ground("", "", "", (), {}, placed=(placed,))
    square = NS(polygon=box(0, -20, 40, 0))
    object.__setattr__(ground, "ground", lambda: (square,))
    got, said = AG.with_walls(ground, models, LAW)
    walls, who = got.walls
    assert len(walls) == 2 and set(who) == {7} and "2 upright faces of 1 model(s)" in said
    assert walls[..., 2].min() == 1.0 and math.isclose(walls[..., 1].max(), 0.5)


def test_the_bank_of_a_cut_gives_way_in_the_corner_of_two_walls():
    """KPHX 33.436054,-112.003471: the bank beside a deck's cut was a runway's strip by its
    role and stayed, 4 m high in the corner of the deck's side wall and the wall along the
    road; and the open ground turned off in front of the wall that runs on."""
    low = Polygon([(2, -20), (5, -20), (5, 3), (4, 3), (4, -1), (2, -1)])
    bank = "deck_carve:author2.2.0:bank#1#2"
    surf = _surface(
        [("object_pad", FLOOR, low, 0.0),
         ("graded_strip", bank, box(1.5, -0.5, 3.5, 0.0), 4.0),
         ("service_road", "pav207", Polygon([(1.5, 0), (3.5, 0), (3.5, 6), (1.5, 6)]), 4.0),
         ("service_road", "pav208", Polygon([(3.5, 4), (12, 4), (12, 6), (3.5, 6)]), 4.0)],
        [(WALL, [(2, -20), (1.5, -20), (1.5, -0.5), (3.5, -0.5), (3.5, 4), (5, 4), (5, 3)], 4.0)])
    walls = [*_wall((2.55, 0.1), (3.05, 0.27), -1.0, 9.0),
             *_wall((3.05, 0.27), (12.0, 1.7), -1.0, 9.0),
             *_wall((2.06, -7.5), (2.06, -0.1), -1.0, 3.9)]
    walls = [t[::-1] for t in walls]
    _got, plans, _said = _drawn(surf, walls)
    front = Polygon([(2.1, -0.5), (2.1, -0.1), (2.6, 0.1), (3.05, 0.25), (4.9, 0.5),
                     (4.9, -0.5)])
    assert front.difference(plans[0]).buffer(-S / 2.0).is_empty
    assert plans[1].area < 0.3 and plans[1].bounds[2] < 2.1


def test_a_low_rim_in_front_of_the_wall_does_not_hide_the_higher_level():
    """KPHX 33.436066,-112.010620: the last metre of ground beside a wall's end is parted
    from the step by a rim at the foot's height; the wall was not found there, and the
    corner of the higher ground stood in front of it, a cone 4.7 m high."""
    surf = _surface([("object_pad", FLOOR, box(0, -20, 40, 0), 0.0),
                     ("object_pad", "object_floor:ag1.7", box(0, 1.5, 40, 20), 4.0)],
                    [(WALL, [(0, 0), (0, 1), (40, 1), (40, 0)], 0.0),
                     ("object_floor_wall:ag1.7@0", [(0, 1), (0, 1.5)], 4.0),
                     ("object_floor_wall:ag1.7@0", [(40, 1), (40, 1.5)], 4.0)])
    _got, plans, said = _drawn(surf, _building(box(-5, 0.5, 45, 30), -1.0, 9.0))
    assert _reach(plans[0], 20.0) == pytest.approx(0.5 + S, abs=2e-3), said


def test_the_top_of_a_step_no_wall_is_drawn_at_is_straight():
    """KPHX 33.434586,-111.982435: a garage's pad ends in stairs of a metre."""
    stairs = [p for k in range(13) for p in ((40 - 3 * k, 1 + k % 2), (37 - 3 * k, 1 + k % 2))]
    surf = _surface([("object_pad", FLOOR, box(0, -20, 40, 0), 0.0),
                     ("object_pad", "object_floor:ag1.7", Polygon(
                         [(0, 20), *stairs[::-1], (40, 20)]), 4.0)],
                    [(WALL, [(0, 0), *stairs[::-1], (40, 0)], 4.0)])
    _got, plans, said = _drawn(surf, _building(box(100, 100, 120, 120), -1.0, 9.0))
    south = np.array([c for c in plans[1].exterior.coords if c[1] < 5.0])
    assert "straight" in said and (south[:, 1] > 1.01).sum() <= 1
    assert plans[0].equals(_plans(surf)[0])


@pytest.mark.parametrize("role, up, moved", [
    ("groundside_pavement", 5.0, True), ("groundside_pavement", -5.0, True),
    ("groundside_pavement", 0.15, False), ("apron", 5.0, False)])
def test_no_point_is_left_standing_alone(role, up, moved):
    """KPHX 33.435737,-111.992609: one point of a bank 5.4 m over all it is drawn to, a
    spike through a bridge's deck; aircraft pavement keeps its height."""
    from auto_patch_v2.emit.wall_rim_out import without_lone_points
    surf = _surface([(role, "a", box(0, 0, 5, 5), 0.0), (role, "b", box(5, 0, 10, 5), 0.0),
                     (role, "c", box(0, 5, 5, 10), 0.0), (role, "d", box(5, 5, 10, 10), 0.0)], [])
    surf = dc.replace(surf, vertices=tuple(
        dc.replace(v, z=up) if math.dist(TO_XY(v.ll[1], v.ll[0]), (5, 5)) < 0.1 else v
        for v in surf.vertices))
    got, said = without_lone_points(surf, LAW)
    assert max(abs(v.z) for v in got.vertices) == pytest.approx(0.0 if moved else abs(up))
    assert len(said) == moved and (moved or got is surf)


def _crossings(surf):
    """The places where two lines of ``surf`` meet in plan more than 0.3 m apart in height."""
    v = {q.id: (*TO_XY(q.ll[1], q.ll[0]), q.z) for q in surf.vertices}
    edges = sorted({tuple(sorted(e)) for r in [
        *(r for f in surf.faces for r in ((*f.ring, f.ring[0]), *((*h, h[0]) for h in f.holes))),
        *(b.vertices for b in surf.breaklines)] for e in zip(r, r[1:], strict=False)})
    lines, out = [LineString([v[a], v[b]]) for a, b in edges], []
    for i, a in enumerate(lines):
        for b in lines[:i]:
            if a.dwithin(b, 1e-3):
                p = (a.intersection(b) if a.intersects(b) else shapely.shortest_line(a, b)).centroid
                za, zb = (g.coords[0][2] + (g.coords[1][2] - g.coords[0][2]) * g.project(p)
                          / g.length for g in (a, b))
                out += [p] if abs(za - zb) > 0.3 else []
    return out


@pytest.mark.parametrize("faces, rims, said", [
    # a rim that stands in front of a level's own edge, and runs across it
    ([("object_pad", FLOOR, box(0, 0, 20, 10), 0.0)], [(WALL, [(2, 5), (10, 12), (15, 12)], 4.0)],
     "rim edges not drawn"),
    # two rims across each other: the lower one stays
    ([], [(WALL, [(0, 0), (10, 0), (20, 1)], 4.0), (WALL, [(5, -5), (5, 5), (6, 9)], 0.0)],
     "rim edges not drawn"),
    # a slope that ends on the edge of a pad of another level
    ([("object_pad", FLOOR, box(0, 0, 20, 10), 4.0),
      ("graded_strip", "fall_skirt:1", Polygon([(8, 0), (12, -4), (4, -4)]), 1.0)], [],
     "points shared by two levels"),
    # two levels across each other
    ([("object_pad", FLOOR, box(0, 0, 20, 10), 4.0),
      ("apron", "a", Polygon([(8, 0.02), (12, -4), (4, -4)]), 1.0)], [],
     "points shared by two levels")])
def test_no_two_lines_cross_a_step_apart(faces, rims, said):
    """KPHX 33.436037,-112.010616: the mesh drew a cone 4.7 m high where two lines cross."""
    from auto_patch_v2.emit.wall_rim_out import without_crossings
    surf = _surface(faces, rims)
    got, did = without_crossings(surf, LAW)
    assert _crossings(surf) and did[said] and not did["LINES STILL CROSS"]
    assert not _crossings(got) and not ring_folds(got)
    z = {v.id: v.z for v in surf.vertices}
    paved = {i for f in surf.faces if f.role == "apron" for i in f.ring}
    assert all(v.z == z[v.id] for v in got.vertices if v.id in paved)
    assert without_crossings(got, LAW)[0] is got


def test_a_rim_that_runs_back_along_itself_is_written_open():
    """KPHX 33.434830,-112.008853: a closed rim whose last edge lies a micron off its own
    corners is a ring in metres and none as it is written; the mesh dropped all of it."""
    from auto_patch_v2.emit.ring_fold import ring_is_simple, written_at
    from auto_patch_v2.emit.wall_rim_out import without_crossings
    back = [(0, 10), (0, 9), (1e-7, 5), (-3, 5), (-3, 0), (0, 0), (0, 10)]
    surf = _surface([], [(WALL, back, 4.0)])
    ll = {v.id: v.ll for v in surf.vertices}
    assert not ring_is_simple(written_at([ll[i] for i in surf.breaklines[0].vertices[:-1]], surf))
    got, did = without_crossings(surf, LAW)
    assert did["rims opened"] == 1
    assert all(b.vertices[0] != b.vertices[-1] for b in got.breaklines)


def _holding(plan):
    """The reading of a wall with the footprint ``plan`` (its low ground at 0 m on the right
    of its first edge, its high ground at 3 m), as ``airport/wall_sides`` gives it."""
    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.airport.wall_sides import SideGround, sides_on_ground
    wall = WallComponent((plan,), 3.5, "w", 0, top_y=3.0, seat_z=0.0)
    c = list(plan.exterior.coords)
    a, b = np.array(c[0]), np.array(c[1])
    n = np.array([b[1] - a[1], a[0] - b[0]]) / math.dist(a, b)     # (out of the low face)
    far = LineString([a - 60 * (b - a), b + 60 * (b - a)])
    front = far.buffer(-90.0, single_sided=True)
    assert front.contains(Point(a + n))

    def flat(z):
        return lambda p: np.full(len(np.atleast_2d(p)), z)
    got, _rows = sides_on_ground((wall,), [
        SideGround("author", front.difference(plan), flat(0.0)),
        SideGround("author", far.buffer(90.0, single_sided=True).difference(plan), flat(3.0))],
        NS(z_many=lambda x, y: np.zeros(np.shape(x))), 0.5, 1.0, gap=0.5)
    return got


def _on_the_grid(g):
    """``g`` as the map has it: a point every 5 m, each on the half-metre lattice."""
    ring = shapely.segmentize(g, 5.0)
    return Polygon(np.round(shapely.get_coordinates(ring) * 2.0) / 2.0).buffer(0)


@pytest.mark.parametrize("thick, back", [(0.1, 0.5), (1.2, 1.2)])
@pytest.mark.parametrize("foot", ["groundside_pavement", "apron"])
def test_the_ground_goes_to_the_lines_of_a_wall_that_holds_it(thick, back, foot):
    """Owner 2026-12-30: exact on either side of the wall, the back of a wall with no width
    0.5 m behind its front, and no point shared across it (KBIL: the edges stood up to
    0.36 m off, on the map's half-metre lattice)."""
    def turned(g):
        return affinity.rotate(g, 17.0, origin=(0, 0))
    path = LineString([(0, 0), (11, 0), (20, 1.5)])         # (its front, one bend)

    def behind(d0, d1):
        a, b = (path.offset_curve(d, join_style="mitre") if d else path for d in (d0, d1))
        return Polygon([*a.coords, *b.coords[::-1]])
    walls = _holding(turned(behind(0.0, thick)))
    (w,) = walls
    front, line = turned(path), turned(path.offset_curve(back, join_style="mitre"))
    assert w.lower_face.equals(front) and w.back_face.hausdorff_distance(line) < 1e-6
    low = turned(Polygon([*path.coords, (20, -15), (0, -15)]))
    high = turned(behind(max(1.0, thick), 9.0))
    lot, paved = (low.intersection(turned(box(*q))) for q in (
        (0, -20, 14, 5), (14, -20, 20, 5)))
    surf = _surface([("parking_lot", "dsf:1", _on_the_grid(lot), 0.0),
                     (foot, "pav0", _on_the_grid(paved), 0.0),
                     ("graded_strip", "adjacent_ground:wall:w#0", _on_the_grid(high), 3.0)], [])
    airport = NS(icao="XXXX", frame=FRAME, retaining_walls=walls)
    planar = NS(basins=[], authored_shift={}, authored_ground=NS(walls=None))
    after = WW.wall_welded(surf, planar, airport, LAW, lambda _s: None).surface
    was, plans = _plans(surf), _plans(after)
    n = 14 if foot == "apron" else 20
    for f, edge in ((plans[0].union(plans[1]), front), (plans[2], line)):
        for s in np.arange(0.7, n - 0.7, 0.25):     # (to the drawer's grid)
            assert f.exterior.distance(edge.interpolate(s)) <= 1e-3, s
    assert plans[0].disjoint(plans[2]) and plans[1].disjoint(plans[2])
    assert not {i for f in after.faces[:2] for i in f.ring} & set(after.faces[2].ring)
    z = {v.id: v.z for v in surf.vertices}
    assert all(v.z == z.get(v.id, v.z) for v in after.vertices) and not ring_folds(after)
    assert {v.z for v in after.vertices if v.id in after.faces[2].ring} == {3.0}
    assert {v.z for v in after.vertices if v.id in after.faces[0].ring} == {0.0}
    bend = front.coords[1], line.coords[1]
    for f, p in zip((plans[0], plans[2]), bend, strict=True):
        assert min(math.dist(p, q) for q in f.exterior.coords) <= 1e-3
    if foot == "apron":
        # (its edge gains the corner of the lot beside it, at its own height)
        assert set(surf.faces[1].ring) <= set(after.faces[1].ring)
        assert plans[1].symmetric_difference(was[1]).area < 0.01
    # (and with no such wall the surface is what it was)
    assert WW.wall_welded(surf, planar, NS(icao="XXXX", frame=FRAME), LAW, print).surface is surf


def test_low_ground_round_a_walls_end_does_not_go_on_behind_it():
    """KBIL 45.803790,-108.542110: a corner of the ramp at a wall's end reached 0.2 m2 past
    its back; the ramp went on behind the wall and drew the apron's edge there 0.9 m down."""
    ramp = Polygon([(-10, -20), (0, -20), (0, 0), (1, 0), (1, 0.8), (0.5, 1), (-10, 1)])
    surf = _surface([("apron", "pav0", box(0, -20, 20, 0), 0.0),
                     ("service_road", "dsf:1", ramp, 0.0),
                     ("apron", "pav1", box(0.5, 1, 20, 20), 3.0)], [])
    airport = NS(icao="XXXX", frame=FRAME, retaining_walls=_holding(
        Polygon([(0, 0), (20, 0), (20, 0.5), (0, 0.5)])))
    after = WW.wall_welded(surf, NS(basins=[], authored_shift={}, authored_ground=NS(
        walls=None)), airport, LAW, lambda _s: None).surface
    z, apron = {v.id: v.z for v in after.vertices}, after.faces[2].ring
    assert {z[i] for i, p in zip(apron, _plans(after)[2].exterior.coords[:-1], strict=True)
            if p[0] > 0.6} == {3.0}


def test_a_strip_stays_only_along_the_face_it_was_drawn_at():
    """KPHX 33.436156,-111.998474: the higher ground stood up to 0.14 m off a wall that holds
    it, in a strip round the whole building drawn at a model's face 19 m further on."""
    surf = _surface([("object_pad", FLOOR, box(0, -20, 60, 0), 0.0),
                     ("service_road", "dsf:1", box(0, 1, 60, 20), 3.0)],
                    [(WALL, [(0, 0), (0, 1), (60, 1), (60, 0)], 3.0)])
    face = np.array(_wall((20, 0.5), (0, 0.5), -1.0, 9.0), float)
    planar = NS(basins=[], authored_shift={1: 0.0}, authored_ground=NS(
        walls=(face, np.ones(len(face), int))))
    walls = _holding(Polygon([(30, 0.2), (55, 0.2), (55, 0.3), (30, 0.3)]))
    without, held = (WW.wall_welded(surf, planar, NS(
        icao="XXXX", frame=FRAME, retaining_walls=w), LAW, lambda _s: None) for w in ((), walls))
    old, new = _plans(without.surface), _plans(held.surface)
    assert without.lines and held.lines == without.lines
    road = Polygon([(x, -y) for x, y in new[1].exterior.coords])
    assert -_reach(road, 40.0) == pytest.approx(0.7, abs=2e-3)
    assert new[1].symmetric_difference(old[1]).intersection(box(0, -9, 20, 9)).area < 1e-6
    # (an author's level ends where he drew it; no edge has a corner at the other's height)
    assert new[0].symmetric_difference(old[0]).area < 1e-6
    z = {v.id: v.z for v in held.surface.vertices}
    assert [{z[i] for i in f.ring} for f in held.surface.faces] == [{0.0}, {3.0}]


def test_a_folded_face_is_gridded_as_the_area_it_covers():
    """A face's hole written outside its ring (CYYZ, its pack's own patch): GEOS grids no such
    shape ("unable to assign free hole to a shell"), and a sound one is gridded as it is."""
    from shapely.geometry import Polygon

    from auto_patch_v2.emit.wall_rim_out import _gridded
    ring = [(0, 0), (9, 0), (9, 9), (0, 9)]
    got = _gridded(Polygon(ring, [[(12, 2), (13, 2), (13, 3)]]))
    assert got.is_valid and got.covers(Polygon(ring))
    sound = Polygon(ring, [[(2, 2), (3, 2), (3, 3)]])
    assert _gridded(sound).equals(sound)
