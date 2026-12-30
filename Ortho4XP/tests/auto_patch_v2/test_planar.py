"""M1 planar-map twins: the CYXY fixture builds a map that passes
I1-I7 with zero T-vertices, every edge once with both faces, faces
covering the classified pavement, a DEM sample on every vertex, chords
at the law's cap and vertices on the identity grid; the T-vertex
detector fires on an injected one; the CLI writes its products.  The
5 s wall-clock targets are ``timing``-marked twins at the end of the
file, deselected by default (RULINGS 2026-09-12z)."""
from __future__ import annotations

import dataclasses as _dc
import importlib
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

from auto_patch_v2.airport.load import load
from auto_patch_v2.classify import classify
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import chord_cap_m
from auto_patch_v2.model.planar import (Edge, EdgeKind, Face, PlanarError,
                                        PlanarMap, Vertex, validate)
from auto_patch_v2.planar import PlanarIndex, build, face_polygon, to_geojson
from auto_patch_v2.planar.build import _in_one_walk, _t_vertices
from auto_patch_v2.planar.chords import densify, stations

from test_airport_load import FIX, fixture_inputs

SRC = Path(__file__).resolve().parents[2] / "src" / "auto_patch_v2"


@pytest.fixture(scope="module")
def cyxy_map():
    law = Law.for_airport("CYXY")
    a = load("CYXY", fixture_inputs(), law)
    cl = classify(a, law)
    t0 = time.perf_counter()
    pm, stats = build(a, cl, law)
    return a, law, cl, pm, stats, time.perf_counter() - t0


def test_import_and_budget():
    # 1,000 lines is a guide, never a gate (RULINGS 2026-10-04 "FILE SIZE…"
    # a/b/c): ``tools/ratchets.py`` reports long files for the master to read.
    assert importlib.import_module("auto_patch_v2.planar")


def test_invariants_and_counts(cyxy_map):
    a, law, cl, pm, stats, wall = cyxy_map
    validate(pm)                                    # I1..I7
    assert stats.t_vertices == 0
    assert stats.vertices == len(pm.vertices) and stats.vertices <= 6660
    assert stats.faces >= 200 and stats.edges > stats.faces
    assert all(v.dem_z is not None for v in pm.vertices.values())
    pairs = {e.length_key for e in pm.edges.values()}
    assert len(pairs) == len(pm.edges)               # every edge exactly once
    assert all(len(pm.faces_of_edge(e)) >= 1 for e in pm.edges)
    # both faces recorded: an edge between two pavement faces names both
    two = [e for e in pm.edges.values() if e.left_face is not None and e.right_face is not None]
    assert len(two) > stats.edges // 2
    assert stats.min_vertex_spacing_m >= law.tables.emit.identity.min_distinct_spacing_m - 1e-9
    assert stats.max_chord_m <= law.tables.emit.chords.pavement_max_chord_m + 1e-6


def test_faces_cover_the_classified_pavement(cyxy_map):
    a, law, cl, pm, stats, wall = cyxy_map
    cells = unary_union([Polygon(c.ring, c.holes) for c in cl.cells])
    faces = unary_union([face_polygon(pm, f) for f, face in pm.faces.items()
                         if face.role != "graded_strip"])
    assert faces.area == pytest.approx(cells.area, rel=0.01)
    assert cells.difference(faces).area < 0.01 * cells.area
    assert faces.difference(cells).area < 0.01 * cells.area
    roles = {f.role for f in pm.faces.values()}
    assert {"runway", "runway_crossing", "apron", "building", "graded_strip"} <= roles
    for f in pm.faces.values():
        assert f.role in law.tables.precedence.roles
        assert f.side == law.tables.precedence.roles[f.role].side
    strips = [f for f in pm.faces.values() if f.role == "graded_strip"]
    assert strips and all(f.ref.startswith("adjacent_ground:") for f in strips)
    assert any(f.code_number == 4 for f in strips) and any(f.code_letter for f in strips)


def test_breaklines_and_edge_kinds(cyxy_map):
    a, law, cl, pm, stats, wall = cyxy_map
    kinds = {b.kind for b in pm.breaklines.values()}
    assert {"runway_profile", "taxi_centerline", "road_centerline"} <= kinds
    for b in pm.breaklines.values():
        vs = b.vertices(pm)
        assert len(vs) == len(b.edges) + 1
        for eid in b.edges:
            assert pm.edges[eid].kind in (EdgeKind.BREAKLINE, EdgeKind.CENTERLINE)
    prof = [b for b in pm.breaklines.values() if b.kind == "runway_profile"]
    assert {b.ref for b in prof} == {"02/20", "14L/32R", "14R/32L"}
    spacing = law.tables.emit.chords.station_spacing_m
    for b in prof:
        for eid in b.edges:
            e = pm.edges[eid]
            (ax, ay), (bx, by) = pm.vertices[e.a].xy, pm.vertices[e.b].xy
            assert ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 <= spacing + 1.0
    assert any(e.kind == EdgeKind.ZONE for e in pm.edges.values())


def test_t_vertex_detector_fires():
    """A vertex on an edge's interior that is not its endpoint: the
    builder cannot produce one; the detector and I5 both catch it."""
    pts = {0: (0, 0), 1: (10, 0), 2: (10, 10), 3: (0, 10), 4: (20, 0), 5: (20, 10),
           6: (10, 5)}
    inc = {0: (0,), 1: (0, 1), 2: (0, 1), 3: (0,), 4: (1,), 5: (1,), 6: (1,)}
    verts = {i: Vertex(i, tuple(map(float, p)), (float(p[1]), float(p[0])), 1.0, inc[i])
             for i, p in pts.items()}
    E = EdgeKind.BOUNDARY
    edges = {0: Edge(0, 0, 1, 0, None, E), 1: Edge(1, 1, 2, 0, None, E),
             2: Edge(2, 2, 3, 0, None, E), 3: Edge(3, 3, 0, 0, None, E),
             4: Edge(4, 1, 4, None, 1, E), 5: Edge(5, 4, 5, None, 1, E),
             6: Edge(6, 5, 2, None, 1, E), 7: Edge(7, 2, 6, None, 1, E),
             8: Edge(8, 6, 1, None, 1, E)}
    faces = {0: Face(0, "apron", "p", (0, 1, 2, 3), ()),
             1: Face(1, "stub", "t", (4, 5, 6, 7, 8), ())}
    pm = PlanarMap("T", verts, edges, faces, {})
    assert _t_vertices(pm) == 1          # vertex 6 lies on edge 1 (1-2)
    validate(pm)                         # the dataclass invariants alone accept it...
    # ...and a map where the shared edge is one record cannot express it:
    inc2 = dict(inc)
    inc2[6] = (0, 1)
    verts2 = {i: _dc.replace(v, incident_faces=inc2[i]) for i, v in verts.items()}
    with pytest.raises(PlanarError, match="I5"):
        validate(PlanarMap("T", verts2, edges, faces, {}))


def test_chords():
    pts = densify([(0.0, 0.0), (100.0, 0.0)], 30.0)
    assert len(pts) == 5 and pts[-1] == (100.0, 0.0)
    assert all(abs(b[0] - a[0]) <= 30.0 + 1e-9 for a, b in zip(pts, pts[1:]))
    ring = densify([(0.0, 0.0), (50.0, 0.0), (50.0, 50.0)], 60.0, closed=True)
    assert ring[0] == ring[-1] and len(ring) == 5
    assert len(stations([(0.0, 0.0), (0.0, 25.0)], 12.0)) == 4


def test_index_and_geojson(cyxy_map, tmp_path):
    a, law, cl, pm, stats, wall = cyxy_map
    idx = PlanarIndex(pm)
    fid = next(iter(pm.faces))
    p = face_polygon(pm, fid).representative_point()
    assert fid in idx.faces_at(p.x, p.y)
    faces, lines = to_geojson(pm, a.frame)
    assert len(faces["features"]) == len(pm.faces)
    assert len(lines["features"]) == len(pm.breaklines)
    g = faces["features"][0]["geometry"]["coordinates"][0]
    assert g[0] == g[-1] and abs(g[0][1] - 60.71) < 0.05


def test_cli_writes_products(tmp_path):
    from auto_patch_v2.planar.__main__ import main
    out = tmp_path / "planar"
    rc = main(["CYXY", "--out", str(out), "--xplane-root", str(FIX),
               "--cifp-dir", str(FIX / "CIFP"), "--data-root", str(FIX),
               "--dem-frame", "authored"])
    assert rc == 0
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert rep["planar"]["t_vertices"] == 0 and rep["planar"]["faces"] > 0
    assert (out / "faces.geojson").stat().st_size > 1000
    assert (out / "breaklines.geojson").stat().st_size > 100
    assert rep["load"]["pack_name"] == "CYXY Fixture"


def test_default_inputs_mod_cache_root_follows_the_lane_redirect(tmp_path, monkeypatch):
    """THE IMPLICIT ``Airport_mod_cache`` ROOT IS THE ENGINE ACCESSOR'S
    (2026-09-13, lane modcacheguard).  ``default_inputs`` used to join
    ``ENGINE_DIR / "Airport_mod_cache"`` itself, so ``explain KCLT`` under
    an exported ``O4_AIRPORT_MOD_CACHE_DIR`` still read the SHARED repo's
    cache and its freshness refusal named that path.  Three assertions:
    the redirect is honoured; an explicit ``--data-root`` still wins (the
    accessor's own rule); and the freshness guard in ``airport/load.py``
    READS THE REDIRECTED ROOT — an empty lane root refuses NAMING it, a
    dump seeded lane-local is the one served."""
    import shutil
    from auto_patch_v2.airport.dsf import text_dump_tag
    from auto_patch_v2.airport.load import load_with_report
    from auto_patch_v2.planar.__main__ import default_inputs

    lane = tmp_path / "lane_mod_cache"
    lane.mkdir()
    monkeypatch.delenv("ORTHO4XP_DATA_ROOT", raising=False)
    monkeypatch.setenv("O4_AIRPORT_MOD_CACHE_DIR", str(lane))
    implicit = default_inputs(str(FIX), str(FIX / "CIFP"), dem_frame="authored")
    assert implicit.mod_cache_root == str(lane)
    explicit = default_inputs(str(FIX), str(FIX / "CIFP"), str(FIX),
                              dem_frame="authored")
    assert explicit.mod_cache_root == str(FIX / "Airport_mod_cache")

    # a pack carrying a REAL tile DSF (the fixture ships none), so the
    # freshness guard is reached
    xp = tmp_path / "xp"
    shutil.copytree(FIX / "Custom Scenery", xp / "Custom Scenery")
    dsf = (xp / "Custom Scenery" / "CYXY Fixture" / "Earth nav data"
           / "+60-140" / "+60-136.dsf")
    dsf.parent.mkdir(parents=True)
    dsf.write_bytes(b"XPLNEDSF fixture bytes")
    inputs = _dc.replace(
        default_inputs(str(xp), str(FIX / "CIFP"), dem_frame="authored"),
        osm_root=str(FIX / "OSM_data"), elevation_root=str(FIX / "Elevation_data"))
    assert inputs.mod_cache_root == str(lane)
    law = Law.for_airport("CYXY")
    with pytest.raises(RuntimeError) as exc:
        load_with_report("CYXY", inputs, law)
    msg = str(exc.value)
    assert str(lane / "CYXY Fixture") in msg, msg
    assert str(FIX / "Airport_mod_cache") not in msg, msg
    # the refusal states the REAL condition (#560): no dump, by its name
    owed = f"+60-136.dsf.{text_dump_tag(str(dsf))}.text"
    assert f"no text dump of it ({owed})" in msg, msg
    assert "newer than" not in msg, msg

    # an EMPTY dump under that name is no dump, and the refusal says empty
    (lane / "CYXY Fixture").mkdir()
    dump = lane / "CYXY Fixture" / owed
    dump.write_bytes(b"")
    with pytest.raises(RuntimeError, match=r"EMPTY \(0 bytes\)"):
        load_with_report("CYXY", inputs, law)

    # seeded lane-local under the engine's own name, the read lands there
    shutil.copy(FIX / "Airport_mod_cache" / "CYXY Fixture" / "+60-136.dsf.fixture.text",
                dump)
    _, rep = load_with_report("CYXY", inputs, law)
    assert rep.dsf_dump_path == str(dump)
    assert not rep.dsf_dump_stale


# ── wall-clock twins: ``timing``-marked, deselected by default ─────────────
# (RULINGS 2026-09-12z; CLAUDE.md "Traps still on you": single-run wall
# times swing +/-25 %, a budget is read on the MEDIAN of N runs)

@pytest.mark.timing
def test_planar_build_wall(cyxy_map, timing_runs):
    """The CYXY fixture's planar map builds under 5 s (median)."""
    from conftest import median_wall
    a, law, cl, _pm, _stats, _wall = cyxy_map

    def one():
        t0 = time.perf_counter()
        build(a, cl, law)
        return time.perf_counter() - t0
    assert median_wall(one, timing_runs) < 5.0


@pytest.mark.timing
def test_cli_wall(tmp_path, timing_runs):
    """The planar CLI writes its products under 5 s (median), and its own
    ``wall_s.total`` agrees."""
    from conftest import median_wall
    from auto_patch_v2.planar.__main__ import main

    def one():
        out = tmp_path / "planar"
        t0 = time.perf_counter()
        rc = main(["CYXY", "--out", str(out), "--xplane-root", str(FIX),
                   "--cifp-dir", str(FIX / "CIFP"), "--data-root", str(FIX),
                   "--dem-frame", "authored"])
        wall = time.perf_counter() - t0
        assert rc == 0
        rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
        assert rep["wall_s"]["total"] <= wall + 1e-6
        return wall
    assert median_wall(one, timing_runs) < 5.0


@pytest.mark.parametrize("turned", [False, True])
def test_a_line_past_a_triangle_is_one_walk_however_its_edges_are_stored(turned):
    """KPHX 33.433235,-111.992288: the two chords and the third edge at a bend all lie on a
    taxiway's line; its walk ended a point short, apart from the line after it."""
    xy = [(0.0, 0.0), (10.0, 0.0), (10.4, 0.4), (10.5, 0.1), (20.0, 5.0)]
    ends = [(0, 1), (1, 2), (1, 3), (3, 2), (2, 4)]
    edges = [NS(a=b, b=a) if turned else NS(a=a, b=b) for a, b in ends]
    line = shapely.LineString([xy[0], xy[1], xy[2], xy[4]])
    assert _in_one_walk([0, 1, 2, 3, 4], edges, xy, line) == (0, 1, 4)
    assert _in_one_walk([0, 1, 4], edges, xy, line) == (0, 1, 4)
