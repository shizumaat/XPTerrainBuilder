"""A MAPPED ROAD DIVIDES A PAGE (owner RULINGS 2026-09-12c: "Something can
only be groundside if it has no connection to airside other than a service
road"; 2026-10-06a/06d: the lot a road alone reaches meets the road at its
level and ramps within the cap down to the apron; lane lhecayard).

A pack pavement PAGE is one author polygon, and the WEAK apron witness its
SOURCE carries (``open_default.apron_witness`` A3: a startup, a taxi
centreline, OSM ``aeroway=apron`` cover, a library path's word) is read for
every face of it.  Where a MAPPED ROAD (a 1206 ground route or an OSM
``highway=*`` way: ``Evidence.truck_chains`` + ``road_chains``) runs across
the page and divides it, that evidence lies on one side of the road; the
part beyond carries none of its own -- no stand, no taxi centreline, no
mapped apron -- and its one connection to the airside is the road.

MEASURED HECA (original Tai pack, lane lhecaair2): apt.dat ``pav63``
(21,918 m2) is the 25 m strip along the Cargo Terminal Apron (OSM apron
over 82 % of it) AND, across the perimeter service road (OSM -4048), the
12,131 m2 landside equipment yard.  §43 cut the yard off at the neck's
mouth; the yard face (OSM apron 0 %, no taxi route, no stand) inherited
the page's "aeroway=apron covers 36 % of the source" and the apron gate
made it taxiway at the strictest letter (Q3): dragged to taxiway level, a
0.60-0.67 m cliff beside the ground at 30.115153, 31.410312.

THE READING (:func:`divide_at_roads`), once, on the faces the slice scored
``apron``, before the touch-chain and the apron gate read them:

* only a face whose witness comes from its SOURCE alone is read, and only
  on a page whose evidence a road can divide: a page its AUTHOR names (an apron or taxiway name in
  the apt.dat, not a library path) or that fronts a helipad is evidence
  for all of it;
* the page is cut along the mapped roads that cross it; a part carrying a
  rung of its own (the one reader, ``apron_witness``, read on the part
  with no source) is EVIDENCE, the rest is BEYOND the road.  A page no
  road divides, or with no evidence part, is left alone;
* a face WHOLLY inside the beyond region is marked
  ``open_default.ROAD_BEYOND_KEY`` (``apron_witness`` then reads it
  without its source).  The face is never cut here: the cut that made it
  a face is the slice's (a free road, a page edge) or §43's (a neck's
  mouth -- HECA's yard).  Cutting a face that straddles the road was
  measured and refused: at LGAV it cut 7 apron faces into 9 beyond
  pieces, the gate's apron body took 7 straight back and 2 moved (lane
  lhecayard).

What the beyond part becomes is the existing ladder's: the gate's
groundside verdict (§110), then §27 -- a long edge with an apron still
makes it apron (12c), a taxi-family contact no taxi route reaches leaves
it groundside (#2415).  No new number.
"""
from __future__ import annotations

import typing as _t

import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import split, unary_union
from shapely.strtree import STRtree

from .evidence import apron_named, is_library_path, polygon_parts
from .fence_division import _extended
from .open_default import ROAD_BEYOND_KEY
from .rules import Rules

__all__ = ["divide_at_roads"]

#: ``(face, src, evid) -> (rung, why)``: ``open_default.apron_witness``
#: with the airport's startups and mapped apron bound
Witness = _t.Callable[[Polygon, _t.Any, dict], tuple[str | None, str | None]]


def _divisible(src, rules: Rules) -> bool:
    """The page's evidence can lie on one side of a road: no author's name
    covers the whole page, no helipad fronts it."""
    if src is None or src.taxi_name or src.helipads:
        return False
    d = src.description
    return is_library_path(d) or not apron_named(d, rules)


def _beyond(page: Polygon, roads: STRtree | None, lines: list[LineString],
            witness: Witness, taxi_on: _t.Callable[[Polygon], bool],
            rules: Rules) -> Polygon | None:
    """The part of ``page`` its mapped roads divide from every part that
    carries apron evidence of its own; ``None`` when no road divides it so."""
    if roads is None:
        return None
    hits = roads.query(page, predicate="intersects")
    if len(hits) == 0:
        return None
    try:
        parts = [p for p in polygon_parts(split(page, unary_union(
            [lines[int(j)] for j in hits]))) if p.area >= rules.cells.min_area_m2]
    except (ValueError, shapely.errors.ShapelyError):
        return None
    bare = [p for p in parts if witness(p, None, {"n_taxi": float(taxi_on(p))})[0] is None]
    if not bare or len(bare) == len(parts):
        return None
    return unary_union(bare)


def divide_at_roads(scored: list[tuple], pages: _t.Mapping[str, Polygon],
                    src_of: _t.Mapping[str, _t.Any], road_lines: _t.Sequence[LineString],
                    witness: Witness, taxi_on: _t.Callable[[Polygon], bool],
                    rules: Rules) -> dict[str, int]:
    """The module doc's reading over ``scored`` (``roles.classify``'s
    ``(face, role, ref, letter, evid, net)`` rows), IN PLACE: a face beyond
    the road is marked, never cut.  Returns the stats."""
    stats = {"road_beyond_faces": 0}
    reach = float(rules.cells.on_tol_m)
    lines = [_extended(ln, reach) for ln in road_lines if ln.length > 0.0]
    roads = STRtree(lines) if lines else None
    floor = float(rules.cells.min_area_m2)
    beyond_of: dict[str, Polygon | None] = {}
    for i in range(len(scored)):
        face, role, ref, letter, evid, net = scored[i]
        if role != "apron" or evid.get(ROAD_BEYOND_KEY):
            continue
        src, page = src_of.get(ref), pages.get(ref)
        if page is None or not _divisible(src, rules) or witness(face, src, evid)[0] is None:
            continue
        if ref not in beyond_of:
            beyond_of[ref] = _beyond(page, roads, lines, witness, taxi_on, rules)
        region = beyond_of[ref]
        if region is None:
            continue
        # only a face WHOLLY beyond, with no rung of its own: the cut that
        # made it a face is the slice's or §43's (a straddling face cut at
        # the road read LGAV's aprons: 7 cut, 2 pieces moved -- lhecayard)
        rest = face.difference(region)
        if rest.area >= floor or witness(face, None, evid)[0] is not None:
            continue
        scored[i] = (face, role, ref, letter, dict(evid, **{ROAD_BEYOND_KEY: ref}), net)
        stats["road_beyond_faces"] += 1
    return stats
