"""ONE MAP OF UNDERSIDES WHERE THE AUTHOR SHAPED NO GROUND (owner RULINGS
2026-12-21c): the pack's models outside its authored ground, drawn from below
onto one grid.  No object is told from another, grouped, seated or moved.

A model there is placed at a height over the ground at its own origin, so all
heights of the map are over ONE level its connected area has yet to be given
(:func:`with_pads`).  Per cell the map keeps what our ground must stay under;
per area, the plan that stands on the level itself and the origins that have
to lie on it.

Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import dataclasses as _dc
import os
import typing as _t

import numpy as np
import shapely
import shapely.ops
from scipy import ndimage, sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import spsolve

from ..geom.authored_ground import STEP_M, Ground, Shape, undersides
from ..geom.parts import hole_free_parts, line_parts, polygon_parts_with_area
from ..geom.place_matrix import anchor_at, place
from ..law.tables import role_cap, storey_m
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from ..model.road_clearance import design_clearance_m, ribbon_half_width_m
from .deck_signature import is_bridge_way
from .dsf_rows import placement_rows
from .obj8 import parse_obj8, stand_in
from .road_ways import road_ways

__all__ = ["Area", "undersides_of", "with_low_roads", "with_pads"]

#: the grid (m), and what a face within this of the level stands on it (m)
CELL_M = 1.0
ON_LEVEL_M = 0.3
#: a model narrower than this follows the ground it stands on, whatever it is
SMALL_M = 8.0
#: an area smaller than this is given no level (m2)
LEAST_M2 = 100.0
#: heights of the map this near are one surface (m)
_SLICE_M = 0.25
#: a face steeper than this is a wall (the least upward part of its normal)
_LEVEL = 0.35
#: the least points of a seam with the author's ground that say a level
_SEAM_POINTS = 12
#: a slice of the map smaller than this holds no ground down (m2)
_SPECK_M2 = 4.0
#: an underside this far over the survey (m) asks nothing of ground that is
#: never over the survey there
_FAR_M = 1.0
#: a point's kind: of a face seen from above, from below, of a wall
_UP, _DOWN, _FOOT = 0, 1, 2
#: the structure of a shape of ours no structure of the file moves
_NONE = -1


class Area(_t.NamedTuple):
    """One connected area of the map, heights over its own level."""

    #: the plan that stands on the level (floors and wall feet, filled)
    stands: _t.Any
    #: the origins of its models
    origins: np.ndarray
    #: ``(height, plan)``: what our ground stays under
    over: tuple[tuple[float, _t.Any], ...]
    #: the height of the author's ground its faces at the level come within
    #: the object pad of, and the structure of that ground; ``None``: none
    level: "float | None" = None
    structure: int = 0
    #: of that contact: the share that agrees, its points, his lowest, highest
    contact: tuple = ()


def undersides_of(pack_root: str, texts: _t.Mapping[str, str], ground: Ground, to_xy,
                  reach: float) -> tuple[Area, ...]:
    """The areas of the pack's DSF dumps ``texts`` (by DSF) outside ``ground``.  Models
    are one area where they stand on one patch of ground; what only passes
    overhead joins nothing (MEASURED KPHX: the elevated track made one area of
    hangars and garages 1.5 km apart, 8 m under their ground).  A patch's level
    is the one a model of it moves at with a group (``airport/authored_links``;
    with two it is parted, :func:`_by_level`; a group on one level that has no
    height of his says none, but where it shares a patch with one that has and
    was found off that one's level: MEASURED KPHX's fire station, found 4.7 m
    over the road level, stood on the pad of the garages there), else his
    ground within ``reach``
    (the object pad) of its faces at the level."""
    own = ground.plan
    shapely.prepare(own)
    free = {k for k, apart in ground.unstated().items() if apart <= ON_LEVEL_M}
    pts, origins, of, held = _placed(pack_root, texts, own, to_xy, {
        (p.dsf, r): (p.z, p.group) for p in ground.placed if not p.fixed for r in p.rows})
    if not len(pts):
        return ()
    lo = pts[:, :2].min(0) - 2.0 * CELL_M
    size = tuple(np.ceil((pts[:, :2].max(0) + 2.0 * CELL_M - lo) / CELL_M).astype(int) + 1)
    i, j = ((pts[:, :2] - lo) / CELL_M).astype(int).T
    on = _on_level(pts, of, i, j)
    level = np.zeros(size, bool)
    level[i[on], j[on]] = True
    stands = ndimage.binary_fill_holes(ndimage.binary_closing(np.pad(level, 2), iterations=2)
                                       )[2:-2, 2:-2]
    lab, n = ndimage.label(stands, np.ones((3, 3)))
    fl = on & (pts[:, 3] == _UP)
    lab, n = _one_plan(lab, n, of[fl], i[fl], j[fl])
    unsaid = np.isin(held[:, 1], list(free))
    said = np.where(unsaid[:, None], (np.nan, _NONE), held)
    lab, n = _by_level(lab, n, _levels(said)[of], on, pts[:, 2], i, j)
    off = _off_his(lab[i[on], j[on]], held[of[on]], unsaid[of[on]])
    held = np.where(np.isin(held[:, 1], off)[:, None], held, said)
    if off:
        lab, n = _by_level(lab, n, _levels(held)[of], on, pts[:, 2], i, j)
    # each model belongs to the patch most of it stands on, one that stands on
    # none (a deck, a track) to itself
    home = n + 1 + np.arange(len(origins))
    pair, count = np.unique(of[on].astype(np.int64) * (n + 1) + lab[i[on], j[on]],
                            return_counts=True)
    who, where = np.divmod(pair[np.argsort(count, kind="stable")], n + 1)
    home[who[where > 0]] = where[where > 0]         # (the most of its points come last)
    x, y = (lo[k] + CELL_M * (np.arange(size[k]) + 0.5) for k in (0, 1))
    ours = ~shapely.contains_xy(own, *np.meshgrid(x, y, indexing="ij"))
    seam = _seam(ground, pts, reach)
    order = np.argsort(home[of], kind="stable")
    cuts = np.flatnonzero(np.diff(home[of][order])) + 1
    patch = ndimage.find_objects(lab)
    out = []
    for mine in np.split(order, cuts):
        k = int(home[of[mine[0]]])
        a, b = i[mine], j[mine]
        box = (slice(a.min(), a.max() + 1), slice(b.min(), b.max() + 1))
        if k <= n:
            box = tuple(slice(min(p.start, q.start), max(p.stop, q.stop))
                        for p, q in zip(box, patch[k - 1], strict=True))
        here = (lab[box] == k) & ours[box]
        z = _held_down(pts[mine], a - box[0].start, b - box[1].start, here.shape,
                       level[box]) if len(mine) else np.full(here.shape, np.inf)
        z[~ours[box]] = np.inf
        if (here | np.isfinite(z)).sum() * CELL_M ** 2 < LEAST_M2:
            continue
        corner = lo + CELL_M * np.array([p.start for p in box])
        step = np.floor(z / _SLICE_M)
        # (a model that stands on no patch is given no level)
        at = _level(seam, mine) if k <= n else (None, 0, ())
        known = mine[on[mine] & np.isfinite(held[of[mine], 0])]
        if k <= n and len(known):
            h, whose = map(float, held[np.bincount(of[known]).argmax()])
            at = round(h, 3), int(whose), at[2] or (1.0, len(known), h, h)
        out.append(Area(_plan(here, corner), origins[home == k], tuple(
            (float(z[m].min()), _plan(m, corner)) for h in np.unique(step[np.isfinite(step)])
            for m in [step == h]), *at))
    return tuple(out)


def _on_level(pts: np.ndarray, of, i, j) -> np.ndarray:
    """Which points stand on the level: those at it, and a wall's under it
    with more of its model over them (a skirt let into the ground).  A model
    that is itself under the level there lies on lower ground (MEASURED KPHX:
    the walls of a track 5.5 m down carried a pad of ours over its rails)."""
    at = np.abs(pts[:, 2]) <= ON_LEVEL_M
    under = np.flatnonzero((pts[:, 3] == _FOOT) & (pts[:, 2] < -ON_LEVEL_M))
    over = pts[:, 2] >= -ON_LEVEL_M
    rows, cols = int(i.max()) + 3, int(j.max()) + 3
    key = (of.astype(np.int64) * rows + i + 1) * cols + j + 1
    drawn = np.unique(key[over])
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            at[under] |= np.isin(key[under] + a * cols + b, drawn)
    return at


def _one_plan(lab: np.ndarray, n: int, of, i, j) -> tuple[np.ndarray, int]:
    """``(lab, n)`` with the patches a model's floor at the level lies on made
    one: it is drawn at one level (MEASURED KPHX: Terminal 4's floor north of
    the patch most of it stands on had no pad, our apron 7 m over it).  A wall
    joins nothing: a track's piers stand where they stand."""
    pair = np.unique(of.astype(np.int64) * (n + 1) + lab[i, j])
    who, where = np.divmod(pair[pair % (n + 1) > 0], n + 1)
    same = np.flatnonzero(who[1:] == who[:-1])
    _k, one = connected_components(sparse.coo_matrix(
        (np.ones(len(same)), (where[same], where[same + 1])), shape=(n + 1, n + 1)), directed=False)
    to = np.zeros(n + 1, int)
    to[1:] = np.unique(one[1:], return_inverse=True)[1].ravel() + 1
    return to[lab], int(to.max())


def _off_his(patch: np.ndarray, held: np.ndarray, unsaid: np.ndarray) -> list[float]:
    """The structures of no height of his (``unsaid``) found off his level
    where they stand: on the patch with a level of his that most of one lies
    on.  Per point on its level the ``patch`` it is in and its model's
    ``held`` (level, structure)."""
    his = ~unsaid & np.isfinite(held[:, 0]) & (patch > 0)
    beside = unsaid & np.isin(patch, np.unique(patch[his]))
    out = []
    for k in np.unique(held[beside, 1]):
        mine = beside & (held[:, 1] == k)
        there = his & (patch == np.bincount(patch[mine]).argmax())
        if abs(np.median(held[mine, 0]) - np.median(held[there, 0])) > ON_LEVEL_M:
            out.append(k)
    return out


def _levels(held: np.ndarray) -> np.ndarray:
    """Per model of ``held`` (level, structure) the number of its level: the
    models of one structure at one height share it; 0: no level of its own."""
    out = np.zeros(len(held), int)
    known = np.flatnonzero(np.isfinite(held[:, 0]))
    if len(known):
        known = known[np.lexsort(held[known].T)]
        z, whose = held[known].T
        out[known] = 1 + np.cumsum(np.r_[0, (np.diff(whose) != 0) | (np.diff(z) > ON_LEVEL_M)])
    return out


def _by_level(lab: np.ndarray, n: int, level, on, z, i, j) -> tuple[np.ndarray, int]:
    """``(lab, n)`` with a patch that models of two known levels stand on
    parted between them, each cell to the one of them drawn lowest over it,
    else to the nearest: a site on two levels has a pad on each (MEASURED KPHX:
    Terminal 4's piers stood 5.6 m over the one pad they shared with the
    garages on the road level under them).  Per point its model's
    ``level`` (0: none), whether it is ``on`` it, ``z`` over it, its cell ``i, j``."""
    many = int(level.max(initial=0)) + 1
    known = level > 0
    level, on, i, j = level[known], on[known], i[known], j[known]
    pair = lab[i, j].astype(np.int64) * many + level
    stand = np.unique(pair[on])
    patch, count = np.unique(stand // many, return_counts=True)
    parted = patch[(patch > 0) & (count > 1)]
    at = np.flatnonzero(np.isin(pair, stand) & np.isin(pair // many, parted))
    at = at[np.argsort(-np.abs(z[known][at]), kind="stable")]       # (the lowest comes last)
    whose = np.zeros(lab.shape, int)
    whose[i[at], j[at]] = level[at]
    boxes = ndimage.find_objects(lab)
    for k in parted:
        box = boxes[k - 1]
        here = lab[box] == k
        near = ndimage.distance_transform_edt(~(here & (whose[box] > 0)), return_distances=False,
                                              return_indices=True)
        own = whose[box][tuple(near)]
        for q in np.unique(own[here])[1:]:
            n += 1
            lab[box][here & (own == q)] = n
    return lab, n


def _held_down(p: np.ndarray, i, j, size, level: np.ndarray) -> np.ndarray:
    """Per cell the height our ground stays under (inf: none) of the points
    ``p`` in the cells ``i, j``: the lowest face over the level, or the floor
    seen from above under it where nothing at the level lies over that."""
    z, kind = p[:, 2], p[:, 3].astype(int)
    low, sunk = np.full(size, np.inf), np.full(size, -np.inf)
    flat, up = kind != _FOOT, (kind == _UP) & (z < -ON_LEVEL_M)
    np.minimum.at(low, (i[flat], j[flat]), z[flat])
    np.maximum.at(sunk, (i[up], j[up]), z[up])
    return np.where(np.isfinite(sunk) & ~level, sunk, np.where(low > ON_LEVEL_M, low, np.inf))


def _seam(ground: Ground, pts: np.ndarray, reach: float) -> tuple:
    """``(height, structure)`` per point: of a face seen from above or a
    wall's foot, at the level and within ``reach`` of the author's ground, his
    height at the nearest point of it (nan: none).  A roof or a track over his
    ground says nothing (MEASURED x1 KMRY: roof points 11.5 m up put the
    terminal 11.7 m under his apron)."""
    his = ground.ground()
    edge = shapely.STRtree([s.polygon for s in his])
    up = np.flatnonzero((pts[:, 3] != _DOWN) & (np.abs(pts[:, 2]) <= ON_LEVEL_M))
    q, on = edge.query(shapely.points(pts[up, :2]), predicate="dwithin", distance=reach)
    q, first = np.unique(q, return_index=True)
    on = on[first]
    z = np.empty(len(q))
    for k in np.unique(on):
        m = on == k
        near = shapely.shortest_line(shapely.points(pts[up[q[m]], :2]), his[int(k)].polygon)
        z[m] = his[int(k)].at(shapely.get_coordinates(near)[1::2])
    at = np.full(len(pts), np.nan)
    at[up[q]] = z
    whose = np.zeros(len(pts), int)
    whose[up[q]] = [his[int(k)].structure for k in on]
    return at, whose


def _level(seam: tuple, mine: np.ndarray) -> tuple["float | None", int, tuple]:
    """The height of his ground most of the seam points ``mine`` agree on,
    its structure and :attr:`Area.contact`; ``None`` where fewer than
    :data:`_SEAM_POINTS` do (MEASURED KPHX: Terminal 4's right level has 23 %
    of its contact, the rest his ramps)."""
    at = seam[0][mine]
    ok = np.isfinite(at)
    v = at[ok]
    if len(v) < _SEAM_POINTS:
        return None, 0, ()
    best = max(np.unique(np.round(v, 1)), key=lambda c: (np.abs(v - c) <= 0.15).sum())
    with_it = np.abs(v - best) <= 0.15
    if with_it.sum() < _SEAM_POINTS:
        return None, 0, ()
    whose = int(np.bincount(seam[1][mine][ok][with_it]).argmax())
    return (round(float(np.median(v[with_it])), 3), whose,
            (round(float(with_it.mean()), 3), len(v), round(float(v.min()), 3),
             round(float(v.max()), 3)))


def with_low_roads(ground: Ground, ways, pavements, drawn, dem, law) -> Ground:
    """``ground`` with a ground of ours along each mapped road that the survey
    shows a storey under the pavement beside it (owner 2026-12-23: "a road
    between two walls that climbs from the lower level, under a bridge, and up
    to apron level"): at the survey, under a deck with a road's clearance
    (the survey shows the deck there, not the road), no steeper than a road may
    be, on till it is up with what lies beside it.  A pad lower than the road
    keeps its place: his models stand on it (``drawn``: the ground
    :func:`with_pads` makes, its pads and undersides).  A ``step`` stands
    along its side wherever that is higher.  His own ground stays his; the road
    moves with his nearest structure.  A road that runs on onto his ground a
    storey over the survey is up there, and the survey shows what it crosses
    (MEASURED KPHX: the ramp at the west end, 7 m over the track's cut).
    MEASURED KPHX: the road between the rails and the fire station had one edge
    with the apron and stood at it, 5 m over its lane."""
    his = ground.ground()
    if not his:
        return ground
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    paved = shapely.union_all([shapely.make_valid(shapely.Polygon(p.outer, p.holes))
                               for p in pavements if len(p.outer) > 2])
    shapely.prepare(paved)
    taken = shapely.union_all([s.polygon for s in his])
    near = shapely.STRtree([s.polygon for s in his])
    decks = (*ground.of("deck"), *drawn.limits())
    pads = [s for s in drawn.shapes if s.n in drawn.added]
    under = shapely.STRtree([s.polygon for s in pads])
    bridges = [shapely.LineString(w.points).buffer(ribbon_half_width_m(w.tags, law))
               for w in ways if len(w.points) > 1 and is_bridge_way(w.tags)]
    spans = shapely.union_all(bridges)
    shapely.prepare(spans)
    n = max(s.n for s in ground.shapes)
    new: list[Shape] = []
    near_paved, joined = [], set()
    roads = road_ways(ways)
    for r in roads:
        near_paved.append(paved.intersects(
            r[1].buffer(ribbon_half_width_m(r[0].tags, law) + reach)))
        if near_paved[-1]:
            joined.update(r[1].coords)
    beyond = [r for r, near_by in zip(roads, near_paved, strict=True)
              if not near_by and not joined.isdisjoint(r[1].coords)]
    roads = [r for r, near_by in zip(roads, near_paved, strict=True) if near_by]
    if not roads:
        return ground
    for (w, line), (s, z) in zip(roads, _low_network(
            [*roads, *beyond], decks, bridges, dem, law), strict=False):
        half = ribbon_half_width_m(w.tags, law)
        beside = _beside(line, s, half, reach, paved, dem, (pads, under), spans)
        along = line.interpolate(s)
        xy = shapely.get_coordinates(along)
        over = np.full(len(s), -np.inf)
        for k, j in near.query(along, predicate="intersects").T:
            over[k] = max(over[k], float(np.ravel(his[j].at(xy[k:k + 1]))[0]) - z[k])
        up = np.nan_to_num(beside, nan=-np.inf) - z
        for a, b in _low_runs(up, np.asarray(dem.z_many(*xy.T), float), beside, storey_m(law)):
            run = shapely.ops.substring(line, s[a], s[b])
            strip = run.buffer(half, cap_style="flat")
            for k in under.query(strip, predicate="intersects"):
                mid = shapely.intersection(strip, pads[k].polygon).representative_point()
                if np.interp(line.project(mid), s, z) > pads[k].z[0] + ON_LEVEL_M:
                    strip = shapely.difference(strip, pads[k].polygon)
            for p in polygon_parts_with_area(shapely.difference(strip, taken), LEAST_M2):
                if (over[shapely.dwithin(along, p, 2.0 * CELL_M)] >= storey_m(law)).any():
                    continue
                xy = shapely.get_coordinates(shapely.segmentize(p.exterior, 2.0 * CELL_M))[:-1]
                at = shapely.line_locate_point(line, shapely.points(xy))
                of = int(near.query_nearest(p)[0])
                n += 1
                new.append(Shape("floor", his[of].structure, n, tuple(map(tuple, xy.tolist())),
                                 tuple(np.round(np.interp(at, s, z), 3).tolist()),
                                 cls="road strip"))
                taken = shapely.union(taken, p)
                side = shapely.union_all([run.offset_curve(q) for q in (half, -half)])
                walled = shapely.union_all([
                    shapely.ops.substring(line, s[k], s[k + 1]).buffer(2.0 * half)
                    for k in range(a, b) if max(up[k], up[k + 1]) > ON_LEVEL_M])
                for e in line_parts(p.exterior.intersection(side.buffer(STEP_M))
                                    .intersection(walled)):
                    if e.length > CELL_M:
                        q = shapely.get_coordinates(e)
                        n += 1
                        new.append(Shape("step", his[of].structure, n,
                                         tuple(map(tuple, q.tolist())),
                                         tuple(new[-1].z[:1]) * len(q), meets="airside"))
    return _dc.replace(ground, shapes=(*ground.shapes, *new), added=ground.added | {
        q.n for q in new if q.kind == "floor"})


def _beside(line, s: np.ndarray, half: float, reach: float, paved, dem, ours, spans
            ) -> np.ndarray:
    """The highest pavement within ``reach`` of the sides of the road ``line``
    at each station ``s`` (nan: none), read off the survey; no higher than a
    pad of ``ours`` (the pads, a tree of them) where one lies, nor under a
    mapped bridge (``spans``) with one beside it: the survey shows what is over
    them (MEASURED KPHX: the ramps over Terminal 4's road level, its pads 3 m
    under the survey; a road between two of them stood 3 m over both)."""
    xy = shapely.get_coordinates(line.interpolate(s))
    on = shapely.get_coordinates(line.interpolate(np.minimum(s + CELL_M, line.length))
                                 ) - shapely.get_coordinates(line.interpolate(
                                     np.maximum(s - CELL_M, 0.0)))
    out = np.c_[-on[:, 1], on[:, 0]] / np.maximum(np.hypot(*on.T), 1e-9)[:, None]
    far = np.arange(half + CELL_M, half + reach + CELL_M, CELL_M)
    q = xy[:, None] + np.r_[far, -far][None, :, None] * out[:, None]
    z = np.asarray(dem.z_many(*q.reshape(-1, 2).T), float)
    pads, tree = ours
    at, k = tree.query(shapely.points(q.reshape(-1, 2)), predicate="within")
    pad = np.full(len(z), np.inf)
    np.minimum.at(pad, at, np.array([p.z[0] for p in pads])[k])
    side = np.repeat(pad.reshape(-1, len(far)).min(axis=1), len(far))
    z = np.minimum(z, np.where(shapely.contains_xy(spans, *q.reshape(-1, 2).T), side, pad))
    z[~shapely.contains_xy(paved, *q.reshape(-1, 2).T)] = -np.inf
    beside = z.reshape(len(s), -1).max(axis=1)
    return np.where(np.isfinite(beside), beside, np.nan)


def _low_network(roads: _t.Sequence, decks, bridges, dem, law) -> list[tuple]:
    """``(stations, height)`` along each of ``roads`` (``(way, line)``), read as
    one network: roads that share a point share its height.  A road is at the
    survey; under a mapped bridge or a deck the survey shows that, and the road
    is on the line between the open stretches on every side, never over the
    survey; under a deck it can reach it keeps a road's clearance; and it is no
    steeper than a road may be.  The cover goes on where the survey stays higher
    than a road reaches from the open: the roof next to the bridge.  MEASURED
    KDFW: the lower road at Terminal D reads 175 in the open, 182 under the
    upper one."""
    cap = role_cap(law, "service_road").longitudinal
    at = []
    for _w, line in roads:
        turn = np.r_[0.0, np.cumsum(np.hypot(*np.diff(shapely.get_coordinates(line), axis=0).T))]
        at.append(np.unique(np.r_[turn[:-1], np.linspace(0.0, line.length, max(
            2, int(np.ceil(line.length / (2.0 * CELL_M))) + 1))]))
    pts = [shapely.get_coordinates(line.interpolate(s))
           for (_w, line), s in zip(roads, at, strict=True)]
    _u, first, node = np.unique(np.round(np.concatenate(pts), 2), axis=0,
                                return_index=True, return_inverse=True)
    xy = np.concatenate(pts)[first]
    of = np.split(node, np.cumsum([len(s) for s in at])[:-1])
    pair = np.unique(np.sort(np.concatenate([np.c_[k[:-1], k[1:]] for k in of]), axis=1), axis=0)
    pair = pair[pair[:, 0] != pair[:, 1]]
    d = np.maximum(np.hypot(*(xy[pair[:, 0]] - xy[pair[:, 1]]).T), 1e-3)
    n = len(xy)

    def reached(z: np.ndarray) -> np.ndarray:
        """The highest a road at or under ``z`` everywhere can be."""
        lo = float(z.min()) - 1.0
        g = sparse.csr_matrix((np.r_[cap * d, z - lo], (np.r_[pair[:, 0], np.full(n, n)],
                                                       np.r_[pair[:, 1], np.arange(n)])),
                              shape=(n + 1, n + 1))
        return dijkstra(g, directed=False, indices=n)[:n] + lo

    survey = np.asarray(dem.z_many(*xy.T), float)
    under, clear = np.zeros(n, bool), np.full(n, np.inf)
    over = shapely.STRtree(bridges)
    for (w, _line), k in zip(roads, of, strict=True):
        under[k[over.query(shapely.points(xy[k]), predicate="dwithin",
                           distance=ribbon_half_width_m(w.tags, law))[0]]] = True
        clear[k] = np.minimum(clear[k], undersides(decks, xy[k], 0.0)
                              - design_clearance_m(w.tags, law))
    top = reached(survey)
    # (a road the pack draws on the ground is no deck over it: under one the
    # road comes down to that height near by)
    deck = clear < survey
    web = sparse.csr_matrix((d, tuple(pair.T)), shape=(n, n))
    for k in np.flatnonzero(deck):
        far = dijkstra(web, directed=False, indices=k, limit=(survey[k] - clear[k]) / cap)
        deck[k] = survey[np.isfinite(far)].min() <= clear[k]
    on = under | deck | (survey > top + ON_LEVEL_M)
    both = on[pair].all(axis=1)
    part = connected_components(sparse.csr_matrix(
        (np.ones(both.sum()), tuple(pair[both].T)), shape=(n, n)), directed=False)[1]
    on &= np.isin(part, part[under | deck])
    whole = connected_components(sparse.csr_matrix(
        (np.ones(len(pair)), tuple(pair.T)), shape=(n, n)), directed=False)[1]
    on &= np.isin(whole, whole[~on])
    low = survey.copy()
    if on.any():
        a = sparse.csr_matrix((1.0 / d, tuple(pair.T)), shape=(n, n))
        a = a + a.T
        lap = (sparse.diags(np.asarray(a.sum(axis=1)).ravel()) - a).tocsr()[on]
        low[on] = np.minimum(survey[on], spsolve(lap[:, on].tocsc(),
                                                 -lap[:, ~on] @ survey[~on]))
    low = reached(np.where(deck, np.minimum(low, clear), low))
    return [(s, low[k]) for s, k in zip(at, of, strict=True)]


def _low_runs(up: np.ndarray, survey, beside, storey: float) -> list[tuple[int, int]]:
    """The stretches ``(first, last)`` of a road that lie under what is beside
    them (``up`` over the road), each with a place the ``survey`` itself shows a
    ``storey`` under ``beside``."""
    deep = beside - survey >= storey
    out = []
    for r in np.split(np.arange(len(up)), np.flatnonzero(np.diff(up > ON_LEVEL_M)) + 1):
        if up[r[0]] > ON_LEVEL_M and deep[r].any() and len(r) > 1:
            out.append((int(r[0]), int(min(r[-1] + 1, len(up) - 1))))
    return out


def with_pads(ground: Ground, areas: _t.Sequence[Area], dem) -> Ground:
    """``ground`` with one flat pad under each patch models stand on, and what
    our ground stays under as derived decks (:meth:`Ground.limits`).  A patch
    with a level is at it and moves with his structure; one with none, of
    :data:`LEAST_M2` or more, is one of our own building pads, flat at the
    level its frontage gives it (``authored_ground.buildings``) -- MEASURED
    KMRY: hangars on an apron the law holds 3 m over the survey, their pads
    pinned at the survey, had no legal solve.  Nothing else gets a pad, a level
    or a structure: under a model that stands on no patch our ground only stays
    below it, at the survey under its origin (MEASURED x1: such pins put two
    levels 12.7 / 17.1 / 22.3 m apart on one place at KMRY / KPHX / KDFW).  An
    origin off its pad is given a disc of it, never inside another pad.  Each
    pad's record is :attr:`Ground.pads`."""
    n = max((s.n for s in ground.shapes), default=-1)
    his = set(ground.moving())
    keep = sorted((k for k, a in enumerate(areas)
                   if len(a.origins) and (a.level is not None or a.stands.area >= LEAST_M2)),
                  key=lambda k: -areas[k].stands.area)
    plans = shapely.STRtree([areas[k].stands for k in keep])
    # (a road of ours has its own height: no pad lies over it)
    roads = shapely.union_all([s.polygon for s in ground.shapes if s.n in ground.added])
    laid = level_pads = shapely.Polygon()
    new: list[Shape] = []
    pads: list[dict] = []
    for k in [*keep, *sorted(set(range(len(areas))) - set(keep))]:
        a = areas[k]
        if not len(a.origins):
            continue
        survey = float(np.nanmedian(np.asarray(dem.z_many(*a.origins.T), float)))
        level = round(a.level if a.level is not None else survey, 3)
        if not np.isfinite(level):
            continue
        of = a.structure if a.level is not None else _NONE

        def add(kind: str, q, h: "float | None", of: int = of) -> list[int]:
            nonlocal n
            out = []
            # (a court of a pad at a level may be another pad's ground)
            for p in (hole_free_parts if kind == "pad" and h is not None
                      else polygon_parts_with_area)(q, _SPECK_M2):
                pts = tuple(map(tuple, shapely.get_coordinates(p.exterior)[:-1].tolist()))
                n += 1
                out.append(n)
                new.append(Shape(kind, of, n, pts, () if h is None else (h,) * len(pts),
                                 (h,) * len(pts) if kind == "deck" else (), derived=kind == "deck"))
            return out
        if k in keep:
            plan, disc, inside = _discs(a, k, keep, plans, laid)
            laid = shapely.union(laid, disc)
            plan = shapely.difference(plan, roads)
            if a.level is not None:                 # (the larger pad's edge, where two meet)
                plan = shapely.difference(plan, level_pads)
                level_pads = shapely.union(level_pads, plan)
            parts = add("pad", plan, None if a.level is None else level)
            c = (a.stands if not a.stands.is_empty else plan).representative_point()
            pads.extend([{"n": parts,
                         "level": None if a.level is None else level, "survey": round(survey, 3),
                         "contact": a.contact, "xy": (c.x, c.y), "m2": round(plan.area),
                         "models": len(a.origins), "outside": int((~inside).sum()),
                         "in_other": int(inside.sum()),
                         "own_shift": a.level is not None and of not in his, "clash": 0.0}
                         ] if parts else [])
        for h, q in a.over:
            # (far over the survey nothing of ours comes near it)
            xy = shapely.get_coordinates(q)
            if q.area >= _SPECK_M2 and level + h < np.nanmax(
                    np.asarray(dem.z_many(xy[:, 0], xy[:, 1]), float)) + _FAR_M:
                add("deck", q, round(level + h, 3))
    _clashes(new, pads)
    return _dc.replace(ground, shapes=(*ground.shapes, *new), pads=tuple(pads),
                       added=ground.added | {s.n for s in new if s.kind == "pad" and s.z})


def _discs(a: Area, k: int, keep: list, plans, laid) -> tuple:
    """``(plan, discs, in another)``: area ``a``'s standing plan with a disc
    round each origin off it, the discs, and per such origin whether it lies
    in another pad -- the other plans of ``keep`` (``plans``), or a disc
    ``laid`` before (the larger plan's first) -- where it is given none
    (MEASURED x1 KPHX: three rows at one origin, three discs, 5.2 m apart)."""
    off = a.origins[~shapely.contains_xy(a.stands, *a.origins.T)]
    disc = np.asarray(shapely.buffer(shapely.points(off), 1.5 * CELL_M), object)
    _hit, near = plans.query(disc, predicate="intersects")
    other = np.asarray(plans.geometries)[near[np.asarray(keep)[near] != k]]
    them = shapely.union_all([*other, laid])
    inside = shapely.contains_xy(them, *off.T) if len(off) else np.zeros(0, bool)
    mine = shapely.difference(shapely.union_all(disc[~inside]), them)
    return shapely.union_all([a.stands, mine]), mine, inside


def _clashes(new: list[Shape], pads: list[dict]) -> None:
    """Per pad of :func:`with_pads` with a level, the most another such pad
    over one place (more than a square metre) stands off it (``clash``, m)."""
    at = [s for s in new if s.kind == "pad" and s.z]
    whose = {m: r for r, p in enumerate(pads) for m in p["n"]}
    plans = np.array([s.polygon for s in at], object)
    for i, j in zip(*shapely.STRtree(plans).query(plans, predicate="intersects"), strict=True):
        a, b = at[int(i)], at[int(j)]
        if whose[a.n] != whose[b.n] and a.polygon.intersection(b.polygon).area > 1.0:
            p = pads[whose[a.n]]
            p["clash"] = max(p["clash"], round(abs(a.z[0] - b.z[0]), 3))


def _placed(pack_root: str, texts, own, to_xy, group: _t.Mapping
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """``(points, origins, of, held)``: the points of the large models over
    ground of ours, east, north, over their origin's ground, and their kind;
    the origins, and each point's among them; and per origin the level its
    model moves at with a structure and which (``group``: his height of the
    model's zero and the structure, per row; nan: none)."""
    models: dict[str, "np.ndarray | None"] = {}
    pts, origins, held = [], [], []
    for dsf, text in texts.items():
        lines = text.splitlines()
        defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
        for _o, _i, t in placement_rows(lines):
            name = defs[int(t[1])]
            if t[0] == KIND_MSL or not name.lower().endswith(".obj"):
                continue
            at = anchor_at(to_xy, float(t[3]), float(t[2]))
            if shapely.contains_xy(own, *at):
                continue
            if name not in models:
                models[name] = _points(os.path.join(pack_root, *name.split("/")))
            m = models[name]
            if m is None:
                continue
            hdg, over = (t[4], 0.0) if t[0] == KIND_ON_GROUND else (t[5], float(t[4]))
            e, n = place(at, float(hdg), m[:, 0], m[:, 2])
            pts.append(np.c_[e, n, m[:, 1] + over, m[:, 3]])
            origins.append(tuple(at))
            z, whose = group.get((dsf, _o), (np.nan, _NONE))
            held.append((z - over, whose))
    of = np.repeat(np.arange(len(pts)), [len(p) for p in pts])
    return (np.concatenate(pts) if pts else np.zeros((0, 4)),
            np.array(origins, float).reshape(-1, 2), of, np.array(held, float).reshape(-1, 2))


def _points(path: str) -> "np.ndarray | None":
    """``(n, 4)`` points over a model's solid triangles as it is drawn from
    near by, x, y, z and kind, one per half cell and :data:`_SLICE_M` of
    height; ``None`` for a small one or none (a stand-in for afar)."""
    try:
        if stand_in(path):
            return None
        g = parse_obj8(path, at_rest=True)
    except (OSError, ValueError, IndexError):
        return None
    f = g.solid[~g.under_terrain] if len(g.under_terrain) else g.solid
    if not len(f):
        return None
    t = g.vertices[f].reshape(-1, 3, 3)
    wide = np.ptp(t.reshape(-1, 3), axis=0)
    if max(wide[0], wide[2]) < SMALL_M:
        return None
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    a = np.maximum(np.linalg.norm(n, axis=1), 1e-9)
    # X-Plane draws a face whose corners run clockwise seen from its front
    kind = np.where(np.abs(n[:, 1]) <= _LEVEL * a, _FOOT, np.where(n[:, 1] < 0.0, _UP, _DOWN))
    p = np.concatenate([_spread(t[kind == k], k) for k in (_UP, _DOWN, _FOOT)])
    if not len(p):
        return None
    key = np.floor(np.c_[p[:, [0, 2]] * 2.0 / CELL_M, p[:, 1] / _SLICE_M, p[:, 3]]).astype(np.int64)
    key -= key.min(0)
    one = np.ravel_multi_index(tuple(key.T), tuple(key.max(0) + 1))
    return p[np.unique(one, return_index=True)[1]]


def _spread(t: np.ndarray, kind: int) -> np.ndarray:
    """Points no further apart than half a cell over the triangles ``t``; of a
    wall (:data:`_FOOT`) its edges, near the level alone."""
    if kind == _FOOT:
        t = t[t[:, :, 1].min(1) <= ON_LEVEL_M] if len(t) else t
    e = t - np.roll(t, 1, axis=1)
    # (a wall's edges in height too: one that crosses the level has a point at it)
    side = np.linalg.norm(e if kind == _FOOT else e[:, :, [0, 2]], axis=2
                          ).max(1, initial=0.0) if len(t) else np.zeros(0)
    reps = np.clip(np.ceil(2.0 * side / CELL_M).astype(int), 1, 2000)
    out = [np.zeros((0, 4))]
    for r in np.unique(reps):
        u = np.arange(r + 1) / r
        a, b = np.meshgrid(u, u) if kind != _FOOT else (np.r_[u, 0 * u, u], np.r_[0 * u, u, 1 - u])
        uv = np.c_[a.ravel(), b.ravel()]
        uv = uv[uv.sum(1) <= 1.0 + 1e-9]
        k = t[reps == r]
        for q in np.array_split(k, len(k) * len(uv) // 4_000_000 + 1):
            a, b, c = (q[:, None, i] for i in range(3))
            p = (a + uv[None, :, :1] * (b - a) + uv[None, :, 1:] * (c - a)).reshape(-1, 3)
            p = p[p[:, 1] <= ON_LEVEL_M] if kind == _FOOT else p
            out.append(np.c_[p, np.full(len(p), float(kind))])
    return np.concatenate(out)


def _plan(mask: np.ndarray, corner):
    """The cells of ``mask`` as one plan, its stairs taken off."""
    m = np.pad(mask, ((0, 0), (1, 1))).astype(np.int8)
    d = np.diff(m, axis=1)
    i, a = np.nonzero(d == 1)
    _i, b = np.nonzero(d == -1)
    x, y = corner[0] + CELL_M * i, corner[1]
    q = shapely.union_all(shapely.box(x, y + CELL_M * a, x + CELL_M, y + CELL_M * b))
    return shapely.make_valid(shapely.simplify(q, 0.75 * CELL_M))
