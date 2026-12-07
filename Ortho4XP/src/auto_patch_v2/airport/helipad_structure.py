"""A HELIPAD ON A STRUCTURE MINTS NO PAD (#2400; owner 2026-12-07T16:25Z:
heliports "are often on some sort of structure, e.g. on top of a building,
or a constructed pad on sloping ground, so we need to identify if there's
evidence for this in the pack, and not create plateaus or flattened ground
if there's an object").

``airport/load`` mints every apt.dat row-102 helipad as a flat pad
(``model/helipad``, graded by ``constraints/helipad``).  This pass runs on
the pack reading (``pipeline/build.pack_stage``) and takes OUT every pad the
pack carries on a structure, leaving the ground under it natural:

* a pack placement whose solid geometry stands ABOVE the ground-contact band
  (``obj8.above_grade_footprint``, ``[basin] contact_band_m`` -- the cover
  reading the sunken-road and door-well laws already use) covers the pad's
  centre: a roof the pad sits on, or a deck standing above sloping ground;
* or a pack building footprint (a ``.fac`` / ``.agp`` building) holds the
  pad's centre.

A ground pad -- no object, or one that lies inside the contact band (a pad
marking, a slab at grade) -- keeps its flat pad.  The test is the pad's
CENTRE against the geometry the readers return: no area share, no height
threshold of its own.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import Polygon

from ..model.helipad import is_helipad_ref
from . import obj8 as _obj8

__all__ = ["split", "log_line"]

#: pack building sources that are structures by nature (``airport/load``)
_BUILDING_SOURCES = ("dsf:fac", "dsf:agp")


def _on_structure_of(pad_ring, objects, cache, dem_z: _t.Callable[[float, float], float],
                 band_m: float, buildings=()) -> str:
    """What carries the pad whose frame ring is ``pad_ring``: the id of the
    building or placement standing over its centre, ``""`` for the ground."""
    ring = Polygon(pad_ring)
    centre = ring.centroid
    for b in buildings:
        if (str(getattr(b, "source", "")).startswith(_BUILDING_SOURCES)
                and len(b.outer) >= 3 and Polygon(b.outer).covers(centre)):
            return str(b.id)
    for o in objects:
        box = getattr(o, "plan_bbox", None)
        if box is None or not box.intersects(ring):
            continue
        cover = _obj8.above_grade_footprint(o, cache, dem_z, band_m, within=ring)
        if cover is not None and cover.buffer(0).covers(centre):
            return str(o.id)
    return ""


def split(airport, objects, cache, law) -> tuple[_t.Any, list[tuple[str, str]]]:
    """``airport`` without its pads on a structure, and ``[(pad, carrier)]``
    for each pad taken out."""
    band = float(law.tables.structures.basin.contact_band_m)
    keep, out = [], []
    for p in airport.pavements:
        if is_helipad_ref(p.id) and len(p.outer) >= 3:
            carrier = _on_structure_of(p.outer, objects, cache, airport.dem.z, band,
                                   airport.buildings)
            if carrier:
                out.append((p.id, carrier))
                continue
        keep.append(p)
    if not out:
        return airport, []
    return _dc.replace(airport, pavements=tuple(keep)), out


def log_line(icao: str, taken: _t.Sequence[tuple[str, str]]) -> str:
    """The build log's one line."""
    if not taken:
        return f"[helipad] {icao}: no pad on a structure"
    return (f"[helipad] {icao}: {len(taken)} pad(s) on a structure, ground left "
            "natural: " + ", ".join(f"{p} on {c}" for p, c in taken))
