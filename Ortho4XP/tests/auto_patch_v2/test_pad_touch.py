"""Spec §63 twins (owner RULINGS 2026-10-09j: a groundside cell TOUCHING a
pad in the source geometry is welded to it; a GAPPED one is free).  Rule T
— the touch witness at the one site, ``classify/roles._cut_back_groundside``
— on a pad with four lots drawn round it: one OVERLAPPING it, one 0.3 m off
(a gap the identity grid cannot hold), one 0.8 m off and one 2 m off.
"""
from __future__ import annotations

import pytest

from auto_patch_v2.classify import load_rules
from auto_patch_v2.classify.pad_touch import (EVIDENCE_KEY, is_touching,
                                              touch_records)
from auto_patch_v2.classify.roles import Cell, _cut_back_groundside
from auto_patch_v2.law import Law
from auto_patch_v2.pipeline.publication import pad_touch


def _rect(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _lot(i, ref, ring):
    return Cell(i, "parking_lot", ref, ring, (), None, None, "groundside",
                "parking_lot", {})


def _cells():
    """The pad is 100..200 x 100..200; every coordinate is on the 0.5 m
    identity grid except the stand-offs under test."""
    return [Cell(0, "building", "padA", _rect(100.0, 100.0, 200.0, 200.0), (),
                 None, None, "airside", "pad", {}),
            _lot(1, "over", _rect(150.0, 190.0, 180.0, 260.0)),      # overlaps 10 m
            _lot(2, "hair", _rect(200.3, 110.0, 260.0, 150.0)),      # 0.3 m off
            _lot(3, "gap08", _rect(40.0, 110.0, 99.2, 150.0)),       # 0.8 m off
            _lot(4, "gap2", _rect(110.0, 40.0, 150.0, 98.0)),        # 2 m off
            _lot(5, "far", _rect(110.0, 0.0, 150.0, 30.0))]          # 70 m off


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


@pytest.fixture(scope="module")
def cut(law):
    cells, _n = _cut_back_groundside(_cells(), law, load_rules())
    return cells


def _witness(cells, ref):
    got = [c.evidence.get(EVIDENCE_KEY) for c in cells
           if c.ref.split("#")[0] == ref]
    assert got, ref
    return got[0]


def test_an_overlapping_cell_reads_touching(cut, law):
    w = _witness(cut, "over")
    assert w == {"padA": 0.0} and is_touching(law, w["padA"])


def test_a_gap_the_identity_grid_cannot_hold_reads_touching(cut, law):
    """0.3 m off the pad as drawn; on the 0.5 m identity grid the lot's
    edge lands on the pad's or one cell off it — either way no gap that
    can stand in the planar map (RULINGS 2026-09-04u)."""
    w = _witness(cut, "hair")
    assert set(w) == {"padA"} and is_touching(law, w["padA"])


def test_a_real_gap_reads_gapped_with_its_distance(cut, law):
    """0.8 m as drawn reads on the grid as 1.0 m (99.2 -> 99.0): gapped,
    and the gap is the published number."""
    w = _witness(cut, "gap08")
    assert not is_touching(law, w["padA"])
    assert w["padA"] == pytest.approx(0.8, abs=law.tables.emit.identity.min_distinct_spacing_m / 2 + 1e-9)
    assert _witness(cut, "gap2") == {"padA": 2.0}


def test_a_cell_beyond_the_frontage_radius_has_no_relation(cut):
    assert _witness(cut, "far") is None


def test_the_sidecar_names_every_neighbour_of_a_pad_by_class(cut, law):
    recs = pad_touch(cut, law)
    assert recs == touch_records(cut, law)
    (rec,) = recs
    assert rec["pad"] == "padA"
    assert {e["cell"].split("#")[0] for e in rec["touching"]} == {
        "parking_lot:over", "parking_lot:hair"}
    assert [g["cell"].split("#")[0] for g in rec["gapped"]] == [
        "parking_lot:gap08", "parking_lot:gap2"]
    assert [g["gap_m"] for g in rec["gapped"]][1] == 2.0


# ── Rule W (spec §63 (4)): touching welds at the rim, a hillside pair is
#    held, a gapped cell is left as drawn ────────────────────────────────

from shapely.geometry import Polygon                                  # noqa: E402

from auto_patch_v2.classify.pad_touch import HELD_KEY, WELD_KEY, weld_partners  # noqa: E402
from auto_patch_v2.classify.roles import Classification               # noqa: E402
from auto_patch_v2.model.airport import Airport, Runway, RunwayEnd, SceneryPack  # noqa: E402
from auto_patch_v2.model.frame import Frame                           # noqa: E402
from auto_patch_v2.planar.build import build                          # noqa: E402


class _Dem:
    """Flat at 700 m, with the ground NORTH of the pad (y > 200, the
    ``over`` lot's side) ``north`` metres up — the hillside of §28 (6)."""

    provenance = {"synthetic": "pad_touch"}

    def __init__(self, north: float = 0.0):
        self.north = north

    def z(self, x: float, y: float) -> float:
        return 700.0 + (self.north if y > 200.0 else 0.0)

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def _airport(law, dem):
    frame = Frame("ZZZZ", origin=(60.5, -135.5), identity_dp=11)
    ends = (RunwayEnd("09", (-800.0, -400.0), (60.5, -135.5), 0.0, 0.0, 700.0, "fixture"),
            RunwayEnd("27", (800.0, -400.0), (60.5, -135.5), 0.0, 0.0, 700.0, "fixture"))
    rw = Runway("09/27", 45.0, 1, ends, 3, "D")
    pack = SceneryPack("fixture", "apt.dat", "0", (), ())
    return Airport("ZZZZ", "Synthetic", frame, 700.0, (rw,), (), (), {}, (),
                   (), (), (), (), (), (), pack, dem, law.ruleset_key)


def _all_cells():
    return [Cell(9, "runway", "09/27", _rect(-800.0, -422.5, 800.0, -377.5), (),
                 3, "D", "airside", "runway", {})] + _cells()


def _poly(c):
    return Polygon(c.ring, c.holes)


def _parts(cells, ref):
    return [c for c in cells if c.ref.split("#")[0] == ref]


def test_a_touching_cell_is_clipped_at_the_footprint_and_named_a_weld_partner(law):
    cells, n_knife = _cut_back_groundside(_all_cells(), law, load_rules(),
                                          _airport(law, _Dem()))
    pad = _poly(next(c for c in cells if c.ref == "padA"))
    (over,) = _parts(cells, "over")
    assert n_knife == 0 and over.evidence[WELD_KEY] == 1.0
    assert _poly(over).distance(pad) == 0.0
    assert _poly(over).intersection(pad).area == pytest.approx(0.0, abs=1e-9)
    assert min(y for _x, y in over.ring) == pytest.approx(200.0)       # the rim, no stand-off
    assert weld_partners(over, law) == ["padA"]
    assert weld_partners(_parts(cells, "hair")[0], law) == ["padA"]


def test_a_gapped_cell_is_left_as_drawn(law):
    """09j: any gap and the pavement is free — no knife, no weld, no
    partner; its ring is the source ring."""
    src = {c.ref: c for c in _cells()}
    cells, _n = _cut_back_groundside(_all_cells(), law, load_rules(),
                                     _airport(law, _Dem()))
    for ref in ("gap08", "gap2", "far"):
        (c,) = _parts(cells, ref)
        assert c.ring == src[ref].ring and weld_partners(c, law) == []
        assert WELD_KEY not in c.evidence and "mixed_pad_cutback" not in c.evidence


def test_a_touching_pair_across_a_hillside_keeps_the_knife(law):
    """§28 (6) / RULINGS 2026-10-09f, the one exception: the ground under
    the overlapping lot stands 4 m above the pad's — a hillside terrace.
    It is HELD: cut back by the set-back as before, never a weld partner;
    the 0.3 m lot on level ground beside the same pad still welds."""
    cells, n_knife = _cut_back_groundside(_all_cells(), law, load_rules(),
                                          _airport(law, _Dem(north=4.0)))
    pad = _poly(next(c for c in cells if c.ref == "padA"))
    (over,) = _parts(cells, "over")
    back = law.tables.structures.building_pad.groundside_cutback_m
    assert n_knife == 1 and over.evidence[HELD_KEY] == ("padA",)
    assert over.evidence["mixed_pad_cutback"] == 1.0 and WELD_KEY not in over.evidence
    assert _poly(over).distance(pad) >= back - 1e-6
    assert weld_partners(over, law) == []
    assert weld_partners(_parts(cells, "hair")[0], law) == ["padA"]
    (rec,) = touch_records(cells, law)
    assert [e["cell"].split("#")[0] for e in rec["held"]] == ["parking_lot:over"]
    assert [e["cell"].split("#")[0] for e in rec["touching"]] == ["parking_lot:hair"]


def test_without_a_dem_no_pair_is_measured_a_hillside(law):
    """A pair is welded unless it is MEASURED to be a terrace."""
    cells, n_knife = _cut_back_groundside(_all_cells(), law, load_rules())
    assert n_knife == 0 and weld_partners(_parts(cells, "over")[0], law) == ["padA"]


def _shared(pm, a_ref, b_ref):
    def vs(ref):
        out = set()
        for f in pm.faces.values():
            if f.ref.split("#")[0] == ref:
                out |= set(pm.ring_vertices(f.ring))
        return out
    return vs(a_ref) & vs(b_ref)


def test_the_planar_map_shares_the_rim_with_a_welded_cell_and_no_other(law):
    """The pad and each welded lot share EVERY vertex of their run — one
    chain, no sliver and no T-vertex — the overlapping lot by the clip,
    the 0.3 m lot by ``planar/weld``'s project + insert halves with the
    pad frozen; the gapped lots share nothing."""
    airport = _airport(law, _Dem())
    cells, _n = _cut_back_groundside(_all_cells(), law, load_rules(), airport)
    pm, stats = build(airport, Classification(tuple(cells), (), {}, ()), law)
    assert stats.t_vertices == 0
    over = _shared(pm, "padA", "over")
    xs = sorted(pm.vertices[v].xy[0] for v in over)
    assert xs[0] == pytest.approx(150.0) and xs[-1] == pytest.approx(180.0)
    assert all(pm.vertices[v].xy[1] == pytest.approx(200.0) for v in over)
    hair = _shared(pm, "padA", "hair")
    ys = sorted(pm.vertices[v].xy[1] for v in hair)
    assert ys[0] == pytest.approx(110.0) and ys[-1] == pytest.approx(150.0)
    assert all(pm.vertices[v].xy[0] == pytest.approx(200.0) for v in hair)
    # every pad rim vertex on a shared run is a vertex of the lot too
    pad_vs = _shared(pm, "padA", "padA")
    assert {v for v in pad_vs if pm.vertices[v].xy[1] == pytest.approx(200.0)
            and 150.0 - 1e-6 <= pm.vertices[v].xy[0] <= 180.0 + 1e-6} == over
    assert not _shared(pm, "padA", "gap08") and not _shared(pm, "padA", "gap2")
    # the pad kept its footprint: the weld never moved the senior
    pad_f = next(f for f in pm.faces.values() if f.ref == "padA")
    ring = [pm.vertices[v].xy for v in pm.ring_vertices(pad_f.ring)]
    assert Polygon(ring).area == pytest.approx(100.0 * 100.0)


# ── a road along a pad ────────────────────────────────────────────────

def _road_cells():
    """The pad with a service road drawn ALONG its south edge (touching:
    y 92..100 against the pad's y = 100) and running 100 m beyond it."""
    return [Cell(9, "runway", "09/27", _rect(-800.0, -422.5, 800.0, -377.5), (),
                 3, "D", "airside", "runway", {}),
            Cell(0, "building", "padA", _rect(100.0, 100.0, 200.0, 200.0), (),
                 None, None, "airside", "pad", {}),
            Cell(1, "service_road", "roadA", _rect(0.0, 92.0, 300.0, 100.0), (),
                 None, None, "groundside", "service_road", {})]


def test_a_road_along_a_pad_is_level_along_it_and_inside_its_cap_beyond(law):
    """Spec §63 (4) (ii), owner RULINGS 2026-10-09j / 09d (1), on ground
    climbing 4 % along the road: the pad keeps its own seat (its DEM mean
    — the road does not lead it), the road stands at the pad's level along
    the whole shared run, and it leaves the rim at each end inside its own
    longitudinal cap."""
    import numpy as np

    from auto_patch_v2.constraints import generate
    from auto_patch_v2.law.tables import role_cap
    from auto_patch_v2.solve import Status, solve_design

    class _Slope(_Dem):
        def z(self, x: float, y: float) -> float:
            return 700.0 + 0.04 * x
    airport = _airport(law, _Slope())
    cells, _n = _cut_back_groundside(_road_cells(), law, load_rules(), airport)
    pm, _st = build(airport, Classification(tuple(cells), (), {}, ()), law)
    cs, _c, _w = generate(pm, law, airport)
    sol, _rep = solve_design(pm, cs, law)
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE), sol.status
    z = np.asarray(sol.z, float)
    rim = sorted(_shared(pm, "padA", "roadA"), key=lambda v: pm.vertices[v].xy)
    pad = sorted(_shared(pm, "padA", "padA"))
    dem_mean = float(np.mean([pm.vertices[v].dem_z for v in pad]))
    assert float(np.mean(z[pad])) == pytest.approx(dem_mean, abs=0.05)     # its own seat
    assert float(z[rim].max() - z[rim].min()) <= 0.01 * 100.0 + 1e-6       # the pad's plane
    assert float(abs(z[rim] - dem_mean).max()) <= 0.5                      # level along the pad
    cap = float(role_cap(law, "service_road").longitudinal)
    road_f = next(f for f in pm.faces.values() if f.ref == "roadA")
    ring = list(pm.ring_vertices(road_f.ring))
    left = 0
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a in rim) == (b in rim):
            continue                                   # along the rim, or off it
        (ax, ay), (bx, by) = pm.vertices[a].xy, pm.vertices[b].xy
        if ay != by:
            continue                                   # the cross-section, not the run
        left += 1
        assert abs(z[a] - z[b]) / abs(ax - bx) <= cap + 1e-3
    assert left == 2                                   # one edge leaving each end of the run


# ── Rule B′ (spec §63 (6)): no road law names a level on the rim ─────────

def test_no_ramp_row_or_join_pin_stands_on_a_vertex_shared_with_a_pad(law):
    """The road's §37 (6) target and ceiling and its §37 (9) join pin are
    withdrawn on the vertices it shares with the pad — the pad's plane
    names that level — and every other road vertex keeps its rows
    byte-identical: the ramp starts at the first vertex off the rim."""
    import dataclasses as dc

    from auto_patch_v2.constraints.pads import pad_welded_vertices
    from auto_patch_v2.constraints.road_ramp import (JOIN_RULING, RULING,
                                                     RULING_CEILING,
                                                     pad_weld_release,
                                                     road_join_rows,
                                                     road_ramp_rows)
    from auto_patch_v2.model.constraints import ConstraintSet
    airport = _airport(law, _Dem())
    cells, _n = _cut_back_groundside(_road_cells(), law, load_rules(), airport)
    pm, _st = build(airport, Classification(tuple(cells), (), {}, ()), law)
    rim = pad_welded_vertices(pm, law)
    road = {v for f in pm.faces.values() if f.ref == "roadA"
            for v in pm.ring_vertices(f.ring)}
    assert rim and rim == _shared(pm, "padA", "roadA")
    xs = sorted(pm.vertices[v].xy[0] for v in rim)
    assert xs[0] == pytest.approx(100.0) and xs[-1] == pytest.approx(200.0)
    off = sorted(road - rim)
    pm = dc.replace(pm, road_ramp_z={v: 700.0 for v in road},
                    road_coverage_join={min(rim): 701.0, off[0]: 702.0})
    rows = road_ramp_rows(pm, law, airport) + road_join_rows(pm, law, airport)
    cs = ConstraintSet.from_rows(rows)
    out, rep = pad_weld_release(pm, law, cs)
    assert rep["rim_vertices"] == len(rim)
    assert rep["targets"] == rep["ceilings"] == len(rim)
    assert [j["v"] for j in rep["joins"]] == [min(rim)] and rep["joins"][0]["stage"] == "2f"

    def tagged(rs, ruling):
        return {int(r.source.inputs[0][7:]) for r in rs if r.source.ruling == ruling}
    assert tagged(out.linears, RULING) == set(off)
    assert tagged(out.bands, RULING_CEILING) == set(off)
    assert tagged(out.pins, JOIN_RULING) == {off[0]}
    keep = lambda rs: [r for r in rs if int(r.source.inputs[0][7:]) not in rim]   # noqa: E731
    assert list(out.linears) == keep(cs.linears) and list(out.bands) == keep(cs.bands)
    # RULINGS 2026-12-20b: where the author's ground fixes the height (an
    # ``object_floor`` pin) the ceiling leaves too; the target stays
    from auto_patch_v2.constraints.object_floor import GEN as FLOOR_GEN
    from auto_patch_v2.model.constraints import Pin, Source
    held = off[1]
    cs_a = ConstraintSet.from_rows([*rows, Pin(held, 699.0, Source(FLOOR_GEN, "author", ()))])
    out_a, rep_a = pad_weld_release(pm, law, cs_a)
    assert rep_a["author_ceilings"] == 1 and rep_a["ceilings"] == len(rim)
    assert tagged(out_a.bands, RULING_CEILING) == set(off) - {held}
    assert tagged(out_a.linears, RULING) == set(off)
    # a map with no rim weld is returned untouched
    cells2 = [c for c in _road_cells() if c.ref != "padA"]
    pm2, _ = build(airport, Classification(tuple(cells2), (), {}, ()), law)
    cs2 = ConstraintSet.from_rows(road_ramp_rows(
        dc.replace(pm2, road_ramp_z={0: 700.0}), law, airport))
    assert pad_weld_release(pm2, law, cs2)[0] is cs2


# ── Rule P (spec §63 (7)): the records carry the FACES ───────────────────

def test_the_published_records_name_the_faces_within_the_pads_radius(law):
    """Every entry of the sidecar record carries the ids of the cell's own
    faces standing within the frontage radius of that pad — welded, held
    and gapped alike — and a face of the same airport beyond it is in no
    record."""
    airport = _airport(law, _Dem(north=4.0))
    cells, _n = _cut_back_groundside(_all_cells(), law, load_rules(), airport)
    pm, _st = build(airport, Classification(tuple(cells), (), {}, ()), law)
    (rec,) = pad_touch(cells, law, pm)

    def faces(ref):
        return sorted(f.id for f in pm.faces.values() if f.ref.split("#")[0] == ref)
    assert [(e["cell"], e["faces"]) for e in rec["held"]] == [("parking_lot:over", faces("over"))]
    assert [(e["cell"], e["faces"]) for e in rec["touching"]] == [("parking_lot:hair", faces("hair"))]
    assert [(e["cell"], e["faces"], e["gap_m"]) for e in rec["gapped"]] == [
        ("parking_lot:gap08", faces("gap08"), rec["gapped"][0]["gap_m"]),
        ("parking_lot:gap2", faces("gap2"), 2.0)]
    named = {fid for kind in ("touching", "held", "gapped") for e in rec[kind] for fid in e["faces"]}
    assert not named & set(faces("far")) and all(faces(r) for r in ("over", "hair", "gap08", "gap2"))


# ── the clip keeps the knife's apron-edge nodes (§63 M1) ──────────────

def _corner_cells():
    """An apron west of a pad and of a lot drawn on the pad's north edge
    (touching); the three share the corner (100, 200) and the lot shares
    the apron's east edge x = 100, y 200..300."""
    return [Cell(9, "runway", "09/27", _rect(-800.0, -422.5, 800.0, -377.5), (),
                 3, "D", "airside", "runway", {}),
            Cell(1, "apron", "apronW", _rect(0.0, 100.0, 100.0, 300.0), (),
                 None, None, "airside", "apron", {}),
            Cell(0, "building", "padA", _rect(100.0, 100.0, 200.0, 200.0), (),
                 None, None, "airside", "pad", {}),
            _lot(2, "lotN", _rect(100.0, 200.0, 200.0, 300.0))]


def _airside_xy(law, dem):
    airport = _airport(law, dem)
    cells, _n = _cut_back_groundside(_corner_cells(), law, load_rules(), airport)
    pm, _s = build(airport, Classification(tuple(cells), (), {}, ()), law)
    out = set()
    for f in pm.faces.values():
        if f.role in ("apron", "runway"):
            for ring in (f.ring, *f.holes):
                out |= {tuple(round(c, 3) for c in pm.vertices[v].xy)
                        for v in pm.ring_vertices(ring)}
    return cells, out


def test_the_clip_leaves_the_airside_vertex_set_the_knifes(law):
    """Spec §63 M1 (lane weld63, HECA: 9 airside nodes removed, 132 airside
    movers): the old set-back knife crossed the apron|lot edge 0.5 m + the
    snap margin off the pad and minted a node on the APRON's edge there.
    The weld clips at the footprint, which crosses that edge at the pad's
    corner; it keeps the knife's crossing on the shared edge, so the
    airside vertex set is the same welded (level ground) or held (the
    hillside keeps the knife)."""
    held_cells, held = _airside_xy(law, _Dem(north=4.0))
    weld_cells, weld = _airside_xy(law, _Dem())
    assert _parts(held_cells, "lotN")[0].evidence[HELD_KEY] == ("padA",)
    body, strip = _parts(weld_cells, "lotN")
    assert body.ring == _parts(held_cells, "lotN")[0].ring        # the knife's cell
    assert weld_partners(body, law) == [] and weld_partners(strip, law) == ["padA"]
    assert min(y for _x, y in strip.ring) == pytest.approx(200.0)  # still the rim
    assert weld == held


def test_a_welded_cell_off_the_airside_is_clipped_whole(law):
    """The seam is minted only where the welded cell also bounds airside:
    the overlapping lot of ``_cells`` (no apron beside it) is one part."""
    cells, _n = _cut_back_groundside(_all_cells(), law, load_rules(),
                                     _airport(law, _Dem()))
    assert len(_parts(cells, "over")) == 1


# ── the rim strip is not in the zone claim (§63 M1, lane weldverify) ──

def _zones(cells, law):
    from auto_patch_v2.planar.zones import zone_regions
    return [(z.ref, z.polygon.wkb_hex) for z in zone_regions(tuple(cells), law)]


def test_the_rim_strip_is_marked_and_leaves_every_zone_band_as_the_knife_had_it(law):
    """HECA (lane weldverify): 27 rim strips added to the zone claim's union
    re-noded it 1.6 km away — a 1.31 m2 hairline band (1,689 m x 0.8 mm)
    beside a runway, 163 new runway vertices.  The strip stands in the
    knife's own stand-off, which the knifed body's buffer already claims:
    the bands are byte-identical with and without it."""
    from auto_patch_v2.classify.pad_touch import STRIP_KEY, is_rim_strip
    cells, _n = _cut_back_groundside(_corner_cells(), law, load_rules(),
                                     _airport(law, _Dem()))
    body, strip = _parts(cells, "lotN")
    assert is_rim_strip(strip) and strip.evidence[STRIP_KEY] and not is_rim_strip(body)
    bands = _zones(cells, law)
    assert bands                                          # the runway HAS bands
    assert _zones([c for c in cells if c is not strip], law) == bands


def test_a_rim_strip_that_reaches_a_band_is_cut_out_of_that_band(law):
    """Planarity where the body's buffer does not cover the strip: a band
    that reaches the strip yields its ground to it."""
    from auto_patch_v2.classify.pad_touch import STRIP_KEY
    from auto_patch_v2.planar.zones import zone_regions
    runway = Cell(9, "runway", "09/27", _rect(-800.0, -422.5, 800.0, -377.5), (),
                  3, "D", "airside", "runway", {})
    ring = _rect(-50.0, -377.0, 50.0, -376.0)             # inside the runway's lip
    strip = Cell(1, "parking_lot", "lotS#1", ring, (), None, None, "groundside",
                 "parking_lot", {STRIP_KEY: 1.0})
    got = zone_regions((runway, strip), law)
    assert got and all(z.polygon.intersection(Polygon(ring)).area < 1e-6 for z in got)
    assert any(z.polygon.distance(Polygon(ring)) < 1e-6 for z in got)


# ── the rim strip is part of the weld: no step inside it (§63, 09j, 08c (4)) ──

def test_the_rim_strips_outer_vertices_stand_at_the_pads_level(law):
    """HECA ``building12`` | ``route3`` (lane weldverify): the knifed body's
    edge stood 0.3-0.78 m above the rim across the 0.95 m strip — a step
    (09j "welded to the pad"; 08c (4) / 09d (1) "no step").  The strip is
    part of the weld.  On the corner fixture with a ROAD on the pad's north
    edge: each knife-line vertex is tied to its rim vertex under the pad's
    own hard tilt ceiling, the road's ramp target, ceiling and join pin on
    it are withdrawn with the rim's (B′), an airside vertex is never tied,
    the airside vertex set is still the knife's, and the solve stands the
    knife line at the pad's level with nothing relaxed."""
    import dataclasses as dc

    import numpy as np

    from auto_patch_v2.constraints import generate, pads
    from auto_patch_v2.constraints.road_ramp import (JOIN_RULING, RULING, RULING_CEILING,
                                                     pad_weld_release, road_join_rows,
                                                     road_ramp_rows)
    from auto_patch_v2.model.constraints import ConstraintSet, Diff
    from auto_patch_v2.solve import Status, solve_design
    airport = _airport(law, _Dem())
    src = [c if c.ref != "lotN" else Cell(2, "service_road", "roadN", c.ring, (), None,
                                          None, "groundside", "service_road", {})
           for c in _corner_cells()]
    cells, _n = _cut_back_groundside(src, law, load_rules(), airport)
    pm, _st = build(airport, Classification(tuple(cells), (), {}, ()), law)
    assert len(_parts(cells, "roadN")) == 2               # the body and its strip
    pad = _shared(pm, "padA", "padA")
    ties = pads.rim_strip_ties(pm, law)
    assert ties and all(r in pad and v not in pad for v, (r, _d) in ties.items())
    air = {v for f in pm.faces.values() if f.role in ("apron", "runway")
           for v in pm.ring_vertices(f.ring)}
    assert not air & set(ties)                            # airside is king
    assert set(ties) <= pads.pad_welded_vertices(pm, law)
    # the tie is the pad's own hard tilt ceiling over the strip
    cap = float(law.tables.emit.within_shape.pad_slope_max)
    tied = {(r.a, r.b): r for r in pads.pad_slope_ceiling(pm, law, airport)
            if isinstance(r, Diff) and r.source.inputs[-1] == "rim_strip"}
    assert set(tied) == {(v, r) for v, (r, _d) in ties.items()}
    assert all(r.cap == cap and r.source.ruling.startswith(pads.CEILING_RULING)
               for r in tied.values())
    # B′ covers the knife line: no ramp target, ceiling or join pin on it
    v0 = min(ties)
    pm2 = dc.replace(pm, road_ramp_z={v: 701.0 for v in ties},
                     road_coverage_join={v0: 701.0})
    cs = ConstraintSet.from_rows(road_ramp_rows(pm2, law, airport)
                                 + road_join_rows(pm2, law, airport))
    out, rep = pad_weld_release(pm2, law, cs)
    assert rep["targets"] == rep["ceilings"] == len(ties) and len(rep["joins"]) == 1
    assert not [r for r in (*out.linears, *out.bands, *out.pins)
                if r.source.ruling in (RULING, RULING_CEILING, JOIN_RULING)]
    # the solve: the knife line at the pad's level, nothing relaxed
    cs, _c, _w = generate(pm, law, airport)
    sol, srep = solve_design(pm, cs, law)
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE), sol.status
    z = np.asarray(sol.z, float)
    assert max(abs(z[v] - z[r]) for v, (r, _d) in ties.items()) <= 0.05
    assert srep.hard_feasibility is None or not srep.hard_feasibility.relaxed
    _h, held = _airside_xy(law, _Dem(north=4.0))
    _w2, weld = _airside_xy(law, _Dem())
    assert weld == held                                   # the knife's node set


def test_a_pad_not_standing_in_the_map_has_no_sidecar_row(law, monkeypatch):
    """#1689 R3 (A6): the witness is read on the classification's cells; a
    pad no face of which stands in the map (a tall portal's host pad cut to
    nothing) leaves no ``pad_touch`` row."""
    import types

    import auto_patch_v2.constraints.pad_frontage_gs as _gs
    import auto_patch_v2.constraints.pads as _pads
    from auto_patch_v2.classify.pad_touch import EVIDENCE_KEY
    cells = [types.SimpleNamespace(role="parking_lot", ref="lot", evidence={
        EVIDENCE_KEY: {"padA": 0.0, "gone": 0.0}})]
    face = types.SimpleNamespace
    pm = types.SimpleNamespace(faces={1: face(id=1, ref="padA", role="building"),
                                      2: face(id=2, ref="lot", role="parking_lot")})
    monkeypatch.setattr(_pads, "_pad_polys", lambda planar, law: [])
    monkeypatch.setattr(_gs, "_groundside_geoms", lambda planar, law: [])
    assert [r["pad"] for r in pad_touch(cells, law, pm)] == ["padA"]
    assert [r["pad"] for r in pad_touch(cells, law)] == ["gone", "padA"]
