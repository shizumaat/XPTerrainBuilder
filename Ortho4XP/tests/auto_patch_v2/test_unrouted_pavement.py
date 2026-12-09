"""#2418 (owner RULINGS 2026-12-09m): a taxi page no route reaches follows its
lidar's smoothed grade, along and across (``constraints/unrouted_pavement``)."""
from __future__ import annotations

import types

import pytest

from auto_patch_v2.constraints import unrouted_pavement as U
from auto_patch_v2.constraints.precedence import face_cap
from auto_patch_v2.constraints.runway_yield import TaxiYield
from auto_patch_v2.law import Law

LONG, CROSS = 0.03, 0.02          # the ground: 3 % along x, 2 % across y


class _Dem:
    def __init__(self, pixel_m: float = 1.0):
        self.pixel_m = pixel_m
        self.provenance: dict = {}

    def source_pixel_m(self):
        return self.pixel_m, "inset"

    def z(self, x, y):
        return 1000.0 - LONG * x - CROSS * y


class _Pm:
    """The planar map's read surface the module asks."""

    def __init__(self, faces, xy, edges=()):
        self.faces = {f.id: f for f in faces}
        inc: dict[int, list[int]] = {}
        for f in faces:
            for v in f.ring:
                inc.setdefault(v, []).append(f.id)
        self.vertices = {v: types.SimpleNamespace(xy=p, incident_faces=tuple(inc.get(v, ())))
                         for v, p in xy.items()}
        self.edges = {i: types.SimpleNamespace(left_face=a, right_face=b)
                      for i, (a, b) in enumerate(edges)}

    @staticmethod
    def ring_vertices(cyc):
        return list(cyc)


def _face(fid, ref, ring, role="cross_connector"):
    return types.SimpleNamespace(id=fid, ref=ref, role=role, ring=tuple(ring), holes=(),
                                 code_number=None, code_letter="F", side="airside")


def _airport(edges=((0, 1),), pixel_m=1.0, nodes=None):
    nodes = nodes or {0: (0.0, 500.0), 1: (50.0, 500.0)}
    return types.SimpleNamespace(
        dem=_Dem(pixel_m), flat_site=None, startups=(),
        taxi_nodes={k: types.SimpleNamespace(xy=v) for k, v in nodes.items()},
        taxi_edges=tuple(types.SimpleNamespace(a=a, b=b) for a, b in edges))


#: one 800 x 40 m page (the KBIL old runway's shape) and a routed taxiway
#: page far from it
_XY = {1: (0.0, 0.0), 2: (800.0, 0.0), 3: (800.0, 40.0), 4: (0.0, 40.0),
       5: (0.0, 480.0), 6: (60.0, 480.0), 7: (60.0, 520.0), 8: (0.0, 520.0)}


def _map(edges=()):
    return _Pm([_face(10, "pav47", (1, 2, 3, 4)), _face(11, "pav1", (5, 6, 7, 8))], _XY, edges)


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("KBIL")


def _fresh():
    U._CACHE.clear()


def test_an_unrouted_page_on_lidar_follows_its_ground(law):
    _fresh()
    pm, ap = _map(), _airport()
    caps = U.unrouted_caps(pm, law, ap)
    assert set(caps) == {10}                      # the routed page keeps its law
    rec = caps[10]
    assert rec.ref == "unrouted:pav47" and rec.ref.startswith(U.REF_PREFIX)
    margin = float(law.tables.emit.design.runway_yield_margin)
    assert rec.cap == pytest.approx(LONG + margin, abs=1e-3)
    assert rec.transverse == pytest.approx(CROSS + margin, abs=1e-3)
    # the face's caps, read through THE reader, are the record's
    assert face_cap(law, pm.faces[10], types.SimpleNamespace(
        taxi_caps=caps, runway_caps={})) == (rec.cap, rec.transverse)
    # the targets are the ground itself (a plane is its own long-wave trend)
    t = U.unrouted_targets(pm, law, ap)
    assert set(t) == {1, 2, 3, 4}
    for v, z in t.items():
        assert z == pytest.approx(ap.dem.z(*_XY[v]), abs=0.02)


def test_a_route_reaching_the_page_keeps_the_taxi_law(law):
    _fresh()
    ap = _airport(nodes={0: (400.0, -20.0), 1: (400.0, 60.0)})   # a 1202 edge across it
    assert 10 not in U.unrouted_caps(_map(), law, ap)


def test_an_airport_without_a_route_network_has_no_unrouted_page(law):
    _fresh()
    assert U.unrouted_caps(_map(), law, _airport(edges=())) == {}


def test_a_page_along_a_routed_page_is_hosted(law):
    _fresh()
    # the page shares an edge with the routed taxiway page: a shoulder
    assert U.unrouted_caps(_map(edges=((10, 11),)), law, _airport()) == {}


def test_off_lidar_nothing_moves(law):
    _fresh()
    assert U.unrouted_caps(_map(), law, _airport(pixel_m=30.0)) == {}


def test_the_record_publishes_a_transverse_cap_only_where_set():
    base = TaxiYield(1, "7/25", 0.02, 0.015, 0.02)
    assert "transverse" not in base.as_dict()
    assert TaxiYield(1, "unrouted:p", 0.03, 0.015, 0.03, 0.02).as_dict()["transverse"] == 0.02
