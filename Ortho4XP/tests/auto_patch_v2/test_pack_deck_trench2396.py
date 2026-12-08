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
    # no interior runs on past the plates: both ends are the mapped mouths'
    assert len(f.open_ends) == 2 and f.clearance_m == 0.0 and f.kind == PDT.DECK_TRENCH
    minx, miny, maxx, maxy = f.footprint.bounds
    assert abs((maxy - miny) - 237.0) < 0.5 and abs((maxx - minx) - 36.0) < 0.5
    # the deck top (authored 0.9 + 2.1) seats on the ground (1.1): the frame
    # moves -1.9; the floor is its underside less the clearance, end to end
    want = 1.1 - 0.3 - float(LAW.tables.structures.tunnel.clearance_m)
    assert abs(f.floor_z - want) < 1e-6
    assert abs(f.faces[:, :, 2].max() - want) < 1e-6
    assert len(f.seats) == 1 and abs(f.seats[0][2] - (0.9 - 1.9)) < 1e-6
    # the rim beside the plates holds the pavement flush with the seated top
    assert f.rim_tops and all(abs(f.zero_z + dz - 1.1) < 1e-6 for _x, _y, dz in f.rim_tops)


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
    road = types.SimpleNamespace(id=-2, points=[(0.0, 100.0), (0.0, 0.0)],
                                 tags={"highway": "unclassified"})
    # the south road turns back beside the ramp further on: only its run
    # from the far line is the ramp's
    road2 = types.SimpleNamespace(id=-3, points=[(0.0, -237.0), (0.0, -400.0), (-60.0, -400.0),
                                                 (-60.0, -250.0)],
                                  tags={"highway": "unclassified"})
    floors, notes = PDT.pack_deck_trench_floors([o, mate], cache, LAW, _ground,
                                                [_bore(), road, road2], msl=_msl(o, mate))
    assert len(floors) == 1, notes
    f = floors[0]
    assert f.open_ends == ()
    minx, miny, maxx, maxy = f.footprint.bounds
    # the climb from the floor needs (1.1 - floor) / ramp_grade: past the
    # interior's 61 m along the straight roads, the north one as far as it runs
    need = (1.1 - f.floor_z) / float(LAW.tables.structures.tunnel.ramp_grade)
    assert need > 61.0 + 2.0
    assert abs(maxy - 100.0) < 0.5 and abs(miny + 237.0 + need) < 0.5
    z = f.faces[:, :, 2]
    # flat under the plates, climbing to the ground at both far ends
    assert abs(z.min() - f.floor_z) < 1e-6 and abs(z.max() - 1.1) < 1e-6
    # the frame moves as one: the interior keeps its height over the deck
    assert {q[0]: round(q[2], 6) for q in f.seats} == {"obj1": round(0.9 - 1.9, 6),
                                                       "obj2": round(2.5 - 1.9, 6)}


def test_a_road_turning_off_the_axis_keeps_the_interiors_run(tmp_path):
    """The run goes on in the roads only where EVERY road leaving the far
    line runs on along the axis (a curve keeps the interior's ramp)."""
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
    assert abs(floors[0].footprint.bounds[3] - 61.0) < 0.5
