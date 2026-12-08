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
3. ``hung`` (riders review ``docs/specs/beta12-riders-review-
   20261208.md`` §3, RULINGS 2026-12-08l) -- ``G`` is the GROUND LEVELS
   the seeds of the piece's OWN anchor family within ``reach_m`` show
   (each one's floor, lower levels and wall door line, moved into the
   piece's frame): when ``G`` is not empty and the piece's lowest geometry
   stands a storey or more over ``max(G)`` (:func:`_hung`, ONE comparison),
   the author hung it in the air beside those buildings and it rides the
   NEAREST such seed at its ``dz`` (a light on a terminal's facade, a
   fascia strip at a roof's height).  Heights inside one anchor family are
   exact on any terrain (X-Plane stands every row of one anchor at
   ``P + y``), so the rule reads neither the DEM nor the solved surface
   (twins at one height get one verdict) and no shape; no other read
   vetoes it.  ``max`` leans to on-ground where a family holds objects
   modelled to different ground lines (review E5).
4. ``aloft`` / ``zero`` (owner RULINGS 2026-12-08n (2)/(3), 12-08o) --
   a piece NEAR ITS ANCHOR (within ``reach_m``) is read against its own
   authored zero, its family's zero line (``-agl``): its bottom -- every
   part, posts and full-geometry bridges included (12-08n (1)) -- more
   than ``bar_m`` over it is ``aloft``: something carries it, and it
   moves with the nearest seed beside it (within a storey, any family)
   at its authored offset, else with what holds it outside the plan or
   at its own anchor (``group_record``); otherwise it is ``zero``: its
   authored zero on our ground (12-08c), never its lowest geometry.
5. ``free`` -- else (far from its anchor) it is free-standing: its own
   lowest geometry on the ground where it stands (12-08o: a group far
   from its anchor seats from its own underside, never the anchor's
   zero).

MEASURED (lane lb12r2d, KMCI): riding a seed by reach alone floated 66
pieces 0.5-7.8 m where their own ground held them; dropping the hung rule
put 101 long-standing riders (fascia strips 10-13 m up, terminal facade
lights 13 m up) on the ground 3-19 m below their authored height.  Judging
"a storey up" against the family's frame zero instead of its ground, with
any ground read (door, floor, feet) vetoing it, put a facade trim strip on
the apron 10.3 m under its twin and floated six pieces 3.3 m on a seed
whose floor is a storey under its neighbour's door line (review E4-E6).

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
    its frame ``P_ref``, its lower levels' ``y`` (its frame), its anchor
    families (units), its GROUND LEVELS' ``y`` (its frame: floor, lower
    levels and wall door line) and its EXTENT, its whole plan footprint
    (every cell of its map, as the record's level rings serialise it;
    ``None``: its level outlines) -- rule 3's reach and nearest."""

    rings: _t.Any
    rows: frozenset
    floor: float
    frame: float
    lows: tuple = ()
    units: frozenset = frozenset()
    grounds: tuple = ()
    extent: _t.Any = None


@_dc.dataclass(frozen=True)
class Piece:
    """A piece: its parts' plan boxes (frame metres, rows ``e0 n0 e1 n1``),
    its anchor family (unit holding most of its area) and that family's
    ``P``, its lowest geometry's ``y`` on that family's anchor (``P + y``
    the height X-Plane stands it at; ``None``: no geometry) and the
    placement rows its parts come from."""

    boxes: np.ndarray
    unit: int
    p: float
    low: "float | None"
    rows: frozenset = frozenset()
    #: its family's ZERO LINE in that frame (``-agl``: where X-Plane puts
    #: the ground under the anchor), and whether the anchor lies within
    #: reach of it -- the authored zero is read only for a piece near its
    #: anchor (owner RULINGS 2026-12-08n/o; ``None``: not read)
    zero: "float | None" = None
    near: bool = False


@_dc.dataclass(frozen=True)
class Attached:
    """A piece's rule (``ring`` | ``hang`` (rule 1 a storey off the seed's
    floor) | ``level`` | ``hung`` (rule 3) | ``aloft`` / ``zero`` (rule 4)
    | ``free``), the seed it rides
    (``None``: none), the plan gap to that seed (else the nearest), its
    lowest geometry over that seed's floor as authored (m) and over
    ``max(G)`` (``aloft_m``, rule 3); ``None``: no such seed, no geometry."""

    rule: str
    seed: "int | None"
    gap_m: float = float("inf")
    off_m: "float | None" = None
    aloft_m: "float | None" = None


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


class _Index:
    """Shapes by seed id, queried by plan distance."""

    def __init__(self, shapes: _t.Mapping[int, _t.Any]) -> None:
        from shapely.strtree import STRtree
        self.ids = sorted(g for g, s in shapes.items() if s is not None and not s.is_empty)
        self.geo = [shapes[g] for g in self.ids]
        self.tree = STRtree(self.geo) if self.ids else None

    def near(self, shape: _t.Any, reach_m: float) -> list[tuple[float, int]]:
        """``[(gap, id)]`` of the shapes within ``reach_m`` of ``shape``, nearest first."""
        if self.tree is None:
            return []
        return sorted((float(self.geo[int(k)].distance(shape)), self.ids[int(k)])
                      for k in self.tree.query(shape, predicate="dwithin", distance=reach_m))


def _hung(aloft_m: "float | None", storey: float) -> bool:
    """Rule 3's ONE comparison: a piece standing ``aloft_m`` over the
    highest ground its own family's seeds in reach show (``None``: no such
    seed) is HUNG when that is a storey or more.  Owner question (riders
    review §4 Q1, recommended and implemented yes): such a piece keeps its
    authored height beside the nearest of those buildings and rides it.
    A "no" is ``return False`` (every such piece stands on the ground)."""
    return aloft_m is not None and aloft_m >= storey


def _aloft(p: Piece, seeds: _t.Mapping[int, Seed], fam: _t.Sequence[int]) -> "float | None":
    """``p``'s lowest geometry over ``max(G)``, the ground levels of the
    seeds ``fam`` moved into its frame (``None``: none, or no geometry)."""
    g = [seeds[s].frame + y - p.p for s in fam for y in seeds[s].grounds]
    return None if p.low is None or not g else round(p.low - max(g), 3)


def _over_zero(p: Piece) -> "float | None":
    """Rule 4's height: a piece NEAR ITS ANCHOR -- its bottom (every part,
    posts and bridges included) over its family's zero line; ``None``: far
    from its anchor (its own underside seats it, 12-08o) or not read."""
    if not p.near or p.zero is None or p.low is None:
        return None
    return round(p.low - p.zero, 3)


def attach(seeds: _t.Mapping[int, Seed], pieces: _t.Mapping[int, Piece], *,
           ring_m: float, reach_m: float, storey: float, bar_m: float = 0.5
           ) -> dict[int, Attached]:
    """``gid -> Attached`` of every piece (module doc)."""
    rings = _Index({g: s.rings for g, s in seeds.items()})
    extents = _Index({g: s.rings if s.extent is None or s.extent.is_empty else s.extent
                      for g, s in seeds.items()})
    out: dict[int, Attached] = {}
    for gid, p in sorted(pieces.items()):
        if not len(p.boxes):
            out[gid] = Attached("free", None)
            continue
        shape = _box_poly(p.boxes)
        near = rings.near(shape, reach_m)
        fam = [(d, g) for d, g in extents.near(shape, reach_m) if p.unit in seeds[g].units]
        offs = {g: (None if p.low is None else
                    round(p.p + p.low - seeds[g].frame - seeds[g].floor, 3))
                for _d, g in (*near, *fam)}
        aloft = _aloft(p, seeds, [g for _d, g in fam])
        over = [(d, g) for d, g in near if _over(shape, seeds[g].rings, ring_m)]
        if over:
            d, g = over[0]
            off = offs[g]
            out[gid] = Attached("hang" if off is not None and abs(off) >= storey else "ring",
                                g, d, off, aloft)
            continue
        lvl = next(((d, g) for d, g in near if p.low is not None and p.rows & seeds[g].rows
                    and any(abs(p.p + p.low - seeds[g].frame - y) <= bar_m
                            for y in seeds[g].lows)), None)
        if lvl is not None:
            out[gid] = Attached("level", lvl[1], lvl[0], offs[lvl[1]], aloft)
            continue
        if _hung(aloft, storey):
            d, g = fam[0]
            out[gid] = Attached("hung", g, d, offs[g], aloft)
            continue
        up = _over_zero(p)
        if up is not None:
            # rule 4 (RULINGS 2026-12-08n (2)/(3)): near its anchor
            beside = extents.near(shape, storey) if up > bar_m else []
            g = beside[0][1] if beside else None
            out[gid] = Attached("aloft" if up > bar_m else "zero", g,
                                beside[0][0] if beside else float("inf"),
                                offs.get(g) if g is not None else None, up)
            continue
        out[gid] = Attached("free", None, near[0][0] if near else float("inf"),
                            offs[near[0][1]] if near else None, aloft)
    return out
