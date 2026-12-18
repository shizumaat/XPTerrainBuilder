"""THE AIRSIDE CONTACTS OF ONE GROUP (spec ``airside-serves-groups-20261218``
§3.1; owner RULINGS 2026-12-18r (3), 2026-12-18e (2)).

The airside serves a group's contacts as ONE rigid set.  Each contact stands
at the group's own level there (its frame's ``y``):

* ``door`` -- the door line (``GroupRecord.door_line``, 12-07a (4)) at the
  wall level its seat reads (:func:`door_y`: the modal wall-bottom level, or
  the airside-facing wall level that stands the group within
  :data:`FLOOR_DOOR_M` of its floor zero, 12-13d (1));
* ``pad`` -- every pad the group owns, at its underside level ``y_k``.

OWNER CALL (2) (RULINGS 2026-12-18e): the apron is shaped to the building's
floor levels that get a pad; a door line at no pad level is LISTED
(:attr:`Contact.listed` says why), never served.  A group with no pad has its
door line as its one contact.

Stage S1 of the spec: the seat reads its door level here and the table is
reported; no row is written from it yet.  Pure: no map, no solve.  Nothing
here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

__all__ = ["FLOOR_DOOR_M", "NOT_A_PAD_LEVEL", "Contact", "contacts_of", "door_y"]

#: a wall level confirms the group's floor zero within the visibility bar on
#: ground and objects (owner RULINGS 2026-09-12y, 12-07d)
FLOOR_DOOR_M = 0.5
#: why a door line is listed, never served (owner call (2), 2026-12-18e)
NOT_A_PAD_LEVEL = "door line at no pad level (RULINGS 2026-12-18e (2))"


@_dc.dataclass(frozen=True)
class Contact:
    """One airside contact: ``kind`` (``door`` | ``pad``), the group's level
    ``y`` there, its length (a door line's metres; 0 for a pad), a pad's
    ``key`` and, for a contact the airside does not serve, why (``listed``)."""

    kind: str
    y: float
    length_m: float = 0.0
    key: "str | None" = None
    listed: "str | None" = None


def door_y(line: _t.Any, a: float, floor: "float | None", multi_min: int) -> "float | None":
    """The wall level a door line seats its group at: ``line.y`` without a
    floor zero; with one, the airside-facing wall level (the line or one of
    its ``others`` of at least ``multi_min`` cells) that puts the zero ``a -
    y`` within :data:`FLOOR_DOOR_M` of ``floor`` -- ``a`` the airside's level
    at the door -- or ``None`` where none does."""
    if floor is None:
        return float(line.y)
    ys = [float(line.y)] + [float(y) for y, k in (line.others or ()) if int(k) >= multi_min]
    y = min(ys, key=lambda v: abs(a - v - floor))
    return None if abs(a - y - floor) > FLOOR_DOOR_M else y


def contacts_of(rec: _t.Any, pads: _t.Iterable[tuple[str, float]],
                y_door: "float | None" = None, dz: float = 0.25) -> tuple[Contact, ...]:
    """The group's airside contacts (module doc): its door line at ``y_door``
    (default its modal level) and each pad ``(key, y_k)`` it owns.  The door
    line is listed where no pad stands within ``dz`` of its level."""
    pads = [(str(k), float(yk)) for k, yk in pads]
    out: list[Contact] = []
    line = getattr(rec, "door_line", None)
    if line is not None:
        y = float(line.y) if y_door is None else float(y_door)
        on_pad = not pads or any(abs(y - yk) <= dz for _k, yk in pads)
        out.append(Contact("door", y, float(line.length_m), None,
                           None if on_pad else NOT_A_PAD_LEVEL))
    out.extend(Contact("pad", yk, 0.0, k) for k, yk in pads)
    return tuple(out)
