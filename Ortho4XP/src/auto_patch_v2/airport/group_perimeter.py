"""A GROUP'S PERIMETER AND ITS DOOR LINE, read on the contact map (spec
``beta12-seating-core-20261207`` §2.1 ``perimeter`` / ``door_line``, §3.1;
owner RULINGS 2026-12-07a (4), 2026-12-07d principle 6).

THE CONTACT MAP is the group's water-line cells (``geom/water_line``,
stacked per group by ``airport/underside_levels``): every static solid
part, no feet gate.  A cell's BOTTOM is its touch ``min(under, edge)``; a
GROUND-MEETING bottom is one within the contact band of the lowest touch
within ``pad_frontage_m`` of it -- nothing of the group stands lower close
by.  An overhang's fascia, a soffit, or a wall hung above a lower wall is
not one (MEASURED LDSP's terminal: within 1 m of the apron its footprint
edge reads fascia bottoms at +7.5 and hung walls at +15.0; its walls on
the apron, under the overhang, at +3.0).  A cell's FACE is ``airside``
within the touching value of the rolled-on airside pavement the taxi
network reaches (``unit_underside._routed_pavement``, the one airside
definition; 1.0 m for walls, roofs and decks, 12-07a (6)), else
``ground``.  (A ``pavement`` face -- a groundside road or lot meeting the
group -- is a planar fact, read by the seat at G2, never here.)

THE STATIONS are the cells of the group's plan with a 4-neighbour outside
it (the outer edge and every hole), each reading the ground-meeting bottom
nearest behind it (the lowest touch within ``pad_frontage_m``).  THE
STRETCHES are the 8-connected runs of stations of one face whose bottoms
fall in one bin of the level tolerance; each is one
:class:`model.group_record.Stretch`.

THE DOOR LINE (§3.1; review ``beta12-r2-review-20261207`` §2): a DOOR
CELL is an airside, ground-meeting cell whose first touch is a WALL BOTTOM
(``underside_levels._Water.wall``: the bottom edge of an upright face, 12-07a
(4) "airside-facing wall bottoms") -- an underside (a fuselage belly, a
soffit, a wing, a slab) is never one.  The door line is the bin of the
level tolerance holding the most door cells (ties: the lower; length on
the 1 m grid); ``y`` the median bottom in it, ``spread_m`` its p5..p95,
``length_m`` and ``stations`` its cells; none with fewer than
:data:`MULTI_MIN` door cells.  Every other bin of at least
:data:`MULTI_MIN` door cells is a SECOND airside contact
(``DoorLine.others``, 12-07e (2)); a floor level is never a door line.
The seat (G2) puts the group's zero at the solved airside level there less
``y`` (12-07a (4): LDSP's apron-side walls at +2.97 seat it).

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import typing as _t

import numpy as np

from ..model.group_record import DoorLine, Stretch

__all__ = ["MULTI_MIN", "airside_near", "read"]

#: the least door cells of a door line, and of a second airside contact
#: (and the least stations a seat's other contact is reported with)
MULTI_MIN = 3


def _stations(c: _t.Any, g: _t.Any) -> np.ndarray:
    """The perimeter cells (indices into ``c``) of the group's plan on its
    grid ``g`` (``underside_levels._Grid``)."""
    m = g.at >= 0
    p = np.pad(m, 1)
    inner = p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return np.sort(g.at[m & ~inner])


def airside_near(airport: _t.Any, touch_m: float) -> _t.Callable[[np.ndarray, np.ndarray],
                                                                   np.ndarray]:
    """``near(e, n) -> bool array``: within ``touch_m`` of the airside
    (module doc); every point off it where the airport has none."""
    import shapely

    from .unit_underside import _routed_pavement
    air = _routed_pavement(airport)
    if air is None:
        return lambda e, n: np.zeros(len(e), dtype=bool)
    gb = air.buffer(float(touch_m))
    shapely.prepare(gb)
    return lambda e, n: np.asarray(shapely.contains_xy(gb, e, n), dtype=bool)


def _bins(y: np.ndarray, tol: float) -> np.ndarray:
    return np.round(np.asarray(y, float) / tol).astype(np.int64)


def _stretches(c: _t.Any, g: _t.Any, st: np.ndarray, face: np.ndarray, tol: float,
               to_ll: _t.Callable) -> tuple[Stretch, ...]:
    """The stretches (module doc) of the stations ``st`` with faces ``face``."""
    from scipy import ndimage
    out: list[Stretch] = []
    if not len(st):
        return ()
    yb = _bins(c.h[st], tol)
    for f in ("airside", "ground"):
        for b in np.unique(yb[face == f]):
            sel = st[(face == f) & (yb == b)]
            m = np.zeros(g.shape, dtype=bool)
            m[g.gi[sel], g.gj[sel]] = True
            lab, k = ndimage.label(m, structure=np.ones((3, 3), bool))
            for q in range(1, k + 1):
                run = g.at[lab == q]
                la, lo = to_ll(c.e[run[:1]], c.n[run[:1]])
                out.append(Stretch(f, int(len(run)), round(float(np.median(c.h[run])), 3),
                                   round(float(len(run) * g.s), 1),
                                   (round(float(la[0]), 7), round(float(lo[0]), 7))))
    return tuple(sorted(out, key=lambda s: (s.face, -s.length_m, s.y_bottom)))


def door_line(c: _t.Any, g: _t.Any, air: np.ndarray, tol: float, to_ll: _t.Callable,
              least: int = 1) -> "tuple[DoorLine | None, np.ndarray]":
    """``(door line, its modal stations)`` over the door cells ``air``
    (indices into ``c``; module doc, THE DOOR LINE); none with fewer than
    ``least`` cells in the modal bin.  The other bins of at least ``least``
    cells are its ``others`` ``(y, cells)``, largest first."""
    if not len(air):
        return None, air
    yb = _bins(c.h[air], tol)
    vals, cnt = np.unique(yb, return_counts=True)
    if cnt.max() < least:
        return None, air[:0]
    top = vals[cnt == cnt.max()]
    best = int(min(top, key=lambda b: float(np.median(c.h[air[yb == b]]))))
    modal = air[yb == best]
    y = float(np.median(c.h[modal]))
    p5, p95 = np.percentile(c.h[modal], [5.0, 95.0])
    la, lo = to_ll(np.array([float(np.mean(c.e[modal]))]), np.array([float(np.mean(c.n[modal]))]))
    others = tuple(sorted(((round(float(np.median(c.h[air[yb == b]])), 3), int(k))
                           for b, k in zip(vals.tolist(), cnt.tolist(), strict=True)
                           if b != best and k >= least), key=lambda r: (-r[1], r[0])))
    return (DoorLine(round(y, 3), round(float(len(modal) * g.s), 1), int(len(modal)),
                     round(float(p95 - p5), 3), (round(float(la[0]), 7), round(float(lo[0]), 7)),
                     others),
            modal)


def _lowest_near(c: _t.Any, g: _t.Any, reach_m: float) -> np.ndarray:
    """Per cell the lowest touch of the group within ``reach_m``."""
    from scipy import ndimage

    from .underside_levels import _disk
    r = max(int(round(reach_m / g.s)), 0)
    t = g.full(c.h, np.inf)
    if r > 0:
        t = ndimage.minimum_filter(t, footprint=_disk(r), mode="constant", cval=np.inf)
    return t[g.gi, g.gj]


def read(c: _t.Any, g: _t.Any, near: _t.Callable, tol: float, to_ll: _t.Callable,
         reach_m: float, band_m: float
         ) -> tuple[tuple[Stretch, ...], "DoorLine | None", np.ndarray, np.ndarray, tuple,
                    np.ndarray]:
    """``(stretches, door line, door cells, airside cells, legacy, meets)`` of one
    group's contact map ``c`` on its grid ``g`` (module doc); ``near`` is
    :func:`airside_near`'s, ``tol`` the level tolerance, ``reach_m``
    (``pad_frontage_m``) and ``band_m`` (the contact band) the
    ground-meeting test.  The airside cells are every cell of the group
    within the touching value of the airside (the witness rule ``airside``
    reads them, §3.4).  ``legacy``: R2's door ``(door line, its cells)``
    over every airside ground-meeting cell, wall bottom or not -- the seat
    reads it until round lb12r2b's step B moves it onto the wall door.
    ``meets``: per cell whether it is ground-meeting."""
    import dataclasses as _dc
    low = _lowest_near(c, g, reach_m)
    meets = c.h <= low + band_m
    st = _stations(c, g)
    is_air = np.asarray(near(c.e, c.n), dtype=bool)
    face = np.where(is_air[st], "airside", "ground")
    door, modal = door_line(c, g, np.nonzero(is_air & meets & c.walls())[0], tol, to_ll,
                            MULTI_MIN)
    legacy = door_line(c, g, np.nonzero(is_air & meets)[0], tol, to_ll)
    behind = _dc.replace(c, h=np.where(np.isfinite(low), low, c.h))
    return (_stretches(behind, g, st, face, tol, to_ll), door, modal,
            np.nonzero(is_air)[0], legacy, meets)
