"""A PACK-DECK TRENCH'S RAMP RUNS OUT ALONG EACH ROAD'S OWN LINE (#2396 E4;
owner 2026-12-08T22:44Z Q3: "As long as the ramp is following the road, it
could go through gates, so I think the 5% should be fine"; RULINGS
2026-12-08u (b): the roads the ramps run in are the ramps' own).

Where the pack's interior (``planar/pack_deck_trench``) runs on past the
plates shorter than the climb from the trench floor needs at ``[tunnel]
ramp_grade``, the ramp climbs from its TOE -- the outermost plate's outer
edge -- at that grade to the interior's far line, and on from where each
mapped at-grade road LEAVES the ramp (over the far line, or out of the
fan's side: the curved north ramp) along that road, straight or curved, in the
road's own width (``road_ways.ribbon_half_width_m``), on the road's own
long section (``geom/ramp_profile.runout_profile``: the design grade, never
steeper than ``[tunnel] ramp_max_grade``) until it meets the ground, the
road ends, ``[tunnel] max_ramp_length_m`` runs out, or it reaches the
airport's mapped pavement (airside is king).  A run that ends short of its
ground leaves a residual, named.

Every number is a law-table value; nothing here names a pack or an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

from shapely.geometry import LineString, Point
from shapely.ops import substring

from ..geom.ramp_profile import runout_profile

__all__ = ["runouts"]

#: the metres of a road read for that test
_LEAD_M = 10.0


@_dc.dataclass(frozen=True)
class _Runout:
    """One road's run-out: its ``way`` id, the ``strip`` it cuts (frame
    polygon), the road's own ``line`` from the far line, its long section
    ``profile`` ``[(s, z)]`` along that line, and the ``residual`` its end
    stands under its ground (0 where it met it)."""

    way: _t.Any
    strip: _t.Any
    line: LineString
    profile: tuple
    residual: float

    def z_at(self, x: float, y: float) -> float:
        """The run-out's level at ``(x, y)``: its long section at the
        point's station along its line; ``-inf`` off its strip."""
        if not self.strip.buffer(0.01).contains(Point(x, y)):
            return -math.inf
        s = self.line.project(Point(x, y))
        prof = self.profile
        for (s0, z0), (s1, z1) in zip(prof, prof[1:], strict=False):
            if s <= s1:
                return z0 if s1 <= s0 else z0 + (z1 - z0) * (s - s0) / (s1 - s0)
        return prof[-1][1]

    @property
    def length(self) -> float:
        return float(self.profile[-1][0])


def _outward(ln: LineString, s0: float, sign: float, region, axis, side: float) -> bool:
    """Do the road's first metres from ``s0`` (toward ``sign``) leave the
    ramp's ``region`` without turning back toward the plates?"""
    (ox, oy), u, _lo, _hi = axis
    a = ln.interpolate(s0)
    b = ln.interpolate(max(0.0, min(ln.length, s0 + sign * _LEAD_M)))
    d = math.hypot(b.x - a.x, b.y - a.y)
    return d > 1.0 and not region.contains(b) and \
        side * ((b.x - a.x) * u[0] + (b.y - a.y) * u[1]) >= 0.0


def _exit(ln: LineString, region, axis, side: float) -> "Point | None":
    """Where road ``ln`` leaves the ramp's ``region``: its crossing of the
    region's rim farthest out along the axis, or ``None``."""
    (ox, oy), u, _lo, _hi = axis
    x = ln.intersection(region.exterior)
    pts = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "Point" and not g.is_empty]
    return max(pts, key=lambda q: side * ((q.x - ox) * u[0] + (q.y - oy) * u[1]), default=None)


def runouts(region, axis, side: float, level, roads, dem_z, law, stop=None,
            step: float = 1.0) -> list[_Runout]:
    """The run-out of every mapped road (``(way id, LineString, half
    width)``) leaving the ramp's ``region`` outward (module doc), each from
    the ramp's ``level(x, y)`` where it leaves (straight out over the far
    line or out of the fan's side); ``stop(Point)`` is the airside it never
    enters."""
    tn = law.tables.structures.tunnel
    g, cap = float(tn.ramp_grade), float(tn.ramp_max_grade)
    reach = float(tn.max_ramp_length_m)
    out = []
    for way, ln, hw in roads:
        p = _exit(ln, region, axis, side)
        if p is None:
            continue
        s0 = ln.project(p)
        sign = next((sg for sg in (1.0, -1.0) if _outward(ln, s0, sg, region, axis, side)), None)
        if sign is None:
            continue
        room = (ln.length - s0) if sign > 0 else s0
        run = min(room, reach)
        if run < step:
            continue
        line = substring(ln, s0, s0 + sign * run) if sign > 0 else \
            LineString(list(substring(ln, s0 - run, s0).coords)[::-1])

        def dem_at(s: float, _l=line) -> float:
            q = _l.interpolate(s)
            return float(dem_z(q.x, q.y))
        top = float(level(p.x, p.y))
        if top >= dem_at(0.0) - 0.05:
            continue
        prof = runout_profile(top, dem_at, g, cap, line.length, step)
        if stop is not None:
            for k, (s, _z) in enumerate(prof):
                if k and stop(line.interpolate(s)):
                    prof = prof[:k]
                    break
        if len(prof) < 2:
            continue
        end = substring(line, 0.0, prof[-1][0])
        strip = end.buffer(hw, cap_style="flat")
        res = max(0.0, dem_at(prof[-1][0]) - prof[-1][1])
        out.append(_Runout(way, strip, end, tuple(prof), round(res, 3)))
    return out
