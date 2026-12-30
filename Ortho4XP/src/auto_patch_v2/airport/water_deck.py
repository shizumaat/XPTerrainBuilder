"""A PACK'S HARD PLATE OVER THE WATER IS A DECK, NEVER GROUND (#2156, #2363).

Owner (2026-11-18T03:30Z): "it has a substantial portion of one runway, and
two taxiways that are on bridge decks in the water ... we would need to have
no terrain there, only water under those bridges, which are then seated flush
with the main island and the small island the runway is on."

THE READ, at the load stage, once the terrain models are known (their seat is
MSL and stated before the solve: ``bridged_ground``, ``terrain_model``):

* THE PLATE -- the up-facing ``ATTR_hard`` / ``ATTR_hard_deck`` triangles of
  one placement of a terrain model's frame, near level, at least
  :data:`MIN_AREA_M2` in one plan piece;
* OVER THE WATER -- at least :data:`MIN_WATER_SHARE` of it has no land under
  it: the DEM at or under the sea, the water witness, or a mapped pier
  (``man_made=pier`` area).  The COASTLINE is no witness: it draws a pier
  as land;
* LANDFALLS -- at least two stretches of its edge where the airport's
  pavement runs on onto land.  A plate no pavement drives off is no deck of
  the airport's, and is refused by name.

THE RUNWAY END ON THE DECK: its threshold elevation is a WITNESS, never a pin
(the pier's plate and the published threshold cannot both hold; the owner
asked for the weld).  The runway's pin moves to where it leaves the deck, at
the plate's top there (``RunwayEnd.pin_source`` :data:`PIN_SOURCE`, the value
read kept as ``cifp_elev_m``), so every reader of the pin -- the rows, the
chord, the route reach, the report -- reads the one value.

Nothing here names a pack or an airport.  Build-time impact: none without a
terrain model; one plan union and a few thousand DEM samples with one.
"""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union


__all__ = ["PIN_SOURCE", "MIN_WATER_SHARE",            "land_reader", "water_share"]

#: ``RunwayEnd.pin_source`` of an end whose pin stands at its deck's edge
PIN_SOURCE = "water_deck"
#: the least share of it with no land under it
MIN_WATER_SHARE = 2.0 / 3.0
#: the DEM at or under this is the sea's own level, not land (m)
_SEA_M = 0.1
#: the plan's sample lattice (m)
_STEP_M = 10.0


def _piers(airport: _t.Any):
    """The mapped piers' areas, one geometry (or ``None``)."""
    out = []
    for w in getattr(airport, "osm_ways", ()) or ():
        if (w.tags or {}).get("man_made") != "pier":
            continue
        pts = [tuple(p[:2]) for p in w.points]
        if len(pts) >= 4 and Point(pts[0]).distance(Point(pts[-1])) < 0.5:
            out.append(Polygon(pts).buffer(0.0))
    return shapely.prepared.prep(unary_union(out)) if out else None


def land_reader(airport: _t.Any):
    """``land(xs, ys)``: per point, whether credible LAND stands there
    (module doc, OVER THE WATER)."""
    from .terrain_shaped import dem_many_of
    dem = dem_many_of(airport.dem)
    water = getattr(airport.dem, "is_water_many", None)
    piers = _piers(airport)

    def land(xs, ys) -> np.ndarray:
        xs, ys = np.asarray(xs, float), np.asarray(ys, float)
        out = np.asarray(dem(xs, ys), dtype=float) > _SEA_M      # nan is no land
        if water is not None:
            out &= ~np.asarray(water(xs, ys), dtype=bool)
        if piers is not None:
            for i in np.flatnonzero(out):
                out[i] = not piers.contains(Point(xs[i], ys[i]))
        return out
    return land


def water_share(piece: Polygon, land) -> float:
    """The share of ``piece`` with no land under it (its lattice samples;
    its representative point where none falls in it)."""
    x0, y0, x1, y1 = piece.bounds
    gx, gy = np.meshgrid(np.arange(x0 + 0.5 * _STEP_M, x1, _STEP_M),
                         np.arange(y0 + 0.5 * _STEP_M, y1, _STEP_M))
    gx, gy = gx.ravel(), gy.ravel()
    k = shapely.contains_xy(piece, gx, gy)
    if not k.any():
        p = piece.representative_point()
        gx, gy, k = np.array([p.x]), np.array([p.y]), np.array([True])
    return float(np.mean(~land(gx[k], gy[k])))
