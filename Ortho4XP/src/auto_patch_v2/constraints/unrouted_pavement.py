"""UNROUTED PAVEMENT FOLLOWS ITS LIDAR (owner RULINGS 2026-12-09m, #2418).

Owner, asked "Should pavement that no aircraft can use (no runway row, no
CIFP entry, no taxi route), where we have survey-grade lidar, follow the
lidar's own smoothed grade instead of taxiway limits?": "1. yes".  The
brief's rule: its LONGITUDINAL and TRANSVERSE grade caps yield.

THE CLASS.  An UNROUTED PAGE is an airside taxi-family page, junctions
excepted (every face of one source pavement, ``Face.ref`` up to ``#``) that

* is no runway (the runway family is excluded by role: a runway row or a
  CIFP runway is a runway-family face);
* no taxi route reaches: no edge of the apt.dat 1202 network runs within
  ``TOUCH_M`` of any face of the page — a route along its edge, across it
  or ending on it all count as reaching it.  A mapped OSM taxiway is NOT a
  route (it gives the page a centreline, ``classify/evidence.
  _osm_taxiways``, but no aircraft is routed over it);
* shares no edge with a routed taxi-family page (a shoulder along a
  route's pavement, a fillet at its junction: aircraft use them with it);
* holds no stand (an apt.dat 1300 startup location) and no rigid pad;
* is no deck: no vertex in a bridge window, no cut deck's at-grade plan
  (the lidar reads the deck or the road under it there).

An airport with no 1202 network has no unrouted page: the absence of a
route network is no evidence of where aircraft go.

Aprons are NOT in the class (census, #2418: an apron no 1202 edge reaches
is still where aircraft park — GA ramps carry no taxi route).

THE LAW.  Under a CREDIBLE ground-survey inset (``law.inset_class.
lidar_credible``; never on a degraded frame) such a page's longitudinal cap
yields to its lidar's own SMOOTHED grade: the steepest slope of the
ground's long-wave trend along the page's long axis (``geom/trend``, the
runway's and the taxi chain's own construction, over the same ``[design]
runway_profile_window_m``), plus ``[design] runway_yield_margin``, never
under the page's table cap nor over the 29ac pavement fallback (the road
cap); its TRANSVERSE cap likewise to the steepest smoothed cross-fall (the
trend of the DEM's cross-section slope along the page).  It rides on THE
ONE per-face cap record the solve, v2 verify and the census already read
(``PlanarMap.taxi_caps`` -> ``precedence.face_cap`` /
``taxi_cap_for``; sidecar ``taxi_yield_caps``; way tag
``o4_grade_law_cap_taxi_yield``), as the helicopter apron does
(``helipad_apron``), with ``ref`` ``unrouted:<page>`` — so the stretches,
the taxi trend's clamp and every pair row price the one value.  The joints
to routed pavement keep their own law: a pair is priced by the stricter of
its two faces.

THE TARGET.  A cap alone leaves the page where its other rows put it: the
taxi trend hands every vertex of a taxi face its CHAIN's value (one value
per cross-section, the chain's trend shifted through its runway contact),
so the KBIL page stood flat across and 0.3 m over its lidar along its
whole length.  An unrouted page's vertices take instead the page's own
smoothed ground at the vertex (:func:`unrouted_targets`: the trend of the
width-mean ground along the page, tilted by the trend of its cross-fall) —
still only the long-wave ground (08t (1)), never a per-vertex DEM pull —
and the network hold (``taxi_trend_cap.held_by_contacts``) still clips
them into every contact's reach.
"""
from __future__ import annotations

import dataclasses as _dc
import math as _math
import typing as _t

from ..geom.exact import hypot, sq
from ..geom.rotated_rect import rotated_rectangle
from ..geom.trend import Trend, trend_of
from ..law import Law
from ..law.inset_class import lidar_credible
from ..law.tables import is_rigid_role, pavement_fallback_cap, role_cap
from ..model.planar import PlanarMap, page_of
from .runway_profile import dem_degraded
from .runway_yield import TaxiYield

__all__ = ["unrouted_caps", "unrouted_targets"]

#: the record ``ref`` prefix that names an unrouted page's cap
REF_PREFIX = "unrouted:"
#: the taxi family's JUNCTION role is never unrouted: a junction is the
#: pavement where taxiways meet (or one a taxi centreline hosts, the §27
#: flip), aircraft use by its definition (census #2418: KATL's tunnel-deck
#: pages read as unrouted junctions on a pre-12-09d capture)
JUNCTION_ROLE = "junction"
#: a 1202 edge this near a face reaches its page (metres: the network's
#: nodes sit on pavement edges, never exactly on the planar map's ring)
TOUCH_M = 1.0


@_dc.dataclass(frozen=True)
class _PageGround:
    """The page's ground in its own frame: ``s`` along its long axis from
    ``origin``, ``t`` across it along ``normal``.  ``level`` is the trend
    of the width-mean DEM along ``s``, ``cross`` the trend of the DEM's
    cross-fall (dz/dt) and ``mid`` the trend of the sampled width's mean
    ``t`` — each the 1-D long-wave construction (``geom/trend``)."""

    origin: tuple[float, float]
    axis: tuple[float, float]
    normal: tuple[float, float]
    level: Trend
    cross: Trend | None
    mid: Trend | None

    def frame(self, xy: tuple[float, float]) -> tuple[float, float]:
        """``xy`` as ``(s, t)``."""
        dx, dy = xy[0] - self.origin[0], xy[1] - self.origin[1]
        return (dx * self.axis[0] + dy * self.axis[1],
                dx * self.normal[0] + dy * self.normal[1])

    def at(self, xy: tuple[float, float]) -> float | None:
        """The smoothed ground at ``xy``: the level at its station, tilted
        by the smoothed cross-fall about the width's middle."""
        s, t = self.frame(xy)
        s = min(max(s, self.level.s[0]), self.level.s[-1])
        z = self.level.at(s)
        if z is None:
            return None
        g = self.cross.at(s) if self.cross is not None else None
        m = self.mid.at(s) if self.mid is not None else None
        return z if g is None or m is None else z + g * (t - m)


@_dc.dataclass(frozen=True)
class _UnroutedPage:
    """One unrouted page under credible lidar: its faces, its ground, the
    steepest grade of that ground along it and the cap it is priced at."""

    page: str
    faces: tuple[int, ...]
    ground: _PageGround
    grade: float
    table: float
    cap: float
    #: the steepest smoothed CROSS-FALL, the table's transverse cap and the
    #: transverse cap the page is priced at
    grade_t: float = 0.0
    table_t: float = 0.0
    cap_t: float = 0.0

    @property
    def moves(self) -> bool:
        """Does the page's law move (either cap over its table)?"""
        return self.cap > self.table or self.cap_t > self.table_t


def _route_lines(airport: _t.Any) -> list:
    """The airport's taxi routes: every apt.dat 1202 edge as a line."""
    from shapely.geometry import LineString
    nodes = getattr(airport, "taxi_nodes", None) or {}
    return [LineString([nodes[e.a].xy, nodes[e.b].xy])
            for e in (getattr(airport, "taxi_edges", None) or ())
            if e.a in nodes and e.b in nodes and nodes[e.a].xy != nodes[e.b].xy]


def _routed_pages(pm: PlanarMap, airport: _t.Any, polys: _t.Mapping[int, _t.Any]) -> set[str]:
    """Every page a taxi route reaches (module docstring): a 1202 edge
    within :data:`TOUCH_M` of any face of it."""
    lines = _route_lines(airport)
    if not lines:
        return set()
    from shapely.strtree import STRtree
    fids = list(polys)
    tree = STRtree([polys[f] for f in fids])
    out: set[str] = set()
    for ln in lines:
        for j in tree.query(ln, predicate="dwithin", distance=TOUCH_M):
            out.add(page_of(pm.faces[fids[int(j)]].ref))
    return out


def _face_poly(pm: PlanarMap, fid: int):
    from shapely.geometry import Polygon
    f = pm.faces[fid]
    ring = [pm.vertices[v].xy for v in pm.ring_vertices(f.ring)]
    if len(ring) < 3:
        return None
    holes = [[pm.vertices[v].xy for v in pm.ring_vertices(h)] for h in f.holes]
    p = Polygon(ring, [h for h in holes if len(h) >= 3])
    return p if p.is_valid else p.buffer(0)


def _stand_pages(pm: PlanarMap, law: Law, airport: _t.Any,
                 polys: _t.Mapping[int, _t.Any]) -> set[str]:
    """Every page holding a stand (an apt.dat 1300 startup) or a rigid pad."""
    out = {page_of(f.ref) for f in pm.faces.values() if is_rigid_role(law, f.role)}
    stands = [tuple(s.xy) for s in (getattr(airport, "startups", None) or ())]
    if not stands or not polys:
        return out
    from shapely.geometry import Point
    from shapely.strtree import STRtree
    fids = list(polys)
    tree = STRtree([polys[f] for f in fids])
    for xy in stands:
        for j in tree.query(Point(xy), predicate="intersects"):
            out.add(page_of(pm.faces[fids[int(j)]].ref))
    return out


def _candidate_pages(pm: PlanarMap, law: Law, airport: _t.Any) -> dict[str, tuple[int, ...]]:
    """Page -> its faces, for every unrouted taxi-family page (the CLASS,
    no lidar test: the census reads it as well as the law)."""
    taxi = set(law.tables.precedence.taxi_family.members) - {JUNCTION_ROLE}
    by_page: dict[str, list[int]] = {}
    for fid, f in pm.faces.items():
        if f.role in taxi and getattr(f, "side", "airside") == "airside":
            by_page.setdefault(page_of(f.ref), []).append(fid)
    # an airport publishing NO taxi route network says nothing about where
    # aircraft go (census #2418: KPHX's pack has no 1202 rows, its every
    # taxiway would read unrouted)
    if not by_page or not _route_lines(airport):
        return {}
    polys = {f: p for f in pm.faces if (p := _face_poly(pm, f)) is not None and not p.is_empty}
    routed = _routed_pages(pm, airport, polys) & set(by_page)
    skip = (routed | _stand_pages(pm, law, airport, polys) | _hosted_pages(pm, routed)
            | _deck_pages(pm))
    return {p: tuple(sorted(fs)) for p, fs in sorted(by_page.items()) if p not in skip}


def _deck_pages(pm: PlanarMap) -> set[str]:
    """Every page with a vertex in a bridge window (``deck_anchor.
    deck_holes``) -- the lidar there reads the deck or the road under it,
    never the ground the page runs on -- and every cut deck's AT-GRADE plan
    (``planar/deck_span_cut.MARK``: the carried taxiway itself; census
    #2418, EGLL ``obj11750`` read 4.8 % off the road cut beneath it)."""
    from ..model.planar import DECK_AT_GRADE_MARK as MARK
    from .deck_anchor import blind, deck_holes
    out = {page_of(f.ref) for f in pm.faces.values() if f.ref.startswith(MARK)}
    holes = deck_holes(pm)
    if not holes:
        return out
    inside = blind(holes)
    return out | {page_of(f.ref) for f in pm.faces.values()
                  if any(inside(pm.vertices[v].xy) for v in pm.ring_vertices(f.ring))}


def _hosted_pages(pm: PlanarMap, routed: set[str]) -> set[str]:
    """Every page sharing an EDGE with a routed taxi-family page — the
    pavement a route's own pavement carries on (a shoulder along it, a
    fillet at its junction): aircraft use it with the routed page, so it
    keeps the taxi law.  A page touching only a runway, or a routed page
    at a corner, is not hosted."""
    out: set[str] = set()
    for e in pm.edges.values():
        if e.left_face is None or e.right_face is None:
            continue
        a = page_of(pm.faces[e.left_face].ref)
        b = page_of(pm.faces[e.right_face].ref)
        if a != b:
            if b in routed:
                out.add(a)
            if a in routed:
                out.add(b)
    return out


def _axis(poly) -> tuple[tuple[float, float], tuple[float, float], float, float]:
    """``(origin, unit, length, width)`` of ``poly``'s minimum rotated
    rectangle, the unit along its long side."""
    rect = list(rotated_rectangle(poly).exterior.coords)[:4]
    (x0, y0), (x1, y1), (x2, y2) = rect[0], rect[1], rect[2]
    a = hypot(x1 - x0, y1 - y0)
    b = hypot(x2 - x1, y2 - y1)
    if a >= b:
        u = ((x1 - x0) / a, (y1 - y0) / a) if a > 0 else (1.0, 0.0)
        return (x0, y0), u, a, b
    u = ((x2 - x1) / b, (y2 - y1) / b) if b > 0 else (1.0, 0.0)
    return (x1, y1), u, b, a


def _page_ground(poly, dem, step: float, window: float) -> _PageGround | None:
    """The page's ground (:class:`_PageGround`), sampled every ``step``
    along and across the page."""
    from shapely.geometry import Point
    from shapely.prepared import prep
    (ox, oy), (ux, uy), length, width = _axis(poly)
    nx, ny = -uy, ux
    # the rectangle's far side may lie either way of the long side
    c = poly.centroid
    if (c.x - ox) * nx + (c.y - oy) * ny < 0.0:
        nx, ny = -nx, -ny
    inside = prep(poly)
    ns = max(int(length // step), 1)
    nw = max(int(width // step), 1)
    level: list[tuple[float, float]] = []
    cross: list[tuple[float, float]] = []
    mid: list[tuple[float, float]] = []
    for i in range(ns + 1):
        s = length * i / ns
        row: list[tuple[float, float]] = []
        for j in range(nw + 1):
            t = width * j / nw
            x, y = ox + s * ux + t * nx, oy + s * uy + t * ny
            if inside.covers(Point(x, y)):
                z = dem.z(x, y)
                if z is not None and _math.isfinite(float(z)):
                    row.append((t, float(z)))
        if not row:
            continue
        tm = _math.fsum(t for t, _z in row) / len(row)
        zm = _math.fsum(z for _t, z in row) / len(row)
        level.append((s, zm))
        mid.append((s, tm))
        stt = _math.fsum(sq(t - tm) for t, _z in row)
        if len(row) >= 2 and stt > 0.0:
            cross.append((s, _math.fsum((t - tm) * (z - zm) for t, z in row) / stt))
    tr = trend_of(level, window)
    if tr is None:
        return None
    return _PageGround((ox, oy), (ux, uy), (nx, ny), tr, trend_of(cross, window),
                      trend_of(mid, window))


def _steepest(tr: Trend, step: float) -> float:
    """The steepest grade of ``tr`` between consecutive stations about
    ``step`` apart over its own span."""
    s0, s1 = tr.s[0], tr.s[-1]
    n = max(int((s1 - s0) // step), 1)
    h = (s1 - s0) / n
    g, prev = 0.0, tr.at(s0)
    for i in range(1, n + 1):
        z = tr.at(s0 + h * i)
        if prev is not None and z is not None and h > 0.0:
            g = max(g, abs(z - prev) / h)
        prev = z
    return g


def _widest(tr: Trend | None) -> float:
    """The steepest smoothed cross-fall: ``|tr|`` at its own stations."""
    if tr is None:
        return 0.0
    vals = [tr.at(q) for q in tr.s]
    return max((abs(v) for v in vals if v is not None), default=0.0)


_CACHE: dict[int, tuple[PlanarMap, tuple[_UnroutedPage, ...]]] = {}


def _unrouted_pages(pm: PlanarMap, law: Law, airport: _t.Any) -> tuple[_UnroutedPage, ...]:
    """Every unrouted page with a readable trend (module docstring); empty
    off credible lidar or on a degraded frame.  Cached per map."""
    hit = _CACHE.get(id(pm))
    if hit is not None and hit[0] is pm:
        return hit[1]
    out: list[_UnroutedPage] = []
    if airport is not None and not dem_degraded(airport) and lidar_credible(airport, law):
        d = law.tables.emit.design
        step = float(d.edge_grid_m)
        window = float(d.runway_profile_window_m)
        margin = float(d.runway_yield_margin)
        ceiling = pavement_fallback_cap(law)
        from shapely.ops import unary_union
        for page, fids in _candidate_pages(pm, law, airport).items():
            polys = [p for p in (_face_poly(pm, f) for f in fids) if p is not None]
            ground = _page_ground(unary_union(polys), airport.dem, step, window) \
                if polys else None
            f0 = pm.faces[fids[0]]
            rc = role_cap(law, f0.role, f0.code_number, f0.code_letter)
            if ground is None or rc is None:
                continue
            table, table_t = float(rc.longitudinal), float(rc.transverse)
            grade = _steepest(ground.level, step)
            grade_t = _widest(ground.cross)
            out.append(_UnroutedPage(page, fids, ground, grade, table,
                                    min(max(table, grade + margin), ceiling),
                                    grade_t, table_t,
                                    min(max(table_t, grade_t + margin), ceiling)))
    res = tuple(out)
    _CACHE.clear()
    _CACHE[id(pm)] = (pm, res)
    return res


def unrouted_caps(pm: PlanarMap, law: Law, airport: _t.Any) -> dict[int, TaxiYield]:
    """Face id -> its unrouted-page cap record, for every page whose lidar
    grade or cross-fall is steeper than its table cap (the record's
    ``transverse`` set only where the cross-fall is); empty (nothing
    built) elsewhere."""
    out: dict[int, TaxiYield] = {}
    for p in _unrouted_pages(pm, law, airport):
        if p.moves:
            for fid in p.faces:
                out[fid] = TaxiYield(fid, REF_PREFIX + p.page, p.cap, p.table, p.grade,
                                     p.cap_t if p.cap_t > p.table_t else None)
    return out


def unrouted_targets(pm: PlanarMap, law: Law, airport: _t.Any) -> dict[int, float]:
    """Vertex id -> its page's smoothed ground (:meth:`_PageGround.at`), for
    every vertex of a page :func:`unrouted_caps` prices: the TARGET the
    taxi trend hands it in place of its chain's (``constraints/
    taxi_trend``), so the page follows its lidar along AND across."""
    out: dict[int, float] = {}
    for p in _unrouted_pages(pm, law, airport):
        if not p.moves:
            continue
        for fid in p.faces:
            f = pm.faces[fid]
            for cyc in (f.ring, *f.holes):
                for v in pm.ring_vertices(cyc):
                    if v not in out and (z := p.ground.at(pm.vertices[v].xy)) is not None:
                        out[v] = float(z)
    return out
