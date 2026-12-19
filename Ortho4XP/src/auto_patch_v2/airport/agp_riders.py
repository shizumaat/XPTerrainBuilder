"""ROWS STANDING ON AN ``.agp``'S FLOORS MOVE WITH IT (issue #2420; owner
RULINGS 2026-12-08l and 12-08p (C): what touches its group moves with it at
its authored relative height; numbers RULINGS 2026-12-07d).

THE HOST: a pack-local on-ground ``.agp`` row (``agp_ground.candidates``).
X-Plane stands its pieces RIGID on the drawn ground under ONE point, its
``GROUND_PT`` (``agp_pieces``), plus the lift of a lifted copy
(``agp_ground.plan_lifts``): that height is the host's DATUM.

THE RIDER: an ``OBJECT_AGL`` row no other rule of the plan wrote or kept,
drawn more than ``bar_m`` over its own zero (12-08n: authored above the
ground, so something carries it) and standing on a floor of the host --
an up-facing face of one of its pieces (``agp_ground.floors_placed``)
within ``contact_m`` of the row in plan and of its authored height over
the datum (the touching test of 12-07a (6), the wall / roof / deck margin).
X-Plane stands an ``OBJECT_AGL`` row on the ground under ITS OWN point, so
where our ground there is not the host's datum the row parts from the
floor it was drawn on (KDEN Jeppesen Concourse: our ground +6.8 m over
the datum under the people inside, +1.9 m under the garage decks' cars).
Its row is written ``OBJECT_MSL`` = datum + authored height: the host and
what stands on it keep their authored relation.  A row drawn at ground
level (``bar_m`` or less) stands on our ground, as authored (12-08n (3),
12-08c).  Where two hosts' floors qualify, the floor nearest the row's
height carries it.

A library row is read by its row alone (its geometry is not the pack's):
its zero is its contact.  Nothing here names a pack, an object or an
airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

from . import agp_ground as _ag

__all__ = ["Law", "law_of", "WHY", "host_seats"]

#: the ``MslSeat.why`` of a row seated here
WHY = "agp_host"


@_dc.dataclass(frozen=True)
class Law:
    """``bar_m``: a row drawn more than this over its zero is carried
    (``[placement] floor_split_m``, 12-03e's level bar, 12-07d); ``contact_m``:
    the floor it stands on is within this of it, in plan and in height
    (``open_frame_seat.TOUCH_M``, 12-07a (6)'s wall / roof / deck margin)."""

    bar_m: float = 0.5
    contact_m: float = 1.0


def law_of(placement: _t.Any) -> Law:
    """The :class:`Law` off ``[placement]`` (its ``floor_split_m``)."""
    from .open_frame_seat import TOUCH_M
    return Law(float(getattr(placement, "floor_split_m", Law.bar_m)), float(TOUCH_M))


def _datum(m: _t.Any, lifted: _t.Mapping[int, _t.Any], surface: _t.Callable
           ) -> "float | None":
    """Where X-Plane stands host ``m``: the drawn ground under its
    ``GROUND_PT`` plus its copy's lift."""
    from . import agp_pieces as _ap
    s = lifted.get(m.index)
    if s is not None:
        return float(s.ground_z) + float(s.lift_m)
    lon, lat = _ap.ground_point(m.agp, m.lon, m.lat, m.heading_deg)
    z = surface(lat, lon)
    return None if z is None else float(z)


def _candidates(dump: _t.Any, taken: _t.AbstractSet[int], bar_m: float) -> list[int]:
    """The ``OBJECT_AGL`` rows not in ``taken`` drawn more than ``bar_m``
    over their zero."""
    return [i for i, r in enumerate(getattr(dump, "placements", ()) or ())
            if i not in taken and getattr(r, "kind", "") == "OBJECT_AGL"
            and float(getattr(r, "elevation", 0.0) or 0.0) > bar_m]


def _carried(m: _t.Any, rows: _t.Sequence[_t.Any], idx: _t.Sequence[int], memo: dict,
             law: Law) -> dict[int, float]:
    """``row index -> |height - floor|`` of every row of ``idx`` standing on
    a floor of host ``m`` (module doc), the nearest floor's."""
    from ..geom.place_matrix import xplane_m_per_deg
    tris = _ag.floors_placed(m, m.lat, m.lon, memo)
    if not tris.shape[0] or not idx:
        return {}
    ml, mo = xplane_m_per_deg(m.lat)
    pts = np.array([((rows[i].lon - m.lon) * mo, (rows[i].lat - m.lat) * ml,
                     float(rows[i].elevation)) for i in idx], dtype=float)
    lo = tris[:, :, :2].min(axis=(0, 1)) - law.contact_m
    hi = tris[:, :, :2].max(axis=(0, 1)) + law.contact_m
    inside = np.flatnonzero(np.all((pts[:, :2] >= lo) & (pts[:, :2] <= hi), axis=1))
    if not len(inside):
        return {}
    at, yf = _ag.floors_under(pts[inside], tris, law.contact_m)
    dz = np.abs(yf - pts[inside][at, 2])
    out: dict[int, float] = {}
    for k, d in zip(inside[at].tolist(), dz.tolist(), strict=True):
        if d <= law.contact_m and d < out.get(idx[k], np.inf):
            out[idx[k]] = d
    return out


def host_seats(dump: _t.Any, pack_root: str, surface: _t.Callable,
               lifted: _t.Sequence[_t.Any], taken: _t.AbstractSet[int],
               law: "Law | None") -> tuple[tuple, dict[str, _t.Any]]:
    """``(MslSeat per rider, counts)`` (module doc).  ``lifted`` the plan's
    ``AgpSeat``s (``agp_ground.plan_lifts``), ``taken`` every row another
    rule wrote or kept; ``law`` ``None`` disarms."""
    from ..model.placement import MslSeat
    if law is None:
        return (), {}
    rows = list(getattr(dump, "placements", ()) or ())
    idx = _candidates(dump, taken, law.bar_m)
    hosts = _ag.candidates(dump, pack_root) if idx else []
    if not hosts:
        return (), {}
    lift = {s.index: s for s in lifted}
    best: dict[int, tuple[float, int, float]] = {}
    memo: dict = {}
    for m in hosts:
        z = _datum(m, lift, surface)
        if z is None:
            continue
        for i, d in _carried(m, rows, idx, memo, law).items():
            if i not in best or d < best[i][0]:
                best[i] = (d, m.index, z)
    from .agp_floors import flush
    flush()                                     # the floor cache (agp_floors D1)
    seats = tuple(MslSeat(i, str(rows[i].def_path), float(rows[i].lon), float(rows[i].lat),
                          float(rows[i].heading_deg), round(z + float(rows[i].elevation), 3),
                          WHY)
                  for i, (_d, _h, z) in sorted(best.items()))
    off = [d for d, _h, _z in best.values()]
    return seats, {"agp_host_riders": len(seats),
                   "agp_host_rider_hosts": len({h for _d, h, _z in best.values()}),
                   "agp_host_rider_floor_off_max_m": round(max(off, default=0.0), 3)}
