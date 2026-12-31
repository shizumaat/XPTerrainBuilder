"""THE TWO SIDES OF A RETAINING WALL (issue #1633 round 3; owner RULINGS
2026-10-28t Q268 / Q269 (a), 2026-10-15a (2) "the wall is the step").

A pack wall that retains its own height (``airport/wall_class``,
``retains``) is the step between two levels, and nothing on one level is
ever answered, merged or graded from the other.  This module is the ONE
reading of a retaining wall's two sides that every reader shares:

* :func:`_wall_faces` — the wall's two long faces: its footprint ring split
  at its two END edges (the pair of short edges that halves the ring);
* :class:`WallSides` — per retaining piece: the footprint, the band
  ``smear`` wide beside each face (single-sided, so a bent wall's inside
  is the face's own, never both), which face is the UPPER one (the
  median ground ``smear`` out on it stands over the other's), the lidar
  ``smear`` (``max(3 m, h)``, the witness's ring: ``constraints/
  wall_zone``) and the object's extent above its own zero (``top_y``);
* :func:`sides_on_ground` — the same two sides for the walls of a pack that
  ships its ground, each side's level read off the ground that lies there
  (owner 2026-12-23) in place of the survey alone;
* :func:`far_side_cut` — a road-family face cut back at the wall: the
  footprint out, and the band of the face the road is NOT on (the side
  holding less of it) out — a road is never on both sides of a wall
  (KATL ``muro_27R.obj``: the §47 extension and the corridor's slivers put
  a ``service_road`` face 2-10 m beyond the wall's back, answered by the
  foot road 13 m below);
* :func:`split_at_walls` — a line split at the footprints, the runs inside
  dropped (2120-WF3 W-B: a mapped way has no ground inside a retaining
  piece; ``classify/wall_cutback`` and ``airport/road_profile`` share it);
* :func:`crosses_wall` — a segment touches a footprint (a way never answers
  a vertex across the wall; two ways across it are never one carriageway);
* :func:`smear_sampler` — the DEM read past the smear beside a wall: the
  lidar reads part of the step within ``smear`` of the footprint, so a
  station there reads the ground ``smear`` out along its own perpendicular,
  on its own side (the lower of the two on the lower side, the higher on
  the upper — ``constraints/wall_zone.foot_ground``'s rule, mirrored);
* :func:`band_setbacks` — the cut a graded band takes ``smear`` short of a
  wall's upper face (spec §3 (2)); the upper band is graded ground of its
  own (``planar/wall_slope``), its face vertices at the wall's top as it
  sits (:attr:`WallSides.top_profile`, Q299 (a), #1661).

Derived once beside :attr:`Airport.wall_shade` (``airport/wall_shade``)
and carried as :attr:`Airport.retaining_walls`."""
from __future__ import annotations

import dataclasses as _dc
import itertools
import math
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, substring, unary_union

from ..geom.parts import polygon_parts_with_area
from ..geom.rotated_rect import rectangle_axes
from ..model.wall_reach import BEHIND_SHARE, END_RUN, ON_GROUND, wall_reach_m, wall_smear_m

__all__ = ["WallSides", "wall_sides", "far_side_cut", "split_at_walls", "crosses_wall",
           "smear_sampler", "band_setbacks", "SideGround", "sides_on_ground", "overhang",
           "ramps_between", "short_of_walls", "upper_ground"]


@_dc.dataclass(frozen=True)
class WallSides:
    """One retaining piece read as two levels (module doc)."""

    poly: Polygon
    #: the height it retains (``WallComponent.retained_m``)
    height_m: float
    #: how far the lidar smears its step on either side: ``max(3 m, h)``
    smear: float
    #: the band ``smear`` wide beside the upper / the lower face
    upper: _t.Any
    lower: _t.Any
    #: the object's extent above its own zero, ``None`` when not read
    top_y: float | None = None
    resource: str = ""
    #: the footprint shrunk by the identity grid's half metre (at most a
    #: quarter of its width): a segment ACROSS the wall reaches it, a kerb
    #: vertex standing on the face (snapped a little in) does not
    core: _t.Any = None
    #: the UPPER face line (``_wall_faces``), outward on its right
    upper_face: _t.Any = None
    #: THE WALL'S TOP AS IT SITS, absolute (owner RULINGS 2026-10-29a Q299
    #: (a), #1661): ``((s, z), ...)`` along :attr:`upper_face`
    #: (``airport/wall_top``) — the level the hill's ground meets there,
    #: ``z`` None at a station that retains no hill
    #: (:func:`_retaining_stations`); ``None`` where unread
    top_profile: tuple | None = None
    #: the LOWER face line, outward on its right (#1662)
    lower_face: _t.Any = None
    #: THE WALL'S FOOT AS IT SITS, absolute (#1662; owner RULINGS
    #: 2026-10-03c, 2026-10-27h Q188): ``((s, z), ...)`` along
    #: :attr:`lower_face` (``airport/wall_top.foot_profile``, raised to the
    #: real ground past the smear, :func:`_foot_on_ground`) — the level the
    #: low-side ground meets there, ``z`` None at a station that retains
    #: nothing (:func:`_foot_retaining`); ``None`` where unread
    foot_profile: tuple | None = None
    #: who witnessed the low side's ground (``WallComponent.low_side_source``):
    #: ``"sheets"`` when the pack's own sheets name the wall's foot (#1952)
    low_side: str = ""
    #: #2099 F2 P4c: a re-seated wall's RETAINED ground -- its upper face's
    #: band out to its reach (``model/wall_reach.wall_reach_m``), less its
    #: lower band: what ``planar/wall_slope`` grades to its top; ``None``
    #: for every other wall (the slope reads :attr:`upper`)
    retained: _t.Any = None
    #: 2120-W3 F1: a retaining block's fill drop under its upper face
    #: (``WallComponent.fill_drop_m``): its fill is carried by that face
    #: (``constraints/wall_zone.fill_row``); ``None``: its fill at its top
    fill_drop_m: float | None = None
    #: THE TERRACE behind this wall (:func:`_terraces`): the ground between it and a
    #: higher wall close behind, at this wall's top; ``None`` for every other wall
    terrace: _t.Any = None
    #: where the ground behind it comes down before the wall ends (:func:`_open_ends`):
    #: ``(station of the upper face, how far the slope runs, the share of the wall's
    #: height left at the end)`` each
    ends: tuple = ()

    def side_of(self, xy) -> str | None:
        """``"upper"`` / ``"lower"`` for a point in one of the bands, else
        ``None`` (in the footprint, past an end, or farther out)."""
        p = Point(xy)
        if self.upper is not None and self.upper.covers(p):
            return "upper"
        if self.lower is not None and self.lower.covers(p):
            return "lower"
        return None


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


def _face_band(face: LineString, poly: Polygon, width: float):
    """The band ``width`` wide on the OUTER side of ``face`` (the footprint
    lies on its left, so outward is its right)."""
    band = face.buffer(-width, single_sided=True, join_style="mitre", mitre_limit=2.0)
    band = band if band.is_valid else band.buffer(0.0)
    return band.difference(poly)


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


def wall_sides(airport, cfg, comps=None, top_of=None, foot_of=None
               ) -> tuple[WallSides, ...]:
    """Every retaining piece of ``airport``'s pack walls (``wall_class``,
    ``retains``, its retained step over ``[service] retaining_wall_level_m``)
    read as two levels.  ``cfg`` is ``classify/rules.toml``'s
    ``[service]`` record, supplied by the caller; ``comps`` the wall-class
    components when the caller has them; ``top_of(comp, piece, face)`` the
    wall's top along its upper face (``airport/wall_top.top_profile``,
    bound by ``airport/wall_shade``), none read without it; ``foot_of``
    the same along its lower face (``wall_top.foot_profile``, #1662)."""
    from .dem import on_survey
    dem = getattr(on_survey(airport), "dem", None)
    if cfg is None or dem is None or getattr(airport, "partition", None) is None:
        return ()
    if comps is None:
        from .wall_class import wall_class_components
        comps = wall_class_components(airport, cfg)
    level = float(getattr(cfg, "retaining_wall_level_m", 0.0) or 0.0)
    plates = _walled_plate_ids(airport)
    out = []
    for w in comps:
        h = float(w.retained_m or w.height_m)
        if not w.retains or h <= level or getattr(getattr(w, "member", None), "id", None) in plates:
            continue
        smear = wall_smear_m(h)
        sheets = getattr(w, "low_side_source", "") == "sheets"
        for i, g in enumerate(w.pieces):
            faces = _wall_faces(g)
            k = None if faces is None else _upper_index(dem, w, i, faces, smear)
            if k is None:
                continue
            uf, lf = faces if k == 0 else faces[::-1]
            up, lo = (_face_band(f, g, smear) for f in (uf, lf))
            both = up.intersection(lo)
            if not both.is_empty:
                up, lo = up.difference(both), lo.difference(both)
            wide = 2.0 * g.area / g.length
            core = g.buffer(-min(0.5, wide / 4.0))
            top = top_of(w, g, uf) if top_of is not None else None
            if top is None and getattr(w, "sunk_rule", ""):
                # #2120 R2 (master ruling 7): a SUNK wall's top is its upper
                # ground (its y_up stands on it, the parapet the author's):
                # the wall slope and the fill grade to that level
                top = _upper_ground_profile(dem, uf, smear)
            foot = foot_of(w, g, lf) if foot_of is not None else None
            raw = top
            if top is not None and not sheets:
                top = _retaining_stations(dem, uf, top, smear, h)
            if foot is not None and top is not None \
                    and all(z is None for _s, z in top):
                foot = None     # no hill along it: no lower level either
            if foot is not None:
                # a wall whose low side the pack's sheets name: the DEM is no
                # witness of its ground (#1952), the foot is the sheets'
                foot = _foot_retaining(foot if sheets else
                                       _foot_on_ground(dem, lf, foot, smear),
                                       lf, uf, raw, level)
            kept = None
            if getattr(w, "reseated", False):
                from ..model.wall_reach import wall_reach_m
                kept = _face_band(uf, g, wall_reach_m(h)).difference(lo)
            out.append(WallSides(g, h, smear, up, lo, w.top_y, w.resource,
                                 None if core.is_empty else core,
                                 uf, top, lf, foot,
                                 str(getattr(w, "low_side_source", "") or ""),
                                 None if kept is None or kept.is_empty else kept,
                                 getattr(w, "fill_drop_m", None)))
    return tuple(out)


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
        #: where the ground is a terrace between two walls (:func:`_terraces`)
        self.terrace = np.zeros(len(st), bool)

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

    def stretch(self, r: np.ndarray, back: float = 0.0) -> tuple[LineString, tuple, Polygon]:
        """The stations ``r`` as a wall of their own: the face there (``back`` m
        out of the drawn one), its ``(s, z)`` profile, and the plan out to the
        ground it is read from."""
        r = r[np.argsort(self.st[r])]
        a = 0.0 if self.st[r[0]] < 2.5 else float(self.st[r[0]])
        b = float(self.st[r[-1]])
        b = self.face.length if b > self.face.length - 2.5 or b - a < 1.0 else b
        a = min(a, max(b - 1.0, 0.0))
        deep = np.maximum(np.where(np.isfinite(self.far), self.far, 0.0),
                          np.maximum(self.past, self.smear))
        deep = np.where(self.terrace, self.far, deep)[r]
        # (a bend sharper than the shift leaves crumbs of the curve beside it)
        face = max(shapely.get_parts(shapely.offset_curve(substring(self.face, a, b), -back)),
                   key=lambda q: q.length)
        rim = self.at[r] + deep[:, None] * self.out[r]
        ends = [shapely.get_coordinates(face.interpolate(t))[0] + (
                    deep[i] - back * self.terrace[r[i]]) * self.out[r[i]]
                for t, i in ((0.0, 0), (face.length, -1))]
        plan = Polygon([*face.coords, ends[1], *rim[::-1], ends[0]]).buffer(0.0)
        return face, tuple(zip((self.st[r] - a).tolist(), self.z[r].tolist(), strict=True)), plan


class _Read(_t.NamedTuple):
    """One ``piece`` of the ``wall`` with its two :class:`_Side` as read, its ``top``, and
    the stations aircraft pavement runs ``through`` at."""

    wall: _t.Any
    piece: Polygon
    top: float
    sides: list
    through: np.ndarray


def _holds(hi: float, lo: float, top: float, level: float) -> bool:
    """A wall with its ``top`` holds ground at ``hi`` over ground at ``lo``: more than
    ``level`` apart, filling more of the face than stands free over it."""
    return hi - lo > level and 0.5 < (hi - lo) / max(top - lo, 1e-9) < 2.0


def _to_top(up: "_Side", top: float) -> np.ndarray:
    """The heights of the side ``up``, the wall's ``top`` where only the survey says one."""
    return np.where(up.name == "", top, up.z)


def _terraces(read: _t.Sequence[_Read], level: float) -> None:
    """BETWEEN TWO CLOSE WALLS THE GROUND STANDS AT THE FRONT WALL'S TOP (owner 2026-12-29
    22:24Z, "3B"): the sides in ``read`` that face each other are set to it where nobody
    states a level between them and the survey cannot: no point there is clear of what it
    smears of both steps.  Read as any wall's, the ground was the one's across the other,
    and the two held the same step twice.  The FRONT wall holds its own top over the ground
    before it, the one behind holds its ground over that top: a ramp between two walls, the
    lower ground, is none; nor are two walls of one height (owner 2026-12-29 23:28Z)."""
    tree = shapely.STRtree([q.piece for q in read])
    reach = 2.0 * max((q.sides[0].smear for q in read), default=0.0)

    def facing(a: _Read, side: "_Side", b: _Read):
        """``(stations, how far)`` of ``side`` of ``a`` straight across from ``b``."""
        on = shapely.intersection(side.rays, b.piece)
        gap = np.where(shapely.is_empty(on), np.inf, shapely.distance(
            shapely.points(side.at), on))
        return gap < a.sides[0].smear + b.sides[0].smear, gap
    pairs = []
    for i, a in enumerate(read):
        for j in sorted(tree.query(a.piece, predicate="dwithin", distance=reach).tolist()):
            b = read[int(j)]
            if j == i or b.top - a.top <= level:
                continue
            for up, low in (a.sides, a.sides[::-1]):
                on, gap = facing(a, up, b)
                on &= (up.far >= gap) & ~a.through
                if not on.any():
                    continue
                back, before = min((b.sides, b.sides[::-1]), key=lambda q: float(
                    q[1].face.distance(Point(up.at[np.argmin(gap)]))))
                at, off = facing(b, before, a)
                at &= ~b.through
                if not at.any():
                    continue
                lo, hi = float(np.median(low.z[on])), float(np.median(back.z[at]))
                air = (low.name[on] == "airside").all()
                if air and hi - a.top > level:
                    hi = float(np.median(_to_top(back, b.top)[at]))
                # (what each holds, not how deep it is drawn into the ground)
                close = wall_smear_m(a.top - lo) + wall_smear_m(hi - a.top)
                on, at = on & (gap < close), at & (off < close)
                if on.any() and at.any() and _holds(a.top, lo, a.top, level) \
                        and _holds(hi, a.top, b.top, level):
                    pairs.append((up, on, gap, before, at, off, a.top, "airside" if air else ""))
    # (all are found on the ground as read, then set)
    for up, on, gap, before, at, off, top, name in pairs:
        for side, k, far, named in ((up, on, gap, ""), (before, at, off, name)):
            k = k & (far <= side.far)
            side.far[k], side.z[k], side.past[k] = far[k], top, 0.0
            side.name[k], side.terrace[k] = named, True


def _open_ends(up: "_Side", low: "_Side", r: np.ndarray, faces, others, ground, tree, dem,
               level: float, step: float) -> tuple[tuple[float, float, float], ...]:
    """WHERE A WALL ENDS THE GROUND BEHIND IT HAS COME DOWN TO THE LOW SIDE'S, so no bare
    end of it stands in the air (owner 2026-12-29 22:24Z, "4B"): :attr:`WallSides.ends` of
    the stretch ``r`` with the ``faces`` ``(upper, lower)``.  It comes down to the ground
    straight past the end, which is the low side's where that goes round it, and to
    nothing where the wall runs into the hill (less than ``level``).  An end is open
    where within a ``step`` of it stands neither another wall (``others``, a tree of their
    pieces and this one's) nor a model with a pad of ours.  Pavement, a road or a stated
    level behind it nearer than the slope is long keeps its height."""
    upper, lower = faces
    by, s = r[np.argsort(up.st[r])], np.sort(up.st[r])
    ways = []
    for at, k, edge in (
            (0.0, by[0], (lower.coords[-1], upper.coords[0])),
            (upper.length, by[-1], (upper.coords[-1], lower.coords[0]))):
        drawn = up.st[k] < 2.5 if at == 0.0 else up.st[k] > up.face.length - 2.5
        hi, lo, edge = float(up.z[k]), float(low.z[k]), LineString(edge)
        smear = wall_smear_m(hi - lo)
        if not drawn or hi - lo <= level or edge.length <= 0.02 or len(
                others.query(edge, predicate="dwithin", distance=step)) > 1:
            continue
        past = [ground[int(i)] for i in sorted(tree.query(
            edge, predicate="dwithin", distance=smear))]
        to = max(lo, float(_Side(edge, np.array([0.5 * edge.length]), smear, smear).read(
            past, dem).z[0]))
        run = END_RUN * (hi - to)
        near = np.abs(s - s[0 if at == 0.0 else -1]) < run
        if hi - to > level and not ((up.name[by] != "") & (up.far[by] < run) & near).any() \
                and not any(g.own and g.polygon.dwithin(edge, step) for g in past):
            ways.append((at, run, (to - lo) / (hi - lo)))
    # (a short wall holds its height along as much of it as each slope is long)
    return tuple((at, min(run, upper.length / (len(ways) + 1)), left) for at, run, left in ways)


def sides_on_ground(walls: _t.Sequence, ground: _t.Sequence[SideGround], dem, level: float,
                    step: float, lap: bool = False
                    ) -> tuple[tuple[WallSides, ...], list[tuple]]:
    """THE TWO SIDES OF A WALL BY THE GROUND THAT LIES THERE (owner 2026-12-23
    14:00Z, 14:07Z: which case a wall is; docs/SEATING-CONTRACT.md, Walls), for
    a pack that ships its ground: ``(the stretches of walls that hold ground,
    a row (case, metres, xy, top, high, low) per stretch)`` of ``walls``
    (:class:`~.wall_class.WallComponent`).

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
    the wall between them (owner 2026-12-27, KBIL 45.803721,-108.542116).  The step
    from one level to the other is ``step`` wide and lies in the wall: one drawn thinner
    has the rest of it behind (the ground is cut to its foot).  A pad of ours that runs on under the
    wall is the ground of the side it runs further on, and so (``lap``)
    is a pavement that ends in the band of the other (:func:`overhang`); behind the wall the
    ground past it is read (KPHX Terminal 4: the road-level pad ran on 9 m
    behind the side walls, a trench along the apron).  Between two close walls the
    ground is the front one's (:func:`_terraces`), and before a wall's open end it has
    come down (:func:`_open_ends`)."""
    out, rows, read = [], [], []
    tree = shapely.STRtree([g.polygon for g in ground])
    for w in walls:
        top = float(w.seat_z) + float(w.top_y)
        reach, smear = wall_reach_m(w.height_m), wall_smear_m(w.height_m)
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
            read.append(_Read(w, piece, top, sides, through))
    _terraces(read, level)
    pieces = shapely.STRtree([q.piece for q in read])
    for _id, of in itertools.groupby(read, key=lambda q: id(q.wall)):
        first = len(out)        # (its longest piece says for the ones round a corner of it)
        for w, piece, top, sides, through in of:
            st, held = sides[0].st, len(out) > first
            for r in np.split(np.arange(len(st)), np.flatnonzero(np.diff(through)) + 1):
                z = [float(np.median(q.z[r])) for q in sides]
                up, low = sides if z[0] >= z[1] else sides[::-1]
                if abs(z[0] - z[1]) > level and (low.name[r] == "airside").all():
                    up.z = _to_top(up, top)
                hi, lo = float(np.median(up.z[r])), float(np.median(low.z[r]))
                holds = hi - lo > level and held or _holds(hi, lo, top, level)
                deep = 2.0 * lo > 2.0 * top - w.height_m
                case = ("airside on top" if "airside" in up.name[r] else
                        "airside at the foot" if "airside" in low.name[r] else
                        "no airside") if holds else (
                    "stands" if not deep else "crossed" if through[r[0]] else "undecided")
                rows.append((case, len(r) * sides[0].face.length / len(st),
                             tuple(sides[0].at[r[len(r) // 2]]), top, hi, lo))
                if not holds:
                    continue
                # (two walls closer than a step have no ground of ours between them)
                shut = [q.terrace[r].any() and float(np.median(q.far[r][q.terrace[r]])) < step
                        for q in (up, low)]
                back = 0.0 if shut[0] else max(0.0, step - float(np.median(shapely.distance(
                    shapely.points(up.at), low.face))))
                (uf, tops, high), (lf, foot, deep_) = up.stretch(r, back), low.stretch(r)
                at = r[up.terrace[r]]
                between = up.stretch(at, back)[2] if len(at) else None
                high, deep_ = (Polygon() if no else g for no, g in zip(
                    shut, (high, deep_), strict=True))
                plan = piece if len(r) == len(st) and not back else Polygon(
                    [*uf.coords, *lf.coords]).buffer(0.0)
                core = plan.buffer(-min(0.5, plan.area / (2.0 * plan.length)))
                out.append(WallSides(plan, hi - lo, smear, high.difference(plan),
                                     deep_.difference(plan), w.top_y, w.resource,
                                     None if core.is_empty else core, uf, tops, lf, foot,
                                     ON_GROUND, terrace=between, ends=_open_ends(
                                         up, low, r, (uf, lf), pieces, ground, tree, dem,
                                         level, step)))
    # (the ground of a terrace is behind the front wall's own step)
    fronts = unary_union([w.poly for w in out if w.terrace is not None])
    return tuple(w if fronts.is_empty else _dc.replace(
        w, lower=w.lower.difference(fronts)) for w in out), rows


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
    out = []
    for g in polygon_parts_with_area(_as_one([g for g, _u in quads])):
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


def short_of_walls(walls: _t.Sequence, pavements: _t.Sequence, dem, level: float,
                   step: float) -> tuple:
    """``pavements`` without what is drawn of them over the top of a wall they stand at
    the foot of (:func:`overhang`): the wall is the step, and ground behind it cannot
    rise from pavement at its foot's level (MEASURED KBIL 45.801594,-108.521909: a
    taxiway drawn 0.5 to 1.5 m over a wall 3 m high).  One running on past both its bands
    is left whole: aircraft cross there."""
    if not walls:
        return tuple(pavements)
    plans = [shapely.make_valid(Polygon(p.outer, p.holes)) for p in pavements]
    held, _rows = sides_on_ground(walls, [SideGround("airside", q) for q in plans], dem,
                                  level, step, True)
    near = shapely.STRtree([w.poly.buffer(w.smear) for w in held])
    out = []
    for p, q in zip(pavements, plans, strict=True):
        at = [held[int(i)] for i in sorted(near.query(q, predicate="intersects"))]
        # (nor does it run on into the joint of two walls of a row: MEASURED KBIL
        # 45.804022,-108.535690, 0.09 m of apron there tied the lot behind the row to the
        # apron before it, the lot 1 m too low along 10 m of wall)
        cut = far_side_cut(q, at, page=True).difference(_as_one([w.poly for w in at]))
        if not at or q.area - cut.area < 0.01:
            out.append(p)
            continue
        out += _pages_of(p, cut)
    return tuple(out)


def _upper_index(dem, wall, i: int, faces, smear: float) -> int | None:
    """Which of piece ``i``'s two ``faces`` is its UPPER one (0 / 1), or
    ``None``: for a wall whose low side the pack's sheets name (#1952,
    ``WallComponent.low_side_source``) the face its side witness found
    the airside pavement beside (``wall_sheets.paved_faces`` — the lidar
    may predate the wall and show no step); else the face whose median
    ground ``smear`` out stands over the other's (``None`` unread)."""
    if getattr(wall, "low_side_source", "") == "sheets":
        paved = tuple(getattr(wall, "paved_face", ()) or ())
        return paved[i] if i < len(paved) else None
    za, zb = (_median_ground(dem, f, smear) for f in faces)
    if not (math.isfinite(za) and math.isfinite(zb)):
        return None
    return 0 if za >= zb else 1


def _walled_plate_ids(airport) -> frozenset:
    """THE WALLED PLATE IS NOT A TWO-LEVEL WALL HERE (#1201; owner RULINGS
    2026-10-27t/u, sim read 2026-11-04): the placement ids of every
    runway-end walled plate's origin set (``Airport.walled_plates``).  Its
    walls retain the safety area, but their top is SEATED on that safety
    area at the plate's inner edge after the solve and their bottom sinks
    where that puts it — so no band stops short of them, no wall slope holds
    a hill to a top read off the origin as it sits, and no foot is held
    (the plate's ground is ``constraints/walled_plate``'s).  MEASURED KSEA
    16C (the pack origin on the runway): its "as it sits" top read 131.1 m,
    the wall slopes held the safety area's last 30 m up to it over a DEM of
    120-122 m, and the plate's seat read that lifted ground (130.55 m)."""
    return frozenset(i for p in (getattr(airport, "walled_plates", ()) or ()) for i in p.ids)


def _retaining_stations(dem, face: LineString, profile: tuple, smear: float,
                        h: float) -> tuple:
    """``profile`` with the top withdrawn (``(s, None)``) at every station
    whose ground ``smear`` out on the upper side stands more than half the
    retained height ``h`` under the top: the lower level wraps round the
    wall there (its end), and no hill meets that top (#1661, measured KATL
    ``muro_concreto``: 12 m under the top at its north end, a pad and a road
    at the lower level beside it)."""
    g = _ground_out(dem, face, [s_ for s_, _z in profile], smear)
    if g is None:
        return profile
    return tuple((s_, None if math.isfinite(gz) and gz < z - 0.5 * h else z)
                 for (s_, z), gz in zip(profile, g, strict=True))


#: how far out on the lower side the real ground past the wall's foot is
#: read, in smears: clear of the smeared step (:func:`_foot_on_ground`)
FOOT_GROUND_SMEARS = 1.5


def _foot_on_ground(dem, face: LineString, profile: tuple, smear: float) -> tuple:
    """``profile`` (the wall's bottom edge along its LOWER face) raised to
    the real ground :data:`FOOT_GROUND_SMEARS` smears out where that stands
    higher: the lower level is the real ground just past the wall's foot
    (owner RULINGS 2026-10-20ai), and a bottom under it is a buried footing
    the ground is never dug down to (#1662, measured KATL
    ``muro_ladrillo``: its bottom 5.5 m under the ground 1-2 smears out
    along all 135 m; ``muro_concreto``'s 0.7 m under it at the median)."""
    g = _ground_out(dem, face, [s_ for s_, _z in profile], FOOT_GROUND_SMEARS * smear)
    if g is None:
        return profile
    return tuple((s_, max(z, gz) if math.isfinite(gz) else z)
                 for (s_, z), gz in zip(profile, g, strict=True))


def _foot_retaining(profile: tuple, face: LineString, upper_face: LineString,
                    top: tuple | None, level: float) -> tuple | None:
    """``profile`` (the foot along the LOWER ``face``, raised to its ground)
    with ``z`` None at every station where the wall's top (``top``, its raw
    ``top_profile`` along ``upper_face``) stands no more than ``level``
    (``[service] retaining_wall_level_m``) over it: the low side's
    ground meets the wall at its top there, so the wall retains nothing and
    no foot is held (the mirror of :func:`_retaining_stations`); ``None``
    when no station retains.  MEASURED KCLT ``paredes_10_charlotte`` (#1662
    regression): a 2.3 m wall whose low-side ground 1.5 smears out stands
    0.5-8.9 m OVER its 222.2 m top, so the foot held its lower face 8.45 m
    over the ground beside it.  An unread ``top`` leaves ``profile`` as is;
    a piece whose top retains a hill at no station (``_retaining_stations``)
    holds no foot at all (``wall_sides``; measured KCLT
    ``Charlotte_Airport_005_ALB``, a 2.7 m hangar wall with no hill along
    it: its lower strip stepped 3.1 m inside itself)."""
    st = [(s_, z) for s_, z in (top or ()) if z is not None]
    if not st or upper_face is None:
        return profile
    a = np.asarray(st, float)
    out = []
    for s_, z in profile:
        tz = float(np.interp(upper_face.project(face.interpolate(s_)), a[:, 0], a[:, 1]))
        out.append((s_, z if tz - z >= level else None))
    return tuple(out) if any(z is not None for _s, z in out) else None


def _upper_ground_profile(dem, face: LineString, smear: float) -> tuple | None:
    """``((s, z), ...)`` every 2 m along the upper ``face``: the DEM
    ``smear`` out on its upper side (the hill past the lidar's smeared
    step), ``None`` unread -- a SUNK wall's top as the solve holds it
    (``airport/sunk_frame``: the object stage seats its ``y_up`` there)."""
    stations = list(np.arange(0.0, face.length, 2.0)) + [face.length]
    z = _ground_out(dem, face, stations, smear)
    if z is None:
        return None
    out = tuple((float(s_), float(gz) if math.isfinite(gz) else None)
                for s_, gz in zip(stations, z, strict=True))
    return out if any(gz is not None for _s, gz in out) else None


def _ground_out(dem, face: LineString, stations: _t.Sequence[float], out_m: float
                ) -> list[float] | None:
    """The DEM ``out_m`` out on ``face``'s outer side (its right) at each
    station along it; ``None`` when the offset line is empty."""
    from .dem import dem_z_many
    off = face.offset_curve(-out_m, join_style="mitre", mitre_limit=2.0)
    if off.is_empty or off.length <= 0.0:
        return None
    lines = [ln for ln in getattr(off, "geoms", [off]) if ln.length > 0.0]
    if not lines:
        return None
    qs = []
    for s_ in stations:
        p = face.interpolate(s_)
        qs.append(min((ln.interpolate(ln.project(p)) for ln in lines), key=p.distance))
    if not qs:
        return []
    return [float(z) for z in dem_z_many(dem, np.array([q.x for q in qs]),
                                         np.array([q.y for q in qs]))]


#: the last metre of a side band: pavement on a metre of its length runs on
#: past the band (it is not an overhang).  Less is the corner round the wall's
#: end, where the next wall of a row stands (MEASURED KBIL ``dsf:pol75`` at
#: ``KBIL_Wall_F6..8``: 0.2-0.4 m2, a 0.15 m sliver kept along the foot)
_OUTER_M = 1.0

#: the models of one row of walls meet within this (its joints are no opening)
_JOINT_M = 0.05


def _as_one(plans: _t.Sequence):
    """The union of ``plans`` with the joints between them (:data:`_JOINT_M`) closed."""
    return unary_union([g.buffer(_JOINT_M, join_style="mitre") for g in plans]).buffer(
        -_JOINT_M, join_style="mitre")


def overhang(g, w, ring_m: float):
    """The part of the page ``g`` (the footprint already out) that is an
    overhang across the wall ``w`` (its ``poly``, its side bands ``upper`` and
    ``lower``, ``ring_m`` wide): what ends inside the band of one side
    (``classify/wall_clip``, step 2; the smaller where it ends in both), an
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


def far_side_cut(geom, walls: _t.Sequence[WallSides], judge=None, grow_m: float = 0.0,
                 page: bool = False):
    """``geom`` cut back at every wall it reaches: the footprint (grown by
    ``grow_m``, the identity snap's margin, so no snapped vertex lands in
    it) out and the band of the face ``judge`` (default ``geom`` itself)
    holds LESS of out — the road is on one side of a wall.  A ``page`` (a lot,
    no road) loses its :func:`overhang` alone: what runs on past the wall on
    both sides has two levels.  ``geom`` itself when no wall reaches it."""
    if geom is None or geom.is_empty or not walls:
        return geom
    judge = geom if judge is None else judge
    for w in walls:
        if not geom.intersects(w.poly.buffer(w.smear)):
            continue
        up = judge.intersection(w.upper).area if w.upper is not None else 0.0
        lo = judge.intersection(w.lower).area if w.lower is not None else 0.0
        foot = w.poly.buffer(grow_m, join_style="mitre") if grow_m > 0.0 else w.poly
        cut = [foot]
        if page:
            cut.append(overhang(geom.difference(foot), w, w.smear))
        elif up > 0.0 or lo > 0.0:
            cut.append(w.upper if up < lo else w.lower)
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


def smear_sampler(sample: _t.Callable[[np.ndarray, np.ndarray], np.ndarray],
                  walls: _t.Sequence[WallSides], survey=None):
    """``sample`` read past the smear (module doc): a point within a wall's
    ``smear`` of its footprint, in one of its side bands, reads also the
    ground ``smear`` out along its own perpendicular from the wall and
    takes the lower of the two on the lower side, the higher on the upper;
    a point ON a long face is that face's band's, read ``smear`` out along
    the face's outward normal (2120-WF3 W-B: a way split at a piece ends on
    its face).  ``survey`` (the same call: ``dem.on_survey``; given for a pack that
    states no heights, ``Ground.stated``) is read in place of
    ``sample`` within a wall's reach: a grid coarser than the step draws it some
    10 m wide, on past any ``smear`` (MEASURED KBIL 45.802676,-108.536094: 1.8 m
    of step 3 m out on the survey, 0.8 m on the grid).  ``sample`` itself where no
    wall stands."""
    if not walls:
        return sample
    boxes = np.array([w.poly.buffer(w.smear).bounds for w in walls], float)
    past_of = sample if survey is None else survey
    beside = shapely.STRtree([w.poly.buffer(wall_reach_m(w.height_m)) for w in walls])

    def _sample(xs, ys):
        xs = np.asarray(xs, float)
        ys = np.asarray(ys, float)
        z = np.array(sample(xs, ys), dtype=float)
        if survey is not None:
            near = np.unique(beside.query(shapely.points(xs, ys), predicate="intersects")[0])
            z[near] = survey(xs[near], ys[near])
        for k, w in enumerate(walls):
            x0, y0, x1, y1 = boxes[k]
            idx = np.flatnonzero((xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1))
            fix, at = [], []
            for i in idx:
                p = Point(float(xs[i]), float(ys[i]))
                q = nearest_points(w.poly, p)[0]
                d = math.hypot(p.x - q.x, p.y - q.y)
                if d <= 1e-6:
                    got = _on_face(w, p, 1e-6 if survey is None else 0.5)
                    if got is not None:
                        fix.append((int(i), got[0]))
                        at.append(got[1])
                    continue
                side = w.side_of((p.x, p.y))
                if side is None or d >= w.smear:
                    continue
                f = w.smear / d
                fix.append((int(i), side))
                at.append((q.x + (p.x - q.x) * f, q.y + (p.y - q.y) * f))
            if not fix:
                continue
            a = np.asarray(at, float)
            past = np.asarray(past_of(a[:, 0], a[:, 1]), dtype=float)
            for (i, side), zp in zip(fix, past, strict=True):
                if np.isfinite(zp):
                    z[i] = min(z[i], zp) if side == "lower" else max(z[i], zp)
        return z
    return _sample


def _on_face(w: WallSides, p: Point, near: float) -> "tuple[str, tuple] | None":
    """``(side, the point smear out)`` for ``p`` ON one of ``w``'s long faces
    (within ``near`` m, the nearer one first): out along that
    face's outward normal (its right; the footprint lies on its left); ``None``
    off both faces (inside a thicker footprint, or on an end edge)."""
    faces = [(face.distance(p), side, face) for side, face in (
        ("upper", w.upper_face), ("lower", w.lower_face)) if face is not None and face.length]
    for off, side, face in sorted(faces, key=lambda q: q[0]):
        if off > near:
            continue
        s = face.project(p)
        a = face.interpolate(max(0.0, s - 0.5))
        b = face.interpolate(min(face.length, s + 0.5))
        tx, ty = b.x - a.x, b.y - a.y
        n = math.hypot(tx, ty)
        if n <= 1e-9:
            return None
        return side, (p.x + ty / n * w.smear, p.y - tx / n * w.smear)
    return None


def band_setbacks(walls: _t.Sequence[WallSides]) -> tuple[tuple, ...]:
    """THE BAND STOPS SHORT OF THE WALL (#1633 round 3, spec §3 (2)):
    ``(cut, footprint, near_m, beyond, above)`` per wall — a graded band (runway
    zones, the end box, a taxi zone) whose pavement stands farther than
    ``near_m`` (``BEHIND_SHARE x reach``) from the footprint loses ``cut``,
    the footprint and its upper band (``smear`` wide): the hill between the
    band's new edge and the wall's back is the wall slope
    (``planar/wall_slope``, #1661) and grades to the wall's top.  A wall
    AT the pavement edge keeps #1139's plane (``constraints/wall_zone.
    split``) on its upper side -- and THE BAND ENDS AT THE WALL (owner
    RULINGS 2026-11-16n (2), #1934 R4: no pavement or adjacent ground of the
    high side crosses a retaining wall): ``beyond`` is the footprint and
    the strip :func:`_beyond_wall` across it, which a band whose pavement
    lies on the upper side loses (``None`` without a lower face).  ``above``
    is the same across the upper face, for a band whose pavement lies at the
    wall's FOOT (MEASURED KBIL ``KBIL_Wall_G1..10``: taxiway ``pav32``'s lip
    ran up through the wall and held the ground at its top 2 m down)."""
    return tuple((unary_union([w.poly, w.upper]), w.poly,
                  BEHIND_SHARE * wall_reach_m(w.height_m),
                  _beyond_wall(w, w.lower_face), _beyond_wall(w, w.upper_face)) for w in walls
                 if w.upper is not None and not w.upper.is_empty)


def _beyond_wall(w: WallSides, face: LineString | None):
    """The wall's footprint and the ground across it: ``wall_reach_m`` out of
    ``face`` (outward on its right), flat at the wall's ends; ``None`` when
    the face is not read."""
    if face is None or face.is_empty or face.length <= 0.0:
        return None
    strip = face.buffer(-wall_reach_m(w.height_m), single_sided=True, cap_style="flat",
                        join_style="mitre", mitre_limit=2.0)
    return unary_union([w.poly, strip]).buffer(0)
