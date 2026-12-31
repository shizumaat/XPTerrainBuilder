"""#1903 (owner 2026-11-06T00:07Z): a trench object that carries its own floor
and ramps defines the cut — the ground inside its footprint is its own floor
per triangle (``airport/object_floor``), end to end, not an axis profile."""
from __future__ import annotations

import numpy as np
import pytest
from auto_patch_v2.airport import obj8 as O
from auto_patch_v2.airport import object_floor as OF
from test_hanging_objects1298 import LAW, THICK, _box, _cover, _placed, _write


def _ramped_floor(tmp_path):
    """A floor plate at −4 m over z 10..70 and two ramps rising to the lips
    at z 0 and z 80 — no walls (the cover carries them)."""
    plate = _box(-9.5, 10.0, 19.0, 60.0, 0.2, y0=-4.0)
    ramps = [((-9.5, 0.0, 0.0), (9.5, 0.0, 0.0), (9.5, -3.8, 10.0)),
             ((-9.5, 0.0, 0.0), (9.5, -3.8, 10.0), (-9.5, -3.8, 10.0)),
             ((-9.5, -3.8, 70.0), (9.5, -3.8, 70.0), (9.5, 0.0, 80.0)),
             ((-9.5, -3.8, 70.0), (9.5, 0.0, 80.0), (-9.5, 0.0, 80.0))]
    return _write(tmp_path / "floor.obj", [plate, ramps])


def test_the_lowest_face_is_the_floor_and_the_edge_reads_its_plane():
    faces = np.array([[[0, 0, 5.0], [10, 0, 5.0], [0, 10, 5.0]],
                      [[0, 0, 2.0], [10, 0, 2.0], [0, 10, 2.0]]])
    z = OF.floor_z_at(faces, [2.0, 20.0, -0.5], [2.0, 20.0, 2.0], edge_m=1.0)
    assert z[0] == 2.0 and np.isnan(z[1]) and z[2] == 2.0


def test_a_floor_beside_its_cover_is_the_cut_end_to_end(tmp_path):
    cache = O.ResourceCache(THICK)
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2")]
    floors, notes = OF.read_object_floors(objs, cache, LAW, {})
    assert len(floors) == 1, notes
    f = floors[0]
    assert f.object_id == "dsf:obj2" and f.covers == ("dsf:obj1",)
    # the footprint runs lip to lip (80 m), not wall end to wall end
    xs = [p[0] for p in f.footprint.exterior.coords]
    ys = [p[1] for p in f.footprint.exterior.coords]
    assert max(ys) - min(ys) > 79.0 and max(xs) - min(xs) > 18.9
    # the plate at its seat, the ramp half way up, the lip at grade
    s = OF.floor_z_at(f.faces, [0.0, 0.0, 0.0], [-40.0, -5.0, -0.5])
    assert abs(s[0] - 96.0) < 0.21 and abs(s[1] - 98.1) < 0.2 and s[2] > 99.7


def test_a_floor_with_no_cover_is_not_a_tunnels(tmp_path):
    cache = O.ResourceCache(THICK)
    floors, notes = OF.read_object_floors([_placed(_ramped_floor(tmp_path), "dsf:obj2")],
                                          cache, LAW, {})
    assert floors == [] and any("no co-placed cover" in n for n in notes)


def test_the_floor_and_its_cover_are_seated_whole_at_their_read_zero(tmp_path):
    """Mouths seat at the floor, walls end on it: both rows are written
    OBJECT_MSL at the zero the cut was read from (no split re-seat)."""
    from auto_patch_v2.airport import terrain_shaped as TS
    cache = O.ResourceCache(THICK)
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2")]
    floors, _notes = OF.read_object_floors(objs, cache, LAW, {})
    recs = OF.seat_records(floors)
    assert {(r["id"], r["elevation"], r["seat"]) for r in recs} == {
        ("dsf:obj2", 100.0, TS.OBJECT_FLOOR_SEAT), ("dsf:obj1", 100.0, TS.OBJECT_FLOOR_SEAT)}
    assert TS.OBJECT_FLOOR_SEAT in TS._WHY


def test_a_bore_mouth_beside_a_floor_seats_at_that_floor(tmp_path):
    """EGLL 11 west mouth: a mapped bore ending 1.8 m off the floor takes the
    floor's height at the nearest footprint point, not the survey's road."""
    import types

    from auto_patch_v2.model.structures import Tunnel
    from auto_patch_v2.planar.object_floor_cells import floor_mouths, not_floors
    cache = O.ResourceCache(THICK)
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2")]
    floors, _notes = OF.read_object_floors(objs, cache, LAW, {})
    near = Tunnel("tunnel:-1@0", (-1,), ((0.0, 2.0), (0.0, 30.0)), 4.0, 100.0, 92.5, 30.0, 0.0,
                  ("tunnel_ramp",), "tunnel_wall", ())
    far = _dc_replace(near, id="tunnel:-2@0", axis=((0.0, 40.0), (0.0, 70.0)))
    out, notes = floor_mouths([near, far], floors, LAW)
    assert out[0].mouth_z > 99.7 and out[1].mouth_z == 92.5 and len(notes) == 1
    assert out[0].portal_floor and not out[1].portal_floor
    road = types.SimpleNamespace(objects=("dsf:obj2",))
    other = types.SimpleNamespace(objects=("dsf:obj9",))
    assert not_floors([road, other], floors) == [other]


def _dc_replace(obj, **kw):
    import dataclasses
    return dataclasses.replace(obj, **kw)


def _flat_ground(z):
    return lambda xs, ys: np.full(len(np.atleast_1d(xs)), float(z))


def test_an_at_grade_plate_under_a_shared_datum_is_pavement_not_a_floor(tmp_path):
    """kmcifloor (owner 2026-11-07, KMCI "this is flat ground ... No tunnel
    here"): a shared-datum pack hangs its ground plates metres under the
    datum, beside buildings whose walls hang there too — the ZERO is no
    witness.  The ground around the plate stands at the plate: no floor."""
    cache = O.ResourceCache(THICK)
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2")]
    floors, notes = OF.read_object_floors(objs, cache, LAW, {}, ground=_flat_ground(96.2))
    assert floors == [] and any("not a sunken floor" in n for n in notes), notes


def test_a_floor_sunk_under_the_ground_around_it_is_still_the_cut(tmp_path):
    """EGLL-like: the same floor with the ground at its covers' zero (4 m
    over its plate) is a trench floor."""
    cache = O.ResourceCache(THICK)
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2")]
    floors, notes = OF.read_object_floors(objs, cache, LAW, {}, ground=_flat_ground(100.0))
    assert [f.object_id for f in floors] == ["dsf:obj2"], notes


def test_the_authors_plates_are_the_ground_a_floor_is_sunk_under(tmp_path):
    """Owner 2026-11-07: "measuring against the ground the author was
    using".  The design ground (2.8 m over the plate) alone would read the
    floor as sunk; the author laid a ground plate around it at the floor's
    own height, so it is pavement."""
    cache = O.ResourceCache(THICK)
    plate = _write(tmp_path / "apron.obj", [_box(-40.0, -20.0, 80.0, 120.0, 0.2, y0=-4.0)])
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2"),
            _placed(plate, "dsf:obj3")]
    floors, notes = OF.read_object_floors(objs, cache, LAW, {}, ground=_flat_ground(99.0))
    assert floors == [], notes
    assert any("dsf:obj2" in n and "not a sunken floor" in n and "plates" in n
               for n in notes), notes


def test_a_ring_vertex_a_hair_off_a_sliver_face_reads_its_plane():
    """#1936 EGLL 11b: a ring vertex 0.3 m outside a long sliver face's long
    edge is within ``edge_m``; the reach was measured over the wrong edge
    (30 m here) and 81 ring vertices were left unpinned, the mesh standing
    up to 5 m over the floor between them."""
    faces = np.array([[[0.0, 0.0, 7.0], [100.0, 0.0, 7.0], [100.0, 1.0, 7.0]]])
    z = OF.floor_z_at(faces, [50.0, 50.0], [-0.3, -1.5], edge_m=1.0)
    assert abs(z[0] - 7.0) < 1e-9 and np.isnan(z[1])


def test_a_floors_frame_is_what_touches_it_not_every_co_placed_row(tmp_path):
    """#2319 (LEMD, owner 2026-11-28 "seat separate buildings
    individually"): a shared datum co-places a whole airport with a pit's
    floor; only the rows whose solids touch the floor are written at its
    zero -- a building 500 m off, on the same origin, keeps its own seat."""
    cache = O.ResourceCache(THICK)
    tower = _write(tmp_path / "tower.obj", [_box(-2.0, 30.0, 4.0, 4.0, 10.0, y0=-4.0)])
    far = _write(tmp_path / "far.obj", [_box(500.0, 30.0, 20.0, 20.0, 10.0)])
    objs = [_placed(_cover(tmp_path), "dsf:obj1"), _placed(_ramped_floor(tmp_path), "dsf:obj2"),
            _placed(tower, "dsf:obj3"), _placed(far, "dsf:obj4")]
    floors, notes = OF.read_object_floors(objs, cache, LAW, {})
    assert len(floors) == 1, notes
    assert {pid for pid, _r, _z in floors[0].seats} == {"dsf:obj1", "dsf:obj2", "dsf:obj3"}


# --- lfloorsimple (owner 2026-12-16T19:52Z "simpler creation"; RULINGS
# 2026-10-08e (B)): a face that is one plane carries its corners only


def _ofc_law(fit=0.025):
    import types
    ob = types.SimpleNamespace(wall_sample_m=2.0, crease_deg=0.5, hollow_m=1.0,
                               floor_plane_fit_m=fit)
    return types.SimpleNamespace(tables=types.SimpleNamespace(
        structures=types.SimpleNamespace(tunnel=types.SimpleNamespace(object=ob))))


def _tri_floor(foot, z_of, step=2.0):
    """The floor's own triangulation of ``foot`` (its ring sampled every
    ``step``, as ``airport/walled_trench._faces`` makes it), each corner at
    ``z_of(x, y)``."""
    import numpy as np
    import shapely
    tri = shapely.constrained_delaunay_triangles(shapely.segmentize(foot, step))
    return np.asarray([[(x, y, z_of(x, y)) for x, y in np.asarray(t.exterior.coords)[:3]]
                       for t in shapely.get_parts(tri)], float)


def _n_vertices(faces) -> int:
    return sum(len(q.exterior.coords) - 1 for q in faces)


def test_a_one_plane_floor_is_not_densified():
    import types

    from auto_patch_v2.planar import object_floor_cells as ofc
    from shapely.geometry import box
    foot = box(0.0, 0.0, 60.0, 15.0)
    fl = types.SimpleNamespace(faces=_tri_floor(foot, lambda x, y: 100.0 - 0.01 * x))
    faces = ofc._floor_faces(fl, foot, [foot], _ofc_law())
    assert len(faces) == 1 and _n_vertices(faces) == 4
    assert faces[0].equals(foot)


def test_feet_wandering_within_the_fit_are_one_face():
    """A flat floor read off its walls' feet a centimetre apart is ONE face
    with its four corners, never a sliver per station."""
    import types

    from auto_patch_v2.planar import object_floor_cells as ofc
    from shapely.geometry import box
    foot = box(0.0, 0.0, 60.0, 15.0)
    fl = types.SimpleNamespace(faces=_tri_floor(
        foot, lambda x, y: 100.0 + 0.01 * ((int(x) % 4 == 0) - 0.5)))
    faces = ofc._floor_faces(fl, foot, [foot], _ofc_law())
    assert len(faces) == 1 and _n_vertices(faces) == 4


def test_a_floor_and_its_ramp_are_two_faces_of_their_corners():
    """A flat floor and the 5 % ramp up to its open end: one face per plane,
    each with its corners only (the crease line's two ends among them)."""
    import types

    from auto_patch_v2.planar import object_floor_cells as ofc
    from shapely.geometry import box
    foot = box(0.0, 0.0, 60.0, 15.0)
    import numpy as np

    def z(x, y):
        return 100.0 + max(0.0, 0.05 * (x - 40.0))
    fl = types.SimpleNamespace(faces=np.concatenate([
        _tri_floor(box(0.0, 0.0, 40.0, 15.0), z), _tri_floor(box(40.0, 0.0, 60.0, 15.0), z)]))
    faces = ofc._floor_faces(fl, foot, [foot], _ofc_law())
    assert len(faces) == 2 and _n_vertices(faces) == 8
    assert abs(sum(q.area for q in faces) - foot.area) < 1e-6


def test_a_floor_that_is_no_plane_keeps_its_profile():
    """A floor bowed past the fit (20 cm over 60 m) stays densified: its
    ring carries the floor's own profile."""
    import types

    from auto_patch_v2.planar import object_floor_cells as ofc
    from shapely.geometry import box
    foot = box(0.0, 0.0, 60.0, 15.0)
    fl = types.SimpleNamespace(faces=_tri_floor(
        foot, lambda x, y: 100.0 - 0.2 * (1.0 - ((x - 30.0) / 30.0) ** 2)))
    faces = ofc._floor_faces(fl, foot, [foot], _ofc_law(fit=0.025))
    assert _n_vertices(faces) > 4 * 8


# --- the apron on a pad of ours (owner 2026-12-23T00:43Z, KPHX Terminal 3)


def _apron_pins(*, role="apron", level=102.0, added=True, deck=False, shift=0.5, far=200.0,
                road=True, met=False, down=None, route=None):
    """One floor 40 x 40 m of the pack's ground at ``level`` (moved by
    ``shift``), ``far`` m from an object he outlined, its corners shared with a
    face of ``role`` (``met``: its east side a contact of his kept; ``down``: how far
    under it the walls on it stand; ``route``: the east of
    a taxi route along y 20); the survey is at 101.
    ``({vertex: (lowest, highest)}, the count)``."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints import object_floor as COF
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.model.structures import AUTHORED
    from shapely.geometry import box
    ring = ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0))
    plan = box(0.0, 0.0, 40.0, 40.0)
    pad = Shape("pad", 1, 7, ring, (level,) * 4, () if down is None else (level - down,) * 4)
    decks = (Shape("deck", 1, 8, ring, (level,) * 4, (level,) * 4),) if deck else ()
    met = (Shape("contact", 1, 9, ring[1:3], (level,) * 2, meets="airside"),) if met else ()
    fid, z = "object_floor:ag1.7", level + shift
    floor = OF.ObjectFloor(fid, "pad", "f", (), 0.0, z, plan,
                           pad.triangles() + np.array([0.0, 0.0, shift]), kind=AUTHORED,
                           clearance_m=0.0)
    pm = N(authored_ground=Ground("", "", "", (pad, *decks, *met), {}, outlines=(
               box(far, 0.0, far + 10.0, 40.0),), added=frozenset({7} if added else ()),
               roads=frozenset({7} if road else ())),
           authored_shift={1: shift}, object_floors=(floor,), edges={}, platforms=(),
           walls=None,
           registries=N(held={}), ring_vertices=lambda r: list(r),
           vertices={k: N(xy=p, incident_faces=(0, 1), dem_z=101.0) for k, p in enumerate(ring)},
           faces={0: N(role="object_pad", ref=fid, ring=(0, 1, 2, 3), holes=()),
                  1: N(role=role, ref="p1", ring=(0, 1, 2, 3), holes=())})
    pins = {r.v: (r.lo, r.hi) if hasattr(r, "lo") else (r.z, r.z)
            for r in COF.object_floor_pins(pm, LAW, N(
                icao="", frame=N(transformers=lambda: (None, lambda x, y: (x, y))),
                taxi_nodes={}, taxi_edges=()) if route is None else N(
                taxi_nodes={0: N(xy=(-90.0, 20.0)), 1: N(xy=(route, 20.0))},
                taxi_edges=(N(a=0, b=1),)))}
    return pins, COF.STATS["object_floor_pins"]["author_pad_apron_pins"]


def test_our_pad_under_his_models_holds_the_apron_at_its_level():
    """The level is the pad's with its structure's shift; the row is hard and in
    the pads' own tier, over the feet as well as under them (KPHX: Terminal 4's
    piers, 1.3 m deep in the apron).  On a road level the row is one-sided: an
    apron beside it is another floor (KPHX: let down 2.8 m to one 2.5 m under).
    Along a contact of his kept beside an object he outlined it is a pin, and no
    other edge there is."""
    from auto_patch_v2.model.structures import AUTHORED_CONTACT
    from auto_patch_v2.solve.design_roles import conforming_rulings, hard_rulings
    from auto_patch_v2.solve.feasibility import tier_of
    assert _apron_pins(road=False) == ({v: (102.5, 102.5) for v in range(4)}, 4)
    assert _apron_pins(far=42.0, road=False) == ({v: (102.5, 102.5) for v in range(4)}, 4)
    assert _apron_pins(far=42.0, road=False, met=True) == ({v: (102.5, 102.5) for v in range(4)}, 2)
    assert _apron_pins() == ({v: (102.5, None) for v in range(4)}, 4)
    assert _apron_pins(far=42.0) == _apron_pins() == _apron_pins(met=True)
    assert _apron_pins(far=42.0, met=True) == (
        {0: (102.5, None), 1: (102.5, 102.5), 2: (102.5, 102.5), 3: (102.5, None)}, 2)
    head = AUTHORED_CONTACT.split(" (")[0]
    assert head in hard_rulings(LAW) and head not in conforming_rulings(LAW)
    assert tier_of(LAW)[head] > tier_of(LAW)["common.roles.apron ring edge"]


def test_the_apron_lies_between_our_pad_and_the_foot_of_the_walls_on_it():
    """KMRY: 4,941 m2 under one terminal 150 m long, the apron falling 2 m along it.
    Never more than a pad may give: a door 2 m over the apron shows."""
    assert _apron_pins(road=False, down=0.5) == ({v: (102.0, 102.5) for v in range(4)}, 4)
    assert _apron_pins(road=False, down=2.0) == _apron_pins(road=False, down=0.5)
    assert _apron_pins(road=False, down=0.2) == ({v: (102.3, 102.5) for v in range(4)}, 4)
    assert _apron_pins(down=0.5) == ({v: (102.0, None) for v in range(4)}, 4)


def test_a_pad_a_storey_off_the_survey_takes_no_apron():
    """A road-level pad beside an apron is another floor of the building."""
    assert _apron_pins(level=97.0) == ({}, 0) == _apron_pins(level=104.0)
    assert _apron_pins(level=97.0, far=42.0, met=True) == ({}, 0)      # beside an object of his too
    assert _apron_pins(level=104.0, road=False) == ({}, 0)
    # (no road on it, a pier's: no wall parts them, the apron comes down to it)
    row = {v: (97.5, 97.5) for v in range(4)}
    assert _apron_pins(level=97.0, road=False) == (row, 4) == _apron_pins(
        level=97.0, road=False, far=42.0, met=True)


def test_a_taxiway_never_takes_our_pads_level():
    assert _apron_pins(role="junction") == ({}, 0) == _apron_pins(role="primary_parallel")
    assert _apron_pins(role="junction", far=42.0, met=True) == ({}, 0)
    assert _apron_pins(role="junction", route=90.0) == ({}, 0)


def test_a_junction_no_route_runs_on_is_apron():
    """KPHX's fire station: its yard lay 1.1 m under its walls."""
    assert _apron_pins(role="junction", route=-20.0) == _apron_pins()
    assert _apron_pins(role="primary_parallel", route=-20.0) == ({}, 0)


def test_an_apron_off_his_objects_keeps_its_own_surface_on_his_ramp():
    """KMRY: his whole ramp runs on past his hangars; there it is ours."""
    assert _apron_pins(added=False) == ({}, 0)


def test_an_apron_on_a_deck_is_the_decks_top():
    assert _apron_pins(deck=True) == ({}, 0)


def _solved_with_floors(up, held=False):
    """An apron, its stub and the parallel solved with a pad of ours ``up`` m
    over every apron vertex, or over one alone with another ``held`` where it
    stood; ``(before, after, the report, the floors)``."""
    import dataclasses as dc

    from auto_patch_v2.model.constraints import Band, Pin, Source
    from auto_patch_v2.model.structures import AUTHORED_CONTACT
    from auto_patch_v2.solve import solve_design
    from tests.auto_patch_v2.test_v2trendcap import _apron_vertices, apron_problem
    pm, cs, _airport = apron_problem.__wrapped__(LAW)
    z = solve_design(pm, cs, LAW)[0].z
    air = sorted(v for v in _apron_vertices(pm, LAW)
                 if {pm.faces[f].role for f in pm.vertices[v].incident_faces} == {"apron"})
    low = {v: z[v] + up for v in (air[-1:] if held else air)}
    pins = (Pin(air[0], z[air[0]], Source("t", "t", ())),) if held else ()
    src = Source("object_floor", AUTHORED_CONTACT, ("pad", "f"))
    sol, rep = solve_design(pm, dc.replace(cs, pins=(*cs.pins, *pins), bands=(
        *cs.bands, *(Band(v, lo, None, src) for v, lo in low.items()))), LAW)
    return np.asarray(z), np.asarray(sol.z), rep, low


def test_a_pad_of_ours_under_the_apron_leaves_the_apron_where_it_is():
    before, after, _rep, _low = _solved_with_floors(-0.5)
    assert np.abs(after - before).max() < 0.01


def test_our_pad_gives_way_to_the_aprons_grade():
    """A floor 20 m over a corner of the apron, another corner held: the apron
    rises as far as its grade lets it, and the floor alone is relaxed."""
    before, after, rep, low = _solved_with_floors(20.0, held=True)
    (v, lo), = low.items()
    assert before[v] + 0.5 < after[v] < lo - 0.5
    assert rep.as_dict()["stages"]["stage1"]["hard_feasibility"]["by_tier"] == {"pad": 1}


@pytest.mark.parametrize("shift, bridge, road, lies", [
    (1.4, -1, 98.0, True), (-1.2, -1, 98.0, False), (1.4, -1, 101.5, False), (1.4, 2, 98.0, False)])
def test_his_level_ground_lifted_over_the_end_of_a_bridge_lies_on_our_ground(
        shift, bridge, road, lies):
    """KPHX 33.436612,-111.983548: a freeway ramp's bridge stands on our ground by itself,
    his level at its end moved up with the terminals, 3.5 m over the deck.  Lifted by its
    complex it follows the survey, under the deck; one that is not (the west bridge's), one
    under the road, or one whose bridge moves with a complex, is his."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints import object_floor as COF
    from auto_patch_v2.geom.authored_ground import STEP_M, Ground, Shape
    from auto_patch_v2.model.structures import AUTHORED
    ring = ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0))
    pad = Shape("pad", 1, 7, ring, (100.0,) * 4)
    deck = ((35.0, -5.0), (60.0, -5.0), (60.0, 5.0), (35.0, 5.0))
    fid = "object_floor:ag1.7"
    floor = OF.ObjectFloor(fid, "pad", "f", (), 0.0, 100.0 + shift, pad.polygon,
                           pad.triangles() + np.array([0.0, 0.0, shift]), kind=AUTHORED,
                           clearance_m=0.0)
    pm = N(authored_ground=Ground("", "", "", (
               pad, Shape("deck", bridge, 8, deck, (road,) * 4, (road,) * 4, derived=True),
               Shape("pad", 2, 9, tuple((x + 900.0, y) for x, y in ring), (100.0,) * 4)), {}),
           authored_shift={1: shift, 2: 0.0}, object_floors=(floor,), edges={}, platforms=(),
           walls=None,
           registries=N(held={}), ring_vertices=lambda r: list(r),
           vertices={k: N(xy=p, incident_faces=(0,), dem_z=99.0) for k, p in enumerate(ring)},
           faces={0: N(role="object_pad", ref=fid, ring=(0, 1, 2, 3), holes=())})
    pins = {r.v: r.z for r in COF.object_floor_pins(pm, LAW, None)}
    assert pins == pytest.approx({0: 99.0, 1: road - STEP_M, 2: 99.0, 3: 99.0} if lies else
                                 dict.fromkeys(range(4), 100.0 + shift))
