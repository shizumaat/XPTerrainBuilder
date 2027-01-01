"""#2396 (owner RULINGS 2026-12-08v): a pack-deck tunnel -- hard-deck plates
laid along a mapped bore -- is cut as ONE trench over its full length, the
plates and the gaps between them (``planar/pack_deck_trench``)."""
from __future__ import annotations

import math
import types

import pytest
from auto_patch_v2.airport import obj8 as O
from auto_patch_v2.planar import pack_deck_trench as PDT
from shapely.geometry import box as _sbox
from shapely.ops import unary_union
from test_hanging_objects1298 import LAW, THICK, _box, _write

#: four plates 36 m wide along z (authored), YBBN's layout in round numbers
_BANDS = ((0.0, 13.0), (40.0, 100.0), (136.0, 197.0), (224.0, 237.0))


def _deck(tmp_path, bands, wide=36.0):
    comps = [_box(-wide / 2, z0, wide, z1 - z0, 0.3, y0=1.8) for z0, z1 in bands]
    return _write(tmp_path / "deck.obj", comps, hard=set(range(len(comps))))


def _placed(path, bands, wide=36.0, oid="obj1"):
    deck = unary_union([_sbox(-wide / 2, -z1, wide / 2, -z0) for z0, z1 in bands])
    return types.SimpleNamespace(
        id=oid, path=f"objects/{oid}.obj", resolved=path, xy=(0.0, 0.0), heading_deg=0.0,
        kind="OBJECT_MSL", anchor_z=0.9, agl_m=0.0, deck_kind="flag",
        hard_deck=deck, deck_top_z=3.0, plan_bbox=deck.envelope)


def _ground(_x, _y):
    return 1.1


def _msl(*objs):
    """The OBJECT_MSL rows' elevations (``below_grade_witness.zero_of``)."""
    return {q.id: q.anchor_z for q in objs}


def _bore(y0=0.0, y1=-237.0, x=0.0):
    return types.SimpleNamespace(id=-1, points=[(x, y0), (x, y1)],
                                 tags={"highway": "unclassified", "tunnel": "yes"})


def test_plates_along_a_bore_are_one_trench_over_its_full_length(tmp_path):
    cache = O.ResourceCache(THICK)
    o = _placed(_deck(tmp_path, _BANDS), _BANDS)
    floors, notes = PDT.pack_deck_trench_floors([o], cache, LAW, _ground, [_bore()], msl=_msl(o))
    assert len(floors) == 1, notes
    f = floors[0]
    tn = LAW.tables.structures.tunnel
    # no interior runs on past the plates: both ends are the mapped mouths'
    assert len(f.open_ends) == 2 and f.clearance_m == 0.0 and f.kind == PDT.DECK_TRENCH
    minx, miny, maxx, maxy = f.footprint.bounds
    # 12-08y (1): the wall's rim (the void band, half a wall thickness out
    # of the cut) stands ``wall_gap_m`` inside the roof's sides
    assert abs((maxy - miny) - 237.0) < 0.5
    inset = float(tn.wall_gap_m) + 0.5 * float(tn.object.wall_face_max_thickness_m)
    assert abs((maxx - minx) - (36.0 - 2.0 * inset)) < 1e-6
    # the floor is FLAT under plates and gaps: the lowest end-line ground
    # less the slab (0.3) less the clearance
    want = 1.1 - 0.3 - float(tn.clearance_m)
    assert abs(f.floor_z - want) < 1e-6
    assert abs(f.faces[:, :, 2].max() - want) < 1e-6
    # no lift: the frame keeps its authored zero (the plates are seated on
    # their own end lines by the object stage, ``airport/trench_bands``)
    assert len(f.seats) == 1 and abs(f.seats[0][2] - 0.9) < 1e-6
    # the rim stands on its ground beside the plates and the gaps (12-08y
    # (1): the slabs and the louvres rest on ground), never across an open
    # end, where the mapped mouth's road runs out at the floor
    from shapely.geometry import Point
    band = 0.5 * float(tn.object.wall_face_max_thickness_m)
    assert f.rim_tops and all(abs(dz - (1.1 - 0.9)) < 1e-6 for _x, _y, dz in f.rim_tops)
    assert not any(Point(x, y).distance(ln) <= band + 0.5
                   for x, y, _dz in f.rim_tops for ln in f.open_ends)


def test_side_stations_run_along_the_bores():
    """A plate's END LINES are its two sides along the bores, stationed at
    the middles of equal pieces (``side_stations``)."""
    sa, sb = PDT.side_stations(_sbox(-18.0, -100.0, 18.0, -40.0), (0.0, 1.0), 5.0)
    assert len(sa) == len(sb) == 12
    assert {frozenset({round(x, 6) for x, _y in q}) for q in (sa, sb)} == {
        frozenset({-18.0}), frozenset({18.0})}
    assert abs(min(y for _x, y in sa) + 97.5) < 1e-6


def test_a_route_across_a_gap_refuses_the_trench(tmp_path):
    """12-08y: the gap pavement is the roof's cover, never airside -- an
    apt.dat taxi route crossing a gap refuses the trench, named."""
    cache = O.ResourceCache(THICK)
    o = _placed(_deck(tmp_path, _BANDS), _BANDS)
    nodes = {1: types.SimpleNamespace(xy=(-60.0, -20.0)),
             2: types.SimpleNamespace(xy=(60.0, -20.0))}
    ap = types.SimpleNamespace(runways=(), pavements=(), taxi_nodes=nodes,
                               taxi_edges=(types.SimpleNamespace(a=1, b=2),))
    floors, notes = PDT.pack_deck_trench_floors([o], cache, LAW, _ground, [_bore()],
                                                msl=_msl(o), airport=ap)
    assert floors == [] and any("REFUSED" in n and "gap(s)" in n for n in notes), notes


def test_decks_across_a_road_are_no_trench(tmp_path):
    """Two 60 m decks carrying pavement ACROSS a road (their long sides
    across it) with nothing between them: bridges, never a roof."""
    bands = ((0.0, 13.0), (30.0, 43.0))
    cache = O.ResourceCache(THICK)
    o = _placed(_deck(tmp_path, bands, wide=60.0), bands, wide=60.0)
    floors, _n = PDT.pack_deck_trench_floors([o], cache, LAW, _ground, [_bore(5.0, -50.0)],
                                             msl=_msl(o))
    assert floors == []


def test_no_bore_under_the_plates_is_no_trench(tmp_path):
    cache = O.ResourceCache(THICK)
    o = _placed(_deck(tmp_path, _BANDS), _BANDS)
    floors, _n = PDT.pack_deck_trench_floors([o], cache, LAW, _ground, [_bore(x=80.0)], msl=_msl(o))
    assert floors == []


def _interior(tmp_path, z0=-61.0, z1=298.0, wide=36.0):
    """Two barrier walls 1 m tall along the trench's sides, running 61 m on
    past each end of the plates (YBBN's interior in round numbers)."""
    comps = [_box(-wide / 2, z0, 0.3, z1 - z0, 1.0, y0=0.0),
             _box(wide / 2 - 0.3, z0, 0.3, z1 - z0, 1.0, y0=0.0)]
    return _write(tmp_path / "interior.obj", comps)


def test_the_interior_running_on_past_the_plates_ramps_the_trench_to_the_ground(tmp_path):
    cache = O.ResourceCache(THICK)
    o = _placed(_deck(tmp_path, _BANDS), _BANDS)
    mate = types.SimpleNamespace(id="obj2", path="objects/obj2.obj",
                                 resolved=_interior(tmp_path), xy=(0.0, 0.0), heading_deg=0.0,
                                 kind="OBJECT_MSL", anchor_z=2.5, agl_m=0.0, deck_kind="",
                                 hard_deck=None, deck_top_z=None, plan_bbox=None)
    # the south road turns back beside the ramp further on: only its run
    # from the far line is the ramp's
    road2 = types.SimpleNamespace(id=-3, points=[(0.0, -237.0), (0.0, -400.0), (-60.0, -400.0),
                                                 (-60.0, -250.0)],
                                  tags={"highway": "unclassified"})
    road = types.SimpleNamespace(id=-2, points=[(0.0, 200.0), (0.0, 0.0)],
                                 tags={"highway": "unclassified"})
    floors, notes = PDT.pack_deck_trench_floors([o, mate], cache, LAW, _ground,
                                                [_bore(), road, road2], msl=_msl(o, mate))
    assert len(floors) == 1, notes
    f = floors[0]
    assert f.open_ends == ()
    g = float(LAW.tables.structures.tunnel.ramp_grade)
    # 12-08y (3): the ramp toe is the outermost plate's edge; the design
    # grade to the interior's far line (61 m), then on along each road
    need = (1.1 - f.floor_z) / g
    assert need > 61.0 + 2.0
    minx, miny, maxx, maxy = f.footprint.bounds
    assert abs(maxy - need) < 1.5 and abs(miny + 237.0 + need) < 1.5
    z = f.faces[:, :, 2]
    # flat under the plates, climbing to the ground at both far ends
    assert abs(z.min() - f.floor_z) < 1e-6 and abs(z.max() - 1.1) <= 0.05 + 1e-6
    # no lift: every row keeps its authored zero
    assert {q[0]: round(q[2], 6) for q in f.seats} == {"obj1": 0.9, "obj2": 2.5}


def test_a_ramp_follows_its_curving_road(tmp_path):
    """12-08y (3): past the interior's far line the run-out follows the
    road's own line, a curve too (the owner's curved north ramp)."""
    cache = O.ResourceCache(THICK)
    o = _placed(_deck(tmp_path, _BANDS), _BANDS)
    mate = types.SimpleNamespace(id="obj2", path="objects/obj2.obj",
                                 resolved=_interior(tmp_path), xy=(0.0, 0.0), heading_deg=0.0,
                                 kind="OBJECT_MSL", anchor_z=2.5, agl_m=0.0, deck_kind="",
                                 hard_deck=None, deck_top_z=None, plan_bbox=None)
    curve = types.SimpleNamespace(id=-2, points=[(-80.0, 70.0), (0.0, 70.0), (0.0, 0.0)],
                                  tags={"highway": "unclassified"})
    road2 = types.SimpleNamespace(id=-3, points=[(0.0, -237.0), (0.0, -400.0)],
                                  tags={"highway": "unclassified"})
    floors, notes = PDT.pack_deck_trench_floors([o, mate], cache, LAW, _ground,
                                                [_bore(), curve, road2], msl=_msl(o, mate))
    assert len(floors) == 1, notes
    minx, _miny, _maxx, maxy = floors[0].footprint.bounds
    # the strip turns west with the road at y 70, past the trench's side
    assert maxy < 80.0 and minx < -30.0


def test_a_ramp_keeps_its_grade_and_goes_on_past_its_ways_end():
    """RULINGS 2026-11-19s (3a): straight up at the design grade where the ground
    climbs too, on along every way joined at the end of the road's own (MEASURED
    YBBN: the way ends 24 m short of the ground at a T of two others)."""
    from auto_patch_v2.planar.deck_trench_runout import runouts
    from shapely.geometry import LineString
    g = float(LAW.tables.structures.tunnel.ramp_grade)
    way = ("a", LineString([(0.0, -5.0), (0.0, 40.0)]), 3.0)
    legs = [("b", LineString([(0.0, 40.0), (200.0, 40.0)]), 3.0),
            ("c", LineString([(-200.0, 40.0), (0.0, 40.0)]), 3.0)]
    axis = ((0.0, 0.0), (0.0, 1.0), -50.0, 0.0)

    def run(roads, ground):
        return runouts(_sbox(-9.0, -50.0, 9.0, 0.0), axis, 1.0, lambda _x, _y: -3.0, roads,
                       ground, LAW)
    for roads, ends in (([way, *legs], {(20.0, 40.0), (-20.0, 40.0)}), ([way], {(0.0, 60.0)})):
        got = run(roads, lambda _x, _y: 0.0)
        assert {tuple(round(c, -1) for c in r.line.coords[-1]) for r in got} == ends
        assert all(r.residual <= 0.05 for r in got)
        # (nor does a road's edge step where it turns off: just short of the corner
        # and just past it)
        for r in got if len(got) > 1 else ():
            side = math.copysign(3.0, r.line.coords[-1][0])
            assert abs(r.z_at(side, 36.5) - r.z_at(1.5 * side, 37.5)) < 4.0 * g
    (r,) = run([way], lambda _x, y: 0.04 * y)      # (the old profile closed on it at 2 g)
    assert r.residual <= 0.05 and max(
        (z1 - z0) / (s1 - s0) for (s0, z0), (s1, z1) in zip(r.profile, r.profile[1:],
                                                            strict=False)) <= g + 1e-9


#: where the tunnel of the made-up airport stands, clear of its pavement, and the
#: height its author gives the rows
_AT, _Z = (20.0060, 9.9975), 97.0


def _tunnel_world(tmp_path, monkeypatch, bands):
    """The made-up airport, its pack with no ground of its own: a frame whose plates lie
    on ``bands`` over a mapped bore (its barrier on the second, all at a fixed height)."""
    import authored_world as AW
    from auto_patch_v2.airport import basin_witness as W
    (_lon, lat), m = _AT, 1.0 / 110612.0
    way = types.SimpleNamespace

    def roads(to_xy):
        x, y = map(float, to_xy(*_AT))
        for i, (a, b), tags in ((-1, (0.0, -237.0), {"tunnel": "yes"}), (-2, (150.0, 0.0), {}),
                                (-3, (-237.0, -390.0), {})):
            yield AW.OsmWay(i, "roads", ((x, y + a), (x, y + b)), False,
                            {"highway": "unclassified", **tags})
    p = AW.pack(tmp_path, None)
    AW.models(p)
    _deck(p / "objects", bands)
    _write(p / "objects" / "bar.obj", [_box(-9.0, 0.0, 18.0, 0.5, 1.0)])
    (p / "objects" / "lamp.obj").write_text(
        "I\n800\nOBJ\n\nLIGHT_PARAM full_custom_halo_night 0 8 0 1 1 1 1 60 0 -1 0 1\n",
        encoding="utf-8", newline="\n")
    real = W.rows_at_tunnels
    monkeypatch.setattr(W, "rows_at_tunnels", lambda dumps, root, place_at, ours, _ways, law: real(
        dumps, root, place_at, ours, [way(id=w.id, points=w.points, tags=w.tags)
                                      for w in roads(place_at)], law))
    return AW.build(tmp_path, monkeypatch, doc=None, roads=roads, placed=(
        ("objects/bar.obj", "OBJECT_MSL", _AT[0], lat - 45.0 * m, _Z + 2.1, 0.0),
        ("objects/deck.obj", "OBJECT_MSL", *_AT, _Z, 0.0),
        # a lamp laid on the second plate, one in the open part
        ("objects/lamp.obj", "OBJECT", _AT[0], lat - 50.0 * m, 0.0, ""),
        ("objects/lamp.obj", "OBJECT", _AT[0], lat - 25.0 * m, 0.0, "")))


def test_a_pack_read_off_its_models_gets_its_tunnel_cut_and_its_decks_seated(tmp_path, monkeypatch):
    """MEASURED YBBN: no object of such a pack reached the trench reader, the tunnel was
    filled and the plates stood 3-4 m over the taxiway at their author's height."""
    import json

    from auto_patch_v2.airport.object_floor import BANDS_KEY, FRAME_SEAT
    w = _tunnel_world(tmp_path, monkeypatch, _BANDS)
    assert [o.path for o in w.airport.authored_ground.tunnel_rows] == [
        "objects/bar.obj", "objects/deck.obj", "objects/lamp.obj"]
    assert w.airport.dsf_objects == ()
    (f,) = [f for f in w.pm.object_floors if f.kind == PDT.DECK_TRENCH]
    assert len(f.decks) == 4
    cut = {v for q in w.pm.faces.values() if q.ref.split("#")[0] == f.id
           for v in w.pm.ring_vertices(q.ring)}
    assert cut and max(float(w.z[v]) for v in cut) < 100.584 - 5.0
    # the airside is solved as if there were no tunnel (RULINGS 2026-11-19s): none on its
    # map, and the plates state no row
    from auto_patch_v2.constraints.edge_deck import edge_deck_rows
    from auto_patch_v2.model.stage_one import stage_one
    from auto_patch_v2.pipeline.trench_publication import clearances, short_lines
    from auto_patch_v2.planar.object_floor_cells import author_deck_trenches
    with stage_one():
        assert author_deck_trenches(w.airport, None, LAW) == ([], [])
    assert edge_deck_rows(w.pm, LAW, w.airport) == []
    way = types.SimpleNamespace
    x0, y0, x1, y1 = f.footprint.buffer(99.0).bounds
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    page = way(vertices={v: way(xy=q) for v, q in enumerate(corners)},
               ring_vertices=tuple, faces={0: way(ring=(0, 1, 2, 3), holes=(), role="apron")})
    flat = way(pm=page, cs=way(pins=()), solved=dict.fromkeys(range(4), f.floor_z + 6.5))
    (r,) = clearances(w.pm, LAW, flat).values()
    assert r == {"ends": 8, "clearance_m": pytest.approx(6.2), "short_m": 0.0}
    assert short_lines({"a": {**r, "short_m": 0.2}}) and not short_lines({"a": r})
    plan = json.loads((w.out / "TEST.rebake.json").read_text(encoding="utf-8"))
    assert {r["id"]: (r["seat"], len(r[BANDS_KEY]["pieces"])) for r in plan["authored_seats"]} == {
        f"dsf:obj{i}": (FRAME_SEAT, 4) for i in (6, 7, 8)}


def test_one_deck_over_a_bore_is_given_to_no_trench_reader(tmp_path, monkeypatch):
    """A bridge: one plate over the bore (LGAV's trench) selects no row."""
    w = _tunnel_world(tmp_path, monkeypatch, ((100.0, 130.0),))
    assert w.airport.authored_ground.tunnel_rows == ()
    assert not [f for f in w.pm.object_floors if f.kind == PDT.DECK_TRENCH]


def test_the_object_stage_seats_the_tunnels_rows_on_the_built_ground(tmp_path, monkeypatch):
    """Each row of the plan's tunnel written by ``trench_rows``: the deck cut to its plates,
    the barrier and the lamp on theirs; the lamp of the open part keeps to the ground."""
    import O4_File_Names as FNAMES
    from auto_patch import dsf_reader
    from auto_patch import object_stage as stage
    from auto_patch_v2.model.rebake import RebakePlan
    from test_hanging_objects1298 import LAW as law
    w = _tunnel_world(tmp_path, monkeypatch, _BANDS)
    monkeypatch.setattr(FNAMES, "airport_mod_cache_root", lambda: str(tmp_path / "mod2"))
    flat, boxes = 100.584, []

    def mesh(path, bounds):
        boxes.append(bounds)
        return lambda la, lo: (flat, False)
    monkeypatch.setattr(stage, "mesh_placement_sampler", mesh)
    # (the pack's file has the sample's rows alone: the build read them off this dump)
    monkeypatch.setattr(dsf_reader, "ensure_dsf_text_path",
                        lambda *_a, **_k: str(tmp_path / "+10+020.dsf.text"))
    plan = RebakePlan.from_json((w.out / "TEST.rebake.json").read_text(encoding="utf-8"))
    half = stage._authored_half(plan, types.SimpleNamespace(lat=10, lon=20), law, "tile.mesh")
    assert len(boxes) == 1 and boxes[0][0] < _AT[0] < boxes[0][2]
    seat = {m.index: m.elevation for m in half.plan.msl_seats}
    split = {s.placement.index: s for s in half.plan.splits}
    assert set(seat) | set(split) >= {6, 7, 8} and 9 not in seat and 9 not in split
    # the plates' tops are flat and level with the ground at their end lines
    top = next(d.top_a for f in w.pm.object_floors for d in f.decks)
    decks = [b.msl_z for b in split[7].bodies] if 7 in split else [seat[7]]
    assert decks == pytest.approx([flat - top] * len(decks), abs=0.02)
    assert seat[6] == pytest.approx(flat + _Z + 2.1 - (_Z + top), abs=0.02)
    assert seat[8] == pytest.approx(flat, abs=0.02)
