"""EVERY BODY STANDS ON ITS PLACEMENT'S OWN ANCHOR (owner 2026-12-07T20:08Z;
RULINGS 2026-12-08c/e; issue #2405; #2075).

Owner, 20:08Z: "If they already have their one anchor, then we just
realign the anchor with the building and set the MSL level" -- a seat
moves an object VERTICALLY only, never horizontally.

A cut gave each body its own anchor point (its foot, its group's point,
a drawn spot outside a higher pack's exclusion box, a point off a walled
cut's rise) and compensated the vertices by the authored ``(x, z)``
offset there.  X-Plane does not place a file the way the plan's flat
frame reads that offset: a body re-anchored up to 1.4 km from its row
stood up to 2.4 m (median 0.15 m) off its authored place (KMCI 1.0.612,
81 bodies; #2405, the owner's sim read of shifted doors).

THE RULE (:func:`at_row`).  Every written body is anchored at its
placement's own point and heading, its file's ``x, z`` exactly the
authored ones (offset ``(0, y_zero, 0)``), and its row is ``OBJECT_MSL``
at the height the plan seats its zero at (``Body.msl_z``: the row height
a plan seat gave it, else the ground the plan read for its old anchor plus
its authored lift, :func:`_old_row`) -- so its zero stays the plan's, and
nothing moves horizontally at all.  A body already at its placement's point is
left as it is.  A body whose old height cannot be read is left and
counted (``row_anchor_unread``).  A body its zero alone seated keeps
saying so (``Body.zero_row``): the passes that join a placement's bodies
by zero (``split_bar`` 11-19j, ``soft_join`` 12-03d) still join it --
without that, KMCI's black-glass rows wrote 35 line files where they had
written 2 (object_defs 1,831 -> 1,897).

It also settles #2075 (a split body under a higher pack's
``sim/exclude_obj`` box): every body's anchor IS its placement's, so it
is drawn exactly when its placement is.

A body whose seat tilt is baked is written ``R·(v − offset)`` about its
anchor (``obj8_split.tilt_matrix``): moving the offset by ``D`` moves its
geometry by ``−R·D`` where the anchor moved by ``D``, so its row takes
``(R·D)ᵧ`` more and the drawn model stays put to the cosine of the capped
tilt (under 0.04 % of the move).
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

__all__ = ["at_row", "REASON"]

#: the anchor reason a re-anchored body's reason opens with
REASON = "on its placement's own anchor, seated by its row (#2405)"
#: a body anchor within this of its placement's point is ON it (deg,
#: ~0.1 mm; the plan's own anchors are copied, never recomputed)
_SAME_DEG = 1e-9
#: an authored offset within this is none (m)
_SAME_M = 1e-6


def _old_row(body: _t.Any, surface: _t.Callable | None) -> float | None:
    """The height the plan seats the body's zero at from its CURRENT
    anchor: its row when the plan seats it by row, else the ground the
    plan read for that anchor (``surface_z``, what its ``y_zero`` was
    taken from) plus its authored lift; the ground under the anchor only
    where the plan read none (``None``: unknown).

    MEASURED (KMCI, lb12r2d): reading the ground under the old anchor
    first put 19 bodies of a footless group 0.2-1.6 m off the group zero
    the plan gave them (``CEILING-DECO``: one zero 310.60 became 309.2 to
    312.2) -- their ``surface_z`` is the ground under their own
    footprint, not under the anchor point -- and split one file in 9."""
    if getattr(body, "msl_z", None) is not None:
        return float(body.msl_z)
    a = body.anchor
    z = a.surface_z
    if z is None and surface is not None:
        z = surface(a.lat, a.lon)
    if z is None:
        return None
    return float(z) + float(getattr(body, "lift_m", 0.0) or 0.0)


def _on_row(body: _t.Any, record: _t.Any) -> bool:
    """Is ``body`` anchored at its placement's own point with its file's
    ``x, z`` the authored ones?"""
    a = body.anchor
    off = tuple(getattr(a, "offset", (0.0, 0.0, 0.0)) or (0.0, 0.0, 0.0))
    return (abs(float(a.lat) - float(record.lat)) <= _SAME_DEG
            and abs(float(a.lon) - float(record.lon)) <= _SAME_DEG
            and abs(float(off[0])) <= _SAME_M and abs(float(off[2])) <= _SAME_M)


def at_row(record: _t.Any, surface: _t.Callable | None = None,
           counts: dict[str, int] | None = None) -> _t.Any:
    """``record`` (a ``placement_record.Split``) with every body on its
    placement's own anchor, seated by its row (module doc)."""
    out, moved = [], False
    for b in record.bodies:
        if _on_row(b, record):
            out.append(b)
            continue
        row = _old_row(b, surface)
        k = "row_anchor_unread" if row is None else "row_anchor_bodies"
        if counts is not None:
            counts[k] = counts.get(k, 0) + 1
        if row is None:
            out.append(b)
            continue
        out.append(_moved(b, record, row))
        moved = True
    return _dc.replace(record, bodies=tuple(out)) if moved else record


def _moved(b: _t.Any, record: _t.Any, row: float) -> _t.Any:
    """``b`` anchored at its placement's point, its geometry and drawn zero
    kept."""
    a = b.anchor
    y0 = float(a.y_zero)
    off = (0.0, y0, 0.0)
    a2 = _dc.replace(a, lat=float(record.lat), lon=float(record.lon), offset=off,
                     reason=f"{a.reason}; {REASON}")
    seat = getattr(b, "seat", None)
    if seat is not None and getattr(seat, "applied", False):
        from .obj8_split import tilt_matrix
        d = (off[0] - a.offset[0], 0.0, off[2] - a.offset[2])
        row += float((tilt_matrix(seat.grad) @ d)[1])
    zero_row = getattr(b, "msl_z", None) is None or bool(getattr(b, "zero_row", False))
    return _dc.replace(b, anchor=_dc.replace(a2, surface_z=row), msl_z=row, lift_m=0.0,
                       zero_row=zero_row)
