"""WHAT A STACK DECK CARRIES, AND WHERE (#1971; spec
``interchange-levels-20261113.md`` §3.4-§3.6).

One hard-deck PIECE of a stack member, read on its own plate and on the
map's routes — never a name:

* the AXIS: the piece's minimum rotated rectangle; its two short sides are
  the END edges, its long sides the SIDE edges (a piece squarer than
  ``2 x [bridge] abutment_sample_step_m`` has no axis and is not read);
* CARRIED: a mapped highway route crossing the ring through BOTH end edges
  (or through one, ending within ``abutment_sample_step_m`` of the other);
* ACROSS: a route through both side edges (``airport/deck_stack`` rules it
  under or over by the levels); one end and one side is a note only;
* the END LINES: stations every ``abutment_sample_step_m`` along each end
  edge; ``top`` is the PLATE's own height there (:func:`_plate_top`: the
  plate triangle under each station, ``geom/lowest_face``), never the
  maximum within a reach — an arched plate stands at its ends' height on
  its end lines, not its crown's.

THE WAY REWRITE (§3.5, :func:`bridge_stretches`): the stretch of every
carried way between the piece's end edges becomes a mapped bridge
(``bridge=yes`` plus :data:`DECK_TAG`), same id and kind; the rest keeps its
tags; ``layer`` is never invented.  Every reader of
``deck_signature.is_bridge_way`` then reads it as the deck's, unedited.
"""
from __future__ import annotations

import math
import typing as _t

import numpy as np
from shapely.geometry import Point, Polygon

from ..geom.lowest_face import floor_z_at
from ..model.frame import rotated_rectangle

__all__ = ["route_chains", "END_TAG"]

XY = tuple[float, float]

#: a stretch the plate ring of a GRADED end made a bridge (#2065 A3 rule 7,
#: ``graded_end``): the road rides the plate, so no DEM deck stands under
#: it and ``bridge_ground`` (#1935) reads no run there
END_TAG = "o4_graded_end"


def _plate_top(plate: np.ndarray, stations: _t.Sequence[XY], inward: XY = (0.0, 0.0),
               edge_m: float = 0.5) -> float:
    """The plate's own height on an end line: the mean over ``stations``
    (moved ``inward`` a hair onto the plate) of the plate triangle under
    each (``plate``: ``(n, 3, 3)`` frame x, y, authored y); ``nan`` where
    no triangle stands under any.  ``edge_m``: how far off a face a station
    still reads it on its plane (``floor_z_at``; 0 for a plate with edge-on
    faces, whose plane extrapolates without bound)."""
    xs = [x + inward[0] for x, _y in stations]
    ys = [y + inward[1] for _x, y in stations]
    zs = floor_z_at(plate, xs, ys, edge_m=edge_m)
    zs = zs[np.isfinite(zs)]
    return float(zs.mean()) if zs.size else math.nan


def _edges(piece: Polygon) -> "tuple | None":
    """``(end a, end b, side, side, long, short)`` of the minimum rotated
    rectangle (end edges = the short sides)."""
    rect = rotated_rectangle(piece)
    if rect.geom_type != "Polygon":
        return None
    c = list(rect.exterior.coords)[:4]
    e = [(c[k], c[(k + 1) % 4]) for k in range(4)]
    la, lb = math.dist(*e[0]), math.dist(*e[1])
    if la <= lb:
        return e[0], e[2], e[1], e[3], lb, la
    return e[1], e[3], e[0], e[2], la, lb


def _node(p) -> XY:
    """A way node's join key (millimetres)."""
    return (round(float(p[0]), 3), round(float(p[1]), 3))


def route_chains(ways: _t.Sequence, reach: Polygon) -> list[tuple[int, ...]]:
    """THE CHAIN JOIN (#2035; ``planar/overpass_deck._own_route`` and
    ``airport/bridge_witness`` read it): ``ways`` (each with ``points`` and
    ``tags``) joined END TO END into chains, as index tuples into ``ways``.
    Two ways join at an end node inside ``reach`` — at a mapped bridge's
    end node (every way ending there stands at the bridge's level), or
    where exactly two ways meet and both end (the way merely split there);
    a junction of roads at grade ends a chain."""
    from .deck_signature import is_bridge_way
    at: dict[XY, set[int]] = {}
    for k, w in enumerate(ways):
        for p in w.points:
            at.setdefault(_node(p), set()).add(k)
    root = list(range(len(ways)))

    def find(k: int) -> int:
        while root[k] != k:
            root[k] = root[root[k]]
            k = root[k]
        return k
    for k, w in enumerate(ways):
        for p in (w.points[0], w.points[-1]):
            ks = at[_node(p)]
            if not reach.contains(Point(p)) or len(ks) < 2:
                continue
            ends = [j for j in ks if _node(ways[j].points[0]) == _node(p)
                    or _node(ways[j].points[-1]) == _node(p)]
            if len(ks) == 2 and len(ends) == 2 or any(is_bridge_way(ways[j].tags or {})
                                                      for j in ends):
                for j in ends:
                    root[find(j)] = find(k)
    chains: dict[int, list[int]] = {}
    for k in range(len(ways)):
        chains.setdefault(find(k), []).append(k)
    return [tuple(ks) for ks in chains.values()]
