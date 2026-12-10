"""DOES A LOOSE PIECE TOUCH ITS HOST GROUP? (owner RULINGS 2026-12-10e;
12-07a (6), 12-08l; G4, ``group_write``).

Owner 2026-12-10T15:38Z, on HECA's floating sidewalks and curbs: "Some are
not connected to anything, so I expected those to be on their local
ground, and the ones that do connect, should be seated with their
buildings."  A piece G4 does not seat as part of a group (a soft group's
parts, a ground sheet, a part no group reads) that its host would hold a
storey or more over its own ground is held by it only where authored up
there (``group_write._held``) or where it TOUCHES that group: a part box of the piece within ``touch_m``
(``[placement] touch_gap_m``) in plan of a part of the group, whose height
span lies within ``touch_graph.VETO_M`` of the piece's.  A piece made only
of GROUND SHEETS touches nothing: the footprint view's own law (L1, #2074,
12-02a (1)) -- a sheet links nothing -- so a plate abutting a group's
plates on lower ground lies on its own ground, never held in the air by
them (HECA's forecourt asphalt 12 m over the road).

The group is read WHOLE, across every row it has parts in, each part at
its record's height (``z0 + Member.offset_m + y``, the record's ONE frame,
``group_frame``): a tower's upper floor plates are one resource and its
walls another, and the floors touch the walls, not the ground floor of
their own row.  Nothing here names a pack, an object or an airport.
"""
from __future__ import annotations

import functools as _ft
import math
import typing as _t

import numpy as np

from .placement_boxes import hull_of
from .touch_graph import VETO_M

__all__ = ["GroupParts"]


@_ft.lru_cache(maxsize=1)
def _sheet_law() -> tuple:
    from ..law import Law
    from .free_line import free_law
    return free_law(), float(Law.load().tables.structures.placement.isolated_sheet_max_aspect)


def _is_sheet(p: _t.Any) -> bool:
    """A GROUND SHEET as the footprint view reads one (V1): neither solid
    nor a line, its height at most ``[placement] isolated_sheet_max_aspect``
    of its plan diagonal (its box, in metres)."""
    flaw, aspect = _sheet_law()
    if p.line or flaw.solid(p):
        return False
    b = p.box
    diag = 111_195.0 * math.hypot(b[2] - b[0], (b[3] - b[1]) * math.cos(math.radians(b[0])))
    return float(getattr(p, "height_m", 0.0) or 0.0) <= aspect * diag


class GroupParts:
    """The parts of every seated group, read once per G4 call: per group
    id, the part boxes and their bottom and top heights (m MSL) in the
    group's frame."""

    def __init__(self, plan: _t.Any, by_gid: _t.Mapping[int, _t.Any],
                 off: _t.Mapping[tuple, float], z0: _t.Callable[[_t.Any], "float | None"]):
        self._by_gid, self._off, self._z0 = by_gid, off, z0
        self._part = {int(p.pid): (p, str(m.id)) for u in plan.units for m in u.members
                      for p in m.parts}
        self._memo: dict[int, "tuple | None"] = {}

    def _of(self, gid: int) -> "tuple | None":
        """Group ``gid``'s part boxes and height spans, or ``None``."""
        if gid in self._memo:
            return self._memo[gid]
        rec = self._by_gid.get(gid)
        z0 = None if rec is None else self._z0(rec)
        boxes, lo, hi = [], [], []
        for q in rec.pids if z0 is not None else ():
            got = self._part.get(int(q))
            off = None if got is None else self._off.get((got[1], gid))
            if off is None:
                continue
            p = got[0]
            b = float(z0) + float(off) + float(p.base_y)
            boxes.append(p.box)
            lo.append(b)
            hi.append(b + float(getattr(p, "height_m", 0.0) or 0.0))
        self._memo[gid] = (None if not boxes else
                           (np.asarray(boxes, dtype=float), np.asarray(lo), np.asarray(hi)))
        return self._memo[gid]

    def touches(self, gids: _t.Iterable[int], ps: _t.Sequence[_t.Any], z: float,
                touch_m: float) -> bool:
        """Does piece ``ps``, its row's file origin at ``z`` (m MSL), touch
        any of the groups ``gids`` (module doc)?"""
        from .placement_contact import boxes_touch
        if all(_is_sheet(p) for p in ps):
            return False
        lo_p = z + min(float(p.base_y) for p in ps)
        hi_p = z + max(float(p.base_y) + float(getattr(p, "height_m", 0.0) or 0.0)
                       for p in ps)
        mine = [p.box for p in ps]
        hull = hull_of(mine)
        for gid in sorted(set(gids)):
            got = self._of(gid)
            if got is None:
                continue
            b, lo, hi = got
            keep = (lo - VETO_M <= hi_p) & (hi + VETO_M >= lo_p)
            if keep.any():
                near = [tuple(x) for x in b[keep]]
                if boxes_touch(mine, near, hull, hull_of(near), touch_m):
                    return True
        return False

