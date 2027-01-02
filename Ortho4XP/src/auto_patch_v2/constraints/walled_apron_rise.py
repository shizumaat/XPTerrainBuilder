"""THE WALLED APRON RISES TO THE DOOR (owner RULINGS 2026-12-09n, choice
B: "Move apron and let me review in sim at LDSP"; 12-09l Q3: the apron
inside the walls is FLAT and "needs to grade to the containing walls").

Between the stages, after the group seats (``constraints/group_seat``):
every airside pavement vertex of a group's wall-enclosed apron
(``airport/walled_apron``) the pre-solve gate admits (``_rises``: the door
more than ``floor_split_m`` over the pocket's DEM; the gate the cut,
``planar/walled_cut``, reads) -- runway family and pins excepted -- takes
the group's door level ``L = z0 + y_door``, never lowered.  Toward the pocket's OPEN
side the rise grades down at the steepest cap of the roles it moves: a
vertex takes ``min(L, z1(u) + s |v - u|)`` over every vertex ``u`` it
does not move that lies nearer the open boundary than the walled one
(a vertex across a wall bounds nothing: the wall is the step), so nothing
outside the pocket moves and no pair steepens past ``s``.  The locked
airside gives at most ``[design] level_give_m`` (docs/SEATING-CONTRACT.md, order
4): under a door higher than that a step is left, reported (``step``).  The levels
are handed to stage 2 as constants (``stage2_fixed``).
"""
from __future__ import annotations

import typing as _t

import numpy as np

from ..geom.exact import hypot_array
from ..law import Law
from ..law.tables import airside_stage_roles, role_cap
from ..model.planar import PlanarMap
from .precedence import view

__all__ = ["REPORT_KEY", "walled_apron_rise"]

#: the rewrite's report key (``pipeline/build._stage2_rewrite``)
REPORT_KEY = "walled_apron"

#: a vertex this near the pocket's open boundary stands on it
_ON_M = 0.05


def walled_apron_rise(planar: PlanarMap, law: Law, aprons: _t.Sequence[_t.Any],
                      cs: _t.Any, levels: _t.Mapping[int, float],
                      seats: _t.Iterable[_t.Mapping[str, _t.Any]]
                      ) -> tuple[dict[int, float], dict[str, _t.Any]]:
    """``(vertex -> stage-2 constant, report)`` (module doc); ``aprons``
    are the gate-admitted pockets (``airport/walled_apron.rising_aprons``,
    read by the pipeline: constraints never import ``airport``)."""
    rep: dict[str, _t.Any] = {"pockets": []}
    if not aprons:
        return {}, rep
    z0 = {int(s["gid"]): float(s["z0"]) for s in seats if s.get("z0") is not None}
    move, s_of = _movable(planar, law)
    d = law.tables.emit.design
    most = float(d.level_give_m[d.level_tiers.index("lock")])
    pins = {p.v for p in (getattr(cs, "pins", ()) or ())}
    out: dict[int, float] = {}
    for wa in aprons:
        if wa.gid not in z0:
            rep["pockets"].append({"gid": wa.gid, "status": "unseated"})
            continue
        got, row = _rise(planar, wa, z0[wa.gid] + wa.door_y, levels, move, s_of, pins, most)
        out.update(got)
        rep["pockets"].append(row)
    rep["moved"] = len(out)
    return out, rep


def _movable(planar: PlanarMap, law: Law) -> tuple[set[int], dict[int, float]]:
    """``(vertices the rise may move, vertex -> its steepest role cap)``:
    stage 1's roles but the runway family; a vertex a runway face carries
    is never moved."""
    vw = view(planar, law)
    runway = frozenset(law.tables.precedence.runway_family.members)
    roles = sorted(airside_stage_roles(law) - runway)
    s_of: dict[int, float] = {}
    for r in roles:
        c = role_cap(law, r)
        s = min(float(c.longitudinal), float(c.transverse))
        for f in vw.faces_of_role((r,)):
            for rg in [vw.rings[f.id], *vw.holes[f.id]]:
                for v in rg:
                    s_of[v] = min(s, s_of.get(v, s))
    held: set[int] = set()
    for f in vw.faces_of_role(tuple(sorted(runway))):
        for rg in [vw.rings[f.id], *vw.holes[f.id]]:
            held.update(rg)
    return set(s_of) - held, s_of


def _rise(planar: PlanarMap, wa: _t.Any, L: float, levels: _t.Mapping[int, float],
          move: set[int], s_of: dict[int, float], pins: set[int], most: float
          ) -> tuple[dict[int, float], dict[str, _t.Any]]:
    """One pocket's rise (module doc): ``(levels, report row)``."""
    import shapely
    xy = {v: planar.vertices[v].xy for v in (*levels, *move) if v in planar.vertices}
    pocket = wa.pocket.buffer(0.01)
    vs = sorted(v for v in move if v not in pins and v in xy)
    if not vs:
        return {}, {"gid": wa.gid, "L": round(L, 3), "status": "no vertices"}
    P = np.array([xy[v] for v in vs], dtype=float)
    # a vertex on the pocket's OPEN boundary is the outside's: it bounds the
    # rise (:func:`_sources`), it never moves
    mouth = wa.pocket.boundary.difference(wa.walls)
    k = shapely.contains_xy(pocket, P[:, 0], P[:, 1])
    if not mouth.is_empty:
        k &= shapely.distance(mouth, shapely.points(P)) > _ON_M
    vs = [v for v, kk in zip(vs, k, strict=True) if kk]
    row: dict[str, _t.Any] = {"gid": wa.gid, "pids": list(wa.pids), "L": round(L, 3),
                              "vertices": len(vs)}
    if not vs:
        return {}, {**row, "status": "no vertices"}
    # a vertex the cut minted (``planar/walled_cut``) has no stage-1 level
    z1 = np.array([levels.get(v, np.nan) for v in vs], dtype=float)
    row["unlevelled"] = int(np.isnan(z1).sum())
    if np.isnan(z1).all():
        return {}, {**row, "status": "no stage-1 level"}
    row["median_gap"] = round(float(np.nanmedian(L - z1)), 3)
    s = min(s_of[v] for v in vs)
    src = _sources(wa, xy, levels, set(vs), float(np.nanmax(L - z1)) / s)
    tgt = np.full(len(vs), L)
    V, on = np.array([xy[v] for v in vs], dtype=float), ~np.isnan(z1)
    if src[0].size:
        for j in range(0, len(vs), 1024):
            d = hypot_array(V[j:j + 1024, None, 0] - src[0][None, :, 0],
                            V[j:j + 1024, None, 1] - src[0][None, :, 1])
            tgt[j:j + 1024] = np.minimum(L, (src[1][None, :] + s * d).min(axis=1))
    # (one the cut minted: what the nearest vertex stage 1 levelled may give)
    near = shapely.STRtree(shapely.points(V[on])).nearest(shapely.points(V))
    top = z1[on][near] + most
    new = np.fmax(z1, np.minimum(tgt, top))
    got = {v: float(z) for v, z, a in zip(vs, new, z1, strict=True) if not z - a <= 1e-6}
    rise = np.nan_to_num(new - z1)
    row.update(status="raised", s=s, sources=int(src[0].shape[0]), moved=len(got),
               max_rise=round(float(rise.max()), 3),
               flat=int(np.sum(new >= L - 1e-6)), step=round(float((tgt - new).max()), 3))
    return got, row


def _sources(wa: _t.Any, xy: _t.Mapping[int, tuple], levels: _t.Mapping[int, float],
             inside: set[int], reach: float) -> tuple[np.ndarray, np.ndarray]:
    """``(xy, z1)`` of the vertices that bound the rise: not moved, within
    ``reach`` of the pocket, and nearer its OPEN boundary than its walled
    one (module doc)."""
    import shapely
    edge = wa.pocket.boundary
    open_ = edge.difference(wa.walls)
    if open_.is_empty:
        return np.zeros((0, 2)), np.zeros(0)
    walled = edge.intersection(wa.walls)
    near = wa.pocket.buffer(reach)
    cand = [v for v in levels if v not in inside]
    if not cand:
        return np.zeros((0, 2)), np.zeros(0)
    C = np.array([xy[v] for v in cand], dtype=float)
    k = shapely.contains_xy(near, C[:, 0], C[:, 1])
    C, zz = C[k], np.array([levels[v] for v in cand], dtype=float)[k]
    pts = shapely.points(C)
    d_open = shapely.distance(open_, pts)
    d_wall = (shapely.distance(walled, pts) if not walled.is_empty
              else np.full(len(C), np.inf))
    # a vertex the rise may not move INSIDE the pocket (a runway's, a pin)
    # bounds it wherever it stands
    keep = (d_open <= d_wall) | shapely.contains_xy(wa.pocket, C[:, 0], C[:, 1])
    return C[keep], zz[keep]
