"""THE GROUND ON EITHER SIDE OF A WALL (``planar/wall_bodies``: the map is cut along them,
and the two sides share no point of one).

Rows are for THE STRIP alone, from a wall's face to the first thing drawn on that side, at most
:data:`NEAR_M` before it and twice the wall's height behind it: ground there lies between the
low side and what bounds it.  Low ground is its own floor to the wall's front face.  Behind the
back face, by owner 2026-12-29/30 ("1B, 2A, 3B, 4B"):

* 2A: pavement, a road or the author's ground behind a wall carries its own height to it, and
  comes down to the wall's top where it is higher: the top is a ceiling there.
* 1B: open ground there is level with the pavement, road or author's ground behind it, as far
  as the survey is smeared, and with none at the survey read past its smear, twice the wall's
  height back; never over the top; from there it goes on to the survey.  Under a floor the
  wall's own model draws there it is half a metre down (:data:`_UNDER_M`).
* 3B: ground between two walls close together is a shelf at the front one's top, where the
  author drew none there; else it is his.
* 4B: before a wall's end open ground slopes down to the low side, twice as long as it drops
  and at most over a third of the wall.
  Where pavement, a road or his ground comes to the end it keeps its height
  (:func:`kept_at_ends`, :func:`_to_end`), and
  the low ground climbs to it past the end.

Aircraft pavement takes no height from a wall."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np
import shapely
from scipy.spatial import cKDTree

from ..geom.authored_ground import STEP_M, undersides
from ..law.tables import pavement_roles, road_family_roles, role_side
from ..model.airport import Airport
from ..model.constraints import Band, Linear, Pin, Row, Source
from ..model.planar import PlanarMap
from ..model.structures import (
    AUTHORED_LEVEL,
    BEHIND_WALL,
    OBJECT_FLOOR_REF,
    WALL_BODY_REF,
    WALL_GROUND_REF,
)
from ..planar.wall_bodies import NEAR_M

__all__ = ["edges_of", "kept_at_ends", "wall_rows"]

GEN = "wall_heights"
#: how far past a wall's end the low ground still leaves a point to the pavement beside it
_PAST_END_M = 3.2
#: a point this near a wall's edge is on it (two points this near are one)
_AT_M = 0.2
#: how far behind a wall another one still makes a shelf of the ground between
_SHELF_M = 9.0
#: ground this much over the low side is the high side's
_STEP_M = 0.7
#: how far our ground stays under a floor a model draws behind its wall (owner 2026-12-29),
#: and how far off a point one is over it
_UNDER_M, _TREAD_M = 0.5, 0.7
#: ground this far behind a wall is seen: a road the pack draws there is not covered
_SEEN_M = 0.5
#: either side of the level open ground follows (an equality is priced both ways)
_SLACK_M = 0.005
# Two walls whose tops differ by less are as high as each other
_AS_HIGH_M = 0.3
#: what a shelf may be of
_SHELF_ROLES = frozenset({"groundside_pavement", "graded_strip", "retaining_wall"})


def _faces(planar: PlanarMap, v: int) -> list:
    return [planar.faces[f] for f in planar.vertices[v].incident_faces]


def _is_floor(face) -> bool:
    return face.ref.startswith(OBJECT_FLOOR_REF)


def _carried(planar: PlanarMap) -> dict[int, bool]:
    """The points of the walls and of the open ground behind them: is it on a wall."""
    out: dict[int, bool] = {}
    for f in planar.faces.values():
        wall = f.ref.startswith(WALL_BODY_REF)
        if wall or f.ref.startswith(WALL_GROUND_REF):
            for ring in (f.ring, *f.holes):
                for v in planar.ring_vertices(ring):
                    out[v] = out.get(v, False) or wall
    return out


def kept_at_ends(planar: PlanarMap, law) -> set[int]:
    """4B: the points past a wall's end where low ground meets pavement or a road that lies on
    the wall's high side: the pavement's, no floor states a height there."""
    walls = planar.walls
    if walls is None or not walls.ends.any():
        return set()
    paved = {*pavement_roles(law), *road_family_roles(law)}
    ends = cKDTree(np.r_[walls.front[walls.ends], walls.back[walls.ends]])
    ids = [v for v, x in planar.vertices.items() if len(x.incident_faces) > 1]
    xy = np.array([planar.vertices[v].xy for v in ids])
    out = set()
    for i in np.flatnonzero(ends.query(xy, distance_upper_bound=_PAST_END_M)[0] < _PAST_END_M):
        faces = _faces(planar, ids[i])
        if not any(map(_is_floor, faces)):
            continue
        k = int(walls.nearest(xy[i])[0][0])
        middle = (walls.front[k] + walls.back[k]) / 2.0
        for f in faces:
            if f.role in paved and not _is_floor(f):
                here = shapely.make_valid(shapely.Polygon([
                    planar.vertices[v].xy for v in planar.ring_vertices(f.ring)])).intersection(
                        shapely.Point(xy[i]).buffer(1.5))
                if not here.is_empty and (np.array(here.representative_point().coords[0])
                                          - middle) @ walls.toward[k] > 0.0:
                    out.add(ids[i])
    return out


def _shelves(walls) -> tuple[np.ndarray, np.ndarray]:
    """Per station how far behind it a wall as high or higher stands (inf: none), and a
    station of that wall (3B)."""
    reach = np.minimum(walls.smear(), _SHELF_M)
    ray = shapely.linestrings(np.stack([walls.back + 0.8 * walls.toward,
                                        walls.back + reach[:, None] * walls.toward], 1))
    quads, on = walls.bands(0.0, walls.thick)
    a, k = shapely.STRtree(quads).query(ray, predicate="intersects")
    of = on[k, 0]
    good = (np.einsum("ij,ij->i", walls.toward[of], walls.toward[a]) > 0.7) & (
        walls.top[of] > walls.top[a] - _AS_HIGH_M)
    a, k, of = a[good], k[good], of[good]
    d = shapely.distance(shapely.points(walls.back[a]), shapely.intersection(ray[a], quads[k]))
    wide, which = np.full(len(walls), np.inf), np.full(len(walls), -1)
    for i in np.lexsort((-d, a)):               # (the nearest last)
        wide[a[i]], which[a[i]] = d[i], of[i]
    return wide, which


def _his_levels(ground, shift) -> _t.Callable[[_t.Any], float | None]:
    """The height of the author's own ground at a point, the lowest (``pick``) of what he drew
    there (``None``: nothing)."""
    shapes = [] if ground is None else list(ground.ground())
    tree = shapely.STRtree([s.polygon for s in shapes])

    def at(xy, pick=min) -> float | None:
        on = tree.query(shapely.Point(xy), predicate="dwithin", distance=1e-3)
        return pick((float(shapes[i].at(np.array([xy]))[0]) + shift.get(shapes[i].structure, 0.0)
                    for i in on), default=None)
    return at


def _shelf_levels(planar: PlanarMap, walls, moved, his_level) -> dict[int, float]:
    """The heights of the points of a shelf between two walls (3B)."""
    wide, which = _shelves(walls)
    front = np.flatnonzero(np.isfinite(wide))
    if not len(front):
        return {}
    ids = [v for v in planar.vertices if all(
        f.role in _SHELF_ROLES and not _is_floor(f) for f in _faces(planar, v))]
    xy = np.array([planar.vertices[v].xy for v in ids]).reshape(-1, 2)
    d, near = cKDTree(walls.back[front]).query(xy, distance_upper_bound=_SHELF_M)
    at, _d, off_at = walls.nearest(xy)
    out = {}
    for i in np.flatnonzero(np.isfinite(d)):
        k = int(front[near[i]])
        off = xy[i] - walls.back[k]
        behind = off @ walls.toward[k]
        along = abs(off @ (-walls.toward[k][1], walls.toward[k][0]))
        if along <= 1.0 and -0.1 < behind < wide[k] + 0.1:
            # (his plan may end a hand short of the walls: KPHX 33.434684,-112.003938)
            b, his = which[k], his_level(xy[i])
            # (what stands on the wall's far face is behind both: KPHX 33.436034,-112.008052)
            if walls.wall[at[i]] == walls.wall[b] and off_at[i] > 0.5 * walls.thick[at[i]]:
                continue
            if his is None:
                his = his_level(xy[i] + (0.5 * wide[k] - behind) * walls.toward[k])
            top = float(min(walls.top[k] + moved[k], walls.high[b] + moved[b]))
            if walls.high[b] < walls.top[k] + _AS_HIGH_M and (
                    his is None or his > top - _AS_HIGH_M or max(
                        his_level(walls.back[k] + s * wide[k] * walls.toward[k], max) or his
                        for s in (0.25, 0.5, 0.75)) > his + _STEP_M):
                # (one step's two walls: open ground, 1B; nor is it a shelf with a ramp of his
                # on it: KPHX 33.436045,-112.007413, the strip behind the ramp fell 4 m)
                continue
            out[ids[i]] = top if his is None else his
    return out


def _open(face) -> bool:
    return face.role in ("retaining_wall", "graded_strip")


def _to_end(walls, k: np.ndarray, drop: np.ndarray, kept: np.ndarray) -> np.ndarray:
    """Of the slope down to a wall's end (4B) the share that is left at the stations ``k``:
    1 where the ground stands whole, 0 at the end; none at the ends ``kept``; at most over
    a third of the wall (KPHX 33.431605,-112.037542: on 6 m the two slopes met, a pit)."""
    out = np.ones(len(k))
    stops = np.flatnonzero(walls.ends & ~kept)
    for w in np.unique(walls.wall[k]):
        mine, ends = walls.wall[k] == w, stops[walls.wall[stops] == w]
        if len(ends):
            far = cKDTree(walls.front[ends]).query(walls.front[k[mine]])[0]
            out[mine] = np.clip(far / np.maximum(
                np.minimum(2.0 * drop[mine], walls.slopes[k[mine]]), 0.6), 0.0, 1.0)
    return out


def edges_of(planar: PlanarMap, xy: _t.Mapping[int, tuple], use: _t.Callable):
    """``(their end vertices, a tree of them)`` of the edges in ``xy`` of the faces
    ``use`` takes, as :func:`_carry` reads them."""
    ends = sorted({(min(p), max(p)) for f in planar.faces.values() if use(f)
                   for vs in (planar.ring_vertices(r) for r in (f.ring, *f.holes))
                   for p in zip(vs, (*vs[1:], vs[0]), strict=True)
                   if p[0] in xy and p[1] in xy and p[0] != p[1]})
    return ends, shapely.STRtree(shapely.linestrings(
        np.array([[xy[a], xy[b]] for a, b in ends], float).reshape(-1, 2, 2)))


def _carry(v: int, xy: tuple[float, float], walls, ends: _t.Sequence[tuple], edges,
            reach: float, source) -> Linear | None:
    """THE GROUND BESIDE A WALL GOES ON TO ITS FACE (owner 2026-12-23: "airside
    meets them at the top, then terrain is cut to their bottom"; the ground flush
    at each level): ``z_v`` is the level of the nearest ground on ``v``'s side of
    the ``walls`` (their footprints' tree) -- the point of ``edges`` (a tree of
    ground's edges, their vertices in ``ends``) nearest to ``v`` that a straight
    line reaches without crossing a wall.  A row on that ground's own vertices,
    so it moves with them and never moves them; ``None`` with none within ``reach``."""
    p = shapely.points(xy)
    near = edges.query(p, predicate="dwithin", distance=reach)
    lines = edges.geometries[near]
    for i in shapely.distance(lines, p).argsort(kind="stable"):
        to = shapely.shortest_line(p, lines[i])
        if v in ends[near[i]] or len(walls.query(to, predicate="crosses")):
            continue
        a, b = ends[near[i]]
        t = float(shapely.line_locate_point(lines[i], shapely.get_point(to, 1), normalized=True))
        return Linear(((v, 1.0), *((u, c) for u, c in ((a, t - 1.0), (b, -t)) if c)),
                      -_SLACK_M, _SLACK_M, source, follows=v)
    return None


class _Behind:
    """The pavement, the roads and the author's ground that have a height of their own."""

    def __init__(self, planar: PlanarMap, walls, law, his_level):
        self.walls, self.xy = walls, {v: q.xy for v, q in planar.vertices.items()}
        paved = {*pavement_roles(law), *road_family_roles(law)}
        self.ends, self.edges = edges_of(planar, self.xy, lambda f: not _open(f) and (
            f.role in paved or _is_floor(f)))
        self.across = shapely.STRtree([w.core for w in walls.footprints()])
        self.z = {}
        for v in {v for e in self.ends for v in e}:
            his = his_level(self.xy[v]) if any(map(_is_floor, _faces(planar, v))) else None
            z = planar.vertices[v].dem_z if his is None else his
            self.z[v] = np.nan if z is None else z

    def row(self, v: int, k: int, reach: float, src) -> tuple[Linear | None, float]:
        """The row of the point ``v`` to what of it it sees that near behind the wall at the
        station ``k`` without looking through one, and about how high that is."""
        got = _carry(v, self.xy[v], self.across, self.ends, self.edges, reach, src)
        to = [(u, -c) for u, c in got.terms if u != v] if got is not None else []
        if not to or (sum(c * np.array(self.xy[u]) for u, c in to)
                      - self.walls.back[k]) @ self.walls.toward[k] < -0.1:
            return None, np.nan
        return got, sum(c * self.z[u] for u, c in to)

    def at_ends(self, low: np.ndarray) -> np.ndarray:
        """The walls' ends it comes to on the high side (``low``: each station's low level)."""
        w, out = self.walls, np.zeros(len(self.walls), bool)
        k = np.flatnonzero(w.ends)
        i, e = self.edges.query(shapely.points(w.back[k]), predicate="dwithin",
                                distance=_PAST_END_M)
        k = k[i]
        near = shapely.get_coordinates(shapely.line_interpolate_point(
            self.edges.geometries[e], shapely.line_locate_point(
                self.edges.geometries[e], shapely.points(w.back[k] + w.toward[k]))))
        z = np.array([[self.z[v] for v in self.ends[q]] for q in e]).reshape(-1, 2).min(1)
        behind = np.einsum("ij,ij->i", near - w.back[k], w.toward[k])
        out[k[(z > low[k] + _STEP_M) & (behind > -0.1)]] = True
        return out


def _floors_behind(walls, k: np.ndarray, xy: np.ndarray, moved: np.ndarray, ground
                   ) -> np.ndarray:
    """The lowest floor the model of the wall at the stations ``k`` draws over each point
    behind it (``Ground.treads``; inf: none)."""
    out = np.full(len(xy), np.inf)
    treads = getattr(ground, "treads", None)
    if treads is None or not len(treads[0]):
        return out
    p, who = treads
    for i, js in enumerate(cKDTree(p[:, :2]).query_ball_point(xy, _TREAD_M)):
        js = [j for j in js if who[j] == walls.group[k[i]]
              and (p[j, :2] - walls.back[k[i]]) @ walls.toward[k[i]] > 0.1]
        if js:
            out[i] = p[js, 2].min() + walls.lies[k[i]] + moved[k[i]]
    return out


def wall_rows(planar: PlanarMap, law, airport: Airport) -> list[Row]:
    """The heights and ceilings behind the walls, and the low level where a wall alone has a
    point of the map in front (module doc)."""
    walls = planar.walls
    if walls is None:
        return []
    air = {r for r in pavement_roles(law) if role_side(law, r) == "airside"}
    ids = np.array([v for v in _carried(planar) if not any(
        f.role in air or _is_floor(f) for f in _faces(planar, v))], int)
    xy = np.array([planar.vertices[v].xy for v in ids]).reshape(-1, 2)
    k, _d, off = walls.nearest(xy)
    near = (off > -NEAR_M) & (off - walls.thick[k] < walls.smear()[k] + _AT_M)
    ids, xy, k, off = ids[near].tolist(), xy[near], k[near], off[near]
    if not ids:
        return []
    src = Source(GEN, AUTHORED_LEVEL, ("wall body",))
    moved = walls.moved(planar)
    his_level = _his_levels(airport.authored_ground, planar.authored_shift or {})
    behind = _Behind(planar, walls, law, his_level)
    thick, high_side = walls.thick[k], off > 0.5 * walls.thick[k]
    top, low = walls.top[k] + moved[k], walls.low[k] + moved[k]
    open_ = np.array([all(map(_open, _faces(planar, v))) for v in ids])
    floor = _floors_behind(walls, k, xy, moved, airport.authored_ground)
    # 1B
    survey = np.minimum(walls.beyond[k], floor - _UNDER_M)
    back = np.clip((off - thick) / walls.smear()[k], 0.0, 1.0)
    level = np.minimum(top, survey)
    # 4B (down to what lies in front there: MEASURED KMRY 36.587006,-121.851073, the head of a
    # stair at a wall 6 m high, and a ditch behind the wall down to the stair's foot)
    drawn_there = {i: his_level(walls.front[i] - 0.3 * walls.toward[i]) for i in np.unique(k)}
    foot = np.fmax(low, [np.nan if (z := drawn_there[i]) is None else z for i in k])
    # (as far back as the wall is seen: a road behind its end keeps the ground beside it)
    share = np.maximum(back, _to_end(walls, k, np.maximum(level - foot, 0.0),
                                     behind.at_ends(walls.low + moved)))
    level = np.maximum(level * (1.0 - back) + survey * back, foot)
    # (KPHX 33.434871,-112.002132: a road he draws 1.4 m behind a wall, 2.1 m under our ground.
    # Nearer the wall it is the wall that is seen, not the ground)
    drawn = getattr(planar, "authored_ground", None)
    if drawn is not None and (roads := drawn.limits()):
        seen = high_side & (off - thick > _SEEN_M)
        level[seen] = np.minimum(level[seen], undersides(roads, xy[seen], float(
            law.tables.emit.identity.min_distinct_spacing_m)) - STEP_M)
    shelf = _shelf_levels(planar, walls, moved, his_level)
    rows: list[Row] = [Pin(v, z, src) for v, z in shelf.items()]
    for i, v in enumerate(ids):
        if v in shelf:
            continue
        if open_[i]:
            z = float(low[i])
            if high_side[i]:
                to, z = behind.row(v, k[i], walls.smear()[k[i]], _dc.replace(
                    src, ruling=BEHIND_WALL))
                cap = float(min(top[i], floor[i]))
                if low[i] + _STEP_M < z < cap:
                    # (as high as what is drawn behind it, and down from there to the end)
                    s = float(share[i])
                    rows += [_dc.replace(to, terms=tuple(
                        (u, c if u == v else s * c) for u, c in to.terms),
                        lo=(1.0 - s) * foot[i] - _SLACK_M, hi=(1.0 - s) * foot[i] + _SLACK_M),
                             Band(v, None, cap, src)]
                    continue
                z = float(min(foot[i], level[i]) + (level[i] - min(foot[i], level[i])) * share[i])
            if np.isfinite(z):
                rows.append(Pin(v, z, src))
        elif high_side[i] and off[i] - thick[i] < _AT_M:        # 2A
            rows.append(Band(v, None, float(top[i]), src))
    return rows
