"""THE EMITTED RING IS A SIMPLE RING (issue #1275).

The mesh reads every closed way of a patch as ``shapely Polygon(way)`` and
DROPS one that is not valid (``O4_Vector_Map.include_patches``): the ring
gets no INTERP_ALT seed and its interior keeps the raw DEM.  At KMCI the
terminal + garage pad (``building26/b0``, ``b1``) and the two plateau aprons
it fronts shipped as bow-ties and carried a +5.8 m DEM ridge across the gate
apron (39.2996, -94.7229).

Two readings live here, one per caller:

* :func:`folded` — the closed sequences a vertex remap turns from simple
  into NOT simple; ``osm_adapter.merge_sub_spacing`` refuses every merge
  that folds one;
* :func:`refuse_moves_that_fold` — the same refusal for the SHORE WELD's
  coordinate moves and drops (issue #1606): ``osm_adapter.weld_to_shore``
  reverts every snap, projection or drop that folds a ring;
* :func:`ring_folds` — every emitted face ring and hole of a surface that
  is not simple, as rows; the verify stage fails the airport on one
  (``pipeline/verify_stage``), so an invalid ring never ships silently.

And the last tidying of a surface (:func:`tidied`): no point of it stands alone a step
off all the ground beside it, and no two of its lines cross a step apart.
"""
from __future__ import annotations

import collections
import dataclasses as _dc
import math
import typing as _t
from itertools import pairwise

import numpy as np
import shapely
from scipy.spatial import Delaunay
from shapely.geometry import Polygon

from ..geom.authored_ground import STEP_RISE_M
from ..law.tables import pavement_roles, road_terrain_cap, role_side
from ..model.frame import Frame
from .graded import RIM_KIND
from .surface import SurfaceVertex

__all__ = ["ring_is_simple", "collapsed", "folded", "refuse_moves_that_fold",
           "ring_folds", "tidied", "written_at", "FAMILY_RING_FOLD"]

#: the DEFECT family a non-simple emitted ring is reported under
FAMILY_RING_FOLD = "ring_fold"

#: two places this near are one (m)
_GRID_M = 1e-3
#: how often the lines are read again after they were joined
_ROUNDS = 6

XY = tuple[float, float]


def ring_is_simple(xy: _t.Sequence[XY]) -> bool:
    """``xy`` (open: the first point is not repeated) is a ring the mesh
    keeps — the ``include_patches`` reading exactly: a valid polygon with
    area (no self-crossing, no self-touch, no zero-width spike)."""
    if len(xy) < 3:
        return False
    pg = Polygon(xy)
    return bool(pg.is_valid and pg.area > 0.0)


def written_at(pts: _t.Sequence[XY], surface) -> list[XY]:
    """``pts`` (degrees) at the decimals the patch writes.  A spike 0.02 mm
    wide is a simple ring to a float and crosses itself in the file (KPHX: a
    floor's interior kept the raw DEM, 2.2 m over it)."""
    return [(round(a, surface.identity_dp), round(b, surface.identity_dp)) for a, b in pts]


def collapsed(ids: _t.Sequence[int], remap: _t.Mapping[int, int]) -> list[int]:
    """``ids`` (a closed sequence) under ``remap``, consecutive repeats
    folded into one vertex."""
    col: list[int] = []
    for i in ids:
        t = remap.get(i, i)
        if not col or col[-1] != t:
            col.append(t)
    while len(col) > 1 and col[0] == col[-1]:
        col.pop()
    return col


def folded(seqs: _t.Sequence[_t.Sequence[int]], remap: _t.Mapping[int, int],
           pxy: _t.Mapping[int, XY]) -> list[int]:
    """The indices of the closed sequences in ``seqs`` that were simple
    before ``remap`` and are not after it.  A ring handed over already
    folded is not the remap's to answer for (:func:`ring_folds` reports
    it); a ring the remap would take under three vertices is kept whole
    by the merge, so it is not read either."""
    out: list[int] = []
    for k, ids in enumerate(seqs):
        if all(remap.get(i, i) == i for i in ids):
            continue
        col = collapsed(ids, remap)
        if len(col) < 3:
            continue
        if (not ring_is_simple([pxy[i] for i in col])
                and ring_is_simple([pxy[i] for i in ids])):
            out.append(k)
    return out


def refuse_moves_that_fold(rings: _t.Mapping[_t.Hashable, _t.Sequence[int]],
                           drops: dict[_t.Hashable, set[int]],
                           moved: dict[int, XY], ll: _t.Mapping[int, XY],
                           key: _t.Callable[[int], _t.Any]) -> list[int]:
    """A WELD MOVE NEVER FOLDS A RING (issue #1606; the #1275 law for the
    shore weld).  ``rings`` are the closed sequences by key, ``drops`` the
    vertices the weld takes out of each, ``moved`` the new ``(lat, lon)``
    of every vertex it snaps or projects, ``ll`` every vertex's old one.

    MEASURED KRNT (47.5005308, -122.2164140): runway 3's zone-2 strip ran
    along the shore as a 0.3 m sliver; the weld snapped its far edge onto
    the water's vertices and projected the near corner onto the same water
    edge, so the corner stood ON the ring's own far edge — a self-touch the
    mesh drops, and verify dropped the airport's patch.

    For every ring that was simple before the weld and is not after it,
    the FIRST change (vertex in ``key`` order) whose refusal alone leaves
    it simple is reverted, or every change it carries when none does.
    ``moved`` and ``drops`` are edited in place; a reverted move is undone
    in every ring sharing the vertex, so no ring tears.  Each pass reverts
    at least one change, so the loop ends.  Returns the reverted vertices
    (a move or a drop each)."""
    def pts(ids: _t.Iterable[int], mv: _t.Mapping[int, XY]) -> list[XY]:
        out = []
        for i in ids:
            q = mv.get(i, ll[i])
            out.append((float(q[1]), float(q[0])))
        return out

    def after(k, mv=moved, dr=None) -> list[XY]:
        gone = drops.get(k, set()) if dr is None else dr
        return pts((i for i in rings[k] if i not in gone), mv)

    touched = [k for k, ids in rings.items()
               if drops.get(k) or any(i in moved for i in ids)]
    was = {k: ring_is_simple(pts(rings[k], {})) for k in touched}
    reverted: list[int] = []
    while True:
        bad = [k for k in touched if was[k] and not ring_is_simple(after(k))]
        if not bad:
            return reverted
        for k in bad:
            if ring_is_simple(after(k)):
                continue                    # an earlier revert settled it
            cand = sorted({("move", i) for i in rings[k] if i in moved}
                          | {("drop", i) for i in drops.get(k, ())},
                          key=lambda c: (key(c[1]), c[0]))
            pick = cand
            for c in cand:
                mv = {i: q for i, q in moved.items()
                      if not (c[0] == "move" and i == c[1])}
                dr = drops.get(k, set()) - ({c[1]} if c[0] == "drop" else set())
                if ring_is_simple(after(k, mv, dr)):
                    pick = [c]
                    break
            for what, i in pick:
                if what == "move":
                    moved.pop(i, None)
                else:
                    drops[k].discard(i)
                reverted.append(i)


def ring_folds(surface) -> list[dict]:
    """One row per emitted face ring or hole of ``surface`` (a
    ``GradedSurface``) that is not simple — the closed way the mesh would
    drop: ``way_a`` names the face, ``site_ll`` is its first vertex."""
    vll = {v.id: v.ll for v in surface.vertices}
    rows: list[dict] = []
    for f in surface.faces:
        for name, ids in (("ring", f.ring),
                          *((f"hole{i}", h) for i, h in enumerate(f.holes))):
            pts = written_at([(float(vll[i][1]), float(vll[i][0])) for i in ids], surface)
            if ring_is_simple(pts):
                continue
            rows.append({"way_a": f"{f.role} {f.ref} face {f.id}",
                         "reading": f"{name} is not a simple ring",
                         "magnitude_m": 0.0,
                         "site_ll": [list(vll[ids[0]])] if ids else []})
    return rows


def _without_lone_points(surface, law) -> tuple[_t.Any, list[tuple[float, tuple]]]:
    """``(surface, [(how far, lat/lon)])``: every point that stands alone, a step or more above
    (or under) all the drawn ground runs on to from it and steeper from each than a road ever
    is, at the nearest height beside it.  Whatever left it there (a rim no face holds, a
    bank's toe on a survey no other point of it meets), it is drawn as a spike or a pit
    (MEASURED KPHX: 24 to 5.45 m, through the deck of a bridge and beside its road).  No
    aircraft pavement moves."""
    vs = surface.vertices
    if len(vs) < 4:
        return surface, []
    still = {r for r in pavement_roles(law) if role_side(law, r) == "airside"}
    held = {i for f in surface.faces if f.role in still for r in (f.ring, *f.holes) for i in r}
    at = {v.id: k for k, v in enumerate(vs)}
    to_xy = Frame(surface.icao, surface.origin, surface.identity_dp, surface.crs).transformers()[0]
    xy = np.array([to_xy(v.ll[1], v.ll[0]) for v in vs])
    z = np.array([v.z for v in vs])
    s = Delaunay(xy).simplices
    drawn = [(at[a], at[b]) for f in surface.faces for r in (f.ring, *f.holes)
             for a, b in _closed(r)] + [(at[a], at[b]) for b_ in surface.breaklines
                                        for a, b in zip(b_.vertices, b_.vertices[1:], strict=False)]
    e = np.concatenate([s[:, [0, 1]], s[:, [1, 2]], s[:, [2, 0]], np.array(drawn)])
    e = np.concatenate([e, e[:, ::-1]])
    up = z[e[:, 0]] - z[e[:, 1]]
    away = np.maximum(np.hypot(*(xy[e[:, 0]] - xy[e[:, 1]]).T), _GRID_M)
    steep = road_terrain_cap(law) * away
    new, moved = list(vs), []
    for sign in (1.0, -1.0):
        least = np.full(len(vs), np.inf)
        np.minimum.at(least, e[:, 0], np.where(sign * up > steep, sign * up, 0.0))
        for k in np.flatnonzero((least > STEP_RISE_M) & np.isfinite(least)):
            if vs[k].id not in held:
                new[k] = _dc.replace(vs[k], z=float(z[k] - sign * least[k]))
                moved.append((float(sign * least[k]), vs[k].ll))
    return (_dc.replace(surface, vertices=tuple(new)) if moved else surface), moved


def _meetings(ends, xy, z) -> list[tuple[float, int, int, tuple]]:
    """``(how far apart in height, line, line, where)`` of every two of the lines ``ends``
    (pairs of indices into ``xy`` and ``z``) that cross or touch a step apart."""
    pts = xy[ends]
    lines = shapely.linestrings(pts)
    i, j = shapely.STRtree(lines).query(lines, "dwithin", distance=_GRID_M)
    i, j = i[i < j], j[i < j]
    box = shapely.bounds(shapely.intersection(lines[i], lines[j]))
    spots = [0.5 * (box[:, :2] + box[:, 2:]),   # (nan where they do not meet)
             pts[i, 0], pts[i, 1], pts[j, 0], pts[j, 1]]
    worst, at = np.zeros(len(i)), np.zeros((len(i), 2))

    def on(k, p) -> tuple[np.ndarray, np.ndarray]:
        a, way = pts[k, 0], pts[k, 1] - pts[k, 0]
        t = np.clip(((p - a) * way).sum(1) / np.maximum((way * way).sum(1), _GRID_M ** 2), 0, 1)
        return (np.hypot(*(a + t[:, None] * way - p).T) <= _GRID_M,
                z[ends[k, 0]] + t * (z[ends[k, 1]] - z[ends[k, 0]]))
    for p in spots:
        (near, za), (close, zb) = on(i, p), on(j, p)
        more = near & close & (np.abs(za - zb) > worst)
        worst[more], at[more] = np.abs(za - zb)[more], p[more]
    hit = np.flatnonzero(worst > STEP_RISE_M)
    return [(float(worst[k]), int(i[k]), int(j[k]), tuple(at[k].tolist()))
            for k in hit[np.argsort(-worst[hit], kind="stable")]]


def _without_crossings(surface, law) -> tuple[_t.Any, collections.Counter]:
    """``(surface, what was done)``: no two lines of it cross or touch in plan a step apart
    in height.  The mesh has one point where lines meet, at the height of one of them, and
    draws the other to it: a cone in front of a wall (MEASURED KPHX 33.436037,-112.010616:
    4.7 m).  A rim is only where a step may stand, so it is not drawn there: beside the edge
    of a level, or beside a lower rim.  Two levels have one point there, on the edge of
    aircraft pavement before other ground and of that before a slope to the ground round it."""
    still = {r for r in pavement_roles(law) if role_side(law, r) == "airside"}
    to_xy, to_ll = Frame(surface.icao, surface.origin, surface.identity_dp,
                         surface.crs).transformers()
    xy = {v.id: to_xy(v.ll[1], v.ll[0]) for v in surface.vertices}
    z = {v.id: v.z for v in surface.vertices}
    rings = {(f.id, k): list(r) for f in surface.faces for k, r in enumerate((f.ring, *f.holes))}
    rank = {f.id: 2 if f.role in still else int(f.role != "graded_strip") for f in surface.faces}
    runs = {b.id: [list(b.vertices)] for b in surface.breaklines
            if b.kind == RIM_KIND and len(b.vertices) > 1}
    did: collections.Counter = collections.Counter()

    def height(e, p) -> float:
        a, b = xy[e[0]], xy[e[1]]
        t = math.dist(a, p) / max(math.dist(a, b), _GRID_M)
        return z[e[0]] + min(t, 1.0) * (z[e[1]] - z[e[0]])
    for _again in range(_ROUNDS):
        level: dict[tuple, int] = {}
        of: dict[int, int] = {}
        for (f, _k), ids in rings.items():
            for a, b in _closed(ids):
                e = (min(a, b), max(a, b))
                level[e] = max(level.get(e, 0), rank[f])
                of[a] = max(of.get(a, 0), rank[f])
        edges = sorted({*level, *((min(e), max(e)) for some in runs.values() for run in some
                                  for e in pairwise(run) if e[0] != e[1])})
        ids = sorted({i for e in edges for i in e})
        at = {i: k for k, i in enumerate(ids)}
        gone, put = set(), collections.defaultdict(set)
        hits = _meetings(np.array([[at[a], at[b]] for a, b in edges]),
                         np.array([xy[i] for i in ids]), np.array([z[i] for i in ids]))
        for _far, i, j, p in hits:
            pair = sorted((edges[i], edges[j]), key=lambda e: (level.get(e, -1), -height(e, p)))
            if gone.intersection(pair):
                continue
            low, over = pair                    # (which gives way to which)
            if low not in level:
                gone.add(low)
                did["rim edges not drawn"] += 1
                continue
            v, w = (next((q for q in e if math.dist(xy[q], p) <= 2.0 * _GRID_M), None)
                    for e in pair)
            if v is None and w is None:
                v = max(z) + 1
                xy[v], z[v] = p, height(over, p)
                put[low].add(v)
            elif v is None:
                put[low].add(w)
            elif of[v] <= level[over]:
                z[v] = height(over, p)
            if w is None:
                put[over].add(v)
            did["points shared by two levels"] += 1
        if not (gone or put or hits):
            break
        for key, seq in rings.items():
            rings[key] = [i for a, b in _closed(seq) for i in (a, *sorted(
                put.get((min(a, b), max(a, b)), set()).difference(seq),
                key=lambda q, a=a: math.dist(xy[q], xy[a])))]
        for b, some in runs.items():
            runs[b] = [run for one in some for run in _cut(one, gone)]
    else:
        did["LINES STILL CROSS"] += len(hits)
    ll = {v.id: v.ll for v in surface.vertices}
    ll |= {i: to_ll(*p) for i, p in xy.items() if i not in ll}
    for some in runs.values():
        for k, run in enumerate(some):          # (the mesh drops a closed line that is no ring)
            if run[0] == run[-1] and not ring_is_simple(written_at(
                    [ll[i] for i in run[:-1]], surface)):
                some[k:k + 1] = [run[:len(run) // 2 + 1], run[len(run) // 2:]]
                did["rims opened"] += 1
    if not did:
        return surface, did
    lines, free = [], max((b.id for b in surface.breaklines), default=0) + 1
    for b in surface.breaklines:
        for k, run in enumerate(runs.get(b.id, [b.vertices])):
            lines.append(_dc.replace(b, id=free if k else b.id, vertices=tuple(run)))
            free += k > 0
    live = {i for r in rings.values() for i in r} | {i for b in lines for i in b.vertices}
    was = {v.id: v for v in surface.vertices}
    return _dc.replace(
        surface, breaklines=tuple(lines), vertices=tuple(
            SurfaceVertex(i, ll[i], z[i]) if i not in was else was[i]
            if was[i].z == z[i] else _dc.replace(was[i], z=z[i]) for i in sorted(live)),
        faces=tuple(_dc.replace(f, ring=tuple(rings[f.id, 0]), holes=tuple(
            tuple(rings[f.id, k + 1]) for k in range(len(f.holes)))) for f in surface.faces)), did


def _cut(run: _t.Sequence[int], gone: _t.Collection[tuple[int, int]]) -> list[list[int]]:
    """The line ``run`` without its edges ``gone``."""
    out = [[run[0]]]
    for a, b in pairwise(run):
        if (min(a, b), max(a, b)) in gone:
            out.append([b])
        else:
            out[-1].append(b)
    if len(out) > 1 and run[0] == run[-1]:
        out[0] = out.pop() + out[0][1:]
    return [r for r in out if len(r) > 1]


def _closed(ids: _t.Sequence[int]) -> list[tuple[int, int]]:
    return list(zip(ids, [*ids[1:], *ids[:1]], strict=True))


def tidied(surface, planar, law, out: _t.Callable[[str], None]):
    """``surface`` with no point left standing alone and no two lines crossing a step apart,
    where the map has walled cuts or a pack's own ground; the same object elsewhere."""
    if getattr(getattr(planar, "authored_ground", None), "walls", None) is None and not any(
            getattr(c, "faces", ()) for c in (*planar.basins, *planar.walled_cuts)):
        return surface
    surface, lone = _without_lone_points(surface, law)
    if lone:
        out(f"[{surface.icao}] {len(lone)} point(s) that stood alone taken to the ground round "
            "them: " + "; ".join(f"{d:+.2f} m {la:.6f},{lo:.6f}" for d, (la, lo) in sorted(
                lone, key=lambda q: -abs(q[0]))[:12]))
    surface, joined = _without_crossings(surface, law)
    if joined:
        out(f"[{surface.icao}] lines that crossed a step apart (#2356): "
            + ", ".join(f"{k} {n}" for k, n in sorted(joined.items())))
    return surface
