"""THE G3b PADS CUT AGAINST THE SOLVED MAP (spec ``beta12-g3-review-20261208``
§4 R2; the car lots' cut, ``classify/car_lot.cut_car_lots``, P4/P5).

A G3b pad (``classify/group_pad_mint``, ref ``gpad:<gid>:<k>``) is a
LAST-STAGE cell: it is in no base map, and here, after every other stage,
each one is cut against every face of the SOLVED map grown by the §52
stand-off (``law.tables.gap_standoff_m``) -- the adjacent-ground bands,
roads, lots, run-outs, gap pieces, car lots and every other pad included.
A pad never takes ground a standing cell holds, and it shares no vertex
with one -- with ONE exception, the HELD GROUNDSIDE GROUND (owner
2026-12-09T00:58Z; RULINGS 2026-12-08o (3)): where the pad stands on a
solved face of a ``[building_pad] held_host_roles`` role (a car park,
groundside pavement; never a road by its shape or by default, a band, the
strip or the airside), its part inside that HOST -- the host shrunk by the
stand-off, every other face grown by it -- is a HOSTED part ``<ref>/h<n>``
(``report["hosts"]``: ref -> host face id), laid inside the host and welded
to it by ``pipeline/group_pad_weld``.  A part under the classify pad floor
(``[building_pad] min_area_m2``) is dropped and counted (``cut_small``); a
group left with no part is counted (``held_ground``, split in
``held_ground_why``: its pad under the floor before any cut, the cut
leaving it under the floor with half its area kept, or held ground taking
more than half) and stands as it did without the pad.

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
                              "groups_out": 0, "m2_in": 0.0, "m2_out": 0.0, "hosted": 0,
                              "hosted_m2": 0.0, "hosts": {}, "sites": {}}
    if not pads:
        return cl, rep
    del rules                                   # the shape of ``cut_car_lots``
    fids = sorted(pm_base.faces)
    faces = [*_face_polygons(pm_base), *(p for p in extra if p is not None and not p.is_empty)]
    host_ok = _held_hosts(pm_base, law)
    tree = STRtree(faces)
    grow = gap_standoff_m(law)
    floor = float(law.tables.structures.building_pad.min_area_m2)
    out: list = []
    kept: dict[int, int] = {}
    area: dict[int, list[float]] = {}           # gid -> [pad m2, m2 the cut left]
    for c in pads:
        gid = group_pad_gid(c.ref)
        kept.setdefault(gid, 0)
        pad = Polygon(c.ring, c.holes).buffer(0.0)
        rep["m2_in"] += pad.area
        area.setdefault(gid, [0.0, 0.0])[0] += pad.area
        near = tree.query(pad, predicate="dwithin", distance=grow)
        held = unary_union([faces[i] for i in near.tolist()]) if len(near) else Polygon()
        if not held.is_empty:
            held = held.buffer(grow, join_style="mitre", mitre_limit=2.0)
        parts = [p for p in polygon_parts(pad.difference(held) if not held.is_empty else pad)
                 if p.area > 0.0]
        area[gid][1] += sum(p.area for p in parts)
        small = [p for p in parts if p.area < floor]
        parts = [p for p in parts if p.area >= floor]
        rep["cut_small"] += len(small)
        rep["split"] += len(parts) > 1
        for n, part in enumerate(parts):
            out.append(_dc.replace(c, ref=c.ref if len(parts) == 1 else f"{c.ref}/{n}",
                                   ring=tuple(part.exterior.coords)[:-1],
                                   holes=tuple(tuple(h.coords)[:-1] for h in part.interiors)))
            rep["m2_out"] += part.area
        hosted = _hosted_parts(pad, near.tolist(), faces, fids, host_ok, grow, floor)
        for n, (fid, part) in enumerate(hosted):
            ref = f"{c.ref}/h{n}"
            out.append(_dc.replace(c, ref=ref, ring=tuple(part.exterior.coords)[:-1], holes=()))
            rep["hosts"][ref] = fid
            rep["hosted_m2"] += part.area
        rep["hosted"] += len(hosted)
        kept[gid] += len(parts) + len(hosted)
        if small and len(rep["sites"].setdefault("cut_small", [])) < SITES:
            rep["sites"]["cut_small"].append((c.ref, round(sum(p.area for p in small), 1)))
    rep["groups_in"] = len(kept)
    rep["groups_out"] = sum(1 for n in kept.values() if n)
    rep["held_ground"] = sum(1 for n in kept.values() if not n)
    # why a group has no part: its pad was under the floor before any cut,
    # the cut left it under the floor, or held ground took most of it
    why = [("under_floor" if area[g][0] < floor else
            "cut_to_floor" if area[g][1] >= 0.5 * area[g][0] else "held")
           for g, n in kept.items() if not n]
    rep["held_ground_why"] = {k: why.count(k) for k in sorted(set(why))}
    rep["sites"]["held_ground"] = sorted(g for g, n in kept.items() if not n)[:SITES]
    rep["pads_out"] = len(out)
    rep["m2_in"], rep["m2_out"] = round(rep["m2_in"], 1), round(rep["m2_out"], 1)
    rep["hosted_m2"] = round(rep["hosted_m2"], 1)
    nid = max((c.id for c in rest), default=-1) + 1
    cells = tuple(rest) + tuple(_dc.replace(c, id=nid + k) for k, c in enumerate(out))
    return _dc.replace(cl, cells=cells), rep


def _held_hosts(pm, law: Law) -> frozenset[int]:
    """The faces of ``pm`` a G3b pad may be laid inside (module doc): a
    ``[building_pad] held_host_roles`` role, groundside, neither a road by
    its shape nor by default, no G3b face itself."""
    roles = frozenset(getattr(law.tables.structures.building_pad, "held_host_roles", ()) or ())
    return frozenset(f.id for f in pm.faces.values()
                     if f.role in roles and f.side == "groundside"
                     and not getattr(f, "road_by_proportions", False)
                     and not getattr(f, "default_road", False)
                     and not is_group_pad_ref(f.ref))


def _hosted_parts(pad, near: _t.Sequence[int], faces: _t.Sequence, fids: _t.Sequence[int],
                  host_ok: _t.AbstractSet[int], grow: float, floor: float
                  ) -> list[tuple[int, Polygon]]:
    """``(host face id, part)`` of ``pad`` inside each host it stands on
    (module doc): the host shrunk by ``grow``, every other face near the pad
    grown by it; a part under ``floor`` is no part.  Holes are filled: the
    pad is the root's footprint, laid whole."""
    out: list[tuple[int, Polygon]] = []
    for i in near:
        if i >= len(fids) or fids[i] not in host_ok or not faces[i].intersects(pad):
            continue
        inner = faces[i].buffer(-grow, join_style="mitre", mitre_limit=2.0)
        if inner.is_empty:
            continue
        others = [faces[j] for j in near if j != i]
        part = pad.intersection(inner)
        if others and not part.is_empty:
            part = part.difference(unary_union(others).buffer(grow, join_style="mitre",
                                                              mitre_limit=2.0))
        for p in polygon_parts(part):
            p = Polygon(p.exterior)
            if p.area >= floor:
                out.append((fids[i], p))
    return out
