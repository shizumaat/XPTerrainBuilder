"""THE DEM READS THE RUNWAY, OR THE PINS ALONE SHAPE IT (owner RULINGS
2026-12-09a (1), issue #2233; ``constraints/runway_trend_gate``).

KMSO 12/30: the §21 trend target followed a 1961 DEM's two creek gullies
under the centreline and sagged the runway 4.4 m over 1 km.  The trend now
stands only where the centreline DEM is smooth to it (a) and the DEM's rise
between the pins agrees with theirs (c); otherwise the target is the
straight chord through the pins.  A trend past the bend limit (b) stays
the target, fitted under K by the hard rows (the spec's "constrained
fit"), never the chord.
The owner's hard bar: a REAL low midpoint rising to both ends (KTEX) keeps
its sag.
"""
from __future__ import annotations

import math

import pytest
from auto_patch_v2.constraints.runway_chord import ChordReport, _chords, runway_chord_targets
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import runway_vertical_curve_bound
from tests.auto_patch_v2.test_v2cyxy import RUN_LEN
from tests.auto_patch_v2.test_v2rwycurve import _one_runway

HALF = RUN_LEN / 2.0


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _k100(law) -> float:
    """The K law's change of grade per metre of baseline (code 3D)."""
    base = law.tables.emit.design.runway_curve_baseline_m
    return runway_vertical_curve_bound(law, base, 3, "D") / base


class _Dem:
    """A smooth profile ``f(x)`` along the runway (x is the axis)."""

    provenance = {"synthetic": "runway profile"}

    def __init__(self, f):
        self.f = f

    def z(self, x: float, y: float) -> float:
        return self.f(x)

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def _valley(law, scale: float, rise: float = 6.0):
    """A low midpoint rising to both ends (the KTEX shape): a parabola
    whose curvature is ``scale`` x the K law, tilted by ``rise`` over the
    runway, and the two pins on it."""
    c = 0.5 * scale * _k100(law)

    def f(x):
        return 700.0 + c * x * x + rise * x / RUN_LEN
    return _Dem(f), (f(-HALF), f(HALF))


def _kind(law, dem, thresholds):
    airport, pm = _one_runway(law, dem, thresholds)
    return _chords(pm, law, airport)[0]["09/27"], airport, pm


def test_a_real_low_midpoint_keeps_its_sag(law):
    """THE OWNER'S HARD BAR (KTEX): a smooth valley the K law admits, the
    pins on the DEM — the trend stands and the target dips below the
    straight chord by nearly the ground's own sag."""
    dem, pins = _valley(law, 0.5)
    c, _a, _p = _kind(law, dem, pins)
    assert c.kind == "trend" and c.refused == ""
    mid = c.station(0.0, 0.0)                  # the runway midpoint, x = 0
    sag = c.straight_z(mid) - dem.f(0.0)
    assert sag > 2.0
    assert c.straight_z(mid) - c.z(mid) > 0.8 * sag


def test_creek_gullies_under_the_centreline_refuse_the_trend(law):
    """(a) KMSO's class: two narrow gullies a DEM older than the runway
    reads under its centreline.  The fit would average them into a sag;
    the relief refuses the trend and the target is the straight chord,
    named in the report."""
    def gullies(x):
        return 700.0 - sum(5.0 * math.exp(-((x - x0) / 25.0) ** 2) for x0 in (-300.0, 100.0))
    dem = _Dem(gullies)
    c, airport, pm = _kind(law, dem, (700.0, 700.0))
    assert c.kind == "chord" and "relief" in c.refused
    rep: ChordReport = {}
    runway_chord_targets(pm, law, airport, rep)
    assert rep["target_kind"] == "chord" and "09/27" in rep["fallback"]
    assert "relief" in rep["by_runway"][0]["trend_refused"]
    assert all(abs(c.z(s) - c.straight_z(s)) < 1e-9 for s in (0.0, 300.0, 600.0, 700.0))


@pytest.mark.parametrize("wide, kind", [(25.0, "trend"), (120.0, "chord")])
def test_one_local_bump_keeps_the_profile_a_long_one_does_not(law, wide, kind):
    """(a) LPPT 02/20's class: one bump, shorter than the stretch K is read
    over, on a DEM that else reads the runway: the target is the valley
    without the bump.  The same bump drawn long is relief: the chord."""
    dem, pins = _valley(law, 0.5)
    c, _a, _p = _kind(law, _Dem(lambda x: dem.f(x) + 2.5 * math.exp(
        -((x + 200.0) / wide) ** 2)), pins)
    assert c.kind == kind, c.refused
    if kind == "trend":
        for x in (-600.0, -200.0, 0.0, 400.0):
            assert abs(c.z(c.station(x, 0.0)) - dem.f(x)) < 0.2


def test_a_bend_past_the_limit_is_fitted_under_k_never_the_chord(law):
    """(b), the spec's "constrained fit" (scout ltdze arm F): a smooth valley
    the DEM fits exactly but tighter than the bend limit keeps its trend as
    the target, the report names the bend, and the solve builds the trend
    FITTED UNDER K — the K reading of the built ridge at the baseline is
    the law's, and the ridge still dips toward the valley, nowhere near the
    straight chord."""
    import numpy as np
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints.runway_chord import with_runway_chord
    from auto_patch_v2.solve import Status, solve_design
    from tests.auto_patch_v2.test_v2rwycurve import _ridge
    lim = law.tables.emit.design.runway_trend_bend_max_k
    dem, pins = _valley(law, 1.5 * lim)
    c, airport, pm = _kind(law, dem, pins)
    assert c.kind == "trend" and c.refused == "" and "held to K" in c.bend
    rep: ChordReport = {}
    runway_chord_targets(pm, law, airport, rep)
    assert "held to K" in rep["by_runway"][0]["trend_bend"]
    pm_t = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm_t, law, airport)
    sol, _r = solve_design(pm_t, cs, law)
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    z = np.asarray(sol.z, float)
    _c2, pts = _ridge(pm_t, law, airport)
    ss = np.array([s for s, _v in pts])
    zz = np.array([z[v] for _s, v in pts])
    base = law.tables.emit.design.runway_curve_baseline_m
    q = ss[(ss >= ss[0] + base) & (ss <= ss[-1] - base)]
    k_built = max(abs(np.interp(x + base, ss, zz) - 2 * np.interp(x, ss, zz)
                      + np.interp(x - base, ss, zz)) / base for x in q)
    # the target asks 2.25 x K; the built ridge reads K, to the reading's
    # own slack (the rows span the first STATIONS at least a baseline away,
    # this read interpolates at exactly one, and each row is held to the
    # solve's tolerance)
    bound = _k100(law) * base
    assert k_built <= 1.1 * bound, (k_built, bound)
    mid = c.station(0.0, 0.0)
    built_mid = float(np.interp(mid, ss, zz))
    # a 27 m valley at 2.25 x K: the K-lawful fit still dips 6.9 m, the chord 0
    assert c.straight_z(mid) - built_mid > 0.2 * (c.straight_z(mid) - c.z(mid))


def test_a_dem_rise_contradicting_the_pins_refuses_the_trend(law):
    """(c): the DEM climbs 30 m along the runway where the published pins
    are level — beyond the DEM class's grade-disagree tolerance, so the
    DEM's shape would be tilted 30 m to meet the pins.  The same climb
    with the pins on it stands."""
    dem = _Dem(lambda x: 700.0 + 30.0 * x / RUN_LEN)
    c, _a, _p = _kind(law, dem, (700.0, 700.0))
    assert c.kind == "chord" and "pins" in c.refused
    assert _kind(law, dem, (685.0, 715.0))[0].kind == "trend"
