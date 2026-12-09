"""THE G3b PADS CUT AGAINST THE SOLVED MAP (spec ``beta12-g3-review-20261208``
§4 R2; the car lots' cut, ``classify/car_lot.cut_car_lots``, P4/P5).

A G3b pad (``classify/group_pad_mint``, ref ``gpad:<gid>:<k>``) is a
LAST-STAGE cell: it is in no base map, and here, after every other stage,
each one is cut against every face of the SOLVED map grown by the §52
stand-off (``law.tables.gap_standoff_m``) -- the adjacent-ground bands,
roads, lots, run-outs, gap pieces, car lots and every other pad included.
A pad never takes ground a standing cell holds, and it shares no vertex
with one.  A part under the classify pad floor (``[building_pad]
min_area_m2``) is dropped and counted (``cut_small``); a group left with no
part is counted (``held_ground``) and stands as it did without the pad.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..law import Law
from ..law.tables import gap_standoff_m
from ..model.planar import group_pad_gid, is_group_pad_ref
from .car_lot import _face_polygons
from .evidence import polygon_parts

__all__ = ["cut_group_pads"]

#: sites listed per counter
SITES = 12


def cut_group_pads(cl, pm_base, law: Law, rules, extra: _t.Sequence = ()
                   ) -> tuple[_t.Any, dict]:
    """``cl`` with every G3b pad cell cut against the solved map ``pm_base``
    and ``extra`` (polygons standing beside its faces) -- module doc.  A pad
    cut in two is ``<ref>/<n>``.  ``(classification, report)``."""
    from shapely.strtree import STRtree
    pads = [c for c in cl.cells if is_group_pad_ref(c.ref)]
    rest = [c for c in cl.cells if not is_group_pad_ref(c.ref)]
    rep: dict[str, _t.Any] = {"pads_in": len(pads), "pads_out": 0, "split": 0,
                              "cut_small": 0, "held_ground": 0, "groups_in": 0,
                              "groups_out": 0, "m2_in": 0.0, "m2_out": 0.0, "sites": {}}
    if not pads:
        return cl, rep
    del rules                                   # the shape of ``cut_car_lots``
    faces = [*_face_polygons(pm_base), *(p for p in extra if p is not None and not p.is_empty)]
    tree = STRtree(faces)
    grow = gap_standoff_m(law)
    floor = float(law.tables.structures.building_pad.min_area_m2)
    out: list = []
    kept: dict[int, int] = {}
    for c in pads:
        gid = group_pad_gid(c.ref)
        kept.setdefault(gid, 0)
        pad = Polygon(c.ring, c.holes).buffer(0.0)
        rep["m2_in"] += pad.area
        near = tree.query(pad, predicate="dwithin", distance=grow)
        held = unary_union([faces[i] for i in near.tolist()]) if len(near) else Polygon()
        if not held.is_empty:
            held = held.buffer(grow, join_style="mitre", mitre_limit=2.0)
        parts = [p for p in polygon_parts(pad.difference(held) if not held.is_empty else pad)
                 if p.area > 0.0]
        small = [p for p in parts if p.area < floor]
        parts = [p for p in parts if p.area >= floor]
        rep["cut_small"] += len(small)
        rep["split"] += len(parts) > 1
        for n, part in enumerate(parts):
            out.append(_dc.replace(c, ref=c.ref if len(parts) == 1 else f"{c.ref}/{n}",
                                   ring=tuple(part.exterior.coords)[:-1],
                                   holes=tuple(tuple(h.coords)[:-1] for h in part.interiors)))
            rep["m2_out"] += part.area
        kept[gid] += len(parts)
        if small and len(rep["sites"].setdefault("cut_small", [])) < SITES:
            rep["sites"]["cut_small"].append((c.ref, round(sum(p.area for p in small), 1)))
    rep["groups_in"] = len(kept)
    rep["groups_out"] = sum(1 for n in kept.values() if n)
    rep["held_ground"] = sum(1 for n in kept.values() if not n)
    rep["sites"]["held_ground"] = sorted(g for g, n in kept.items() if not n)[:SITES]
    rep["pads_out"] = len(out)
    rep["m2_in"], rep["m2_out"] = round(rep["m2_in"], 1), round(rep["m2_out"], 1)
    nid = max((c.id for c in rest), default=-1) + 1
    cells = tuple(rest) + tuple(_dc.replace(c, id=nid + k) for k, c in enumerate(out))
    return _dc.replace(cl, cells=cells), rep
