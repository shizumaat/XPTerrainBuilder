"""THE PARTS OF A SHAPELY RESULT: what an overlay op returned, as a list.

A difference / intersection / union hands back a Polygon, a LineString, a
Multi*, a GeometryCollection or nothing; every caller wants "the lines" or
"the polygons" of it.  ONE implementation per reading (lane ``v2trim``,
owner RULINGS 2026-10-04c (2)).  The two polygon readings are NOT the
same filter and are named for what they keep.  ``geom`` imports nothing
of v2.
"""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon

__all__ = ["areal_part", "densified_parts", "hole_free_parts", "line_parts",
           "parts_met", "polygon_parts_with_area", "nonempty_polygon_parts"]


def line_parts(geom) -> list[LineString]:
    """The LineStrings of ``geom`` — itself, or its members of positive
    length (``None`` / empty -> ``[]``)."""
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    return [g for g in getattr(geom, "geoms", ()) if g.geom_type == "LineString"
            and g.length > 0]


def parts_met(area) -> _t.Callable:
    """``g`` -> the parts of ``area`` whose envelope meets ``g``'s, as one geometry: an
    overlay of ``g`` with them is the overlay with ``area``, which reads and indexes
    every part each time (MEASURED LOWS: 11,728 outlines in a rim of 11,186 parts and
    2.9 M corners, an hour)."""
    parts = shapely.get_parts(area)
    tree = shapely.STRtree(parts)

    def met(g):
        k = np.sort(tree.query(g))
        return parts[k[0]] if len(k) == 1 else shapely.multipolygons(parts[k])
    return met


def polygon_parts_with_area(geom, min_area_m2: float = 1e-6) -> list[Polygon]:
    """The Polygons of ``geom`` that carry AREA (over ``min_area_m2``,
    1e-6 m2 by default): slivers an overlay leaves behind are dropped
    (``None`` / empty -> ``[]``)."""
    if geom is None or geom.is_empty:
        return []
    return [g for g in shapely.get_parts(geom)
            if g.geom_type == "Polygon" and g.area > min_area_m2]


def densified_parts(poly, step_m: float, min_area_m2: float = 1e-6) -> list[Polygon]:
    """``poly`` with a vertex at least every ``step_m``, as its Polygons over
    ``min_area_m2``.  GEOS's densifier REPAIRS a result its rounding made
    invalid (``buffer(0)``), so ``shapely.segmentize`` of a valid Polygon can
    hand back a MultiPolygon: a near-collinear spike splits off as
    zero-area slivers.  MEASURED #2084: an 88 m2 pit-floor face came
    back as 88 m2 + two 1e-13 m2 parts and ``build_structures`` read its
    ``exterior``.  Every densified face a cell is made of goes through
    here."""
    return polygon_parts_with_area(shapely.segmentize(poly, step_m), min_area_m2)


def hole_free_parts(geom, min_area_m2: float = 1e-6) -> list[Polygon]:
    """The Polygons of ``geom`` over ``min_area_m2``, each with no hole: one
    with a hole is cut in two across it, until none is left (a shape a ring
    of points carries has none)."""
    out, todo = [], polygon_parts_with_area(geom, min_area_m2)
    while todo:
        q = todo.pop()
        if not q.interiors:
            out.append(q)
            continue
        x = q.interiors[0].centroid.x
        x0, y0, x1, y1 = q.bounds
        todo += [g for box in (shapely.box(x0 - 1.0, y0 - 1.0, x, y1 + 1.0),
                               shapely.box(x, y0 - 1.0, x1 + 1.0, y1 + 1.0))
                 for g in polygon_parts_with_area(q.intersection(box), min_area_m2)]
    return out


def nonempty_polygon_parts(g) -> list[Polygon]:
    """The Polygons of ``g`` — itself, or its non-empty Polygon members,
    whatever their area (``None`` / empty -> ``[]``)."""
    if g is None or g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [q for q in getattr(g, "geoms", []) if isinstance(q, Polygon) and not q.is_empty]


def areal_part(geom):
    """The AREA of an overlay result, as ONE geometry: a Polygon or
    MultiPolygon as is, a collection as its Polygons (an empty Polygon for
    none).  GEOS's overlay is non-strict: a difference or intersection of
    two areas also hands back the edges and points where a sliver collapsed
    or two shapes only touch, in a GeometryCollection the NEXT overlay
    refuses (``Overlay input is mixed-dimension``, ``Unable to determine
    overlay result geometry dimension``).  MEASURED #1136 HEAZ: runway
    18/36's zone 2 carried two collapsed lines (15.3 m, 0.8 m) into the
    #951 road cut; #1147 KCLT: a road ribbon carried two into the next
    way's held-apart cut.  The polygons of one overlay result are disjoint,
    so they are kept as they lie — never re-unioned."""
    if geom is None or geom.is_empty:
        return Polygon()
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    polys = [q for g in shapely.get_parts(geom) for q in shapely.get_parts(g)
             if q.geom_type == "Polygon" and not q.is_empty]
    if not polys:
        return Polygon()
    return polys[0] if len(polys) == 1 else shapely.multipolygons(polys)
