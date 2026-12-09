"""Twins of the G3b pads' last stage (spec ``beta12-g3-review-20261208`` §4
R1-R4; ``classify/group_pad_cut``, ``pipeline/group_pad_stage``): a pad on
bare ground is flat at its group's seat; a pad is cut by every standing
face (a road, a lot, a band, another pad); no standing vertex moves; the
seat is read blind to the pads; the base map never carries a pad.  A pad on
held groundside ground (``pipeline/group_pad_weld``) is laid inside its host
at its seat, welded across a collar within the host's cap; the seat reads
the host as it stood."""
from __future__ import annotations

import dataclasses as _dc
import types

from auto_patch_v2.classify.group_pad_cut import cut_group_pads
from auto_patch_v2.classify.roles import Cell
from auto_patch_v2.classify.rules import load_rules
from auto_patch_v2.constraints.group_publish import SolvedReader, seat_before_pads
from auto_patch_v2.law import Law
from auto_patch_v2.model import planar as mp
from auto_patch_v2.model.planar import Edge, EdgeKind, Face, PlanarMap, Vertex
from auto_patch_v2.pipeline import group_pad_stage as GS
from auto_patch_v2.pipeline.stage_one_map import gap_free
from shapely.geometry import Polygon

DEM = 100.0


class _Frame:
    identity_dp = 9

    def transformers(self):
        return (lambda lon, lat: (float(lon), float(lat)),
                lambda x, y: (float(y), float(x)))

    def key(self, lat, lon):
        return (round(float(lat), 9), round(float(lon), 9))


class _Dem:
    def z(self, x, y):
        return DEM


def _box(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _map(faces) -> PlanarMap:
    """A planar map of ``[(role, ref, ring coords)]`` faces sharing no
    vertex (counter-clockwise rings)."""
    verts, edges, fs = {}, {}, {}
    for fid, (role, ref, ring) in enumerate(faces):
        ids = []
        for xy in ring:
            i = len(verts)
            verts[i] = Vertex(i, (float(xy[0]), float(xy[1])), (float(xy[1]), float(xy[0])),
                              DEM, (fid,))
            ids.append(i)
        cyc = []
        for a, b in zip(ids, ids[1:] + ids[:1], strict=True):
            e = len(edges)
            edges[e] = Edge(e, min(a, b), max(a, b), fid if a < b else None,
                            None if a < b else fid, EdgeKind.BOUNDARY)
            cyc.append(e)
        fs[fid] = Face(fid, role, ref, tuple(cyc), (), side="groundside")
    return PlanarMap("TEST", verts, edges, fs, {})


def _pad(i, gid, ring, k=0):
    return Cell(i, "building", f"{mp.GROUP_PAD_PREFIX}:{gid}:{k}", tuple(ring), (), None, None,
                "groundside", "building", {})


def _cl(cells):
    from auto_patch_v2.classify.roles import Classification
    return Classification(tuple(cells), (), {}, ())


def _airport(recs):
    return types.SimpleNamespace(frame=_Frame(), dem=_Dem(), group_records=tuple(recs))


@_dc.dataclass(frozen=True)
class _Sol:
    z: tuple


def _rec(gid, y_root, contacts):
    lv = types.SimpleNamespace(kind="root", y=y_root)
    return types.SimpleNamespace(gid=gid, levels=(lv,), contacts=tuple(contacts))


def test_the_base_map_never_carries_a_group_pad():
    """R1: ``gap_free`` leaves every G3b pad out of the base map."""
    road = Cell(0, "service_road", "r0", _box(0, 0, 10, 10), (), None, None,
                "groundside", "road", {})
    cl = _cl([road, _pad(1, 7, _box(20, 0, 40, 20))])
    assert [c.ref for c in gap_free(cl).cells] == ["r0"]
    assert GS.without_pads(cl).cells == (road,)
    assert [c.ref for c in GS.pad_cells(cl)] == ["gpad:7:0"]


def test_a_pad_is_cut_by_every_standing_face():
    """R2: a road, a lot, a band and another pad each take their ground
    and the stand-off; a part under the pad floor is dropped and a group
    left with nothing is ``held_ground``."""
    law = Law.load()
    pm = _map([("service_road", "road", _box(-10, 0, 0, 100)),
               ("parking_lot", "lot", _box(0, -20, 100, 0)),
               ("graded_strip", "band", _box(100, 0, 120, 100)),
               ("building", "building3", _box(40, 40, 60, 60))])
    cl = _cl([_pad(0, 1, _box(-5, -5, 105, 105)), _pad(1, 2, _box(42, 42, 58, 58))])
    cut, rep = cut_group_pads(cl, pm, law, load_rules())
    pads = [c for c in GS.pad_cells(cut) if c.ref not in rep["hosts"]]
    assert [c.ref for c in pads] == ["gpad:1:0"]
    # the lot (a held groundside host) keeps its ground: its part is hosted
    assert rep["hosts"] == {"gpad:1:0/h0": 1} and rep["hosted"] == 1
    poly = Polygon(pads[0].ring, pads[0].holes)
    for f in pm.faces.values():
        ring = [pm.vertices[v].xy for v in pm.ring_vertices(f.ring)]
        assert poly.distance(Polygon(ring)) > 0.5
    assert len(pads[0].holes) == 1                 # the other pad's ground
    assert rep["held_ground"] == 1 and rep["sites"]["held_ground"] == [2]


def test_a_pad_on_bare_ground_is_flat_at_its_seat_and_nothing_standing_moves():
    """R3: the pad's level is ``z0 + y`` (the seat read on the standing
    surface by the group's own rule); every vertex before the stage keeps
    its id and level; publication hands out the same ``z0`` and lists the
    pad in ``faces``."""
    from auto_patch_v2.constraints.group_seat import published
    law = Law.load()
    pm = _map([("service_road", "road", _box(0, 0, 10, 10))])
    z = tuple(103.0 for _v in pm.vertices)
    rec = _rec(5, -1.5, [(5.0, 30.0, 0.0), (5.0, 50.0, 0.0), (6.0, 40.0, 0.0)])
    ap = _airport([rec])
    seats = {"seats": [{"gid": 5, "z0": 0.0, "source": "ground", "pids": [1],
                        "read": "contacts"}]}
    cl = _cl([_pad(0, 5, _box(30, 0, 50, 20))])
    pm2, sol2, cl2, rep = GS.run_group_pads(GS.pad_cells(cl), _cl([]), pm,
                                            _Sol(z), ap, law, seats,
                                            out=lambda m: None)
    assert rep["levels"]["pads"] == 1
    assert sol2.z[:len(z)] == z                     # nothing standing moves
    assert all(pm2.vertices[v] == pm.vertices[v] for v in pm.vertices)
    (p,) = pm2.group_pads
    assert p["z0"] == DEM and p["level"] == DEM - 1.5
    face = pm2.faces[p["face"]]
    assert all(sol2.z[v] == DEM - 1.5 for v in pm2.ring_vertices(face.ring))
    mp.validate(pm2)
    surf = types.SimpleNamespace(vertices=tuple(types.SimpleNamespace(id=v, z=sol2.z[v])
                                                for v in pm2.vertices))
    (row,) = published(seats["seats"], surf, planar=pm2, law=law, airport=ap)
    assert row["z0"] == DEM and [p["face"], p["ref"], -1.5] in row["faces"]
    assert [c.ref for c in cl2.cells] == ["gpad:5:0"]


def test_the_seat_is_read_blind_to_the_pads():
    """R3: a contact with another ``y`` lying on a G3b pad reads the
    standing surface (here the DEM), never the pad."""
    law = Law.load()
    pm = _map([("building", "gpad:9:0", _box(0, 0, 20, 20))])
    surf = types.SimpleNamespace(vertices=tuple(types.SimpleNamespace(id=v, z=90.0)
                                                for v in pm.vertices))
    rec = _rec(3, 0.0, [(10.0, 10.0, 2.0), (12.0, 12.0, 0.0)])
    read = SolvedReader(pm, law, surf, _airport([rec]))
    assert read.at(10.0, 10.0)[0] == DEM
    assert seat_before_pads(rec, read) == DEM - 1.0


def test_the_seats_are_carried_onto_the_last_stages_map():
    """``pipeline/seat_carry``: the base's seat report names the full map's
    vertex and face of the same coordinate and ring; one the full map lacks
    is dropped and counted (the build lost every seat without it)."""
    from auto_patch_v2.pipeline.seat_carry import carry_seat_report
    road = ("service_road", "r", _box(0, 0, 10, 10))
    bld = ("building", "building1", _box(20, 0, 30, 10))
    gone = ("building", "building2", _box(40, 0, 50, 10))
    base = _map([road, bld, gone])
    full = _map([("parking_lot", "lot", _box(60, 0, 70, 10)), bld, road])
    rep = {"seats": [{"gid": 1, "datum": [5, -0.5], "faces": [[1, "building1", 0.0],
                                                                [2, "building2", 0.0]]},
                     {"gid": 2, "datum": [9, 0.0]}]}
    got = carry_seat_report(rep, base, full)
    a, b = got["seats"]
    assert full.vertices[a["datum"][0]].xy == base.vertices[5].xy and a["datum"][1] == -0.5
    assert a["faces"] == [[1, "building1", 0.0]] and full.faces[1].ref == "building1"
    assert "datum" not in b
    assert got["carried"] == {"datum": 1, "datum_lost": 1, "faces": 1, "faces_lost": 1}
    assert carry_seat_report(None, base, full) is None


def _sloped_lot(ring, role="parking_lot", **kw):
    """A one-face map of ``role`` whose levels rise 2 % with x."""
    pm = _map([(role, "lot", ring)])
    if kw:
        pm = _dc.replace(pm, faces={0: _dc.replace(pm.faces[0], **kw)})
    return pm, tuple(100.0 + 0.02 * pm.vertices[v].xy[0] for v in sorted(pm.vertices))


def _hosted_run(pm, z, pad_box):
    law = Law.load()
    rec = _rec(4, 0.0, [(40.0, 35.0, 0.0), (40.0, 45.0, 0.0), (40.0, 55.0, 0.0)])
    ap = _airport([rec])
    seats = {"seats": [{"gid": 4, "z0": 0.0, "source": "ground", "pids": [1],
                        "read": "contacts"}]}
    cl = _cl([_pad(0, 4, pad_box)])
    return law, ap, seats, GS.run_group_pads(GS.pad_cells(cl), _cl([]), pm, _Sol(z), ap, law,
                                             seats, out=lambda m: None)


def test_a_pad_on_a_car_park_is_welded_inside_it_within_its_cap():
    """owner 2026-12-09T00:58Z: the pad stands inside the lot at its seat
    (the lot read under its contacts: 100.9); a collar of the lot's role
    meets its rim within the lot's 5 % cap (the 0.3 m step plus the lot's
    own 2 % need ~10 m); nothing standing moves; the lot carries the collar
    as a hole; the seat reads the lot as it stood."""
    from auto_patch_v2.constraints.group_seat import published
    from auto_patch_v2.pipeline.group_pad_weld import WELD_SUFFIX
    pm, z = _sloped_lot(_box(0, 0, 100, 100))
    law, ap, seats, (pm2, sol2, _cl2, rep) = _hosted_run(pm, z, _box(30, 30, 60, 60))
    assert rep["cut"]["hosted"] == 1 and rep["levels"]["welded"]["laid"] == 1
    assert sol2.z[:len(z)] == z
    assert all(pm2.vertices[v] == pm.vertices[v] for v in pm.vertices)
    (p,) = pm2.group_pads
    assert abs(p["level"] - 100.9) < 1e-6 and p["host_role"] == "parking_lot"
    assert p["weld_grade"] <= 0.05 + 1e-9 and 9.0 < p["weld_w"] < 16.0
    assert abs(p["weld_step"] - 0.3) < 0.05 and p["rim_step"] == 0.0
    pad, collar = pm2.faces[p["face"]], pm2.faces[p["collar_face"]]
    assert pad.role == "building" and collar.role == "parking_lot"
    assert collar.ref == p["ref"] + WELD_SUFFIX and mp.is_group_pad_ref(collar.ref)
    assert all(sol2.z[v] == p["level"] for v in pm2.ring_vertices(pad.ring))
    assert len(pm2.faces[0].holes) == 1 and len(collar.holes) == 1
    assert set(pm2.ring_vertices(collar.holes[0])) == set(pm2.ring_vertices(pad.ring))
    assert set(pm2.ring_vertices(pm2.faces[0].holes[0])) == set(pm2.ring_vertices(collar.ring))
    for v in pm2.ring_vertices(collar.ring):            # the collar's rim is on the lot
        assert abs(sol2.z[v] - (100.0 + 0.02 * pm2.vertices[v].xy[0])) < 1e-6
    mp.validate(pm2)
    surf = types.SimpleNamespace(vertices=tuple(types.SimpleNamespace(id=v, z=sol2.z[v])
                                                for v in pm2.vertices))
    read = SolvedReader(pm2, law, surf, ap)
    assert abs(read.at(50.0, 59.0)[0] - (100.0 + 0.02 * 59.0)) < 1e-6
    (row,) = published(seats["seats"], surf, planar=pm2, law=law, airport=ap)
    assert row["z0"] == p["z0"]


def test_a_pad_with_no_room_to_weld_is_refused_and_a_road_hosts_none():
    """A lot too narrow for the collar the step needs refuses the pad
    (``weld_room``); a road and a road-by-default pavement host no pad
    (their part is ``held_ground``)."""
    pm, z = _sloped_lot(_box(0, 0, 100, 22))
    _law, _ap, _s, (pm2, sol2, _c, rep) = _hosted_run(pm, z, _box(30, 3, 60, 19))
    assert rep["cut"]["hosted"] == 1 and rep["levels"]["welded"]["refused"] == {"weld_room": 1}
    assert not pm2.group_pads and sol2.z == z and pm2.faces[0].holes == ()
    for role, kw in (("service_road", {}), ("groundside_pavement", {"default_road": True})):
        pm, z = _sloped_lot(_box(0, 0, 100, 100), role, **kw)
        _law, _ap, _s, (_pm2, _z2, _c, rep) = _hosted_run(pm, z, _box(30, 30, 60, 60))
        assert rep["cut"]["hosted"] == 0 and rep["cut"]["held_ground"] == 1


def test_the_welded_host_is_sampled_by_the_mover_tool():
    """``tools/standing_movers.host_moves`` (G1 for a weld, which moves no
    vertex): a planar lot outside the pad and collar does not move; inside
    them the pad's 0.3 m step shows."""
    import importlib
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
    sm = importlib.import_module("standing_movers")
    pm, z = _sloped_lot(_box(0, 0, 100, 100))
    _law, ap, _s, (pm2, sol2, _c, _r) = _hosted_run(pm, z, _box(30, 30, 60, 60))
    (h,) = sm.host_moves({"icao": "TEST", "pm": pm2, "z": sol2.z, "airport": ap},
                         {"pm": pm, "z": z}, step=2.0)
    assert h["host_ref"] == "lot" and h["samples"] > 2000
    assert abs(h["host"][0]) < 1e-6 and 0.2 < abs(h["weld"][0]) <= 0.31


def _welded(pm, z, recs):
    law = Law.load()
    seats = {"seats": [{"gid": 4, "z0": 0.0, "source": "ground", "pids": [1],
                        "read": "contacts"}]}
    cl = _cl([_pad(0, 4, _box(30, 30, 60, 60))])
    return GS.run_group_pads(GS.pad_cells(cl), _cl([]), pm, _Sol(z), _airport(recs), law,
                             seats, out=lambda m: None)


def test_a_welded_pad_stands_where_its_group_comes_down():
    """The pad's level is where its group's contacts on it stand, ``z0 +
    y`` of their median (a base 0.09 m over its root level sits on a pad
    0.09 m over it, never floats 0.09 m over a pad at the root level)."""
    pm, z = _sloped_lot(_box(0, 0, 100, 100))
    rec = _rec(4, 0.0, [(40.0, 35.0, 0.09), (40.0, 45.0, 0.09), (40.0, 55.0, 0.09)])
    pm2, _sol2, _c, rep = _welded(pm, z, [rec])
    (p,) = pm2.group_pads
    assert rep["levels"]["welded"]["laid"] == 1
    assert abs(p["y"] - 0.09) < 1e-9 and abs(p["level"] - 100.9) < 1e-6
    assert abs(p["z0"] - 100.81) < 1e-6


def test_a_weld_that_moves_another_groups_ground_is_refused():
    """A lot's faces are triangulated off their rings, so the collar's hole
    re-planes the old triangles it crosses: ground well off the collar moves
    (here 0.1 m).  Under ANOTHER group's contact that refuses the weld
    (``weld_neighbour``); ground no other group stands on may move."""
    ring = ((0, 0), (50, 0), (100, 0), (100, 50), (100, 100), (50, 100), (0, 100), (0, 50))
    pm = _map([("parking_lot", "lot", ring)])
    z = tuple(100.0 + (0.6 if v % 2 else 0.0) for v in sorted(pm.vertices))
    own = _rec(4, 0.0, [(40.0, 35.0, 0.0), (40.0, 45.0, 0.0), (40.0, 55.0, 0.0)])
    _pm2, sol2, _c, rep = _welded(pm, z, [own, _rec(9, 0.0, [(70.0, 70.0, 0.0)])])
    assert rep["levels"]["welded"]["refused"] == {"weld_neighbour": 1} and sol2.z == z
    pm2, _sol2, _c, rep = _welded(pm, z, [own, _rec(9, 0.0, [(5.0, 50.0, 0.0)])])
    assert rep["levels"]["welded"]["laid"] == 1
    assert rep["levels"]["welded"]["host_move_max"] > 0.05
