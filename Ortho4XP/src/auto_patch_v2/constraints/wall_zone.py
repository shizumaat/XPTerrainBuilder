"""A RETAINING WALL SPLITS THE ADJACENT GROUND (owner, issue #1139, KATL
east terminal 33.638963, -84.417003: "a retaining wall ... would override
any adjacent ground ... low level up to the bottom of the wall, high level
flat at the top of the wall"; RULINGS 2026-10-15a (2) "the wall is the
step", 2026-10-15g (B) "the zone goes straight to DEM").

A zone-law row (``constraints/zones`` / ``strips``) ties a ground vertex
``g`` to its pavement FOOT.  At a declared wall that RETAINS ITS HEIGHT
(``PlanarMap.road_terrace['wall']`` with ``retains``; a tunnel mouth's
piece excluded — it bounds the open cut, ``airport/road_ramp``):

* BEYOND THE WALL — the segment ``g`` -> foot crosses the wall (already
  ``wall_release``'s), OR the wall stands just BEHIND the foot, inside the
  pavement (the pavement OVERHANGS the wall's outer face, so the whole zone
  strip lies on the far side and no segment of it crosses): the row is
  released and the ground goes to its own level.  MEASURED KATL (capture on
  901f2f587): ``muro_concreto.obj`` comp 0 (12.01 m) stands 3.1 m inside
  taxiway ``pav14``'s edge; zone-2 vertex v23164, 1 m from the owner's
  lower site, held 299.88 m over a 290.34 m DEM by its row to the edge.
* BEFORE THE WALL — the wall stands on the ray from the foot through ``g``
  within ``reach`` past ``g``: ``g`` is between the pavement and the wall,
  and that ground is ONE PLANE at the edge's level (the band at exactly
  zero, §37 (11) (2)'s quay): flat over to the wall, whichever level the
  pavement is.
* AT THE WALL'S TOP (#1661) — a vertex of a WALL SLOPE (``planar/
  wall_slope``: the graded ground over a wall's upper face) standing on that
  face is held at the wall's top as it sits (:func:`face_top`, the wall's
  ``top_profile``; owner RULINGS 2026-10-29a Q299 (a): "the top of a
  retaining wall, which the hill grades down to, is the wall object's top
  edge as it sits ... the back of the wall is buried").  MEASURED KATL
  ``muro_27R.obj`` (capture on f82de7dfe): its top runs 283.8-292.1 m along
  the face, 0.2-8.1 m over the lidar DEM there — the smeared step the
  released mesh followed.
* AT THE WALL'S FOOT (#1662) — the mirror: a wall-slope vertex standing on
  the wall's LOWER face is held at the wall's bottom edge as it sits
  (:func:`face_foot`, the wall's ``foot_profile``; owner RULINGS 2026-10-03c
  "terrain should be flattened out to the bottom of the wall", 2026-10-27h
  Q188).  MEASURED KATL ``muro_concreto`` (#1662): the foot stands at
  289.5 m and the slumped DEM beside it at 296-301 m, so pavement draped
  there showed through the wall's lower face.

* IN THE WALL (#1600) — a vertex of the wall's FILL (``planar/
  wall_slope``: its footprint less the strip along the lower face) standing
  off both faces is held at the wall's top too (:func:`fill_top`): the back
  of the wall is buried.  MEASURED KATL ``muro_concreto5`` (two sheets
  3.4 m apart with no top): its footprint, left to the mesh, read the
  smeared step as a hole between the plateau (300.49 m) and the pads beside
  it (300.7 m).

Geometry only, read off the published wall records; the rows' own
generators are untouched."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from ..geom import exact
from ..model.constraints import Linear
from ..model.wall_reach import BEHIND_SHARE, FILL_SLOT_M, wall_reach_m, wall_smear_m

__all__ = ["RetainingLine", "retaining_lines", "standing_on", "split", "flat", "foot_ground",
           "face_top", "face_foot", "carried", "fill_top", "fill_wall", "face_vertices", "fill_row",
           "BEHIND_SHARE", "TOP_FACE_M"]

#: how near the upper face a vertex stands ON it: the identity grid's snap
#: (a ring vertex of the wall slope lies on the footprint, snapped)
TOP_FACE_M = 1.0


class RetainingLine(_t.NamedTuple):
    """One pack retaining wall as the adjacent ground reads it."""

    poly: _t.Any
    #: how far it reads ground and pavement: ``max(4 h, 20 m)``
    reach: float
    #: how far a lidar DEM smears its step on either side: the witness's
    #: ring (``airport/wall_class._retains_its_height``, at least 3 m, the
    #: wall's height out)
    smear: float
    #: the record's labelled sides: vertex -> ``"upper"`` / ``"lower"``
    side: dict
    #: the wall's UPPER face line (``airport/wall_sides``), ``None`` when
    #: the record carries none
    upper_face: _t.Any = None
    #: the wall's top as it sits along :attr:`upper_face`, absolute
    #: (``airport/wall_top``: ``(s, z)`` stations), ``None`` when the record
    #: carries none
    top_profile: tuple | None = None
    #: the wall's LOWER face line and its foot along it, absolute
    #: (``airport/wall_top.foot_profile``, #1662), ``None`` when unread
    lower_face: _t.Any = None
    foot_profile: tuple | None = None
    #: who witnessed the low side's ground (``airport/wall_sides``
    #: ``low_side``): ``"sheets"`` when the pack's own sheets name its foot
    low_side: str = ""
    #: the wall's LOWER band (``WallSides.lower``), ``None`` when the record
    #: carries none
    lower_band: _t.Any = None
    #: #2099 F2 P4b: the placement id, and the zero the entrance re-read
    #: seats it at (``None`` for every other wall)
    placement: str = ""
    reseat_z: float | None = None
    #: 2120-W3 F1: a retaining block's fill drop under its upper face
    #: (``airport/wall_sides.WallSides.fill_drop_m``): its fill is carried
    #: by that face (:func:`fill_row`); ``None``: its fill at its top
    #: (:func:`fill_top`)
    fill_drop_m: float | None = None
    #: how far the wall reaches under its top profile, ``None`` where unread
    footing_m: float | None = None
    #: the ground between it and a higher wall close behind, at this one's top
    #: (``WallSides.terrace``)
    terrace: _t.Any = None
    #: where that ground falls to the low side's before the wall ends (``WallSides.ends``)
    ends: tuple = ()


def retaining_lines(walls: _t.Mapping[int, _t.Mapping]) -> list[RetainingLine]:
    """One :class:`RetainingLine` per pack retaining wall (no mouth)."""
    from shapely.geometry import LineString, Polygon
    out = []
    for _k, r in sorted(walls.items()):
        if not r.get("retains") or r.get("mouth") or len(r.get("line") or ()) < 4:
            continue
        g = Polygon(r["line"])
        h = float(r["height_m"])
        side = {int(v): "upper" for v in r.get("upper") or ()}
        side.update({int(v): "lower" for v in r.get("lower") or ()})
        out.append(RetainingLine(g if g.is_valid else g.buffer(0.0),
                                 wall_reach_m(h), wall_smear_m(h), side,
                                 LineString(r["upper_face"]) if r.get("upper_face")
                                 else None,
                                 None if not r.get("top_profile")
                                 else tuple(map(tuple, r["top_profile"])),
                                 LineString(r["lower_face"]) if r.get("lower_face")
                                 else None,
                                 None if not r.get("foot_profile")
                                 else tuple(map(tuple, r["foot_profile"])),
                                 str(r.get("low_side") or ""),
                                 _band(r.get("lower_band")),
                                 str(r.get("placement") or ""),
                                 None if r.get("reseat_z") is None
                                 else float(r["reseat_z"]),
                                 None if r.get("fill_drop_m") is None
                                 else float(r["fill_drop_m"]), r.get("footing_m"),
                                 _band(r.get("terrace")), tuple(r.get("ends") or ())))
    return out


def standing_on(lines: _t.Sequence[RetainingLine], planar,
                levels: _t.Mapping[int, float]) -> list[RetainingLine]:
    """``lines`` with every wall whose footing would hang over the solved
    pavement at its lower face (``levels``: vertex -> level, read along the
    pavement's edges) let down on to it, its top profile with it: "that
    pavement stays and the wall seats on it" (master ruling 2026-12-23; the
    airside is locked, a wall never lifts it).  MEASURED KBIL
    ``KBIL_Wall_A8``: the apron solved 0.7 m under its footing."""
    from shapely.geometry import LineString, Point
    from shapely.strtree import STRtree
    if not levels or all(w.footing_m is None for w in lines):
        return list(lines)
    ends = [(e.a, e.b) for e in planar.edges.values() if e.a in levels and e.b in levels]
    segs = [LineString([planar.vertices[v].xy for v in ab]) for ab in ends]
    tree = STRtree(segs)

    def ground(face) -> list[float]:
        got = []
        for k in range(int(face.length) + 1):
            q = face.interpolate(float(k))
            j = tree.query_nearest(q, max_distance=TOP_FACE_M, all_matches=False)
            if len(j):
                g, (u, v) = segs[int(j[0])], ends[int(j[0])]
                t = g.project(Point(q), normalized=True)
                got.append((1.0 - t) * levels[u] + t * levels[v])
        return got
    out = []
    for w in lines:
        tops = [z for _s, z in w.top_profile or () if z is not None]
        feet = ground(w.lower_face) if tops and w.lower_face is not None \
            and w.footing_m is not None else []
        over = max(tops) - w.footing_m - min(feet) if feet else 0.0
        out.append(w if over <= 0.0 else w._replace(top_profile=tuple(
            (s, None if z is None else z - over) for s, z in w.top_profile)))
    return out


def _band(rings) -> _t.Any:
    """The record's lower band (its parts' exterior rings), ``None`` when
    it carries none."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    parts = [Polygon(c) for c in (rings or ()) if len(c) >= 4]
    parts = [g if g.is_valid else g.buffer(0.0) for g in parts]
    return unary_union(parts) if parts else None


def _foot_xy(r: Linear, xy: _t.Mapping[int, tuple[float, float]], g: int
             ) -> tuple[float, float] | None:
    """The row's pavement foot: its other terms' weighted point."""
    w = [(xy[v], abs(c)) for v, c in r.terms if v != g and v in xy]
    s = sum(c for _p, c in w)
    if not w or s <= 0.0:
        return None
    return (sum(p[0] * c for p, c in w) / s, sum(p[1] * c for p, c in w) / s)


def _on_lower_side(w: RetainingLine, g: int,
                   xy: _t.Mapping[int, tuple[float, float]]) -> bool:
    """``g`` sees the wall's LOWER side: the nearest of the record's labelled
    vertices it reaches without crossing the wall is a lower one (the
    reading ``solve/wall_cut._side_of`` makes)."""
    from shapely.geometry import LineString
    for _d, q in sorted((exact.dist(xy[g], xy[q]), q) for q in w.side if q in xy):
        if not LineString([xy[g], xy[q]]).intersects(w.poly):
            return w.side[q] == "lower"
    return False


def _behind(w: RetainingLine, f: tuple[float, float], g: int,
            xy: _t.Mapping[int, tuple[float, float]], under: _t.Any) -> bool:
    """The pavement OVERHANGS the wall's outer face and ``g`` is past it:
    the wall's nearest point within ``BEHIND_SHARE x reach`` of the foot
    ``f``, on the far side of ``f`` from ``g`` and inside the foot's own
    pavement (``under``, less half a metre), and ``g`` on the wall's lower
    side (:func:`_on_lower_side`).  MEASURED KATL: ``pav14`` runs over
    ``muro_concreto5`` too, 8 m in from its WEST edge, with its west zone
    on the upper side — read without the side, that zone fell 4 m to its
    DEM."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    p = Point(f)
    if under is None or w.poly.distance(p) > BEHIND_SHARE * w.reach:
        return False
    q = nearest_points(w.poly, p)[0]
    gx, gy = xy[g]
    if (q.x - f[0]) * (gx - f[0]) + (q.y - f[1]) * (gy - f[1]) >= 0.0:
        return False
    return bool(under.buffer(-0.5).contains(q)) and _on_lower_side(w, g, xy)


def _foot_upper(w: RetainingLine, f: tuple[float, float], g: int,
                xy: _t.Mapping[int, tuple[float, float]]) -> bool:
    """The pavement foot ``f`` faces the wall's UPPER face: its nearest
    point of the footprint lies on that face (``RetainingLine.upper_face``);
    without one, ``g`` does not see the record's lower side."""
    from shapely.geometry import Point
    if w.upper_face is None:
        return not _on_lower_side(w, g, xy)
    p = Point(f)
    return w.upper_face.distance(p) <= w.poly.exterior.distance(p) + 1e-6


def _ahead(poly, f: tuple[float, float], g: tuple[float, float], reach: float) -> bool:
    """The wall stands on the ray from the foot through ``g``, within
    ``reach`` past ``g``: ``g`` is between the pavement and the wall."""
    from shapely.geometry import LineString
    dx, dy = g[0] - f[0], g[1] - f[1]
    n = exact.hypot(dx, dy)
    if n <= 1e-9:
        return False
    return LineString([g, (g[0] + dx / n * reach, g[1] + dy / n * reach)]).intersects(poly)


def _near_side(r: Linear, xy: _t.Mapping[int, tuple[float, float]], g: int,
               lines: _t.Sequence[RetainingLine],
               paved: _t.Callable[[int], frozenset]) -> Linear | None:
    """The row with its feet ACROSS a retaining wall from ``g`` dropped and
    the rest renormalised, or ``None`` when ``g`` is beyond the wall: every
    foot across it, or a foot across it on the SAME pavement as a foot on
    ``g``'s side (the pavement straddles the wall; ``g`` is past it).  A
    zone row's foot can BLEND two pavement edges (``zones._blend_partner``):
    measured KATL, zone-2 v10114 above ``muro_ladrillo`` blended taxiway
    ``pav14``'s edge (302.5 m) with ``building57``'s rim below the wall
    (293.0 m) — that foot is another level's and is dropped."""
    from shapely.geometry import LineString
    near, far = [], []
    for v, c in r.terms:
        if v == g:
            continue
        seg = LineString([xy[g], xy[v]])
        (far if any(seg.intersects(w.poly) for w in lines) else near).append((v, c))
    if not far:
        return r
    s = sum(-c for _v, c in near)
    if not near or s <= 0.0:
        return None
    if {p_ for v, _c in far for p_ in paved(v)} & {p_ for v, _c in near for p_ in paved(v)}:
        return None
    own = next(c for v, c in r.terms if v == g)
    return _dc.replace(r, terms=((g, own), *((v, c / s * own) for v, c in near)))


def split(r: Linear, xy: _t.Mapping[int, tuple[float, float]],
          lines: _t.Sequence[RetainingLine],
          paved: _t.Callable[[int], frozenset],
          paved_area: _t.Callable[[Linear], _t.Any]) -> tuple[str | None, Linear]:
    """``("beyond", r)`` (release the row), ``("before", flat row)`` (one
    plane at the edge) or ``(None, r)`` — the row kept, its feet across a
    wall dropped — for one zone-law row against the retaining walls.
    ``paved(v)`` is the set of pavement refs a foot vertex stands on,
    ``paved_area(row)`` the area of the pavements its feet stand on."""
    g = r.follows if isinstance(r.follows, int) else None
    if g is None or g not in xy:
        return None, r
    kept = _near_side(r, xy, g, lines, paved)
    if kept is None:
        return "beyond", r
    f = _foot_xy(kept, xy, g)
    if f is None:
        return None, kept
    under = paved_area(kept)
    if any(_behind(w, f, g, xy, under) for w in lines):
        return "beyond", r
    # a floor-only or ceiling-only row (a farther pavement's floor, a road
    # kerb's cap) is not the band and never becomes the plane
    # ...and, on the wall's UPPER side, only for a wall AT the pavement edge
    # (#1139: within ``BEHIND_SHARE x reach`` of the foot).  An upper band
    # whose pavement stands farther back is met by the band's own law and
    # stops ``smear`` short of the upper face (``planar/zones``, #1633
    # round 3 spec §3 (2)): held flat to the wall, the 27R safety area stood
    # a 17 m mesh cliff over the road band.  On the LOWER side the ground
    # runs flat to the wall's foot whatever the distance (#1600's "front":
    # the whole face exposed, no bumps — KATL ``muro_concreto5``)
    from shapely.geometry import Point
    if kept.lo is not None and kept.hi is not None and \
            any(_ahead(w.poly, f, xy[g], w.reach)
                and (w.poly.distance(Point(f)) <= BEHIND_SHARE * w.reach
                     or not _foot_upper(w, f, g, xy))
                for w in lines):
        return "before", flat(kept)
    return None, kept


def face_top(lines: _t.Sequence[RetainingLine], xy: tuple[float, float]) -> float | None:
    """The wall's top as it sits (``RetainingLine.top_profile``) at ``xy``
    where it stands ON a wall's UPPER face — within :data:`TOP_FACE_M` of
    it and nearer it than the rest of the outline — at a station that
    retains a hill; ``None`` elsewhere."""
    import numpy as np
    from shapely.geometry import Point
    p = Point(xy)
    for w in lines:
        if not w.top_profile or w.upper_face is None:
            continue
        d = w.upper_face.distance(p)
        if d <= TOP_FACE_M and d <= w.poly.exterior.distance(p) + 1e-6:
            s_ = w.upper_face.project(p)
            st = [t for t in w.top_profile if t[1] is not None]
            near = min(w.top_profile, key=lambda t: abs(t[0] - s_))
            if near[1] is None or not st:
                return None     # a station that retains no hill
            a = np.asarray(st, float)
            return float(np.interp(s_, a[:, 0], a[:, 1]))
    return None


def face_foot(lines: _t.Sequence[RetainingLine], xy: tuple[float, float]) -> float | None:
    """The wall's foot as it sits (``RetainingLine.foot_profile``) at ``xy``
    where it stands ON a wall's LOWER face — within :data:`TOP_FACE_M` of
    it and nearer it than the upper face (so the strip's corner at the
    wall's end, nearer the end edge, is on it too: measured KATL
    ``muro_concreto``, 0.32 m off the face and 0.23 m off the end) — at a
    station that retains (``wall_sides._foot_retaining``); ``None``
    elsewhere.

    A WALL WHOSE FOOT THE PACK NAMES (``low_side == "sheets"``, #1952) is
    flat at its foot across its whole lower band (``lower_band``, within
    the identity grid's half metre; its ``smear`` of the lower face where
    the record carries no band), not only :data:`TOP_FACE_M` (MEASURED
    KMCI ``Trimsheet-16.obj#2``: 43 outer-ring vertices of the foot strip
    drifted to the old DEM, 299.17-301.07 m over a 299.82 m foot; held to
    ``smear`` alone, 20 stayed off it -- the band's mitred corners stand
    3.83-4.34 m off the face of a 3.81 m wall)."""
    import numpy as np
    from shapely.geometry import Point
    p = Point(xy)
    for w in lines:
        if not w.foot_profile or w.lower_face is None:
            continue
        d = w.lower_face.distance(p)
        other = (w.upper_face.distance(p) if w.upper_face is not None
                 else w.poly.exterior.distance(p))
        if w.low_side != "sheets":
            on = d <= TOP_FACE_M
        elif w.lower_band is not None:
            on = w.lower_band.distance(p) <= 0.5
        else:
            on = d <= w.smear
        if on and d <= other + 1e-6:
            s_ = w.lower_face.project(p)
            st = [t for t in w.foot_profile if t[1] is not None]
            near = min(w.foot_profile, key=lambda t: abs(t[0] - s_))
            if near[1] is None or not st:
                return None     # a station that retains nothing
            a = np.asarray(st, float)
            return float(np.interp(s_, a[:, 0], a[:, 1]))
    return None


def _in_fill(w: RetainingLine, p) -> bool:
    """``p`` stands IN ``w``'s footprint, more than :data:`TOP_FACE_M` off
    the upper face (:func:`face_top` reads it there) and at least half of
    :data:`~..model.wall_reach.FILL_SLOT_M` off the lower face (the slot's
    edge, its fill's)."""
    return bool(w.top_profile) and w.upper_face is not None and w.lower_face is not None \
        and w.poly.distance(p) <= 0.25 * FILL_SLOT_M and w.upper_face.distance(p) > TOP_FACE_M \
        and w.lower_face.distance(p) >= 0.5 * FILL_SLOT_M


def fill_top(lines: _t.Sequence[RetainingLine], xy: tuple[float, float]) -> float | None:
    """The wall's top at ``xy`` where it stands IN a wall's fill
    (:func:`_in_fill`): the top interpolated along the stations that retain
    a hill (a lid over a stretch that retains none); ``None`` elsewhere,
    and in a fill its upper face carries (:func:`fill_wall`)."""
    import numpy as np
    from shapely.geometry import Point
    p = Point(xy)
    for w in lines:
        if w.fill_drop_m is not None or not _in_fill(w, p):
            continue
        st = [t for t in w.top_profile if t[1] is not None]
        if not st:
            return None
        a = np.asarray(st, float)
        return float(np.interp(w.upper_face.project(p), a[:, 0], a[:, 1]))
    return None


def fill_wall(lines: _t.Sequence[RetainingLine], xy: tuple[float, float]
              ) -> RetainingLine | None:
    """2120-W3 F1: the retaining block (``fill_drop_m`` read) whose fill
    holds ``xy`` (:func:`_in_fill`), or ``None``."""
    from shapely.geometry import Point
    p = Point(xy)
    return next((w for w in lines if w.fill_drop_m is not None and _in_fill(w, p)), None)


def face_vertices(w: RetainingLine, xy: _t.Mapping[int, tuple[float, float]]
                  ) -> list[tuple[float, int]]:
    """``[(station, vertex), ...]`` in station order: every vertex of
    ``xy`` standing ON ``w``'s upper face (:func:`face_top`'s test)."""
    import numpy as np
    import shapely
    if w.upper_face is None or not xy:
        return []
    vs = list(xy)
    pts = shapely.points(np.asarray([xy[v] for v in vs], float))
    d = shapely.distance(w.upper_face, pts)
    near = np.flatnonzero(d <= TOP_FACE_M)
    if not len(near):
        return []
    ring = shapely.distance(w.poly.exterior, pts[near])
    keep = near[d[near] <= ring + 1e-6]
    s_ = shapely.line_locate_point(w.upper_face, pts[keep])
    return sorted((float(a), vs[int(k)]) for a, k in zip(s_, keep, strict=True))


def fill_row(w: RetainingLine, v: int, xy: tuple[float, float],
             face: _t.Sequence[tuple[float, int]], source) -> Linear | None:
    """2120-W3 F1, THE FILL IS CARRIED BY ITS UPPER FACE: ``z_v = z_face -
    fill_drop_m``, ``z_face`` interpolated between the two upper-face
    vertices (``face``, :func:`face_vertices`) bracketing ``v``'s station
    (the nearer one alone past either end) -- one plane row, the row type
    :func:`flat` builds; ``None`` without a face vertex."""
    if not face:
        return None
    from shapely.geometry import Point
    s_ = w.upper_face.project(Point(xy))
    lo = [(a, u) for a, u in face if a <= s_]
    hi = [(a, u) for a, u in face if a >= s_]
    if lo and hi and hi[0][0] - lo[-1][0] > 1e-9 and lo[-1][1] != hi[0][1]:
        (a, ua), (b, ub) = lo[-1], hi[0]
        t = (s_ - a) / (b - a)
        terms = ((v, 1.0), (ua, -(1.0 - t)), (ub, -t))
    else:
        terms = ((v, 1.0), ((lo[-1] if lo else hi[0])[1], -1.0))
    drop = -float(w.fill_drop_m)
    return Linear(terms, drop, drop, source, follows=v)


def carried(v: int, xy: tuple[float, float], walls, ends: _t.Sequence[tuple], edges,
            reach: float, source) -> Linear | None:
    """THE GROUND BESIDE A WALL GOES ON TO ITS FACE (owner 2026-12-23: "airside
    meets them at the top, then terrain is cut to their bottom"; the ground flush
    at each level): ``z_v`` is the level of the nearest ground on ``v``'s side of
    the ``walls`` (their footprints' tree) -- the point of ``edges`` (a tree of
    ground's edges, their vertices in ``ends``) nearest to ``v`` that a straight
    line reaches without crossing a wall.  A row on that ground's own vertices,
    so it moves with them; ``None`` with none within ``reach``."""
    import shapely
    p = shapely.points(xy)
    near = edges.query(p, predicate="dwithin", distance=reach)
    lines = edges.geometries[near]
    for i in shapely.distance(lines, p).argsort(kind="stable"):
        to = shapely.shortest_line(p, lines[i])
        if v in ends[near[i]] or len(walls.query(to, predicate="crosses")):
            continue
        a, b = ends[near[i]]
        t = float(shapely.line_locate_point(lines[i], shapely.get_point(to, 1), normalized=True))
        return Linear(((v, 1.0), *((u, c) for u, c in ((a, t - 1.0), (b, -t)) if c)), 0.0, 0.0,
                      source, follows=v)
    return None


def flat(r: Linear) -> Linear:
    """The row as ONE PLANE at its foot's level (the band at exactly zero)."""
    return _dc.replace(r, lo=0.0, hi=0.0)


def foot_ground(dem: _t.Mapping[int, float], xy: _t.Mapping[int, tuple[float, float]],
                lines: _t.Sequence[RetainingLine]) -> dict[int, float]:
    """THE LOWER LEVEL RUNS FLAT TO THE WALL'S FOOT (#1139): the level of
    each released ground vertex (``dem``: vertex -> its DEM sample) — its
    own DEM, except within a wall's ``smear`` of its footprint, where the
    lidar still reads part of the step: there the lower of its own DEM and
    that of the nearest released vertex on its side of the wall past the
    smear.  MEASURED KATL (capture on 901f2f587): zone-1 v23472, 3 m off
    ``muro_concreto``'s foot, DEM 300.47 m against 289.7-290.3 m on the
    ground 12 m out; held at its own DEM it lifted the service road beside
    it 6 m."""
    from shapely.geometry import LineString, Point
    out = dict(dem)
    for w in lines:
        dist = {v: w.poly.distance(Point(xy[v])) for v in dem}
        near = [v for v, d in dist.items() if d < w.smear]
        past = [v for v, d in dist.items() if w.smear <= d <= w.reach]
        for v in near:
            side = [q for q in past
                    if not LineString([xy[v], xy[q]]).intersects(w.poly)]
            if side:
                q = min(side, key=lambda q: (exact.dist(xy[v], xy[q]), q))
                out[v] = min(out[v], float(dem[q]))
    return out
