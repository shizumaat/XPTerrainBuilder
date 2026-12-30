"""CAN THE ROAD REACH THE PAD WITHIN GRADE? (issue #609; owner RULINGS
2026-10-13d, 13e; 2026-12-12c).

A pad road (``model.planar.pad_road_faces``) may run between two levels stage
1 fixed: a pad of record and airside pavement, or two such pads.  Whether a
ramp of lawful grade FITS between them is geometry, read between the stages:

    the least grade the road needs = |level difference| / the road's run

the run being the shortest path between the two along the pad roads' own
edges.  Over the road cap (``role_cap(service_road).longitudinal``) no
profile fits; the road's grade is released over the whole run, with no step
(:func:`pad_grade_release`, 13e), and published as a lifted cap on those
faces (``PlanarMap.pad_road_released`` -> ``pipeline/publication.lifted_caps``).
A FREE pad is no such level: it follows its roads (``constraints/free_pads``,
owner RULINGS 2026-12-12k).  A wide place its own cap cannot join is released
the same way, up to the road cap (:func:`wide_place_reach`, 2026-12-12o (6)).

:func:`pavement_windows` reads the same question over the whole connected
groundside pavement."""
from __future__ import annotations

import dataclasses as _dc
import heapq
import typing as _t

from ..geom import exact
from ..geom.ramp_grade import grade_envelope, on_a_deck
from ..geom.triangulate import face_triangles
from ..law import Law
from ..law.tables import is_rigid_role, role_cap, standing_levels, storey_m, way_caps
from ..model.constraints import Band, ConstraintSet, Diff, Linear, Pin, Source
from ..model.planar import PlanarMap, face_edge_ids, pad_road_faces
from ..model.platform import stage_air_vertices
from ..model.structures import AUTHORED_MARK, OBJECT_FLOOR_REF, WALL_BODY_REF

#: the released cap stands this far (relative) over the least grade that
#: reaches, so the straight ramp is strictly inside it
RELEASE_SLACK = 1e-3
#: the ruling head of the cross-fall rows, which the release never touches
_TRANSVERSE = "road_cross_section"

GEN_WAY = "way_rows"
#: the pins of a pack's ground (``constraints/object_floor.GEN``)
_FLOOR_GEN = "object_floor"
#: the rows' ruling HEAD (``[design] hard_rulings``, pad tier)
WAY_RULING = "roads.no step along a way (SEATING-CONTRACT C9)"
#: the head of a height that gives way to one (``[design] yielding_pin_rulings``)
WAY_YIELD = "authored_ground.level yields along a way"
#: ... to the locked airside it meets, as far as the way's grade needs
WAY_LOCK = "authored_ground.level yields to the locked airside along a way"
#: his ground is followed to this (m): a level of the author's gives a way no more
_FOLLOWS_M = 0.1

__all__ = ["pad_road_reach", "pad_grade_release", "RELEASE_SLACK", "Adjacency", "Window",
           "network_windows", "pavement_windows", "way_rows", "wide_place_reach"]

#: ``vertex -> [(neighbour, length m, cap)]``: a network's own edges
Adjacency = _t.Mapping[int, _t.Sequence[tuple[int, float, float]]]


class Window(_t.NamedTuple):
    """The levels one vertex of a capped network may take between the fixed
    levels around it: ``lo`` from ``lo_at`` (the holder vertex that raises
    it most, ``lo_run`` metres along the network), ``hi`` from ``hi_at``.
    ``lo > hi`` is THE PROOF that no surface inside the caps joins the two
    holders (spec ``groundside-all-pavement-one-solve-spec-20261212.md``
    3.3)."""

    lo: float
    hi: float
    lo_at: int
    hi_at: int
    lo_run: float
    hi_run: float

    @property
    def short_m(self) -> float:
        """By how much the two holders miss each other (<= 0: they join)."""
        return self.lo - self.hi


def _walk(adj: Adjacency, start: _t.Mapping[int, float], ends: _t.Container[int]
          ) -> dict[int, tuple[float, int, float]]:
    """``{vertex: (cost, its source, metres walked)}``: the cheapest way
    from the ``start`` vertices (each at its own cost) along ``adj``, an
    edge costing cap x length; nothing is walked THROUGH one of ``ends``."""
    best = {v: (float(c), v, 0.0) for v, c in start.items()}
    heap = [(float(c), v) for v, c in start.items()]
    heapq.heapify(heap)
    while heap:
        c, v = heapq.heappop(heap)
        if c > best[v][0] or (v in ends and v not in start):
            continue
        _c, src, run = best[v]
        for w, d, cap in adj.get(v, ()):
            nc = c + cap * d
            if w not in best or nc < best[w][0]:
                best[w] = (nc, src, run + d)
                heapq.heappush(heap, (nc, w))
    return best


def network_windows(adj: Adjacency, fixed: _t.Mapping[int, float]) -> dict[int, Window]:
    """THE WINDOW OF EVERY FREE VERTEX of the capped network ``adj`` between
    the ``fixed`` levels: ``[max(z_f - reach), min(z_f + reach)]``, the reach
    the cap-weighted shortest way to each holder.  Two walks, one from the
    holders' levels up, one down.  A vertex no holder reaches has none."""
    held = {v: float(z) for v, z in fixed.items() if v in adj}
    free = {v: [e for e in es if e[0] not in held] for v, es in adj.items()}
    up = _walk(free, held, ())
    down = _walk(free, {v: -z for v, z in held.items()}, ())
    return {v: Window(-down[v][0], up[v][0], down[v][1], up[v][1], down[v][2], up[v][2])
            for v in up if v not in held}


def pavement_windows(planar: PlanarMap, law: Law, fixed: _t.Mapping[int, float],
                     contacts: _t.Mapping[str, _t.Any] | None,
                     chords: _t.Iterable[tuple[int, int, float, float]] = (),
                     road_cap: float | None = None,
                     stubs: _t.AbstractSet[int] = frozenset()) -> dict[int, Window]:
    """:func:`network_windows` over THE CONNECTED GROUNDSIDE PAVEMENT (spec
    ``groundside-all-pavement-one-solve-spec-20261212.md`` 3.3): the rings of
    the roads, the lots and the pack pieces at their own cap, joined across
    the stand-off by the ``contacts`` of ``gap_follow.contact_rows`` --
    ``meets`` between two pavements, ``holds`` to a fixed holder, the ``k``-th
    of them the holder ``-1 - k`` of the windows.  ``contacts`` ``None``: the
    roads and lots alone, as the base map joins them.  ``chords``: the hard
    grade pairs ``(a, b, d, cap)`` the solve binds, so a section's two kerbs
    and a sheet's two sides are one surface here as there.  ``road_cap``
    bounds a road's own cap (the grade its ramps are built at).  ``stubs``: the
    dead-end stubs' vertices, which only their road's own rows bind (12h)."""
    from ..model.planar import face_vertex_set
    from .gap_follow import cap_of, connected_pavement
    pieces, lots, roads = connected_pavement(planar, law)
    lifted = {**(getattr(planar, "public_road_lifted", None) or {}),
              **(getattr(planar, "steep_road_lifted", None) or {}),
              **{f: float(r[2]) for f, r in (getattr(
                  planar, "pad_road_released", None) or {}).items()}}
    V, E, road_ids = planar.vertices, planar.edges, {f.id for f in roads}
    adj: dict[int, list[tuple[int, float, float]]] = {}
    held: dict[int, float] = {}
    on: dict[int, bool] = {}                # the network's vertices: on a road?
    kerb = {e for f in roads for e in face_edge_ids(f)}  # the road's own (``road_kerb``)

    def join(a: int, b: int, d: float, cap: float) -> None:
        adj.setdefault(a, []).append((b, d, cap))
        adj.setdefault(b, []).append((a, d, cap))
    for f in (*roads, *lots, *(pieces if contacts is not None else ())):
        cap = max(cap_of(law, f.role), float(lifted.get(f.id, 0.0)))
        if road_cap is not None and f.id in road_ids:
            cap = min(cap, road_cap)
        for e in face_edge_ids(f):
            if e in kerb and f.id not in road_ids:
                continue
            a, b = E[e].a, E[e].b
            if f.id in road_ids or stubs.isdisjoint((a, b)):
                join(a, b, exact.dist(V[a].xy, V[b].xy), cap)
        on.update(dict.fromkeys(face_vertex_set(planar, f), False))
    for f in roads:
        on.update(dict.fromkeys(face_vertex_set(planar, f), True))
    held.update({v: fixed[v] for v in on if v in fixed})
    for a, b, d, cap in chords:
        if a in on and b in on and (stubs.isdisjoint((a, b)) or not road_ids.isdisjoint(
                set(V[a].incident_faces).intersection(V[b].incident_faces))):
            join(a, b, d, min(cap, road_cap) if road_cap is not None and on[a] and on[b] else cap)
    for c in (contacts or {}).get("meets", ()):
        if not stubs.isdisjoint((c.v, c.a, c.b)):
            continue
        run = exact.dist(V[c.a].xy, V[c.b].xy)
        join(c.v, c.a, c.d + c.t * run, c.cap)
        join(c.v, c.b, c.d + (1.0 - c.t) * run, c.cap)
    for k, (v, z, allow, _name) in enumerate((contacts or {}).get("holds", ())):
        held[-1 - k] = float(z)
        if v not in stubs:
            join(v, -1 - k, allow, 1.0)
    return network_windows(adj, held)


def _components(faces, verts: dict[int, set[int]]) -> list[list]:
    """The pad-road faces grouped by shared vertices."""
    by_v: dict[int, list[int]] = {}
    for f in faces:
        for v in verts[f.id]:
            by_v.setdefault(v, []).append(f.id)
    face = {f.id: f for f in faces}
    seen: set[int] = set()
    out = []
    for f in faces:
        if f.id in seen:
            continue
        seen.add(f.id)
        comp, queue = [], [f.id]
        while queue:
            fid = queue.pop()
            comp.append(face[fid])
            for v in verts[fid]:
                for q in by_v[v]:
                    if q not in seen:
                        seen.add(q)
                        queue.append(q)
        out.append(comp)
    return out


def pad_road_reach(planar: PlanarMap, law: Law, fixed: _t.Mapping[int, float]
                   ) -> list[dict]:
    """One record per (pad, pad-road network) whose road meets another
    constant: the WORST far end — ``pad``, ``road`` (the network's refs),
    ``far`` (the standing face there), ``run_m``, ``rise_m`` (far level
    minus the pad's rim level at the near end), ``grade`` (the least the
    road needs), ``cap`` and ``remainder_m`` (signed toward the far end: the
    rise no cap-grade ramp covers; 0.0 when one fits).  ``fixed``: the
    levels stage 2 takes as constants, the pads of record with them."""
    roads = pad_road_faces(planar)
    if not roads:
        return []
    rc = role_cap(law, "service_road")
    cap = float(rc.longitudinal) if rc and rc.longitudinal else 0.0
    wide = 2.0 * float(law.tables.emit.road_profile.lane_width_m)
    V, E, F = planar.vertices, planar.edges, planar.faces
    road_ids = {f.id for f in roads}
    verts = {f.id: {v for e in face_edge_ids(f) for v in (E[e].a, E[e].b)}
             for f in roads}

    def owner(v: int) -> tuple[str | None, str]:
        """``(pad ref or None, name of a standing face at v)``."""
        pad, name = None, ""
        for q in V[v].incident_faces:
            f = F.get(q)
            if f is None or q in road_ids:
                continue
            if is_rigid_role(law, f.role):
                pad = str(f.ref).split("#")[0]
            name = name or f"{f.role}:{f.ref}"
        return pad, name

    out: list[dict] = []
    for comp in _components(roads, verts):
        adj: dict[int, list[tuple[int, float, float]]] = {}
        for f in comp:
            for e in face_edge_ids(f):
                a, b = E[e].a, E[e].b
                (ax, ay), (bx, by) = V[a].xy, V[b].xy
                d = exact.hypot(ax - bx, ay - by)
                adj.setdefault(a, []).append((b, d, 1.0))
                adj.setdefault(b, []).append((a, d, 1.0))
        ends = {v: owner(v) for v in adj if v in fixed}
        pads: dict[str, list[int]] = {}
        for v, (pad, _n) in ends.items():
            if pad:
                pads.setdefault(pad, []).append(v)
        refs = sorted({str(f.ref) for f in comp})
        for pad, rim in sorted(pads.items()):
            # a standing vertex ends the road: the run to it counts, nothing
            # is walked THROUGH it
            way = _walk(adj, dict.fromkeys(rim, 0.0), ends)
            dist = {v: c for v, (c, _s, _r) in way.items()}
            worst = None
            for q, (qpad, name) in ends.items():
                # an end nearer than the road is WIDE stands BESIDE the pad
                # across the road, not along it: no ramp runs there (the
                # two levels are each other's wall with or without a road
                # — MEASURED SPJC: a lot 3.9 m over building24's pad, 2.4 m
                # away through the road between them, read as 161 %)
                if qpad == pad or q not in dist or dist[q] <= wide:
                    continue
                rise = float(fixed[q]) - float(fixed[way[q][1]])
                rem = max(0.0, abs(rise) - cap * dist[q])
                rec = {"pad": pad, "road": refs, "far": name, "far_v": int(q),
                       "faces": sorted(int(f.id) for f in comp),
                       "run_m": round(dist[q], 2), "rise_m": round(rise, 3),
                       "grade": round(abs(rise) / dist[q], 4), "cap": cap,
                       "remainder_m": round(rem if rise > 0 else -rem, 3)}
                if worst is None or (abs(rec["remainder_m"]), rec["grade"]) > \
                        (abs(worst["remainder_m"]), worst["grade"]):
                    worst = rec
            if worst is not None:
                out.append(worst)
    return out


def wide_place_reach(planar: PlanarMap, law: Law, fixed: _t.Mapping[int, float],
                     contacts: _t.Mapping[str, _t.Any],
                     chords: _t.Sequence[tuple[int, int, float, float]],
                     bodies: _t.Sequence[_t.Sequence[int]], cap: float,
                     stubs: _t.AbstractSet[int] = frozenset()) -> list[dict]:
    """A WIDE PLACE IS ALLOWED WHAT ITS ENTRANCES NEED, UP TO THE ROAD LIMIT
    (owner RULINGS 2026-12-12o (6)): one :func:`pad_grade_release` record per
    place of ``bodies`` (its vertices) whose :func:`pavement_windows` are
    empty at its own ``cap`` -- ``pad`` the lower fixed holder, ``far`` the
    upper, ``remainder_m`` what they miss each other by.  ``grade``: the least
    that joins them, never over ``role_cap(service_road)``; what that cannot
    join is the empty windows' report.  An empty window only narrows as the
    cap rises, and ever slower (the way is the shortest of several), so the
    line between the two caps' readings never understates the grade.  ONLY
    WHERE NEEDED (12-12o (6)): where even the road cap leaves the window empty,
    the place is raised only by the share of its shortfall the release closes
    (none: no record) -- a sheet the way between its holders mostly misses
    keeps its own cap, and the window stays listed.
    ``chords``: the pairs the windows walk, the places' own among them."""
    if not bodies:
        return []
    own = pavement_windows(planar, law, fixed, contacts, chords, stubs=stubs)
    tol = float(law.tables.emit.design.hard_tol_m)
    worst = {k: max((v for v in vs if v in own), default=None,
                    key=lambda v: (own[v].short_m, -v)) for k, vs in enumerate(bodies)}
    tight = [k for k, v in worst.items() if v is not None and own[v].short_m > tol]
    if not tight:
        return []
    top = float(role_cap(law, "service_road").longitudinal) / (1.0 + RELEASE_SLACK)
    of: dict[int, set[int]] = {}
    for k in tight:
        for v in bodies[k]:
            of.setdefault(v, set()).add(k)
    most = pavement_windows(planar, law, fixed, contacts, [
        (a, b, d, max(c, top) if of.get(a, set()) & of.get(b, set()) else c)
        for a, b, d, c in chords], stubs=stubs)
    holds = contacts.get("holds", ())

    def holder(u: int) -> tuple[str, float]:
        if u < 0:
            return str(holds[-1 - u][3]), float(holds[-1 - u][1])
        fs = sorted((planar.faces[q] for q in planar.vertices[u].incident_faces
                     if q in planar.faces),
                    key=lambda f: (not is_rigid_role(law, f.role), f.role, str(f.ref)))
        return (f"{fs[0].role}:{fs[0].ref}" if fs else f"vertex:{u}"), float(fixed[u])
    out = []
    for k in tight:
        need = cap
        for v in bodies[k]:
            s0 = own[v].short_m if v in own else 0.0
            if s0 > tol:
                s1 = most[v].short_m if v in most else 0.0
                gain = s0 / (s0 - s1) if s1 < 0.0 else max(0.0, s0 - s1) / s0
                need = max(need, cap + (top - cap) * gain)
        if need <= cap * (1.0 + RELEASE_SLACK):
            continue
        w = own[worst[k]]
        (low, z0), (high, z1) = holder(w.hi_at), holder(w.lo_at)
        out.append({"pad": low, "road": ["wide place"], "far": high, "far_v": int(worst[k]),
                    "faces": [], "vertices": sorted(int(v) for v in bodies[k]),
                    "run_m": round(w.lo_run + w.hi_run, 2), "rise_m": round(z1 - z0, 3),
                    "grade": min(need, top), "cap": cap, "remainder_m": round(w.short_m, 3)})
    return out


def pad_grade_release(planar: PlanarMap, cs: ConstraintSet,
                      reach: _t.Sequence[_t.Mapping], design_heads: _t.Container[str]
                      ) -> tuple[ConstraintSet, list[dict]]:
    """13e: on every pad|road network of ``reach`` whose least grade is over
    the road cap, each LONGITUDINAL cap row between two of its vertices
    (a ``Diff`` that is not a cross-fall row) is widened to that grade, and
    its ramp design rows (``design_heads``, built at the design grade) leave
    — between two constants the sheet's own bending lays the one straight
    ramp.  A record of :func:`wide_place_reach` names its ``vertices``.
    ``(set, [{pad, road, grade, run_m, rise_m, faces, rows}])``."""
    need: dict[int, float] = {}
    out: list[dict] = []
    E, F = planar.edges, planar.faces
    for r in reach:
        if not r["remainder_m"]:
            continue
        vs = {*r.get("vertices", ()), *(
            v for f in r["faces"] for e in face_edge_ids(F[f]) for v in (E[e].a, E[e].b))}
        g = float(r["grade"]) * (1.0 + RELEASE_SLACK)
        for v in vs:
            need[v] = max(need.get(v, 0.0), g)
        out.append({"pad": r["pad"], "road": list(r["road"]), "grade": r["grade"],
                    "run_m": r["run_m"], "rise_m": r["rise_m"], "far": r["far"],
                    "far_v": r["far_v"], "faces": list(r["faces"]), "rows": 0,
                    **({k: r[k] for k in ("vertices", "cap", "remainder_m")}
                       if "vertices" in r else {})})
    if not need:
        return cs, out
    rows, n = [], 0
    for row in cs.rows():
        head = str(row.source.ruling)
        if isinstance(row, Diff) and row.a in need and row.b in need \
                and not head.startswith(_TRANSVERSE):
            g = min(need[row.a], need[row.b])
            if row.cap < g:
                row = _dc.replace(row, cap=g)
                n += 1
        elif head in design_heads and any(
                v in need for v in ([row.v] if isinstance(row, Band)
                                    else [v for v, _c in row.terms])):
            continue
        rows.append(row)
    for rec in out:
        rec["rows"] = n
    return ConstraintSet.from_rows(rows), out



# ── the roads and the tracks themselves (SEATING-CONTRACT C9) ────────────

def _least_off(s, h, rank, cap: float):
    """The profile along stations ``s`` no steeper than ``cap`` that is nearest
    the levels ``h`` its holders ask (nan: none): exactly those of rank 0 where
    they allow it, then of rank 1, ...: at each rank the mean of the two
    envelopes of what it asks (``geom/ramp_grade.grade_envelope``), inside what
    the ranks before it leave."""
    import numpy as np
    lo, hi, p = np.full(len(s), -np.inf), np.full(len(s), np.inf), np.full(len(s), np.nan)
    for r in sorted(set(rank[~np.isnan(h)].tolist())):
        at = np.flatnonzero(~np.isnan(h) & (rank == r))
        up, low = (np.array(list(grade_envelope(s, np.where(
            np.isin(np.arange(len(s)), at), h, e), cap, lower=e > 0).values()))
            for e in (-np.inf, np.inf))
        p = np.clip(0.5 * (up + low), lo, hi)
        got = [np.array(list(grade_envelope(s, np.where(
            np.isin(np.arange(len(s)), at), p, e), cap, lower=e > 0).values()))
            for e in (-np.inf, np.inf)]
        lo, hi = np.maximum(lo, got[0]), np.minimum(hi, got[1])
    return p


def _holds(t, u, on, held, rank, his):
    """``(heights, ranks, on his ground)`` per station of a way: the height the
    held vertices of its triangle ``t`` (weights ``u``) ask, where they carry most
    of it, of his levels all (nan: none), the rank of the first of them to give, and whether every
    one is at a level of the author's (``his``)."""
    import numpy as np
    h, r, on_his = np.full(len(t), np.nan), np.zeros(len(t), int), np.zeros(len(t), bool)
    for k in np.flatnonzero(on).tolist():
        vs = [(v, c) for v, c in zip(t[k].tolist(), u[k].tolist(), strict=True) if c]
        by = [(v, c) for v, c in vs if v in held]
        # (partly on his ground is on the ground between: it climbs from his edge)
        off = len(by) < len(vs) and all(v in his for v, _c in by)
        if (share := sum(c for _v, c in by)) > 0.5 and not off:
            h[k] = sum(c * held[v] for v, c in by) / share
            r[k] = max(rank.get(v, 0) for v, _c in by)
            on_his[k] = all(v in his for v, _c in vs)
    return h, r, on_his


def _grade_rows(t, u, on, d, top, fixed, source, apart) -> _t.Iterator[Linear]:
    """One row per triangle a way's stations cross and one per edge crossed
    between two: no steeper than ``top`` over the step ``d``; none on constants,
    none at a station ``apart``."""
    import numpy as np
    seen = {tuple(q) for q in t[apart].tolist()}
    on = on & ~apart
    for k in np.flatnonzero(on[:-1] & on[1:]).tolist():
        if (t[k] == t[k + 1]).all():
            if (key := tuple(t[k])) in seen:
                continue                            # (one plane: one grade)
            seen.add(key)
        terms: dict[int, float] = {}
        for v, c in (*zip(t[k + 1].tolist(), u[k + 1].tolist(), strict=True),
                     *zip(t[k].tolist(), (-u[k]).tolist(), strict=True)):
            terms[v] = terms.get(v, 0.0) + c
        terms = {v: c for v, c in terms.items() if abs(c) > 1e-9}
        if terms.keys() - fixed.keys():
            yield Linear(tuple(sorted(terms.items())), -top[k] * d[k], top[k] * d[k], source)


def _off_grade(s, h, r, on, cap: float, tol: float) -> _t.Iterator[tuple[_t.Any, _t.Any]]:
    """``(stations, how far off)`` per stretch of a way whose holders leave no
    profile within ``cap`` (:func:`_least_off`), along each piece ``on`` the
    ground, of one rank and to one side."""
    import numpy as np
    for run in np.split(np.arange(len(s)), np.flatnonzero(~on)):
        run = run[on[run]]
        if not len(run) or np.isnan(h[run]).all():
            continue
        off = np.nan_to_num(_least_off(s[run], h[run], r[run], cap) - h[run])
        bad = np.flatnonzero(np.abs(off) > tol)
        key = r[run[bad]] * 2 + (off[bad] > 0.0)
        for q in np.split(bad, np.flatnonzero((np.diff(bad) > 1) | (np.diff(key) != 0)) + 1):
            if len(q):
                yield run[q], off[q]


def _under(t, u) -> set[int]:
    """The vertices of the triangles ``t`` that carry the stations (weights ``u``)."""
    return {v for v, c in zip(t.ravel().tolist(), u.ravel().tolist(), strict=True) if c}


def _from_locked(level, air, xy, cap: float, storey: float, tol: float
                 ) -> dict[int, tuple[float, float]]:
    """The vertices of ``level`` (``{vertex: z}``, under one piece of a way) that no
    grade within ``cap`` joins to the locked airside the piece meets (``air``, the
    same; ``xy`` their places), each with the range between its level and theirs.
    Where a level stands a ``storey`` over what the grade reaches it is another
    floor's: it stays, and all beyond it."""
    import numpy as np
    if not level or not air:
        return {}
    v, a = (np.array(sorted(m)) for m in (level, air))
    q, p = (np.array([xy[k] for k in m.tolist()]) for m in (v, a))
    d = exact.hypot_array(*(q[:, None] - p[None]).transpose(2, 0, 1))
    mine, lock = (np.array([m[k] for k in q.tolist()]) for m, q in ((level, v), (air, a)))
    short = np.abs(mine[:, None] - lock) - cap * d
    floor = np.where(short > storey, d, np.inf).min(axis=0)
    to = (short > tol) & (d < floor)
    lo = np.minimum(mine, np.where(to, lock, np.inf).min(axis=1))
    hi = np.maximum(mine, np.where(to, lock, -np.inf).max(axis=1))
    return {int(v[k]): (float(lo[k]), float(hi[k])) for k in np.flatnonzero(to.any(axis=1))}


def _his_ramps(planar: PlanarMap, level, air, cap: float
               ) -> _t.Iterator[tuple[set[int], set[tuple[int, int]]]]:
    """``(vertices, their triangles' edges)`` per ramp of the author's that meets the
    locked airside (``air``): his ramps and road strips that touch at a level of his
    (``level``), none steeper than a road (``cap``: it could not come back to his
    level within it).  They meet at its foot or its head: airside at a height the
    ramp has elsewhere, or behind a wall of his, only lies beside it (MEASURED KPHX
    33.434688,-112.002981: his ramp down between two walls, the apron up to 3.9 m
    over it on both sides)."""
    g = getattr(planar, "authored_ground", None)
    ramps = {f"{OBJECT_FLOOR_REF}{AUTHORED_MARK}{s.structure}.{s.n}"
             for s in (g.ground() if g is not None else ())
             if s.n not in g.added and s.cls in ("ramp", "road strip") and s.grade <= cap}
    faces = {f.id: f for f in planar.faces.values()
             if ".".join(f.ref.split("#")[0].split(".")[:2]) in ramps}
    ring = {k: set(planar.ring_vertices(f.ring)) for k, f in faces.items()}
    xy = {v: planar.vertices[v].xy for f in faces.values() for r in (f.ring, *f.holes)
          for v in planar.ring_vertices(r)}
    for q in _components(list(faces.values()), {k: vs & level.keys() for k, vs in ring.items()}):
        vs = set().union(*(ring[f.id] for f in q))
        his = [level[v] for v in vs & level.keys()]
        vs -= {v for v in vs & air.keys()
               if not his or min(his) <= air[v] <= max(his) or any(
                   planar.faces[f].ref.startswith(WALL_BODY_REF)
                   for f in planar.vertices[v].incident_faces)}
        if vs & air.keys():
            yield vs, {(min(e), max(e)) for f in q for t in face_triangles(
                xy, list(planar.ring_vertices(f.ring)),
                [list(planar.ring_vertices(h)) for h in f.holes])
                for e in zip(t, (*t[1:], t[0]), strict=True) if vs.issuperset(e)}


def _walled(planar: PlanarMap, xy) -> _t.Any:
    """Which stations of a way have a wall between them and the next: it stands across the
    way, and the ground at its two sides is two levels (owner 2026-12-29.  MEASURED KPHX
    33.435835,-112.024327: a mapped track drew a lot 4.5 m down to the rail behind a wall)."""
    import numpy as np
    import shapely
    out = np.zeros(len(xy), bool)
    if planar.walls is not None and len(xy) > 1:
        tree = shapely.STRtree([w.core for w in planar.walls.footprints()])
        out[tree.query(shapely.linestrings(np.stack([xy[:-1], xy[1:]], 1)),
                       predicate="intersects")[0]] = True
    return out


def way_rows(planar: PlanarMap, law: Law, ways: _t.Sequence[tuple], cs: ConstraintSet,
             fixed: _t.Mapping[int, float]) -> tuple[ConstraintSet, list[dict]]:
    """NO STEP ALONG A ROAD OR A TRACK (docs/SEATING-CONTRACT.md, C9; owner
    2026-12-11, 12-12, 12-23): ``cs`` with the surface under every one of ``ways``
    (``planar/grade_separation.graded_ways``) hard within the way's own cap
    (``law.tables.way_caps``), or the ramp the author built under it
    (:func:`_grade_rows`); ``fixed`` (the locked airside, a bridge's cut) is a
    constant.  A pad of OURS (the ``pad`` tier of ``[design] level_ranks``) that leaves the
    way no such profile YIELDS along it, by at most that tier's ``level_give_m``: its
    pin takes the yielding head (``solve/pin_yield``).  Where it would have to give
    more the way is not on that pad's ground (an elevated track, a road on another
    floor: MEASURED KPHX, a pad pulled 5.4 m down to a train on supports), or the
    models on it would be buried: the pad stands and the way takes no row there.
    WHERE THE WAY MEETS THE LOCKED AIRSIDE any level under it, the author's too, gives
    way toward it, as far as the way's grade needs (:func:`_from_locked`; the head
    :data:`WAY_LOCK`, of the ``join`` tier: no other bound).  MEASURED KMRY: a
    ramp of his 1.1-2.1 m over the apron it runs beside, 45 m.
    So does a ramp of his with no way on it (:func:`_his_ramps`; MEASURED KMRY, its
    foot 1.55 m over the apron).
    Elsewhere the author's levels give no more than :data:`_FOLLOWS_M` (MEASURED KPHX
    33.422686,-112.015170: two pads of his 0.53 m apart that he blends into each
    other, a road 0.06 m too steep over their edge; more, and they stay relative to
    each other): where levels that stay leave no grade between them the mapped line is
    not on both, and takes no row there, nor on a model's deck
    (``geom/ramp_grade.on_a_deck``: another floor, no ground of the way), nor across a wall
    (:func:`_walled`).
    Returns the records ``{kind, way,
    off_m, over_m, at, holders, vertices}``, one per stretch, the worst first;
    ``vertices`` 0 = nothing gives way, no row."""
    import numpy as np

    from ..geom.triangulate import carried_by
    if not ways:
        return cs, []
    d_ = law.tables.emit.design
    caps, tol, pad = way_caps(law), float(d_.hard_tol_m), d_.level_tiers.index("pad")
    at_v = standing_levels(law, (*cs.pins, *cs.bands), fixed, lambda v: planar.vertices[v].dem_z)
    held = {v: z for v, (_k, z) in at_v.items()}
    ref = {p.v: str(p.source.inputs[0]) for p in cs.pins if p.source.generator == _FLOOR_GEN
           and p.source.inputs and p.v not in fixed}
    rank = {v: 1 for v, (k, _z) in at_v.items() if k == pad and v in ref}
    level = {v: held[v] for v in ref if at_v[v][0] in (pad, d_.level_tiers.index("author"))}
    air = {v: float(fixed[v]) for v in fixed.keys() & stage_air_vertices(planar, law)}
    at, tris, weights, _roles = carried_by(planar, *np.concatenate([q[2] for q in ways]).T)
    ends = np.cumsum([len(q[2]) for q in ways])
    tri, wt = np.full((ends[-1], 3), -1), np.zeros((ends[-1], 3))
    tri[at], wt[at] = tris, np.where(weights > 1e-9, weights, 0.0)
    xy_of = {v: planar.vertices[v].xy for v in level.keys() | air.keys()}
    rows, give, freed, out = [], set(), {}, []
    for (kind, w, xy, on, may), t, u in zip(ways, np.split(tri, ends[:-1]), np.split(wt, ends[:-1]),
                                       strict=True):
        on = on & (t[:, 0] >= 0) & ~_walled(planar, xy)
        d = exact.hypot_array(*np.diff(xy, axis=0).T)
        h, r, on_his = _holds(t, u, on, held, rank, ref.keys() - rank.keys())
        deck = on_a_deck(xy, h, caps["road"], storey_m(law), may)
        if deck.any():
            k = int(np.flatnonzero(deck)[0])
            low, top = np.nanmin(h), np.nanmax(h[deck])
            out.append({"kind": kind, "way": str(w.id), "off_m": round(float(low - top), 3),
                        "over_m": float(deck.sum()), "at": xy[k].tolist(),
                        "holders": ["a model's deck"], "vertices": 0})
        on, h = on & ~deck, np.where(deck, np.nan, h)
        # (the slope the author built is no conflict: the way follows his ground)
        top = np.maximum(caps[kind], np.where(on_his[:-1] & on_his[1:], np.minimum(
            np.abs(np.diff(h)) / d, caps["road"]), 0.0))
        # (nor is the slope between two pieces of his ground: straight from one to the
        # other.  MEASURED KMRY 36.592494,-121.856909: a road level between two pads
        # 2.3 m apart in height, 12 m apart, climbed 0.9 m in its first)
        far = np.flatnonzero(on & ~np.isnan(h))
        for a, b in zip(far[:-1].tolist(), far[1:].tolist(), strict=True):
            if b > a + 1 and on_his[a] and on_his[b] and on[a:b].all():
                top[a:b] = np.maximum(top[a:b], abs(h[b] - h[a]) / d[a:b].sum())
        s = np.concatenate([[0.0], np.cumsum(d * top / caps[kind])])
        apart = np.zeros(len(xy), bool)
        piece = np.cumsum(~on)
        for q, off in _off_grade(s, h, r, on, caps[kind], tol):
            far = bool(np.abs(off).max() > float(d_.level_give_m[pad]))
            run = on & (piece == piece[q[0]])
            on_run, here = _under(t[run], u[run]), _under(t[q], u[q])
            mine = _from_locked(*({v: m[v] for v in on_run & m.keys()} for m in (level, air)),
                                xy_of, caps[kind], storey_m(law), tol)
            if mine.keys() & here:
                for v, (lo, hi) in mine.items():
                    a, b = freed.get(v, (lo, hi))
                    freed[v] = (min(a, lo), max(b, hi))
                apart[q] = [not mine.keys() & {v for v, c in zip(*x, strict=True) if c}
                            for x in zip(t[q].tolist(), u[q].tolist(), strict=True)]
            else:
                near = np.abs(off).max() <= _FOLLOWS_M and here & held.keys() <= ref.keys()
                apart[q] = far | (r[q] == 0) & ~near
                mine = here & (ref if near else rank).keys() if not far else set()
                give |= mine
            k = int(np.abs(off).argmax())
            out.append({"kind": kind, "way": str(w.id), "off_m": round(float(off[k]), 3),
                        "over_m": round(float(d[q[0]:q[-1]].sum()), 1), "at": xy[q[k]].tolist(),
                        "holders": sorted({ref.get(v, "locked" if v in fixed else "pinned")
                                           for v in mine or here & held.keys()}),
                        "vertices": len(mine)})
        rows += _grade_rows(t, u, on, d, top, fixed, Source(GEN_WAY, f"{WAY_RULING}, {kind}", ()),
                            apart)
    src = Source(GEN_WAY, f"{WAY_RULING}, a ramp of his", ())
    for vs, edges in _his_ramps(planar, level, air, caps["road"]):
        mine = _from_locked(*({v: m[v] for v in vs & m.keys()} for m in (level, air)),
                            xy_of, caps["road"], storey_m(law), tol)
        if not mine:
            continue
        for v, (lo, hi) in mine.items():
            a, b = freed.get(v, (lo, hi))
            freed[v] = (min(a, lo), max(b, hi))
        for a, b in sorted(e for e in edges if mine.keys() & set(e)):
            d = float(exact.hypot_array(*np.subtract(
                planar.vertices[a].xy, planar.vertices[b].xy)[:, None])[0])
            # (no steeper than a road, or than he built it there)
            most = max(caps["road"] * d, abs(level[a] - level[b])
                       if a in level and b in level else 0.0)
            rows.append(Linear(((a, 1.0), (b, -1.0)), -most, most, src))
        off = {v: (hi - level[v], lo - level[v]) for v, (lo, hi) in mine.items()}
        v = max(off, key=lambda v: max(map(abs, off[v])))
        out.append({"kind": "ramp", "way": "of his", "off_m": round(max(off[v], key=abs), 3),
                    "over_m": round(max(exact.dist(xy_of[v], xy_of[q])
                                        for q in mine), 1),
                    "at": list(xy_of[v]), "vertices": len(mine),
                    "holders": sorted({ref[v] for v in mine})})
    head = {**dict.fromkeys(give, WAY_YIELD), **dict.fromkeys(freed, WAY_LOCK)}
    cs = ConstraintSet.from_rows([*(_dc.replace(x, source=_dc.replace(x.source, ruling=head[x.v]))
                                    if isinstance(x, Pin) and x.v in head else x
                                    for x in cs.rows()), *rows, *(
        Band(v, *q, Source(GEN_WAY, f"{WAY_RULING}, toward the locked airside", ()))
        for v, q in sorted(freed.items()))])
    return cs, sorted(out, key=lambda q: -abs(q["off_m"]))
