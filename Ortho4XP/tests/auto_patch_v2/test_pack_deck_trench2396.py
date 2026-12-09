"""#2396 (owner RULINGS 2026-12-08v): a pack-deck tunnel -- hard-deck plates
laid along a mapped bore -- is cut as ONE trench over its full length, the
plates and the gaps between them (``planar/pack_deck_trench``)."""
from __future__ import annotations

import types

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
