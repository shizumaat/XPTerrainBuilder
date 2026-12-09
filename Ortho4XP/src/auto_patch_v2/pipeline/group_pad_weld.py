"""THE G3b PADS ON HELD GROUNDSIDE GROUND, WELDED TO THEIR HOST (owner
2026-12-09T00:58Z: "Pads in a car park or groundside pavement seem like they
would be the simplest, since the surrounding pavement has a lot more
flexibility to weld to the pad edges without violating grade"; RULINGS
2026-12-08o (3) "where the pad touches pavement ... it obeys the pavement and
grade laws"; spec ``beta12-g3-review-20261208`` §7 Q3).

A HOSTED part (``classify/group_pad_cut``: a group's root pad inside a solved
face of a ``[building_pad] held_host_roles`` role) is laid INSIDE its host,
after every other stage, as two faces and one hole:

- THE PAD, flat at its group's level ``z0 + y``, ``y`` where its group's
  contacts on it come down (``group_pad_stage._sits_at``, R3);
- THE COLLAR around it, a face of the HOST'S OWN role, from the pad's rim
  to a ring ``w`` out whose nodes stand ON the host's solved surface (read
  on the host's own triangulation, ``constraints/face_index``): the host
  meets the pad's edge across it.  ``w`` starts at the stand-off and widens
  until every collar triangle's plane is within the host's own cap
  (``precedence.view`` caps: the yielded longitudinal cap of that face);
  the pad shrinks to keep the collar inside the host;
- THE HOST, its rings untouched, with the collar's outer ring as one more
  hole.

No vertex of the map before the stage changes its level.  The host's
surface changes by the hole alone, but a face is triangulated off its
rings, so the hole RE-PLANES every old host triangle it crosses -- in a
large lot or gap those are long, and ground well off the collar moves
(``host_move``: how far a re-drawn host triangle stands off the old
surface at its centre; ``tools/standing_movers.py --hosts`` samples it).
A part whose collar finds no room in the host (``weld_room``), no grade
within the cap (``weld_grade``), or a host triangle the collar's hole
re-draws steeper than both the host's cap and the steepest old triangle
under it (``host_grade``), or a collar or re-drawn host triangle that moves
the ground under ANOTHER group's contact or post past ``[building_pad]
held_weld_still_m`` (``weld_neighbour``: a host's old triangles can be
long, and re-planing one moves ground far off the collar) is not laid and
counted.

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
                    "tris": [tuple((*xy[v], zz[v]) for v in t) for t in tris],
                    "grade": round(grade, 4),
                    "step": round(max((abs(level - q) for q in under), default=0.0), 3),
                    "core": core, "outer_poly": outer}, ""
        w *= max(1.25, grade / host.cap if host.cap > 0 else 2.0)
    return None, "weld_grade"


def _host_change(host: _Host, xy: _t.Mapping[int, tuple[float, float]], z: _t.Sequence[float],
                 hole: _t.Sequence[int]) -> tuple[float, float, float, list]:
    """The host re-triangulated with the collar's ring as one more hole:
    ``(old steepest plane, new steepest plane, largest move, new triangles)``
    over the triangles the hole RE-DRAWS (every new triangle not in the old
    triangulation) -- the old over the old triangles under them, so a host's
    steep plane elsewhere (a declared terrace) never excuses a new one here
    (``move``: the new plane against the old surface at the triangle's
    centre; the triangles as ``(x, y, z)`` corners, ``weld_neighbour``)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from ..geom.triangulate import face_triangles

    def steepest(tris) -> float:
        return max((_plane_grade([(*xy[a], z[a]), (*xy[b], z[b]), (*xy[c], z[c])])
                    for a, b, c in tris), default=0.0)
    was = face_triangles(xy, host.ring, host.holes)
    kept = {frozenset(t) for t in was}
    tris = [t for t in face_triangles(xy, host.ring, [*host.holes, list(hole)])
            if frozenset(t) not in kept]
    under = unary_union([Polygon([xy[v] for v in t]).buffer(0.0) for t in tris])
    old = steepest([t for t in was
                    if Polygon([xy[v] for v in t]).buffer(0.0).intersection(under).area > 0.0])
    move = 0.0
    for a, b, c in tris:
        got = host.read(((xy[a][0] + xy[b][0] + xy[c][0]) / 3.0,
                         (xy[a][1] + xy[b][1] + xy[c][1]) / 3.0))
        if got is not None:
            move = max(move, abs((z[a] + z[b] + z[c]) / 3.0 - got))
    return old, steepest(tris), move, [tuple((*xy[v], z[v]) for v in t) for t in tris]


def _plane_at(tri, x: float, y: float) -> float | None:
    """The plane of ``tri`` (three ``(x, y, z)``) at ``(x, y)`` if the point
    is inside it, else ``None``."""
    (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri
    d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(d) < 1e-12:
        return None
    a = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / d
    b = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / d
    c = 1.0 - a - b
    eps = -1e-9
    return a * z0 + b * z1 + c * z2 if a >= eps and b >= eps and c >= eps else None


def _ground_points(airport) -> list[tuple[int, float, float]]:
    """Every group record's contacts and posts as ``(gid, x, y)``: the
    ground a weld must leave where it is (``weld_neighbour``)."""
    to_xy = airport.frame.transformers()[0]
    return [(int(r.gid), *to_xy(p[1], p[0]))
            for r in getattr(airport, "group_records", None) or ()
            for p in (*(getattr(r, "contacts", None) or ()), *(getattr(r, "posts", None) or ()))]


def _neighbour_move(tris: list, pts: list, gid: int, read: _t.Callable) -> float:
    """The largest move of the surface under another group's ground point
    (``_ground_points``) the new triangles ``tris`` re-plane: each new
    plane against the old surface ``read``."""
    if not tris:
        return 0.0
    xs = [c[0] for t in tris for c in t]
    ys = [c[1] for t in tris for c in t]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    worst = 0.0
    for g, x, y in pts:
        if g == gid or not (x0 <= x <= x1 and y0 <= y <= y1):
            continue
        for t in tris:
            q = _plane_at(t, x, y)
            if q is not None:
                was = read((x, y))
                if was is not None:
                    worst = max(worst, abs(q - was))
                break
    return worst


def _count(rep: dict, why: str, ref: str) -> None:
    rep["refused"][why] = rep["refused"].get(why, 0) + 1
    sites = rep["sites"].setdefault(why, [])
    if len(sites) < 12:
        sites.append(ref)


def weld_pads(pm, z: _t.Sequence[float], items: _t.Sequence[tuple], airport, law: Law
              ) -> tuple[_t.Any, list[float], dict[str, dict], dict]:
    """Each HOSTED part ``(ref, polygon, level, host face id, gid)`` of ``items``
    laid inside its host (module doc) into ``pm`` (levels ``z``):
    ``(map, levels, {ref: its weld record}, report)``.  Every level of
    ``z`` stands; the new vertices follow it."""
    from ..constraints.face_index import FaceIndex
    from ..constraints.precedence import view
    from ..law.tables import gap_standoff_m, role_side
    grow = gap_standoff_m(law)
    floor = float(law.tables.structures.building_pad.min_area_m2)
    still = float(law.tables.structures.building_pad.held_weld_still_m)
    ground = _ground_points(airport)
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
    xy_all = dict(vw.xy)
    for ref, poly, level, hid, gid in items:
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
        xy_new = dict(zip(ids, pts, strict=True))
        old_g, new_g, move, redrawn = _host_change(host, {**xy_all, **xy_new}, [*zz, *z_new],
                                                   ids[:n_out])
        if new_g > max(host.cap, old_g) + 1e-6:
            _count(rep, "host_grade", ref)
            continue
        if _neighbour_move([*redrawn, *got["tris"]], ground, gid, read) > still:
            _count(rep, "weld_neighbour", ref)
            continue
        xy_all.update(xy_new)
        host.holes.append(ids[:n_out])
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
