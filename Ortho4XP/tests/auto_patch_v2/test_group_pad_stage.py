"""Twins of the G3b pads' last stage (spec ``beta12-g3-review-20261208`` §4
R1-R4; ``classify/group_pad_cut``, ``pipeline/group_pad_stage``): a pad on
bare ground is flat at its group's seat; a pad is cut by every standing
face (a road, a lot, a band, another pad); no standing vertex moves; the
seat is read blind to the pads; the base map never carries a pad."""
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
    pads = GS.pad_cells(cut)
    assert [c.ref for c in pads] == ["gpad:1:0"]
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
