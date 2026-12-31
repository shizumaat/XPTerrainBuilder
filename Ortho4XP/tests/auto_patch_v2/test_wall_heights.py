"""The heights on either side of a wall (``constraints/wall_heights``): owner's answers 1B,
2A, 3B, 4B of 2026-12-29/30, on the maps ``test_wall_bodies`` cuts."""
import dataclasses
import types

import numpy as np
import pytest
import shapely
from auto_patch_v2.constraints import object_floor, water_deck
from auto_patch_v2.constraints import wall_heights as wh
from auto_patch_v2.model.constraints import Band, Linear, Pin
from auto_patch_v2.solve.design_roles import one_way_rulings, ruling_head
from test_wall_bodies import (
    HIGH,
    LAW,
    LOW,
    STRAIGHT,
    Dem,
    case,
    lot,
    offset,
    solid,
)


def planar(walls, faces, dem_z=HIGH):
    """The map of ``faces``, as far as the rows read one."""
    ids, out = {}, {}

    def ring(r):
        return tuple(ids.setdefault(p, len(ids)) for p in list(r.coords)[:-1])
    for n, (p, at) in enumerate(faces):
        out[n] = types.SimpleNamespace(role=at.role, ref=at.ref, ring=ring(p.exterior),
                                       holes=[ring(h) for h in p.interiors])
    on = {v: set() for v in ids.values()}
    for n, f in out.items():
        for r in (f.ring, *f.holes):
            for v in r:
                on[v].add(n)
    return types.SimpleNamespace(
        vertices={v: types.SimpleNamespace(xy=p, incident_faces=on[v], dem_z=dem_z)
                  for p, v in ids.items()},
        faces=out, ring_vertices=lambda r: r, walls=walls, authored_shift=None)


def rows(line, *args, ground=None, as_high=False, **kw):
    """``{point: its height}, {point: its ceiling}, the map``."""
    walls, faces, _report = case(line, *args, **kw)
    if as_high:
        walls = dataclasses.replace(walls, top=np.full(len(walls), walls.top.max()),
                                    high=np.full(len(walls), walls.high.max()))
    pm = planar(walls, faces)
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(
        authored_ground=ground, dem=Dem(shapely.box(-30, -40, 30, 0))))
    at = {v: x.xy for v, x in pm.vertices.items()}
    return ({at[r.v]: r.z for r in got if isinstance(r, Pin)},
            {at[r.v]: r.hi for r in got if isinstance(r, Band)}, pm)


def test_open_ground_behind_is_level_to_the_wall_and_never_over_its_top():
    """1B, away from the wall's ends."""
    for top in (HIGH - 1.0, HIGH + 1.0):
        pins, _c, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, top))
        behind = [z for (x, y), z in pins.items() if abs(x) < 22.1 and 0.1 < y < 0.3]
        assert behind and np.allclose(behind, min(top, HIGH), atol=0.02)


def test_open_ground_before_a_wall_is_in_the_map_at_its_own_survey():
    """KBIL 45.802393,-108.533041: a road behind the wall and nothing of ours before it: the
    tile showed the survey there, smeared up to the wall's top."""
    from auto_patch_v2.planar import wall_bodies as wb
    road = lot(STRAIGHT, 0.6, role="service_road")
    tris, dem = solid(STRAIGHT, 0.3, HIGH), Dem(shapely.box(-30, -40, 30, 0))
    walls = wb.read((np.array(tris, float), np.zeros(len(tris), int)), [], [(road[2], road[0])],
                    dem, {}, LAW)
    faces, report = wb.cut([(road[2], types.SimpleNamespace(
        role=road[0], ref=road[1], polygon=road[2]))], walls, [], dem,
        lambda role, ref, q: types.SimpleNamespace(role=role, ref=ref, polygon=q))
    assert not wb.faults(report)
    pm = planar(walls, faces)
    pins = {pm.vertices[r.v].xy: r.z for r in wh.wall_rows(pm, LAW, types.SimpleNamespace(
        authored_ground=None, dem=dem)) if isinstance(r, Pin)}
    before = {p: z for p, z in pins.items() if p[1] < 0.01}
    assert min(y for _x, y in before) < -5.0 and max(y for _x, y in before) > -0.01
    assert np.allclose([z for (x, _y), z in before.items() if abs(x) < 29.0], LOW, atol=0.05)


def test_a_wall_sets_no_height_before_it_nor_on_pavement_between_two():
    """2026-12-30: each side keeps the author's or our pavement's, and reads its own survey."""
    pins, ceilings, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0))
    assert pins and min(y for _x, y in (*pins, *ceilings)) > 0.1
    tris = solid(STRAIGHT, 0.2, LOW + 2.5) + solid(offset(STRAIGHT, 2.2), 0.2, HIGH + 1.0)
    pins, _c, _pm = rows(STRAIGHT, tris, [
        ("groundside_pavement", "lot", shapely.box(-30, 0.2, 30, 2.2)), lot(STRAIGHT, 2.6)])
    assert not [y for _x, y in pins if 0.1 < y < 2.3]


def test_open_ground_behind_a_wall_covers_no_road_the_pack_draws(monkeypatch):
    """KPHX 33.434871,-112.002132: his road 1.4 m behind the wall, our ground 2.1 m over it."""
    road = HIGH - 2.0
    monkeypatch.setattr(wh, "undersides", lambda _limits, xy, _near: np.full(len(xy), road))
    walls, faces, _report = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0))
    pm = planar(walls, faces)
    pm.authored_ground = types.SimpleNamespace(limits=lambda: ("a road",))
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(authored_ground=None))
    at = {pm.vertices[r.v].xy: r.z for r in got if isinstance(r, Pin)}
    far = [z for (_x, y), z in at.items() if y > 0.8]
    assert far and max(far) < road
    assert max(z for (_x, y), z in at.items() if 0.1 < y < 0.3) == pytest.approx(HIGH, abs=0.02)


def test_open_ground_slopes_down_before_the_walls_end():
    """4B: low where the wall stops, whole twice the drop before it."""
    pins, _c, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0))
    at_wall = {x: z for (x, y), z in pins.items() if 0.1 < y < 0.3}
    assert at_wall[min(at_wall)] == pytest.approx(LOW, abs=0.05)
    assert at_wall[max(at_wall)] == pytest.approx(LOW, abs=0.05)
    start = min(at_wall, key=lambda x: abs(x - (30.0 - 2.0 * (HIGH - LOW))))
    assert abs(start - 20.0) < 0.3 and at_wall[start] == pytest.approx(HIGH, abs=0.2)


def test_pavement_behind_a_wall_comes_down_to_its_top():
    """2A: no height, a ceiling at the top, at the wall alone."""
    pins, ceilings, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH - 1.0), [lot(STRAIGHT)])
    assert not pins
    assert ceilings and all(abs(y - 0.2) < 0.01 for _x, y in ceilings)
    assert np.allclose(list(ceilings.values()), HIGH - 1.0)


def test_an_apron_behind_a_wall_takes_no_height_from_it():
    pins, ceilings, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH - 1.0),
                               [lot(STRAIGHT, role="apron")])
    assert not pins and not ceilings


def test_ground_beside_an_apron_is_no_higher_than_it_for_a_walls_top():
    """KPHX 33.436306,-111.991805: a lip 0.8 m over the apron, as high as the wall's top."""
    walls, faces, _r = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 0.8), [
        lot(STRAIGHT, 6.0, role="apron"),
        *(("graded_strip", f"zone{x}", shapely.box(x, 0, x + 6, 6)) for x in range(-30, 30, 6))])
    pm = planar(walls, faces, HIGH)
    walls.beyond[:] = HIGH + 3.0
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(authored_ground=None))
    z = {v: HIGH for v in pm.vertices}
    out = {r.follows: ((r.lo + r.hi) / 2.0 - sum(c * z[u] for u, c in r.terms if u != r.follows))
           for r in got if isinstance(r, Linear)}
    behind = {v for v, x in pm.vertices.items() if 0.1 < x.xy[1] < 0.3}
    assert len(behind & set(out)) > 3 and max(out.values()) <= HIGH + 1e-6
    assert not any(r.z > HIGH for r in got if isinstance(r, Pin))


@pytest.mark.parametrize("half", [6.0, 30.0])
def test_a_short_wall_holds_its_ground_between_its_two_ends(half):
    """KPHX 33.431605,-112.037542: the slopes to its two ends met, and the ground was a pit."""
    pins, _c, _pm = rows([(-half, 0), (half, 0)], solid([(-half, 0), (half, 0)], 0.2, HIGH + 1.0))
    at_wall = {x: z for (x, y), z in pins.items() if 0.1 < y < 0.3}
    slope = min(2.0 * half / 3.0, 2.0 * (HIGH - LOW))
    whole = [z for x, z in at_wall.items() if abs(x) <= half - slope + 0.4]
    assert whole and np.allclose(whole, HIGH, atol=0.3)
    assert min(at_wall.values()) == pytest.approx(LOW, abs=0.05)


def test_no_height_is_carried_past_the_strip_beside_a_wall():
    """KMRY 36.584206,-121.831980: a road's level went 17 m through open ground to a wall."""
    walls, faces, _r = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0))
    far = shapely.box(-30, -57, 30, -40)
    faces.append((far, types.SimpleNamespace(role="groundside_pavement", ref="wall_ground:99")))
    pm = planar(walls, faces)
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(
        authored_ground=None, dem=Dem(shapely.box(-30, -40, 30, 0))))
    assert got and all(pm.vertices[r.v].xy[1] > -5.0 for r in got if isinstance(r, Pin))


def test_ground_behind_a_wall_stays_under_a_floor_its_model_draws_there():
    """KMSO 46.919811,-114.084779, KMRY 36.586822,-121.850402: half a metre under it."""
    floor = HIGH - 1.0
    p = np.array([(x, y, floor) for x in np.arange(-30, 30.5, 0.5) for y in (0.5, 1.0)])
    pins, _c, _pm = rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0), ground=types.SimpleNamespace(
        ground=lambda: [], limits=lambda: (), treads=(p, np.zeros(len(p), int))))
    behind = [z for (x, y), z in pins.items() if abs(x) < 20.1 and 0.1 < y < 0.3]
    assert behind and np.allclose(behind, floor - 0.5)


def test_a_shelf_between_two_walls_is_at_the_front_ones_top():
    """3B."""
    tris = solid(STRAIGHT, 0.2, LOW + 2.5) + solid(offset(STRAIGHT, 2.2), 0.2, HIGH + 1.0)
    pins, _c, _pm = rows(STRAIGHT, tris, [lot(STRAIGHT, 2.6)])
    shelf = [z for (_x, y), z in pins.items() if 0.1 < y < 2.3]
    assert shelf and np.allclose(shelf, LOW + 2.5)


def his(low, high, z):
    return types.SimpleNamespace(structure=0, polygon=shapely.box(-40, low, 40, high),
                                 at=lambda xy: np.full(len(xy), z))


@pytest.mark.parametrize("as_high", [False, True])
def test_ground_of_his_between_two_walls_takes_no_height_from_them(as_high):
    """KPHX 33.434665,-112.003938: he drew 338.9 between them; 1B and 3B are for ground nobody
    drew; there both walls are as high as each other."""
    tris = solid(STRAIGHT, 0.2, LOW + 2.5) + solid(offset(STRAIGHT, 2.2), 0.2, HIGH + 1.0)
    pins, ceilings, _pm = rows(STRAIGHT, tris, [lot(STRAIGHT, 2.6)], as_high=as_high,
                               ground=types.SimpleNamespace(
                                   stated=True, ground=lambda: [his(0, 3, LOW + 0.4)]))
    between = [y for _x, y in pins if 0.1 < y < 2.3]
    assert not between and any(0.1 < y < 2.3 for _x, y in ceilings)


def low_airport(walls, faces, level=LOW):
    """``(the map, the airport, its floor)`` of the pit of ``case``."""
    pit = next(p for p, r in faces if r.ref.startswith("object_floor"))
    xy = np.array(shapely.get_coordinates(shapely.envelope(pit)))[:4]
    tri = np.c_[xy, np.full(4, level)]
    floor = types.SimpleNamespace(kind="authored", id="object_floor:ag0.0", object_id="", z=level,
                                  faces=np.array([tri[[0, 1, 2]], tri[[0, 2, 3]]]))
    airport = types.SimpleNamespace(icao="", dem=Dem(shapely.box(-30, -40, 30, 0)), frame=types
                                    .SimpleNamespace(transformers=lambda: (None, lambda x, y: (x, y))))
    return planar(walls, faces), airport, {floor.id: floor}


def test_pavement_past_a_walls_end_keeps_its_height_there():
    """4B: no floor states a height where the two meet past the end."""
    walls, faces, _r = case(STRAIGHT, solid([(-30, 0), (0.3, 0)], 0.2, HIGH + 1.0),
                            [lot(STRAIGHT, role="service_road")])
    pm, airport, floors = low_airport(walls, faces)
    kept = [pm.vertices[v].xy for v in wh.kept_from_low(pm, LAW, airport, floors)]
    assert kept and all(0.0 < x < 4.0 and abs(y) < 0.1 for x, y in kept)


@pytest.mark.parametrize("pieces", [0, 2])
def test_rule_2_low_ground_gives_aircraft_pavement_no_height(pieces):
    """KPHX 33.434579,-111.992583: 7.5 m between two pieces of a wall, the apron at 344 and his
    floor at 339 one edge: none of its points takes the floor's height.  1 m under it, they do."""
    edge = shapely.segmentize(shapely.LineString(STRAIGHT), 2.5)
    walls, faces = None, [
        (shapely.Polygon([*edge.coords, (30, y), (-30, y)]), types.SimpleNamespace(
            role=role, ref=ref)) for y, role, ref in (
                (-40, "object_pad", "object_floor:ag0.0"), (40, "apron", "lot"))]
    if pieces:
        walls, faces, _r = case(STRAIGHT, [t for a, b in ((-30, -3.75), (3.75, 30)) for t in solid(
            [(a, 0), (b, 0)], 0.2, HIGH + 1.0)], [lot(STRAIGHT, role="apron")])
    for level, held in ((LOW, True), (HIGH - 1.0, False)):
        pm, airport, floors = low_airport(walls, faces, level)
        shared = {v for v, x in pm.vertices.items() if {"apron", "object_pad"} <= {
            pm.faces[f].role for f in x.incident_faces}}
        kept = wh.kept_from_low(pm, LAW, airport, floors)
        assert shared and (kept == shared if held else not kept)
        assert not held or object_floor._kept_airside(pm, LAW, airport, floors, [*floors], 0.0,
                                                      kept)[0] >= shared


def ends_of(walls):
    return sorted(round(float(x), 1) for x in walls.front[walls.ends][:, 0])


def test_a_walls_corner_into_another_is_no_end():
    """KPHX: where two walls meet, the ground behind them sloped down to the yard."""
    line = [(-30, 0), (0, 0), (0, 12), (30, 12)]
    tris = [t for a, b in zip(line, line[1:], strict=False) for t in solid([a, b], 0.2, HIGH + 1.0)]
    walls, _f, _r = case(line, tris)
    assert ends_of(walls) == pytest.approx([-30.0, 30.0], abs=0.6)


@pytest.mark.parametrize("role", ["service_road", "groundside_pavement"])
def test_the_road_behind_a_wall_carries_its_level_to_it(role):
    """KPHX 33.436148,-111.999673: the street lay at 344.5, the ground at the wall 0.6 m under
    it; the strip between them follows the street."""
    walls, faces, _r = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0), [
        lot(STRAIGHT, 6.0, role=role),
        *(("graded_strip", f"zone{x}", shapely.box(x, 0, x + 6, 6)) for x in range(-30, 30, 6))])
    pm = planar(walls, faces, HIGH + 0.4)
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(
        authored_ground=None))
    tied = {r.follows[0] if isinstance(r.follows, tuple) else r.follows: r for r in got
            if isinstance(r, Linear)}
    at = [v for v, x in pm.vertices.items() if abs(x.xy[0]) < 15.0 and 0.1 < x.xy[1] < 0.3]
    assert len(at) > 3 and all(v in tied for v in at)
    assert not {r.v for r in got if isinstance(r, Pin)} & set(at)


def test_open_ground_at_an_end_the_street_comes_to_keeps_its_height():
    """4B: the slope is past the end there, not before it."""
    street = ("service_road", "lot", shapely.box(-30, 0, 30, 3).union(shapely.box(27, 0, 36, 40)))
    for by, slopes in ((street, True), (("graded_strip", "zone", street[2]), False)):
        walls, faces, _r = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0), [by])
        pm = planar(walls, faces, HIGH)
        his = wh._Behind(pm, walls, LAW, lambda _xy: None)
        assert his.at_ends(walls.low).any() == slopes


def test_the_edge_of_a_wall_reads_the_ground_and_an_aircraft_s_edge_does_not():
    """KBIL 45.802225,-108.540054: a lot along a wall took the survey's smear for its height."""
    from auto_patch_v2.model.structures import WALL_BODY_REF
    from auto_patch_v2.planar.build import _airside_vertices
    faces = {n: types.SimpleNamespace(side=s, ref=r) for n, (s, r) in enumerate((
        ("airside", WALL_BODY_REF), ("airside", "taxi"), ("groundside", "lot")))}
    assert _airside_vertices(faces, {0: {1, 2, 3}, 1: {3, 4}, 2: {1, 2}}) == {3, 4}


def test_only_the_groundsides_ground_stands_at_what_it_reads_at_a_wall():
    """KMRY 36.582675,-121.838831: a lot in the ring a house's wall cuts sank 7.1 m."""
    from auto_patch_v2.model.lot_ground import wall_edge_vertices

    def held(role):
        walls, faces, _r = case(STRAIGHT, solid(STRAIGHT, 0.5, HIGH), [lot(STRAIGHT, role=role)])
        pm = planar(walls, faces)
        return {pm.vertices[v].xy for v in wall_edge_vertices(pm, LAW)}
    back = held("groundside_pavement")
    assert back and all(y > 0.4 for _x, y in back)
    assert not any(y > 0.4 for _x, y in held("apron"))


def test_the_ground_by_a_road_behind_a_wall_follows_it_and_never_leads_it():
    """KMRY 36.582183,-121.833109: a road 5 m behind a wall came down 3.4 m with the ground
    that slopes to the wall's end.  That ground follows the road, one way, and slopes at the
    wall alone."""
    walls, faces, _r = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0), [
        ("service_road", "road", shapely.box(-40, 6.1, 40, 12.0)),
        *(("graded_strip", f"zone{x}", shapely.box(x, 0, x + 6, 6)) for x in range(-30, 30, 6))])
    pm = planar(walls, faces)
    got = wh.wall_rows(pm, LAW, types.SimpleNamespace(authored_ground=None))
    ties = [r for r in got if isinstance(r, Linear)]
    assert ties
    for r in ties:
        assert ruling_head(r) in one_way_rulings(LAW) and r.lo < r.hi
    by_road = {v for v, x in pm.vertices.items() if abs(x.xy[1] - 6.0) < 0.01}
    assert all(sum(c for u, c in r.terms if u != r.follows) == pytest.approx(-1.0)
               for r in ties if r.follows in by_road)
    assert not any(r.v in by_road for r in got if isinstance(r, Pin))


def test_open_ground_at_an_end_slopes_no_lower_than_what_he_drew_before_it():
    """KMRY 36.587006,-121.851073: at the head of his stair a ditch behind the wall ran down
    to the stair's foot."""
    from auto_patch_v2.geom.authored_ground import Shape
    head = LOW + 3.0
    stair = Shape("pad", 0, 0, ((-31, -9), (31, -9), (31, 0), (-31, 0)), (head,) * 4, cls="plan")
    his = types.SimpleNamespace(ground=lambda: [stair], limits=lambda: ())
    behind = [min(z for (_x, y), z in rows(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0), ground=g)[
        0].items() if 0.1 < y < 0.3) for g in (None, his)]
    assert behind[0] < head - 1.0 and behind[1] >= head - 0.01


def test_his_pads_edge_at_a_walls_foot_holds_no_pavement_over_it():
    """KPHX 33.434706,-112.004325: a taxiway's edge 5.7 m down, in a hole of its own."""
    walls, faces, _report = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH),
                                 [lot(STRAIGHT, 0.4, role="cross_connector")])
    for z, held in ((LOW, 0), (HIGH, 1)):
        pm = planar(walls, faces)
        line = types.SimpleNamespace(pts=((-20.0, 0.0), (20.0, 0.0)), z=(z, z), structure=0,
                                     n=0, meets="airside")
        pm.authored_ground = types.SimpleNamespace(of=lambda _kind, line=line: (line,))
        pm.authored_shift, pm.water_decks, pm.breaklines = {0: 0.0}, (), {}
        assert len(water_deck.anchors(pm, LAW, {})) == held


@pytest.mark.parametrize("goes_on", [False, True])
def test_a_road_he_draws_up_to_a_wall_is_no_ceiling_behind_it(monkeypatch, goes_on):
    """KPHX 33.434832,-112.007519: the road behind the wall, and a junction with it, 0.6 m
    down.  One that goes on behind the wall is over the ground there."""
    walls, faces, _report = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH), [lot(STRAIGHT)])
    pm = planar(walls, faces)
    pm.authored_ground = types.SimpleNamespace(limits=lambda: ("a road",))
    monkeypatch.setattr(object_floor, "undersides", lambda _limits, xy, _near: np.where(
        goes_on | (np.asarray(xy)[:, 1] < 0.3), LOW + 1.0, np.inf))
    at_wall = [r for r in object_floor._road_ceilings(pm, LAW, set())
               if 0.1 < pm.vertices[r.v].xy[1] < 0.3]
    assert bool(at_wall) == goes_on


def test_the_survey_at_a_wall_is_no_ground_of_what_stands_above_it():
    walls, _faces, _report = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH))
    at = {(0.0, 0.4): HIGH, (0.0, 4.0): LOW, (0.0, 5.0): HIGH, (0.0, 30.0): LOW, (0.0, -5.0): LOW}
    assert walls.blind_survey(list(at), np.array(list(at.values()))).tolist() == [
        True, True, False, False, False]
