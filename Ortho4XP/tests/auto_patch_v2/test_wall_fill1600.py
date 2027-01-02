"""#1600 twins: the back of a retaining wall is buried — its footprint is
graded ground held at the wall's top, less the slot along its lower face
where the mesh makes the step (owner RULINGS 2026-10-29a Q299 (a)).

The synthetic wall of ``test_wall_top1661.py``: 5 m thick along
x = 60..65 (y -100..100), the upper level west of it, the lower east.
"""
from __future__ import annotations

import dataclasses
import types

from auto_patch_v2.airport import wall_sides as WS
from auto_patch_v2.constraints import road_ramp as RR
from auto_patch_v2.constraints import wall_zone as WZ
from auto_patch_v2.law import Law
from auto_patch_v2.model.wall_reach import FILL_SLOT_M, ON_GROUND, WALL_SLOPE_REF_PREFIX
from auto_patch_v2.planar.wall_slope import wall_slopes
from shapely.geometry import box

LAW = Law.for_airport("KATL")

WALL = box(60.0, -100.0, 65.0, 100.0)


def _faces():
    a, b = WS._wall_faces(WALL)
    return (a, b) if abs(a.coords[0][0] - 60.0) < 1e-9 else (b, a)


def _sides(top):
    up, lo = _faces()
    return WS.WallSides(WALL, 20.0, 20.0, box(40.0, -100.0, 60.0, 100.0),
                        box(65.0, -100.0, 85.0, 100.0), 6.0, "w", WALL.buffer(-0.5),
                        up, top, lo, None)


def _line(top):
    up, lo = _faces()
    return WZ.RetainingLine(WALL, 80.0, 20.0, {}, up, top, lo, None)


def test_the_fill_is_the_footprint_less_the_lower_slot():
    got = wall_slopes([_sides(((0.0, 300.0), (200.0, 300.0)))], [], [], 1.0, 0.02)
    fill = [g for _r, g in got if g.within(WALL.buffer(1e-6))]
    assert len(fill) == 1 and all(r.startswith(WALL_SLOPE_REF_PREFIX) for r, _g in got)
    assert abs(fill[0].area - (5.0 - FILL_SLOT_M) * 200.0) < 1.0
    assert fill[0].bounds[2] <= 65.0 - FILL_SLOT_M + 1e-6      # off the lower face


def test_no_retained_hill_no_fill():
    none = ((0.0, None), (200.0, None))
    assert not [g for _r, g in wall_slopes([_sides(none)], [], [], 1.0, 0.02)
                if g.within(WALL.buffer(1e-6))]


def test_the_fill_stands_off_a_cell_beside_the_wall():
    plateau = box(40.0, -100.0, 60.0, 100.0)        # a plateau at the upper face
    got = wall_slopes([_sides(((0.0, 300.0), (200.0, 300.0)))], [], [plateau], 1.0, 0.02)
    fill = [g for _r, g in got if g.within(WALL.buffer(1e-6))]
    assert fill and all(g.distance(plateau) >= 1.0 - 1e-6 for g in fill)


def test_the_strip_of_a_wall_read_by_its_ground_goes_on_from_that_ground():
    apron = box(20.0, -100.0, 57.0, 100.0)      # it ends 3 m short of the wall
    w = _sides(((0.0, 300.0), (200.0, 300.0)))
    for how, gap in (("", 1.0), (ON_GROUND, 0.0)):
        near = [g for _r, g in wall_slopes([dataclasses.replace(w, low_side=how)], [], [apron],
                                           1.0, 0.02) if g.distance(apron) < 2.0]
        assert near and abs(min(g.distance(apron) for g in near) - gap) < 1e-6


def test_a_fill_vertex_off_both_faces_is_held_at_the_top():
    lines = [_line(((0.0, 300.0), (100.0, None), (200.0, 302.0)))]
    assert abs(WZ.fill_top(lines, (62.5, 0.0)) - 301.0) < 1e-6   # a lid over the gap
    assert WZ.fill_top(lines, (60.5, 0.0)) is None     # the upper face: face_top's
    assert WZ.fill_top(lines, (64.8, 0.0)) is None     # in the slot
    assert WZ.fill_top(lines, (50.0, 0.0)) is None     # out on the hill
    assert WZ.fill_top([_line(((0.0, None), (200.0, None)))], (62.5, 0.0)) is None


def test_only_slope_vertices_in_the_fill_are_held():
    lines = [_line(((0.0, 300.0), (200.0, 300.0)))]
    fill = types.SimpleNamespace(ref=f"{WALL_SLOPE_REF_PREFIX}w#fill2", role="graded_strip")
    pad = types.SimpleNamespace(ref="building7", role="building")
    vx = {1: types.SimpleNamespace(incident_faces=(0,)),
          2: types.SimpleNamespace(incident_faces=(0, 1))}
    pm = types.SimpleNamespace(vertices=vx, faces={0: fill, 1: pad})
    got = RR._wall_levels(pm, LAW, lines, {1: (63.0, 0.0), 2: (62.0, 10.0)})
    assert got == {1: (300.0, RR.WALL_TOP_RULING)}


def test_the_fill_spans_only_the_stretch_that_retains():
    # the top retains along the first half of the upper face only (the lower
    # level wraps round the other half): the fill stops there
    top = tuple((float(s), 300.0 if s <= 100 else None) for s in range(0, 201))
    got = [g for _r, g in wall_slopes([_sides(top)], [], [], 1.0, 0.02)
           if g.within(WALL.buffer(1e-6))]
    y0, y1 = got[0].bounds[1], got[0].bounds[3]
    up = _faces()[0]
    assert len(got) == 1 and abs((y1 - y0) - 100.5) < 0.6
    assert got[0].distance(up.interpolate(10.0)) < 1e-6
    assert got[0].distance(up.interpolate(190.0)) > 50.0


def test_a_thin_wall_takes_no_fill():
    thin = box(60.0, -100.0, 61.5, 100.0)
    a, b = WS._wall_faces(thin)
    up, lo = (a, b) if abs(a.coords[0][0] - 60.0) < 1e-9 else (b, a)
    w = WS.WallSides(thin, 20.0, 20.0, None, None, 6.0, "w", None, up,
                     ((0.0, 300.0), (200.0, 300.0)), lo, None)
    assert wall_slopes([w], [], [], 1.0, 0.02) == []


def test_the_fill_stands_off_a_zone_band_across_the_wall():
    zone = box(50.0, -10.0, 70.0, 10.0)
    got = [g for _r, g in wall_slopes([_sides(((0.0, 300.0), (200.0, 300.0)))], [zone],
                                      [], 1.0, 0.02) if g.within(WALL.buffer(1e-6))]
    assert got and all(g.distance(zone) >= 1.0 - 1e-6 for g in got)


def test_the_fill_welds_to_the_airside_on_the_upper_face():
    apron = box(40.0, -100.0, 60.0, 100.0)          # the upper level's pavement
    got = [g for _r, g in wall_slopes([_sides(((0.0, 300.0), (200.0, 300.0)))], [],
                                      [apron], 1.0, 0.02, weld=[apron])
           if g.within(WALL.buffer(1e-6))]
    assert got and min(g.bounds[0] for g in got) <= 60.0 + 1e-6


def test_a_walls_fill_or_slope_is_never_a_sliver_zone():
    from auto_patch_v2.planar.overlay import Region, dissolve_sliver_zones
    fill = box(60.0, -10.0, 62.0, 10.0)             # 2 m wide, 40 m2
    apron = box(40.0, -10.0, 60.0, 10.0)
    faces = [(fill, Region("graded_strip", f"{WALL_SLOPE_REF_PREFIX}w#fill3", fill,
                           None, None, "airside", "zone")),
             (apron, Region("apron", "pav1", apron, None, None, "airside", "cell"))]
    got, dissolved, dropped, _a, _r = dissolve_sliver_zones(faces, 50.0, 3.0, ("apron",))
    assert (dissolved, dropped) == (0, 0) and got == faces
    # (the bands of a 2 m wall are 3 m wide: KBIL ``KBIL_Wall_A1..10``)
    slope = [(fill, Region("graded_strip", f"{WALL_SLOPE_REF_PREFIX}w#3", fill,
                           None, None, "airside", "zone")), faces[1]]
    assert dissolve_sliver_zones(slope, 50.0, 3.0, ("apron",))[1:3] == (0, 0)
    strip = [(fill, Region("graded_strip", "adjacent_ground:taxi:D:zone1#3", fill,
                           None, None, "airside", "zone")), faces[1]]
    assert dissolve_sliver_zones(strip, 50.0, 3.0, ("apron",))[1] == 1


def test_the_ground_behind_a_thin_wall_shares_no_point_with_the_taxiway_before_it():
    """KBIL 45.801626,-108.522017: 0.4 m of wall, the taxiway at its foot, its strip above it
    joined to the taxiway's edge: a slope 3.5 m long in place of the step."""
    from auto_patch_v2.law.tables import snap_margin_m
    from auto_patch_v2.planar.zone_pass import join_zones
    import shapely
    apart = 2.0 * snap_margin_m(LAW)
    taxiway, grid = box(60.4, -100.0, 90.0, 100.0), 0.5
    for thick, off in ((0.4, apart), (2.0, 2.0)):
        wall = box(60.4 - thick, -100.0, 60.4, 100.0)
        up, lo = sorted(WS._wall_faces(wall), key=lambda f: f.centroid.x)
        w = WS.WallSides(wall, 2.5, 3.0, box(57.4 - thick, -100.0, 60.4 - thick, 100.0),
                         box(60.4, -100.0, 63.4, 100.0), 6.0, "w", None, up,
                         ((0.0, 3.0), (200.0, 3.0)), lo, ((0.0, 0.5), (200.0, 0.5)), ON_GROUND)
        got = wall_slopes([w], [], [taxiway], 1.0, 0.02, weld=[taxiway], step_m=apart)
        strips = [types.SimpleNamespace(ref=r, polygon=g) for r, g in got]
        assert strips and abs(min(g.distance(taxiway) for _r, g in got) - off) < 1e-6
        rim = shapely.set_precision(taxiway, grid)
        noded, _n = join_zones(shapely.MultiLineString([rim.exterior.coords]), strips, rim, LAW,
                               grid, lambda zs: [z.polygon.exterior for z in zs])
        faces = [g for g in shapely.get_parts(shapely.polygonize([noded]))
                 if g.representative_point().x < rim.bounds[0]]
        assert faces and all(g.distance(rim) > 0.0 for g in faces)
