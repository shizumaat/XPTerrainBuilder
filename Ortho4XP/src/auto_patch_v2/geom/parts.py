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

__all__ = ["GrowingArea", "areal_part", "as_one", "densified_parts", "hole_free_parts",
           "line_parts", "parts_met", "polygon_parts_with_area", "nonempty_polygon_parts"]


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


def _is_polygon(parts: np.ndarray) -> np.ndarray:
    return shapely.get_type_id(parts) == shapely.GeometryType.POLYGON


def _turned(parts: np.ndarray, by: np.ndarray) -> np.ndarray:
    """``parts`` with each ring begun ``by`` (per part) points further on."""
    rings, of = shapely.get_rings(parts, return_index=True)
    xy, r = shapely.get_coordinates(rings, return_index=True)
    n = np.bincount(r)
    at = (np.cumsum(n) - n)[r]
    xy = xy[at + (np.arange(len(r)) - at + by[of][r]) % (n[r] - 1)]
    return shapely.polygons(shapely.linearrings(xy, indices=r), indices=of)


def _tied(part) -> bool:
    """Does a hole of ``part`` touch another of its rings?"""
    n = shapely.get_num_interior_rings(part)
    if not n:
        return False
    xy = shapely.get_coordinates(part)
    return len(np.unique(xy[:, 0] + 1j * xy[:, 1])) < len(xy) - n - 1


#: an overlay by the place each part takes (:func:`_in_slots`): done in full
#: precision, snapped at GEOS's first tolerance, snapped so shape by shape first and
#: then once more, or anything else
_CLEAN, _SNAPPED, _TWICE, _OTHER = range(4)
#: the size of a marker (:func:`_in_slots`); it tells nothing but the place
_MARK_M = 0.01


def _in_slots(parts: np.ndarray, area, far: float) -> tuple[np.ndarray, np.ndarray, int]:
    """The polygons of ``parts`` united with ``area`` (``None``: with nothing, one
    pass through the overlay) as in an area reaching ``far`` from the origin; for
    each the part it takes the place of (``len(parts)``: after them all); and how
    GEOS did it.

    A marker of no meaning stands before and behind each part, clear of all of
    them: the overlay keeps its input's order, so they mark the places.  GEOS tells
    nobody that full precision failed and it snapped, at ``far * 1e-12`` first and
    ten times that next: two corners of a marker lie nearer than the one, two more
    nearer than the other, and what became of them says which."""
    if not len(parts):
        got, _at, how = _in_slots(shapely.get_parts(area), None, far)
        return got, np.zeros(len(got), int), how
    b = shapely.bounds(parts if area is None else np.append(parts, area))
    n, w, tol = len(parts), _MARK_M, far * 1e-12
    room = np.append(far + np.nanmin(b[:, :2], axis=0), far - np.nanmax(b[:, 2:], axis=0))
    side = int(room.argmax())
    if room[side] < 10.0 * w or 3.0 * w * (n + 3) > 2.0 * far:
        return parts, np.arange(n), _OTHER
    at = np.empty((n + 2, 2))
    at[:, side % 2] = far - 4.0 * w if side > 1 else 3.0 * w - far
    at[:, 1 - side % 2] = 3.0 * w * np.arange(n + 2) - far
    corners = np.array([(0.0, 0.0), (0.0, w), (3.0 * tol, w), (w, 0.2 * tol), (w, 0.0)])
    marks = shapely.polygons(at[1:, None] + corners)
    # (the first marker reaches ``far`` itself, the tolerance's measure)
    ruler, idle = shapely.polygons(at[0] + corners[[0, 1, 4]]), shapely.polygons(
        at[1] + 0.2 * corners[[0, 1, 4]] + (1.5 * w * (np.arange(2) != side % 2)))
    mixed = np.empty(2 * n + 2, object)
    mixed[0], mixed[1::2], mixed[2::2] = ruler, marks, parts
    got = shapely.get_parts(shapely.union(shapely.multipolygons(mixed),
                                          idle if area is None else area))
    if area is None:
        got = got[:-1]
    b = shapely.bounds(got)
    is_mark = (b[:, side] > far - 5.0 * w if side > 1 else b[:, side + 2] < 5.0 * w - far)
    kept, how = shapely.get_coordinates(got[is_mark][1:]), _OTHER
    if _is_polygon(got).all():
        for k, left in ((_CLEAN, corners), (_SNAPPED, corners[:4]), (_TWICE, corners[:4])):
            ring = left[np.arange(max(1, k), max(1, k) + len(left) + 1) % len(left)]
            if np.array_equal(kept, (at[1:, None] + ring).reshape(-1, 2)):
                how = k
    return got[~is_mark], (np.cumsum(is_mark) - 2)[~is_mark], how


class GrowingArea:
    """``area``, united with one shape after another, each read against the
    parts of it that lie by the shape: ``met(g)`` is ``parts_met``'s, ``add(g)``
    is ``area = area.union(g)``, both to the bit (MEASURED LOWS: one overlay of
    the whole airport for each of 13,298 banks, 43 % of its grading).

    What the union does to a part far from the shape is to begin its rings one
    point further on, each time (a hole that touches another ring: where that
    one's start puts it); so each part keeps the count of the unions it is
    current for (``read``), and is brought up to date when it is asked for.
    Where full precision fails (one union in twelve) GEOS snaps every part, which
    leaves alone what it once left alone (``sure``), so the others are in the
    overlay too.  What fits none of this is done on the whole, as is every union
    until the area passes an overlay as said here (``steady``)."""

    def __init__(self, area) -> None:
        self._take(shapely.get_parts(area))

    def _take(self, parts: np.ndarray) -> None:
        self.parts, self.box = parts, shapely.bounds(parts)
        self.n, self.read, self.sure = 0, np.zeros(len(parts), int), np.zeros(len(parts), bool)
        self.far = float(np.abs(self.box).max()) if len(parts) else 0.0
        self.steady = len(parts) > 0 and bool(_is_polygon(parts).all()) \
            and bool(self._passes(parts).all())

    def _passes(self, parts: np.ndarray) -> np.ndarray:
        """Which of ``parts`` an overlay in full precision leaves as they are."""
        got, at, how = _in_slots(parts, None, self.far)
        return self._as_they_were(parts, got, at, 1) & (how == _CLEAN)

    def _as_they_were(self, parts: np.ndarray, got: np.ndarray, at: np.ndarray,
                      turns: int) -> np.ndarray:
        """Which of ``parts`` came out of ``turns`` overlays (``got``, ``at``) untouched."""
        out = np.bincount(at, minlength=len(parts) + 1)[:-1] == 1
        first = got[np.searchsorted(at, np.flatnonzero(out))]
        out[out] = shapely.to_wkb(first) == shapely.to_wkb(
            self._aged(parts[out], np.full(len(first), turns)))
        return out

    def _aged(self, parts: np.ndarray, by: np.ndarray) -> np.ndarray:
        """``parts`` as ``by`` (> 0) unions far from them leave them."""
        tied = np.array([_tied(p) for p in parts], bool)
        parts = _turned(parts, by - tied)
        if tied.any():
            parts[tied] = _in_slots(parts[tied], None, self.far)[0]
        return parts

    def _by(self, box) -> np.ndarray:
        """The parts whose envelope meets ``box``."""
        b = self.box
        return np.flatnonzero((b[:, 0] <= box[2]) & (b[:, 2] >= box[0])
                              & (b[:, 1] <= box[3]) & (b[:, 3] >= box[1]))

    def _current(self, k: np.ndarray) -> np.ndarray:
        """The parts ``k``, brought up to date."""
        old = k[self.read[k] < self.n]
        if len(old):
            self.parts[old] = self._aged(self.parts[old], self.n - self.read[old])
            self.read[old] = self.n
        return self.parts[k]

    def met(self, g):
        """The parts whose envelope meets ``g``'s, as one geometry."""
        k = self._by(shapely.bounds(g))
        if len(k) > 1 and not (areal := _is_polygon(self.parts))[k].all():
            # (an edge GEOS left of a sliver that collapsed: no area, and no
            # overlay takes it beside one)
            self._take(self.parts[areal])
            return self.met(g)
        parts = self._current(k)
        return parts[0] if len(k) == 1 else shapely.multipolygons(parts)

    def add(self, g) -> None:
        """Unite the area with ``g``."""
        if not (self.steady and self._added(g)):
            parts = self._current(np.arange(len(self.parts)))
            area = parts[0] if len(parts) == 1 else shapely.multipolygons(parts) \
                if _is_polygon(parts).all() else shapely.geometrycollections(parts)
            self._take(shapely.get_parts(area.union(g)))

    def _added(self, g) -> bool:
        """``add`` on the parts it concerns, or ``False``."""
        box, b = shapely.bounds(g), self.box
        if (box[:2] > b[:, 2:].max(axis=0)).any() or (box[2:] < b[:, :2].min(axis=0)).any():
            return False    # (GEOS makes no overlay of two envelopes that do not meet)
        if (far := float(np.abs(box).max())) > self.far:
            self.far, self.sure[:] = far, False
        k = self._by(box)
        # (an edge cut in two is moved by a rounding all along: what lies by
        # the edges that meet ``g`` is in the overlay with them)
        xy = shapely.get_coordinates(self.parts[k])
        lo, hi = np.minimum(xy[:-1], xy[1:]), np.maximum(xy[:-1], xy[1:])
        if (cut := ((lo <= box[2:]) & (hi >= box[:2])).all(axis=1)).any():
            k = np.union1d(k, self._by(np.r_[lo[cut].min(axis=0), hi[cut].max(axis=0)]))
        got, at, how = _in_slots(self._current(k), g, self.far)
        if how in (_SNAPPED, _TWICE):
            near = shapely.STRtree(shapely.box(*b.T)).query(shapely.box(
                *(b[~self.sure] + [-1e-3, -1e-3, 1e-3, 1e-3]).T))[1]
            if len(more := np.union1d(k, near)) > len(k):
                k = more
                got, at, how = _in_slots(self._current(k), g, self.far)
        if how == _OTHER:
            return False
        sure = np.zeros(len(got), bool)
        turns = max(1, how)
        if how != _CLEAN:
            same = self._as_they_were(self.parts[k], got, at, turns)
            sure = np.append(same, False)[at]
            if not sure.all() and not self._passes(got[~sure]).all():
                return False
        rest = np.delete(np.arange(len(b)), k)
        order = np.argsort(np.r_[rest, np.append(k, len(b))[at]], kind="stable")
        self.n += turns
        self.parts = np.r_[self.parts[rest], got][order]
        self.box = np.r_[b[rest], shapely.bounds(got)][order]
        self.read = np.r_[self.read[rest], np.full(len(got), self.n)][order]
        self.sure = np.r_[self.sure[rest], sure][order]
        return True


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


#: the models of one row of walls meet within this (its joints are no opening)
_JOINT_M = 0.05


def as_one(plans: _t.Sequence):
    """The union of ``plans`` with the joints between them (:data:`_JOINT_M`) closed."""
    return shapely.union_all([g.buffer(_JOINT_M, join_style="mitre") for g in plans]).buffer(
        -_JOINT_M, join_style="mitre")
