"""§9a THE SEAT ON THE LOWEST CONTACT FEET (#2063 round 3; owner RULINGS
2026-11-13y (4)/(5)): the arithmetic one isolated share or group is seated
by, ``Z = max(median(r), max(r) - step_m)`` with ``r = surface - y``.

A MODEL leaf so both layers that seat by it read one implementation: the
pack stage's isolated seat (``airport/isolated_seat``, which decides WHICH
feet and whether the witnesses hold) and the seats read at publication on
the solved surface (``constraints/group_publish``), which may not import
``airport``.  No law constant lives here; nothing names an airport.
"""
from __future__ import annotations

import statistics
import typing as _t

__all__ = ["seat"]


def seat(readings: _t.Sequence[tuple[float, float, float, float]],
         step_m: float) -> "tuple[tuple[float, float, float, float], float, float]":
    """THE SEAT of one share over its lowest contact feet ``(lat, lon, y,
    surface z)``: ``(anchor foot, Z, median)``.  ``Z = max(median(r), max(r)
    - step_m)`` with ``r = z - y``; the anchor is the foot whose ``r`` is
    nearest ``Z`` (the highest-``r`` foot when the burial cap binds), ties
    to the lowest ``|y|`` then south-west — deterministic over a pack."""
    rs = [z - y for _la, _lo, y, z in readings]
    med = float(statistics.median(rs))
    zero = max(med, max(rs) - float(step_m))
    best = min(readings, key=lambda f: (round(abs(f[3] - f[2] - zero), 9),
                                        round(abs(f[2]), 6), f[0], f[1]))
    return best, zero, med
