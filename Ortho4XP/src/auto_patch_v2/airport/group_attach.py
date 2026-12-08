"""SEEDS AND PIECES: WHICH STRUCTURE A PIECE STANDS WITH (architecture
review ``docs/specs/beta12-seating-arch-review-20261208.md`` §2, §4 I6;
owner 2026-12-07T20:08Z "the only time we should be splitting objects is if
they are not connected and need their group for seating"; RULINGS
2026-11-13y (4)/(5), 2026-12-08c).

A STRUCTURE is a group record (a touch-component of parts after connector
parting).  A SEED is a structure with its own floor: its root read from
``level_cells_min`` seat cells (``root_how`` ``own``) or a root of at least
``level_min_m2``.  Every other non-excepted structure is a PIECE, and is
attached in ONE order -- never through "its row's main body" (a placement
row is a material sheet or a kind of object, not an object: review E2):

1. ``ring`` -- inside or within ``rigid_reach_m`` of one of a seed's level
   outlines: it stands on that seed's pad or hangs off it, and rides it.
2. ``hang`` -- else, the nearest seed of its OWN anchor family within
   ``coarsen_reach_m`` holds it, as authored, with its lowest geometry a
   storey or more off that seed's floor: it hangs, rides that seed, and is
   listed.  The relation is the family's own (one frame, exact, I1): no
   ground is read -- a vehicle authored on the flat ground of a shared
   anchor stands with its seed's floor and is free, wherever the real
   ground has gone (owner RULINGS 2026-12-08c; master reading 12-08b (6):
   free-standing objects need no host).  MEASURED LDSP: ten apron vehicles
   24-96 m from the tank farm of their 44-row family read "a storey off"
   on the solved apron, which stands 3-5 m over that family's ground.
3. ``free`` -- else it is free-standing: its own lowest geometry on the
   ground (11-13y (5)).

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
    """A seed: its level outlines (frame metres, shapely), the anchor
    families (unit indices) its parts stand on, its floor's ``y`` (its root,
    in its frame) and its frame ``P_ref``."""

    rings: _t.Any
    units: frozenset
    floor: float
    frame: float


@_dc.dataclass(frozen=True)
class Piece:
    """A piece: its parts' plan boxes (frame metres, rows ``e0 n0 e1 n1``),
    its anchor family (unit holding most of its area) and that family's
    ``P``, and its lowest geometry's ``y`` on that family's anchor (``P + y``
    the height X-Plane stands it at; ``None``: no geometry)."""

    boxes: np.ndarray
    unit: int
    p: float
    low: "float | None"


@_dc.dataclass(frozen=True)
class Attached:
    """A piece's rule (``ring`` | ``hang`` | ``free``), the seed it rides
    (``None``: none), the plan gap to the nearest seed (m) and its lowest
    geometry over its own-family seed's floor as authored (m; ``None``:
    no such seed or no geometry)."""

    rule: str
    seed: "int | None"
    gap_m: float = float("inf")
    off_m: "float | None" = None


def _box_poly(boxes: np.ndarray) -> _t.Any:
    import shapely
    b = np.asarray(boxes, float).reshape(-1, 4)
    return shapely.union_all(shapely.box(b[:, 0], b[:, 1], b[:, 2], b[:, 3]))


def attach(seeds: _t.Mapping[int, Seed], pieces: _t.Mapping[int, Piece], *,
           ring_m: float, reach_m: float, storey: float) -> dict[int, Attached]:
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
        if near and near[0][0] <= ring_m:
            out[gid] = Attached("ring", near[0][1], near[0][0])
            continue
        own = [(d, g) for d, g in near if p.unit in seeds[g].units]
        off = None
        if own and p.low is not None:
            d, g = own[0]
            off = round(p.p + p.low - seeds[g].frame - seeds[g].floor, 3)
            if abs(off) >= storey:
                out[gid] = Attached("hang", g, d, off)
                continue
        out[gid] = Attached("free", None, near[0][0] if near else float("inf"), off)
    return out
