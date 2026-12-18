"""A LINE NODE STANDS AT ITS AUTHORED ZERO (guideway misses spec 2026-12-17
rule I; RULINGS 2026-12-17a AMENDED (7)).

A line node (``outline_links``: a piece of the line on piers between two
guideway spans, stamped as a ``line_node`` connector verdict) is parted out
by the object stage as a cut group of its own and takes no group zero.  Its
bodies would then seat by their lowest feet -- and a pack's piers are often
authored far under the unit's zero so they bury on slopes (KPHX: 13.23 m),
which stood the node 13 m over the track it carries.  Instead the node
stands LEVEL where its author put it: every body's ``y = 0`` at the
unit's authored zero (:func:`unit_zero`: the ground at the unit's anchor
plus its ``OBJECT_AGL`` lift), seated by ``open_frame_seat.at_zero``.  Nothing here names an
airport, a pack or a resource."""
from __future__ import annotations

import typing as _t

__all__ = ["line_roots", "unit_zero"]

#: the reason head a line node's seated bodies carry
REASON = "line node at its authored zero (guideway rule I)"


def line_roots(plan: _t.Any, groups: _t.Mapping[int, int]) -> frozenset[str]:
    """The object stage's group roots (``footprint_view.group_root``) of
    every line node stamped on ``plan``, over its groups ``groups``
    (``footprint_view.cut_view``'s)."""
    from .footprint_connector import verdicts_of
    from .footprint_view import FREE, group_root
    out = set()
    for v in verdicts_of(plan) or ():
        if getattr(v, "line_node", False):
            out.update(group_root(groups[p]) for p in v.pids
                       if groups.get(p, FREE) != FREE)
    return frozenset(out)


def unit_zero(u: _t.Any, surface: _t.Any) -> "float | None":
    """The unit's AUTHORED zero: the ground at its anchor plus its
    ``OBJECT_AGL`` lift -- the one level every line node of the unit stands
    at (owner call 2: "level line nodes at authored height")."""
    if surface is None:
        return None
    z = surface(float(u.anchor[0]), float(u.anchor[1]))
    return None if z is None else float(z) + float(getattr(u, "agl_m", 0.0) or 0.0)
