"""THE GROUND UNDER A GRADED LEVEL FOLLOWS THE SHEET (owner RULINGS
2026-12-09l Q1; spec ``docs/specs/ldsp-wall-foot-review-20261209.md`` §3,
§4.4).

A graded level (``planar/sheet_cut``: ``<root>/p<k>#sheet``, its record in
``registries.landings`` of kind ``airport/sheet_level.SHEET_KIND``) is
pinned BETWEEN THE STAGES with its group's seat, as the seat pins a pad
(``constraints/group_seat.pin_pads``), but per vertex: at ``z0 + max(y(v),
y_join) - terrain_deck.UNDER_M``, ``y(v)`` the sheet's height at the vertex
(``SheetGrid.at``), ``y_join`` the level of the root pad it borders as the
seat reads it (its ``y_k``; the slicer's read without one).

THE DRAWN GROUND STAYS UNDER THE SHEET, not its vertices alone
(docs/SEATING-CONTRACT.md: our ground stays under a surface the pack draws):
a face is drawn as triangles between its vertices, over a hollow of the sheet
no vertex reads.  Its vertices are lowered until every triangle lies under the
sheet at every cell (:func:`_under`; MEASURED LDSP: 1,300 m2 of ground through
the forecourt, up to 0.7 m).

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import typing as _t

import numpy as np

from ..geom.exact import hypot_array

__all__ = ["sheet_pins"]

#: passes :func:`_under` makes at most
_PASSES = 60


def _root_yk(seat: _t.Any, block: str) -> "float | None":
    """The seat's ``y_k`` for the root pad ``block``."""
    from ..model.planar import level_pad_ref
    return next((float(yk) for _f, ref, yk in seat.faces if level_pad_ref(ref) == block), None)


def _under(planar: _t.Any, faces: _t.Sequence, y: dict[int, float], free: _t.Container[int],
           grade: float) -> None:
    """Lower the vertices ``free`` of ``y`` (height by vertex) until the
    triangles of each ``(face, grid, lo)`` of ``faces`` lie no more than half
    ``UNDER_M`` over ``max(grid, lo) - UNDER_M`` at every cell centre of the
    grid: each pass moves a triangle's corners by the least that clears its
    worst cell.  What a vertex is lowered by runs out round it at ``grade``: a
    road laid over the sheet meets no step."""
    import shapely

    from ..geom.terrain_deck import UNDER_M
    from ..geom.triangulate import face_triangles
    ids, corners, lam, top = {v: i for i, v in enumerate(y)}, [], [], []
    for f, grid, lo in faces:
        rings = [planar.ring_vertices(f.ring), *(planar.ring_vertices(h) for h in f.holes)]
        xy = {v: planar.vertices[v].xy for r in rings for v in r}
        tris = [t for t in face_triangles(xy, rings[0], rings[1:])
                if shapely.Polygon([xy[v] for v in t]).area > 1e-6]
        if not tris:
            continue
        P = np.array([[xy[v] for v in t] for t in tris], dtype=float)
        s, (x0, y0), (x1, y1) = float(grid.step), P.min(axis=(0, 1)), P.max(axis=(0, 1))
        e, n = np.meshgrid(grid.e0 + (np.arange(np.floor((x0 - grid.e0) / s),
                                                np.ceil((x1 - grid.e0) / s)) + 0.5) * s,
                           grid.n0 + (np.arange(np.floor((y0 - grid.n0) / s),
                                                np.ceil((y1 - grid.n0) / s)) + 0.5) * s)
        c = np.column_stack([e.ravel(), n.ravel()])
        t, k = shapely.STRtree(shapely.points(c)).query(shapely.polygons(P), predicate="intersects")
        if not len(t):
            continue
        M = np.concatenate([P.transpose(0, 2, 1), np.ones((len(P), 1, 3))], axis=1)
        rhs = np.column_stack([c[k], np.ones(len(k))])[:, :, None]
        lam.append(np.linalg.solve(M[t], rhs)[:, :, 0])
        corners.append(np.array([[ids[v] for v in q] for q in tris])[t])
        top.append(np.maximum(grid.at(c[k, 0], c[k, 1]), lo) - 0.5 * UNDER_M)
    if not lam:
        return
    L, C, T = np.concatenate(lam), np.concatenate(corners), np.concatenate(top)
    z = np.array(list(y.values()), dtype=float)
    W = L * np.array([v in free for v in y])[C]
    norm = (W * W).sum(axis=1)
    for _pass in range(_PASSES):
        over = (L * z[C]).sum(axis=1) - T
        # (a cell the free corners hardly carry is the other law's)
        hit = (over > 1e-3) & (norm > 0.1)
        if not hit.any():
            break
        np.minimum.at(z, C[hit], z[C[hit]] - W[hit] * (over[hit] / norm[hit])[:, None])
    was, at = np.array(list(y.values())), np.array([planar.vertices[v].xy for v in y], float)
    low = np.flatnonzero(was - z > 1e-3)
    for i, v in enumerate(y):
        if v in free and len(low):
            far = hypot_array(*(at[low] - at[i]).T)
            y[v] = float(min(z[i], was[i] - np.max((was - z)[low] - grade * far)))


def sheet_pins(planar: _t.Any, law: _t.Any, seats: _t.Sequence[_t.Any],
               skip: _t.Container[int]) -> dict[int, tuple[_t.Any, float, str]]:
    """``vertex -> (its seat, y_k, ref)`` over every graded level's faces
    whose group has a seat (module doc), the vertices ``skip`` left out (an
    airside vertex, a stage-1 constant, a vertex another pin holds) and
    every vertex a face of another kind carries -- a road, a lot: it keeps
    its own law (a road is level across and benches into the sheet's
    bank, spec §6), the sheet's own vertices beside it hold the sheet."""
    from .pads import rigid_roles
    from ..geom.terrain_deck import UNDER_M
    from ..model.planar import SHEET_KIND, SHEET_SUFFIX, face_vertex_set, is_bank_ref
    lands = getattr(planar.registries, "landings", None) or {}
    recs = {ref + SHEET_SUFFIX: rec for ref, rec in lands.items()
            if rec.get("kind") == SHEET_KIND}
    if not recs:
        return {}
    by_gid = {int(s.gid): s for s in seats}
    rigid = frozenset(rigid_roles(law))
    grade = float(law.tables.emit.within_shape.pad_slope_max)

    def own(v: int) -> bool:
        # a vertex a flat pad of the group shares (a ramp's landing, 15f
        # (1)) is the pad's: its plane holds it, the sheet meets it
        fs = [planar.faces[q] for q in planar.vertices[v].incident_faces]
        return v not in skip and v not in out and all(f.role in rigid for f in fs) and all(
            str(f.ref) in recs or is_bank_ref(str(f.ref)) for f in fs)
    out: dict[int, tuple[_t.Any, float, str]] = {}
    drawn: dict[int, tuple[list, dict[int, float]]] = {}
    for f in sorted(planar.faces.values(), key=lambda f: f.id):
        rec = recs.get(str(f.ref))
        s = by_gid.get(int(rec["gid"])) if rec is not None else None
        if s is None:
            continue
        yj = _root_yk(s, str(rec["block"]))
        yj = float(rec["y_join"]) if yj is None else yj
        vs = sorted(face_vertex_set(planar, f))
        xy = np.array([planar.vertices[v].xy for v in vs], dtype=float)
        # a RAMP (15f (1)) runs down to its lower level, never clamped up
        fl = rec.get("y_floor")
        lo = yj if fl is None else yj - (float(rec["y_join"]) - float(fl))
        y = np.maximum(rec["grid"].at(xy[:, 0], xy[:, 1]), lo) - UNDER_M
        faces, at = drawn.setdefault(int(s.gid), ([], {}))
        faces.append((f, rec["grid"], lo))
        for v, z in zip(vs, y, strict=True):
            if own(v):
                out[v] = (s, float(z), str(f.ref))
                at[v] = float(z)
            else:
                at.setdefault(v, float(z))      # (another law's: read at the sheet)
    for faces, at in drawn.values():
        _under(planar, faces, at, out, grade)
        out.update((v, (out[v][0], z, out[v][2])) for v, z in at.items() if v in out)
    return {v: (s, round(z, 3), ref) for v, (s, z, ref) in out.items()}
