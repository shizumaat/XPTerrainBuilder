"""THE STRUCTURE CUT CARRIED THROUGH THE TILE-SEAM BAND — the two tiles'
edges match EXACTLY (owner RULINGS 2026-12-11; spec
``docs/specs/seam-cut-carry-20261211.md``).

Owner: "in the past whenever we have deviated from the DEM it breaks the tile
boundary … ideally it would be great if we could perfectly match the two
edges".  The hard twin: a two-face surface across a meridian, split into its
tile pieces, and each piece meshed into its OWN tile's ``Vector_Map`` with the
tile's gluing network over a DIFFERENT DEM on each side — the two edges carry
the same vertices at bit-identical heights inside the carried span.
Synthetic geometry; nothing here names an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy
from auto_patch_v2.emit.osm_adapter import patch_text, render_tile_pieces
from auto_patch_v2.emit.seam_stations import _graticule_axis, with_edge_stations
from auto_patch_v2.emit.surface import GradedSurface, SurfaceFace, SurfaceVertex
from auto_patch_v2.law import Law
from auto_patch_v2.planar.seam_carry import carried_vertices, carry_roles, exact_keys
from shapely import geometry

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import O4_Vector_Map as VMAP  # noqa: E402
import O4_Vector_Utils as VECT  # noqa: E402

LAW = Law.for_airport("ZZZZ")
N = LAW.tables.emit.seam.edge_segments
L = -112.0                              # the meridian the fixture crosses
WEST, EAST = (33, -113), (33, -112)
#: the carried span on the line: three edge stations fall strictly inside
LO, MID, HI = 33.4348, 33.4355, 33.4362


def _law_off() -> Law:
    t = LAW.tables
    seam = _dc.replace(t.emit.seam, carry_structure_cuts=False)
    return _dc.replace(LAW, tables=_dc.replace(t, emit=_dc.replace(t.emit, seam=seam)))


def _surface() -> GradedSurface:
    """A tunnel ramp's two faces meeting on lon −112: the floor on the line
    (334.4 … 334.8) between the band-edge rims at 340 / 341."""
    d = 0.00005
    pts = {0: ((LO, L), 334.39), 1: ((MID, L), 334.50), 2: ((HI, L), 334.80),
           3: ((HI, L - d), 340.00), 4: ((LO, L - d), 340.00),
           5: ((HI, L + d), 341.00), 6: ((LO, L + d), 341.00)}
    verts = tuple(SurfaceVertex(i, ll, z) for i, (ll, z) in sorted(pts.items()))
    faces = (SurfaceFace(1, "tunnel_ramp", "w", (0, 1, 2, 3, 4), (), "groundside"),
             SurfaceFace(2, "tunnel_ramp", "e", (0, 6, 5, 2, 1), (), "groundside"))
    return GradedSurface(icao="ZZZZ", ruleset="icao", origin=(33.435, -112.0),
                         crs="+proj=tmerc", identity_dp=11, vertices=verts,
                         faces=faces, breaklines=(), provenance={})


def _stations() -> list[float]:
    return [k / N for k in range(math.ceil(LO * N), math.floor(HI * N) + 1)
            if LO < k / N < HI]


def _parse(text: str):
    root = ET.fromstring(text)
    nodes = {}
    for n in root.iter("node"):
        alt = [t.get("v") for t in n.findall("tag") if t.get("k") == "alt_abs"]
        nodes[n.get("id")] = (n.get("lat"), n.get("lon"), alt[0] if alt else None)
    ways = [[nd.get("ref") for nd in w.findall("nd")] for w in root.iter("way")]
    return nodes, ways


def _pieces():
    files = render_tile_pieces(_surface(), LAW)
    assert sorted(files) == [WEST, EAST]
    return {k: _parse(patch_text(f.attrs, None, f.body)) for k, f in files.items()}


def test_the_carried_roles_are_the_structure_cuts_and_the_pavement_but_the_runway():
    assert carry_roles(LAW) == {
        "tunnel_ramp", "door_ramp", "wall_corridor_ramp", "garage_ramp",
        "apron", "junction", "stub", "cross_connector", "primary_parallel",
        "secondary_parallel"}
    assert carry_roles(_law_off()) == frozenset()


def test_every_edge_station_in_the_span_is_a_vertex_valued_on_the_edge():
    s = with_edge_stations(_surface(), LAW)
    vs = {v.id: v for v in s.vertices}
    on_line = sorted(v.ll[0] for v in s.vertices if v.ll[1] == L)
    assert on_line == sorted([LO, MID, HI, *_stations()])
    assert len(_stations()) == 3
    for v in s.vertices:
        if v.id > 6:                    # a station: linear on its own edge
            a, b = (vs[0], vs[1]) if v.ll[0] < MID else (vs[1], vs[2])
            t = (v.ll[0] - a.ll[0]) / (b.ll[0] - a.ll[0])
            assert v.z == round(a.z + (b.z - a.z) * t, 2)
    # both faces thread the SAME station ids, in their own ring order
    west, east = s.faces
    st = [i for i in west.ring if i > 6]
    assert sorted(st) == sorted(i for i in east.ring if i > 6) and len(st) == 3
    # a surface with no edge on a graticule line is returned unchanged
    plain = _dc.replace(_surface(), faces=(_surface().faces[0],),
                        vertices=tuple(_dc.replace(v, ll=(v.ll[0], v.ll[1] - 0.01))
                                       for v in _surface().vertices))
    assert with_edge_stations(plain, LAW) is plain
    assert _graticule_axis((33.1, L), (33.2, L)) == 1
    assert _graticule_axis((33.0, -112.3), (33.0, -112.2)) == 0
    assert _graticule_axis((33.1, L + 1e-9), (33.2, L)) is None


def test_both_pieces_carry_identical_nodes_on_the_line():
    pieces = _pieces()
    lines = {}
    for tile, (nodes, _ways) in pieces.items():
        lines[tile] = sorted(v for v in nodes.values() if float(v[1]) == L)
    assert lines[WEST] == lines[EAST]           # text for text: lat, lon, alt
    lats = sorted(float(v[0]) for v in lines[WEST])
    assert lats == sorted([LO, MID, HI, *_stations()])


def _tile_edge(tile, nodes, ways, dem_of, lat_lo, lat_hi):
    """The tile's own mesh edge on lon −112: the piece's rings as the patch
    step encodes them, then the gluing network over this tile's DEM — the
    production order (patches first, first producer keeps its z)."""
    vm = VECT.Vector_Map()
    origin = numpy.array([tile[1], tile[0]], dtype=float)
    for w in ways:
        if len(w) < 4 or w[0] != w[-1]:
            continue
        way = numpy.array([[float(nodes[i][1]), float(nodes[i][0]),
                            float(nodes[i][2])] for i in w])
        way[:, :2] -= origin
        vm.insert_way(way, "INTERP_ALT", check=True)
    edge_x = float(L - tile[1])                 # 1.0 west, 0.0 east
    segs = VMAP.GLUE_SEGMENTS
    glue = geometry.LineString([(edge_x, y) for y in numpy.arange(0, segs + 1) / segs])
    vm.encode_MultiLineString(glue, dem_of, "DUMMY", check=True, skip_cut=True)
    vm.snap_to_grid(9)
    lo, hi = lat_lo - tile[0], lat_hi - tile[0]
    return {round(y, 9): vm.data_nodes[i] for i, (x, y) in vm.nodes_dico.items()
            if x == edge_x and lo - 1e-9 <= y <= hi + 1e-9}


def _edge_of_tile(tile, nodes, ways, dem_of):
    return _tile_edge(tile, nodes, ways, dem_of, LO, HI)


def _dems():
    """Two DIFFERENT tile DEMs, 6 m apart."""
    return {WEST: lambda way: 400.0 + way[:, 1], EAST: lambda way: 406.0 + way[:, 1]}


def test_the_two_tiles_mesh_edges_are_bit_identical_in_the_span():
    """THE HARD TEST: two different DEMs, the same edge."""
    pieces = _pieces()
    edges = {t: _edge_of_tile(t, *pieces[t], _dems()[t]) for t in (WEST, EAST)}
    assert edges[WEST] == edges[EAST]
    ys = sorted(edges[WEST])
    want = sorted(round(s - 33.0, 9) for s in [LO, MID, HI, *_stations()])
    assert ys == want
    # every height on the edge is the solved surface's, never a DEM's
    assert all(334.0 < z < 335.0 for z in edges[WEST].values())


def test_without_the_stations_a_glue_node_lands_the_dem_in_the_span():
    """The instrument proves itself: the same pieces with the stations
    stripped carry a DEM node inside the span, and the edges disagree."""
    pieces = _pieces()
    stations = {round(s, 11) for s in _stations()}
    stripped = {}
    for t, (nodes, ways) in pieces.items():
        drop = {i for i, v in nodes.items() if float(v[1]) == L
                and round(float(v[0]), 11) in stations}
        stripped[t] = (nodes, [[i for i in w if i not in drop] for w in ways])
    edges = {t: _edge_of_tile(t, *stripped[t], _dems()[t]) for t in (WEST, EAST)}
    assert edges[WEST] != edges[EAST]
    assert any(z > 399.0 for z in edges[WEST].values())


def test_exact_keys_put_carried_vertices_on_the_line_and_its_stations():
    st = math.ceil(33.4348 * N) / N
    lat = numpy.array([st + 1.0e-6, 33.43500, 33.43600, st - 2.0e-6])
    lon = numpy.array([L + 1.0e-6, L - 2.0e-6, L - 0.001, L + 1.5e-6])
    got = exact_keys({0, 1, 2, 3}, lat, lon, LAW, 0.3)
    # 0 and 3 both stand within 0.3 m of the station: the nearer takes it
    assert got[0] == (st, L)
    assert got[3] == (lat[3], L)
    assert got[1] == (33.43500, L)
    assert 2 not in got                         # 93 m off the line
    assert exact_keys(set(), lat, lon, LAW, 0.3) == {}


def test_a_corner_beside_the_line_never_folds_an_edge_already_on_it():
    """KPHX's parallel taxiway at 33.430545: vertex 0 on the line joins 2,
    9 m north on the line, and the corner 1, 0.2 m beside it and 0.5 m north.
    Moved onto the line, 0-1 would lie on 0-2."""
    lat = numpy.array([33.4305446, 33.4305491, 33.4306258])
    lon = numpy.array([L, L - 2.0e-6, L])
    edges = [(0, 1), (2, 0)]
    assert set(exact_keys({0, 1, 2}, lat, lon, LAW, 0.3)) == {0, 1, 2}
    assert set(exact_keys({0, 1, 2}, lat, lon, LAW, 0.3, edges)) == {0, 2}
    # one on each side of the vertex: both stay
    lat[1] = 33.4305400
    assert set(exact_keys({0, 1, 2}, lat, lon, LAW, 0.3, edges)) == {0, 1, 2}


def test_no_vertex_comes_to_the_line_across_its_own_face():
    """LOWS 47.7940012,13: a lot's strip 0.5 m wide along the line; the vertex of its far
    side at 47.7940037 came onto the line, over the strip's near side."""
    lat = numpy.array([47.79392274858, 47.7939407366, 47.7939453125, 47.79404866336,
                       47.7940036938, 47.79399919684])
    lon = 13.0 + numpy.array([-3.5e-6, 3.2e-6, 3.2e-6, -3.5e-6, -3.5e-6, -3.5e-6])
    ring, carried = [0, 1, 2, 3, 4, 5], {1, 2, 4}
    assert set(exact_keys(carried, lat, lon, LAW, 0.3)) == carried
    assert set(exact_keys(carried, lat, lon, LAW, 0.3, (), [ring])) == {1, 2}


def test_carried_vertices_are_the_band_faces_vertices():
    band = geometry.box(-5.0, -100.0, 5.0, 100.0)
    inside = geometry.box(-5.0, 0.0, 5.0, 20.0)
    outside = geometry.box(5.0, 0.0, 30.0, 20.0)
    faces = [(inside, None), (outside, None)]
    vxy = [(-5.0, 0.0), (5.0, 20.0), (30.0, 0.0), (0.0, 0.0), (5.0, 50.0)]
    assert carried_vertices(faces, [band], vxy, 0.3, LAW) == {0, 1, 3}
    assert carried_vertices([(outside, None)], [band], vxy, 0.3, LAW) == frozenset()
    assert carried_vertices(faces, [], vxy, 0.3, LAW) == frozenset()
