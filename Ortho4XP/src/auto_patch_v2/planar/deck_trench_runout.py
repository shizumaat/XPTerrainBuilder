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
road's own width (``road_ways.ribbon_half_width_m``), straight up at that
grade (never ``geom/ramp_profile``'s profile, which closes on ground that
itself climbs, at twice the grade) until it meets the ground.  Where the
mapped way ends first it goes on along every way joined there, its straight
line with none (``road_bridge_clear.approaches``; RULINGS 2026-11-19s (3a)).
It stops short only where ``[tunnel] max_ramp_length_m`` runs out or it
reaches the airport's mapped pavement (airside is king), and then leaves a
residual, named.

Every number is a law-table value; nothing here names a pack or an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import functools as _ft
import math
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import substring

from .road_bridge_clear import approaches

__all__ = ["runouts"]

#: the metres of a road read for that test
_LEAD_M = 10.0
#: a run-out this near its ground has met it
_MEET_M = 0.05


@_dc.dataclass(frozen=True)
class _Runout:
    """One road's run-out: its ``way`` id, the ``strip`` it cuts (frame
    polygon), the road's own ``line`` from the far line, its long section
    ``profile`` ``[(s, z)]`` along that line, the ``residual`` its end
    stands under its ground (0 where it met it), its ``grade`` and the two road
    widths a shorter way round a corner is looked for over (``reach``)."""

    way: _t.Any
    strip: _t.Any
    line: LineString
    profile: tuple
    residual: float
    grade: float
    reach: float

    def z_at(self, x: float, y: float) -> float:
        """The run-out's level at ``(x, y)``: its long section at the
        point's station along its line; ``-inf`` off its strip."""
        if not self.strip.buffer(0.01).contains(Point(x, y)):
            return -math.inf
        st, xy, z = self._stations
        return min(float(np.interp(self.line.project(Point(x, y)), st, z)),
                   _shortest(xy, z, (x, y), self.grade, self.reach))

    @_ft.cached_property
    def _stations(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Every station of the long section, its point and its level."""
        st, z = np.array(self.profile).T
        return st, shapely.get_coordinates(shapely.line_interpolate_point(self.line, st)), z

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


def _shortest(xy: np.ndarray, z: np.ndarray, at, g: float, reach: float) -> float:
    """The level at ``at`` by the shortest way: ``g`` up from the lowest of the
    points ``xy`` within ``reach``, at ``z``.  Round a corner no edge of the road
    jumps from the one leg's level to the next one's."""
    off = np.hypot(*(np.asarray(xy) - at).T)
    return float((np.asarray(z) + g * off)[off <= reach].min(initial=math.inf))


def _climb(line: LineString, top: float, g: float, reach: float, dem_z, step: float,
           stop) -> tuple[list[tuple[float, float]], bool]:
    """The run-out's long section ``[(s, z)]`` along ``line`` from ``top`` at
    grade ``g``, never over its ground, and whether it is done: it met the
    ground, or the next step stands where ``stop`` says."""
    prof, xy = [(0.0, top)], [line.coords[0][:2]]
    while (s := prof[-1][0]) < line.length - 1e-6:
        s = min(line.length, s + step)
        q = line.interpolate(s)
        if stop is not None and stop(q):
            return prof, True
        ground = float(dem_z(q.x, q.y))
        level = _shortest(xy, [z for _s, z in prof], (q.x, q.y), g, reach)
        prof.append((s, min(level, ground)))
        xy.append((q.x, q.y))
        if ground - prof[-1][1] <= _MEET_M:
            return prof, True
    return prof, False


def _paths(line: LineString, lines, reach: float, done: _t.Callable) -> list[LineString]:
    """``line``, or where it is not ``done`` the lines that go on from its end
    along each of ``lines`` joined there, up to ``reach`` metres in all."""
    out, todo = [], [line]
    while todo:
        ln = todo.pop()
        if ln.length >= reach - 1e-6 or done(ln):
            out.append(ln)
            continue
        on = ln.buffer(0.1)     # (the way it runs on, and a second feed's copy)
        ahead = [q for q in lines
                 if q.intersection(on).length < 0.5 * min(q.length, ln.length)]
        todo += [LineString([*ln.coords, *leg.coords[1:]])
                 for leg in approaches(ln, -1, ahead, reach - ln.length)]
    return out


def runouts(region, axis, side: float, level, roads, dem_z, law, stop=None,
            step: float = 1.0) -> list[_Runout]:
    """The run-out of every mapped road (``(way id, LineString, half
    width)``) leaving the ramp's ``region`` outward (module doc), each from
    the ramp's ``level(x, y)`` where it leaves (straight out over the far
    line or out of the fan's side); ``stop(Point)`` is the airside it never
    enters."""
    tn = law.tables.structures.tunnel
    g, reach = float(tn.ramp_grade), float(tn.max_ramp_length_m)
    lines = [ln for _w, ln, _hw in roads]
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

        top = float(level(p.x, p.y))
        if top >= float(dem_z(p.x, p.y)) - _MEET_M:
            continue
        for path in _paths(line, lines, reach,
                           lambda q, z=top, r=4.0 * hw: _climb(q, z, g, r, dem_z, step, stop)[1]):
            prof, _done = _climb(path, top, g, 4.0 * hw, dem_z, step, stop)
            if len(prof) < 2:
                continue
            end = substring(path, 0.0, prof[-1][0])
            x, y = end.coords[-1]
            out.append(_Runout(way, end.buffer(hw, cap_style="flat"), end, tuple(prof),
                               round(max(0.0, float(dem_z(x, y)) - prof[-1][1]), 3), g, 4.0 * hw))
    return out
