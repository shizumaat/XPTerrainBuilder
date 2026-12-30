"""THE SLIVER WELD (RULINGS 2026-09-04u; the HECA near-coincident rim of
04s is the same class): two pavement cells whose boundaries lie within
``law.emit.identity.weld_spacing_m`` of each other WELD at the planar
build — they share the edge / the vertices — so no sliver of unowned
ground (a face narrower than the identity spacing the mesh drapes as a
cliff: CYXY cross_connector 101 / junction 211, 0.47 m) can exist
between pavements.

Cells are welded in SENIORITY order (``precedence.authority.order``,
then larger first): a senior cell keeps its geometry, a junior cell is
adjusted against the boundaries of the seniors already placed — (1)
each of its ring vertices within the tolerance of a senior boundary is
moved onto it (to the senior's own vertex when one is within the
tolerance, else to the nearest point of the senior's edge), (2) senior
vertices lying within the tolerance of its ring segments are INSERTED
into the ring, so a senior vertex a hair off a junior edge (the owner's
site) becomes a vertex of both rings and the noding that follows sees
ONE chain.  A vertex the junior already SHARES with any other cell (a
pad it welds to, a neighbour it is noded with) is an identity and never
moves.  Only value-carrying, non-rigid cells of the SAME side weld, and
an airside cell never welds to a groundside one (the stand-off terraces
— memory ``groundside-terrace-law``).

ONE MORE PARTNER CLASS (spec §63 (4) Rule W, owner RULINGS 2026-10-09j):
a groundside cell that TOUCHES a pad in the source geometry
(``classify.pad_touch.weld_partners`` — the witness, less the §28 (6)
held terraces) is welded to THAT pad's rim by the same two halves with
the pad FROZEN: the pad is never a junior, never moves, and a pad still
never welds by mere proximity — only to the cells the witness names.

A NODE ON A SENIOR BOUNDARY (#556).  Half (2) reads the seniors' RING
vertices, and the noding that follows adds more: a breakline that ENDS on
a senior's edge (a runway's ridge on its own end edge) becomes a vertex
there.  ``weld_cells(nodes=...)`` takes those points; one lying on a
senior boundary (within the input quantum) and within the tolerance of a
junior segment is inserted into it like any senior vertex.  MEASURED: a
runway drawn as a draped polygon 0.37 m longer than its apt.dat rectangle
left a rim cell whose end edge ran corner to corner 0.25 m from the
ridge's CIFP-pinned end — never a vertex of it — and the crown stood
0.18 m over that edge (``runway_step`` DEFECT, a cliff).  THE NECK: a
junior that abuts the senior along that very edge would be PINCHED by a
vertex exactly on it (an invalid ring, and ``buffer(0)`` keeps one half),
so the inserted vertex stands ``input_quantum_m`` off the node toward the
segment it enters — a neck the grid's snap closes onto the node — and is
never projected afterwards.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union
from shapely.strtree import STRtree

from ..classify.pad_touch import weld_partners
from ..classify.roles import Cell
from ..geom.valid_area import valid_area
from ..law import Law
from ..law.tables import authority_rank, is_rigid_role, is_value_role

__all__ = ["WeldStats", "weld_cells"]

#: Convergence guard of the per-cell weld (project + insert repeated until
#: the ring is unchanged): a bound on iterations, never a law value.
MAX_PASSES = 6


@_dc.dataclass
class WeldStats:
    """What the weld pass did."""

    tolerance_m: float = 0.0
    cells_welded: int = 0
    vertices_projected: int = 0
    vertices_inserted: int = 0
    cells_refused: int = 0     # a weld that would have collapsed the cell, or split off pavement
    nodes_seen: int = 0        # breakline nodes on a senior boundary, read as its vertices
    passes_max: int = 0        # the most passes one cell took to converge


def weld_cells(cells: tuple[Cell, ...], law: Law,
               nodes: _t.Sequence[tuple[float, float]] = ()
               ) -> tuple[tuple[Cell, ...], WeldStats]:
    """``cells`` with every pavement cell welded to the seniors within
    the tolerance; ids and order preserved.  ``nodes`` are points the
    noding WILL make vertices (module docstring, "A NODE ON A SENIOR
    BOUNDARY")."""
    tol = law.tables.emit.identity.weld_spacing_m
    on_tol = law.tables.emit.identity.input_quantum_m
    node_pts = [Point(xy) for xy in nodes]
    node_tree = STRtree(node_pts) if node_pts else None
    stats = WeldStats(tolerance_m=tol)
    if tol <= 0.0 or not cells:
        return cells, stats
    eligible = [i for i, c in enumerate(cells)
                if is_value_role(law, c.role) and not is_rigid_role(law, c.role)
                and len(c.ring) >= 3]
    if len(eligible) < 2:
        return cells, stats
    polys = {i: Polygon(cells[i].ring, [h for h in cells[i].holes if len(h) >= 3])
             for i in eligible}
    order = sorted(eligible, key=lambda i: (authority_rank(law, cells[i].role),
                                            -polys[i].area, i))
    tree = STRtree([polys[i] for i in order])
    # every OTHER cell's boundary (pads, structures, the other side): a
    # vertex on one of them is a shared identity and is frozen
    others = [Polygon(c.ring, [h for h in c.holes if len(h) >= 3]).boundary
              for k, c in enumerate(cells) if k not in polys and len(c.ring) >= 3]
    other_tree = STRtree(others) if others else None
    # Rule W: the rim of every pad, by ref — a touching cell's senior
    pad_rim: dict[str, list] = {}
    for c in cells:
        if is_rigid_role(law, c.role) and len(c.ring) >= 3:
            pad_rim.setdefault(c.ref, []).append(
                Polygon(c.ring, [h for h in c.holes if len(h) >= 3]).boundary)
    current: dict[int, Polygon] = {}
    out = list(cells)
    for i in order:
        p = polys[i]
        # in the cells' own order: the index gives them in one that hangs on how many cells
        # there are, and the union below on their order (MEASURED KMRY 36.589512,-121.851145:
        # 14.5 m2 of a runway were a stub's after a lot was cut 700 m away)
        near = [order[int(j)] for j in sorted(tree.query(p.buffer(2.0 * tol),
                                                         predicate="intersects"))]
        refs = [current[j].boundary for j in near
                if j != i and j in current and cells[j].side == cells[i].side]
        for ref in weld_partners(cells[i], law):
            refs.extend(pad_rim.get(ref, ()))
        if not refs:
            current[i] = p
            continue
        frozen = [others[int(j)] for j in sorted(other_tree.query(
            p.buffer(tol), predicate="intersects"))] if other_tree is not None else []
        ref = unary_union(refs)
        on_ref = [] if node_tree is None else [
            node_pts[int(j)] for j in sorted(node_tree.query(p.buffer(2.0 * tol),
                                                             predicate="intersects"))
            if ref.distance(node_pts[int(j)]) <= on_tol]
        q, moved, inserted, passes = _weld_one(
            p, ref, tol, unary_union(frozen) if frozen else None, on_ref, on_tol)
        stats.nodes_seen += len(on_ref)
        stats.passes_max = max(stats.passes_max, passes)
        if q is None:
            stats.cells_refused += 1
            current[i] = p
            continue
        current[i] = q
        if moved or inserted:
            stats.cells_welded += 1
            stats.vertices_projected += moved
            stats.vertices_inserted += inserted
            out[i] = _dc.replace(
                cells[i], ring=tuple(q.exterior.coords)[:-1],
                holes=tuple(tuple(h.coords)[:-1] for h in q.interiors))
    return tuple(out), stats


def _weld_one(poly: Polygon, ref, tol: float, frozen=None,
              on_ref: _t.Sequence[Point] = (), neck: float = 0.0
              ) -> tuple[Polygon | None, int, int, int]:
    """``poly`` welded to the boundary set ``ref``: ``(polygon, vertices
    moved, vertices inserted, passes)``; ``None`` when the weld would leave
    no valid polygon (the cell is narrower than the tolerance).  Vertices
    on ``frozen`` (another cell's boundary) never move.  ``on_ref`` are the
    nodes the noding will add to ``ref``, each inserted once, ``neck`` off
    the node (module docstring)."""
    nodes = _Nodes(on_ref, neck) if on_ref else None
    rpts = [Point(c) for g in getattr(ref, "geoms", [ref]) for c in g.coords]
    rtree = STRtree(rpts) if rpts else None
    ext = list(poly.exterior.coords)
    holes = [list(h.coords) for h in poly.interiors]
    moved = inserted = 0
    # TO A FIXED POINT: every projection or insertion bends the ring, and a
    # senior vertex that was a hair OUTSIDE the tolerance of the old edge
    # can lie inside it of the new one (HECA pav81 / pav129 2026-09-05: the
    # corner welded 0.9 m onto pav131, one pav129 vertex inserted, and the
    # next pav129 vertex sat 0.88 m off the bent edge — un-welded by the
    # single pass, a 0.4-0.9 m sliver of graded strip and 14 rim steps)
    for _pass in range(MAX_PASSES):
        held = nodes.held if nodes else ()
        ext, m = _project(ext, ref, rtree, rpts, tol, frozen, held)
        hs = []
        for h in holes:
            ring, mh = _project(h, ref, rtree, rpts, tol, frozen, held)
            hs.append(ring)
            m += mh
        n_before = len(ext) + sum(len(h) for h in hs)
        ext = _insert(ext, rtree, rpts, tol, nodes)
        hs = [_insert(h, rtree, rpts, tol, nodes) for h in hs]
        ins = len(ext) + sum(len(h) for h in hs) - n_before
        holes = hs
        moved += m
        inserted += ins
        if m == 0 and ins == 0:
            break
    passes = _pass + 1
    try:
        q = Polygon(ext, [h for h in holes if len(h) >= 3])
    except (ValueError, TypeError):
        return None, 0, 0, passes
    if not q.is_valid:
        # the AREA of the bent ring (``geom.valid_area``), never
        # ``buffer(0)``: MEASURED #1198 KBLI, a junction cell (64.1 m2)
        # whose projected hole crossed its shell came back from buffer(0)
        # as a 46.66 m2 Polygon still self-crossing at (140.962, -385.578),
        # and the zone union raised ``unable to assign free hole``
        q = valid_area(q)
    if q.is_empty:
        return None, 0, 0, passes
    if q.geom_type != "Polygon":
        parts = [g for g in getattr(q, "geoms", ()) if g.geom_type == "Polygon"]
        if not parts:
            return None, 0, 0, passes
        q = max(parts, key=lambda g: g.area)
        # #1741: A WELD NEVER DROPS PAVEMENT.  The bent ring may pinch into
        # parts; only the largest is kept, so every other part must be a
        # SLIVER the weld itself made (mean width 2A/L within ``tol``).  A
        # wider part is real pavement — MEASURED LIRF (Aerosoft pack): a
        # 36,655 m2 parallel taxiway came back as 28,163 + 8,056 m2 and the
        # 8,056 m2 piece was graded as runway strip, 4 m pit in it.
        if any(g is not q and 2.0 * g.area > tol * g.length for g in parts):
            return None, 0, 0, passes
    if q.area < 0.5 * poly.area:
        return None, 0, 0, passes
    return q, moved, max(0, inserted), passes


class _Nodes:
    """The nodes on one junior's senior boundary (module docstring, "A NODE
    ON A SENIOR BOUNDARY"): each enters the ring ONCE, ``neck`` off itself
    toward the segment it enters; ``held`` are the vertices so made, which
    the projection never moves."""

    def __init__(self, pts: _t.Sequence[Point], neck: float) -> None:
        self.pts = list(pts)
        self.tree = STRtree(self.pts)
        self.neck = neck
        self.used: set[int] = set()
        self.held: set[tuple[float, float]] = set()

    def between(self, seg: LineString, tol: float
                ) -> list[tuple[float, tuple[float, float]]]:
        """``(station, vertex)`` for every unused node within ``tol`` of
        ``seg`` and strictly between its ends."""
        out: list[tuple[float, tuple[float, float]]] = []
        for j in self.tree.query(seg.buffer(tol), predicate="intersects"):
            j = int(j)
            c = self.pts[j]
            d = seg.distance(c)
            t = seg.project(c)
            if (j in self.used or d > tol or d <= 1e-9
                    or t <= 1e-9 or t >= seg.length - 1e-9):
                continue
            foot = seg.interpolate(t)
            k = min(self.neck, 0.5 * d) / d
            xy = (float(c.x + (foot.x - c.x) * k),
                  float(c.y + (foot.y - c.y) * k))
            self.used.add(j)
            self.held.add(xy)
            out.append((t, xy))
        return out


def _project(coords, ref, rtree, rpts, tol: float, frozen, held=()
             ) -> tuple[list[tuple[float, float]], int]:
    """Ring coordinates with every vertex within ``tol`` of ``ref`` (not
    on it, not on ``frozen``, not in ``held``) moved onto ``ref``: to its
    nearest vertex when one is within ``tol``, else to the nearest point of
    its edge."""
    out: list[tuple[float, float]] = []
    moved = 0
    pts = list(coords)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    for x, y in pts:
        pt = Point(x, y)
        d = ref.distance(pt)
        if (d <= 1e-9 or d > tol or (float(x), float(y)) in held
                or (frozen is not None and frozen.distance(pt) <= 1e-9)):
            out.append((float(x), float(y)))
            continue
        q = None
        if rtree is not None:
            cand = [rpts[int(j)] for j in rtree.query(pt.buffer(tol), predicate="intersects")]
            cand = [c for c in cand if c.distance(pt) <= tol]
            if cand:
                q = min(cand, key=lambda c: c.distance(pt))
        if q is None:
            q = nearest_points(pt, ref)[1]
        out.append((float(q.x), float(q.y)))
        moved += 1
    return out, moved


def _insert(ring: list[tuple[float, float]], rtree, rpts, tol: float,
            nodes: "_Nodes | None" = None) -> list[tuple[float, float]]:
    """``ring`` with every ``ref`` vertex within ``tol`` of one of its
    segments (and not already a vertex) inserted into that segment, in
    order along it — and the sub-segments an insertion makes examined
    again (a worklist per segment): inserting a vertex bends the
    segment toward the senior boundary, and the next senior vertex along
    it is often inside the tolerance of the bent piece though it was
    outside of the straight one.  Every ref vertex enters at most once,
    so the worklist terminates."""
    if rtree is None or len(ring) < 3:
        return ring
    out: list[tuple[float, float]] = []
    n = len(ring)
    present = {(float(x), float(y)) for x, y in ring}   # already a vertex: never twice

    def between(a, b) -> list[tuple[float, float]]:
        """The chain of vertices to insert strictly between ``a`` and ``b``."""
        seg = LineString([a, b])
        if seg.length <= 1e-9:
            return []
        found: list[tuple[float, tuple[float, float]]] = []
        for j in rtree.query(seg.buffer(tol), predicate="intersects"):
            c = rpts[int(j)]
            d = seg.distance(c)
            if d > tol or d <= 1e-9:
                continue                      # off the horizon, or already ON
                                              # the segment (the noding sees it)
            t = seg.project(c)
            if t <= 1e-9 or t >= seg.length - 1e-9:
                continue                      # an endpoint (or beyond)
            xy = (float(c.x), float(c.y))
            if xy in present:
                continue
            found.append((t, xy))
        if nodes is not None:
            found.extend(nodes.between(seg, tol))
        if not found:
            return []
        chain: list[tuple[float, float]] = []
        for _s, xy in sorted(found):
            if xy not in present:
                chain.append(xy)
                present.add(xy)
        # the bent pieces, examined again
        pts = [a, *chain, b]
        full: list[tuple[float, float]] = []
        for u, v in zip(pts, pts[1:]):
            full.extend(between(u, v))
            full.append(v)
        return full[:-1]

    for k in range(n):
        a, b = ring[k], ring[(k + 1) % n]
        out.append(a)
        out.extend(between(a, b))
    return out
