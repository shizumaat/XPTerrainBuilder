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
from auto_patch_v2.law import Law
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


def _strip(columns, bands=(), linears=(), dem=10.0, walls=None):
    """``({(x, y): level pinned}, the counts, the set)`` of :func:`RR._level_to_walls`."""
    from auto_patch_v2.model.constraints import ConstraintSet
    pm, levels, pins = _strip_map(columns, dem)
    pm.walls = walls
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
    assert rep == {"recognised": 4, "senior": 0, "transition": 0, "pinned": 4}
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


def test_a_lot_behind_a_wall_takes_no_level_seen_round_its_end():
    """KMSO 46.920063,-114.085147: a lot was pinned 1.5 m down to the ramp before the wall."""
    behind = types.SimpleNamespace(half_way=lambda _pm, xy: np.where(xy[:, 1] > 20.0, 8.0, np.nan))
    assert _strip(STRIP, walls=behind)[0] == {(x, 0.0): 6.0 for x in (53.0, 60.0)}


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
