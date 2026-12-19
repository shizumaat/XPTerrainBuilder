"""THE K LAW OVER A BASELINE (owner RULINGS 2026-12-09a (2), issue #2233 R4:
"Definitely need to fix anywhere we're breaking our runway curvature
limits").

The vertical-curve law (RULINGS 2026-09-06b law 1) is stated on
CONSECUTIVE ridge stations, about 12 m apart.  There its bound is tiny
(0.00039 of grade change at K = 305 m) and the solve holds a row only to
``[design] hard_tol_m`` after normalising it by its coefficients, so the
built change of grade could run ~8 x the K bound without a row reading
broken: KMSO 12/30 was built at 2.1 pp per 100 m against 0.33 and the
verify read 0 DEFECTs.  The same law stated over ``[design]
runway_curve_baseline_m`` (100 m) carries a bound eight times the
tolerance, so the tolerance can no longer hide a breach.

:func:`baseline_triples` is the ONE station picker the generator
(``constraints/runway_profile.runway_vertical_curve``) and the verify
reader (``verify/runway.runway_vertical_curve``) share: for every station
of a runway's profile sequence (``runway_profile.curve_stations``), the
station at least the baseline behind it and the one at least the
baseline ahead of it, measured ALONG the sequence.  In exact arithmetic
the 12 m rows imply these; the baseline rows only stop the tolerance
from accumulating.

THE K YIELDS TO THE PINS (thresholds are truth, §50 / RULINGS 2026-09-18d
(3)): a runway whose own consecutive hard pins (thresholds, §17 crossing
anchors, §38 seam pins) demand more change of grade over the baseline
than K allows (``runway_yield.RunwayCap.pin_bend``) cannot be built to K
between them.  :func:`baseline_yields` says so, and neither the generator
nor the verify states the baseline rows there: the runway keeps the
station rows, as before 12-09a, and the cap record publishes the bend
(``pin_bend_per_m``).  No census runway reads it (two-pin runways demand
no bend); the §50 crossing twins do.
"""
from __future__ import annotations

import bisect as _bisect
import typing as _t

__all__ = ["baseline_triples", "baseline_yields"]


def baseline_triples(stations: _t.Sequence[int],
                     dist: _t.Callable[[int, int], float],
                     baseline: float) -> list[tuple[int, int, int, float, float]]:
    """``(p, c, n, d1, d2)`` for every station ``c`` of ``stations`` with a
    station ``p`` at least ``baseline`` behind it and ``n`` at least
    ``baseline`` ahead (the nearest such each side), ``d1`` / ``d2`` the
    distances along the sequence.  Stations nearer an end than the
    baseline have no triple."""
    if len(stations) < 3 or not baseline > 0.0:
        return []
    cum = [0.0]
    for a, b in zip(stations, stations[1:], strict=False):
        cum.append(cum[-1] + dist(a, b))
    out: list[tuple[int, int, int, float, float]] = []
    for i, c in enumerate(stations):
        j = _bisect.bisect_right(cum, cum[i] - baseline) - 1
        k = _bisect.bisect_left(cum, cum[i] + baseline)
        if j < 0 or k >= len(stations):
            continue
        d1, d2 = cum[i] - cum[j], cum[k] - cum[i]
        if d1 > 0.0 and d2 > 0.0:
            out.append((stations[j], c, stations[k], d1, d2))
    return out


def baseline_yields(pin_bend: float | None, bound: float | None,
                    baseline: float) -> bool:
    """True where the runway's own hard pins demand more change of grade
    over ``baseline`` (``pin_bend`` per metre) than the K law's ``bound``
    at that baseline allows: the baseline rows are not stated or read
    there (module docstring)."""
    return bool(pin_bend) and bound is not None and pin_bend * baseline > bound
