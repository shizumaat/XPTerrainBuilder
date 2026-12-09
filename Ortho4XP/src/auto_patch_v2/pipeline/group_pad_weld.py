"""THE G3b PADS ON HELD GROUNDSIDE GROUND, WELDED TO THEIR HOST (owner
2026-12-09T00:58Z: "Pads in a car park or groundside pavement seem like they
would be the simplest, since the surrounding pavement has a lot more
flexibility to weld to the pad edges without violating grade"; RULINGS
2026-12-08o (3) "where the pad touches pavement ... it obeys the pavement and
grade laws"; spec ``beta12-g3-review-20261208`` §7 Q3).

A HOSTED part (``classify/group_pad_cut``: a group's root pad inside a solved
face of a ``[building_pad] held_host_roles`` role) is laid INSIDE its host,
after every other stage, as two faces and one hole:

- THE PAD, flat at its group's level ``z0 + y`` (``group_pad_stage``, R3);
- THE COLLAR around it, a face of the HOST'S OWN role, from the pad's rim
  to a ring ``w`` out whose nodes stand ON the host's solved surface (read
  on the host's own triangulation, ``constraints/face_index``): the host
  meets the pad's edge across it.  ``w`` starts at the stand-off and widens
  until every collar triangle's plane is within the host's own cap
  (``precedence.view`` caps: the yielded longitudinal cap of that face);
  the pad shrinks to keep the collar inside the host;
- THE HOST, its rings untouched, with the collar's outer ring as one more
  hole.

Nothing standing moves BY CONSTRUCTION: no vertex of the map before the
stage changes its level; the host's surface changes only by the hole
(its new nodes are on its old surface: ``host_move`` reports how far a
re-triangulated host triangle stands off the old surface at its centre).
A part whose collar finds no room in the host (``weld_room``), no grade
within the cap (``weld_grade``), or a host triangle the collar's hole
re-draws steeper than both the host's cap and the steepest old triangle
under it (``host_grade``) is not laid and counted.

Seats are read BLIND to all of it (``constraints/group_publish.SolvedReader``
drops the pads, the collars and the collars' holes in their hosts:
``weld_hole`` of each record), so no group's seat moves.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

from ..law import Law
from ..model.planar import Edge, EdgeKind, Face, Vertex

__all__ = ["WELD_SUFFIX", "weld_pads"]

#: the collar's ref: its pad's ref + this (a G3b ref, read blind by the seats)
WELD_SUFFIX = ":weld"
#: collar widenings tried before ``weld_grade``
TRIES = 5


def _plane_grade(p: _t.Sequence[tuple[float, float, float]]) -> float:
    """The gradient magnitude of the plane through three points (0 for a
    degenerate triangle: it has no plane to judge)."""
    (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = p
    ax, ay, az = x1 - x0, y1 - y0, z1 - z0
    bx, by, bz = x2 - x0, y2 - y0, z2 - z0
    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    return 0.0 if abs(nz) < 1e-9 else math.hypot(nx, ny) / abs(nz)


def _ring_points(poly, spacing: float, ident: float) -> list[tuple[float, float]]:
    """``poly``'s exterior counter-clockwise, a node at least every
    ``spacing`` (so the collar's outer ring follows the host's surface) and
    no two within ``ident``."""
    from shapely.geometry.polygon import orient
    ring = orient(poly, sign=1.0).exterior.segmentize(max(spacing, 2.0 * ident))
    pts: list[tuple[float, float]] = []
    for x, y in list(ring.coords)[:-1]:
        if not pts or math.hypot(x - pts[-1][0], y - pts[-1][1]) >= ident:
            pts.append((float(x), float(y)))
    while len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < ident:
        pts.pop()
    return pts


def _largest(geom):
    """The largest polygon part of ``geom``, holes filled (``None``: none)."""
    from shapely.geometry import Polygon

    from ..classify.evidence import polygon_parts
    parts = polygon_parts(geom)
    return Polygon(max(parts, key=lambda p: p.area).exterior) if parts else None


class _Host:
    """One host face: its polygon, cap, the surface reader and the room
    the collars laid in it so far leave."""

    def __init__(self, fid: int, vw, read: _t.Callable, grow: float) -> None:
        from shapely.geometry import Polygon
        xy = vw.xy
        self.fid = fid
        self.ring = list(vw.rings[fid])
        self.holes = [list(h) for h in vw.holes[fid]]
        poly = Polygon([xy[v] for v in self.ring],
                       [[xy[v] for v in h] for h in self.holes if len(h) >= 3]).buffer(0.0)
        self.cap = float((vw.caps.get(fid) or (0.0,))[0] or 0.0)
        self.room = poly.buffer(-grow, join_style="mitre", mitre_limit=2.0)
        self.read = read


def _collar(part, level: float, host: _Host, grow: float, floor: float,
            ident: float) -> tuple[dict | None, str]:
    """THE COLLAR (module doc): ``({"pad", "outer", "out_z", "w", "grade",
    "step", ...}, "")`` or ``(None, the refusal)``."""
    from ..geom.triangulate import face_triangles
    from .group_pad_stage import _rings
    w = grow
    for _ in range(TRIES):
        core = _largest(part.intersection(host.room.buffer(-w, join_style="mitre",
                                                           mitre_limit=2.0)))
        if core is None or core.area < floor:
            return None, "weld_room"
        outer = _largest(core.buffer(w, join_style="mitre", mitre_limit=2.0)
                         .intersection(host.room))
        if outer is None:
            return None, "weld_room"
        pad = (_rings(core, ident) or [[]])[0]
        out = _ring_points(outer, w, ident)
        if len(pad) < 3 or len(out) < 3:
            return None, "weld_room"
        out_z = [host.read(p) for p in out]
        if any(q is None for q in out_z):
            return None, "weld_unread"
        xy = dict(enumerate(out + pad))
        zz = [*out_z, *([level] * len(pad))]
        tris = face_triangles(xy, list(range(len(out))),
                              [list(range(len(out), len(out) + len(pad)))])
        grade = max((_plane_grade([(*xy[a], zz[a]), (*xy[b], zz[b]), (*xy[c], zz[c])])
                     for a, b, c in tris), default=0.0)
        if tris and grade <= host.cap:
            under = [q for q in (host.read(p) for p in pad) if q is not None]
            return {"pad": pad, "outer": out, "out_z": out_z, "w": round(w, 2),
                    "grade": round(grade, 4),
                    "step": round(max((abs(level - q) for q in under), default=0.0), 3),
                    "core": core, "outer_poly": outer}, ""
        w *= max(1.25, grade / host.cap if host.cap > 0 else 2.0)
    return None, "weld_grade"


def _host_change(host: _Host, xy: _t.Mapping[int, tuple[float, float]], z: _t.Sequence[float],
                 hole: _t.Sequence[int]) -> tuple[float, float, float]:
    """The host re-triangulated with the collar's ring as one more hole:
    ``(old steepest plane, new steepest plane, largest move)`` over the
    triangles that touch the new hole -- the old over the old triangles
    under them, so a host's steep plane elsewhere (a declared terrace) never
    excuses a new one here (``move``: the new plane against the old surface
    at the triangle's centre)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from ..geom.triangulate import face_triangles
    new = set(hole)

    def steepest(tris) -> float:
        return max((_plane_grade([(*xy[a], z[a]), (*xy[b], z[b]), (*xy[c], z[c])])
                    for a, b, c in tris), default=0.0)
    tris = [t for t in face_triangles(xy, host.ring, [*host.holes, list(hole)]) if new & set(t)]
    under = unary_union([Polygon([xy[v] for v in t]).buffer(0.0) for t in tris])
    old = steepest([t for t in face_triangles(xy, host.ring, host.holes)
                    if Polygon([xy[v] for v in t]).buffer(0.0).intersection(under).area > 0.0])
    move = 0.0
    for a, b, c in tris:
        was = host.read(((xy[a][0] + xy[b][0] + xy[c][0]) / 3.0,
                         (xy[a][1] + xy[b][1] + xy[c][1]) / 3.0))
        if was is not None:
            move = max(move, abs((z[a] + z[b] + z[c]) / 3.0 - was))
    return old, steepest(tris), move


def _count(rep: dict, why: str, ref: str) -> None:
    rep["refused"][why] = rep["refused"].get(why, 0) + 1
    sites = rep["sites"].setdefault(why, [])
    if len(sites) < 12:
        sites.append(ref)


def weld_pads(pm, z: _t.Sequence[float], items: _t.Sequence[tuple], airport, law: Law
              ) -> tuple[_t.Any, list[float], dict[str, dict], dict]:
    """Each HOSTED part ``(ref, polygon, level, host face id)`` of ``items``
    laid inside its host (module doc) into ``pm`` (levels ``z``):
    ``(map, levels, {ref: its weld record}, report)``.  Every level of
    ``z`` stands; the new vertices follow it."""
    from ..constraints.face_index import FaceIndex
    from ..constraints.precedence import view
    from ..law.tables import gap_standoff_m, role_side
    grow = gap_standoff_m(law)
    floor = float(law.tables.structures.building_pad.min_area_m2)
    ident = float(law.tables.emit.identity.min_distinct_spacing_m)
    vw = view(pm, law)
    fi = FaceIndex(pm, law)

    def read(p):
        t = fi.terms_at(p)
        tot = sum(w for _v, w in t or ())
        return sum(w * float(z[v]) for v, w in t) / tot if t and tot > 0.0 else None
    hosts: dict[int, _Host] = {}
    verts, edges, faces = dict(pm.vertices), dict(pm.edges), dict(pm.faces)
    keys = {v.key for v in verts.values()}
    zz = list(z)
    nv = max(verts, default=-1) + 1
    ne = max(edges, default=-1) + 1
    nf = max(faces, default=-1) + 1
    to_ll = airport.frame.transformers()[1]
    pad_side = role_side(law, "building")
    rep: dict[str, _t.Any] = {"in": len(items), "laid": 0, "refused": {}, "sites": {},
                              "grade_max": 0.0, "step_max": 0.0, "host_move_max": 0.0,
                              "w_max": 0.0, "hosts": {}}
    out: dict[str, dict] = {}

    def cycle(vids: list[int], left: int, right: int) -> tuple[int, ...]:
        """New edges round ``vids`` (counter-clockwise: ``left`` inside)."""
        nonlocal ne
        cyc = []
        for a, b in zip(vids, vids[1:] + vids[:1], strict=True):
            edges[ne] = Edge(ne, min(a, b), max(a, b), left if a < b else right,
                             right if a < b else left, EdgeKind.BOUNDARY)
            cyc.append(ne)
            ne += 1
        return tuple(cyc)
    for ref, poly, level, hid in items:
        host = hosts.get(hid) or hosts.setdefault(hid, _Host(hid, vw, read, grow))
        got, why = _collar(poly, level, host, grow, floor, ident)
        if got is None:
            _count(rep, why, ref)
            continue
        pts = got["outer"] + got["pad"]
        new_keys = [airport.frame.key(*to_ll(x, y)) for x, y in pts]
        if len(set(new_keys)) < len(new_keys) or keys & set(new_keys):
            _count(rep, "weld_identity", ref)
            continue
        n_out = len(got["outer"])
        ids = list(range(nv, nv + len(pts)))
        z_new = [*got["out_z"], *([level] * len(got["pad"]))]
        old_g, new_g, move = _host_change(host, {**vw.xy, **dict(zip(ids, pts, strict=True))},
                                          [*zz, *z_new], ids[:n_out])
        if new_g > max(host.cap, old_g) + 1e-6:
            _count(rep, "host_grade", ref)
            continue
        cf, pf = nf, nf + 1
        nf += 2
        for k, (vid, (x, y)) in enumerate(zip(ids, pts, strict=True)):
            dz = airport.dem.z(x, y)
            verts[vid] = Vertex(vid, (x, y), new_keys[k], float(dz) if dz == dz else None,
                                (hid, cf) if k < n_out else (cf, pf))
            keys.add(new_keys[k])
        nv += len(ids)
        zz += z_new
        out_cyc = cycle(ids[:n_out], cf, hid)
        pad_cyc = cycle(ids[n_out:], pf, cf)
        hfac = faces[hid]
        weld_hole = tuple(reversed(out_cyc))
        faces[hid] = _dc.replace(hfac, holes=(*hfac.holes, weld_hole))
        faces[cf] = _dc.replace(hfac, id=cf, ref=f"{ref}{WELD_SUFFIX}", ring=out_cyc,
                                holes=(tuple(reversed(pad_cyc)),))
        faces[pf] = Face(pf, "building", ref, pad_cyc, (), side=pad_side)
        host.room = host.room.difference(got["outer_poly"].buffer(grow, join_style="mitre",
                                                                   mitre_limit=2.0))
        out[ref] = {"face": pf, "collar_face": cf, "host_face": hid, "host_ref": str(hfac.ref),
                    "host_role": hfac.role, "cap": round(host.cap, 4), "weld_w": got["w"],
                    "weld_grade": got["grade"], "weld_step": got["step"],
                    "host_grade_old": round(old_g, 4), "host_grade_new": round(new_g, 4),
                    "host_move": round(move, 3), "m2": round(got["core"].area, 1),
                    "poly": got["core"], "weld_hole": list(weld_hole)}
        rep["laid"] += 1
        rep["grade_max"] = max(rep["grade_max"], got["grade"])
        rep["step_max"] = max(rep["step_max"], got["step"])
        rep["host_move_max"] = max(rep["host_move_max"], round(move, 3))
        rep["w_max"] = max(rep["w_max"], got["w"])
        rep["hosts"][hfac.role] = rep["hosts"].get(hfac.role, 0) + 1
    return _dc.replace(pm, vertices=verts, edges=edges, faces=faces), zz, out, rep
