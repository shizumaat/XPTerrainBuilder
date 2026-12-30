"""A road or a lot between fixed ground and a wall lies level with that
ground (``constraints/road_ramp._level_to_walls``; KPHX Terminal 4)."""
from __future__ import annotations

import types

import numpy as np

from auto_patch_v2.constraints import road_ramp as RR
from auto_patch_v2.law import Law

LAW = Law.for_airport("KATL")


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
