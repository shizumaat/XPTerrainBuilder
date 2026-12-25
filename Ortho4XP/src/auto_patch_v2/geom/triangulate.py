"""ONE TRIANGULATION OF ONE FACE (owner RULINGS 2026-09-11x (4)).

The one shape routine three readers share, so none keeps a copy:

* ``solve/rows._face_triangles`` — the domain the cotangent Laplacian is
  assembled on (the map's own rings);
* ``constraints/foot_rows._FaceIndex`` — which triangle of a face a
  foot stands in (the PRECEDENCE VIEW's rings, which are the map's rings
  after the senior role has clipped them);
* ``O4_Qt_Preview3D_Shapes.triangulate`` — the patch editor's 3D preview
  (a patch surface's node ids).

The readers feed it different coordinates on purpose; the SHAPE question
is the same one, and it is answered here once.

Issue #752: the routine was an UNconstrained Delaunay of the ring and
hole vertices kept by triangle centroid, which on a concave face both
dropped area (a triangle whose centroid fell outside) and covered ground
outside the face (a kept triangle crossing the ring) — up to 66 % of a
face's area lost on the sweep captures.  It is now GEOS's CONSTRAINED
Delaunay, which keeps every ring edge, so the triangles cover the face
exactly.
"""
from __future__ import annotations

import typing as _t

import numpy as np

__all__ = ["carried_by", "face_triangles", "stage_surface", "surface_at"]

XY = tuple[float, float]


def face_triangles(xy: _t.Mapping[int, XY], ring: _t.Sequence[int],
                   holes: _t.Sequence[_t.Sequence[int]] = ()
                   ) -> list[tuple[int, int, int]]:
    """A triangulation of one face that covers it exactly: the
    constrained Delaunay triangulation (GEOS, via shapely) of the
    exterior ring minus its holes, every ring edge kept.

    ``xy`` maps a vertex id to its plan point; ``ring`` is the exterior
    ring's vertex ids and ``holes`` its interior rings'.  Returns
    ``(a, b, c)`` vertex ids, orientation unspecified.

    ONLY INPUT VERTEX IDS: a constrained triangulation of a valid polygon
    adds no Steiner point, and each triangle corner is mapped back to its
    id by its exact input coordinate; a corner that is no input vertex (a
    crossing point ``make_valid`` minted on a self-crossing ring) drops
    that triangle rather than invent an id.

    An INVALID face (a hole sharing an edge with the ring — a nested face —
    or a self-touching ring) is rebuilt as the ring minus the union of the
    holes.  Empty where there is no triangle to give (fewer than three
    distinct vertices, a degenerate ring, a polygon GEOS refuses) — never
    an exception.
    """
    import shapely
    from shapely.geometry import Polygon

    def pts(ids: _t.Sequence[int]) -> list[XY]:
        return [xy[v] for v in ids if v in xy]

    lut = {xy[v]: v for r in (ring, *holes) for v in r if v in xy}
    if len(lut) < 3:
        return []
    try:
        hole_rings = [pts(h) for h in holes if len(pts(h)) >= 3]
        poly = Polygon(pts(ring), hole_rings)
        if not poly.is_valid:
            poly = shapely.make_valid(Polygon(pts(ring)))
            if hole_rings:
                poly = poly.difference(shapely.union_all(
                    [shapely.make_valid(Polygon(h)) for h in hole_rings]))
        if poly.is_empty:
            return []
        tris = shapely.constrained_delaunay_triangles(poly)
    except (shapely.errors.GEOSException, ValueError):
        return []
    out: list[tuple[int, int, int]] = []
    for t in shapely.get_parts(tris):
        corners = [lut.get(c) for c in t.exterior.coords[:3]]
        if None not in corners and len(set(corners)) == 3:
            out.append((corners[0], corners[1], corners[2]))  # type: ignore[arg-type]
    return out


def stage_surface(stage1, pts, airside: _t.Collection[str] = (),
                  weld_m: float = 0.0) -> np.ndarray:
    """Stage 1's solved surface (:func:`surface_at`; its pins, then its answer)
    at frame points ``pts``: the level of an airside vertex the full map alone
    carries.  ``stage1``: ``pipeline/stage_one_map.StageOne``, duck-typed.
    With ``airside`` roles a face of any other role says nothing (its pins are
    groundside's: KPHX, an apron corner filled in 2.95 m down on a low pad), and a
    point off the levelled faces but within ``weld_m`` of an airside face's edge
    IS on that edge (each map snaps the points it nodes
    an edge at to the lattice, so one map's fall just outside the other's) and
    takes the edge's level at its foot."""
    z = np.full(len(stage1.pm.vertices), np.nan)
    for v, h in (*((p.v, p.z) for p in stage1.cs.pins), *stage1.solved.items()):
        z[v] = h
    xy = np.reshape(list(pts), (-1, 2))
    out, role = surface_at(stage1.pm, z, *xy.T)
    if airside:
        out[~np.isin(role.astype(str), list(airside))] = np.nan
    off = np.flatnonzero(np.isnan(out))
    if len(off) and airside:
        import shapely
        rings = [list(stage1.pm.ring_vertices(r)) for f in stage1.pm.faces.values()
                 if f.role in airside for r in (f.ring, *f.holes)]
        ends = np.array([e for r in rings for e in zip(r, r[1:] + r[:1], strict=True)
                         if not np.isnan(z[list(e)]).any()], int).reshape(-1, 2)
        lines = shapely.linestrings(np.reshape(
            [[stage1.pm.vertices[v].xy for v in e] for e in ends.tolist()], (-1, 2, 2)))
        at = shapely.points(xy[off])
        i, k = shapely.STRtree(lines).query_nearest(at, max_distance=weld_m, all_matches=False)
        t = shapely.line_locate_point(lines[k], at[i], normalized=True)
        out[off[i]] = z[ends[k, 0]] * (1.0 - t) + z[ends[k, 1]] * t
    return out


def surface_at(pm, z, xs, ys) -> tuple[np.ndarray, np.ndarray]:
    """``(zs, roles)`` of the solved surface at frame points ``(xs, ys)``:
    linear over the map face holding each point (:func:`carried_by`); ``nan`` /
    ``""`` off every face (outside the patch)."""
    n = len(np.asarray(xs, float))
    out, role = np.full(n, np.nan), np.full(n, "", dtype=object)
    at, T, W, roles = carried_by(pm, xs, ys)
    if len(at):
        Z = np.array([[float(z[int(v)]) for v in t] for t in T], float)
        out[at], role[at] = (W * Z).sum(1), roles
    return out, role


def carried_by(pm, xs, ys) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """``(which points, their triangles' vertex ids (m, 3), the weights of those
    (m, 3), the face roles)`` of the frame points ``(xs, ys)`` a face of the map
    holds, each face triangulated on its own ring (:func:`face_triangles`, the
    mesh's way).  Only the faces whose box meets the points' box are."""
    import shapely
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    none = np.empty(0, int), np.empty((0, 3), int), np.empty((0, 3)), np.empty(0, object)
    if not len(xs):
        return none
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    xy = {v: vx.xy for v, vx in pm.vertices.items()}
    tri, rl = [], []
    for f in pm.faces.values():
        ring = list(pm.ring_vertices(f.ring))
        if len(ring) < 3:
            continue
        fx = [xy[v][0] for v in ring]
        fy = [xy[v][1] for v in ring]
        if max(fx) < x0 or min(fx) > x1 or max(fy) < y0 or min(fy) > y1:
            continue
        for t in face_triangles(xy, ring, [list(pm.ring_vertices(h)) for h in f.holes]):
            tri.append(t)
            rl.append(str(f.role))
    if not tri:
        return none
    T = np.asarray(tri, int)
    P = np.array([[xy[int(v)] for v in t] for t in T], float)        # (k, 3, 2)
    boxes = shapely.box(P[:, :, 0].min(1), P[:, :, 1].min(1), P[:, :, 0].max(1),
                        P[:, :, 1].max(1))
    pi, ti = shapely.STRtree(boxes).query(shapely.points(xs, ys), predicate="intersects")
    a, b, c = P[ti, 0], P[ti, 1], P[ti, 2]
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(det) > 1e-12
    det = np.where(ok, det, 1.0)
    px, py = xs[pi], ys[pi]
    w1 = ((b[:, 1] - c[:, 1]) * (px - c[:, 0]) + (c[:, 0] - b[:, 0]) * (py - c[:, 1])) / det
    w2 = ((c[:, 1] - a[:, 1]) * (px - c[:, 0]) + (a[:, 0] - c[:, 0]) * (py - c[:, 1])) / det
    w3 = 1.0 - w1 - w2
    inside = ok & (w1 >= -1e-9) & (w2 >= -1e-9) & (w3 >= -1e-9)
    pi, ti, w1, w2, w3 = pi[inside], ti[inside], w1[inside], w2[inside], w3[inside]
    first = np.unique(pi, return_index=True)[1]
    ti = ti[first]
    return (pi[first], T[ti], np.column_stack([w1, w2, w3])[first],
            np.asarray(rl, dtype=object)[ti])
