"""THE RSA CROSS-FALL (owner RULINGS 2026-12-11b (2), #2434): the ground
inside a runway END BOX falls ACROSS — from the extended centre line to the
box edge — at up to the RSA transverse cap (FAA AC 150/5300-13B §3.16.5 /
Table 3-6; ICAO the RESA's ``resa.transverse_max``), toward the real ground.

THE RIDGE.  ``planar/zones._runway_end_ridges`` cuts every runway's end band
along its extended centre line, so the box has vertices ON the centre line
(the ridge, ``|t| <= ridge_tol_m``) and a triangle never spans the box from
edge to edge — one plane across cannot fall both ways.  The ridge's first
station is the runway END EDGE at ``t = 0`` (``d = 0``).

THE ROW.  Every other station vertex ``v`` at ``(d, t)`` is read against the
ridge INTERPOLATED at its own station ``d`` (:func:`ridge_bracket`):
``|z_v − z_ridge(d)| <= cap(d)·|t|`` — the transverse law measured from the
centre line, one reading for the generator (``constraints/strips.
resa_transverse``) and the reader (``verify/strips.resa_transverse``).  The
ground datum (``[design] ground_datum``) pulls ``v`` toward the DEM, so where
the real ground falls away from the box the cross-fall is the steepest the
law allows and no steeper; where the ground follows the law it is the ground.
FAA's near zone also states a MINIMUM (Table 3-6, ``resa.transverse_near_
min``), a DRAINAGE fall: the generator holds the box edge at least that
grade BELOW the ridge unless the DEM itself climbs from the ridge's DEM by
the minimum or more there (:func:`ground_rises`) — on rising ground the cap
alone stands and the datum leads it toward the ground (a forced rise lifted
KBTV 19's edge 0.37 m further over its DEM, beside a taxiway band 1.4 m
under its own); the reader has no DEM and reads the cap only.  The
rows are TWO-WAY: the ridge is strip ground like the edge, and the runway
end edge it starts on is solved in an earlier stage (a one-way row's lag
did not settle in three rounds at KBTV 19, leaving the minimum unread).

THE CORNER CHORD YIELDS (:func:`cross_fall_governed`): a vertex laterally
OUTSIDE the end edge's span — where the §35 corner rule (RULINGS
2026-09-13q item 1) clamped its chord foot onto the runway's corner — is
priced by this law instead of a longitudinal chord over a mostly lateral
distance (which held KBIL's box near-flat); the ridge carries the end profile
and the rate, and the ring / transect pairs along its own line keep the
longitudinal law.  No airport is named (RULINGS 2026-10-05e)."""
from __future__ import annotations

import typing as _t

__all__ = ["resa_cross_cap", "ridge_tol_m",
           "ridge_bracket", "cross_fall_governed", "cross_fall_bounds", "ground_rises",
           "end_box_frame", "cross_fall_breaches",
           "CROSS_FALL_RULING", "CROSS_FALL_MIN_RULING"]

CROSS_FALL_RULING = ("rulesets.resa.transverse_max cross-fall from the centre line "
                     "(owner RULINGS 2026-12-11b (2))")
CROSS_FALL_MIN_RULING = ("rulesets.resa.transverse_near_min toward the real ground "
                         "(owner RULINGS 2026-12-11b (2); FAA Table 3-6)")

Terms = tuple[tuple[_t.Hashable, float], ...]


def resa_cross_cap(law, beyond: float, letter: str | None) -> float | None:
    """The RSA transverse CAP at ``beyond`` metres past the end: FAA's
    near-zone figure by letter inside ``end_skirt.near_zone_m``, the
    ruleset's ``resa.transverse_max`` beyond (and everywhere for ICAO)."""
    rs = law.ruleset
    near = rs.end_skirt.near_zone_m
    if near is not None and beyond <= near and rs.resa.transverse_near_max is not None:
        return rs.resa.transverse_near_max.value(None, letter)
    return rs.resa.transverse_max


def _resa_near_min(law, beyond: float, letter: str | None) -> float | None:
    """FAA Table 3-6's MINIMUM transverse grade inside the near zone
    (``resa.transverse_near_min``); ``None`` beyond it or where the
    ruleset states none."""
    rs = law.ruleset
    near = rs.end_skirt.near_zone_m
    if near is None or beyond > near or rs.resa.transverse_near_min is None:
        return None
    return rs.resa.transverse_near_min.value(None, letter)


def ridge_tol_m(law) -> float:
    """How far off the centre line a station still reads as the ridge: two
    identity spacings (the generator and the census fit the axis in frames
    a few centimetres apart)."""
    return 2.0 * float(law.tables.emit.identity.min_distinct_spacing_m)


def _ridge_profile(stations: _t.Iterable[tuple[_t.Hashable, float, float]],
                  end_foot: Terms | None, tol: float) -> list[tuple[float, Terms]]:
    """The RIDGE of one end box: ``[(d, terms)]`` by distance beyond the
    end — the end edge's own point at ``t = 0`` (``end_foot``, the terms
    interpolating it) at ``d = 0``, then every station ``(key, d, t)``
    within ``tol`` of the centre line."""
    out = [(0.0, end_foot)] if end_foot else []
    out.extend((d, ((key, 1.0),)) for key, d, t in stations if abs(t) <= tol)
    out.sort(key=lambda r: r[0])
    return out


def ridge_bracket(ridge: _t.Sequence[tuple[float, Terms]], d: float) -> Terms | None:
    """The ridge interpolated at station ``d`` (terms summing to one), or
    ``None`` outside its stations — there the corner chord keeps the law."""
    for (d0, t0), (d1, t1) in zip(ridge, ridge[1:], strict=False):
        if d0 <= d <= d1:
            w = 0.0 if d1 - d0 < 1e-9 else (d - d0) / (d1 - d0)
            acc: dict = {}
            for terms, c in ((t0, 1.0 - w), (t1, w)):
                for k, a in terms:
                    acc[k] = acc.get(k, 0.0) + a * c
            return tuple((k, a) for k, a in acc.items() if a != 0.0)
    return None


def cross_fall_governed(stations: _t.Iterable[tuple[_t.Hashable, float, float]],
                        ridge: _t.Sequence[tuple[float, Terms]], span: tuple[float, float],
                        tol: float) -> set:
    """The station keys the cross-fall governs INSTEAD OF the corner chord:
    laterally outside the end edge's ``span`` (its ``(t_min, t_max)``) by
    more than ``tol``, with the ridge bracketing their station."""
    lo, hi = span
    return {key for key, d, t in stations
            if (t < lo - tol or t > hi + tol) and ridge_bracket(ridge, d) is not None}


def cross_fall_bounds(law, d: float, t: float, letter: str | None, q: float,
                      rises: bool | None = None) -> tuple[float | None, float | None] | None:
    """``(lo, hi)`` on ``z_v − z_ridge(d)`` for a station at ``(d, t)``:
    ``±cap·|t|`` (plus the reader's noise ``q``); with ``rises`` given (the
    real ground's side, the generator's reading) the near-zone minimum
    holds the grade at least ``min·|t|`` that way.  ``None`` with no cap."""
    cap = resa_cross_cap(law, d, letter)
    if not cap:
        return None
    a = abs(t)
    lo, hi = -cap * a - q, cap * a + q
    mn = _resa_near_min(law, d, letter) if rises is not None else None
    if mn:
        mn = min(mn, cap)
        if rises:
            lo = mn * a - q
        else:
            hi = -mn * a + q
    return lo, hi


def ground_rises(law, d: float, t: float, letter: str | None, dem_v: float,
                 dem_ridge: float) -> bool:
    """The real ground's side at a station: True where the DEM climbs from
    the ridge's DEM to ``v``'s at least the near-zone minimum grade (the
    box rises toward it); False — fall away, the RSA's drainage — where it
    falls, stays flat or climbs less."""
    mn = _resa_near_min(law, d, letter) or 0.0
    return dem_v - dem_ridge >= mn * abs(t)


def end_box_frame(stations: _t.Mapping[_t.Hashable, tuple[float, float]],
                  end_edges: _t.Iterable[tuple[_t.Hashable, float, _t.Hashable, float]],
                  tol: float) -> tuple[list[tuple[float, Terms]], tuple[float, float]]:
    """``(ridge, span)`` of one end box, ONE reading for the generator and
    both readers: ``stations`` ``{key: (d, t)}``; ``end_edges`` the runway
    end edge's pieces ``(key_a, t_a, key_b, t_b)`` — the ridge starts on
    the first that spans ``t = 0`` (its two keys interpolated), the span is
    their lateral extent."""
    foot = None
    ts: list[float] = []
    for ka, ta, kb, tb in end_edges:
        ts += [ta, tb]
        if foot is None and ta != tb and min(ta, tb) <= 0.0 <= max(ta, tb):
            tau = -ta / (tb - ta)
            foot = tuple((k, c) for k, c in ((ka, 1.0 - tau), (kb, tau)) if c != 0.0)
    ridge = _ridge_profile([(k, d, t) for k, (d, t) in stations.items()], foot, tol)
    return ridge, ((min(ts), max(ts)) if ts else (0.0, 0.0))


def cross_fall_breaches(law, stations: _t.Mapping[_t.Hashable, tuple[float, float]],
                        ridge: _t.Sequence[tuple[float, Terms]],
                        z: _t.Mapping[_t.Hashable, float], letter: str | None, q: float,
                        tol: float) -> list[tuple[_t.Hashable, float, float, float, float]]:
    """The READERS' cross-fall: ``(key, d, t, dz, cap_dz)`` for every
    station off the ridge whose ``dz = z − z_ridge(d)`` leaves
    ``±(cap·|t| + q)`` — the cap only (a reader has no DEM side)."""
    out = []
    if len(ridge) < 2:
        return out
    for k, (d, t) in stations.items():
        if abs(t) <= tol:
            continue
        br = ridge_bracket(ridge, d)
        got = None if br is None else cross_fall_bounds(law, d, t, letter, q)
        if got is None:
            continue
        dz = z[k] - sum(c * z[j] for j, c in br)
        if not got[0] <= dz <= got[1]:
            out.append((k, d, t, dz, got[1] - q))
    return out
