"""``airside_no_step`` (RULINGS 2026-08-27, 2026-09-04o) over the emitted
rings: §1.1 the PUBLISHED pairs (``airside_no_step_edges``: the route
pairs the solver bound, each priced at its published ``budget_m`` over
its published ROUTE ``dist_m`` — the reader prices the population it is
handed and never re-derives a chord; plus the pad contact↔pavement
list, 04r) at
budget + the worse endpoint's instrument envelope (the v1
``_check_published_law_edges``) and §1.2 the rate of change along every
airside ring sequence (wrap triples included) at the shape's rate
(``tables.airside_rate_per_m``: a taxi-family shape its letter's curve,
audit row 2; every other ring ``strip.arc_rate``) with
the rate reader's blind spot ``q·(1/dp + 1/dn)`` (``_rate_reader_blind_spot``,
``q`` = the coarse quantum)."""
from __future__ import annotations

import math

from ..constraints.no_step import turn_cos
from ..constraints.routes import route_roles
from ..law.tables import airside_rate_per_m
from .frame import Patch, Row, noise_m, row
from .steps import joint_index

__all__ = ["no_step_direct", "no_step_rate", "rate_breaches", "rate_excess_m"]


def no_step_direct(p: Patch) -> list[Row]:
    law = p.law
    tol = law.tables.emit.identity.min_distinct_spacing_m
    cell = max(1.0, tol * 2.0)
    grid: dict[tuple[int, int], list[int]] = {}
    role_of: dict[int, str] = {}
    for sh in p.shapes:
        for vid in sh.ids:
            role_of.setdefault(vid, sh.role)
    for vid, (x, y) in p.xy.items():
        grid.setdefault((int(x // cell), int(y // cell)), []).append(vid)

    def find(x: float, y: float) -> int | None:
        best = None
        cx, cy = int(x // cell), int(y // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for vid in grid.get((cx + dx, cy + dy), ()):
                    px, py = p.xy[vid]
                    d = math.hypot(px - x, py - y)
                    if d <= tol and (best is None or d < best[0]):
                        best = (d, vid)
        return None if best is None else best[1]

    out: list[Row] = []
    for rec in [*(p.publication.get("airside_no_step_edges") or []),
                *(p.publication.get("pad_pavement_no_step_edges") or [])]:
        ax, ay = p.to_m(float(rec["a"][0]), float(rec["a"][1]))
        bx, by = p.to_m(float(rec["b"][0]), float(rec["b"][1]))
        ka, kb = find(ax, ay), find(bx, by)
        if ka is None or kb is None:
            continue
        budget = float(rec["budget_m"])
        dz = abs(p.z[kb] - p.z[ka])
        ra, rb = role_of.get(ka, "?"), role_of.get(kb, "?")
        noise = max(noise_m(law, r) for r in (ra, rb) if r != "?") \
            if (ra != "?" or rb != "?") else law.tables.emit.instrument.rounding_noise_m
        if dz - budget <= noise:
            continue
        # the published ROUTE distance prices the grade (04o; the pad
        # contact pairs carry it too, 04r); a record without one is a
        # foreign sidecar and falls back to the chord
        dist = float(rec.get("dist_m") or math.hypot(bx - ax, by - ay))
        # an endpoint no shape names (measured HECA: a pad pair's endpoint
        # on a face the graded surface carries without a shape role) is
        # priced on the airside side, never a KeyError in the reader
        sides = [p.side(r) for r in (ra, rb) if r != "?"]
        out.append(row("airside_no_step", (ra, rb),
                       "airside" if sides and all(sd == "airside" for sd in sides) else "mixed",
                       dz, 100 * dz / dist if dist > 1e-9 else 0.0,
                       100 * budget / dist if dist > 1e-9 else None, dist,
                       (ax, ay), (bx, by), ka, kb))
    return out


def rate_breaches(pts, zs, closed: bool, rate: float, q: float, floor: float = 0.0):
    """``[(k_prev, k, k_next, change, allowed, dp, dn)]`` over a chain.

    ``floor`` is the grade materiality (``emit.materiality.grade``, the
    2026-08-02 0.01 pp floor, as ``verify/pads.py`` applies it): a grade
    change over the allowance and the reader's blind spot by less than
    it is PASS-with-residual, never a row."""
    idx = list(range(len(pts)))
    if closed:
        idx = idx + [0, 1]
    s = [0.0]
    for k in range(1, len(idx)):
        (xa, ya), (xb, yb) = pts[idx[k - 1]], pts[idx[k]]
        s.append(s[-1] + math.hypot(xb - xa, yb - ya))
    out = []
    for k in range(1, len(idx) - 1):
        a, b, c = idx[k - 1], idx[k], idx[k + 1]
        if len({a, b, c}) < 3:
            continue
        dp, dn = s[k] - s[k - 1], s[k + 1] - s[k]
        if dp < 1e-6 or dn < 1e-6:
            continue
        change = abs((zs[c] - zs[b]) / dn - (zs[b] - zs[a]) / dp)
        r = rate(turn_cos(pts[idx[k - 1]], pts[idx[k]], pts[idx[k + 1]])) \
            if callable(rate) else rate
        allowed = r * 0.5 * (dp + dn)
        if change - allowed <= q * (1.0 / dp + 1.0 / dn) + floor:
            continue
        out.append((a, b, c, change, allowed, dp, dn))
    return out


def rate_excess_m(change: float, allowed: float, dp: float, dn: float) -> float:
    """How far a :func:`rate_breaches` row's MIDDLE station stands off the
    lawful profile (metres): a grade change ``c`` puts it ``c dp dn /
    (dp + dn)`` off the chord of the outer two, less what the allowance puts
    there.  Never the height between the outer stations: the lawful slope
    they stand on is no fault."""
    return (change - allowed) * dp * dn / (dp + dn)


def no_step_rate(p: Patch) -> list[Row]:
    law = p.law
    q = law.tables.emit.instrument.coarse_noise_m
    floor = law.tables.emit.materiality.grade
    roles = route_roles(law)
    joints = joint_index(p)      # a triple across a declared joint reads the step, not a rate (07g)
    out: list[Row] = []
    seen: set = set()
    for sh in p.shapes:
        if sh.role not in roles or len(sh.ids) < 3:
            continue
        # RULINGS 2026-10-26n: a steep runway's ring reads its yielded curve
        yk = p.runway_curve_k(sh.ref) if sh.role in ("runway", "runway_crossing") else None

        def rate(tc, _r=sh.role, _l=sh.code_letter, _k=yk):
            return airside_rate_per_m(law, _r, _l, tc, yield_k_m=_k)
        for a, b, c, change, allowed, dp, dn in rate_breaches(sh.xy, sh.z, True, rate, q, floor):
            if joints and (joints.allowance(sh.xy[a], sh.xy[b]) > 0.0
                           or joints.allowance(sh.xy[b], sh.xy[c]) > 0.0):
                continue
            site = tuple(sorted((round(sh.xy[a][0], 3), round(sh.xy[a][1], 3),
                                 round(sh.xy[b][0], 3), round(sh.xy[b][1], 3),
                                 round(sh.xy[c][0], 3), round(sh.xy[c][1], 3))))
            if site in seen:
                continue
            seen.add(site)
            out.append(row("airside_no_step", (sh.role, sh.role), p.side(sh.role),
                           abs(sh.z[c] - sh.z[a]), 100 * change, None,
                           0.5 * (dp + dn), sh.xy[a], sh.xy[c], sh.key, sh.key))
    return out
