"""THE WALL-ENCLOSED APRON (owner RULINGS 2026-12-09n, choice B: "Move
apron and let me review in sim at LDSP"): the airside pavement a pack's
own walls enclose, which rises to the group's door level (the walkway
floor) between the stages (``constraints/walled_apron_rise``).

A group's RETAINING PART is a member part that stands from more than one
storey (``storey_m``) under the group's door line up to the door level --
its top within ``floor_split_m`` below the door and at most one storey
over it (a wall carrying a walkway, never a building rising over the
door, never ground lying under it) -- at least ``level_min_m2`` in plan
and touching the airside (``unit_underside._routed_pavement``) within
:data:`TOUCH_M`.  Its POCKET is the convex hull of the part and the
door-level parts of its group touching it, on the airside, outside every
STANDING part of the group: a part whose top lies more than a storey under
the door is the ground at the wall's foot, and parts nothing (LDSP's sheet
runs on under the wall into the pocket).  A pocket under ``level_min_m2`` is
none, and none is held by a part no door-level part touches (there is no
door to rise to) or by one that is more ground than the pocket (a floor whose
hull reaches out over open apron, no wall).  MEASURED CYYZ Terminal 1
(2026-12-23): a 419 m2 strip with no door on it, and its lower floors of
429,030 and 483,951 m2, "enclosed" the open apron at 43.682999,-79.61535,
which rose 0.5 m.

Data only: no levels are read here (the rise reads stage 1's).  Measured
on the registered captures (lane lldspB census): LDSP g61 12,249 m2 (9,042
inside the owner's outline of 11,588 m2 of airside); BIKF, KEGE, OMDB, LGAV,
HECA, EGLL, PHLI, KIAH, KPHX, KDEN, KMCO, KMSO hold none.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..law import Law
from ..law.tables import storey_m

__all__ = ["TOUCH_M", "rising_aprons"]

#: a part touches the airside / another part within this plan distance
#: (the contact band group records read, ``group_record`` TOUCH)
TOUCH_M = 1.0


@_dc.dataclass(frozen=True)
class _WalledApron:
    """One group's wall-enclosed apron: ``gid``, the door line's ``y``
    (the level the apron rises to, over the seat's zero), the pocket
    (frame xy polygon), the WALLED boundary (its standing parts grown by
    :data:`TOUCH_M`: a vertex beyond it is across a wall) and the
    retaining parts' ids."""

    gid: int
    door_y: float
    pocket: _t.Any
    walls: _t.Any
    pids: tuple[int, ...]


def _walled_aprons(airport: _t.Any, law: Law) -> tuple[_WalledApron, ...]:
    """Every group's wall-enclosed apron (module doc), by gid."""
    from .unit_underside import _routed_pavement
    recs = [r for r in getattr(airport, "group_records", ()) or ()
            if not r.excepted and r.door_line is not None]
    if not recs or getattr(airport, "frame", None) is None:
        return ()
    air = _routed_pavement(airport)
    if air is None:
        return ()
    parts = _group_parts(airport, recs)
    out = []
    for r in recs:
        y = float(r.door_line.y)
        out.extend(_WalledApron(r.gid, y, pk, walls, (pid,))
                   for pk, walls, pid in _pockets(parts.get(r.gid, ()), y, air, law))
    return tuple(out)


#: the DEM read over a pocket, one sample per this many metres
_DEM_STEP_M = 5.0


def rising_aprons(airport: _t.Any, law: Law) -> tuple[_WalledApron, ...]:
    """Every walled apron (:func:`_walled_aprons`) the pre-solve gate
    (:func:`_rises`) admits: the ONE list the cut (``planar/walled_cut``)
    and the rise (``constraints/walled_apron_rise``, handed it by the
    pipeline) read."""
    recs = {r.gid: r for r in getattr(airport, "group_records", ()) or ()}
    return tuple(wa for wa in _walled_aprons(airport, law)
                 if _rises(wa, recs.get(wa.gid), getattr(airport, "dem", None), law))


def _rises(wa: _WalledApron, rec: _t.Any, dem: _t.Any, law: Law) -> bool:
    """THE PRE-SOLVE GATE, read by the cut and the rise alike: the group
    record's estimated door level (``z0_est`` + the door ``y``) over the
    DEM median across the pocket by more than ``floor_split_m``.  Measured
    on the registered captures: LDSP 2.48 m; KMCI 0.29 (its pocket meets
    the door; nothing is cut or raised)."""
    import numpy as np
    import shapely
    if rec is None or rec.z0_est is None or dem is None:
        return False
    x0, y0, x1, y1 = wa.pocket.bounds
    xs, ys = np.meshgrid(np.arange(x0, x1, _DEM_STEP_M), np.arange(y0, y1, _DEM_STEP_M))
    xs, ys = xs.ravel(), ys.ravel()
    k = shapely.contains_xy(wa.pocket, xs, ys)
    if not k.any():
        return False
    z = np.array([dem.z(float(x), float(y))
                  for x, y in zip(xs[k], ys[k], strict=True)], dtype=float)
    if not np.isfinite(z).any():
        return False
    split = float(law.tables.structures.placement.floor_split_m)
    return float(rec.z0_est) + wa.door_y - float(np.nanmedian(z)) > split


def _part_poly(part, to_xy):
    polys = []
    for rg in getattr(part, "rings", None) or ():
        if len(rg) < 3:
            continue
        g = Polygon([to_xy(lon, lat) for lat, lon in rg])
        g = g if g.is_valid else g.buffer(0.0)
        if not g.is_empty:
            polys.append(g)
    return unary_union(polys) if polys else None


def _group_parts(airport: _t.Any, recs: list) -> dict[int, list]:
    """``gid -> [(part, plan polygon)]`` over the partition's members."""
    gid_of = {p: r.gid for r in recs for p in r.pids}
    to_xy = airport.frame.transformers()[0]
    out: dict[int, list] = {}
    for u in getattr(getattr(airport, "partition", None), "units", ()) or ():
        for m in u.members:
            for p in m.parts:
                g = gid_of.get(p.pid)
                if g is None:
                    continue
                poly = _part_poly(p, to_xy)
                if poly is not None and not poly.is_empty:
                    out.setdefault(g, []).append((p, poly))
    return out


def _retains(p: _t.Any, poly: _t.Any, y: float, air: _t.Any, law: Law) -> bool:
    """The RETAINING PART test (module doc)."""
    split = float(law.tables.structures.placement.floor_split_m)
    storey = storey_m(law)
    top = float(p.base_y) + float(p.height_m)
    return (float(p.area_m2) >= _min_m2(law) and y - float(p.base_y) > storey
            and y - split <= top <= y + storey and poly.distance(air) <= TOUCH_M)


def _min_m2(law: Law) -> float:
    return float(law.tables.structures.building_pad.level_min_m2)


def _pockets(parts: _t.Sequence, y: float, air: _t.Any, law: Law) -> list:
    """``[(pocket, walls, retaining pid)]`` of one group (module doc): one
    pocket per retaining part."""
    split = float(law.tables.structures.placement.floor_split_m)
    held = [(p, g) for p, g in parts if _retains(p, g, y, air, law)]
    if not held:
        return []
    foot = y - storey_m(law)
    stand = unary_union([g for p, g in parts if float(p.base_y) + float(p.height_m) >= foot])
    walls = stand.buffer(TOUCH_M)
    got = []
    for p, g in held:
        door = [h for q, h in parts if q is not p and float(q.base_y) >= y - split
                and g.distance(h) <= TOUCH_M]
        if not door:
            continue
        a = unary_union([g, *door]).convex_hull.intersection(air).difference(stand)
        if a.area >= _min_m2(law) and g.area < a.area:
            got.append((a, walls, int(p.pid)))
    return got
