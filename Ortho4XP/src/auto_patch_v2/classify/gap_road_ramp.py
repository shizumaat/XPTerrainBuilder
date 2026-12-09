"""A DECLARED GAP-TERRACE STEP NEVER CROSSES A MAPPED ROAD (owner RULINGS
2026-12-09p; R-roadknife of ``docs/specs/heca-road-step-review-20261209.md``
§4.4 and §10; RULINGS 2026-10-14c (5) read inside a gap piece).

``classify/gap_terrace`` cuts a gap piece into level groups by its standing
neighbours' levels alone and puts a KNIFE (a declared step) between two
parts of different groups.  A mapped road drawn over the piece has no
ribbon and no rows (``classify/lot_roads``: a road inside a lot is the lot),
so the knife falls wherever the stations put it, across the road too (HECA
T3: 1.8-4.7 m steps on six service roads, lhecarev M4).

THE RULE.  Where a road's drawn line crosses a knife between two groups, its
CORRIDOR (the road's ribbon half-width either side of the line) is a part
of its own -- a RAMP -- running from just inside the upper part, over the
knife, along the road into the lower part for ``|dz| / cap`` plus one lane
(``cap`` the piece's own longitudinal cap, the road cap; ``dz`` the two
groups' levels at the crossing, each its nearest station's).  The ramp is
WELDED to the parts at its two ends (no knife: the road runs on without a
step) and knifed along its sides (the step stands beside the road).  The
ramp's own pavement ceiling grades it; where it reaches the piece rim it
follows the ring it meets there (its group is :data:`RAMP_GROUP`: every
station is its own, ``pipeline/late_stage.cut_classification``).

PURE GEOMETRY, ONE derivation site: ``(candidates, roads, stations) ->
(candidates less the ramps, the ramps, the weld zones)``."""
from __future__ import annotations

import math
import typing as _t

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Polygon
from shapely.ops import substring
from shapely.strtree import STRtree

from ..geom.parts import line_parts
from .evidence import polygon_parts

__all__ = ["RAMP_GROUP", "road_ramps"]

#: the group of a road ramp: it belongs to no level group (every station
#: of the piece is its own)
RAMP_GROUP = -1


def _cap_segment(axis: LineString, at_end: bool, hw: float) -> LineString:
    """The corridor's flat end across the road at one end of ``axis``."""
    n = axis.length
    s = n if at_end else 0.0
    p = axis.interpolate(s)
    q = axis.interpolate(max(0.0, s - 0.5) if at_end else min(n, 0.5))
    dx, dy = (p.x - q.x, p.y - q.y) if at_end else (q.x - p.x, q.y - p.y)
    d = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / d * hw, dx / d * hw
    return LineString([(p.x - nx, p.y - ny), (p.x + nx, p.y + ny)])


class _Levels:
    """A group's level at a point: its nearest station's -- a forecourt
    group's (RULINGS 2026-12-09o) its kerb's highest, the level the solve
    holds the forecourt at (``kerb``: ``{group: kerb ring names}``)."""

    def __init__(self, stations, grp: np.ndarray, kerb=None) -> None:
        self._z = np.array([s.z for s in stations], dtype=float)
        self._kerb = {g: max(s.z for s in stations if s.ring in names)
                      for g, names in (kerb or {}).items()
                      if any(s.ring in names for s in stations)}
        xy = np.array([s.xy for s in stations], dtype=float).reshape(-1, 2)
        self._by = {}
        for g in sorted(set(grp.tolist())):
            idx = np.flatnonzero(grp == g)
            self._by[g] = (idx, cKDTree(xy[idx]))

    def at(self, g: int, xy) -> float | None:
        if g in self._kerb:
            return self._kerb[g]
        if g not in self._by:
            return None
        idx, tree = self._by[g]
        return float(self._z[idx[int(tree.query(xy)[1])]])


def _knife_lines(cands, shared, grid: float) -> list:
    """``(gi, qi, gj, qj, line)`` for every two candidates of different
    groups that share a boundary (the knives the cut will draw)."""
    out = []
    for i, (gi, qi) in enumerate(cands):
        for gj, qj in cands[i + 1:]:
            if gi != gj and (x := shared(qi, qj, 2.0 * grid)) is not None:
                out.append((gi, qi, gj, qj, x))
    return out


def _crossing(line: LineString, X, lo: Polygon, z_up: float, z_lo: float,
              lead: float, grid: float) -> tuple:
    """``(s at X, direction to the lower part along the line, z_up, z_lo)``."""
    sX = line.project(X)
    probe = lead + grid
    fwd = line.interpolate(min(line.length, sX + probe))
    back = line.interpolate(max(0.0, sX - probe))
    return sX, (1.0 if lo.distance(fwd) <= lo.distance(back) else -1.0), z_up, z_lo


def _chains(xs: list[tuple], cap: float, lead: float, lane: float) -> list[tuple]:
    """``[(s from, s to, first crossing s)]``: the road's crossings whose
    ramps meet merged into ONE ramp each (a sliver group between two knives
    is crossed by one ramp, never two); one way down runs from ``lead``
    before its top crossing for its whole drop at the cap plus a lane."""
    def span(c):
        sX, d, zu, zl = c
        a, b = sX - d * lead, sX + d * ((zu - zl) / cap + lane)
        return min(a, b), max(a, b)
    out: list[tuple] = []
    for c in sorted(xs, key=lambda c: span(c)[0]):
        lo, hi = span(c)
        if out and lo <= out[-1][1] + 2.0 * lead:
            out[-1] = (out[-1][0], max(out[-1][1], hi), out[-1][2] + [c])
        else:
            out.append((lo, hi, [c]))
    res = []
    for lo, hi, cs in out:
        ds = {c[1] for c in cs}
        if len(ds) == 1:
            d = ds.pop()
            top = min(cs, key=lambda c: d * c[0])
            drop = max(c[2] for c in cs) - min(c[3] for c in cs)
            if d > 0:
                hi = max(hi, top[0] + drop / cap + lane)
            else:
                lo = min(lo, top[0] - drop / cap - lane)
        res.append((lo, hi, cs[0][0]))
    return res


def road_ramps(cands: list[tuple[int, Polygon]],
               roads: _t.Sequence[tuple[LineString, float]],
               stations: _t.Sequence[_t.Any], grp: np.ndarray, cap: float,
               knife: float, lane: float, grid: float, shared: _t.Callable,
               kerb: dict | None = None) -> tuple[list[tuple[int, Polygon]], list[Polygon], _t.Any]:
    """``(candidates less the ramps, ramps, weld zones or None)`` for the
    ``(group, polygon)`` candidates of one piece and the mapped ``roads``
    (``(centreline, ribbon half-width)``) over it (module docstring);
    ``shared`` the cut's own shared-boundary reader; ``kerb`` ``{group:
    kerb ring names}`` of the forecourt groups (``classify/gap_forecourt``)."""
    if len({g for g, _q in cands}) < 2 or not roads or cap <= 0.0:
        return cands, [], None
    pairs = _knife_lines(cands, shared, grid)
    if not pairs:
        return cands, [], None
    lv = _Levels(stations, grp, kerb)
    nears = [x.buffer(grid) for *_p, x in pairs]
    ptree = STRtree(nears)
    # the candidates meet within the snap; closed, the corridor is ONE part
    # across the seam it crosses
    piece = shapely.union_all([q for _g, q in cands]).buffer(grid).buffer(-grid)
    lead = 0.5 * knife + 2.0 * grid
    ramps: list[Polygon] = []
    welds: list = []
    taken = Polygon()
    for line, hw in roads:
        if not line.intersects(piece):
            continue
        xs = []
        for k in sorted(ptree.query(line, predicate="intersects").tolist()):
            gi, qi, gj, qj, _x = pairs[k]
            for seg in line_parts(line.intersection(nears[k])):
                X = seg.interpolate(0.5, normalized=True)
                zi, zj = lv.at(gi, (X.x, X.y)), lv.at(gj, (X.x, X.y))
                if taken.contains(X) or zi is None or zj is None:
                    continue
                xs.append(_crossing(line, X, qj if zj < zi else qi, max(zi, zj),
                                    min(zi, zj), lead, grid))
        for lo, hi, s0 in _chains(xs, cap, lead, lane):
            axis = substring(line, max(0.0, lo), min(line.length, hi))
            if not isinstance(axis, LineString) or axis.length <= lane:
                continue
            X = line.interpolate(s0)
            C = axis.buffer(hw, cap_style="flat").intersection(piece).difference(taken)
            keep = sorted((p for p in polygon_parts(shapely.set_precision(C, grid))
                           if p.distance(X) <= grid), key=lambda p: -p.area)
            if not keep:
                continue
            ramps.append(keep[0])
            taken = shapely.union_all([taken, keep[0]])
            welds.extend(_cap_segment(axis, e, 1.2 * hw).buffer(lead) for e in (False, True))
    if not ramps:
        return cands, [], None
    out: list[tuple[int, Polygon]] = []
    for g, q in cands:
        out.extend((g, p) for p in polygon_parts(shapely.set_precision(q.difference(taken), grid)))
    return out, ramps, shapely.union_all(welds)
