"""#1661 twins: the hill over a retaining wall grades to the wall's top as it
sits (owner RULINGS 2026-10-29a Q299 (a)).

A synthetic wall 5 m thick along x = 60..65 (y -100..100): the upper level
west of it (``tests/auto_patch_v2/test_wall_sides1633.py``'s wall), its top
edge rising along its length the way a pack wall's does.
"""
from __future__ import annotations

import types

import numpy as np
from auto_patch_v2.airport import wall_sides as WS
from auto_patch_v2.airport import wall_top as WT
from auto_patch_v2.constraints import road_ramp as RR
from auto_patch_v2.constraints import wall_zone as WZ
from auto_patch_v2.law import Law
from auto_patch_v2.model.wall_reach import WALL_SLOPE_REF_PREFIX, is_wall_slope_ref
from auto_patch_v2.planar.wall_slope import wall_slopes
from shapely.geometry import LineString, Point, box

WALL = box(60.0, -100.0, 65.0, 100.0)
LAW = Law.for_airport("KATL")


def _upper_face() -> LineString:
    a, b = WS._wall_faces(WALL)
    return a if abs(a.coords[0][0] - 60.0) < 1e-9 else b


def _tris():
    """The wall's west face as two triangles whose top runs y_auth 0 -> 6
    from y = -100 to y = 100, plus a footing far below (never the top)."""
    top = [(60.0, -100.0, 0.0), (60.0, 100.0, 6.0)]
    bot = [(60.0, -100.0, -15.0), (60.0, 100.0, -15.0)]
    return np.array([[top[0], top[1], bot[0]], [bot[0], top[1], bot[1]]], float)


def test_the_top_follows_the_object_edge(monkeypatch):
    from auto_patch_v2.airport import sunken_ramp
    monkeypatch.setattr(sunken_ramp, "_member_tris", lambda *a, **k: _tris())
    comp = types.SimpleNamespace(seat_z=280.0, member=object(), origin=(0.0, 0.0))
    face = _upper_face()
    prof = WT.top_profile(comp, WALL, face, None)
    a = np.asarray(prof, float)
    z0 = float(np.interp(face.project(Point(60.0, -100.0)), a[:, 0], a[:, 1]))
    z1 = float(np.interp(face.project(Point(60.0, 100.0)), a[:, 0], a[:, 1]))
    assert {round(z0, 1), round(z1, 1)} == {280.0, 286.0}
    mid = float(np.interp(face.length / 2.0, a[:, 0], a[:, 1]))
    assert abs(mid - 283.0) < 0.1


def test_a_proud_wall_is_capped_at_what_it_retains(monkeypatch):
    from auto_patch_v2.airport import sunken_ramp
    monkeypatch.setattr(sunken_ramp, "_member_tris", lambda *a, **k: _tris())
    # 21 m solid, top at +6, retaining only the 15 m under its zero: the
    # upper ground is AT the zero and the 6 m above it is a parapet
    comp = types.SimpleNamespace(seat_z=280.0, member=object(), origin=(0.0, 0.0),
                                 height_m=21.0, retained_m=15.0, top_y=6.0,
                                 retained_top_y=0.0)
    a = np.asarray(WT.top_profile(comp, WALL, _upper_face(), None), float)
    assert float(a[:, 1].max()) == 280.0
    full = types.SimpleNamespace(seat_z=280.0, member=object(), origin=(0.0, 0.0),
                                 height_m=21.0, retained_m=21.0, top_y=6.0)
    assert float(np.asarray(WT.top_profile(full, WALL, _upper_face(), None))[:, 1].max()) > 285.9


def test_no_seat_no_top():
    comp = types.SimpleNamespace(seat_z=None, member=object(), origin=(0.0, 0.0))
    assert WT.top_profile(comp, WALL, _upper_face(), None) is None


def _line(prof):
    return WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(), prof)


def test_only_the_upper_face_takes_the_top():
    face = _upper_face()
    prof = ((0.0, 290.0), (face.length, 290.0))
    lines = [_line(prof)]
    assert WZ.face_top(lines, (60.0, 0.0)) == 290.0
    assert WZ.face_top(lines, (59.4, 10.0)) == 290.0         # snapped near it
    assert WZ.face_top(lines, (65.0, 0.0)) is None           # the lower face
    assert WZ.face_top(lines, (55.0, 0.0)) is None           # out on the hill
    assert WZ.face_top([_line(None)], (60.0, 0.0)) is None   # no top read


def test_a_station_that_retains_no_hill_takes_no_top():
    face = _upper_face()
    half = face.length / 2.0
    prof = ((0.0, None), (half - 1.0, None), (half, 290.0), (face.length, 290.0))
    lines = [_line(prof)]
    p_end = face.interpolate(1.0).coords[0]
    p_mid = face.interpolate(half + 20.0).coords[0]
    assert WZ.face_top(lines, p_end) is None
    assert WZ.face_top(lines, p_mid) == 290.0


def test_the_lower_level_round_the_end_withdraws_the_top():
    class _Dem:
        # the upper ground 300 m, except past y = 50 where the lower level
        # (280 m) wraps round the wall's end
        def z_many(self, xs, ys):
            return np.where(np.asarray(ys, float) > 50.0, 280.0, 300.0)
    face = _upper_face()
    prof = tuple((float(s), 300.0) for s in np.arange(0.0, face.length + 1.0, 10.0))
    got = WS._retaining_stations(_Dem(), face, prof, 20.0, 20.0)
    for s, z in got:
        y = face.interpolate(s).y
        assert (z is None) == (y > 50.0)


def test_the_slope_is_the_upper_band_no_region_holds():
    up = box(40.0, -100.0, 60.0, 100.0)
    w = WS.WallSides(WALL, 20.0, 20.0, up, box(65.0, -100.0, 85.0, 100.0), 6.0, "w",
                     WALL.buffer(-0.5), _upper_face(), ((0.0, 290.0), (200.0, 290.0)))
    got = wall_slopes([w], [box(30.0, 50.0, 70.0, 120.0)], [], 1.0, 0.02)
    assert len(got) == 1 and is_wall_slope_ref(got[0][0])
    assert got[0][0].startswith(WALL_SLOPE_REF_PREFIX)
    assert abs(got[0][1].area - 20.0 * 150.0) < 1.0
    unread = WS.WallSides(WALL, 20.0, 20.0, up, None, 6.0, "w", None, _upper_face(), None)
    assert wall_slopes([unread], [], [], 1.0, 0.02) == []
    # a road past the wall's end keeps its stand-off: no shared vertex
    road = box(30.0, -120.0, 70.0, -110.0)
    got = wall_slopes([w], [], [road], 15.0, 0.02)
    assert got and all(g.distance(road) >= 15.0 - 1e-6 for _r, g in got)


def test_a_slope_vertex_on_the_face_is_held_at_the_top():
    face = _upper_face()
    lines = [_line(((0.0, 284.0), (face.length, 292.0)))]
    slope = types.SimpleNamespace(ref=f"{WALL_SLOPE_REF_PREFIX}w#0", role="graded_strip")
    band = types.SimpleNamespace(ref="adjacent_ground:runway:4:zone2#1", role="graded_strip")
    vx = {1: types.SimpleNamespace(incident_faces=(0,)),          # face, slope only
          2: types.SimpleNamespace(incident_faces=(0, 1)),        # face, band too
          3: types.SimpleNamespace(incident_faces=(0,))}          # hill edge
    pm = types.SimpleNamespace(vertices=vx, faces={0: slope, 1: band})
    xy = {1: (60.0, 0.0), 2: (60.0, 50.0), 3: (40.0, 0.0)}
    tops = RR._wall_levels(pm, LAW, lines, xy)
    assert set(tops) == {1}
    assert abs(tops[1][0] - 288.0) < 0.05 and tops[1][1] == RR.WALL_TOP_RULING


# --- #1662: the low side meets the wall's foot -------------------------------

def _lower_face() -> LineString:
    a, b = WS._wall_faces(WALL)
    return b if abs(a.coords[0][0] - 60.0) < 1e-9 else a


def _east_tris():
    """The wall's EAST (lower) face: its bottom edge at y_auth -15, plus a
    footing deeper still under the west (upper) side that is never read."""
    top = [(65.0, -100.0, 0.0), (65.0, 100.0, 0.0)]
    bot = [(65.0, -100.0, -15.0), (65.0, 100.0, -15.0)]
    deep = [(60.0, -100.0, -30.0), (60.0, 100.0, -30.0), (62.0, 0.0, -30.0)]
    return np.array([[top[0], top[1], bot[0]], [bot[0], top[1], bot[1]], deep], float)


def test_the_foot_is_the_bottom_edge_on_the_lower_face(monkeypatch):
    from auto_patch_v2.airport import sunken_ramp
    monkeypatch.setattr(sunken_ramp, "_member_tris", lambda *a, **k: _east_tris())
    comp = types.SimpleNamespace(seat_z=300.0, member=object(), origin=(0.0, 0.0))
    a = np.asarray(WT.foot_profile(comp, WALL, _lower_face(), None), float)
    assert np.allclose(a[:, 1], 285.0)          # the footing under the hill unread


def test_a_buried_bottom_rises_to_the_real_ground_past_the_smear():
    class _Dem:
        # the real lower ground 290 m, past y = 50 288 m (under the bottom)
        def z_many(self, xs, ys):
            return np.where(np.asarray(ys, float) > 50.0, 288.0, 290.0)
    face = _lower_face()
    prof = tuple((float(s), 289.0) for s in np.arange(0.0, face.length + 1.0, 10.0))
    for s, z in WS._foot_on_ground(_Dem(), face, prof, 10.0):
        y = face.interpolate(s).y
        assert z == (289.0 if y > 50.0 else 290.0)


def test_only_the_lower_face_takes_the_foot():
    face = _lower_face()
    line = WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(), None, face,
                            ((0.0, 289.5), (face.length, 289.5)))
    assert WZ.face_foot([line], (65.0, 0.0)) == 289.5
    assert WZ.face_foot([line], (65.6, 10.0)) == 289.5      # snapped near it
    assert WZ.face_foot([line], (60.0, 0.0)) is None         # the upper face
    assert WZ.face_foot([line], (75.0, 0.0)) is None         # out on the low side


def test_a_sheet_walls_foot_strip_is_flat_at_the_foot_across_its_band():
    """#1952 S3 (KMCI ``Trimsheet-16.obj#2``: the strip's outer ring drifted
    to the old DEM): a wall whose foot the pack's sheets name holds its
    foot across its lower band (``smear`` out), still nearer the lower face
    than the upper and still not at a station that retains nothing; a
    DEM-witnessed wall keeps the face's metre."""
    face = _lower_face()
    prof = ((0.0, 289.5), (face.length, 289.5))
    sheets = WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(), None, face, prof,
                              "sheets")
    assert WZ.face_foot([sheets], (75.0, 0.0)) == 289.5      # 10 m out, in the band
    assert WZ.face_foot([sheets], (86.0, 0.0)) is None       # past the band
    assert WZ.face_foot([sheets], (60.0, 0.0)) is None       # the upper face
    unheld = sheets._replace(foot_profile=((0.0, None), (face.length, None)))
    assert WZ.face_foot([unheld], (75.0, 0.0)) is None
    assert WZ.face_foot([sheets._replace(low_side="")], (75.0, 0.0)) is None
    # its band, mitred past the smear at a bend, is its foot strip: read
    # off the band itself (KMCI: outer ring 3.83-4.34 m off a 3.81 m face)
    banded = sheets._replace(lower_band=box(65.0, -100.0, 85.4, 100.0))
    assert WZ.face_foot([banded], (85.3, 0.0)) == 289.5
    assert WZ.face_foot([sheets], (85.3, 0.0)) is None       # smear alone
    assert WZ.face_foot([banded], (86.0, 0.0)) is None
    (read,) = WZ.retaining_lines({0: {
        "retains": True, "height_m": 5.0, "low_side": "sheets",
        "line": list(WALL.exterior.coords),
        "lower_band": [list(box(65.0, -100.0, 85.4, 100.0).exterior.coords)]}})
    assert read.low_side == "sheets" and abs(read.lower_band.area - 20.4 * 200.0) < 1e-6


def test_the_foot_strip_is_the_lower_band_no_region_holds():
    up, lo = box(40.0, -100.0, 60.0, 100.0), box(65.0, -100.0, 85.0, 100.0)
    w = WS.WallSides(WALL, 20.0, 20.0, up, lo, 6.0, "w", WALL.buffer(-0.5),
                     _upper_face(), None, _lower_face(), ((0.0, 289.5), (200.0, 289.5)))
    pad = box(70.0, -100.0, 90.0, 100.0)        # a pad 5 m past the foot
    got = wall_slopes([w], [], [pad], 1.0, 0.02)
    assert len(got) == 1 and is_wall_slope_ref(got[0][0])
    g = got[0][1]
    assert abs(g.area - 4.0 * 200.0) < 1.0 and g.distance(pad) >= 1.0 - 1e-6


def test_a_slope_vertex_on_the_lower_face_is_held_at_the_foot():
    face = _lower_face()
    lines = [WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(),
                              ((0.0, 301.0), (200.0, 301.0)), face,
                              ((0.0, 289.0), (face.length, 291.0)))]
    slope = types.SimpleNamespace(ref=f"{WALL_SLOPE_REF_PREFIX}w#1", role="graded_strip")
    vx = {1: types.SimpleNamespace(incident_faces=(0,)),
          2: types.SimpleNamespace(incident_faces=(0,))}
    pm = types.SimpleNamespace(vertices=vx, faces={0: slope})
    got = RR._wall_levels(pm, LAW, lines, {1: (65.0, 0.0), 2: (60.0, 0.0)})
    assert got[1][1] == RR.WALL_FOOT_RULING and abs(got[1][0] - 290.0) < 0.05
    assert got[2] == (301.0, RR.WALL_TOP_RULING)


def test_the_strip_corner_at_the_walls_end_takes_the_foot():
    face = _lower_face()
    line = WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(), None, face,
                            ((0.0, 289.5), (face.length, 289.5)))
    # 0.3 m off the lower face, 0.2 m past the wall's south end
    assert WZ.face_foot([line], (65.3, -100.2)) == 289.5


def test_a_foot_at_or_over_the_top_retains_nothing():
    # #1662 regression (KCLT ``paredes_10_charlotte``): the low side's ground
    # stands at the wall's top past y = 0, so no foot is held there
    face = _lower_face()
    top = ((0.0, 300.0), (200.0, 300.0))
    prof = tuple((float(s), 299.0 if face.interpolate(s).y > 0.0 else 290.0)
                 for s in np.arange(0.0, face.length + 1.0, 10.0))
    got = WS._foot_retaining(prof, face, _upper_face(), top, 2.0)
    for (s, z0), (_s, z) in zip(prof, got, strict=True):
        assert z == (None if face.interpolate(s).y > 0.0 else z0)
    assert WS._foot_retaining(prof, face, _upper_face(), None, 2.0) == prof
    high = tuple((s, 301.0) for s, _z in prof)
    assert WS._foot_retaining(high, face, _upper_face(), top, 2.0) is None


def test_a_station_that_retains_nothing_holds_no_foot():
    face = _lower_face()
    line = WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(), None, face,
                            ((0.0, 289.5), (100.0, 289.5), (110.0, None),
                             (face.length, None)))
    assert WZ.face_foot([line], (65.0, -60.0)) == 289.5
    assert WZ.face_foot([line], (65.0, 60.0)) is None


def test_a_footed_walls_foot_is_its_retained_faces_bottom(monkeypatch):
    """#1952 R4: a wall retaining 3.81 m of its 15 m solid (its top y 0,
    its footing to y -15 under the low side's ground) has its foot 3.81 m
    under its top, never at the footing."""
    from auto_patch_v2.airport import sunken_ramp
    monkeypatch.setattr(sunken_ramp, "_member_tris", lambda *a, **k: _east_tris())
    comp = types.SimpleNamespace(seat_z=300.0, member=object(), origin=(0.0, 0.0),
                                 height_m=15.0, retained_m=3.81, top_y=0.0,
                                 retained_top_y=None)
    a = np.asarray(WT.foot_profile(comp, WALL, _lower_face(), None), float)
    assert np.allclose(a[:, 1], 296.19)
    # a depth wall (#1139: retains the 15 m under its zero) keeps its bottom
    deep = types.SimpleNamespace(seat_z=300.0, member=object(), origin=(0.0, 0.0),
                                 height_m=21.0, retained_m=15.0, top_y=6.0,
                                 retained_top_y=0.0)
    a = np.asarray(WT.foot_profile(deep, WALL, _lower_face(), None), float)
    assert np.allclose(a[:, 1], 285.0)


def test_a_lot_or_road_is_flush_at_both_faces_an_apron_is_not_moved():
    """RULINGS 2026-12-23b: groundside pavement along a wall stands at its top
    above it and at its foot below it; an airside vertex is never held."""
    lines = [WZ.RetainingLine(WALL, 80.0, 20.0, {}, _upper_face(),
                              ((0.0, 301.0), (200.0, 301.0)), _lower_face(),
                              ((0.0, 289.0), (200.0, 289.0)))]
    face = {k: types.SimpleNamespace(ref=k, role=k) for k in (
        "parking_lot", "service_road", "apron")}
    vx = {i: types.SimpleNamespace(incident_faces=f) for i, f in enumerate((
        ("parking_lot",), ("service_road",), ("apron",), ("parking_lot", "apron")))}
    pm = types.SimpleNamespace(vertices=vx, faces=face)
    got = RR._wall_levels(pm, LAW, lines, {0: (60.0, 0.0), 1: (65.0, 0.0), 2: (65.0, 9.0),
                                           3: (60.0, 9.0)})
    assert got == {0: (301.0, RR.WALL_TOP_RULING), 1: (289.0, RR.WALL_FOOT_RULING)}


def test_a_wall_stands_down_on_the_solved_pavement_at_its_foot():
    """The pavement stays, the wall seats on it (KBIL ``KBIL_Wall_A8``): read
    along the pavement's edge, whose vertices stand past the wall's ends."""
    w = WZ.RetainingLine(WALL, 80.0, 12.0, {}, _upper_face(), ((0.0, 301.0), (200.0, None)),
                         _lower_face(), None, footing_m=12.0)
    vx = {1: types.SimpleNamespace(xy=(65.2, -150.0)), 2: types.SimpleNamespace(xy=(65.2, 150.0))}
    pm = types.SimpleNamespace(vertices=vx, edges={0: types.SimpleNamespace(a=1, b=2)})
    (got,) = WZ.standing_on([w], pm, {1: 288.0, 2: 288.0})
    assert got.top_profile == ((0.0, 300.0), (200.0, None))
    assert WZ.standing_on([w], pm, {1: 290.0, 2: 290.0}) == [w]     # its footing is under it
    assert WZ.standing_on([w], pm, {}) == [w]


def test_only_a_cell_on_its_own_side_keeps_a_slope_off():
    """KBIL ``KBIL_Wall_F7`` (a road along the top of a thin wall) and ``G2``
    (a taxiway at its foot, never cut there: what is within the zones' weld
    spacing of its rim is joined to it)."""
    thin = box(60.0, -100.0, 60.5, 100.0)
    up, lo = box(50.0, -100.0, 60.0, 100.0), box(60.5, -100.0, 70.5, 100.0)
    a, b = WS._wall_faces(thin)
    upper, lower = (a, b) if abs(a.coords[0][0] - 60.0) < 1e-9 else (b, a)
    p = ((0.0, 290.0), (200.0, 290.0))
    w = WS.WallSides(thin, 4.0, 10.0, up, lo, 4.0, "w", None, upper, p, lower, p)
    road = box(40.0, -100.0, 60.0, 100.0)
    ((_r, g),) = wall_slopes([w], [], [road], 1.0, 0.02)
    assert abs(g.bounds[0] - 60.5) < 1e-6                 # the low band is whole
    taxi = box(60.4, -100.0, 90.0, 100.0)
    ((_r, g),) = wall_slopes([w], [], [taxi], 1.0, 0.02, weld=[taxi])
    assert abs(g.bounds[2] - (60.4 - 1.5)) < 1e-6


# --- a road or a lot between fixed ground and a wall (KPHX Terminal 4) --------

def _strip_map(columns, dem=10.0):
    """Faces side by side along x, ``{name: (x0, x1, role, level or None)}``, 40 m deep:
    ``(map, the airside's levels, the pads' pins)``."""
    from auto_patch_v2.model.constraints import Pin, Source
    xy, at, faces, levels, pins = {}, {}, {}, {}, []
    for f, (name, (x0, x1, role, z)) in enumerate(columns.items()):
        ring = []
        for p in ((x0, 0.0), (x1, 0.0), (x1, 40.0), (x0, 40.0)):
            v = at.setdefault(p, len(at))
            xy[v] = p
            ring.append(v)
            h = z(p) if callable(z) else z
            if role == "apron":
                levels[v] = h
            elif h is not None:
                pins.append(Pin(v, h, Source("object_floor", "authored_ground.pad of ours",
                                               (name,))))
        faces[f] = types.SimpleNamespace(ref=name, role=role, ring=tuple(ring), holes=())
    pm = types.SimpleNamespace(faces=faces, ring_vertices=lambda r: r, structures=(), vertices={
        v: types.SimpleNamespace(xy=p, dem_z=dem, incident_faces=tuple(
            f for f, q in faces.items() if v in q.ring)) for v, p in xy.items()})
    return pm, levels, pins


def _strip(columns, bands=(), linears=(), dem=10.0):
    """``({(x, y): level pinned}, the counts, the set)`` of :func:`RR._level_to_walls`."""
    from auto_patch_v2.model.constraints import ConstraintSet
    pm, levels, pins = _strip_map(columns, dem)
    at = {vx.xy: v for v, vx in pm.vertices.items()}
    cs, rep = RR._level_to_walls(pm, LAW, ConstraintSet(
        pins=tuple(pins), bands=tuple(b(at) for b in bands),
        linears=tuple(r(at) for r in linears)), levels)
    return ({pm.vertices[p.v].xy: p.z for p in cs.pins if RR.STRIP in p.source.inputs}, rep, cs)


STRIP = {"apron": (0.0, 45.0, "apron", 6.0), "road": (45.0, 53.0, "service_road", None),
         "lot": (53.0, 60.0, "parking_lot", None),
         "object_floor_wall:w": (60.0, 61.0, "retaining_wall", None),
         "object_floor:low": (61.0, 90.0, "object_pad", 0.0)}


def test_a_road_and_a_lot_up_to_a_wall_lie_level_with_the_apron():
    """Up to the wall they carry the apron's level, whatever the survey says; the
    level is one of ours in the order, over a road's join and under the author's."""
    got, rep, cs = _strip(STRIP)
    assert got == {(x, y): 6.0 for x in (53.0, 60.0) for y in (0.0, 40.0)}
    assert rep == {"recognised": 4, "senior": 0, "transition": 0, "pinned": 4,
                   "ends_met": 0}
    from auto_patch_v2.law.tables import level_rank
    from auto_patch_v2.model.constraints import Pin, Source
    rank = [level_rank(LAW, r) for r in (
        Pin(0, 0.0, Source("object_floor", "authored_ground.level")),
        next(p for p in cs.pins if RR.STRIP in p.source.inputs),
        Pin(0, 0.0, Source(RR.GEN, RR.JOIN_RULING)))]
    assert rank == sorted(rank) and len(set(rank)) == 3


def test_the_strip_carries_the_aprons_slope_to_the_wall():
    got, _rep, _cs = _strip({**STRIP, "apron": (0.0, 45.0, "apron", lambda p: 6.0 + 0.02 * p[1])})
    assert got == {(x, y): 6.0 + 0.02 * y for x in (53.0, 60.0) for y in (0.0, 40.0)}


def test_a_pad_at_the_same_level_hides_no_wall_and_no_reach_ends_the_strip():
    pad = {**STRIP, "road": (45.0, 50.0, "service_road", None),
           "object_floor:up": (50.0, 52.0, "object_pad", 6.0),
           "lot": (52.0, 60.0, "parking_lot", None)}
    assert _strip(pad)[0] == {(60.0, y): 6.0 for y in (0.0, 40.0)}
    far = {n: (x0 + 40.0 * (x0 > 45.0), x1 + 40.0 * (x1 > 45.0), r, z)
           for n, (x0, x1, r, z) in STRIP.items()}
    assert set(_strip(far)[0]) == {(x, y) for x in (93.0, 100.0) for y in (0.0, 40.0)}


def test_no_wall_behind_or_one_that_parts_no_level_leaves_the_road_its_own():
    assert _strip({k: q for k, q in STRIP.items() if k != "object_floor_wall:w"})[0] == {}
    assert _strip({**STRIP, "object_floor:low": (61.0, 90.0, "object_pad", 5.8)})[0] == {}


def test_two_grounds_that_disagree_leave_the_road_between_them_its_grade():
    """Fixed ground 1 m apart across 8 m of road is the grade's to join: neither end
    is held, and their rows stay (MEASURED KPHX 33.435991, -112.007105: without them
    nothing held a road, 2.5 m of step in 1.5 m)."""
    from auto_patch_v2.model.constraints import Linear, Source
    two = {**STRIP, "apron": (0.0, 45.0, "apron", lambda p: 6.0 + 0.4 * p[1])}
    row = lambda p: lambda at: Linear(((at[p], 1.0),), 1.0, 1.0, Source(  # noqa: E731
        RR.GEN, RR.RULING, (f"vertex:{at[p]}",)))
    got, rep, cs = _strip(two, linears=[row((53.0, 0.0)), row((45.0, 0.0))])
    assert got == {} and rep["transition"] == 4 and len(cs.linears) == 2


def test_a_road_under_one_the_author_draws_keeps_its_room():
    from auto_patch_v2.model.constraints import Band, Source
    got, rep, _cs = _strip(STRIP, bands=[lambda at: Band(at[(53.0, 0.0)], None, 1.0, Source(
        "object_floor", "authored_ground.road under a drawn road"))])
    assert (53.0, 0.0) not in got and rep["senior"] == 1


def test_a_road_under_a_deck_beside_the_strip_leaves_it_its_grade():
    """KPHX 33.436257, -112.005508: a level pinned one vertex from a road held 1.8 m
    lower by the deck over it (a ceiling, no level) was a step in the road."""
    from auto_patch_v2.model.constraints import Band, Source
    under = Source("object_floor", "authored_ground.road under a deck")
    got, _rep, _cs = _strip(STRIP, bands=[lambda at: Band(at[60.0, 0.0], None, 3.0, under)])
    assert got == {(53.0, 40.0): 6.0, (60.0, 40.0): 6.0}


# --- the wall a level of an author's complex ends at (KPHX Terminal 3) --------

def _complex(monkeypatch, columns, shapes=(), uprights=(), levels=(7,)):
    """:func:`_strip` with the ground of a pack: ``shapes`` ``(n, class, x0, x1, z at x0,
    z at x1)`` 40 m deep, ``uprights`` the x of a model's walls, ``levels`` its levels."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    made = tuple(Shape(kind="pad", structure=2, n=n, cls=c, grade=abs(b - a) / (x1 - x0), z=(
        a, b, b, a), pts=((x0, 0.0), (x1, 0.0), (x1, 40.0), (x0, 40.0)))
        for n, c, x0, x1, a, b in shapes)
    tris = np.array([[(x, 0.0, 0.0), (x, 40.0, 0.0), (x, 40.0, 6.5)] for x in uprights]
                    ).reshape(-1, 3, 3)
    g = Ground("", "", "", made, {}, levels=frozenset(levels),
               walls=(tris, np.zeros(len(tris), int)))
    plain = _strip_map
    monkeypatch.setitem(globals(), "_strip_map", lambda *a: (
        (q := plain(*a))[0].__dict__.update(authored_ground=g), q)[1])
    return _strip(columns)


BEHIND = {"apron": (0.0, 40.0, "apron", 6.0), "road": (44.0, 50.0, "service_road", None),
          "strip": (53.0, 60.0, "groundside_pavement", None),
          "object_floor_wall:ag2.7": (60.0, 61.0, "retaining_wall", None),
          "object_floor:ag2.7": (61.0, 90.0, "object_pad", 0.0)}


def test_all_behind_the_wall_a_complex_level_ends_at_is_flat_at_the_apron(monkeypatch):
    """Owner 2026-12-31T20:45Z, KPHX 33.436050, -112.009579: "the terrain should all be
    flat at apron level following the wall".  The road and the strip beyond ground that
    no face of the map has are at the apron's level; the low side keeps its own."""
    got, _rep, cs = _complex(monkeypatch, BEHIND, uprights=(60.5,))
    assert got == {(x, y): 6.0 for x in (44.0, 50.0, 53.0, 60.0) for y in (0.0, 40.0)}
    assert [p.z for p in cs.pins if RR.STRIP not in p.source.inputs] == [0.0] * 4


def test_ground_the_map_has_no_face_on_still_hides_any_other_wall(monkeypatch):
    assert _complex(monkeypatch, BEHIND, uprights=(60.5,), levels=())[0] == {}
    assert _strip(BEHIND)[0] == {}


def test_no_level_is_seen_through_a_model_wall_or_brings_the_high_side_down(monkeypatch):
    assert _complex(monkeypatch, BEHIND, uprights=(42.0, 60.5))[0] == {}
    down = {**BEHIND, "apron": (0.0, 40.0, "apron", -3.0)}
    assert _complex(monkeypatch, down, uprights=(60.5,))[0] == {}


#: ... and his road along the wall, up from his level pad to where his shapes end
ENDS = {"apron": (0.0, 40.0, "apron", 6.0), "lot": (40.0, 44.0, "parking_lot", None),
        "object_floor:ag2.4": (44.0, 70.0, "object_pad", lambda p: 7.3 - (p[0] - 44.0) / 26.0),
        "object_floor_wall:ag2.7": (70.0, 71.0, "retaining_wall", None),
        "object_floor:ag2.7": (71.0, 90.0, "object_pad", 0.0)}


def _ends(monkeypatch, *more):
    _got, rep, cs = _complex(monkeypatch, ENDS, (
        (4, "road strip", 44.0, 70.0, 5.9, 4.9), (5, "level pad", 70.0, 90.0, 4.9, 4.9), *more))
    pm = _strip_map(ENDS)[0]
    return {pm.vertices[p.v].xy[0]: round(p.z, 6) for p in cs.pins
            if p.source.inputs == ("object_floor:ag2.4",)}, rep


def test_his_road_that_runs_out_on_ground_he_did_not_shape_meets_ours(monkeypatch):
    """KPHX 33.436081, -112.009249: the end no shape of his meets is his simulator's own
    ground, and no complex's shift lifts that: it comes to the apron, the other end stays."""
    got, rep = _ends(monkeypatch)
    assert got == {44.0: 6.0, 70.0: 6.3} and rep["ends_met"] == 2


def test_his_road_that_goes_on_to_another_shape_keeps_his_heights(monkeypatch):
    got, rep = _ends(monkeypatch, (6, "level pad", 30.0, 44.0, 5.9, 5.9))
    assert got == {44.0: 7.3, 70.0: 6.3} and rep["ends_met"] == 0
