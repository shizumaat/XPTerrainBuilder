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
   ``coarsen_reach_m`` would place its lowest geometry a storey or more
   off the ground under it: it hangs, rides that seed, and is listed.
3. ``free`` -- else it is free-standing: its own lowest geometry on the
   ground (11-13y (5)).

A piece that would stand a storey or more off the ground on its own anchor
and has no seed in reach is ``air`` (rule 3, listed: the census's STOP
counts them).  Heights here are each structure's frame
(``airport/group_frame``); ground is the pre-solve DEM.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["Seed", "Piece", "Attached", "attach"]


@_dc.dataclass(frozen=True)
class Seed:
    """A seed: its level outlines (frame metres, shapely), the anchor
    families (unit indices) its parts stand on, its pre-solve frame zero
    ``z0`` (``None`` unread) and frame ``P_ref``."""

    rings: _t.Any
    units: frozenset
    z0: "float | None"
    frame: float


@_dc.dataclass(frozen=True)
class Piece:
    """A piece: its parts' plan boxes (frame metres, rows ``e0 n0 e1 n1``),
    its anchor family (unit holding most of its area) and that family's
    ``P``, its lowest geometry's ``y`` on that family's anchor (``P + y``
    the height X-Plane stands it at) and the DEM under that geometry."""

    boxes: np.ndarray
    unit: int
    p: float
    low: "float | None"
    dem: "float | None"


@_dc.dataclass(frozen=True)
class Attached:
    """A piece's rule (``ring`` | ``hang`` | ``free`` | ``air``), the seed
    it rides (``None``: none), the plan gap to it (m) and how far off the
    ground riding would stand its lowest geometry (m; ``None`` unread)."""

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
        if own and p.low is not None and p.dem is not None:
            d, g = own[0]
            s = seeds[g]
            if s.z0 is not None:
                off = s.z0 + (p.p - s.frame) + p.low - p.dem
                if abs(off) >= storey:
                    out[gid] = Attached("hang", g, d, round(off, 3))
                    continue
        off = None if p.low is None or p.dem is None else round(p.p + p.low - p.dem, 3)
        out[gid] = Attached("air" if off is not None and abs(off) >= storey else "free",
                            None, near[0][0] if near else float("inf"), off)
    return out
