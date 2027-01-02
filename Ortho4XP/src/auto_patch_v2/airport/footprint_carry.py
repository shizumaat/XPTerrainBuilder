"""§16g (3)/(11) THE UNIT CARRY AND THE UNIT'S CONTENTS — the carry
machinery split out of ``footprint_unit`` (issue #303: that file passed
the 1,500-line split point again, after the ``footprint_seats`` split of
issue #104 / RULINGS 2026-09-13bz).

No behaviour of its own.  The unit carry and the contents seat it held
(issues #31, #10, #289, #290) were deleted by the grouping stage 3 (owner
RULINGS 2026-12-02a V6: a body is the placement x group, seated by its
group's zero); what is left is the :class:`UnitCarry` record, the owner's
railway carve-out :func:`is_connector_length` (09-18s) and the counts
keys the instruments read.  ``footprint_unit`` re-exports every name.
"""
from __future__ import annotations

import math as _math

from .placement_contact import m_per_deg_exact

__all__ = ["UNIT_CARRY",
           "is_connector_length"]


#: issue #31 (§16g (11), the owner's SPJC read of 2026-09-30y: "the
#: terminal ... separating from its jetways"): the reason a FOOTLESS
#: placement carried by its own FOOTPRINT UNIT records, and the counts
#: key both instruments read.  §16 (3)'s ``footless_own_ground`` keeps
#: only the footless pieces no unit of the plan admits.
UNIT_CARRY = "footless_carried_by_unit"

def is_connector_length(box: "tuple[float, float, float, float] | None",
             span_max_m: float) -> bool:
    """The owner's railway carve-out (09-18s), read on a plan box: a
    piece whose plan diagonal reaches ``span_max_m`` is the CONNECTOR
    class, never bound rigidly to one unit's datum.  0 disarms."""
    if span_max_m <= 0.0 or box is None:
        return False
    ml, mo = m_per_deg_exact(0.5 * (box[0] + box[2]))
    return _math.hypot((box[2] - box[0]) * ml,
                       (box[3] - box[1]) * mo) >= span_max_m
