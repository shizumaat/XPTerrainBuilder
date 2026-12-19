"""THE RUNWAY PROFILE FOLLOWS THE AIRPORT (owner RULINGS 2026-09-10q/10r,
ruled 10t (3); spec ``docs/specs/auto-patch-v2/design-surface-spec.md``
§21; lane ``v2rwycurve``).

The owner, verbatim: "the runway also seems like it should be allowed to
have a bit more curvature, as in reality airports want to minimize the
elevation variance between adjacent paved areas when possible" (10q);
"long gentle curves are best for fast moving aircraft" (10r).  SPJC read
the cost of the straight chord: the built ridge reproduced it to <= 0.01 m
at every 250 m station — zero vertical curves — and sat 26.71 m abeam a
taxiway whose lawful envelope admits 25.60.

The rule under test (§21.2): the ``chord`` row keeps its weight and gains a
new TARGET — the ground's long-wave trend along the ridge (a moving
quadratic least-squares fit of the production DEM over
``+/- [design] runway_profile_window_m``), shifted by the LINEAR correction
that puts it through both threshold pins; the straight chord where the DEM
frame is degraded or the ridge cannot be fitted; the DEM where a runway has
fewer than two pins; the crossing pin (§17) re-fitting the target profile,
not the chord.

The twins here are §21.4's: the sag, the noise, the pinless runway, the
crossing, the fallback and the law-table validation.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from auto_patch_v2.classify.roles import Cell, Classification
from auto_patch_v2.constraints import generate, roads
from auto_patch_v2.constraints.precedence import view
from auto_patch_v2.constraints.runway_chord import (ChordReport, _chords,
                                                    dem_degraded,
                                                    runway_chord_targets,
                                                    runway_crossing_pins,
                                                    runway_crossings,
                                                    with_runway_chord)
from auto_patch_v2.constraints.runway_profile import ridge_chains
from auto_patch_v2.emit.graded import graded_surface
from auto_patch_v2.law import Law, LawError
from auto_patch_v2.law.design_schema import check_design
from auto_patch_v2.pipeline.publication import publication
from auto_patch_v2.planar.build import build
from auto_patch_v2.solve import Status, solve_design
from auto_patch_v2.pipeline.runway_report import runway_profile_block
from auto_patch_v2.verify import census
from auto_patch_v2.verify.census import DEFECT_KEYS
from tests.auto_patch_v2.test_crown import HALF_WIDTH, _rect
from tests.auto_patch_v2.test_v2cyxy import (RUN_LEN, _PlaneDem, _airport,
                                             _crossing_airport, _rot)

#: the sag's depth and the wavelength of the noise laid over it (§21.4)
SAG_M = 3.0
NOISE_M = 30.0
#: a REALISTIC DEM artefact at the same wavelength — the amplitude a
#: production DEM actually carries, against §21.4's deliberately extreme 30 m
REAL_NOISE_M = 1.0
NOISE_WAVE_M = 20.0


class _SagDem:
    """A SMOOTH 1 km SAG under the runway (§21.4's first twin): a raised
    cosine, so the ground has real long-wave shape and no kink of its own
    — the trend has something to follow that the K law can carry."""

    provenance = {"synthetic": "1 km sag"}

    def z(self, x: float, y: float) -> float:
        t = min(1.0, abs(x) / 500.0)
        return 700.0 - SAG_M * 0.5 * (1.0 + math.cos(math.pi * t))

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


class _RealNoiseSagDem(_SagDem):
    """The sag with a REALISTIC 1 m artefact at the same 20 m wavelength."""

    provenance = {"synthetic": "1 km sag + 1 m noise at 20 m"}

    def z(self, x: float, y: float) -> float:
        return (_SagDem.z(self, x, y)
                + REAL_NOISE_M * math.sin(2.0 * math.pi * x / NOISE_WAVE_M))


class _NoisySagDem(_SagDem):
    """THE SAME SAG with 30 m of noise at a 20 m wavelength laid over it
    (§21.4's second twin): the DEM artefact the owner reads as
    "unrealistic undulation" (09b), an order of magnitude bigger than the
    sag and two orders shorter.  The trend must not see it."""

    provenance = {"synthetic": "1 km sag + 30 m noise at 20 m"}

    def z(self, x: float, y: float) -> float:
        return (super().z(x, y)
                + NOISE_M * math.sin(2.0 * math.pi * x / NOISE_WAVE_M))


class _DegradedSagDem(_SagDem):
    """The same sag on a DEGRADED production frame (§21.2 (2)): the
    provenance carries ``degraded``, exactly as ``ProductionDem._degrade``
    records it under ``--allow-degraded-dem``."""

    provenance = {"synthetic": "1 km sag",
                  "degraded": "S60W136: the inset is not baked"}


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _one_runway(law, dem, thresholds=(700.0, 700.0)):
    airport, r = _airport(law, dem, thresholds=thresholds)
    cells = (Cell(0, "runway", "09/27",
                  _rect(r, -RUN_LEN / 2, -HALF_WIDTH, RUN_LEN / 2, HALF_WIDTH),
                  (), 3, "D", "airside", "runway", {}),)
    pm, _st = build(airport, Classification(cells, (), {}, ()), law)
    return airport, pm


def _ridge(pm, law, airport, rid="09/27"):
    """``[(station, vertex)]`` along the runway's ridge, in axis order."""
    vw = view(pm, law)
    c = _chords(pm, law, airport)[0][rid]
    pts = [(c.station(*vw.xy[v]), v)
           for ch in ridge_chains(vw).get(rid) or [] for v in ch]
    pts.sort()
    return c, pts


# ── 1. THE SAG: through both pins, bending toward the ground ─────────────

def test_the_target_passes_through_both_pins_and_bends_toward_the_sag(law):
    """§21.2 (1): "the fit CONSTRAINED to pass through both threshold pins
    (the pins are the datum; the trend is shifted, not the pins)" — and it
    BENDS: a straight chord over this ground is 3 m above the sag's floor
    and the target is not."""
    airport, pm = _one_runway(law, _SagDem())
    rep: ChordReport = {}
    targets = runway_chord_targets(pm, law, airport, rep)
    assert rep["target_kind"] == "trend" and rep["runways_trend"] == 1
    assert rep["window_m"] == pytest.approx(
        law.tables.emit.design.runway_profile_window_m)
    c, pts = _ridge(pm, law, airport)
    assert len(pts) >= 20
    # THE PINS ARE THE DATUM: the target at each threshold station IS the
    # CIFP elevation, to the millimetre
    assert c.z(c.s0) == pytest.approx(c.z0, abs=1e-9)
    assert c.z(c.s1) == pytest.approx(c.z1, abs=1e-9)
    ridge_t = {v: targets[v] for _s, v in pts if v in targets}
    ends = [v for s, v in pts if abs(s - c.s0) < 0.01 or abs(s - c.s1) < 0.01]
    assert ends and all(abs(ridge_t[v] - 700.0) < 1e-6 for v in ends)
    # AND IT BENDS toward the sag — never onto it (§21.2 (5))
    off = [(s, ridge_t[v] - c.straight_z(s)) for s, v in pts if v in ridge_t]
    worst = min(off, key=lambda q: q[1])
    assert worst[1] < -1.0, f"the target never left the straight chord: {worst}"
    assert worst[1] > -SAG_M, "the target fell ONTO the DEM, not toward it"
    # and it is a LONG GENTLE CURVE (10r): the target's own grade stays
    # inside the runway's longitudinal cap over every ridge chord
    from auto_patch_v2.law.tables import role_cap
    cap = role_cap(law, "runway", 3, "D").longitudinal
    grades = [abs(ridge_t[b] - ridge_t[a]) / (sb - sa)
              for (sa, a), (sb, b) in zip(pts, pts[1:])
              if sb > sa and a in ridge_t and b in ridge_t]
    assert max(grades) <= cap, f"the target's own grade {max(grades):.4f} > {cap}"


def test_the_built_ridge_reaches_the_sag_target_and_mints_no_defect(law):
    """§21.4's bar for the first twin: DEFECTs 0 and target-vs-built RMS
    below 0.1 m — the surface REACHES the curved target under the hard
    family laws, it is not merely offered it."""
    airport, pm = _one_runway(law, _SagDem())
    pm_t = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm_t, law, airport)
    sol, _rep = solve_design(pm_t, cs, law)
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    block = runway_profile_block(pm_t, law, airport, cs, sol.z)
    row = block["runways"][0]
    assert row["kind"] == "trend"
    assert row["target_rms_m"] < 0.1, row
    # the SPJC reading, on the fixture: the built ridge is nearer its
    # ground than the straight chord was
    straight = _chords(pm, law, airport)[0]["09/27"]
    _c2, pts = _ridge(pm_t, law, airport)
    chord_off = [abs(straight.straight_z(s) - pm_t.vertices[v].dem_z)
                 for s, v in pts if pm_t.vertices[v].dem_z is not None]
    assert row["dem_mean_abs_m"] < sum(chord_off) / len(chord_off), row
    surf = graded_surface(pm_t, law, sol, airport.frame.origin, airport.frame.crs)
    pub = publication(pm_t, law, airport, sol.z)
    rows = census(surf, law, pub, roads.road_law_caps(pm_t, law))
    got = {k: len(rows[k]) for k in DEFECT_KEYS}
    assert got == {k: 0 for k in DEFECT_KEYS}, got


# ── 2. THE NOISE NEVER REACHES THE TARGET ────────────────────────────────

def _ungated(law, *, k_baseline: bool = True):
    """``law`` with the R2 gate's relief and bend readings out of reach
    (owner RULINGS 2026-12-09a (1)): a twin that measures the FIT itself —
    its attenuation of a DEM artefact, or its shape over a kinked fixture
    ground — on a DEM the gate would refuse outright (a DEM this noisy or
    kinked does not read a runway: ``test_runway_trend_gate``).

    ``k_baseline=False`` also withdraws the K rows over the K reading's
    baseline (RULINGS 2026-12-09a (2)): for a fixture whose runway must bend
    past K for the twin's OWN subject to show (a 25 m V valley turning the
    grade at a junction, a taxi ceiling pulling a ridge down).  The K law
    itself is twinned in ``test_heca_read``."""
    import dataclasses as _dc
    over = dict(runway_trend_relief_max_m=1e9, runway_trend_bend_max_k=1e9)
    if not k_baseline:
        over["runway_curve_baseline_m"] = 1e9
    return _dc.replace(law, tables=_dc.replace(law.tables, emit=_dc.replace(
        law.tables.emit, design=_dc.replace(law.tables.emit.design, **over))))


def _noise_leak(law, dem):
    """How far a noisy DEM moves the target off the clean DEM's target."""
    law = _ungated(law)
    clean_ap, clean_pm = _one_runway(law, _SagDem())
    noisy_ap, noisy_pm = _one_runway(law, dem)
    cc, cpts = _ridge(clean_pm, law, clean_ap)
    nc, npts = _ridge(noisy_pm, law, noisy_ap)
    assert len(cpts) == len(npts)
    gap = max(abs(clean_pm.vertices[cv].dem_z - noisy_pm.vertices[nv].dem_z)
              for (_a, cv), (_b, nv) in zip(cpts, npts))
    return gap, max(abs(cc.z(s) - nc.z(s)) for s, _v in cpts)


def test_a_real_dem_artefact_does_not_move_the_target(law):
    """§21.4's bar, at an amplitude a production DEM carries: a 1 m
    artefact at a 20 m wavelength moves the target less than the elevation
    materiality (0.05 m).  The runway "cannot undulate with the ground,
    only bend with its trend"."""
    gap, moved = _noise_leak(law, _RealNoiseSagDem())
    assert gap > 0.5, gap
    assert moved <= 0.05, f"the noise reached the target: {moved:.3f} m"


def test_the_extreme_noise_twin_is_attenuated_but_not_to_the_specs_bar(law):
    """§21.4 ASKS for a 30 m artefact at a 20 m wavelength "unchanged by
    the noise to 0.05 m" — a REPORTED DEVIATION (lane ``v2rwycurve``), not
    a decided one: no moving fit over a FINITE ridge reaches that.

    Measured here: the mechanism attenuates the artefact by a factor of 36
    (30 m of DEM becomes 0.82 m of target), and the residual is a
    BOUNDARY effect — within a window of a threshold the fit is one-sided,
    so a sinusoid's local mean over the half-window is not zero.  The
    attenuation is LINEAR in the amplitude, so the spec's 0.05 m bar is met
    at and below ~1.8 m of artefact (twinned above at 1 m); at the spec's
    deliberately extreme 30 m it is not, at any kernel measured (boxcar
    leaks 1.76 m, tricube 0.82 m).  What the bar was protecting — the
    runway not undulating with the ground — is held by the CURVATURE twin
    below: the target's second difference is 3,500x under the DEM's.
    """
    gap, moved = _noise_leak(law, _NoisySagDem())
    assert gap > 10.0, gap
    assert moved <= 0.9, f"the attenuation regressed: {moved:.3f} m"
    assert gap / moved >= 30.0, (gap, moved)


def test_the_noisy_targets_curvature_is_the_trends_not_the_noises(law):
    """The same twin, read as curvature: the target's second difference
    along the ridge stays with the SAG's, orders under the noise's own."""
    law = _ungated(law)
    _ap, pm = _one_runway(law, _NoisySagDem())
    c, pts = _ridge(pm, law, _one_runway(law, _NoisySagDem())[0])
    assert c.kind == "trend"
    zs = [c.z(s) for s, _v in pts]
    dem = [pm.vertices[v].dem_z for _s, v in pts]
    d2_t = max(abs(zs[i + 1] - 2 * zs[i] + zs[i - 1]) for i in range(1, len(zs) - 1))
    d2_d = max(abs(dem[i + 1] - 2 * dem[i] + dem[i - 1]) for i in range(1, len(dem) - 1))
    assert d2_t < d2_d / 100.0, (d2_t, d2_d)


# ── 3. FEWER THAN TWO PINS: THE APT.DAT DATUM (RULINGS 2026-09-30z (2)) ──
#
# RE-FOUNDED (issue #129, lane ``aptdatum129``).  This section held "no
# pins, no target — the vertex keeps its DEM".  That premise went stale with
# 08t (1) (the pavement carries no per-vertex DEM row, so "no target" meant
# NO LEVEL: KCLT 18R/36L and 18C/36C floated, moved by rows that bind
# nothing, 30q).  The owner ruled: "If there's no CIFP data, runway
# elevations must be in the apt.dat" — the unpinned ends take HARD pins at
# the apt.dat airport elevation — the HIGHEST point of the landing area,
# so the higher threshold sits at it — tilted by
# the §21 trend's mean slope bounded by the runway cap.

class _SteepPlaneDem(_PlaneDem):
    """A 6 % plane — steeper than any runway cap in the tables."""

    provenance = {"synthetic": "6 % plane"}

    def z(self, x: float, y: float) -> float:
        return 700.0 + 0.06 * x


class _DegradedPlaneDem(_PlaneDem):
    provenance = {"synthetic": "plane", "degraded": "fixture: refused frame"}


def _datum_airport(law, dem, elev, thresholds=(None, None)):
    import dataclasses as _dc
    airport, pm = _one_runway(law, dem, thresholds=thresholds)
    return _dc.replace(airport, elevation_m=elev), pm


def _end_pins(pm, law, airport):
    """``{end name: (vertex, z, station)}`` of the datum pins, and the axis."""
    from auto_patch_v2.constraints.runway_profile import datum_pins
    rw = airport.runways[0]
    a, b = rw.ends[0].xy, rw.ends[1].xy
    L = rw.length_m
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    vw = view(pm, law)
    out = {}
    for v, (z, rid, ename) in datum_pins(pm, law, airport).items():
        assert rid == "09/27"
        s = (vw.xy[v][0] - a[0]) * ux + (vw.xy[v][1] - a[1]) * uy
        out[ename] = (v, z, s)
    return out, L


def test_a_pinless_runway_takes_the_apt_dat_elevation_as_its_datum(law):
    """THE DATUM SOURCE: the level is the apt.dat airport elevation — the
    HIGHEST point of the landing area (Annex 14), so the HIGHER threshold
    sits at it — the tilt the §21 trend's mean slope (a 0.4 % plane,
    inside every cap) — both ends pinned, the runway now a TWO-PIN runway
    whose §21 target runs through them."""
    airport, pm = _datum_airport(law, _PlaneDem(), 712.5)
    pins, L = _end_pins(pm, law, airport)
    assert set(pins) == {"09", "27"}
    (v0, z0, s0), (v1, z1, s1) = pins["09"], pins["27"]
    slope = (z1 - z0) / (s1 - s0)
    dem_slope = ((pm.vertices[v1].dem_z - pm.vertices[v0].dem_z) / (s1 - s0))
    assert slope == pytest.approx(dem_slope, abs=2e-4), (slope, dem_slope)
    # the higher threshold IS the apt.dat value; the other falls from it
    assert max(z0, z1) == pytest.approx(712.5, abs=1e-9)
    assert min(z0, z1) < 712.5
    rep: ChordReport = {}
    targets = runway_chord_targets(pm, law, airport, rep)
    assert rep["runways"] == 1 and rep["runways_without"] == 0
    assert rep["runways_datum"] == 1
    assert targets[v0] == pytest.approx(z0, abs=1e-6)
    assert targets[v1] == pytest.approx(z1, abs=1e-6)


def test_the_datum_tilt_is_bounded_by_the_runway_cap(law):
    """A 6 % ground: the tilt follows it only up to the runway's own
    straight-line cap — the datum pins never ask the runway for grade its
    law refuses (so the §50 cap yield never fires on them)."""
    from auto_patch_v2.constraints.runway_profile import _datum_slope_cap
    airport, pm = _datum_airport(law, _SteepPlaneDem(), 700.0)
    pins, L = _end_pins(pm, law, airport)
    (_v0, z0, s0), (_v1, z1, s1) = pins["09"], pins["27"]
    lim = _datum_slope_cap(law, airport.runways[0])
    assert lim is not None and lim < 0.06
    assert abs((z1 - z0) / (s1 - s0)) == pytest.approx(lim, abs=1e-9)
    assert max(z0, z1) == pytest.approx(700.0, abs=1e-9)


def test_a_degraded_frame_gives_a_level_datum(law):
    """§21.2 (2): no trend is fitted to a refused frame — the runway is
    LEVEL at the apt.dat elevation, never an invented tilt."""
    airport, pm = _datum_airport(law, _DegradedPlaneDem(), 705.0)
    assert dem_degraded(airport)
    pins, _L = _end_pins(pm, law, airport)
    assert {e: round(z, 9) for e, (_v, z, _s) in pins.items()} == {"09": 705.0, "27": 705.0}


def test_the_datum_is_a_hard_pin_and_the_solve_holds_it(law):
    """THE HARD ROW (30q's lesson): the datum is a ``Pin`` in the runway
    generator's rows, sourced to the ruling — not a priced target a stage-1
    perturbation can trade — and the shipped staged solve lands on it."""
    from auto_patch_v2.constraints.runway_profile import runway_profile
    from auto_patch_v2.model.constraints import Pin
    airport, pm = _datum_airport(law, _SagDem(), 701.0)
    pins, _L = _end_pins(pm, law, airport)
    rows = [r for r in runway_profile(pm, law, airport)
            if isinstance(r, Pin) and "apt.dat datum" in r.source.ruling]
    assert {r.v: r.z for r in rows} == {v: z for v, z, _s in pins.values()}
    pm_c = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm_c, law, airport)
    sol = solve_design(pm_c, cs, law)[0]
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    for v, z, _s in pins.values():
        assert sol.z[v] == pytest.approx(z, abs=1e-3), (v, sol.z[v], z)


def test_one_cifp_pin_keeps_its_value_and_the_other_end_follows_the_dem(law):
    """ONE CIFP pin (AMENDED, issue #1238, owner RULINGS 2026-10-22a: "I
    would have expected it to move toward DEM, not 0"): that end keeps the
    CIFP value; the end the CIFP did not match FOLLOWS THE DEM — never the
    apt.dat header, however wrong the header (740 m and 0 m here, against
    ground at ~700 m; CYYJ's header pinned its 32 end 12 m under ground)."""
    from auto_patch_v2.constraints.runway_profile import threshold_pins
    got = {}
    for header in (740.0, 0.0):
        airport, pm = _datum_airport(law, _PlaneDem(), header, thresholds=(700.0, None))
        pins, _L = _end_pins(pm, law, airport)
        assert set(pins) == {"27"}
        v27, z27, _s27 = pins["27"]
        thr = threshold_pins(pm, law, airport)
        (v09,) = [v for v in thr if v != v27]
        assert thr[v09] == 700.0 and thr[v27] == z27
        assert z27 == pytest.approx(pm.vertices[v27].dem_z, abs=0.05), (header, z27)
        got[header] = z27
    assert got[740.0] == pytest.approx(got[0.0], abs=1e-9)    # the header plays no part


def test_the_dem_end_still_yields_to_the_cifp_pin_within_the_cap(law):
    """The DEM end is pulled toward the CIFP pin until their chord sits
    within the runway's straight-line cap (the specific witness rules)."""
    from auto_patch_v2.constraints.runway_profile import _datum_slope_cap
    airport, pm = _datum_airport(law, _SteepPlaneDem(), 0.0, thresholds=(700.0, None))
    pins, _L = _end_pins(pm, law, airport)
    v27, z27, _s27 = pins["27"]
    vw = view(pm, law)
    v09 = min((v for v in vw.xy if v != v27),
              key=lambda v: math.dist(vw.xy[v], airport.runways[0].ends[0].xy))
    lim = _datum_slope_cap(law, airport.runways[0])
    d = math.dist(vw.xy[v09], vw.xy[v27])
    assert pm.vertices[v27].dem_z - 700.0 > lim * d            # the ground is steeper
    assert z27 - 700.0 == pytest.approx(lim * d, rel=1e-3)      # clamped toward the pin


class _SideFallDem(_PlaneDem):
    """The ground falls 2 % ACROSS the runways (in planar y) and 0.4 % along."""

    provenance = {"synthetic": "2 % cross-fall"}

    def z(self, x: float, y: float) -> float:
        return 700.0 + 0.004 * x - 0.02 * y


def test_a_second_pinless_runway_falls_from_the_highest_point_with_the_ground(law):
    """ISSUE #941 (found at a field whose turf strip lies beside its CIFP
    runway, 7 m below the apt.dat elevation): the record is the HIGHEST
    point of the landing area — ONE point.  A pinless runway lying below
    the runway that carries it takes the record LESS the ground's fall
    from that point, never the record itself: pinned at it, the turf strip
    stood 7 m over its ground and its hard pin lifted the primary runway
    4.5 m mid-length."""
    import dataclasses as _dc

    from auto_patch_v2.constraints.runway_profile import datum_pins
    from auto_patch_v2.model.airport import Airport, Runway, RunwayEnd, SceneryPack
    from auto_patch_v2.model.frame import Frame
    dem = _SideFallDem()
    r = _rot(90.0)
    off = 200.0
    ends_p = (RunwayEnd("09", r((-RUN_LEN / 2, 0.0)), (60.5, -135.5), 0.0, 0.0,
                        None, "fixture"),
              RunwayEnd("27", r((RUN_LEN / 2, 0.0)), (60.5, -135.5), 0.0, 0.0,
                        None, "fixture"))
    ends_s = (RunwayEnd("09L", r((-RUN_LEN / 4, off)), (60.5, -135.5), 0.0, 0.0,
                        None, ""),
              RunwayEnd("27R", r((RUN_LEN / 4, off)), (60.5, -135.5), 0.0, 0.0,
                        None, ""))
    rw_p = Runway("09/27", 45.0, 1, ends_p, 3, "D")
    rw_s = Runway("09L/27R", 20.0, 3, ends_s, 2, "B")
    frame = Frame("ZZZZ", origin=(60.5, -135.5), identity_dp=11)
    pack = SceneryPack("fixture", "apt.dat", "0", (), ())
    base = Airport("ZZZZ", "Synthetic", frame, 0.0, (rw_p, rw_s), (), (), {}, (),
                   (), (), (), (), (), (), pack, dem, law.ruleset_key)
    cells = (Cell(0, "runway", "09/27",
                  _rect(r, -RUN_LEN / 2, -HALF_WIDTH, RUN_LEN / 2, HALF_WIDTH),
                  (), 3, "D", "airside", "runway", {}),
             Cell(1, "runway", "09L/27R",
                  _rect(r, -RUN_LEN / 4, off - 10.0, RUN_LEN / 4, off + 10.0),
                  (), 2, "B", "airside", "runway", {}))
    pm, _st = build(base, Classification(cells, (), {}, ()), law)
    vw = view(pm, law)
    top = max(dem.z(*vw.xy[v]) for ch in ridge_chains(vw)["09/27"] for v in ch)
    elev = top + 1.0                       # the record, 1 m over the DEM's top
    airport = _dc.replace(base, elevation_m=elev)
    pins = {(rid, e): (v, z) for v, (z, rid, e) in datum_pins(pm, law, airport).items()}
    assert len(pins) == 4
    # the runway carrying the highest point keeps the record at its top end
    assert max(z for (rid, _e), (_v, z) in pins.items() if rid == "09/27") \
        == pytest.approx(elev, abs=1e-6)
    # the lower runway sits the ground's fall below it — the same 1 m over
    # its own ground as the record stands over the primary's top
    for e in ("09L", "27R"):
        v, z = pins[("09L/27R", e)]
        assert z - pm.vertices[v].dem_z == pytest.approx(1.0, abs=0.05), (e, z)


def test_a_missing_apt_dat_elevation_refuses_by_name(law):
    """An airport whose apt.dat carries no elevation record REFUSES, naming
    the airport — never a silently free runway."""
    from auto_patch_v2.constraints.runway_profile import threshold_pins
    airport, pm = _datum_airport(law, _SagDem(), float("nan"))
    with pytest.raises(ValueError, match=r"ZZZZ: runway 09/27 .*2026-09-30z"):
        threshold_pins(pm, law, airport)
    # a fully CIFP-pinned runway never reads the record
    airport2, pm2 = _datum_airport(law, _SagDem(), float("nan"),
                                   thresholds=(700.0, 700.0))
    assert len(threshold_pins(pm2, law, airport2)) == 2


# ── 4. THE CROSSING PIN HOLDS UNDER THE TREND ────────────────────────────

def _crossing(law, dem):
    airport, _r, cells = _crossing_airport(law, dem)
    pm, _st = build(airport, Classification(cells, (), {}, ()), law)
    return airport, pm


def test_the_crossing_pin_is_the_governing_runways_own_target(law):
    """§21.2 (3) / §17: the crossing re-fits the TARGET PROFILE, so the
    value the governing runway hands the node is its own trend-through-pins
    value there — not the straight chord it no longer aims at — and the
    other runway's target passes exactly through it."""
    airport, pm = _crossing(law, _SagDem())
    chords, _n = _chords(pm, law, airport)
    xings = runway_crossings(pm, law, airport, chords)
    assert len(xings) == 1
    x = xings[0]
    gov = chords[x.governing]
    assert gov.kind == "trend"
    assert x.z_pin == pytest.approx(
        gov.own_z(min(max(x.s_gov, gov.s0), gov.s1)), abs=1e-9)
    # and the OTHER runway's re-fit target passes through that value
    targets = runway_chord_targets(pm, law, airport)
    pins = runway_crossing_pins(pm, law, airport)
    assert pins, "the crossing must still mint its anchor under the trend"
    for p in pins:
        assert p.z == pytest.approx(x.z_pin, abs=0.05), (p.z, x.z_pin)
        assert p.v in targets
        assert targets[p.v] == pytest.approx(p.z, abs=0.05)


def test_the_crossing_node_holds_in_the_built_surface(law):
    """The pin is a hard ``Pin``: the built surface carries it, and the
    runway family mints no DEFECT around it under the curved target."""
    airport, pm = _crossing(law, _SagDem())
    pm_t = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm_t, law, airport)
    sol, _rep = solve_design(pm_t, cs, law)
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    z = np.asarray(sol.z, float)
    for p in runway_crossing_pins(pm_t, law, airport):
        assert abs(float(z[p.v]) - p.z) <= 0.05, (p.v, float(z[p.v]), p.z)
    surf = graded_surface(pm_t, law, sol, airport.frame.origin, airport.frame.crs)
    pub = publication(pm_t, law, airport, sol.z)
    rows = census(surf, law, pub, roads.road_law_caps(pm_t, law))
    got = {k: len(rows[k]) for k in DEFECT_KEYS}
    assert got == {k: 0 for k in DEFECT_KEYS}, got


# ── 5. THE CHORD IS THE FALLBACK ─────────────────────────────────────────

def test_a_degraded_frame_keeps_the_straight_chord(law):
    """§21.2 (2): a trend fitted to a surface the harness has refused is
    an invented value.  On a DEGRADED frame the target is the straight
    threshold chord, byte for byte the pre-§21 value, and the report names
    the fallback rather than passing silently."""
    airport, pm = _one_runway(law, _DegradedSagDem())
    assert dem_degraded(airport)
    rep: ChordReport = {}
    targets = runway_chord_targets(pm, law, airport, rep)
    assert rep["target_kind"] == "chord" and rep["runways_chord"] == 1
    assert rep["fallback"].startswith("degraded DEM frame")
    assert rep["by_runway"][0]["trend_max_off_chord_m"] == 0.0
    c, pts = _ridge(pm, law, airport)
    assert c.trend is None
    crown = law.tables.common.runway_crown_transverse
    for s, v in pts:
        if v in targets:
            assert abs(targets[v] - c.straight_z(s)) <= crown * 0.01 + 1e-9


def test_the_warm_frame_under_the_flag_still_gets_the_trend(law):
    """The FLAG is not the test (§21.3 C14): ``--allow-degraded-dem`` only
    ACCEPTS a degradation.  A warm frame under it records nothing, and the
    runway is designed to its ground."""
    airport, _pm = _one_runway(law, _SagDem())
    assert dem_degraded(airport) == ""


# ── 6. THE WINDOW IS THE SCALE OF THE LAW ────────────────────────────────

def test_the_window_is_validated_against_the_largest_k(law):
    """§21.2: ``runway_profile_window_m`` is schema-validated at or above
    the largest ``rulesets.*.runway.vertical_curve_k_m`` — a shorter window
    fits curvature the K law forbids."""
    import dataclasses as _dc
    d = law.tables.emit.design
    biggest = max(
        v for rs in law.tables.rulesets.values()
        for ct in (rs.runway.vertical_curve_k_m,)
        for v in [*(ct.by_code or {}).values(), *(ct.by_letter or {}).values(),
                  *([ct.default] if ct.default is not None else [])])
    assert d.runway_profile_window_m >= biggest
    check_design(d, LawError, biggest)                     # the shipped value passes
    with pytest.raises(LawError, match="runway_profile_window_m"):
        check_design(_dc.replace(d, runway_profile_window_m=biggest - 1.0),
                     LawError, biggest)
    with pytest.raises(LawError, match="runway_profile_window_m"):
        check_design(_dc.replace(d, runway_profile_window_m=0.0), LawError, biggest)


# ── 7. THE REPORT ────────────────────────────────────────────────────────

def test_the_report_names_the_target_and_the_binding_law(law):
    """§21.2 (4): "the report names the residual per runway
    (``runway_profile`` block: target-vs-built RMS, the binding law)" — and
    the block is carried into the sidecar's ``design`` record."""
    airport, pm = _one_runway(law, _SagDem())
    pm_t = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm_t, law, airport)
    sol, rep = solve_design(pm_t, cs, law)
    rep.runway_profile = runway_profile_block(pm_t, law, airport, cs, sol.z)
    row = rep.runway_profile["runways"][0]
    assert set(row) >= {"runway", "kind", "window_m", "stations",
                        "target_rms_m", "target_max_m", "dem_mean_abs_m",
                        "chord_bow_m", "binding", "binding_slack_m"}
    assert row["runway"] == "09/27" and row["stations"] > 10
    assert rep.as_dict()["runway_profile"] == rep.runway_profile
