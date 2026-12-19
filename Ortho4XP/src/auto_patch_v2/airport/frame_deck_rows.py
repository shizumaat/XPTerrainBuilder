"""A PACK CUT'S DECK ROW WITH NOTHING TO CUT IS SEATED BY ITS OWN DECK PIECES
(#2432 follow-up, lane l2432b; owner 2026-11-05 §0.5 and #1883 r3 B1: a
frame's deck pieces sit flush with what they carry, the frame's other rows at
its zero; RULINGS 2026-10-26d the reading).

A deck placement of a pack cut's frame (``object_floor.seat_records``'
``FRAME_SEAT``) is planned in its unit: ``placement_plan`` seats each deck
BODY flush with the solved surface at its end lines
(``cut_deck_seat.seat_cut_decks``), and every rider standing on a deck piece
rides that piece's seat (``cut_deck_seat.cut_seats`` / ``seat_under``).  A
deck placement made of nothing but its deck slabs has no genuine solid
component, so the unit holds it with no parts, the plan forms no body, and
the row was KEPT and written whole at the frame's zero.  MEASURED LGAV
(FlyTampa, capture 1381c585b): ``Trench_00`` -- three slabs over two taxiway
crossings 1.5 km apart -- stood at the frame zero 77.35: its slab tops
0.65-1.57 m over the taxiway end lines at the first crossing (where
``Trench_01``'s deck, the same plan, sits flush at 75.96 and the bridge
fences ride the piece seat 76.26, 0.95 m inside ``Trench_00``) and 2.05 m
under the taxiway at the second (its riders there at 79.44).

THE RULE.  Such a row is seated by the SAME reading its riders already ride:
each of its deck pieces seated over the pack's cut (``cut_seats``) at that
piece's zero.  Pieces whose zeros agree within ``tol_m`` are one seat; one
seat is a plain row seat, several are bands of the row along the line their
centres run on, cut at the middle of each gap (``trench_rows.write_bands``:
each band's body ``OBJECT_MSL`` at the row's own point and heading, 12-08c/e:
nothing moves horizontally).  Seats whose pieces overlap along that line do
not band: the row keeps the frame's zero (``frame_decks_refused``), as does a
row none of whose pieces is seated over the cut (``frame_decks_unseated``).

Geometry only: nothing here names a pack, a resource or an airport."""
from __future__ import annotations

import collections
import os
import typing as _t

import numpy as np

from ..geom.place_matrix import ll_authored
from . import cut_deck_seat as _cds
from .deck_plates import _pristine
from .object_floor import BANDS_KEY, FRAME_SEAT
from .trench_rows import TrenchRows, _row, _seat, write_bands

__all__ = ["frame_deck_rows"]

#: the ``MslSeat.why`` of a row seated by its deck pieces, and its bodies'
_WHY = "frame_deck_seat"
#: the open outer ends of the first and the last band (authored metres)
_FAR = 1.0e7


def _member(units: _t.Sequence, pid: str) -> "tuple[_t.Any, tuple] | None":
    """``(member, origin)`` of the unit member ``pid`` holding no parts."""
    for u in units or ():
        for m in getattr(u, "members", ()) or ():
            if str(getattr(m, "id", "")) == pid and not getattr(m, "parts", ()):
                return m, tuple(getattr(m, "origin", None) or u.anchor)
    return None


def _groups(seats: _t.Sequence[tuple[tuple, float]], tol_m: float) -> list[list]:
    """The pieces' seats grouped by zero (consecutive zeros within ``tol_m``)."""
    out: list[list] = []
    for box, z in sorted(seats, key=lambda s: s[1]):
        if out and z - out[-1][-1][1] <= tol_m:
            out[-1].append((box, z))
        else:
            out.append([(box, z)])
    return out


def _zero(g: list) -> float:
    return float(np.mean([z for _b, z in g]))


def _bands(groups: list[list], row: _t.Any) -> "list[tuple] | None":
    """``[(zero, band, ())]`` per group in the row's AUTHORED plan, ordered
    along the line through the two farthest groups' centres and cut at the
    middle of each gap; ``None`` where two groups overlap along it."""
    lat, lon = float(row.lat), float(row.lon)
    hd = float(getattr(row, "heading_deg", 0.0) or 0.0)
    pts = [np.asarray([ll_authored(lat, lon, hd, la, lo) for b, _z in g
                       for la in (b[0], b[2]) for lo in (b[1], b[3])], float) for g in groups]
    centres = np.asarray([p.mean(axis=0) for p in pts])
    far = np.hypot(*(centres - centres[0]).T)
    u = centres[int(far.argmax())] - centres[0]
    if not far.max():
        return None
    u = u / np.hypot(*u)
    span = sorted((float((p @ u).min()), float((p @ u).max()), _zero(g))
                  for p, g in zip(pts, groups, strict=True))
    if any(a[1] >= b[0] for a, b in zip(span, span[1:])):
        return None
    cut = [-_FAR] + [0.5 * (a[1] + b[0]) for a, b in zip(span, span[1:])] + [_FAR]
    return [(z, (float(u[0]), float(u[1]), cut[k], cut[k + 1]), ())
            for k, (_lo, _hi, z) in enumerate(span)]


def frame_deck_rows(dump: _t.Any, records: _t.Iterable[_t.Mapping], units: _t.Sequence,
                    surface: _t.Any, pack_root: str, *, step_m: float, on_fraction: float,
                    tol_m: float, written: _t.AbstractSet[int] = frozenset(),
                    write: bool = True) -> TrenchRows:
    """Every ``FRAME_SEAT`` row (no trench bands) whose unit member holds no
    parts and whose row the plan did not write (``written``), seated by its
    deck pieces (module doc).  ``write`` False plans the cut and returns no
    files."""
    counts: collections.Counter = collections.Counter()
    out: dict = {"splits": [], "msl": [], "files": []}
    records = list(records or ())
    cuts = _cds.cut_rings(records)
    if not cuts or step_m <= 0.0:
        return TrenchRows()
    for rec in records:
        if not hasattr(rec, "get") or rec.get("seat") != FRAME_SEAT or rec.get(BANDS_KEY):
            continue
        got = _member(units, str(rec.get("id", "")))
        i, row = _row(dump, rec, written) if got is not None else (-1, None)
        if row is None:
            continue
        seats = _cds.cut_seats(got[0], got[1], surface, cuts, step_m, on_fraction)
        if not seats:
            counts["frame_decks_unseated"] += 1
            continue
        groups = _groups(seats, tol_m)
        elev = float(rec["elevation"])
        if len(groups) == 1:
            out["msl"].append(_seat(i, row, _zero(groups[0]), _WHY))
            counts["frame_decks_one_band"] += 1
        else:
            band = _bands(groups, row)
            path = _pristine(os.path.join(pack_root, str(row.def_path)))
            if band is None or not write_bands(i, row, band, path, elev, counts, out,
                                               "frame_decks", _WHY, "#2432"):
                counts["frame_decks_refused"] += 1
                continue
        print(f"  frame deck row {rec.get('id')} {row.def_path}: {len(seats)} deck piece(s) "
              "seated over the pack's cut at " + ", ".join(f"{_zero(g):.2f}" for g in groups)
              + f" (frame zero {elev:.2f}; #2432)")
    return TrenchRows(tuple(out["splits"]), tuple(out["msl"]),
                      tuple(out["files"]) if write else (), dict(counts))
