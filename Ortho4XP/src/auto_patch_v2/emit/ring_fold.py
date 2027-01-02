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
"""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
from shapely.geometry import Polygon

__all__ = ["ring_is_simple", "crossed_at", "collapsed", "folded", "refuse_moves_that_fold",
           "ring_folds", "written_at", "FAMILY_RING_FOLD"]

#: the DEFECT family a non-simple emitted ring is reported under
FAMILY_RING_FOLD = "ring_fold"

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


def _stays_simple(pts: _t.Sequence[XY], surface) -> bool:
    """``pts`` is a ring the mesh keeps, as computed and (``surface``: they are
    degrees, not metres) as its patch writes them, which :func:`ring_folds` reads.
    MEASURED KATL (33.6446489, -84.4190266): two vertices of a bank snapped onto a
    water edge and the one before them projected onto it, 1e-14 degrees to the
    simple side: nothing refused, a self-touch in the file, no patch."""
    return ring_is_simple(pts) and (surface is None or ring_is_simple(written_at(pts, surface)))


def crossed_at(pts: _t.Sequence[XY], surface) -> list[set[int]]:
    """Per place where the ring ``pts``, which is not :func:`_stays_simple`, meets
    itself, the edges that meet there (``k``: from point ``k`` to the next).  A
    change that leaves all of a place's edges as they are leaves the ring folded:
    what may mend it is found here, not by trying every change of the ring on the
    whole of it (a ring of 9,600 points with 684 merges: 19 s).  Empty where the
    fold is no such meeting (an edge back along the one before it)."""
    xy = np.asarray(pts if surface is None or not ring_is_simple(pts)
                    else written_at(pts, surface), float)
    ab = np.stack([xy, np.roll(xy, -1, axis=0)], axis=1)
    k = np.flatnonzero((ab[:, 0] != ab[:, 1]).any(axis=1))
    lines = shapely.linestrings(ab[k])
    i, j = shapely.STRtree(lines).query(lines, predicate="intersects")
    far = (j - i > 1) & (j - i < len(k) - 1)
    return [{int(a), int(b)} for a, b in zip(k[i[far]], k[j[far]], strict=True)]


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
           pxy: _t.Mapping[int, XY], surface=None) -> list[int]:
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
        if (not _stays_simple([pxy[i] for i in col], surface)
                and _stays_simple([pxy[i] for i in ids], surface)):
            out.append(k)
    return out


def _changes_at(places: _t.Iterable[set[int]], ids: _t.Sequence[int],
                gone: _t.Container[int]) -> list[set[tuple[str, int]]]:
    """Per place (:func:`crossed_at`) of the ring ``ids`` less ``gone``, the weld's
    changes that reach it: a move of an end of its edges, a drop between two."""
    kept = [n for n, i in enumerate(ids) if i not in gone]
    out = []
    for place in places:
        near = set()
        for k in place:
            a, b = kept[k], kept[(k + 1) % len(kept)]
            near |= {("move", ids[a]), ("move", ids[b])}
            near |= {("drop", i) for i in (ids[a + 1:b] if a < b else (*ids[a + 1:], *ids[:b]))}
        out.append(near)
    return out


def refuse_moves_that_fold(rings: _t.Mapping[_t.Hashable, _t.Sequence[int]],
                           drops: dict[_t.Hashable, set[int]],
                           moved: dict[int, XY], ll: _t.Mapping[int, XY],
                           key: _t.Callable[[int], _t.Any],
                           surface=None) -> list[int]:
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
    was = {k: _stays_simple(pts(rings[k], {}), surface) for k in touched}
    reverted: list[int] = []
    while True:
        bad = [k for k in touched if was[k] and not _stays_simple(after(k), surface)]
        if not bad:
            return reverted
        for k in bad:
            if _stays_simple(after(k), surface):
                continue                    # an earlier revert settled it
            cand = sorted({("move", i) for i in rings[k] if i in moved}
                          | {("drop", i) for i in drops.get(k, ())},
                          key=lambda c: (key(c[1]), c[0]))
            pick = cand
            reach = _changes_at(crossed_at(after(k), surface), rings[k], drops.get(k, ()))
            for c in (c for c in cand if all(c in near for near in reach)):
                mv = {i: q for i, q in moved.items()
                      if not (c[0] == "move" and i == c[1])}
                dr = drops.get(k, set()) - ({c[1]} if c[0] == "drop" else set())
                if _stays_simple(after(k, mv, dr), surface):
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
