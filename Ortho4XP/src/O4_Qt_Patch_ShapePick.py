"""Clicking a patch LINE selects its whole shape, JOSM-style (issue #759;
spec patch-editor-20261015 §4 as amended 2026-10-15; the Mac app's
``SceneryKit/PatchShapePick.swift`` and ``PatchShapeStats.swift``).

Pure functions of the document and screen points, tested headless:

* :func:`click_target` — what a click lands on: node > "+" handle > edge >
  empty map (each already hit-tested at 8 px);
* :func:`shapes_on_edge` — the ways an edge belongs to, smallest plan area
  first (adjacent faces share vertices);
* :func:`choose_shape` — the repeat-click cycle: the same spot again
  (within 4 px, no move) steps to the next shape on that edge;
* :func:`shape_stats` — the shape inspector's numbers;
* :func:`pointer` — the map cursor (#1325): a pointing hand over what a
  click acts on, an open hand over open map, a closed hand while panning,
  a rotate arrow over a node while Alt (Option) is held (#1746);
* :func:`rotation_shapes` — the shapes an Alt-drag on a node turns (#1746).
"""
from __future__ import annotations

import math
import typing as _t

from o4_engine import patch_edit as PE
from O4_Qt_Pack_Outlines import METRES_PER_DEG_LAT
from O4_Qt_Preview3D_Shapes import LocalFrame

__all__ = ["REPEAT_RADIUS_PX", "ShapeClick", "ShapeStats", "click_target",
           "shapes_on_edge", "choose_shape", "shape_stats", "POINTERS", "pointer",
           "rotation_shapes"]

#: A repeat click within this many px of the last one cycles.
REPEAT_RADIUS_PX = 4.0


class ShapeClick(_t.NamedTuple):
    """The last click on a line: where, the shapes on that edge, the one
    it chose."""
    x: float
    y: float
    candidates: tuple[int, ...]
    chosen: int


class ShapeStats(_t.NamedTuple):
    node_count: int
    area_m2: float                 # 0 for an open way
    perimeter_m: float
    min_alt: float | None
    max_alt: float | None
    nodes_without_elevation: int
    neighbours: int                # other ways sharing at least one node
    holes: int = 0                 # its gap_interior_ring / nested holes (#2222)


def click_target(node: int | None, on_handle: bool, on_edge: bool):
    """``("node", id)``, ``("handle",)``, ``("edge",)`` or ``("empty",)``."""
    if node is not None:
        return ("node", node)
    if on_handle:
        return ("handle",)
    return ("edge",) if on_edge else ("empty",)


#: The map cursors (#1325), named as the Mac's ``PatchShapePick.Pointer``.
POINTERS = ("openHand", "closedHand", "pointingHand", "rotate")


def pointer(target, panning: bool = False, rotate: bool = False) -> str:
    """The cursor for a :func:`click_target` under the pointer (None: no
    patch layer there): ``closedHand`` while panning, ``rotate`` over a
    node with Alt held (#1746), ``pointingHand`` over a node, "+" handle or
    line, else ``openHand``."""
    if panning:
        return "closedHand"
    if rotate and target is not None and target[0] == "node":
        return "rotate"
    return "openHand" if target is None or target[0] == "empty" else "pointingHand"


def _plan_area(doc: PE.PatchDoc, way: PE.Way, frame: LocalFrame) -> float:
    if not way.closed:
        return 0.0
    return _ring_m2(doc, way.refs[:-1], frame)


def _ring_m2(doc: PE.PatchDoc, ids, frame: LocalFrame) -> float:
    """Plan area of an open ring of node ids, m²."""
    # the engine's shoelace (lazy: the engine package is not app start-up's)
    from auto_patch_v2.geom.pad_evidence import ring_area
    ring = [(doc.nodes[r][1] - frame.origin_lat, doc.nodes[r][2] - frame.origin_lon)
            for r in ids if r in doc.nodes]
    return ring_area(ring, METRES_PER_DEG_LAT, frame.m_per_deg_lon)


def _holes(doc: PE.PatchDoc, way: PE.Way, frame: LocalFrame) -> tuple:
    """The holes the built ground leaves in ``way`` (``O4_Qt_Preview3D_Shapes
    .assemble``: its paired gap rings and nested surfaces), as open rings."""
    import O4_Qt_Preview3D_Shapes as SHAPES
    if not SHAPES.is_surface(way):
        return ()
    return next((s.holes for s in SHAPES.assemble(doc, frame, near=way) if s.way_id == way.id), ())


def shapes_on_edge(doc: PE.PatchDoc, a: int, b: int,
                   frame: LocalFrame | None = None) -> list[int]:
    """Ids of the ways in which ``a`` and ``b`` are consecutive (either
    direction), smallest plan area first (an open way has none), ties by
    way id."""
    frame = frame or LocalFrame.of(doc)
    hits = [w for w in doc.ways
            if any({p, q} == {a, b} for p, q in zip(w.refs, w.refs[1:]))]
    return [w.id for w in sorted(hits, key=lambda w: (_plan_area(doc, w, frame), w.id))]


def rotation_shapes(doc: PE.PatchDoc, node: int, selected: _t.AbstractSet[int],
                    frame: LocalFrame | None = None) -> set[int]:
    """The shapes an Alt-drag on ``node`` turns (#1746): the selected shapes
    when the node is on one of them; else the smallest closed shape through
    it; else its first open way by id; else none."""
    through = [w for w in doc.ways if node in w.refs]
    if any(w.id in selected for w in through):
        return set(selected)
    frame = frame or LocalFrame.of(doc)
    closed = [w for w in through if w.closed and len(w.refs) > 2]
    if closed:
        return {min(closed, key=lambda w: (_plan_area(doc, w, frame), w.id)).id}
    return {min(w.id for w in through)} if through else set()


def choose_shape(candidates: _t.Sequence[int], x: float, y: float,
                 previous: ShapeClick | None) -> ShapeClick | None:
    """The shape a click on an edge selects: a click within
    :data:`REPEAT_RADIUS_PX` of ``previous`` on the same candidates steps
    to the shape after the one it chose (wrapping); any other click picks
    the smallest.  ``None`` with no candidate."""
    candidates = tuple(candidates)
    if not candidates:
        return None
    chosen = candidates[0]
    if (previous is not None and previous.candidates == candidates
            and math.hypot(previous.x - x, previous.y - y) <= REPEAT_RADIUS_PX
            and previous.chosen in candidates):
        chosen = candidates[(candidates.index(previous.chosen) + 1) % len(candidates)]
    return ShapeClick(x, y, candidates, chosen)


def shape_stats(doc: PE.PatchDoc, way_id: int, frame: LocalFrame | None = None) -> ShapeStats:
    """The inspector's numbers for one way."""
    frame = frame or LocalFrame.of(doc)
    way = next(w for w in doc.ways if w.id == way_id)
    ids = sorted({r for r in way.refs if r in doc.nodes})
    pts = [frame.metres(doc.nodes[r][1], doc.nodes[r][2]) for r in way.refs if r in doc.nodes]
    perimeter = sum(math.hypot(float(q[0] - p[0]), float(q[1] - p[1])) for p, q in zip(pts, pts[1:]))
    alts = [doc.nodes[i][3] for i in ids if doc.nodes[i][3] is not None]
    mine = set(ids)
    neighbours = sum(1 for w in doc.ways if w.id != way_id and mine.intersection(w.refs))
    # the net area: the face minus its holes, as built (#2222)
    holes = _holes(doc, way, frame)
    area = _plan_area(doc, way, frame) - sum(_ring_m2(doc, h, frame) for h in holes)
    return ShapeStats(len(ids), max(area, 0.0), perimeter,
                      min(alts) if alts else None, max(alts) if alts else None,
                      len(ids) - len(alts), neighbours, len(holes))
