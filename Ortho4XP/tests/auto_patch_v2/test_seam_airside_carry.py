"""AIRSIDE PAVEMENT CARRIED THROUGH THE TILE-SEAM BAND (issue #1645; spec
``docs/specs/seam-cut-carry-20261211.md`` "Airside pavement").

KPHX's class, in synthetic form: an apron crosses a meridian where the DEM
climbs 1.3 m in 13 m along the line.  Pinned to that ground the apron cannot
meet its own limit beside the line; carried, it is one apron graded by its own
law, split at the line, and both tiles' mesh edges are bit-identical over two
DIFFERENT tile DEMs.  The ground beside it stays pinned, and so does a runway.
Synthetic geometry; nothing here names an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from auto_patch_v2.classify.roles import Cell, Classification
from auto_patch_v2.constraints import generate
from auto_patch_v2.constraints.runway_chord import with_runway_chord
from auto_patch_v2.emit.graded import graded_surface
from auto_patch_v2.emit.osm_adapter import patch_text, render_tile_pieces
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import role_cap
from auto_patch_v2.model.airport import Airport, Runway, RunwayEnd, SceneryPack
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.planar.build import build
from auto_patch_v2.planar.overlay import Region, merge_slivers
from auto_patch_v2.planar.seam_carry import graticule_xy
from shapely.geometry import LineString, Polygon

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_seam_cut_carry import _parse, _tile_edge  # noqa: E402

L = -112.0                              # the meridian the fixture crosses
WEST, EAST = (33, -113), (33, -112)
LAT0 = 33.435
CLIMB_M, CLIMB_OVER_M = 1.3, 13.0       # KPHX 33.43637..33.43648
APRON_Y = (-60.0, 60.0)


class _SteepDem:
    """Flat at 340 m but for one climb along the line, at y = 0."""
    provenance = {"synthetic": "steep"}

    def z(self, x: float, y: float) -> float:
        return 340.0 + CLIMB_M * min(max(y / CLIMB_OVER_M, 0.0), 1.0)

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def _law(carry: bool) -> Law:
    law = Law.for_airport("ZZZZ")
    t = law.tables
    seam = _dc.replace(t.emit.seam, carry_structure_cuts=carry)
    return _dc.replace(law, tables=_dc.replace(t, emit=_dc.replace(t.emit, seam=seam)))


def _solved(law: Law):
    """The solved map: an apron of two cells meeting 20 m west of the line, a
    car park against its north edge, a runway across the line 400 m south."""
    from auto_patch_v2.solve import Status, solve_design
    frame = Frame("ZZZZ", origin=(LAT0, L), identity_dp=11)
    ends = (RunwayEnd("09", (-900.0, -400.0), (LAT0, L), 0.0, 0.0, 340.0, "fixture"),
            RunwayEnd("27", (900.0, -400.0), (LAT0, L), 0.0, 0.0, 340.0, "fixture"))
    rw = Runway("09/27", 45.0, 1, ends, 3, "D")
    airport = Airport("ZZZZ", "Synthetic", frame, 340.0, (rw,), (), (), {}, (),
                      (), (), (), (), (), (), SceneryPack("fixture", "apt.dat", "0", (), ()),
                      _SteepDem(), law.ruleset_key)

    def box(i, role, ref, x0, y0, x1, y1, side="airside"):
        return Cell(i, role, ref, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), (), 3, "D",
                    side, "fixture", {})
    (y0, y1) = APRON_Y
    cells = (box(0, "runway", "09/27", -900.0, -422.5, 900.0, -377.5),
             box(1, "apron", "west", -90.0, y0, -20.0, y1),
             box(2, "apron", "east", -20.0, y0, 90.0, y1),
             box(3, "groundside_pavement", "lot", -60.0, y1, 60.0, y1 + 40.0, "groundside"))
    pm, stats = build(airport, Classification(cells, (), {}, ()), law)
    pm = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm, law, airport)
    sol, _rep = solve_design(pm, cs, law)
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    return airport, pm, sol, graded_surface(pm, law, sol, airport.frame.origin,
                                            airport.frame.crs), stats


@pytest.fixture(scope="module")
def on():
    return _solved(_law(True))


@pytest.fixture(scope="module")
def off():
    return _solved(_law(False))


def _worst_apron_grade(surface) -> float:
    """The steepest apron face edge of 1 m or more near the line (m/m)."""
    vs = {v.id: v for v in surface.vertices}
    k = 111320.0 * math.cos(math.radians(LAT0))
    worst = 0.0
    for f in surface.faces:
        if f.role != "apron":
            continue
        for ring in (f.ring, *f.holes):
            for a, b in zip(ring, (*ring[1:], ring[0]), strict=True):
                (la, lo), (lb, mo) = vs[a].ll, vs[b].ll
                d = math.hypot((lb - la) * 110540.0, (mo - lo) * k)
                if d >= 1.0 and min(abs(lo - L), abs(mo - L)) * k < 10.0:
                    worst = max(worst, abs(vs[b].z - vs[a].z) / d)
    return worst


def _line_vertices(surface) -> dict[float, float]:
    return {v.ll[0]: v.z for v in surface.vertices if v.ll[1] == L}


def test_the_apron_meets_its_own_limit_across_the_line(on, off):
    law = _law(True)
    cap = role_cap(law, "apron", 3, "D").value
    tol = 0.02                          # two emitted centimetres over 1 m
    assert _worst_apron_grade(on[3]) <= cap + tol
    # the instrument proves itself: pinned, the same apron is the DEM's climb
    assert _worst_apron_grade(off[3]) > 0.05


def test_no_face_straddles_the_line_and_only_pavement_stands_in_the_band(on, off):
    surface = on[3]
    vs = {v.id: v for v in surface.vertices}
    half = 5.0 / (111320.0 * math.cos(math.radians(LAT0)))
    in_band = set()
    for f in surface.faces:
        lons = [vs[i].ll[1] for i in f.ring]
        assert max(lons) <= L or min(lons) >= L
        if max(abs(x - L) for x in lons) <= half * 1.001:
            in_band.add(f.role)
    assert in_band == {"apron"}
    assert _line_vertices(surface) and not _line_vertices(off[3])


def test_the_ground_and_the_runway_stay_pinned(on):
    airport, pm, sol, _surface, _stats = on
    k = pm.seam_vertices
    roles = {}
    for f in pm.faces.values():
        for e in f.ring:
            for v in (pm.edges[e[0]].a, pm.edges[e[0]].b) if isinstance(e, tuple) \
                    else (pm.edges[abs(e)].a, pm.edges[abs(e)].b):
                roles.setdefault(v, set()).add(f.role)
    pinned = {r for v in k for r in roles.get(v, ())}
    assert {"runway", "groundside_pavement"} <= pinned
    for v in k:
        if "runway" in roles.get(v, ()) or "groundside_pavement" in roles.get(v, ()):
            assert float(sol.z[v]) == pytest.approx(pm.vertices[v].dem_z, abs=0.011)
    assert not [v for v in k if roles.get(v) == {"apron"}]


def test_both_tiles_mesh_one_edge_over_two_different_dems(on):
    law = _law(True)
    surface = on[3]
    files = render_tile_pieces(surface, law)
    assert sorted(files) == [WEST, EAST]
    pieces = {t: _parse(patch_text(f.attrs, None, f.body)) for t, f in files.items()}
    text = {t: sorted(v for v in nodes.values() if float(v[1]) == L)
            for t, (nodes, _w) in pieces.items()}
    assert text[WEST] == text[EAST] and len(text[WEST]) >= 3
    lats = [float(v[0]) for v in text[WEST]]
    lo, hi = min(lats), max(lats)
    dems = {WEST: lambda way: 400.0 + way[:, 1], EAST: lambda way: 406.0 + way[:, 1]}
    edges = {t: _tile_edge(t, *pieces[t], dems[t], lo, hi) for t in (WEST, EAST)}
    assert edges[WEST] == edges[EAST] and len(edges[WEST]) == len(text[WEST])
    assert all(339.0 < z < 343.0 for z in edges[WEST].values())     # never a DEM's


def test_a_sliver_is_never_merged_across_the_tile_line(on):
    frame = on[0].frame
    to_xy, to_ll = frame.transformers()
    x = graticule_xy(to_xy, to_ll, L, LAT0)[0]
    big = Polygon([(x, 0), (x + 30, 0), (x + 30, 20), (x, 20)])
    sliver = Polygon([(x - 0.4, 0), (x, 0), (x, 20), (x - 0.4, 20)])
    region = Region("apron", "a", big.union(sliver), "cell", "airside")
    faces = [(big, region), (sliver, region)]
    assert merge_slivers(faces, 16.0, 0.5)[1] == 1
    line = LineString([(x, -5), (x, 25)]).buffer(0.05)
    assert merge_slivers(faces, 16.0, 0.5, line) == (faces, 0)
    assert np.isclose(sum(p.area for p, _r in faces), 30.4 * 20)
