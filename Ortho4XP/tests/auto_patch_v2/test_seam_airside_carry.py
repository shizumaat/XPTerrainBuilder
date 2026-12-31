"""AIRSIDE PAVEMENT CARRIED THROUGH THE TILE-SEAM BAND (issue #1645; spec
``docs/specs/seam-cut-carry-20261211.md`` "Airside pavement").

KPHX's class, in synthetic form: an apron crosses a meridian where the DEM
climbs 5.3 m along the line, inside one segment of the mesh's edge.  Pinned to
that ground the apron cannot meet its own limit beside the line; carried, it is
one apron graded by its own law, split at the line, and both tiles' mesh edges are bit-identical
over two DIFFERENT tile DEMs.  The ground beside it stays pinned, and so does a runway.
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
from auto_patch_v2.geom.authored_ground import Ground, Shape
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import role_cap
from auto_patch_v2.model.airport import Airport, OsmWay, Runway, RunwayEnd, SceneryPack
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.planar.build import build
from auto_patch_v2.planar.overlay import Region, merge_slivers
from auto_patch_v2.planar.platform import Platform, merge_platform_faces
from auto_patch_v2.planar.seam_carry import carried_vertices, graticule_xy
from shapely.geometry import LineString, Polygon, box

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_seam_cut_carry import _parse, _tile_edge  # noqa: E402

L = -112.0                              # the meridian the fixture crosses
WEST, EAST = (33, -113), (33, -112)
LAT0 = 33.435
CLIMB_M, CLIMB_OVER_M = 5.3, 13.0       # KPHX: 339.80 to 345.10 on one 54 m edge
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
    car park against its north edge, another past open ground, a terminal
    across the line at its south edge, a runway across the line 400 m south."""
    from auto_patch_v2.solve import Status, solve_design
    frame = Frame("ZZZZ", origin=(LAT0, L), identity_dp=11)
    ends = (RunwayEnd("09", (-900.0, -400.0), (LAT0, L), 0.0, 0.0, 340.0, "fixture"),
            RunwayEnd("27", (900.0, -400.0), (LAT0, L), 0.0, 0.0, 340.0, "fixture"))
    rw = Runway("09/27", 45.0, 1, ends, 3, "D")
    airport = Airport("ZZZZ", "Synthetic", frame, 340.0, (rw,), (), (), {}, (),
                      (), (), (), (), (), (), SceneryPack("fixture", "apt.dat", "0", (), ()),
                      _SteepDem(), law.ruleset_key)

    def cell(i, role, ref, x0, y0, x1, y1, side="airside"):
        return Cell(i, role, ref, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), (), 3, "D",
                    side, "fixture", {})
    (y0, y1) = APRON_Y
    cells = (cell(0, "runway", "09/27", -900.0, -422.5, 900.0, -377.5),
             cell(1, "apron", "west", -90.0, y0, -20.0, y1),
             cell(2, "apron", "east", -20.0, y0, 90.0, y1),
             cell(3, "groundside_pavement", "lot", -60.0, y1, 60.0, y1 + 40.0, "groundside"),
             cell(6, "groundside_pavement", "lot2", -60.0, y1 + 70.0, 60.0, y1 + 100.0,
                  "groundside"),
             cell(4, "building", "building7", -60.0, y0 - 50.0, 60.0, y0),
             # a stub on the runway's edge: the runway keeps the corners they share
             cell(5, "stub", "stub1", -20.0, -377.5, 20.0, -340.0))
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
    cap = role_cap(law, "apron", 3, "D").longitudinal
    tol = 0.02                          # two emitted centimetres over 1 m
    assert _worst_apron_grade(on[3]) <= cap + tol
    # the instrument proves itself: pinned, the same apron is the DEM's climb
    assert _worst_apron_grade(off[3]) > 0.05


def test_no_face_straddles_the_line_and_only_what_joins_the_airside_stands_in_the_band(on, off):
    surface = on[3]
    vs = {v.id: v for v in surface.vertices}
    inside = 3.0 / (111320.0 * math.cos(math.radians(LAT0)))
    in_band, lots = set(), set()
    for f in surface.faces:
        lons = [vs[i].ll[1] for i in f.ring]
        assert max(lons) <= L or min(lons) >= L
        if min(abs(x - L) for x in lons) <= inside:
            in_band.add(f.role)
            lots |= {f.ref.split("#")[0]} if f.role == "groundside_pavement" else set()
    assert in_band == {"apron", "building", "stub", "groundside_pavement"}
    assert lots == {"lot"}          # (the one beside the apron, not the one past the ground)
    assert _line_vertices(surface) and not _line_vertices(off[3])


def _runway_pins(pm) -> set:
    return {pm.vertices[v].key for f in pm.faces.values() if f.role == "runway"
            for v in pm.ring_vertices(f.ring)} & {pm.vertices[v].key for v in pm.seam_vertices}


def test_a_runway_keeps_every_pin_it_shares_with_carried_pavement(on, off):
    assert _runway_pins(off[1]) and _runway_pins(on[1]) == _runway_pins(off[1])
    # the runway's end snapped 2 cm outside the band's edge (KPHX 25R/07L: the
    # corner it shares with a stub went free and fell 0.15 m)
    runway = Region("runway", "r", Polygon(), 4, "E", "airside", "cell")
    stub = Region("stub", "s", Polygon(), 4, "E", "airside", "cell")
    faces = [(box(5.02, 0, 50, 20), runway), (box(-5, 20, 5.02, 40), stub)]
    got = carried_vertices(faces, [box(-5, -50, 5, 50)], [(5.02, 20.0), (5.02, 40.0)], 0.3,
                           _law(True))
    assert got == {1}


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
    assert not [v for v in k if roles.get(v) and roles[v] <= {"apron", "building"}]


def test_the_terminal_the_apron_holds_is_one_level_across_the_line(on, off):
    """KPHX Terminal 4's class: band pins on the pad's rim seated it at the
    ground under it, not at its apron."""
    _airport, pm, sol, surface, _stats = on
    assert "building7" in pm.registries.held
    vs = {v.id: v for v in surface.vertices}
    faces = [f for f in surface.faces if f.ref == "building7"]
    assert len(faces) == 2              # split at the tile line, one in each tile
    zs = [vs[i].z for f in faces for i in f.ring]
    assert max(zs) - min(zs) <= 0.02
    pinned = {v for f in off[1].faces.values() if f.ref == "building7"
              for v in off[1].ring_vertices(f.ring)} & off[1].seam_vertices
    assert pinned                       # the same pad, uncarried, is pinned


def test_one_pads_faces_are_never_merged_across_the_tile_line():
    region = Region("building", "b", Polygon(), None, None, "airside", "cell")
    faces = [(box(x, y, x + 10, y + 10), region) for x in (0, 10) for y in (0, 10)]
    pads = [Platform("b", 400.0, 5)]
    assert len(merge_platform_faces(faces, pads)[0]) == 1
    line = LineString([(10, -5), (10, 25)]).buffer(0.001)
    got, gone = merge_platform_faces(faces, pads, line)
    assert gone == 2 and sorted(p.bounds for p, _r in got) == [(0, 0, 10, 20), (10, 0, 20, 20)]


def test_both_tiles_mesh_one_edge_over_two_different_dems(on):
    law = _law(True)
    surface = on[3]
    files = render_tile_pieces(surface, law)
    assert sorted(files) == [WEST, EAST]
    pieces = {t: _parse(patch_text(f.attrs, None, f.body)) for t, f in files.items()}
    text = {t: sorted(v for v in nodes.values() if float(v[1]) == L)
            for t, (nodes, _w) in pieces.items()}
    south = LAT0 - 150.0 / 110540.0     # the terminal and the apron, not the stub
    text = {t: [v for v in vs if float(v[0]) > south] for t, vs in text.items()}
    assert text[WEST] == text[EAST] and len(text[WEST]) >= 3
    lats = [float(v[0]) for v in text[WEST]]
    lo, hi = min(lats), max(lats)
    dems = {WEST: lambda way: 400.0 + way[:, 1], EAST: lambda way: 406.0 + way[:, 1]}
    edges = {t: _tile_edge(t, *pieces[t], dems[t], lo, hi) for t in (WEST, EAST)}
    assert edges[WEST] == edges[EAST] and len(edges[WEST]) == len(text[WEST])
    assert all(339.0 < z < 347.0 for z in edges[WEST].values())     # never a DEM's


class _FlatDem(_SteepDem):
    def z(self, x: float, y: float) -> float:
        return 340.0

    def z_many(self, x, y):
        return np.full(np.shape(x), 340.0)


def _held_way(west: float, east: float, role: str = "service_road"):
    """KPHX's Terminal 4: a mapped road, or a lot, from a pad of ours at ``west``
    to another across the line at ``east``, the survey at 340."""
    law = _law(True)
    frame = Frame("ZZZZ", origin=(LAT0, L), identity_dp=11)
    ends = (RunwayEnd("09", (-900.0, -400.0), (LAT0, L), 0.0, 0.0, 340.0, "fixture"),
            RunwayEnd("27", (900.0, -400.0), (LAT0, L), 0.0, 0.0, 340.0, "fixture"))
    pads = tuple(Shape("pad", 1, n, box(x, 100.0, x + 60.0, 130.0).exterior.coords[:-1], (z,) * 4)
                 for n, x, z in ((1, -72.0, west), (2, 12.0, east)))
    # (what holds its level: most of its edge lies on the survey.  With these two
    # alone the solver moves the whole structure there: ``ground_fit``)
    pads += (Shape("pad", 1, 3, box(200.0, 100.0, 500.0, 300.0).exterior.coords[:-1],
                   (340.0,) * 4),)
    way = OsmWay(-7, "airport_small_roads", ((-70.0, 115.0), (70.0, 115.0)), False,
                 {"highway": "service"})
    airport = Airport("ZZZZ", "Synthetic", frame, 340.0, (
        Runway("09/27", 45.0, 1, ends, 3, "D"),), (), (), {}, (), (), (), (), (), (), (),
        SceneryPack("fixture", "apt.dat", "0", (), ()), _FlatDem(), law.ruleset_key)
    airport = _dc.replace(airport, osm_ways=(way,) if role == "service_road" else (),
                         authored_ground=Ground(
        "", "", "", pads, {}, outlines=tuple(s.polygon for s in pads), added=frozenset({1, 2, 3})))
    road = box(-70.0, 111.0, 70.0, 119.0).exterior.coords[:-1]
    cells = (Cell(0, "runway", "09/27", tuple(box(-900.0, -422.5, 900.0, -377.5).exterior.coords
                                              [:-1]), (), 3, "D", "airside", "fixture", {}),
             Cell(1, role, "small_roads:-7" if role == "service_road" else "lot7", tuple(road), (),
                  None, None, "groundside", "fixture", {}))
    pm, _stats = build(airport, Classification(cells, (), {}, ()), law)
    return law, airport, pm


def _way_vertices(pm, role: str) -> set:
    return {v for f in pm.faces.values() if f.role == role and "object_floor" not in f.ref
            for v in pm.ring_vertices(f.ring)}


@pytest.mark.parametrize("role, z", [("service_road", 336.0), ("groundside_pavement", 344.0),
                                     ("parking_lot", 336.0)])
def test_pavement_between_two_pads_of_one_level_crosses_the_line_at_it(role, z):
    from auto_patch_v2.solve import solve_design
    law, airport, pm = _held_way(z, z, role)
    way = _way_vertices(pm, role)
    assert way and not way & pm.seam_vertices
    pm = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm, law, airport)
    sol, _rep = solve_design(pm, cs, law)
    surface = graded_surface(pm, law, sol, airport.frame.origin, airport.frame.crs)
    files = render_tile_pieces(surface, law)
    pieces = {t: _parse(patch_text(f.attrs, None, f.body)) for t, f in files.items()}
    text = {t: sorted(v for v in nodes.values() if float(v[1]) == L)
            for t, (nodes, _w) in pieces.items()}
    assert text[WEST] == text[EAST] and len(text[WEST]) >= 2
    on = [float(v[2]) for v in text[WEST] if 110.0 < (float(v[0]) - LAT0) * 110900.0 < 120.0]
    assert len(on) >= 3 and all(abs(h - z) < abs(h - 340.0) for h in on)   # the survey
    lats = [float(v[0]) for v in text[WEST]]
    dems = {WEST: lambda way: 400.0 + way[:, 1], EAST: lambda way: 406.0 + way[:, 1]}
    edges = {t: _tile_edge(t, *pieces[t], dems[t], min(lats), max(lats)) for t in (WEST, EAST)}
    assert edges[WEST] == edges[EAST] and len(edges[WEST]) == len(text[WEST])


@pytest.mark.parametrize("west, east", [(336.0, 340.0), (336.0, 344.0), (340.0, 340.0)])
@pytest.mark.parametrize("role", ["service_road", "groundside_pavement"])
def test_pavement_no_one_level_holds_on_both_sides_keeps_its_pins(role, west, east):
    pm = _held_way(west, east, role)[2]
    assert _way_vertices(pm, role) & pm.seam_vertices


def test_ground_that_ends_inside_the_band_holds_nothing_across_the_line():
    """LOWS 1.0.651: with nothing of a pad beyond the band the reader measured from an
    empty shape, and the airport had no patch."""
    from auto_patch_v2.planar.seam_carry import held_ways
    law, airport, _pm = _held_way(336.0, 336.0)
    ground = airport.authored_ground
    within = Shape("pad", 1, 4, box(-0.5, 105.0, 0.5, 125.0).exterior.coords[:-1], (336.0,) * 4)
    more = _dc.replace(airport, authored_ground=_dc.replace(
        ground, shapes=(*ground.shapes, within)))
    band = [box(-2.0, -500.0, 2.0, 500.0)]
    held = held_ways(airport, band, (), law)
    assert held.area > 20.0 and held_ways(more, band, (), law).equals(held)


def test_a_road_that_joins_what_is_carried_is_carried_with_it():
    """KPHX (33.43627, -112.000): 344.8 on the taxiway and 341.97 on the road four
    metres on.  A lot past the road goes with it; one that joins neither keeps its
    pins, and so does the road at the top of a tunnel's ramp."""
    from auto_patch_v2.planar.seam_carry import carries, joined_ways
    law = _law(True)

    def cell(n, role, ref, y0, y1):
        return Cell(n, role, ref, tuple(box(-20.0, y0, 20.0, y1).exterior.coords[:-1]), (),
                    None, None, "groundside", "fixture", {})
    cells = [cell(0, "apron", "pav1", 0, 50), cell(1, "service_road", "pav2", 50, 60),
             cell(2, "parking_lot", "lot3", 60, 90), cell(3, "parking_lot", "lot4", 95, 120),
             cell(4, "tunnel_ramp", "bore5", 130, 160), cell(5, "service_road", "pav6", 160, 170)]
    band = box(-4.0, -500.0, 4.0, 500.0)
    got = joined_ways([band], cells, carries(law, ()), law)
    assert np.allclose(got.bounds, (-4.0, 50.0, 4.0, 90.0), atol=0.11)
    assert joined_ways([], cells, carries(law, ()), law).is_empty


def test_a_sliver_is_never_merged_across_the_tile_line(on):
    frame = on[0].frame
    to_xy, to_ll = frame.transformers()
    x = graticule_xy(to_xy, to_ll, L, LAT0)[0]
    big = Polygon([(x, 0), (x + 30, 0), (x + 30, 20), (x, 20)])
    sliver = Polygon([(x - 0.4, 0), (x, 0), (x, 20), (x - 0.4, 20)])
    region = Region("apron", "a", big.union(sliver), 3, "D", "airside", "cell")
    faces = [(big, region), (sliver, region)]
    assert merge_slivers(faces, 16.0, 0.5)[1] == 1
    line = LineString([(x, -5), (x, 25)]).buffer(0.05)
    assert merge_slivers(faces, 16.0, 0.5, line) == (faces, 0)
    assert np.isclose(sum(p.area for p, _r in faces), 30.4 * 20)


def _patch(path, levels):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<osm>" + "".join(
        f"<node id='{i}' lat='{la}' lon='{lo}'><tag k='alt_abs' v='{z}' /></node>"
        for i, (la, lo, z) in enumerate(levels)) + "</osm>", encoding="utf-8", newline="")
    return str(path)


def test_a_tile_whose_neighbour_was_built_from_another_solve_is_named(tmp_path, monkeypatch):
    """The second tile reads the first's solve while the inputs are the same;
    a neighbour built earlier keeps its edge, and the log says where."""
    import O4_File_Names as FNAMES
    from auto_patch import engine_v2 as EV
    monkeypatch.setattr(FNAMES, "patch_dir",
                        lambda a, b: str(tmp_path / f"{a:+03d}{b:+04d}"))
    s = [33 + (891 + k) / 2048 for k in range(4)]
    mid = 0.5 * (s[0] + s[1])
    here = _patch(tmp_path / "here.osm", [(s[0], L, 340.0), (mid, L, 340.5), (s[1], L, 341.0),
                                          (s[1], L + 0.001, 300.0)])
    other = tmp_path / "+33-113" / "ZZZZ_auto.patch.osm"
    pieces = {EAST: None, WEST: None}

    def warned():
        return EV._line_warnings("ZZZZ", here, pieces, EAST, 2048)
    assert warned() == []                                   # no neighbour patch yet
    _patch(other, [(s[0], L, 340.0), (s[1], L, 341.0)])
    assert warned() == []                                   # one line, one node fewer
    _patch(other, [(s[0], L, 340.0), (s[1], L, 341.4)])
    (w,) = warned()
    assert "0.40 m" in w and f"{s[1]:.6f}, {L:.6f}" in w and "+33-113" in w
    _patch(other, [(s[3], L - 0.001, 340.0)])               # an older build's draped band
    (w,) = warned()
    assert "3 point(s)" in w
