"""THE GROUND ON EITHER SIDE OF A WALL (``planar/wall_bodies``: the map is cut along them,
and the two sides share no point of one).

Low ground is its own floor to the wall's front face.  Behind the back face, by owner
2026-12-29/30 ("1B, 2A, 3B, 4B"):

* 2A: pavement, a road or the author's ground behind a wall carries its own height to it, and
  comes down to the wall's top where it is higher: the top is a ceiling there, half a metre
  (``shell_rim_ground_m``) over it where there is ground of a height of its own.
* 1B: open ground there is at the survey read past its smear, twice the wall's height back,
  and never over the top; from there it goes on to the survey.
* 3B: ground between two walls close together is a shelf at the front one's top, where the
  author drew none there; else it is his.
* 4B: before a wall's end open ground slopes down to the low side, twice as long as it drops.
  Where pavement or a road comes to the end it keeps its height (:func:`kept_at_ends`), and
  the low ground climbs to it past the end.

Aircraft pavement takes no height from a wall."""
from __future__ import annotations

import numpy as np
import shapely
from scipy.spatial import cKDTree

from ..airport.dem import by_walls
from ..law.tables import pavement_roles, road_family_roles, role_side
from ..model.airport import Airport
from ..model.constraints import Band, Pin, Row, Source
from ..model.planar import PlanarMap
from ..model.structures import AUTHORED_LEVEL, OBJECT_FLOOR_REF, WALL_BODY_REF, WALL_GROUND_REF

__all__ = ["kept_at_ends", "wall_rows"]

GEN = "wall_heights"
#: how far past a wall's end the low ground still leaves a point to the pavement beside it
_PAST_END_M = 3.2
#: a point this near a wall's edge is on it (two points this near are one)
_AT_M = 0.2
#: how far behind a wall another one still makes a shelf of the ground between
_SHELF_M = 9.0
#: what a shelf may be of
_SHELF_ROLES = frozenset({"groundside_pavement", "graded_strip", "retaining_wall"})


def _shifts(planar: PlanarMap, walls) -> np.ndarray:
    """What the solve moved each station by, over what the walls were read at."""
    of = planar.authored_shift or {}
    return np.array([of.get(int(g), 0.0) for g in walls.group]) - walls.lies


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
            if f.role in paved and not _is_floor(f) and not f.ref.startswith(WALL_GROUND_REF):
                here = shapely.make_valid(shapely.Polygon([
                    planar.vertices[v].xy for v in planar.ring_vertices(f.ring)])).intersection(
                        shapely.Point(xy[i]).buffer(1.5))
                if not here.is_empty and (np.array(here.representative_point().coords[0])
                                          - middle) @ walls.toward[k] > 0.0:
                    out.add(ids[i])
    return out


def _shelves(walls) -> tuple[np.ndarray, np.ndarray]:
    """Per station how far behind it a wall it does not reach the top of stands (inf: none),
    and a station of that wall (3B)."""
    reach = np.minimum(walls.smear(), _SHELF_M)
    ray = shapely.linestrings(np.stack([walls.back + 0.8 * walls.toward,
                                        walls.back + reach[:, None] * walls.toward], 1))
    quads, on = walls.bands(0.0, walls.thick)
    a, k = shapely.STRtree(quads).query(ray, predicate="intersects")
    of = on[k, 0]
    good = (np.einsum("ij,ij->i", walls.toward[of], walls.toward[a]) > 0.7) & (
        walls.high[of] > walls.top[a] + 0.3)
    a, k, of = a[good], k[good], of[good]
    d = shapely.distance(shapely.points(walls.back[a]), shapely.intersection(ray[a], quads[k]))
    wide, which = np.full(len(walls), np.inf), np.full(len(walls), -1)
    for i in np.lexsort((-d, a)):               # (the nearest last)
        wide[a[i]], which[a[i]] = d[i], of[i]
    return wide, which


def _his_level(ground, shift, xy) -> float | None:
    """The height of the author's own ground at ``xy`` (``None``: he drew none)."""
    got = [] if ground is None else [
        float(s.at(np.array([xy]))[0]) + shift.get(s.structure, 0.0) for s in ground.ground()
        if s.polygon.dwithin(shapely.Point(xy), 1e-3)]
    return min(got, default=None)


def _shelf_levels(planar: PlanarMap, walls, moved, ground) -> dict[int, float]:
    """The heights of the points of a shelf between two walls (3B)."""
    wide, which = _shelves(walls)
    front = np.flatnonzero(np.isfinite(wide))
    if not len(front):
        return {}
    ids = [v for v in planar.vertices if all(
        f.role in _SHELF_ROLES and not _is_floor(f) for f in _faces(planar, v))]
    xy = np.array([planar.vertices[v].xy for v in ids]).reshape(-1, 2)
    d, near = cKDTree(walls.back[front]).query(xy, distance_upper_bound=_SHELF_M)
    out = {}
    for i in np.flatnonzero(np.isfinite(d)):
        k = int(front[near[i]])
        off = xy[i] - walls.back[k]
        behind = off @ walls.toward[k]
        along = abs(off @ (-walls.toward[k][1], walls.toward[k][0]))
        if along <= 1.0 and -0.1 < behind < wide[k] + 0.1:
            b, his = which[k], _his_level(ground, planar.authored_shift or {}, xy[i])
            out[ids[i]] = his if his is not None else float(
                min(walls.top[k] + moved[k], walls.high[b] + moved[b]))
    return out


def _to_end(walls, k: np.ndarray, drop: np.ndarray) -> np.ndarray:
    """Of the slope down to a wall's end (4B) the share that is left at the stations ``k``:
    1 where the ground stands whole, 0 at the end."""
    out = np.ones(len(k))
    for w in np.unique(walls.wall[k]):
        mine, ends = walls.wall[k] == w, np.flatnonzero(walls.ends & (walls.wall == w))
        if len(ends):
            far = cKDTree(walls.front[ends]).query(walls.front[k[mine]])[0]
            out[mine] = np.clip(far / np.maximum(2.0 * drop[mine], 0.6), 0.0, 1.0)
    return out


def wall_rows(planar: PlanarMap, law, airport: Airport) -> list[Row]:
    """The heights and ceilings behind the walls, and the low level where a wall alone has a
    point of the map in front (module doc)."""
    walls = planar.walls
    if walls is None:
        return []
    air = {r for r in pavement_roles(law) if role_side(law, r) == "airside"}
    ids = [v for v in _carried(planar) if not any(
        f.role in air or _is_floor(f) for f in _faces(planar, v))]
    if not ids:
        return []
    src = Source(GEN, AUTHORED_LEVEL, ("wall body",))
    moved = _shifts(planar, walls)
    xy = np.array([planar.vertices[v].xy for v in ids])
    k, _d, off = walls.nearest(xy)
    thick, high_side = walls.thick[k], off > 0.5 * walls.thick[k]
    top, low = walls.top[k] + moved[k], walls.low[k] + moved[k]
    open_ = np.array([all(f.role in ("retaining_wall", "graded_strip")
                          or f.ref.startswith(WALL_GROUND_REF) for f in _faces(planar, v))
                      for v in ids])
    # 1B, 4B
    smear = walls.smear()[k]
    deep = walls.back[k] + smear[:, None] * walls.toward[k]
    survey = np.asarray(by_walls(airport).dem.z_many(*deep.T), float)
    back = np.clip((off - thick) / smear, 0.0, 1.0)
    level = np.minimum(top, survey)
    level = low + (level - low) * _to_end(walls, k, level - low)
    level = level * (1.0 - back) + survey * back
    shelf = _shelf_levels(planar, walls, moved, airport.authored_ground)
    rows: list[Row] = [Pin(v, z, src) for v, z in shelf.items()]
    slack = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    for i, v in enumerate(ids):
        if v in shelf:
            continue
        if open_[i]:
            z = level[i] if high_side[i] else low[i]
            if np.isfinite(z):
                rows.append(Pin(v, float(z), src))
        elif high_side[i] and off[i] - thick[i] < _AT_M:        # 2A
            rows.append(Band(v, None, float(top[i]) + slack, src))
    return rows
