"""THE TWO SIDES OF A RETAINING WALL (issue #1633 round 3; owner RULINGS
2026-10-28t Q268 / Q269 (a), 2026-10-15a (2) "the wall is the step").

A pack wall that retains its own height is the step between two levels, and
nothing on one level is ever answered, merged or graded from the other.
This module is the ONE reading of a retaining wall's two sides that every
reader shares:

* :func:`_wall_faces` — the wall's two long faces: its footprint ring split
  at its two END edges (the pair of short edges that halves the ring);
* :class:`WallSides` — per stretch that holds ground: the footprint, the
  ground each side is read from, the upper and the lower face and the lidar
  ``smear`` (``max(3 m, h)``: ``constraints/wall_zone``);
* :func:`sides_on_ground` — the two sides of the walls, each side's level
  read off the ground that lies there (owner 2026-12-23);
* :func:`_far_side_cut` — a page cut back at the wall it overhangs;
* :func:`split_at_walls` — a line split at the footprints, the runs inside
  dropped (2120-WF3 W-B: a mapped way has no ground inside a retaining
  piece; ``airport/road_profile``);
* :func:`crosses_wall` — a segment touches a footprint (a way never answers
  a vertex across the wall; two ways across it are never one carriageway)."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import substring, unary_union

from ..geom.parts import polygon_parts_with_area
from ..geom.rotated_rect import rectangle_axes
from ..model.wall_reach import wall_reach_m, wall_smear_m

__all__ = ["WallComponent", "WallSides", "split_at_walls", "crosses_wall",
           "SideGround", "sides_on_ground",
           "ramps_between", "short_of_walls", "upper_ground"]


@_dc.dataclass(frozen=True)
class WallComponent:
    """One wall of a pack: its footprint pieces (frame xy), its solid height
    and its source."""

    pieces: tuple
    height_m: float
    resource: str
    comp: int
    #: the wall's extent ABOVE its object's zero (its top as seated)
    top_y: float | None = None
    #: the ABSOLUTE elevation of the object's zero as it sits
    seat_z: float | None = None


@_dc.dataclass(frozen=True)
class WallSides:
    """One retaining piece read as two levels (module doc)."""

    poly: Polygon
    #: the height it retains
    height_m: float
    #: how far the lidar smears its step on either side: ``max(3 m, h)``
    smear: float
    #: the band ``smear`` wide beside the upper / the lower face
    upper: _t.Any
    lower: _t.Any
    resource: str = ""
    #: the footprint shrunk by the identity grid's half metre (at most a
    #: quarter of its width): a segment ACROSS the wall reaches it, a kerb
    #: vertex standing on the face (snapped a little in) does not
    core: _t.Any = None
    #: the UPPER face line (``_wall_faces``), outward on its right
    upper_face: _t.Any = None


def _wall_faces(poly: Polygon) -> tuple[LineString, LineString] | None:
    """The two long faces of a thin footprint: its ring split at the pair
    of edges no longer than a few widths that halves it best (the ends),
    each face oriented with the footprint on its LEFT.  ``None`` for a
    footprint with no such pair (not thin)."""
    if poly is None or poly.is_empty or poly.geom_type != "Polygon" or poly.length <= 0:
        return None
    g = orient(poly, 1.0)
    cs = list(g.exterior.coords)[:-1]
    n = len(cs)
    if n < 4:
        return None
    wide = 2.0 * g.area / g.length
    lens = [math.dist(cs[i], cs[(i + 1) % n]) for i in range(n)]
    short = [i for i in range(n) if lens[i] <= max(3.0 * wide, wide + 2.0)]
    total = sum(lens)
    best = None
    for a in range(len(short)):
        for b in range(a + 1, len(short)):
            i, j = short[a], short[b]
            if j - i < 2 or (i + n) - j < 2:
                continue
            c1 = sum(lens[i + 1:j])
            c2 = total - c1 - lens[i] - lens[j]
            score = abs(c1 - c2) + lens[i] + lens[j]
            if best is None or score < best[0]:
                best = (score, i, j)
    if best is None:
        return None
    _s, i, j = best
    one = [cs[k % n] for k in range(i + 1, j + 1)]
    two = [cs[k % n] for k in range(j + 1, i + n + 1)]
    if len(one) < 2 or len(two) < 2:
        return None
    return LineString(one), LineString(two)


def _median_ground(dem, face: LineString, out_m: float) -> float:
    """The median DEM ``out_m`` outside ``face`` (every 2 m along it)."""
    from .dem import dem_z_many
    off = face.offset_curve(-out_m, join_style="mitre", mitre_limit=2.0)
    lines = [ln for ln in getattr(off, "geoms", [off]) if ln.length > 0.0]
    pts = [ln.interpolate(float(t)).coords[0] for ln in lines
           for t in np.arange(0.0, ln.length + 1e-9, 2.0)]
    if not pts:
        return math.nan
    a = np.asarray(pts, float)
    z = dem_z_many(dem, a[:, 0], a[:, 1])
    z = z[np.isfinite(z)]
    return float(np.median(z)) if z.size else math.nan


def upper_ground(dem, piece: Polygon, height_m: float) -> float:
    """The survey at the higher of the two long sides of a wall ``piece``, past what the
    lidar smears of its step (nan: no two sides)."""
    faces, smear = _wall_faces(piece), wall_smear_m(height_m)
    return max((_median_ground(dem, f, smear) for f in faces), default=math.nan) \
        if faces is not None else math.nan


class SideGround(_t.NamedTuple):
    """A piece of ground beside walls: ``name`` its kind, ``level`` its height at
    points where somebody states one (``None``: pavement, whose height is solved
    later; the survey past the smear stands for it), ``own`` that it is a pad of
    ours under a model, which may run on behind the wall that ends it, and
    ``line`` the course of a road or rail: it crosses the wall where that does,
    and its width alone never does."""

    name: str
    polygon: _t.Any
    level: "_t.Callable[[np.ndarray], np.ndarray] | None" = None
    own: bool = False
    line: LineString | None = None


class _Side:
    """One long ``face`` of a wall and what lies straight out of it at its
    stations ``st``, no further than ``reach``: per station the distance
    ``far``, the height ``z`` and the ``name`` of the ground met first, else of
    the survey past the ``smear`` (``inf``, ``""``)."""

    def __init__(self, face: LineString, st: np.ndarray, smear: float, reach: float) -> None:
        self.face, self.st, self.smear = face, st, smear
        self.at = shapely.get_coordinates(shapely.line_interpolate_point(face, st))
        lo = np.clip(st - 0.01, 0.0, face.length - 0.02)
        d = np.diff([shapely.get_coordinates(shapely.line_interpolate_point(face, lo + t))
                     for t in (0.0, 0.02)], axis=0)[0]
        self.out = np.c_[d[:, 1], -d[:, 0]] / np.hypot(*d.T)[:, None]
        self.rays = shapely.linestrings(np.stack([self.at + 0.05 * self.out,
                                                  self.at + reach * self.out], axis=1))
        self.far, self.z = np.full(len(st), np.inf), np.full(len(st), np.nan)
        self.name = np.full(len(st), "", object)
        #: how far a pad of the OTHER side's runs on behind this face
        self.past = np.zeros(len(st))

    def run_out(self, plan) -> np.ndarray:
        """How far ``plan`` runs on out of the face at each station."""
        off = shapely.distance(shapely.points(self.at), shapely.difference(self.rays, plan))
        return np.where(np.isnan(off), shapely.length(self.rays), off)

    def read(self, ground: _t.Iterable[SideGround], dem) -> "_Side":
        from .dem import dem_z_many
        past = np.full(len(self.st), self.smear)
        for g in ground:
            for i, on in enumerate(shapely.intersection(self.rays, g.polygon)):
                parts = [p for p in shapely.get_parts(on) if not p.is_empty]
                if not parts:
                    continue
                run = min((np.hypot(*(shapely.get_coordinates(p) - self.at[i]).T)
                           for p in parts), key=np.min)
                if run.min() < self.far[i] - 1e-6:
                    self.far[i], self.name[i] = run.min(), g.name
                    past[i] = min(max(self.smear, run.min()), run.max())
                    self.z[i] = np.nan if g.level is None else g.level(
                        self.at[i] + (run.min() + 1e-3) * self.out[i])[0]
        q = self.at + past[:, None] * self.out
        self.z = np.where(np.isfinite(self.z), self.z, dem_z_many(dem, q[:, 0], q[:, 1]))
        return self

    def stretch(self, r: np.ndarray) -> tuple[LineString, Polygon]:
        """The stations ``r`` as a wall of their own: the face there
        and the plan out to the ground it is read from."""
        r = r[np.argsort(self.st[r])]
        a = 0.0 if self.st[r[0]] < 2.5 else float(self.st[r[0]])
        b = float(self.st[r[-1]])
        b = self.face.length if b > self.face.length - 2.5 or b - a < 1.0 else b
        a = min(a, max(b - 1.0, 0.0))
        deep = np.maximum(np.where(np.isfinite(self.far), self.far, 0.0),
                          np.maximum(self.past, self.smear))[r]
        face = substring(self.face, a, b)
        rim = self.at[r] + deep[:, None] * self.out[r]
        ends = [shapely.get_coordinates(face.interpolate(t))[0] + deep[i] * self.out[r[i]]
                for t, i in ((0.0, 0), (face.length, -1))]
        plan = Polygon([*face.coords, ends[1], *rim[::-1], ends[0]]).buffer(0.0)
        return face, plan


def sides_on_ground(walls: _t.Sequence, ground: _t.Sequence[SideGround], dem, level: float,
                    lap: bool = False) -> tuple[tuple[WallSides, ...], list[tuple]]:
    """THE TWO SIDES OF A WALL BY THE GROUND THAT LIES THERE (owner 2026-12-23
    14:00Z, 14:07Z: which case a wall is; docs/SEATING-CONTRACT.md, Walls), for
    a pack that ships its ground: ``(the stretches of walls that hold ground,
    a row (case, metres, xy, top, high, low) per stretch)`` of ``walls``
    (:class:`WallComponent`).

    Each side is read by the first of ``ground`` met straight out of its face
    (the airside, the author's level or a model's underside, a road or rail),
    else the survey past the smear; where that rises over the airside
    at the foot, the ground up there goes to the wall's own top.  The HIGHER
    side is the upper one, whichever the airside is on.  The stretch HOLDS GROUND where the sides
    are more than ``level`` apart and that ground fills more of the face than
    stands free over it, or reaches over its top; else it stands on level
    ground: no step, no cut.  One
    with more of it under level ground than over it is ``undecided`` (its height
    says a wall, no ground beside it does), and none stands where one pavement runs
    through (``crossed``) on ground that is level there: two levels of one apron part at
    the wall between them (owner 2026-12-27, KBIL 45.803721,-108.542116).  A pad of ours
    that runs on under the
    wall is the ground of the side it runs further on, and so (``lap``)
    is a pavement that ends in the band of the other (:func:`_overhang`); behind the wall the
    ground past it is read (KPHX Terminal 4: the road-level pad ran on 9 m
    behind the side walls, a trench along the apron)."""
    out, rows = [], []
    tree = shapely.STRtree([g.polygon for g in ground])
    for w in walls:
        top = float(w.seat_z) + float(w.top_y)
        reach, smear = wall_reach_m(w.height_m), wall_smear_m(w.height_m)
        first = len(out)        # (its longest piece says for the ones round a corner of it)
        for piece in sorted(w.pieces, key=lambda q: -q.length):
            faces = _wall_faces(piece)
            if faces is None:
                continue
            near = [ground[int(i)] for i in sorted(tree.query(piece.buffer(reach),
                                                              predicate="intersects"))]
            st = np.arange(1.0, max(faces[0].length, 1.5), 2.0)
            across = shapely.line_locate_point(faces[1], shapely.line_interpolate_point(
                faces[0], st))
            sides = [_Side(f, s, smear, reach) for f, s in zip(faces, (st, across), strict=True)]
            through, here = np.zeros(len(st), bool), [list(near), list(near)]
            for g in near:
                own = g.own or g.line is not None and not g.line.intersects(piece)
                if g.level is None and not own:
                    run = [q.run_out(g.polygon) for q in sides] if lap else None
                    on = np.logical_and(*(shapely.dwithin(
                        g.polygon, shapely.points(q.at), 0.05) for q in sides))
                    past = on if run is None else on & (np.minimum(*run) > smear - _OUTER_M)
                    through |= past
                    if on.any() and not past.any():
                        here[int(np.median(run[1]) < np.median(run[0]))].remove(g)
                elif own and g.polygon.intersects(piece):
                    run = [q.run_out(g.polygon) for q in sides]
                    k = int(np.median(run[1]) < np.median(run[0]))
                    here[k].remove(g)
                    sides[k].past = np.maximum(sides[k].past, run[k])
            for q, gs in zip(sides, here, strict=True):
                q.read(gs, dem)
            held = len(out) > first
            for r in np.split(np.arange(len(st)), np.flatnonzero(np.diff(through)) + 1):
                z = [float(np.median(q.z[r])) for q in sides]
                up, low = sides if z[0] >= z[1] else sides[::-1]
                if abs(z[0] - z[1]) > level and (low.name[r] == "airside").all():
                    up.z = np.where(up.name == "", top, up.z)
                hi, lo = float(np.median(up.z[r])), float(np.median(low.z[r]))
                holds = hi - lo > level and (
                    held or 0.5 < (hi - lo) / max(top - lo, 1e-9) < 2.0)
                deep = 2.0 * lo > 2.0 * top - w.height_m
                case = ("airside on top" if "airside" in up.name[r] else
                        "airside at the foot" if "airside" in low.name[r] else
                        "no airside") if holds else (
                    "stands" if not deep else "crossed" if through[r[0]] else "undecided")
                rows.append((case, len(r) * faces[0].length / len(st),
                             tuple(sides[0].at[r[len(r) // 2]]), top, hi, lo))
                if not holds:
                    continue
                (uf, high), (lf, deep_) = up.stretch(r), low.stretch(r)
                plan = piece if len(r) == len(st) else Polygon(
                    [*uf.coords, *lf.coords]).buffer(0.0)
                core = plan.buffer(-min(0.5, plan.area / (2.0 * plan.length)))
                out.append(WallSides(plan, hi - lo, smear, high.difference(plan),
                                     deep_.difference(plan), w.resource,
                                     None if core.is_empty else core, uf))
    return tuple(out), rows


def _between_walls(walls: _t.Sequence, wing_m: float, parallel_deg: float, least_m: float
                   ) -> list[tuple[Polygon, np.ndarray]]:
    """``(the ground between two standing walls, the way it runs)`` wherever they face each
    other closer than ``wing_m``, parallel within ``parallel_deg``, for at least ``least_m``
    (the models of a row that goes on are one wall)."""
    pieces = [(i, p, np.array(rectangle_axes(p)[0])) for i, w in enumerate(walls)
              for p in w.pieces]
    tree, quads = shapely.STRtree([p for _i, p, _u in pieces]), []
    for n, (i, p, u) in enumerate(pieces):
        for m in tree.query(p, predicate="dwithin", distance=wing_m):
            j, q, v = pieces[int(m)]
            if m <= n or i == j or abs(u @ v) < math.cos(math.radians(parallel_deg)):
                continue
            to = np.array([u, (-u[1], u[0])])
            (s, t), (s2, t2) = (to @ shapely.get_coordinates(g).T for g in (p, q))
            lo, hi = max(s.min(), s2.min()), min(s.max(), s2.max())
            a, b = min(t.max(), t2.max()), max(t.min(), t2.min())
            if hi > lo and b > a:       # (else one goes on where the other ends)
                quads.append((Polygon(np.array([(lo, a), (hi, a), (hi, b), (lo, b)]) @ to), u))
    grown = unary_union([g.buffer(_JOINT_M, join_style="mitre") for g, _u in quads])
    out = []
    for g in polygon_parts_with_area(grown.buffer(-_JOINT_M, join_style="mitre")):
        u = next(u for q, u in quads if q.intersects(g))
        if np.ptp(shapely.get_coordinates(g) @ u) >= least_m:
            out.append((g, u))
    return out


def ramps_between(walls: _t.Sequence, pavements: _t.Sequence, wing_m: float,
                  parallel_deg: float, least_m: float) -> tuple[tuple, tuple[str, ...]]:
    """``(pavements, the ids of the roads among them)``: a page the author drew through the
    gap between two walls, both closer than the smallest wing, is no aircraft's: it is a
    road, whole, as wide as the gap where it runs in it (:func:`_between_walls`); every
    other page ends at it (MEASURED KBIL 45.803721,-108.542116: a 7.6 m ramp between walls
    9.5 m apart, one apron with the yards above and below it, stood 0.8 m over its foot)."""
    gaps = _between_walls(walls, wing_m, parallel_deg, least_m)
    plans = [shapely.make_valid(Polygon(p.outer, p.holes)) for p in pavements] if gaps else []
    road: dict[int, _t.Any] = {}
    for gap, u in gaps:
        long_m = np.ptp(shapely.get_coordinates(gap) @ u)
        for k, q in enumerate(plans):
            s = shapely.get_coordinates(q.intersection(gap)) @ u
            if s.size and np.ptp(s) > long_m - _OUTER_M and q.buffer(-0.5 * wing_m).is_empty:
                road[k] = unary_union([road.get(k, q), gap])
    if not road:
        return tuple(pavements), ()
    taken = unary_union(list(road.values()))
    out = []
    for k, (p, q) in enumerate(zip(pavements, plans, strict=True)):
        if k in road or q.intersection(taken).area >= 0.01:
            out += _pages_of(p, road[k] if k in road else q.difference(taken))
        else:
            out.append(p)
    return tuple(out), tuple(dict.fromkeys(pavements[k].id.split("#")[0] for k in road))


def _pages_of(page, plan) -> list:
    """``page`` over ``plan``: one per part of it, crumbs left out."""
    return [_dc.replace(page, id=page.id if not k else f"{page.id}#w{k}",
                        outer=tuple(g.exterior.coords)[:-1],
                        holes=tuple(tuple(h.coords)[:-1] for h in g.interiors))
            for k, g in enumerate(polygon_parts_with_area(plan)) if g.area > 1.0]


def short_of_walls(walls: _t.Sequence, pavements: _t.Sequence, dem, level: float
                   ) -> tuple:
    """``pavements`` without what is drawn of them over the top of a wall they stand at
    the foot of (:func:`_overhang`): the wall is the step, and ground behind it cannot
    rise from pavement at its foot's level (MEASURED KBIL 45.801594,-108.521909: a
    taxiway drawn 0.5 to 1.5 m over a wall 3 m high).  One running on past both its bands
    is left whole: aircraft cross there."""
    if not walls:
        return tuple(pavements)
    plans = [shapely.make_valid(Polygon(p.outer, p.holes)) for p in pavements]
    held, _rows = sides_on_ground(walls, [SideGround("airside", q) for q in plans], dem,
                                  level, True)
    near = shapely.STRtree([w.poly.buffer(w.smear) for w in held])
    out = []
    for p, q in zip(pavements, plans, strict=True):
        at = [held[int(i)] for i in sorted(near.query(q, predicate="intersects"))]
        cut = _far_side_cut(q, at)
        if not at or q.area - cut.area < 0.01:
            out.append(p)
            continue
        out += _pages_of(p, cut)
    return tuple(out)


#: the last metre of a side band: pavement on a metre of its length runs on
#: past the band (it is not an overhang).  Less is the corner round the wall's
#: end, where the next wall of a row stands (MEASURED KBIL ``dsf:pol75`` at
#: ``KBIL_Wall_F6..8``: 0.2-0.4 m2, a 0.15 m sliver kept along the foot)
_OUTER_M = 1.0

#: the models of one row of walls meet within this (its joints are no opening)
_JOINT_M = 0.05


def _overhang(g, w, ring_m: float):
    """The part of the page ``g`` (the footprint already out) that is an
    overhang across the wall ``w`` (its ``poly``, its side bands ``upper`` and
    ``lower``, ``ring_m`` wide): what ends inside the band of one side
    (the smaller where it ends in both), an
    empty Polygon when nothing does, ``None`` for a TWO-LEVEL page, which runs
    on past both (RULINGS 2026-10-20ax)."""
    outer = w.poly.buffer(ring_m).difference(w.poly.buffer(ring_m - _OUTER_M))
    parts = []
    for band in (w.upper, w.lower):
        if band is None or band.is_empty or not g.intersects(band):
            parts.append((Polygon(), False))
            continue
        parts.append((g.intersection(band), g.intersection(
            band.intersection(outer)).area >= _OUTER_M ** 2))
    (up, up_on), (lo, lo_on) = parts
    if up_on and lo_on:
        return None
    if up_on:
        return lo
    if lo_on:
        return up
    return up if up.area < lo.area else lo


def _far_side_cut(geom, walls: _t.Sequence[WallSides]):
    """The page ``geom`` cut back at every wall it reaches: the footprint and
    its :func:`_overhang` out (what runs on past the wall on both sides has two
    levels).  ``geom`` itself when no wall reaches it."""
    if geom is None or geom.is_empty or not walls:
        return geom
    for w in walls:
        if not geom.intersects(w.poly.buffer(w.smear)):
            continue
        cut = [w.poly, _overhang(geom.difference(w.poly), w, w.smear)]
        geom = geom.difference(unary_union([g for g in cut if g is not None]))
    return geom


#: a line part shorter than this left by a footprint is noise
MIN_LINE_M = 1.0


def split_at_walls(points: _t.Sequence, polys: _t.Sequence) -> "tuple[list, float] | None":
    """THE ONE SPLIT of a line at retaining pieces (2120-WF3 W-B; 16d, 16n):
    ``(parts, dropped m)`` -- the runs of the polyline ``points`` outside
    every footprint of ``polys`` (each at least :data:`MIN_LINE_M` long, as
    point tuples) and the length inside them; ``None`` where no footprint
    reaches the line."""
    from ..geom.parts import line_parts
    ln = LineString(points)
    hit = [g for g in polys if ln.intersects(g)]
    if not hit:
        return None
    rest = ln
    for g in hit:
        rest = rest.difference(g)
    return ([tuple(p.coords) for p in line_parts(rest) if p.length >= MIN_LINE_M],
            ln.length - rest.length)


def crosses_wall(a, b, walls: _t.Sequence[WallSides], boxes=None) -> bool:
    """The segment ``a``-``b`` runs ACROSS (or into) a wall: it reaches the
    footprint's core (:attr:`WallSides.core`) — a vertex on the wall's face
    and its own side's way never do.  ``boxes``: the cores' bounds, row for
    wall, where the caller holds them (#2176); the segment's box is its end
    points', and the line is made only for a wall whose core's box it
    meets."""
    if not walls:
        return False
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    x0, x1, y0, y1 = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    seg = None
    for i, w in enumerate(walls):
        if w.core is None:
            continue
        bx0, by0, bx1, by1 = w.core.bounds if boxes is None else boxes[i]
        if x0 > bx1 or x1 < bx0 or y0 > by1 or y1 < by0:
            continue
        if seg is None:
            seg = LineString([tuple(a), tuple(b)]) if math.dist(a, b) > 1e-9 else Point(a)
        if seg.intersects(w.core):
            return True
    return False
