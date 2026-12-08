"""SEEDS AND PIECES: WHICH STRUCTURE A PIECE STANDS WITH (architecture
review ``docs/specs/beta12-seating-arch-review-20261208.md`` §2, §4 I6;
owner 2026-12-07T20:08Z "the only time we should be splitting objects is if
they are not connected and need their group for seating"; RULINGS
2026-11-13y (4)/(5), 2026-12-08c/e).

A STRUCTURE is a group record (a touch-component of parts after connector
parting).  A SEED is a structure with its own floor: its root read from
``level_cells_min`` seat cells (``root_how`` ``own``) or a root of at least
``level_min_m2``.  Every other non-excepted structure is a PIECE, and is
attached in ONE order -- never through "its row's main body" (a placement
row is a material sheet or a kind of object, not an object: review E2).
ON GROUND IS THE DEFAULT (12-08c): a piece rides a seed only where the seed
physically carries it.

1. ``ring`` -- CARRIED: at least half its plan footprint lies over one of
   a seed's level outlines (its floors and roofs; touching within
   ``ring_m``): it stands on that seed's floor or roof, or hangs inside
   or under it, and rides it (``hang`` when its lowest geometry stands a
   storey or more off the seed's floor, counted apart).
2. ``level`` -- it shares its placement row (one file, one anchor) with a
   seed within ``reach_m`` and its lowest geometry stands, as authored, on
   one of that seed's LOWER levels (within ``bar_m``): it stands on that
   level's pad, and rides the seed with the row's one ``dz`` (owner
   20:08Z; review E9: KMCI's line of 22 posts beside the terminal's lower
   road level).  The ground under it is the seed's lower pad, not yet
   today's ground (the record card's G3 table).
3. ``hang`` (aloft) -- it has NO ground of its own (no floor read, no
   footed part, no door line) and its lowest geometry stands a storey or
   more up its family's frame: nothing under it could hold it, so it
   keeps its authored relation to the nearest seed (one sharing its row
   first) and rides it (a light on a terminal's facade, a fascia strip
   at a roof's height).
4. ``free`` -- else it is free-standing: its own lowest geometry on the
   ground (11-13y (5)).

MEASURED (lane lb12r2d, KMCI): riding a seed by reach alone (within 2 m of
its rings, or a storey up a row-sharing seed's floor WITH ground of its
own) floated 66 pieces 0.5-7.8 m (Thong and Nghia trimsheet and surface
pieces) where their own ground held them; dropping the aloft rule as well
put 101 long-standing riders (fascia strips 10-13 m up, terminal facade
lights 13 m up) on the ground 3-19 m below their authored height.

A piece with no geometry of its own to stand on and no seed in reach is an
ORPHAN (the census's STOP (ii)).  Heights here are each structure's frame
(``airport/group_frame``).

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["Seed", "Piece", "Attached", "attach"]


@_dc.dataclass(frozen=True)
class Seed:
    """A seed: its level outlines (frame metres, shapely), the placement
    rows its parts come from, its floor's ``y`` (its root, in its frame),
    its frame ``P_ref`` and its lower levels' ``y`` (its frame)."""

    rings: _t.Any
    rows: frozenset
    floor: float
    frame: float
    lows: tuple = ()


@_dc.dataclass(frozen=True)
class Piece:
    """A piece: its parts' plan boxes (frame metres, rows ``e0 n0 e1 n1``),
    its anchor family (unit holding most of its area) and that family's
    ``P``, its lowest geometry's ``y`` on that family's anchor (``P + y``
    the height X-Plane stands it at; ``None``: no geometry) and the
    placement rows its parts come from and whether it has ground of its
    own (a floor read, a footed part or a door line)."""

    boxes: np.ndarray
    unit: int
    p: float
    low: "float | None"
    rows: frozenset = frozenset()
    grounded: bool = False


@_dc.dataclass(frozen=True)
class Attached:
    """A piece's rule (``ring`` | ``hang`` | ``level`` | ``free``), the seed it rides
    (``None``: none), the plan gap to the nearest seed (m) and its lowest
    geometry over its own-family seed's floor as authored (m; ``None``:
    no such seed or no geometry)."""

    rule: str
    seed: "int | None"
    gap_m: float = float("inf")
    off_m: "float | None" = None


def _box_poly(boxes: np.ndarray) -> _t.Any:
    """The union of plan boxes (rows ``e0 n0 e1 n1``) as one shape."""
    import shapely
    b = np.asarray(boxes, float).reshape(-1, 4)
    return shapely.union_all(shapely.box(b[:, 0], b[:, 1], b[:, 2], b[:, 3]))


def _over(shape: _t.Any, rings: _t.Any, touch_m: float) -> bool:
    """At least half of ``shape``'s area lies over ``rings`` (touching
    within ``touch_m``); a shape with no area: its centre does."""
    near = rings.buffer(touch_m) if touch_m > 0.0 else rings
    a = float(shape.area)
    if a <= 0.0:
        return bool(near.covers(shape.centroid))
    return float(shape.intersection(near).area) >= 0.5 * a


def attach(seeds: _t.Mapping[int, Seed], pieces: _t.Mapping[int, Piece], *,
           ring_m: float, reach_m: float, storey: float, bar_m: float = 0.5
           ) -> dict[int, Attached]:
    """``gid -> Attached`` of every piece (module doc)."""
    from shapely.strtree import STRtree
    ids = sorted(g for g, s in seeds.items() if s.rings is not None and not s.rings.is_empty)
    tree = STRtree([seeds[g].rings for g in ids]) if ids else None
    out: dict[int, Attached] = {}
    for gid, p in sorted(pieces.items()):
        if not len(p.boxes):
            out[gid] = Attached("free", None)
            continue
        shape = _box_poly(p.boxes)
        near = []
        if tree is not None:
            for k in tree.query(shape, predicate="dwithin", distance=reach_m):
                g = ids[int(k)]
                near.append((float(seeds[g].rings.distance(shape)), g))
        near.sort()
        offs = {g: (None if p.low is None else
                    round(p.p + p.low - seeds[g].frame - seeds[g].floor, 3))
                for _d, g in near}
        over = [(d, g) for d, g in near if _over(shape, seeds[g].rings, ring_m)]
        if over:
            d, g = over[0]
            off = offs[g]
            out[gid] = Attached("hang" if off is not None and abs(off) >= storey else "ring",
                                g, d, off)
            continue
        lvl = next(((d, g) for d, g in near if p.low is not None and p.rows & seeds[g].rows
                    and any(abs(p.p + p.low - seeds[g].frame - y) <= bar_m
                            for y in seeds[g].lows)), None)
        if lvl is not None:
            out[gid] = Attached("level", lvl[1], lvl[0], offs[lvl[1]])
            continue
        if near and not p.grounded and p.low is not None and p.low >= storey:
            d, g = ([(d, g) for d, g in near if p.rows & seeds[g].rows] or near)[0]
            out[gid] = Attached("hang", g, d, offs[g])
            continue
        out[gid] = Attached("free", None, near[0][0] if near else float("inf"),
                            offs[near[0][1]] if near else None)
    return out
