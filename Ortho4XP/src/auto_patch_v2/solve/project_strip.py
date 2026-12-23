"""THE JETWAY STRIP PROJECTION (spec ``docs/specs/jetway-strip-spec.md``
§2; owner RULINGS 2026-09-18t Q3, issues #31/#32).

"UNDER THE JETWAYS THE APRON STRIP IS LEVEL WITH THE TERMINAL — a NEW
AIRSIDE LAW, solved airside-first; nothing groundside pulls it."

Applied like §16 / §32: AFTER the stage-1 airside solve and BEFORE stage
2, on the stage-1 levels stage 2 substitutes as constants — so the pads
read the projected apron as their constants and the pad's datum IS the
strip's level (§2 (2)) with no new pad row.  A PROJECTION, NOT A ROW SET
(§2 (4)): §30 (4)'s collar — the same plane minted as stage-1 rows — was
built and DISARMED (14bk: 11,363 airside vertices moved, 2,211 of them >
500 m away, a field-wide shift of an unsettled stage-1 optimum).  A
projection moves only what it names, so "airside moved outside the
strips + transitions <= hard_tol_m" holds BY CONSTRUCTION.

1. THE PAD'S PLANE PER STRIP (spec-author ruling Q-32a (d), 2026-09-25:
   "level with the terminal" = COPLANAR with the 23a pad): every strip
   vertex takes the pad plane evaluated at it — §20's least-squares plane
   through the pad's airside frontage at its stage-1 values, tilt <= the
   pad's 1 % ceiling.  Airside-derived; nothing groundside is in it.
   (Measured, round 1: ONE horizontal level per pad fought the apron's
   own fall along a 1 km terminal — SPJC adjudicated 913 -> 3,305.)
2. THE TRANSITION: each strip vertex's CHANGE ``L - z1`` propagates to
   the movable apron beyond it, decaying at ``s`` (the apron's ``max``
   longitudinal grade, 1.5 %) and gone at ``L_t = |fall| / s`` — the
   §13.9 field construction (the change's upper / lower cone envelope).
3. CLAMPS: a taxi / runway / pinned (threshold, §38 seam) vertex, or a
   vertex another pad owns, is NEVER moved; the change beside it is held
   to ``s·d`` from it, and where the field wanted it moved more than
   ``hard_tol_m`` the residual is REPORTED per strip (the
   ``jetway_strip`` family's (c) row), never absorbed.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import time
import typing as _t

import numpy as np

from ..geom.authored_ground import NEAR_M
from ..law import Law
from ..law.tables import design as design_law, role_cap, role_side
from ..model.jetway import StripSet
from ..model.planar import (PlanarMap, edge_strip_host, facade_strip_host,
                            is_edge_strip_ref, is_facade_strip_ref, pad_base_ref)

__all__ = ["StripReport", "project_strips", "project_facade_strips"]


@_dc.dataclass
class StripReport:
    """What the strip projection did (the report's ``jetway_strip``)."""

    ran: bool = False
    status: str = "off"
    #: per strip: ``id``, ``pad_ref``, ``level``, ``riders``, ``vertices``,
    #: ``moved_max_m``, ``transition``, ``clamps`` ([vertex, why, metres])
    strips: list[dict[str, _t.Any]] = _dc.field(default_factory=list)
    strip_vertices: int = 0
    transition_vertices: int = 0
    moved_max_m: float = 0.0
    clamps: int = 0
    clamp_max_m: float = 0.0
    conflicts: int = 0
    #: strips the planarity gate refused (Q-32d (i))
    gated: int = 0
    #: strip vertices held short of the pad plane by a never-moved
    #: neighbour (the no-step bound, KCLT 0926)
    strip_yielded: int = 0
    flats_held: int = 0
    unlevelled: int = 0
    wall_s: float = 0.0
    #: what :func:`_lower_to_tops` did (empty: no apron on a pad of ours)
    tops: dict[str, _t.Any] = _dc.field(default_factory=dict)

    def line(self) -> str:
        t = self.tops
        held = "" if not t else (
            f"apron over our pads: {t['over']} of {t['tops']} vertices stood over the pad, "
            f"{t['moved']} lowered up to {t['moved_max_m']:.2f} m, {t['short']} still over it "
            f"by up to {t['short_max_m']:.2f} m (the grade from what never moves); ")
        if not self.ran:
            return f"{held}jetway strip (18t Q3): {self.status}"
        return (f"{held}jetway strip (18t Q3): {len(self.strips)} strip(s), "
                f"{self.strip_vertices} strip vertices levelled + "
                f"{self.transition_vertices} transition, max move "
                f"{self.moved_max_m:.3f} m; {self.clamps} clamp(s) worst "
                f"{self.clamp_max_m:.3f} m; {self.gated} gated (frontage not a plane); "
                f"{self.strip_yielded} strip vertices yielded to a fixed neighbour; "
                f"{self.wall_s:.2f} s")

    def as_dict(self) -> dict[str, _t.Any]:
        return {"ran": self.ran, "status": self.status, "strips": self.strips,
                "strip_vertices": self.strip_vertices,
                "transition_vertices": self.transition_vertices,
                "moved_max_m": round(self.moved_max_m, 4),
                "clamps": self.clamps, "clamp_max_m": round(self.clamp_max_m, 4),
                "conflicts": self.conflicts, "flats_held": self.flats_held,
                "gated": self.gated, "strip_yielded": self.strip_yielded,
                "unlevelled": self.unlevelled, "wall_s": round(self.wall_s, 3),
                **({"tops": self.tops} if self.tops else {})}


def _apron_paths(planar: PlanarMap, chord_m: float) -> tuple[dict[int, int], _t.Any]:
    """``(apron vertex -> its index, the metres between two of them)``: a sparse
    graph of the chords inside one apron face no longer than ``chord_m``, the
    longest that is a grade path, and the faces' own edges.  What a taxiway or a
    building parts is as far apart as the way round."""
    import shapely
    from scipy.sparse import coo_matrix
    from scipy.spatial import cKDTree
    at: dict[int, int] = {}
    pairs: list[np.ndarray] = []
    for f in planar.faces.values():
        if f.role != "apron":
            continue
        rings = [list(planar.ring_vertices(r)) for r in (f.ring, *f.holes)]
        vs = np.array([v for r in rings for v in r])
        idx = np.array([at.setdefault(int(v), len(at)) for v in vs])
        xy = np.array([planar.vertices[int(v)].xy for v in vs], float)
        near = cKDTree(xy).query_pairs(chord_m, output_type="ndarray")
        face = shapely.make_valid(shapely.Polygon(
            [planar.vertices[v].xy for v in rings[0]],
            [[planar.vertices[v].xy for v in r] for r in rings[1:]])).buffer(NEAR_M)
        shapely.prepare(face)
        pairs += [idx[near[shapely.covers(face, shapely.linestrings(xy[near]))]],
                  *(np.array([[at[a], at[b]] for a, b in zip(r, r[1:] + r[:1], strict=True)])
                    for r in rings)]
    e = np.unique(np.sort(np.concatenate(pairs), axis=1), axis=0)
    e = e[e[:, 0] != e[:, 1]]
    xy = np.array([planar.vertices[v].xy for v in at], float)
    d = np.maximum(np.hypot(*(xy[e[:, 0]] - xy[e[:, 1]]).T), 1e-6)
    return at, coo_matrix((d, (e[:, 0], e[:, 1])), shape=(len(at),) * 2).tocsr()


def _graded_up(paths: _t.Any, at: list[int], zs: list[float], s: float) -> np.ndarray:
    """Per vertex of ``paths`` the lowest of ``zs``, each climbing at ``s`` from
    its vertex ``at`` (inf: not connected to one)."""
    from scipy.sparse import bmat, csr_matrix
    from scipy.sparse.csgraph import dijkstra
    n, low = paths.shape[0], min(zs)
    src = csr_matrix((np.array(zs) - low + 1.0, (np.zeros(len(at), int), at)), shape=(1, n))
    return dijkstra(bmat([[paths * s, None], [src, csr_matrix((1, 1))]], format="csr"),
                    directed=False, indices=n)[:n] + low - 1.0


def _lower_to_tops(planar: PlanarMap, law: Law, strips: StripSet, levels: dict[int, float],
                   z1: _t.Sequence[float], flats: _t.Sequence[_t.Any]) -> dict[str, _t.Any]:
    """Lower the apron that stands over a pad of ours under models of the
    author's (``StripSet.tops``) to the pad, and what lies beyond it no higher
    than the apron's own grade up from there; never under that grade down from a
    vertex that never moves, so a taxiway keeps the level stage 1 fitted to the
    survey and the pad gets what is in reach.  Both bounds climb at the grade
    along the apron (:func:`_apron_paths`: MEASURED KMRY, read in a straight line
    a taxiway 360 m off held the terminal's apron up, and one 590 m off went
    down), so nothing here is steeper than it or than stage 1."""
    d = design_law(law)
    s, tol = float(role_cap(law, "apron").longitudinal), float(d.hard_tol_m)
    over = {v: z for v, z in strips.tops.items()
            if v in strips.movable and levels.get(v, z) > z + tol}
    rep = {"tops": len(strips.tops), "over": len(over), "moved": 0, "moved_max_m": 0.0,
           "short": 0, "short_max_m": 0.0}
    if not over:
        return rep
    at, paths = _apron_paths(planar, float(law.tables.emit.within_shape.apron_body_chord_max_m))
    held = [v for v in strips.fixed if v in at and v < len(z1)]
    floor = np.full(len(at), -np.inf)
    if held:
        floor = -_graded_up(paths, [at[v] for v in held], [-levels.get(v, z1[v]) for v in held], s)
    pads = [v for v in over if v in at]
    z = np.maximum(floor, _graded_up(
        paths, [at[v] for v in pads], [max(over[v], floor[at[v]]) for v in pads], s))
    new = {v: float(z[k]) for v, k in at.items()
           if v in strips.movable and v in levels and z[k] < levels[v] - 1e-9}
    for f in flats:                     # one column: whole, or not at all
        g = [v for v in f.group if v in new]
        for v in g:
            if len(g) == len(f.group):
                new[v] = max(new[w] for w in g)
        if len(g) < len(f.group):
            for v in g:
                del new[v]
    rep["moved"] = len(new)
    rep["moved_max_m"] = round(max((levels[v] - q for v, q in new.items()), default=0.0), 3)
    levels.update(new)
    short = [levels[v] - q for v, q in over.items() if levels[v] > q + tol]
    rep.update(short=len(short), short_max_m=round(max(short, default=0.0), 3))
    return rep


def project_strips(planar: PlanarMap, law: Law, strips: StripSet,
                   levels: dict[int, float], z1: _t.Sequence[float],
                   flats: _t.Sequence[_t.Any] = ()) -> StripReport:
    """Project ``levels`` (stage 1's answer, edited IN PLACE) onto the
    strip law (module docstring).  ``z1`` is stage 1's full ``z``;
    ``flats`` the constraint set's ``Flat`` rows (a Flat group is one
    column: it moves as one value or not at all)."""
    from scipy.spatial import cKDTree
    rep = StripReport()
    if strips and strips.tops:
        rep.tops = _lower_to_tops(planar, law, strips, levels, z1, flats)
    if not strips or not strips.strips:
        rep.status = "no strips"
        return rep
    t0 = time.perf_counter()
    rep.ran = True
    rep.status = "ok"
    s = float(role_cap(law, "apron").longitudinal)
    tol = float(design_law(law).hard_tol_m)
    z1a = np.asarray(z1, dtype=float)
    xy = {v: planar.vertices[v].xy for v in planar.vertices}
    new: dict[int, float] = {}
    #: the pad plane at each strip vertex — the family's (a) target, kept
    #: apart from ``new`` because a strip vertex may YIELD short of it
    plane_tgt: dict[int, float] = {}
    L: list[float] = []
    planes: list[tuple[float, float, float, float, float] | None] = []
    trees = []
    in_strip: dict[int, int] = {}
    tilt_max = float(law.tables.emit.within_shape.pad_slope_max)
    plane_tol = float(design_law(law).jetway_strip_plane_tol_m)
    resid_of: list[tuple[float, bool]] = []
    for k, st in enumerate(strips.strips):
        vs = [v for v in st.vertices if v in levels]
        rep.unlevelled += len(st.vertices) - len(vs)
        if not vs:
            L.append(float("nan"))
            planes.append(None)
            trees.append(None)
            resid_of.append((float("nan"), False))
            continue
        pl = _pad_plane(st, levels, xy, vs, tilt_max)
        # THE PLANARITY GATE (spec-author ruling Q-32d (i), 2026-09-25): a
        # strip forms only on a pad whose stage-1 airside frontage fits its
        # plane within ``[design] jetway_strip_plane_tol_m``; elsewhere no
        # strip — the 23a weld alone governs (measured: SPJC's 1 km
        # terminal, whose frontage is not a plane, bent the pad between
        # the levelled rider edges and the rest, 243 -> 604 rows)
        resid = _frontage_residual(st, levels, xy, vs, pl)
        gated = resid > plane_tol
        resid_of.append((resid, gated))
        if gated:
            rep.gated += 1
            L.append(float("nan"))
            planes.append(pl)
            trees.append(None)
            continue
        planes.append(pl)
        tgt = {v: _at(pl, xy[v]) for v in vs}
        L.append(float(np.median(list(tgt.values()))))
        trees.append(cKDTree(np.array([xy[v] for v in vs], dtype=float)))
        for v in vs:
            in_strip[v] = k
            new[v] = tgt[v]
            plane_tgt[v] = tgt[v]
    live = [k for k in range(len(L)) if trees[k] is not None]

    # A GATED PAD IS NOT MOVED BY ITS NEIGHBOURS' STRIPS (Q-32d (i),
    # round 2): where the gate refused a pad's strip "the 23a weld alone
    # governs" — so its own vertices join the never-moved set, or another
    # pad's transition reaches its weld and bends it anyway (measured:
    # SPJC's gated terminal 243 -> 326 rows through the concourse pads'
    # strips beside it).
    why_fixed: dict[int, str] = dict(strips.fixed)
    for k, st in enumerate(strips.strips):
        if resid_of[k][1]:
            for v in st.pad_vertices:
                why_fixed.setdefault(v, "gated_pad")
    fixed = sorted(v for v in why_fixed if v < len(z1a))
    # ... including a vertex a neighbour's pad SHARES with the gated pad
    # (two touching 23a pads weld at one vertex, 09-01g): it belongs to
    # the gated pad too, so no strip moves it (measured: SPJC's concourse
    # pads `building30` / `building31` share 16 vertices with the gated
    # terminal and lifted them up to 0.34 m)
    for v in [v for v in in_strip if why_fixed.get(v) == "gated_pad"]:
        del in_strip[v]
        new.pop(v, None)
    # THE TRANSITION (§2 (3)): "from the strip's outer line the surface
    # grades to the stage-1 value over L_t = |fall| / max".  Each strip
    # vertex u carries its CHANGE d_u = L - z1(u); the change propagates
    # outward decaying at the apron max s and is gone at |d_u| / s — the
    # §13.9 field construction, as the upper / lower envelope of every
    # strip vertex's cone of change (each s-Lipschitz, so the transition
    # adds at most s to the stage-1 grade of any pair and moves nothing
    # beyond L_t).  It is the CHANGE that is propagated, never the level:
    # an absolute-level cone reaches every vertex whose stage-1 value is
    # more than s·d from L, i.e. across every terrace of a hilly airport
    # (measured, HECA: 4,196 vertices moved up to 21 m).
    ftree = (cKDTree(np.array([xy[v] for v in fixed], dtype=float))
             if fixed else None)
    # A STRIP NEVER STANDS A STEP AGAINST A NEVER-MOVED VERTEX (KCLT sweep
    # 0926: a `building2` strip vertex lifted ~2 m beside a taxi vertex
    # 4.27 m away — within_shape 2.08 m, CRITICAL motion as a cliff).  The
    # strip's own vertices take the same bound the transition does: their
    # change is held to s·d from the nearest taxi / runway / pinned /
    # other-pad vertex, so the strip YIELDS at the taxiway edge and the
    # shortfall off the pad plane is the family's (a) residual, reported.
    if ftree is not None and in_strip:
        sv = list(in_strip)
        dc, _ic = ftree.query(np.array([xy[v] for v in sv], dtype=float))
        for v, d in zip(sv, dc):
            dz = new[v] - levels[v]
            lim = s * float(d)
            if abs(dz) > lim:
                new[v] = levels[v] + (lim if dz > 0 else -lim)
                rep.strip_yielded += 1
    src_xy = np.array([xy[v] for v in in_strip], dtype=float)
    src_dz = np.array([new[v] - levels[v] for v in in_strip], dtype=float)
    src_k = np.array([in_strip[v] for v in in_strip], dtype=np.int64)
    reach = float(np.max(np.abs(src_dz)) / s) if src_dz.size else 0.0

    def _change(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(the propagated change, the strip it comes from) at ``pts``."""
        up = np.zeros(len(pts))
        dn = np.zeros(len(pts))
        kk = np.full(len(pts), -1, dtype=np.int64)
        best = np.zeros(len(pts))
        for j0 in range(0, len(pts), 2048):
            P = pts[j0:j0 + 2048]
            d = np.hypot(P[:, None, 0] - src_xy[None, :, 0],
                         P[:, None, 1] - src_xy[None, :, 1])
            pos = src_dz[None, :] - s * d
            neg = src_dz[None, :] + s * d
            u = np.maximum(0.0, np.where(src_dz[None, :] > 0, pos, 0.0).max(axis=1))
            n_ = np.minimum(0.0, np.where(src_dz[None, :] < 0, neg, 0.0).min(axis=1))
            up[j0:j0 + 2048], dn[j0:j0 + 2048] = u, n_
            mag = np.where(src_dz[None, :] > 0, pos, -neg)
            arg = mag.argmax(axis=1)
            kk[j0:j0 + 2048] = src_k[arg]
            best[j0:j0 + 2048] = mag.max(axis=1)
        return up + dn, np.where(best > 0.0, kk, -1)

    mov = sorted(v for v in strips.movable if v not in in_strip and v in levels
                 and v not in why_fixed)
    if mov and src_xy.size and reach > 0.0:
        stree = cKDTree(src_xy)
        pts_all = np.array([xy[v] for v in mov], dtype=float)
        dmin, _i = stree.query(pts_all, distance_upper_bound=reach)
        near = np.nonzero(np.isfinite(dmin))[0]
        if near.size:
            pts = pts_all[near]
            dz, _kk = _change(pts)
            # "the field is clamped there": a never-moved vertex has zero
            # change, and the change beside it is bounded by s·d to it
            if ftree is not None:
                dc, _ic = ftree.query(pts)
                dz = np.clip(dz, -s * dc, s * dc)
            for j, dzj in zip(near, dz):
                if abs(dzj) > 1e-9:
                    v = mov[int(j)]
                    new[v] = float(levels[v] + dzj)
    # THE CLAMPS (§2 (3), the ``jetway_strip`` family's (c)): every
    # never-moved vertex the transition WANTED to move by more than
    # hard_tol_m, with the metres — the residual the law leaves there,
    # REPORTED, never absorbed.
    clamps_of: dict[int, list[list[_t.Any]]] = {k: [] for k in range(len(L))}
    if fixed and src_xy.size and reach > 0.0:
        fpts = np.array([xy[v] for v in fixed], dtype=float)
        dmin, _i = cKDTree(src_xy).query(fpts, distance_upper_bound=reach)
        near = np.nonzero(np.isfinite(dmin))[0]
        if near.size:
            dz, kk = _change(fpts[near])
            for j, dzj, k in zip(near, dz, kk):
                if abs(dzj) > tol and k >= 0:
                    v = fixed[int(j)]
                    clamps_of[int(k)].append([int(v), why_fixed[v],
                                              round(float(dzj), 3)])
    # A FLAT GROUP IS ONE COLUMN: it moves as one value, or — where a
    # member may not move — not at all
    for f in flats:
        g = list(f.group)
        if not any(v in new for v in g):
            continue
        if all((v in new or v in strips.movable or v in in_strip) for v in g):
            val = float(np.mean([new.get(v, levels.get(v, z1a[v])) for v in g]))
            for v in g:
                if v in levels:
                    new[v] = val
        else:
            for v in g:
                new.pop(v, None)
            rep.flats_held += 1
    # APPLY, and read the report
    moved_by_strip: dict[int, list[float]] = {}
    for v, zn in new.items():
        zb = levels[v]
        d = abs(zn - zb)
        levels[v] = zn
        if v in in_strip:
            rep.strip_vertices += 1
            moved_by_strip.setdefault(in_strip[v], []).append(d)
        elif d > 1e-9:
            rep.transition_vertices += 1
        rep.moved_max_m = max(rep.moved_max_m, d)
    for k, st in enumerate(strips.strips):
        cl = sorted(clamps_of.get(k, []), key=lambda c: -abs(c[2]))
        rep.clamps += len(cl)
        if cl:
            rep.clamp_max_m = max(rep.clamp_max_m, max(abs(c[2]) for c in cl))
        mv = moved_by_strip.get(k, [])
        rep.strips.append({
            "id": st.id, "pad_ref": st.pad_ref,
            "level": None if trees[k] is None else round(L[k], 3),
            # Q-32d (i): the frontage's max residual off the pad plane and
            # whether the planarity gate refused the strip
            "frontage_resid_m": round(resid_of[k][0], 3),
            "gated": bool(resid_of[k][1]),
            # Q-32a (d): the PAD'S PLANE — z at (x0, y0) and its gradient
            "plane": (None if planes[k] is None
                      else [round(c, 6) for c in planes[k]]),
            "targets": ({} if trees[k] is None else
                        {int(v): round(plane_tgt.get(v, new.get(v, levels[v])), 4)
                         for v in st.vertices if v in levels}),
            "riders": len(st.riders), "vertices": len(st.vertices),
            "moved_max_m": round(max(mv), 3) if mv else 0.0,
            "clamps": cl})
    rep.wall_s = time.perf_counter() - t0
    return rep


def _at(pl: tuple[float, float, float, float, float], p: tuple[float, float]
        ) -> float:
    z0, gx, gy, x0, y0 = pl
    return z0 + gx * (p[0] - x0) + gy * (p[1] - y0)


def _pad_plane(st: _t.Any, levels: _t.Mapping[int, float],
               xy: _t.Mapping[int, tuple[float, float]], vs: list[int],
               tilt_max: float) -> tuple[float, float, float, float, float]:
    """Q-32a (d) (spec-author ruling 2026-09-25): THE PAD'S PLANE the
    strip takes — §20's own construction: the least-squares plane through
    the pad's FRONTAGE CONTACTS (its rim vertices stage 1 already levelled,
    i.e. the airside weld, 23a) at their stage-1 values, its tilt bounded
    by the pad's hard ceiling ``emit.within_shape.pad_slope_max`` (1 %;
    a steeper fit keeps its direction at the ceiling and re-centres).  A
    pad with fewer than three non-collinear contacts reads the strip's own
    stage-1 values instead.  ``(z0, gx, gy, x0, y0)``."""
    from ..geom.capped_plane import capped_plane
    pts = [v for v in st.pad_vertices if v in levels]
    if len(pts) < 3:
        pts = vs
    return capped_plane(np.array([xy[v] for v in pts], dtype=float),
                        np.array([levels[v] for v in pts], dtype=float), tilt_max)


def _frontage_residual(st: _t.Any, levels: _t.Mapping[int, float],
                       xy: _t.Mapping[int, tuple[float, float]], vs: list[int],
                       pl: tuple[float, float, float, float, float]) -> float:
    """Q-32d (i): the largest |stage-1 z - pad plane| over the pad's
    airside frontage contacts (the population :func:`_pad_plane` fitted;
    the strip's own vertices where the pad has fewer than 3)."""
    pts = [v for v in st.pad_vertices if v in levels]
    if len(pts) < 3:
        pts = vs
    return float(max(abs(levels[v] - _at(pl, xy[v])) for v in pts))


# ── §52: the facade strip takes its host pad's FINAL level at its edge ────

def project_facade_strips(planar: PlanarMap, law: Law,
                          z: _t.Sequence[float]) -> tuple[tuple[float, ...], dict]:
    """:func:`_project_facade_strips`, then the fence yards on their
    fence-foot plane (spec 2068 A2 F3, ``solve/project_yard``; the report
    gains ``yards`` only where the map holds one)."""
    from .project_yard import project_fence_yards
    out, rep = _project_facade_strips(planar, law, z)
    out, yards = project_fence_yards(planar, law, out)
    if yards is not None:
        rep["yards"] = yards
    return out, rep


def _project_facade_strips(planar: PlanarMap, law: Law,
                           z: _t.Sequence[float]) -> tuple[tuple[float, ...], dict]:
    """THE FACADE STRIP STANDS AT ITS HOST PAD'S LEVEL (spec §52; owner
    RULINGS 2026-10-04d (3) (a) "at the pad's level ... the pad footprint,
    frontage and weld do not move", 2026-10-04f "it should stay with the
    building pad"; master 2026-10-04 round 3).

    A PROJECTION AFTER THE WHOLE SOLVE, on the final ``z``: every vertex of
    a ``facstrip:<pad>:<k>`` face takes the host pad's value AT THE NEAREST
    POINT OF ITS EDGE (interpolated along that rim edge).  A flat pad gives
    one level; a pad whose rim is not on one level (a released weld, a
    bank face under its ref) gives its RIM's level there, so the stand-off
    between pad and strip is level across (MEASURED in the tile mesh, SPJC
    ``building62``: a level read off the pad's interior put the strip
    1.63 m under the rim it stands beside).  The strip mints no row and
    the pad is read, never written, so no pad and no airside vertex can
    move BY CONSTRUCTION — the in-solve forms were measured and failed
    (spec §52 (6)).

    A strip vertex a GROUNDSIDE face shares (a road or lot reaching the
    strip) is moved too — the strip never moves to meet the road (04f) —
    and counted in ``shared``.  A vertex an AIRSIDE-side face carries (an
    apron the strip was trimmed against, a pad corner) is NEVER moved: the
    strip yields there, counted in ``yielded`` (airside is king).  Returns
    the new ``z`` and the report.

    #2054: a ``edgestrip:<k>:<host>`` face (``classify/edge_line_mint``,
    the ground a pack line facade marks as its paved host's edge) is
    projected the same way onto the rim of the faces carrying its host's
    ref, whatever their role — a road ribbon, a lot, an apron."""
    def _strip(ref) -> bool:
        return is_facade_strip_ref(ref) or is_edge_strip_ref(ref)
    faces = [f for f in planar.faces.values() if _strip(f.ref)]
    rep: dict[str, _t.Any] = {"strips": [], "vertices": 0, "no_host": 0,
                              "shared": 0, "yielded": 0, "moved_max_m": 0.0}
    if not faces:
        return tuple(z), rep
    pad_edges: dict[str, set[tuple[int, int]]] = {}
    host_edges: dict[str, set[tuple[int, int]]] = {}
    wanted = {edge_strip_host(f.ref) for f in faces} - {None}
    strip_vs: dict[int, set[int]] = {}
    users: dict[int, int] = {}
    airside: set[int] = set()
    for f in planar.faces.values():
        rings = [planar.ring_vertices(ring) for ring in (f.ring, *f.holes)]
        vs = {v for ring in rings for v in ring}
        if _strip(f.ref):
            strip_vs[f.id] = vs
            continue
        for v in vs:
            users[v] = users.get(v, 0) + 1
        if role_side(law, f.role) == "airside":
            airside.update(vs)
        rim = {(min(a, b), max(a, b)) for ring in rings
               for a, b in zip(ring, tuple(ring[1:]) + tuple(ring[:1])) if a != b}
        if bool(getattr(law.tables.precedence.roles.get(f.role), "rigid", False)):
            pad_edges.setdefault(pad_base_ref(f.ref), set()).update(rim)
        for key in {f.ref, pad_base_ref(f.ref)} & wanted:
            host_edges.setdefault(key, set()).update(rim)
    out = [float(v) for v in z]
    xy = {v: planar.vertices[v].xy for v in planar.vertices}
    for f in sorted(faces, key=lambda f: f.id):
        host = facade_strip_host(f.ref)
        rims = pad_edges
        if host is None:
            host, rims = edge_strip_host(f.ref), host_edges
        edges = sorted(e for e in rims.get(host or "", ())
                       if e[0] < len(out) and e[1] < len(out))
        vs = sorted(v for v in strip_vs[f.id] if v < len(out))
        if not edges or not vs:
            rep["no_host"] += 1
            continue
        A = np.array([xy[a] for a, _b in edges], dtype=float)
        B = np.array([xy[b] for _a, b in edges], dtype=float)
        za = np.array([out[a] for a, _b in edges])
        zb = np.array([out[b] for _a, b in edges])
        d = B - A
        len2 = np.maximum((d * d).sum(axis=1), 1e-12)
        moved, lo, hi = 0.0, math.inf, -math.inf
        for v in vs:
            if v in airside:
                rep["yielded"] += 1
                continue
            p = np.array(xy[v], dtype=float)
            t = np.clip(((p - A) * d).sum(axis=1) / len2, 0.0, 1.0)
            q = A + d * t[:, None]
            k = int(np.argmin(((q - p) ** 2).sum(axis=1)))
            new = float(za[k] + (zb[k] - za[k]) * t[k])
            moved = max(moved, abs(new - out[v]))
            lo, hi = min(lo, new), max(hi, new)
            out[v] = new
            rep["shared"] += int(users.get(v, 0) > 0)
        rep["strips"].append({"face": f.id, "ref": f.ref, "pad_ref": host,
                              "level": [round(lo, 4), round(hi, 4)] if hi >= lo else None,
                              "vertices": len(vs), "moved_max_m": round(moved, 4)})
        rep["vertices"] += len(vs)
        rep["moved_max_m"] = max(rep["moved_max_m"], round(moved, 4))
    return tuple(out), rep
