"""A PACK-DECK TRENCH'S PLATES ARE BANDS OF ITS FRAME (#2396 E3, owner
RULINGS 2026-12-08y): the object stage's half of
``planar/floor_decks._trench_decks``.

The patch half publishes, on the FRAME_SEAT record of the trench's deck
and of every row riding it (``object_floor.seat_records``), the
``object_floor.BANDS_KEY`` key: the deck row's authored ``zero`` and per
plate its ring and its two end lines' stations (lat/lon), each station's
end (0 / 1) and the deck's authored top there, and the plate's grade cap
(``FloorDeck.grade_cap``; ``None`` one rigid zero).  This reads it back as
``deck_plates._FramePlates``: the frame cut into one band per plate
(``geom/plate_bands``, the gaps' middles), each band seated ABSOLUTELY
on its own end lines (its zero the stations' ground less the deck's top
there, ``_FramePlates.zero_ref``) and graded between them (``_span_grade``
split by ``_FramePlates.ends``).  Every member is cut in ITS OWN authored
frame (the roof's halves, the fences, the barriers are each their own
row), so its bodies are cut at the same gaps and ride the same zeros, its
authored zero off the deck's carried along (``_band_seats``: ``zero_ref``
is the deck's).

Nothing here names a pack, a resource or an airport."""
from __future__ import annotations

import typing as _t

import numpy as np

from ..geom.place_matrix import ll_authored
from ..geom.plate_bands import plate_bands
from .deck_plates import _FramePlates
from .object_floor import BANDS_KEY

__all__ = ["floor_frame_plates"]

def _bands(rec: dict, origin: tuple[float, float], heading: float, reach_m: float,
           counts: dict) -> "_FramePlates | None":
    """The bands of ``rec`` in the authored frame at ``origin`` /
    ``heading`` (the member's own: its bodies are cut in it)."""
    pieces = rec.get("pieces") or ()
    rings = [np.asarray([ll_authored(*origin, heading, la, lo) for la, lo in p["ring"]], float)
             for p in pieces]
    plates = plate_bands(rings, reach_m) if len(rings) >= 2 else None
    if plates is None or len(plates) != len(rings):
        counts["trench_bands_refused"] = counts.get("trench_bands_refused", 0) + 1
        return None
    st, tops, ends = [], [], []
    for p in pieces:
        for q, t, e in zip(p["stations"], p["tops"], p["ends"], strict=True):
            st.append((float(q[0]), float(q[1])))
            tops.append(float(t))
            ends.append(int(e))
    caps = [float(p["cap"]) for p in pieces if p.get("cap") is not None]
    return _FramePlates("", plates, origin, heading, tuple(st),
                        keep=(True,) * len(plates), grade_cap=max(caps) if caps else None,
                        station_tops=tuple(tops), ends=tuple(ends),
                        zero_ref=float(rec["zero"]))


def floor_frame_plates(members: _t.Sequence[_t.Any], records: _t.Iterable[_t.Any],
                       reach_m: float, counts: "dict | None" = None
                       ) -> "_FramePlates | None":
    """The trench bands (module doc) in the frame of the first of
    ``members`` whose seat record carries :data:`BANDS_KEY`, or None: none
    does, or its plates do not band."""
    counts = {} if counts is None else counts
    by_id = {str(r.get("id")): r[BANDS_KEY] for r in records or ()
             if hasattr(r, "get") and r.get(BANDS_KEY)}
    for m in members:
        rec = by_id.get(str(getattr(m, "id", "")))
        o = getattr(m, "origin", None)
        if rec is None or o is None:
            continue
        fp = _bands(rec, (float(o[0]), float(o[1])),
                    float(getattr(m, "heading_deg", 0.0) or 0.0), reach_m, counts)
        if fp is not None:
            counts["trench_band_members"] = counts.get("trench_band_members", 0) + 1
        return fp
    return None
