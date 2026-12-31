"""THE GENERATED DECKS STAGE 1 WITHHOLDS (owner RULINGS 2026-11-19s (1);
``planar/deck_airside``): which of the full map's generated decks stage 1's
map leaves out, and the no-bridge measurement arm.  Model-level so the
planar cut and the constraints (``constraints/deck_floor_follow``, which may
not import ``planar``) read ONE answer.  Moved from ``planar/deck_airside``
unchanged.  Nothing here names an airport.
"""
from __future__ import annotations

import contextlib
import typing as _t

__all__ = ["FILL_MARK", "FILL_REACH_M", "fill_vertices", "withheld", "no_bridge_arm"]

#: the evidence mark of the cell stage 1's map fills a withheld deck's ring with
#: (``planar/deck_airside``; and of every cell the ring cut)
FILL_MARK = "deck_fill"
#: what stands within this of a withheld deck's ring meets its fill: over a pack's hole
#: the ring touches the pavement only at its ends (m)
FILL_REACH_M = 2.0


def fill_vertices(planar: _t.Any) -> set[int]:
    """The vertices of ``planar``'s fills (:data:`FILL_MARK`): what lies under them
    -- the author's ground, the survey of the trench -- is what the deck spans and
    states no level on them."""
    return {v for f in planar.faces.values() if FILL_MARK in f.ref
            for ring in (f.ring, *f.holes) for v in planar.ring_vertices(ring)}

#: THE NO-BRIDGE MEASUREMENT ARM (``tools/v2_solve_replay.py --no-bridge``,
#: never a build): the full map withholds its generated decks too, so the
#: whole build is the no-bridge solve the 19s bar is read against
_ARM: list[list] = []


@contextlib.contextmanager
def no_bridge_arm() -> _t.Iterator[None]:
    """Inside, the FULL map withholds its own generated decks (``_ARM``)."""
    _ARM.append([])
    try:
        yield
    finally:
        _ARM.pop()


def withheld(decks: _t.Sequence = ()) -> tuple:
    """The full map's GENERATED decks while stage 1's map is derived
    (``model/stage_one``: inside ``stage_one()`` under ``from_full``);
    ``()`` on the full map -- but under :func:`no_bridge_arm` the full
    map's own (``decks``, recorded for its stage 1)."""
    from .stage_one import deriving, full_map
    from .structures import is_carved
    full = full_map()
    if _ARM:
        if full is None and decks:
            _ARM[-1][:] = [d for d in decks if is_carved(d)]
        return tuple(_ARM[-1])
    if full is None or not deriving():
        return ()
    return tuple(d for d in getattr(full, "decks", ()) or () if is_carved(d))
