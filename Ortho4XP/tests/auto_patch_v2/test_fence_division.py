"""RULINGS 2026-11-13s (#1338, #1854): A MAPPED CAR PARK IS NOT AIRSIDE BY
EDGE; A FENCE NEVER HAS AIRSIDE ON BOTH SIDES.

Owner 18:02Z: "Yes to car park mapping, and fence lines are another clear
indicator of a division, a fence cannot cross airside, so a fence can be
airside on one side and groundside on the other, or groundside on both,
but never airside on both sides of a fence."  Twins of
``classify/airside_edge`` (the §27 flip, both exemptions) and
``classify/fence_division`` (the fences, the band, the defect check)."""
from __future__ import annotations

import types

from auto_patch_v2.classify.airside_edge import airside_edge_flip, mapped_car_park
from auto_patch_v2.classify.fence_division import (
    airside_both_sides,
    born_airside_pages,
    fence_band,
    fence_lines,
)
from auto_patch_v2.classify.rules import load_rules
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import EdgeLine, OsmWay
from shapely.geometry import LineString, box

LAW = Law.for_airport("SYNT")
RULES = load_rules()


def _flip(lot_evid, fences=None):
    final = [["apron", "pav1", box(0, 0, 100, 100), None, {}, "apron"],
             ["parking_lot", "pav2", box(100, 0, 200, 100), None,
              dict({"kind": "lot"}, **lot_evid), "lot"]]
    n, _r = airside_edge_flip(final, [], LAW, RULES, fences=fences)
    return n, final[1][0]


def test_a_mapped_car_park_is_not_flipped_by_its_apron_edge():
    """(1): a LOT by OSM car-park cover keeps its verdict along 100 m of
    apron; a lot by any other rung (12c's own LEMD shape 81) still flips."""
    frac = RULES.lot.parking_cover_fraction
    park = {"source_class": "lot", "source_parking_cover": frac}
    assert mapped_car_park(park, RULES)
    assert _flip(park) == (0, "parking_lot")
    assert _flip({"source_class": "lot", "source_parking_cover": frac - 0.01}) == (1, "apron")
    assert _flip({"source_class": "lot", "source_parking_cover": 0.0}) == (1, "apron")


def test_the_source_record_publishes_its_parking_cover():
    import dataclasses as dc

    from auto_patch_v2.classify.sources import SourceRecord
    f = {x.name: 0 for x in dc.fields(SourceRecord)}
    f.update(id="s", description="", cls="lot", reason="", taxi_name="",
             taxi_designator="", parking_cover=0.8)
    ev = SourceRecord(**f).as_evidence()
    assert ev["source_parking_cover"] == 0.8 and ev["source_class"] == "lot"


def test_airside_never_propagates_across_a_fence():
    """(2): a lot whose only airside contact is an edge a fence runs along
    stays groundside; a fence within ``[edge_lines] host_reach_m`` runs
    along it, one beyond does not."""
    reach = RULES.edge_lines.host_reach_m
    on = [("f", LineString([(100.0 + reach - 1.0, -5), (100.0 + reach - 1.0, 105)]))]
    off = [("f", LineString([(100.0 + reach + 5.0, -5), (100.0 + reach + 5.0, 105)]))]
    assert _flip({}, fence_band(on, RULES)) == (0, "parking_lot")
    assert _flip({}, fence_band(off, RULES)) == (1, "apron")
    assert fence_band([], RULES) is None
    # a fence along only part of the edge leaves the rest a contact
    short = [("f", LineString([(100.0, -5), (100.0, 50)]))]
    assert _flip({}, fence_band(short, RULES)) == (1, "apron")


def _cell(role, g, ref="pav", **evid):
    return types.SimpleNamespace(role=role, ring=tuple(g.exterior.coords)[:-1], holes=(),
                                 ref=ref, evidence=evid)


def test_airside_on_both_sides_of_a_fence_is_a_defect():
    fence = [("f", LineString([(100.0, 0), (100.0, 100)]))]
    both = [_cell("apron", box(0, 0, 100, 100), "pav1"),
            _cell("apron", box(100, 0, 200, 100), "pav2")]
    got = airside_both_sides(both, fence, LAW, RULES)
    assert got["fence_airside_both"] == 1 and got["fence_airside_both_m"] >= 90.0
    assert got["fence_airside_both_sites"][0][0] == "f"
    one = [_cell("apron", box(0, 0, 100, 100)), _cell("parking_lot", box(100, 0, 200, 100))]
    got = airside_both_sides(one, fence, LAW, RULES)
    assert got["fence_airside_both"] == 0 and got["fence_lines"] == 1


def test_the_fences_are_the_packs_on_top_line_objects_only():
    """RULINGS 2026-11-13y (1): "Just use fences in the scenery pack, not
    OSM" — a mapped ``barrier=fence`` way is no fence here, and there is no
    fence feed."""
    def el(base, solid_top):
        return EdgeLine("dsf:line0", "x.fac", ((0.0, 0.0), (50.0, 0.0)), False,
                        base, 2.0, solid_top, 0.5, 0.1)
    ways = [OsmWay(k, "airports", ((0.0, 10.0), (50.0, 10.0)), False, {"barrier": b})
            for k, b in enumerate(("fence", "wall"))]
    ap = types.SimpleNamespace(edge_lines=(el(0.0, 0.2), el(-3.0, 2.0)), osm_ways=ways)
    ids = [i for i, _l in fence_lines(ap, RULES)]
    # the wire fence stands on its zero; the buried wall retains, it divides nothing
    assert ids == ["dsf:line0"]
    import O4_Vector_Map as VM
    from auto_patch_v2.airport import osm as _osm
    assert "fences" not in VM.TILE_FEEDS and "fences" not in _osm.FEEDS
    # a retaining wall with two levels at it does (KBIL): its upper face
    wall = types.SimpleNamespace(resource="w.obj", upper_face=LineString([(0, 7), (50, 7)]))
    ap3 = types.SimpleNamespace(edge_lines=(), osm_ways=(), retaining_walls=(wall,))
    assert fence_lines(ap3, RULES) == [("w.obj", wall.upper_face)]
    # spec 2068 A2 F1 (owner Q4 pending): a UNIT's own fence divides nothing
    # this round — the list is what it was without it
    unit = EdgeLine("unit:0:dsf:obj1#0", "f.obj", ((0.0, 5.0), (50.0, 5.0)), False,
                    0.0, 3.5, 0.0, 0.3, 0.0, unit=0, base_ys=(0.0, 0.0), panel_m=3.5)
    ap2 = types.SimpleNamespace(edge_lines=ap.edge_lines + (unit,), osm_ways=ways)
    assert [i for i, _l in fence_lines(ap2, RULES)] == ids


def test_a_wall_of_a_pack_that_ships_its_ground_divides_before_planar_reads_it():
    """``Airport.retaining_walls`` is filled in ``planar`` for such a pack; the walls its
    models draw divide in ``classify`` where the survey steps at them, and only there
    (KPHX states its heights: its walls divide nothing before ``planar`` reads them)."""
    import numpy as np
    from auto_patch_v2.airport.wall_class import WallComponent
    wall = WallComponent((box(39.75, 0.0, 40.25, 60.0),), 6.0, "w.obj", 0, top_y=6.0, seat_z=10.0)

    def lines(z_many, stated=False):
        return fence_lines(types.SimpleNamespace(
            edge_lines=(), osm_ways=(), dem=types.SimpleNamespace(z_many=z_many),
            authored_ground=types.SimpleNamespace(stood=(wall,), stated=stated)), RULES)

    def step(x, y):
        return np.where(np.asarray(x) < 40.0, 10.0, 16.0)
    (name, line), = lines(step)
    assert lines(step, stated=True) == []
    assert name == "w.obj" and line.length > 50.0 and abs(line.centroid.x - 40.0) < 1.0
    assert lines(lambda x, y: np.full(np.shape(x), 10.0)) == []


def test_a_low_wall_divides_where_the_survey_steps_and_the_grid_does_not():
    """The walls are read on the airport's own survey (``airport/dem.on_survey``), the
    reading ``planar/author_pads`` takes of the same walls: on the working grid, some
    10 m, a step of 0.6-1.0 m at a wall is under ``retaining_wall_level_m``."""
    import numpy as np
    from auto_patch_v2.airport.wall_class import WallComponent
    N = types.SimpleNamespace

    def lines(step, survey):
        wall = WallComponent((box(39.75, 0.0, 40.25, 60.0),), step, "w.obj", 0, top_y=step,
                             seat_z=10.0)
        fine = N(z_many=lambda x, y: np.where(np.asarray(x) < 40.0, 10.0, 10.0 + step))
        grid = N(z_many=lambda x, y: 10.0 + step * np.clip((np.asarray(x) - 32.0) / 16.0, 0, 1),
                 survey=lambda _posting: fine if survey else None)
        return fence_lines(N(edge_lines=(), osm_ways=(), dem=grid,
                             authored_ground=N(stood=(wall,), stated=False)), RULES)
    for step in (0.6, 0.8, 1.0):
        assert [i for i, _l in lines(step, True)] == ["w.obj"], step
        assert lines(step, False) == [], step


def test_a_barrier_inside_one_apron_page_is_no_division():
    """13y (1): "aprons may have concrete or other types of barriers ...
    areas of construction fenced off".  Airside on both sides inside ONE
    page the pack drew airside is not counted; across two pages, or where
    one side was made airside by §27, it is."""
    fence = [("f", LineString([(100.0, 0), (100.0, 100)]))]
    one = [_cell("apron", box(0, 0, 100, 100), "pav1"),
           _cell("apron", box(100, 0, 200, 100), "pav1#1")]
    got = airside_both_sides(one, fence, LAW, RULES)
    assert got["fence_airside_both"] == 0 and got["fence_inside_airside_page"] == 1
    flipped = [one[0], _cell("apron", box(100, 0, 200, 100), "pav1#1", airside_edge_flip=1.0)]
    assert airside_both_sides(flipped, fence, LAW, RULES)["fence_airside_both"] == 1


def test_a_page_born_airside_is_never_cut_by_its_barriers():
    """13y (1): a page with an airside face is not split at a fence inside
    it, even where a face of it is a §27 candidate."""
    from auto_patch_v2.classify.airside_edge import EDGE_CANDIDATES
    from auto_patch_v2.classify.fence_division import split_at_fences
    fence = [("f", LineString([(150.0, -5), (150.0, 105)]))]
    final = [["apron", "pav1", box(0, 0, 100, 100), None, {}, "apron"],
             ["groundside_pavement", "pav1#1", box(100, 0, 200, 100), None, {}, "gap"]]
    pages = born_airside_pages(final, LAW)
    assert pages == {"pav1"}
    assert split_at_fences(final, fence, EDGE_CANDIDATES, RULES, pages) == {}
    assert len(final) == 2
    assert sorted(split_at_fences(final, fence, EDGE_CANDIDATES, RULES)) == [1]


def test_a_lot_a_fence_crosses_flips_only_on_the_apron_side():
    """KCRW ``dsf:pol45``: one lot page with fences THROUGH it flipped
    whole.  The face is cut along the fence; the piece against the apron
    flips, the piece beyond the fence stays a lot; a fence across a lot
    nothing flips leaves it whole."""
    from auto_patch_v2.classify.airside_edge import EDGE_CANDIDATES
    from auto_patch_v2.classify.fence_division import rejoin_unsplit, split_at_fences
    fence = [("f", LineString([(150.0, -5), (150.0, 105)]))]
    final = [["apron", "pav1", box(0, 0, 100, 100), None, {}, "apron"],
             ["parking_lot", "pav2", box(100, 0, 200, 100), None, {"kind": "lot"}, "lot"],
             ["parking_lot", "pav3", box(500, 0, 600, 100), None, {"kind": "lot"}, "lot"]]
    fence.append(("g", LineString([(550.0, -5), (550.0, 105)])))
    cut = split_at_fences(final, fence, EDGE_CANDIDATES, RULES)
    assert sorted(cut) == [1, 2] and len(final) == 5
    airside_edge_flip(final, [], LAW, RULES, fences=fence_band(fence, RULES))
    assert rejoin_unsplit(final, cut) == 1
    roles = sorted((f[1].split("#")[0], f[0], round(f[2].centroid.x), round(f[2].area))
                   for f in final)
    assert roles == [("pav1", "apron", 50, 10000), ("pav2", "apron", 125, 5000),
                     ("pav2", "parking_lot", 175, 5000), ("pav3", "parking_lot", 550, 10000)]
    cells = [_cell(f[0], f[2]) for f in final]
    assert airside_both_sides(cells, fence, LAW, RULES)["fence_airside_both"] == 0


def test_a_fence_crossing_an_edge_runs_along_none_of_it():
    """A fence that meets the apron edge end-on (perpendicular) is no
    division of that edge: the lot still flips on it."""
    cross = [("f", LineString([(80.0, 50), (160.0, 50)]))]
    assert _flip({}, fence_band(cross, RULES)) == (1, "apron")


def test_every_cut_piece_is_one_polygon(monkeypatch):
    """KAPA ``dsf:pol1645`` (#2090): a fold that meets its host at a corner
    left a MultiPolygon face, and classify could not carry it."""
    from auto_patch_v2.classify import fence_division as FD
    from auto_patch_v2.classify.airside_edge import EDGE_CANDIDATES
    from shapely.geometry import MultiPolygon
    corner = MultiPolygon([box(0, 0, 50, 100), box(50, 100, 60, 110)])
    monkeypatch.setattr(FD, "_fold_small", lambda pieces, floor: [corner, box(50, 0, 100, 100)])
    fence = [("f", LineString([(50.0, -5), (50.0, 105)]))]
    final = [["parking_lot", "pav2", box(0, 0, 100, 100), None, {"kind": "lot"}, "lot"]]
    assert FD.split_at_fences(final, fence, EDGE_CANDIDATES, RULES)
    assert all(f[2].geom_type == "Polygon" for f in final) and len(final) == 3


def test_fold_keeps_only_area():
    """A sliver folded into its host along a collapsed edge unioned into a
    GeometryCollection (polygon + line) whose ``boundary`` is None, and the
    next fold's ``max`` raised ``'NoneType' object has no attribute
    'intersection'`` (the airport built no patch).  The pieces as measured,
    on the face's 0.01 m snap grid (the grid is what collapses the edge)."""
    import shapely
    from auto_patch_v2.classify import fence_division as FD
    from shapely import wkt
    pieces = [shapely.set_precision(wkt.loads(w), 0.01, mode="pointwise") for w in (
        "POLYGON ((-145.15 -609.05, -146.68 -612.17, -148.96 -610.96, -148.55 -610.14,"
        " -147.28 -607.77, -145.15 -609.05))",
        "POLYGON ((-148.96 -610.96, -148.97 -610.96, -152.79 -618.04, -149.1 -611.17,"
        " -148.55 -610.14, -148.96 -610.96))",
        "POLYGON ((-152.79 -618.04, -162.27 -612.96, -156.12 -601.65, -146.68 -606.36,"
        " -147.31 -607.62, -148.55 -610.14, -149.1 -611.17, -152.79 -618.04),"
        " (-153.38 -616.19, -148.66 -607.36, -155.76 -603.66, -160.43 -612.38,"
        " -153.38 -616.19))",
        "POLYGON ((-162.27 -612.96, -152.79 -618.04, -162.28 -612.96, -162.27 -612.96))",
        "POLYGON ((-162.27 -612.96, -162.28 -612.96, -156.12 -601.65, -162.27 -612.96))",
        "POLYGON ((-146.68 -606.36, -147.35 -607.73, -147.28 -607.77, -148.55 -610.14,"
        " -147.31 -607.62, -146.68 -606.36))")]
    out = FD._fold_small(pieces, 0.25)
    assert len(out) == 2
    assert all(g.geom_type in ("Polygon", "MultiPolygon") and g.boundary is not None for g in out)
    assert abs(sum(g.area for g in out) - sum(p.area for p in pieces)) < 0.01
