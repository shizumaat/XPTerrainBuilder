"""PAVEMENT PAST A RUNWAY END IS A BLAST PAD THAT FOLLOWS THE DEM (owner
2026-11-04, "Yes to recommendations", #1332).

A pack often paints the chevron area beyond a runway end as its own
pavement polygon while the apt.dat declares no overrun (GCLA 36: an 84 m x
61 m page past the end, ``overrun_m`` 0, which the lot branch read as a
``parking_lot`` and graded flat at the lot law, with the roads below cut
through the fill).  The owner: the chevron pavement "follows the terrain
down to the road".  So such a face is no value surface: it is NOT a cell of
the classification.  The ground there is the end area's (graded by the end
profile within its length, ``model/end_area``) and raw DEM beyond it; the
pack's own pavement still draws over the mesh.

The witness, read from the layout alone (no airport named):

* the face lies past a runway END with no declared overrun — at least
  ``CONTAINED`` of its area inside the rectangle from that end out to the
  runway safety area length, as wide as the runway's band
  (``zone2_half_width_m``, the end area's own side lines);
* it TOUCHES the end edge (within the contact tolerance ``on_tol``);
* no taxi or service centreline touches it (an end-around taxiway, a
  turn pad or a holding bay is a taxi surface, never a blast pad).

A PAGE IS NOT ONE PIECE.  A pack draws the pad and the narrow shoulder that
runs on from it round the runway and its taxiways as ONE page (KDFW
``pav1246``: two 4,000 m2 pads and 7 km of 8 m strip), so the whole page is in
no box and was a service road by its mean width.  :func:`pads_of` cuts the
pads out of it -- past an end, the parts of the page wider than a strip -- and
the rest is judged piece by piece, a narrow one (:data:`PAGE_PIECE_KEY`) as a
strip.
"""
from __future__ import annotations

import math
import typing as _t

from shapely.geometry import LineString, Polygon
from shapely.ops import nearest_points, unary_union

from ..geom.valid_area import valid_area
from ..law import Law
from ..law.reference_code import runway_status
from ..law.tables import runway_safety_area_length_m, zone2_half_width_m
from .evidence import polygon_parts

__all__ = ["PAGE_PIECE_KEY", "blast_pad_end", "page_pieces", "pads_of"]

#: evidence: a piece of a page its blast pads were cut out of, and whether it
#: is a strip (1) or wider (0)
PAGE_PIECE_KEY = "page_piece_strip"

#: the share of the face's area that must lie in an end's safety-area box
CONTAINED = 0.9


def _ends(runways: _t.Iterable[_t.Any], law: Law):
    """``(runway, end, box, edge)`` of every end with no declared overrun:
    its safety-area box and the edge across the slab there."""
    for rw in runways:
        a, b = rw.ends[0].xy, rw.ends[1].xy
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L <= 0.0:
            continue
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        st = runway_status(rw)
        rsa = runway_safety_area_length_m(law, rw.code_number, rw.code_letter, st)
        half = 0.5 * float(rw.width_m)
        hw = max(half, float(zone2_half_width_m(law, "runway", rw.code_number,
                                                rw.code_letter, st) or 0.0))
        for end, (ox, oy), (dx, dy) in ((rw.ends[0], a, (-ux, -uy)), (rw.ends[1], b, (ux, uy))):
            if float(getattr(end, "overrun_m", 0.0) or 0.0) > 0.0 or rsa <= 0.0:
                continue
            px, py = -dy, dx
            yield rw, end, Polygon([
                (ox + px * hw, oy + py * hw), (ox - px * hw, oy - py * hw),
                (ox - px * hw + dx * rsa, oy - py * hw + dy * rsa),
                (ox + px * hw + dx * rsa, oy + py * hw + dy * rsa)]), LineString(
                    [(ox + px * half, oy + py * half), (ox - px * half, oy - py * half)])


def blast_pad_end(face: Polygon, runways: _t.Iterable[_t.Any], law: Law,
                  on_tol: float) -> tuple[str, str] | None:
    """``(runway id, end name)`` when ``face`` is a blast pad past that end
    (module docstring; the caller has already found no taxi contact), else
    ``None``."""
    if face.is_empty or face.area <= 0.0:
        return None
    for rw, end, box, edge in _ends(runways, law):
        if face.intersection(box).area >= CONTAINED * face.area \
                and face.distance(edge) <= on_tol:
            return rw.id, end.name
    return None


def _wide_parts(area, strip_m: float) -> list[Polygon]:
    """The parts of ``area`` wider than a strip (``strip_m``)."""
    half = 0.5 * strip_m
    area = valid_area(area)
    return [q for p in polygon_parts(area.buffer(-half))
            for q in polygon_parts(p.buffer(half, join_style="mitre").intersection(area))
            if q.area > strip_m * strip_m]


def page_pieces(area, strip_m: float, least_m2: float, roads=None
                ) -> list[tuple[Polygon, bool]]:
    """``[(piece, narrow), ...]``: the wide parts of a page's ``area`` and the
    strips between them, each to be judged on its own.  A mapped road along a
    wide part (``roads``, its ground) is a strip of its own."""
    wide = unary_union(_wide_parts(area if roads is None else area.difference(roads), strip_m))
    return [(p, k) for k, g in ((False, wide), (True, area.difference(wide)))
            for p in polygon_parts(g) if p.area >= least_m2]


def pads_of(face: Polygon, runways: _t.Iterable[_t.Any], law: Law, on_tol: float,
            strip_m: float, taxiways) -> list[tuple[Polygon, tuple[str, str]]]:
    """``(pad, (runway id, end name))`` of the blast pads on a page ``face``
    that runs on past them: its parts in an end's box wider than a strip
    (``strip_m``) that touch the end edge, or that only ``taxiways`` part
    from it (KDFW 18R: the taxiway across the end)."""
    out = []
    for rw, end, box, edge in _ends(runways, law):
        if not face.intersects(box):
            continue
        for q in _wide_parts(face.intersection(box), strip_m):
            way = LineString(nearest_points(edge.centroid, q))
            if q.distance(edge) <= on_tol or taxiways.buffer(on_tol).covers(way):
                out.append((q, (rw.id, end.name)))
    return out
