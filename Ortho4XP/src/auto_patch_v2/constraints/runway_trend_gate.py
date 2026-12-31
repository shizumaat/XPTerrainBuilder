"""THE DEM READS THE RUNWAY, OR THE PINS ALONE SHAPE IT (owner RULINGS
2026-12-09a (1), issue #2233; spec ``docs/specs/kmso-runway-dip-20261209.md``
R2).

Spec §21 gives every two-pin runway a TARGET PROFILE: the production DEM's
long-wave trend along its own ridge, carried linearly through the pins
(``constraints/runway_chord``).  That is right where the DEM is the runway
as it stands — on lidar the trend fits KATL 08R/26L within 0.5 m where the
straight chord misses it by 5.7 m.  It is wrong where the DEM is not the
runway: KMSO's 1961 DEM reads two creek gullies under 12/30's centreline,
the fit averages them into a 4.4 m, 1 km sag (6 x the K law), and the
built runway followed it.

Three readings, each against a number the law states:

(a) SHORT-WAVE RELIEF: every ridge sample the trend was fitted to lies
    within ``[design] runway_trend_relief_max_m`` of the fit.  A paved
    runway on a DEM that sees it is smooth to its own trend (the census:
    27 of 28 runways at <= 0.74 m); a gully or an embankment the DEM
    predates is not (KMSO -5.9 / +4.6 m).  Failing it, the DEM does not
    read the runway: the target is the least-curvature profile through
    the pins (the straight chord, §21.2 (2)).  ONE LOCAL BUMP is no
    failing: where every sample over the limit lies within one
    ``[design] runway_curve_baseline_m``, the stretch the K law is read
    over, the trend is the fit to the others (:func:`_past_one_bump`;
    MEASURED LPPT 02/20: 1.04 m over 72 m of a runway 3,118 m long that the
    lidar else reads, and the straight chord lay 4.9 m under it).
(b) BEND: the target bends no more than ``[design] runway_trend_bend_max_k``
    x the K law at the K reading (the ``[design] runway_curve_baseline_m``
    second difference, ``law.tables.runway_vertical_curve_bound`` at that
    baseline).  Failing it, the trend is NOT dropped: it stays the target
    and the hard K rows over the same baseline (``runway_curve_span``,
    RULINGS 2026-12-09a (2)) make the built runway the trend FITTED UNDER
    the K law — the spec's own wording of (b), "a constrained fit", never
    the chord.  Measured by scout ltdze (arm F): read as a chord fallback,
    (b) would flatten four lidar runways (KEGE 07/25, KATL 08L/26R, 10/28,
    08R/26L) whose DEM meets the published TDZE within 0.16 m, the chord up
    to 10.85 m off the K-lawful fit.  The reading is reported.
(c) THE PUBLISHED POINTS: the DEM's rise between the two threshold pins
    (the trend's, ``T(s1) - T(s0)``) agrees with the pins' own rise within
    the DEM class's ``runway_ends.grade_disagree_m`` — the tolerance the
    runway-end pin rule flags a CIFP pair by (``airport/end_pins``).  The
    linear correction would otherwise TILT a DEM shape that contradicts the
    pins to meet them.  Failing it, the chord, as (a).

:func:`trend_gate` returns the chord with the trend it may keep, why its
trend is refused (``""``: it stands) and the (b) reading in words.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from ..geom.trend import Trend, trend_of
from ..law import Law
from ..law.tables import runway_vertical_curve_bound

__all__ = ["trend_gate"]


def _off(trend: Trend) -> list[tuple[float, float, float]]:
    """``(|sample - fit|, station, sample)`` over the samples the trend was fitted to."""
    return [(abs(z - trend.at(s)), s, z) for s, z in zip(trend.s, trend.z, strict=True)]


def _past_one_bump(trend: Trend, limit: float, baseline: float) -> Trend:
    """``trend`` fitted without the samples over ``limit`` off it, again until none is,
    where they all lie within one ``baseline``; else ``trend`` as it is."""
    got, out = trend, []
    while over := [s for d, s, _z in _off(got) if d > limit]:
        out += over
        rest = [(s, z) for d, s, z in _off(got) if d <= limit]
        got = trend_of(rest, trend.window_m)
        if got is None or max(out) - min(out) > baseline:
            return trend
    return got


def _bend(c, baseline: float, step: float) -> tuple[float, float]:
    """``(largest |second difference| / baseline, its station)`` of the
    target wherever a baseline either side lies on the runway."""
    lo, hi = c.span or (c.s0, c.s1)
    lo, hi = min(lo, c.s0), max(hi, c.s1)
    a, b = lo + baseline, hi - baseline
    worst = (0.0, a)
    if b < a:
        return worst
    n = max(1, int((b - a) / max(step, 1e-3)))
    for i in range(n + 1):
        s = a + (b - a) * i / n
        g = abs(c.own_z(s + baseline) - 2.0 * c.own_z(s) + c.own_z(s - baseline)) / baseline
        if g > worst[0]:
            worst = (g, s)
    return worst


def trend_gate(c: _t.Any, law: Law, code_number: int | None, code_letter: str | None,
               ground_class: str | None, yield_k_m: float | None = None
               ) -> _t.Any:
    """Runway chord ``c`` with the trend it may take as its target (module
    docstring): none where ``refused`` says why the DEM does not read the
    runway, else ``bend`` names a target over the bend limit, which stays
    the target, held to K by the hard rows.

    ``c`` is a ``runway_chord._Chord`` carrying a trend; ``ground_class``
    is the airport's DEM source class (``law.inset_class.ground_class``;
    unknown reads ``coarse``); ``yield_k_m`` the K a steep runway's
    junction curves yielded to (RULINGS 2026-10-26n)."""
    if c.trend is None:
        return c
    d = law.tables.emit.design
    why: list[str] = []
    limit, base = float(d.runway_trend_relief_max_m), float(d.runway_curve_baseline_m)
    tr = _past_one_bump(c.trend, limit, base)
    c = _dc.replace(c, trend=tr)
    relief = max(_off(tr))[0]
    if relief > limit:
        why.append(f"centreline DEM relief {relief:.2f} m over {limit:.2f}")
    t0, t1 = tr.at(c.s0), tr.at(c.s1)
    if t0 is not None and t1 is not None:
        tilt = abs((c.z1 - c.z0) - (t1 - t0))
        tol = float(law.tables.runway_ends.grade_disagree_m.of(ground_class))
        if tilt > tol:
            why.append(f"DEM rise between the pins off theirs by {tilt:.2f} m "
                       f"(over {tol:.1f}, {ground_class or 'coarse'} DEM)")
    if why:
        return _dc.replace(c, trend=None, refused="; ".join(why))
    bend = ""
    kb = runway_vertical_curve_bound(law, base, code_number, code_letter,
                                     yield_k_m=yield_k_m)
    if kb:
        g, s = _bend(c, base, float(d.edge_grid_m))
        if g > float(d.runway_trend_bend_max_k) * kb:
            bend = (f"target bends {100.0 * g:.2f} pp per {base:.0f} m at s {s:.0f} "
                    f"({g / kb:.1f} x K): held to K by the hard rows")
    return _dc.replace(c, bend=bend)
