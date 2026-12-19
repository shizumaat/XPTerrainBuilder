"""OWNER RULINGS 2026-10-03b (#100, NLWF): THE ROAD TERRACE — a mapped-road
ribbon bordering airside pavement takes that pavement's level (a cut
terrace) and climbs at <= the road cap only on bare runs, from the level of
the last bordered pavement.  Derivation ``airport/road_ramp.road_terrace``
(geometry, pre-solve); profile + stage-2 rewrite
``constraints/road_ramp.terrace_profile`` / ``terrace_rewrite``."""
from __future__ import annotations

import dataclasses as _dc

import pytest

from auto_patch_v2.classify import classify
from auto_patch_v2.constraints.road_ramp import terrace_profile
from auto_patch_v2.law import Law
from auto_patch_v2.planar.build import build as planar_build

from test_roadmint100 import _SlopeDem, _way, _with

#: the road INSIDE the strip: 30 m off the centreline (the code-2 strip
#: ends 40 m from it, RULINGS 2026-10-15c (1) — the 40 m road of
#: ``test_roadmint100.SOUTH`` now stands on the strip's outer edge)
SOUTH = ((600.0, -30.0), (900.0, -30.0))

CAP = 0.08


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("SYNT")


def _route(n, step=10.0):
    """One route of ``n`` stations ``step`` apart, vertex id = index."""
    return {i: (0, i * step) for i in range(n)}


def _feet(levels_by_v):
    """``foot`` entries whose (a, b) are two airside columns carrying the
    level: column ``1000 + v`` (u = 0)."""
    foot = {v: (1000 + v, 1000 + v, 0.0, "apron") for v in levels_by_v}
    lv = {1000 + v: z for v, z in levels_by_v.items()}
    return foot, lv


def test_a_bordered_run_on_a_hillside_takes_the_flat_pavement_level():
    """Beside a FLAT apron (level 100) the DEM-read floor climbs 1 m per
    station: every bordered station targets 100 — no climb."""
    st = _route(6)
    foot, lv = _feet({v: 100.0 for v in st})
    floor = {v: 100.0 + v for v in st}
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP)
    assert out == {v: 100.0 for v in st}
    assert rep["bordered"] == 6 and rep["bare"] == 0
    assert rep["max_cut_m"] == pytest.approx(5.0)


def test_a_bordered_run_beside_a_sloping_taxiway_slopes_with_it():
    """Beside a taxiway falling 1.5 % the road falls with it (no
    over-flattening on a sloping airport)."""
    st = _route(6)
    foot, lv = _feet({v: 100.0 - 0.015 * 10.0 * v for v in st})
    out, _rep = terrace_profile({"foot": foot, "pad": {}, "station": st},
                                lv, {v: 120.0 for v in st}, CAP)
    for v in st:
        assert out[v] == pytest.approx(100.0 - 0.15 * v)


def test_a_bare_run_climbs_at_the_cap_from_the_last_bordered_level():
    """Stations 0-2 bordered at 100; 3-9 bare with the terrain at 110:
    the road climbs at the cap from 100 until it meets the terrain."""
    st = _route(10)
    foot, lv = _feet({0: 100.0, 1: 100.0, 2: 100.0})
    floor = {v: 110.0 for v in st}
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP)
    for v in range(3, 10):
        d = (v - 2) * 10.0
        assert out[v] == pytest.approx(min(110.0, 100.0 + CAP * d))
        assert out[v] - out[v - 1] <= CAP * 10.0 + 1e-9
    assert rep["bare"] == 7


def test_a_run_between_two_bordered_runs_is_straight_and_a_pad_frontage_is_held():
    """Stations 0 and 6 bordered (100 / 103), 1-5 between them over a hill:
    straight between the two levels, never up the hill.  Past station 6, two
    pad-bordered stations hold 103, then a bare run climbs from there."""
    st = _route(12)
    foot, lv = _feet({0: 100.0, 6: 103.0})
    floor = {v: 120.0 for v in st}
    pad = {7: "b1", 8: "b1"}
    out, rep = terrace_profile({"foot": foot, "pad": pad, "station": st}, lv, floor, CAP)
    for v in range(1, 6):
        assert out[v] == pytest.approx(100.0 + 0.5 * v)
    assert out[7] == out[8] == pytest.approx(103.0)
    assert out[9] == pytest.approx(103.0 + CAP * 10.0)
    assert rep["linked"] == 5 and rep["pad_held"] == 2


def _long_link(end_cut: float):
    """#1678 (found at KGCN, ``small_roads:-67#2``): a road bordered only at
    its two ends (levels 100 / 112, 1.27 km apart), each end terrace cut
    ``end_cut`` under its target, over ground rising to 118 between them,
    with one dip (station 64) under the straight line."""
    n = 128
    st = _route(n)
    foot, lv = _feet({0: 100.0, n - 1: 112.0})
    floor = {v: min(118.0, 100.0 + end_cut + 0.5 * v,
                    112.0 + end_cut + 0.5 * (n - 1 - v)) for v in st}
    floor[64] = 90.0
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                               design=DESIGN, lane=LANE)
    line = {v: 100.0 + 12.0 * v / (n - 1) for v in st}
    return n, floor, out, rep, line


@pytest.mark.parametrize("end_cut", [0.0, 2.0])  # both ends cut alike: the taper is flat
def test_a_long_run_between_two_pavements_is_cut_no_deeper_than_their_terraces(end_cut):
    """The link is not drawn straight through the hill (10 m under its own
    target at the crest): it climbs from each end at the built grade and
    stands no deeper under its target than the end terraces are cut; the
    dip keeps the straight line."""
    n, floor, out, rep, line = _long_link(end_cut)
    for v in range(1, n - 1):
        if v == 64:
            assert out[v] == pytest.approx(line[v])
            continue
        reach = min(100.0 + DESIGN * 10.0 * v, 112.0 + DESIGN * 10.0 * (n - 1 - v))
        assert out[v] == pytest.approx(max(line[v], min(floor[v] - end_cut, reach)))
    assert out[40] == pytest.approx(118.0 - end_cut)
    assert rep["linked"] == n - 2 and rep["link_lifted"] > 100


def test_a_long_run_between_two_pavements_follows_its_ground_down_into_a_dip():
    """#1964 (found at KBTV, ``dsf:pol227``): a road bordered only at its two
    ends (levels 100 / 101, 400 m apart) over ground falling to 93 between
    them.  It is not held straight over the dip on a fill: it leaves each
    end at the built grade, follows its own ground, and never stands over
    the line between the two levels."""
    n = 41
    st = _route(n)
    foot, lv = _feet({0: 100.0, n - 1: 101.0})
    floor = {v: 93.0 + 0.35 * abs(v - 20) for v in st}
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                               design=DESIGN, lane=LANE)
    for v in range(1, n - 1):
        line = 100.0 + v / (n - 1)
        ramp = max(100.0 - DESIGN * 10.0 * v, 101.0 - DESIGN * 10.0 * (n - 1 - v))
        assert out[v] == pytest.approx(min(line, max(floor[v], ramp)))
        assert abs(out[v] - out[v - 1]) <= DESIGN * 10.0 + 1e-9
    assert out[20] == pytest.approx(93.0)
    assert rep["link_dropped"] > 20 and rep["link_lifted"] == 0


def test_a_coverage_join_is_reached_at_the_cap():
    """A §37 (9) join pinned at 110 two stations past a bordered run at 100:
    the join is never governed, and the road leaves the terrace at the cap
    to meet it (no hard conflict of the ceiling against the pin)."""
    st = _route(6)
    foot, lv = _feet({v: 100.0 for v in range(5)})
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv,
                               {v: 100.0 for v in st}, CAP, anchors={5: 110.0})
    assert 5 not in out
    for v in range(5):
        assert out[v] == pytest.approx(max(100.0, 110.0 - CAP * 10.0 * (5 - v)))
    assert rep["anchored"] >= 1


def test_an_anchored_vertex_never_sinks_the_run_linked_beyond_it():
    """KATL's road beside 08L: vertex 0 meets another road at its own 103
    (an anchor) beside a taxiway lying at 100; the road runs on level ground
    at 103 to the pavement at its far end.  The run leaves the level the
    road stands at, never the taxiway's."""
    st = _route(41)
    foot, lv = _feet({0: 100.0, 40: 103.0})
    floor = {v: 103.0 for v in st}
    out, _rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                                anchors={0: 103.0}, design=DESIGN, lane=LANE)
    for v in range(1, 41):
        assert out[v] == pytest.approx(103.0)


def _solve(airport, law):
    from auto_patch_v2.airport.road_ramp import with_road_ramp
    from auto_patch_v2.classify.rules import load_rules
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints.no_step import hold_pass
    from auto_patch_v2.constraints.road_ramp import reach_seed_rewrite
    from auto_patch_v2.pipeline.stage_one_map import stage_one_problem
    from auto_patch_v2.solve import solve_design

    # issue #303: the [service] thresholds are the CALLER's to hand over
    # (``airport`` may not read ``classify``) — the same record
    # ``pipeline/build`` passes, so this arm stays the build's own frame.
    svc = load_rules().service

    def derive(cl0):
        pm0, _ = planar_build(airport, cl0, law)
        pm0 = with_road_ramp(pm0, law, airport, service=svc)
        cs0, _c, _w = generate(pm0, law, airport)
        return pm0, cs0, None, hold_pass(pm0, law)
    cl = classify(airport, law)
    pm, _ = planar_build(airport, cl, law)
    pm = with_road_ramp(pm, law, airport, service=svc)
    cs, _c, _w = generate(pm, law, airport)
    s1 = stage_one_problem(cl, derive)
    if s1 is not None:
        s1.bind(pm)
    sol, rep = solve_design(pm, cs, law, hold=hold_pass(pm, law), stage1=s1,
                            stage2_rewrite=lambda lv: reach_seed_rewrite(pm, law, cs, lv))
    return pm, sol, rep


def test_a_ribbon_in_the_runway_strip_shares_no_node_and_takes_no_runway_level(law):
    """THE NLWF CLASS under owner 2026-11-17T16:38Z (#2122: "the road is
    only anchored to the apron where it touches, any gap allows it to be at
    a different level"; 17d (1): never laterally): a tertiary road 30 m
    south of the runway (inside its strip) on a hillside rising 0.5 m per
    metre south of y = -20.  The road shares no node with the runway, so
    ``road_terrace`` gives it NO foot (nor a runway mark) — only the band's
    CEILING (#951: at or below the safety area's grade) still cuts it into
    the hill — and every AIRSIDE value equals the ribbon-free airport's."""
    from auto_patch_v2.model.planar import is_osm_ribbon_ref
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    a1 = _dc.replace(_with(_way(-3, SOUTH, highway="tertiary")), dem=_SlopeDem())
    a0 = _dc.replace(_with(), dem=_SlopeDem())
    pm1, sol1, _rep1 = _solve(a1, law)
    pm0, sol0, _r0 = _solve(a0, law)
    terr = pm1.road_terrace
    rib = {v for f in pm1.faces.values() if is_osm_ribbon_ref(f.ref)
           for v in pm1.ring_vertices(f.ring)}
    assert set(terr["station"]) & rib
    assert not terr["foot"] and not terr["runway"]
    # the band's ceiling still holds the road under its hill
    assert max(pm1.vertices[v].dem_z - sol1.z[v] for v in rib) > 2.0
    # airside identical with and without the ribbon
    z0 = {pm0.vertices[v].xy: sol0.z[v] for v in airside_stage_vertices(pm0, law)}
    at1 = {pm1.vertices[v].xy: v for v in range(len(pm1.vertices))}
    assert z0 and all(abs(sol1.z[at1[xy]] - zz) <= 1e-9 for xy, zz in z0.items())


def test_a_fence_along_a_road_across_a_gap_is_no_terrace_witness(law, tmp_path):
    """10-03b's SECOND WITNESS (report only) reads BORDERED runs; a road
    beside a runway across a gap is bordered nowhere (owner
    2026-11-17T16:38Z, #2122: a road takes a pavement's level only at the
    nodes it shares with it), so a fence along it records nothing."""
    from auto_patch_v2.classify import load_rules
    from auto_patch_v2.emit.osm_adapter import SIDECAR_KEYS
    from auto_patch_v2.pipeline.terrace_witness import terrace_witness
    a1 = _dc.replace(_with(_way(-3, SOUTH, highway="tertiary")), dem=_SlopeDem())
    pm1, sol1, _rep = _solve(a1, law)
    to_ll = a1.frame.transformers()[1]

    def poly(path_idx, pts):
        out = [f"BEGIN_POLYGON {path_idx} 2 2", "BEGIN_WINDING"]
        for x, y in pts:
            lat, lon = to_ll(x, y)
            out.append(f"POLYGON_POINT {lon:.9f} {lat:.9f}")
        return out + ["END_WINDING", "END_POLYGON"]
    lines = ["POLYGON_DEF objects/vele_fence.fac", "POLYGON_DEF objects/other_fence.fac"]
    lines += poly(0, [(620.0, -37.0), (750.0, -37.0), (880.0, -37.0)])
    lines += poly(1, [(620.0, -110.0), (750.0, -110.0), (880.0, -110.0)])
    dump = tmp_path / "x.dsf.txt"
    dump.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    wit = terrace_witness(pm1, a1, sol1.z, load_rules(), str(dump))
    assert wit == []
    assert "road_terrace_witness" in SIDECAR_KEYS


# ── THE BARE EXIT IS BUILT AT ITS DESIGN GRADE (RULINGS 2026-10-09c (2b)) ──

DESIGN, LANE = 0.05, 7.0


def _bare_exit(n: int, rise: float):
    """Stations 0-2 bordered at 100, the rest bare with the road's own
    target ``rise`` above; the profile at the design grade."""
    st = _route(n)
    foot, lv = _feet({0: 100.0, 1: 100.0, 2: 100.0})
    floor = {v: 100.0 + rise for v in st}
    return terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                           design=DESIGN, lane=LANE)


def test_a_bare_run_with_ample_run_leaves_at_the_design_grade():
    """400 m of bare road for a 10 m rise: 5 %, meeting its target after
    200 m — not the cap's 100 m (the cap is a ceiling, 08c (1))."""
    out, rep = _bare_exit(43, 10.0)
    for v in range(3, 43):
        assert out[v] == pytest.approx(min(110.0, 100.0 + DESIGN * (v - 2) * 10.0))
    assert rep["bare_steepened"] == 0 and rep["max_bare_grade"] == DESIGN


def test_a_bare_run_that_fits_only_at_7_3_percent_leaves_at_7_3_percent():
    """100 m of bare road for a 7.3 m rise: the least grade that brings the
    road onto its own target by the end of its run."""
    out, rep = _bare_exit(13, 7.3)
    for v in range(3, 13):
        assert out[v] == pytest.approx(100.0 + 0.073 * (v - 2) * 10.0)
    assert out[12] == pytest.approx(107.3)
    assert rep["bare_steepened"] == 1 and rep["max_bare_grade"] == pytest.approx(0.073)


def test_a_bare_run_that_needs_more_than_the_cap_leaves_at_the_cap():
    """70 m for 10 m is over the cap: built at the cap, as it was."""
    out, rep = _bare_exit(10, 10.0)
    old, _r = terrace_profile({"foot": _feet({0: 100.0, 1: 100.0, 2: 100.0})[0], "pad": {},
                               "station": _route(10)},
                              _feet({0: 100.0, 1: 100.0, 2: 100.0})[1],
                              {v: 110.0 for v in _route(10)}, CAP)
    assert out == pytest.approx(old) and rep["max_bare_grade"] == CAP


def test_the_bare_exit_reaches_a_coverage_join_at_the_design_grade_where_the_run_fits():
    """Stations 0-2 bordered at 100, a coverage join pinned at 110 at
    station 42 (400 m on): the bare exit's run ends at the pin — 10 m
    over 400 m fits 5 % — so the road leaves the terrace at 5 % and is
    on its own target (the 110 m ground) from there to the join."""
    st = _route(43)
    foot, lv = _feet({0: 100.0, 1: 100.0, 2: 100.0})
    floor = {v: 110.0 for v in st}
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                               {42: 110.0}, design=DESIGN, lane=LANE)
    for v in range(3, 42):
        assert out[v] == pytest.approx(min(110.0, 100.0 + DESIGN * (v - 2) * 10.0))
    assert out[2] == pytest.approx(100.0)             # the bordered level stands


def test_a_join_too_near_for_the_design_grade_is_reached_at_the_least_grade():
    """The join 100 m from the last bordered station, 7.3 m above it."""
    st = _route(13)
    foot, lv = _feet({0: 100.0, 1: 100.0, 2: 100.0})
    floor = {v: 120.0 for v in st}
    out, _rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                                {12: 107.3}, design=DESIGN, lane=LANE)
    for v in range(3, 12):
        assert out[v] == pytest.approx(100.0 + 0.073 * (v - 2) * 10.0)
    assert out[2] == pytest.approx(100.0)


def test_the_coverage_join_clip_is_the_cap_s_envelope_never_a_design_grade_cut():
    """F3 (spec §37 (6a) (v), RULINGS 2026-10-09d (2)).  A join pinned at
    100 at station 0; the road bordered at 105 two hundred metres on (2.5 %
    from the join); beyond it the road's own ground climbs at 7 % — inside
    its cap.  The two-sided join clip is a pin's FEASIBILITY envelope at
    the cap: it does not touch a road standing inside it.  Read at the
    design grade it cut the road's far end from 119 to 115 m (the kerb
    that came down at KCLT ``dsf:pol48``, ``road_cross_section`` +33)."""
    st = _route(43)
    foot, lv = _feet({20: 105.0, 21: 105.0, 22: 105.0})
    floor = {v: 105.0 + 0.07 * max(0, v - 22) * 10.0 for v in st}
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                               {0: 100.0}, design=DESIGN, lane=LANE)
    for v in range(23, 43):
        assert out[v] == pytest.approx(floor[v]), v
    assert out[42] == pytest.approx(119.0) and "max_join_grade" not in rep
    # ... and it still holds a road the cap cannot bring to its pin
    out, _rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                                {0: 80.0}, design=DESIGN, lane=LANE)
    assert out[1] == pytest.approx(80.0 + CAP * 10.0)


class _DipDem(_SlopeDem):
    """The same strip falling instead: −0.5 m per metre south of y = −20
    (the road at y = −30 stands 5 m BELOW the runway edge)."""

    def z(self, x: float, y: float) -> float:
        return 100.0 - max(0.0, -20.0 - y) * 0.5


def test_a_ribbon_kerb_in_a_band_is_capped_by_the_band_never_lifted(law):
    """OWNER 2026-10-19 (#951, KLAX): "as long as they are at or below the
    safety area grade they are not interfering with air traffic, and
    typically they are cut below".  The kerb a ribbon shares with a band is
    the ROAD's vertex capped by the band: it carries the band's CEILING row
    (no floor) and NO terrace target at the bordering pavement's level —
    the target that pulled KLAX's road 3.85 m up toward the runway end.
    Every AIRSIDE value equals the ribbon-free airport's."""
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.law.tables import airside_stage_roles
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    a1 = _dc.replace(_with(_way(-3, SOUTH, highway="tertiary")), dem=_DipDem())
    a0 = _dc.replace(_with(), dem=_DipDem())
    pm1, sol1, rep1 = _solve(a1, law)
    pm0, sol0, _r0 = _solve(a0, law)
    kerb = pm1.band_kerb_vertices(airside_stage_roles(law))
    assert kerb
    cs, _c, _w = generate(pm1, law, a1)
    zone = [r for r in cs.linears if r.source.generator == "zones"
            and r.source.ruling.startswith("zones.adjacent_ground (")
            and r.follows in kerb]
    assert {r.follows for r in zone} == kerb
    assert all(r.lo is None and r.hi is not None for r in zone)
    # the terrace rewrite targets no kerb vertex
    assert rep1.reach_seed.get("terrace", {}).get("governed", 0) == 0
    # the road is never above the band's ceiling: nothing lifts it past the
    # ground the band holds beside it
    z = sol1.z
    assert max(z[v] for v in kerb) <= 100.0
    z0 = {pm0.vertices[v].xy: sol0.z[v] for v in airside_stage_vertices(pm0, law)}
    at1 = {pm1.vertices[v].xy: v for v in range(len(pm1.vertices))}
    assert z0 and all(abs(sol1.z[at1[xy]] - zz) <= 1e-9 for xy, zz in z0.items())


class _EmbankmentDem:
    """The runway on an EMBANKMENT: the ground falls 0.5 m per metre south
    of y = -20 (the road at y = -30 stands 5 m under the runway edge)."""
    provenance = {"base": "synthetic"}

    def z(self, x: float, y: float) -> float:
        return 100.0 - max(0.0, -20.0 - y) * 0.5

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def test_a_road_beside_a_runway_is_never_lifted_to_the_runway(law):
    """Owner sim read 2026-10-28T14:26Z point 6 (#951): the NLWF class's
    mirror — the runway on an embankment, a road in its strip on the ground
    5 m under it.  It shares no node with the runway (owner
    2026-11-17T16:38Z), so it takes no runway level and stays on its own
    ground."""
    from auto_patch_v2.model.planar import is_osm_ribbon_ref
    a1 = _dc.replace(_with(_way(-3, SOUTH, highway="tertiary")), dem=_EmbankmentDem())
    pm1, sol1, _rep1 = _solve(a1, law)
    terr = pm1.road_terrace
    rib = {v for f in pm1.faces.values() if is_osm_ribbon_ref(f.ref)
           for v in pm1.ring_vertices(f.ring)}
    assert rib and not terr["foot"] and not terr["runway"]
    assert max(abs(sol1.z[v] - pm1.vertices[v].dem_z) for v in rib) < 2.5


def test_a_runway_bordered_level_is_capped_before_the_runs_beside_it():
    """#1631 (KATL, the road south of 10/28's west part): stations 0-2 are
    bordered by a RUNWAY standing 19 m over the road's level ground (floor
    283); 3-12 are bare.  The bordered stations already held their floor;
    the bare run climbed from the RUNWAY's level, so the road humped 11-13 m
    over the level lidar beside them.  With the runway foot's level capped
    at the road's floor (``ceil``) the whole road reads its own ground."""
    st = _route(13)
    foot, lv = _feet({0: 302.0, 1: 302.0, 2: 302.0})
    floor = {v: 283.0 for v in st}
    old, _r = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP)
    assert max(old[v] for v in range(3, 13)) > 290.0          # the hump
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                               ceil={v: floor[v] for v in (0, 1, 2)})
    assert all(out.get(v, floor[v]) == pytest.approx(283.0) for v in st)
    assert rep["ceiled"] == 3


def test_a_run_between_two_dropped_runway_feet_keeps_its_own_ground():
    """#1631 (south of 27L): a run LINKED between two capped runway feet is
    not cut straight between their floors through the ground's hump — it
    keeps its own floor."""
    st = _route(9)
    foot, lv = _feet({0: 301.0, 8: 301.0})
    floor = {v: 295.0 + (6.0 - abs(v - 4) * 1.5) for v in st}      # a 6 m hump
    out, _rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                                ceil={0: floor[0], 8: floor[8]})
    assert all(out.get(v, floor[v]) == pytest.approx(floor[v]) for v in st)


def test_a_runway_bordered_level_below_its_floor_still_brings_the_road_down():
    """The cap only LOWERS: a runway BELOW the road's floor (NLWF's road −1)
    still brings the bordered stations, and the runs linked to them, down."""
    st = _route(5)
    foot, lv = _feet({0: 95.0, 4: 95.0})
    floor = {v: 100.0 for v in st}
    out, rep = terrace_profile({"foot": foot, "pad": {}, "station": st}, lv, floor, CAP,
                               ceil={0: 100.0, 4: 100.0})
    assert all(out[v] == pytest.approx(95.0) for v in st)
    assert rep["ceiled"] == 0


def test_a_runway_bordered_band_kerb_never_carries_the_runway_level_into_a_link(law):
    """KBWI 1.0.461 (``small_roads:-1013`` past 15R's zone 2, owner sim read
    2026-11-03: "graded on a lot of fill"): the last runway-bordered
    stations of the route are BAND KERBS (``kerb``: no §37 (6) row, so no
    floor and no cap), so the runway's level (106) led the run LINKED from
    them to the next pavement (level 100) — straight down from the runway,
    6 m over its own ground with no row binding it.  ``terrace_rewrite``
    caps a floorless runway foot at its own ground, so the link is linked
    to a capped foot and keeps its own floor."""
    import types

    from auto_patch_v2.constraints import road_ramp as rr
    from auto_patch_v2.model.constraints import ConstraintSet, Linear, Source

    st = _route(13)
    foot, lv = _feet({0: 106.0, 1: 106.0, 2: 106.0, 3: 106.0, 4: 106.0,
                      11: 100.0, 12: 100.0})
    roads = [v for v in st if v not in (3, 4)]          # 3, 4: band kerbs
    terr = {"foot": foot, "pad": {}, "station": st,
            "runway": {v: True for v in range(5)}}
    planar = types.SimpleNamespace(
        road_terrace=terr,
        vertices={v: types.SimpleNamespace(dem_z=100.0) for v in st})
    cs = ConstraintSet(linears=tuple(
        Linear(((v, 1.0),), 100.0, 100.0, Source(rr.GEN, rr.RULING, (f"vertex:{v}", "r")))
        for v in roads))
    out, rep = rr.terrace_rewrite(planar, law, cs, lv)
    got = {int(r.source.inputs[0][7:]): r.hi for r in out.linears}
    assert all(got[v] == pytest.approx(100.0) for v in range(5, 11)), got
    assert rep["governed"] == len(roads)


# ── THE SHARED NODE (owner 2026-11-17T16:38Z, #2122) ──

def test_a_road_leaves_its_shared_node_at_the_cap_and_keeps_its_own_target_beyond():
    """A road shares node 100 (station 0) with an apron levelled at 110 m;
    its own ground (target) is 100 m all along.  Within the cap's reach the
    road descends from the shared node (110 - cap·d); beyond it keeps its
    own target, which the profile does not govern.  Nothing is held at the
    apron's level across a gap."""
    st = {v: (7, 10.0 * (v + 1)) for v in range(20)}
    out, rep = terrace_profile({"foot": {}, "pad": {}, "station": st}, {100: 110.0},
                               {v: 100.0 for v in st}, CAP,
                               shared={100: (7, 0.0)})
    for v in st:
        want = max(100.0, 110.0 - CAP * 10.0 * (v + 1))
        if want > 100.0:
            assert out[v] == pytest.approx(want)
        else:
            assert v not in out
    assert rep["shared"] == sum(110.0 - CAP * 10.0 * (v + 1) > 100.0 for v in st)
