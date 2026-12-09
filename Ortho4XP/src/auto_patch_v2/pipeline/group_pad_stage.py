"""THE GROUPS' OWN PADS, THE LAST OF THE LAST STAGES (G3b; spec
``beta12-g3-review-20261208`` §4 R1-R4; owner RULINGS 2026-12-08o/p/q,
12-05 "the solved height is final", 2026-08-14 "the pad's own ground").

A G3b pad (``classify/group_pad_mint``: a seated group's root contact
footprint, ref ``gpad:<gid>:<k>``) is in neither the base map nor the base
solve nor any earlier last stage (``stage_one_map.gap_free``,
:func:`without_pads`).  After the car lots, every level standing is a
constant, and here:

- THE CUT (R2, :func:`group_pad_cut`, ``classify/group_pad_cut``): each pad
  cut against every face of the solved map grown by the §52 stand-off;
- THE LEVEL (R3, :func:`group_pad_levels`): ONE value per group, its seat
  ``z0`` READ ONCE on the standing surface before the pads are laid, by
  the publication rule the group already has (``constraints/group_seat.
  published`` over the solved levels as the graded surface rounds them);
  each part flat at ``z0 + y``, ``y`` its group's root level.  No row
  couples a pad to anything and nothing is solved: the pads are laid into
  the final map as faces of their own (they share no vertex with a
  standing face), their vertices at that level.  Publication hands out
  the same ``z0`` (``PlanarMap.group_pads``) and reads every other seat
  blind to the pads (``constraints/group_publish.SolvedReader``);
- THE RECORD (R4): ``PlanarMap.group_pads``, one record per face, and the
  group's ``seat.pads`` in the rebake plan;
- ON HELD GROUNDSIDE GROUND (owner 2026-12-09T00:58Z): a HOSTED part (the
  cut's ``hosts``: inside a car park or groundside pavement) is laid inside
  its host at the same level, the host welding to its rim across a collar
  of the host's own role within the host's cap (``pipeline/
  group_pad_weld``); its record carries the weld.

Nothing standing moves BY CONSTRUCTION: every vertex of the map before
the stage keeps its id and its level.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import statistics
import time
import typing as _t
from types import SimpleNamespace

from ..law import Law
from ..model.planar import Edge, EdgeKind, Face, Vertex, group_pad_gid, is_group_pad_ref

__all__ = ["pad_cells", "without_pads", "group_pad_cut", "group_pad_levels",
           "run_group_pads"]


def pad_cells(cl) -> list:
    """The G3b pad cells of ``cl``."""
    return [c for c in cl.cells if is_group_pad_ref(c.ref)]


def without_pads(cl):
    """``cl`` without its G3b pad cells (``cl`` itself when it has none)."""
    if not pad_cells(cl):
        return cl
    return _dc.replace(cl, cells=tuple(c for c in cl.cells if not is_group_pad_ref(c.ref)))


def group_pad_cut(cl, pm_base, law: Law, rules, extra: _t.Sequence = ()
                  ) -> tuple[_t.Any, dict]:
    """``cl`` with every G3b pad cut against the solved map ``pm_base``
    (R2, ``classify/group_pad_cut.cut_group_pads``); the report carries
    the cut's wall seconds."""
    from ..classify.group_pad_cut import cut_group_pads
    t0 = time.perf_counter()
    cl_cut, rep = cut_group_pads(cl, pm_base, law, rules, extra)
    rep["wall_s"] = round(time.perf_counter() - t0, 2)
    return cl_cut, rep


def _surface(pm, z: _t.Sequence[float], law: Law) -> SimpleNamespace:
    """The solved levels as the graded surface rounds them
    (``emit/graded.graded_surface``): what publication reads."""
    from ..emit.graded import z_decimals
    dp = z_decimals(law)
    return SimpleNamespace(vertices=tuple(SimpleNamespace(id=int(v), z=round(float(z[v]), dp))
                                          for v in pm.vertices))


def _seats(pm, z, law: Law, airport, seat_report, gids: _t.Collection[int]) -> dict[int, float]:
    """``gid -> z0`` of ``gids``, read on the standing surface by the rule
    each seat already has (R3)."""
    from ..constraints.group_seat import published
    rows = [r for r in (seat_report or {}).get("seats") or () if int(r["gid"]) in gids]
    got = published(rows, _surface(pm, z, law), planar=pm, law=law, airport=airport)
    return {int(r["gid"]): float(r["z0"]) for r in got if r.get("z0") is not None}


def _root_y(airport) -> dict[int, float]:
    return {int(r.gid): float(lv.y) for r in getattr(airport, "group_records", None) or ()
            for lv in r.levels if lv.kind == "root"}


def _sits_at(airport, gid: int, part, root: float) -> float:
    """A WELDED pad's ``y``: where its group's records come down on it --
    the median ``y`` of the group's contacts inside ``part`` (a building
    whose base stands 0.09 m over its root level sits 0.09 m over a pad at
    the root level, lane lb12g3c); ``root`` when none is."""
    import statistics

    from shapely.geometry import Point
    to_xy = airport.frame.transformers()[0]
    ys = [float(c[2]) for r in getattr(airport, "group_records", None) or ()
          if int(r.gid) == gid for c in getattr(r, "contacts", None) or ()
          if part.contains(Point(*to_xy(c[1], c[0])))]
    return statistics.median(ys) if ys else root


def _rings(poly, ident: float) -> list[list[tuple[float, float]]]:
    """``poly``'s exterior (counter-clockwise) and holes (clockwise), each
    point at least ``ident`` from the last; a ring left under three points
    is dropped (an exterior: the whole polygon)."""
    from shapely.geometry.polygon import orient
    p = orient(poly.simplify(ident, preserve_topology=True), sign=1.0)
    out = []
    for k, ring in enumerate([p.exterior, *p.interiors]):
        pts: list[tuple[float, float]] = []
        for x, y in list(ring.coords)[:-1]:
            if not pts or (x - pts[-1][0]) ** 2 + (y - pts[-1][1]) ** 2 >= ident * ident:
                pts.append((float(x), float(y)))
        while len(pts) > 1 and (pts[0][0] - pts[-1][0]) ** 2 + (pts[0][1] - pts[-1][1]) ** 2 \
                < ident * ident:
            pts.pop()
        if len(pts) < 3:
            if k == 0:
                return []
            continue
        out.append(pts)
    return out


def _lay(pm, polys: _t.Sequence[tuple[str, _t.Any]], airport, law: Law
         ) -> tuple[_t.Any, dict[str, tuple[int, list[int]]]]:
    """``pm`` with each ``(ref, polygon)`` laid as a face of its own (new
    vertex, edge and face ids after the map's; every edge's other side
    outside the map): ``(map, {ref: (face id, vertex ids)})``."""
    from ..law.tables import role_side
    to_ll = airport.frame.transformers()[1]
    ident = float(law.tables.emit.identity.min_distinct_spacing_m)
    side = role_side(law, "building")
    verts, edges, faces = dict(pm.vertices), dict(pm.edges), dict(pm.faces)
    keys = {v.key for v in verts.values()}
    nv = max(verts, default=-1) + 1
    ne = max(edges, default=-1) + 1
    nf = max(faces, default=-1) + 1
    laid: dict[str, tuple[int, list[int]]] = {}
    for ref, poly in polys:
        rings = _rings(poly, ident)
        new_keys = [airport.frame.key(*to_ll(x, y)) for r in rings for x, y in r]
        if not rings or len(set(new_keys)) < len(new_keys) or keys & set(new_keys):
            continue
        fid, cycles, vids = nf, [], []
        nf += 1
        it = iter(new_keys)
        for ring in rings:
            ids = []
            for x, y in ring:
                k = next(it)
                dz = airport.dem.z(x, y)
                verts[nv] = Vertex(nv, (x, y), k, float(dz) if dz == dz else None, (fid,))
                keys.add(k)
                ids.append(nv)
                nv += 1
            cyc = []
            for a, b in zip(ids, ids[1:] + ids[:1], strict=True):
                # left of a -> b is the face (rings oriented by ``_rings``)
                edges[ne] = Edge(ne, min(a, b), max(a, b), fid if a < b else None,
                                 None if a < b else fid, EdgeKind.BOUNDARY)
                cyc.append(ne)
                ne += 1
            cycles.append(tuple(cyc))
            vids += ids
        faces[fid] = Face(fid, "building", ref, cycles[0], tuple(cycles[1:]), side=side)
        laid[ref] = (fid, vids)
    return _dc.replace(pm, vertices=verts, edges=edges, faces=faces), laid


def _dem_mean(poly, airport, n: int = 8) -> "float | None":
    """The DEM's mean over the pad: its vertices and an ``n`` x ``n`` grid
    of points inside."""
    import numpy as np
    from shapely.geometry import Point
    x0, y0, x1, y1 = poly.bounds
    pts = list(poly.exterior.coords)[:-1]
    pts += [(x, y) for x in np.linspace(x0, x1, n) for y in np.linspace(y0, y1, n)
            if poly.contains(Point(x, y))]
    zs = [float(airport.dem.z(x, y)) for x, y in pts]
    zs = [q for q in zs if q == q]
    return round(statistics.fmean(zs), 3) if zs else None


def _rim(pm_pre, z_pre, law: Law, airport, poly, level: float) -> tuple[float, tuple]:
    """The largest step from the pad's level to the ground at its rim (the
    standing surface, the DEM off it: ``group_publish.SolvedReader``):
    ``(step, (lat, lon, ground))``."""
    from ..constraints.group_publish import SolvedReader
    read = SolvedReader(pm_pre, law, _surface(pm_pre, z_pre, law), airport)
    to_ll = airport.frame.transformers()[1]
    best, site = 0.0, ()
    for ring in [poly.exterior, *poly.interiors]:
        for x, y in list(ring.coords)[:-1]:
            la, lo = to_ll(x, y)
            g = read.at(la, lo)[0]
            if g is not None and abs(level - g) > abs(best):
                best, site = level - g, (round(la, 7), round(lo, 7), round(g, 3))
    return round(best, 3), site


def group_pad_levels(cl_cut, pm, z: _t.Sequence[float], airport, law: Law, seat_report,
                     out: _t.Callable[[str], None] = print,
                     hosts: _t.Mapping[str, int] | None = None
                     ) -> tuple[_t.Any, tuple[float, ...], dict]:
    """R3/R4 (module doc): the cut G3b pads of ``cl_cut`` laid into the
    solved map ``pm`` (levels ``z``) at ``z0 + y``.  ``(map, levels,
    report)``; every level of ``z`` stands, the pads' vertices follow.
    ``hosts`` (the cut's ``hosts``: ref -> host face id): the HOSTED parts,
    laid inside their host and welded to it (``pipeline/group_pad_weld``)."""
    from shapely.geometry import Polygon

    from .group_pad_weld import weld_pads
    hosts = dict(hosts or {})
    cells = pad_cells(cl_cut)
    gids = {group_pad_gid(c.ref) for c in cells}
    z0 = _seats(pm, z, law, airport, seat_report, gids)
    root = _root_y(airport)
    todo, no_seat = [], set()
    for c in cells:
        g = group_pad_gid(c.ref)
        if g not in z0 or g not in root:
            no_seat.add(g)
            continue
        todo.append((c.ref, Polygon(c.ring, c.holes), g))
    hosted = [(r, p, g) for r, p, g in todo if r in hosts]
    todo = [(r, p, g) for r, p, g in todo if r not in hosts]
    pm2, laid = _lay(pm, [(r, p) for r, p, _g in todo], airport, law)
    zz = list(z) + [0.0] * (len(pm2.vertices) - len(z))
    sit = {r: _sits_at(airport, g, p, root[g]) for r, p, g in hosted}
    pm2, zz, welds, wrep = weld_pads(
        pm2, zz, [(r, p, round(z0[g] + sit[r], 3), hosts[r], g) for r, p, g in hosted],
        airport, law)
    recs = []
    for ref, poly, g in hosted:
        wd = welds.get(ref)
        if wd is None:
            continue
        core = wd.pop("poly")
        recs.append({"ref": ref, "gid": g, "z0": z0[g], "y": sit[ref],
                     "level": round(z0[g] + sit[ref], 3), "dem_mean": _dem_mean(core, airport),
                     "rim_step": 0.0, "rim_site": [], **wd})
    for ref, poly, g in todo:
        if ref not in laid:
            continue
        fid, vids = laid[ref]
        level = round(z0[g] + root[g], 3)
        for v in vids:
            zz[v] = level
        step, site = _rim(pm, z, law, airport, poly, level)
        recs.append({"ref": ref, "gid": g, "face": fid, "z0": z0[g], "y": root[g],
                     "level": level, "m2": round(poly.area, 1),
                     "dem_mean": _dem_mean(poly, airport), "rim_step": step,
                     "rim_site": list(site)})
    pm2 = _dc.replace(pm2, group_pads=tuple(recs))
    rep = {"pads": len(recs), "groups": len({r["gid"] for r in recs}),
           "m2": round(sum(r["m2"] for r in recs), 1), "no_seat": sorted(no_seat),
           "not_laid": sorted(r for r, _p, _g in todo if r not in laid),
           "rim_over_0.5": sum(1 for r in recs if abs(r["rim_step"]) > 0.5),
           "welded": wrep}
    worst = max(recs, key=lambda r: abs(r["rim_step"]), default=None)
    out(f"LAST STAGE group pads (G3b, beta12-g3-review §4): {rep['pads']} pad(s) for "
        f"{rep['groups']} group(s), {rep['m2']} m2; no seat {len(no_seat)}, not laid "
        f"{len(rep['not_laid'])}; rim step > 0.5 m {rep['rim_over_0.5']}"
        + (f" (worst {worst['rim_step']:+.2f} m {worst['ref']} at "
           f"{worst['rim_site'][0]},{worst['rim_site'][1]})"
           if worst and worst['rim_site'] else ""))
    out(f"LAST STAGE group pads on held groundside ground (welded): {wrep['laid']} of "
        f"{wrep['in']} laid in {wrep['hosts']}; refused {wrep['refused']}; collar grade max "
        f"{wrep['grade_max']}, weld step max {wrep['step_max']} m, collar max "
        f"{wrep['w_max']} m, host move max {wrep['host_move_max']} m")
    return pm2, tuple(zz), rep


def run_group_pads(pads: _t.Sequence, cl_final, pm, sol, airport, law: Law, seat_report,
                   rules=None, out: _t.Callable[[str], None] = print
                   ) -> tuple[_t.Any, _t.Any, _t.Any, dict]:
    """THE STAGE (module doc) after every other: ``pads`` (the G3b cells the
    caller kept out of every earlier map) cut against ``pm`` (the final
    solved map, levels ``sol.z``) and laid at their groups' seats.
    ``(map, solution, classification, report)``; the classification is
    ``cl_final`` with the cut pads appended."""
    from .late_stage import with_cells
    if not pads:
        return pm, sol, cl_final, {}
    cut, crep = group_pad_cut(with_cells(without_pads(cl_final), pads), pm, law, rules)
    out(f"LAST STAGE group pads cut (R2): "
        f"{ {k: v for k, v in crep.items() if k not in ('sites', 'hosts')} }")
    pm2, z2, lrep = group_pad_levels(cut, pm, sol.z, airport, law, seat_report, out,
                                     hosts=crep.get("hosts"))
    # a cut pad the stage did not lay (no seat, a refused weld) is no cell
    laid = {r["ref"] for r in pm2.group_pads}
    cut = _dc.replace(cut, cells=tuple(c for c in cut.cells
                                       if not is_group_pad_ref(c.ref) or c.ref in laid))
    return pm2, _dc.replace(sol, z=z2), cut, {"cut": crep, "levels": lrep}
