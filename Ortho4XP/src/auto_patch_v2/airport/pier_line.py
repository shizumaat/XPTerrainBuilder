"""WHAT STANDS ON A LINE OF PIERS (owner RULINGS 2026-12-17b (1); 2026-12-17a
AMENDED (7); guideway misses spec 2026-12-17 rules H, I): the one predicate
the link law, the line-node law and a group's root choice read.

A piece of an outline group -- a link region, an elevated run of one, or a
building core -- reads ON PIERS when its column reading
(``outline_links._reads``: ``(body cells, share standing over a storey,
share of supports, supports, median support m², ...)``) has at least two
SUPPORTS (8-connected pieces of cells whose lowest surface comes within a
storey of our ground) and those supports, with what they enclose, cover
at most ``[bridge] deck_pier_footprint_max`` of its body cells: open
under, on a line of piers.

:func:`guideway_members` is the same reading as the object stage holds
it: the part ids of every cut guideway span and every LINE NODE (rule I)
stamped on a plan.  A group's root (12-17a AMENDED (7)) is never one of
them.  Nothing here names an airport, a pack or a resource."""
from __future__ import annotations

import typing as _t

__all__ = ["on_piers", "guideway_members"]


def on_piers(column: _t.Sequence[float], pier_max: float) -> bool:
    """``column`` (module doc) reads open under on a line of piers."""
    return (len(column) >= 4 and column[0] > 0 and column[3] >= 2
            and column[2] <= pier_max)


def guideway_members(plan: _t.Any) -> frozenset[int]:
    """The part ids of every cut guideway span and every line node stamped
    on ``plan`` (``footprint_connector.verdicts_of``)."""
    from .footprint_connector import verdicts_of
    return frozenset(int(p) for v in verdicts_of(plan) or ()
                     if not v.solid and (getattr(v, "guideway", False)
                                         or getattr(v, "line_node", False))
                     for p in v.pids)
