"""PIECES: A SEPARATE OBJECT STANDS ON ITS OWN GROUND (owner RULINGS
2026-12-08l/p, with 12-08n (1)/(3), 12-08o and 12-08c; architecture review
``docs/specs/beta12-seating-arch-review-20261208.md`` §2).

A STRUCTURE is a group record: a connected set of parts under the gap test
on FULL geometry (``footprint_view`` with ``full_links``: 12-07a (6)'s
margin, thin, animated and line parts included).  A SEED is a structure
with its own floor (its root read from ``level_cells_min`` seat cells, or
a root of at least ``level_min_m2``); every other structure is a PIECE.

THE GAP DECIDES EVERYTHING (12-08p (C)): a piece is an entire separate
object -- a clear gap parts it from everything else -- so it rides
nothing; it sits on its own ground (12-08l: no shape classification, no
"beside" or "under" reading; 12-08n (2), riding the nearest structure,
is WITHDRAWN).  Which ground:

* ``zero`` -- NEAR ITS ANCHOR (within ``reach_m``): its authored zero on
  our ground (12-08c, 12-08n (3)), never its lowest geometry dragged to
  the ground.  ``aloft_m`` is its bottom -- every part, posts and
  full-geometry bridges included -- over that zero line (``-agl``): a
  separate object drawn more than ``bar_m`` up is listed for the owner
  (12-08p: such a wall light or roof unit keeps its height over our
  ground, not over its building).  ``group_record`` stands it where
  something outside the plan holds it, if anything does.
* ``free`` -- far from its anchor: its own underside on the ground where
  it stands (12-08o; the anchor's zero means nothing there); and near it,
  a piece drawn more than ``bar_m`` UNDER its zero line (12-08n (3)'s
  zero is for an object drawn at ground level: a bridge pier parted from
  its deck reaches 15 m under the deck's zero, and its twins far from the
  anchor stand on their own underside -- one verdict for twins; lane
  lb12r2f's reading, asked of the owner).

Heights are each structure's frame (``airport/group_frame``).  Nothing
here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["Piece", "Attached", "attach"]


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
    """A piece's ground (``zero`` | ``free``, module doc) and its bottom
    over its authored zero line (``aloft_m``; ``None``: not read)."""

    rule: str
    aloft_m: "float | None" = None


def _over_zero(p: Piece) -> "float | None":
    """A piece NEAR ITS ANCHOR: its bottom (every part, posts and bridges
    included) over its family's zero line; ``None``: far from its anchor
    (its own underside seats it, 12-08o) or not read."""
    if not p.near or p.zero is None or p.low is None:
        return None
    return round(p.low - p.zero, 3)


def attach(pieces: _t.Mapping[int, Piece], bar_m: float = 0.5) -> dict[int, Attached]:
    """``gid -> Attached`` of every piece (module doc)."""
    out: dict[int, Attached] = {}
    for gid, p in sorted(pieces.items()):
        up = _over_zero(p) if len(p.boxes) else None
        if up is None:
            out[gid] = Attached("free")
        else:
            out[gid] = Attached("zero" if up >= -bar_m else "free", up)
    return out
