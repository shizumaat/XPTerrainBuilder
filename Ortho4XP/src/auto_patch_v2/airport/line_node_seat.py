"""A LINE NODE STANDS AT ITS AUTHORED ZERO (guideway misses spec 2026-12-17
rule I; RULINGS 2026-12-17a AMENDED (7)).

A line node (``outline_links``: a piece of the line on piers between two
guideway spans, stamped as a ``line_node`` connector verdict) is parted out
by the object stage as a cut group of its own and takes no group zero.  Its
bodies would then seat by their lowest feet -- and a pack's piers are often
authored far under the unit's zero so they bury on slopes (KPHX: 13.23 m),
which stood the node 13 m over the track it carries.  Instead each body
stands where its author put it: the model's ``y = 0`` at the ground under
the body's anchor plus the unit's ``OBJECT_AGL`` lift -- the route a cut
span's footless pieces take ("authored y kept").  Nothing here names an
airport, a pack or a resource."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

__all__ = ["line_roots", "seat_at_authored"]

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


def seat_at_authored(record: _t.Any, m: _t.Any, take: _t.Callable[[_t.Any], bool],
                     agl_m: float) -> _t.Any:
    """``record`` with every body ``take`` accepts seated at its authored
    zero: ``y = 0`` at its anchor's surface plus ``agl_m`` (module doc)."""
    from .placement_file import named_body
    out = []
    for b in record.bodies:
        a = b.anchor
        if a.surface_z is None or not take(b):
            out.append(b)
            continue
        y0 = -float(agl_m)
        off = tuple(a.offset)
        a2 = _dc.replace(a, y_zero=y0, offset=(off[0], y0, off[2]),
                         reason=f"{REASON}; was: {a.reason}")
        out.append(named_body(m, b, anchor=a2))
    return _dc.replace(record, bodies=tuple(out))
