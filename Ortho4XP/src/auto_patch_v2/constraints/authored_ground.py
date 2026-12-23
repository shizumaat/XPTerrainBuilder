"""ONE SHIFT PER STRUCTURE of a pack's authored ground (owner 2026-12-20:
"moving the whole authored complex and mesh patch to minimize the required
grade between it and runways"; ``airport/authored_ground``, spec
msfs-terrain-schema2 §2).

The airside contacts of every structure -- the ANCHORS of the airside solve --
and the runways they are reached from stand on the route graph; between two of
them the law grants a height difference (the route's budget).  One linear program
over all structures together (:func:`_lean`): the least height no shift can meet
within law, on the anchor with the least evidence behind it (``authored_anchor_wrong``:
one no legal grade reaches is a wrong anchor, owner RULINGS 2026-12-23e),
then the least largest grade, then the shifts nearest the terrain's own fit
("better match the real terrain in a way that allows legal taxiway grading"),
and of what is left the least total deviation.  A structure no route reaches
takes the terrain fit.

THE FILE RANKS ABOVE THE THRESHOLD HEIGHTS (owner RULINGS 2026-12-20a):
where no shift gives a legal route with the thresholds where they stand,
they are moved by the least total amount that gives one (:func:`_pull`), the
runways' own profile laws held, and the shifts are chosen again.

:func:`with_shift` is the ONE site that puts a shift on the map and
:func:`with_thresholds` the one that puts the moved heights on the airport;
nothing else is tilted or split.
"""
from __future__ import annotations

import dataclasses as _dc
import functools as _ft
import math
import time
import typing as _t

import highspy
import numpy as np
import shapely

from ..geom.authored_ground import NEAR_M, STEP_M, Ground, outward
from ..geom.exact import hypot, hypot_array
from ..geom.parts import polygon_parts_with_area
from ..law import Law
from ..law.tables import road_family_roles, role_cap, rolled_on_roles, storey_m
from ..model.airport import Airport
from ..model.constraints import Diff
from ..model.planar import PlanarMap
from ..model.structures import AUTHORED_MARK, OBJECT_FLOOR_REF

__all__ = ["Shifts", "shifts", "with_shift", "with_thresholds", "record", "said",
           "lines"]

#: the contacts and the runway points a contact is paired with (the nearest by
#: route): a farther one is bounded through these
_NEAREST = 8
#: contacts this near stand beside each other (m); also the first reach of
#: :func:`_hop`'s search, which widens until it finds one
_HOP_M = 50.0
#: the step the survey is read at outside the end of a bridge (m)
_END_STEP_M = 2.0
#: ``RunwayEnd.pin_source`` of an end the file's contacts moved
PIN_SOURCE = "authored_ground"
#: what an anchor's height rests on, the least first (:attr:`_Net.e`)
_EVIDENCE = ("a pad of ours, its level found from what it fronts",
             "models whose height was found, not stated", "the deck at a bridge's end",
             "his ground")


@_dc.dataclass(frozen=True)
class Shifts:
    """The shifts (m, to 0.001), the terrain fit of every structure, the
    structures no route reached, the runways' end heights where any was
    moved (``runway -> (first end, second end)``, else empty) and the moves
    (``(runway, end, metres)``); ``facts`` what was read and how long it took."""

    of: _t.Mapping[int, float]
    terrain: _t.Mapping[int, float]
    terrain_only: tuple[int, ...]
    thresholds: _t.Mapping[str, tuple[float, float]]
    moves: tuple[tuple[str, str, float], ...]
    facts: _t.Mapping[str, _t.Any]

    def line(self) -> str:
        v = sorted(s for s in self.of.values())
        if not v:
            return "no structure with a height"
        f = self.facts
        return (f"{len(v)} structure(s) moved: {v[0]:+.3f} .. {v[-1]:+.3f} m, median "
                f"{float(np.median(v)):+.3f}; {len(self.terrain_only)} by the terrain alone "
                f"(authored_shift_terrain_only); {f['points']} airside contact(s) on "
                f"{f['pairs']} route(s), {f['no_route']} with none "
                f"(authored_contact_no_route), steepest {100.0 * f['grade']:.2f} %, not within "
                f"law {f['slack_m']:.3f} m; {len(self.moves)} threshold(s) moved "
                f"({f['routes_s']:.1f} s routes, {f['lp_s']:.1f} s LP)")


class _Net(_t.NamedTuple):
    """The contacts and their routes: per point its structure, authored
    height, length, evidence (:data:`_EVIDENCE`) and place; per route its point,
    its other point (``-1``: a runway's), its runway point, its metres and its
    law budget."""

    k: np.ndarray
    a: np.ndarray
    w: np.ndarray
    e: np.ndarray
    xy: np.ndarray
    i: np.ndarray
    j: np.ndarray
    r: np.ndarray
    d: np.ndarray
    b: np.ndarray


def shifts(pm: PlanarMap, law: Law, airport: Airport) -> Shifts:
    """The shifts of ``pm.authored_ground`` (module doc), ``pm`` the planar
    map before any shift and before the target channels."""
    from .runway_chord import with_runway_chord
    g = pm.authored_ground
    terrain, kept = _seated(g, law, airport)
    t0 = time.perf_counter()
    ref = with_runway_chord(pm, law, airport)
    level = _profile(ref, law, airport)
    net, runway, routed, no_route = _net(ref, law, airport, level)
    t1 = time.perf_counter()
    z = np.array([level[v] for v in runway], float)
    of, slack, grade, off = _lean(net, z, terrain, g)
    ends, moves = {}, ()
    if slack > _MET:
        ends, moves = _pull(ref, law, airport, net, runway)
        if ends:
            level = _profile(ref, law, with_thresholds(airport, ends, moves))
            z = np.array([level[v] for v in runway], float)
            of, slack, grade, off = _lean(net, z, terrain, g)
    alone = tuple(k for k in g.moving() if k not in of)
    of = {k: round(float(of.get(k, terrain[k])), 3) for k in g.moving()}
    return Shifts(of, terrain, alone, ends, moves, {
        "points": routed, "pairs": len(net.i), "no_route": no_route,
        "grade": grade, "slack_m": slack,
        "wrong": [(int(net.k[n]), *map(float, net.xy[n]), round(float(off[n]), 3),
                   _EVIDENCE[int(net.e[n])]) for n in np.flatnonzero(np.abs(off) > STEP_M)],
        "as_delivered": kept, "routes_s": t1 - t0, "lp_s": time.perf_counter() - t1,
        "inputs": [sorted((int(k), round(float(a), 3)) for k, a in zip(net.k, net.a, strict=True)),
                   [round(float(v), 2) for v in sorted(z)],
                   [round(float(np.sum(x)), 2) for x in (net.d, net.b)]]})


def _net(ref: PlanarMap, law: Law, airport: Airport, level: _t.Mapping[int, float]
         ) -> tuple[_Net, list[int], int, int]:
    """The contacts' routes, the runway vertices they end at, how many contacts
    are on a route and how many reach neither a runway nor another structure: one
    point per airside contact line (the route graph's vertex on it nearest its
    middle) and one at either end of a long one (:data:`_HOP_M`; on pavement no
    centreline serves, the graph's vertex a straight line over the pavement
    reaches first, :func:`_hop`), each paired with the nearest contacts of OTHER
    structures and the nearest places a taxi centreline meets a runway (``level``: the runways'
    target profiles).  Two contacts BESIDE each other on one
    pavement are held within its cap over the straight line between them as
    well (no metres: the law's alone, no grade to lessen), two of one structure
    where they stand further apart than that; and the end of a bridge and his
    own ground along it are one place.  A hop to a centreline that leaves the
    pavement is no way (MEASURED KDFW: 8,820 of 33,041, one from an apron in a
    cut across a lot to the taxiway 4 m over it)."""
    from .routes import LATERAL, route_neighbours, routes
    from .taxi_trend import taxi_chains
    from .water_deck import anchors
    g = routes(ref, law, airport)
    plan, cap = _pavement(ref, law)
    xy = np.array([ref.vertices[v].xy for v in range(g.n_planar)] + g.foot_xy.tolist())
    on = (g.kind != LATERAL) | shapely.covers(plan, shapely.linestrings(
        np.stack([xy[g.a], xy[g.b]], axis=1)))
    g = _dc.replace(g, **{f: getattr(g, f)[on] for f in ("a", "b", "length", "cap", "kind",
                                                       "face") if len(getattr(g, f)) == len(on)},
                    nodes=g.nodes & {*g.a[on].tolist(), *g.b[on].tolist()})
    hop = _hop(ref, g, plan, cap)
    shape = {s.n: s for s in ref.authored_ground.of("contact")}
    rank = _evidence(ref.authored_ground)
    met: list[tuple[_t.Any, float]] = []       # every anchored contact and its pavement's cap
    # (vertex, structure, a, length, the hop's metres and budget, evidence, place, contact)
    pts: list[tuple] = []
    found = 0
    still = _dc.replace(ref, authored_shift=dict.fromkeys(ref.authored_ground.moving(), 0.0))
    for a in anchors(still, law, {}):
        k = shape[int(a.end[1:])].structure if a.object_id.startswith(AUTHORED_MARK) else -1
        if k < 0:
            continue
        found += 1
        line, n = shapely.LineString(a.line), int(a.end[1:])
        on = [(v not in g.nodes, line.project(shapely.Point(ref.vertices[v].xy)), v, z)
              for v, z in zip(a.stations, a.station_tops, strict=True)]
        ways = {min(on, key=lambda q: (q[0], abs(q[1] - 0.5 * line.length), q[2]))[2:]}
        if line.length > _HOP_M:
            ways |= {f(on, key=lambda q: (q[1], q[2]))[2:] for f in (min, max)}
        if (c := cap(a.stations[0])) is not None:
            met.append((shape[n], c))
        for v, z in sorted(ways):
            near = hop(v)
            if near is not None:
                pts.append((near[0], k, float(z), line.length / len(ways), *near[1:],
                            rank(shape[n]), *ref.vertices[v].xy, n))
    at: dict[int, list[int]] = {}
    of_k: dict[int, set[int]] = {}
    for n, (v, k, *_more) in enumerate(pts):
        at.setdefault(v, []).append(n)
        of_k.setdefault(k, set()).add(v)
    own = {v: frozenset.intersection(*(frozenset(of_k[pts[n][1]]) for n in ns))
           for v, ns in at.items()}

    def row(n: int, m: int, r: int, d: float, b: float) -> tuple:
        ends = [pts[q] for q in (n, m) if q >= 0]
        return n, m, r, d + sum(q[4] for q in ends), b + sum(q[5] for q in ends)
    rows = [row(n, m, -1, 0.0, 0.0) for ns in at.values() for n in ns for m in ns
            if n < m and pts[n][1] != pts[m][1]]           # two structures at one place
    for u, v, d, b in route_neighbours(g, at, math.inf, _NEAREST, targets=at, exclude=own,
                                       chunk=64):
        rows += [row(n, m, -1, d, b) for n in at[u] for m in at[v] if pts[n][1] != pts[m][1]]
    mouths = level.keys() & {v for c in taxi_chains(ref, law) for v in c.pins}
    index: dict[int, int] = {}
    rows += [row(n, -1, index.setdefault(v, len(index)), 0.0, 0.0)
             for v in sorted(at.keys() & level.keys()) for n in at[v]]
    left = set(at)
    for targets in (mouths, level):                        # no centreline: any runway vertex
        for u, v, d, b in route_neighbours(g, left, math.inf, _NEAREST, targets=targets,
                                           chunk=64) if targets else ():
            u, v = (u, v) if u in at and v in targets else (v, u)
            left.discard(u)
            rows += [row(n, -1, index.setdefault(v, len(index)), d, b) for n in at[u]]
    no_route = found - len({pts[n][9] for r in rows for n in r[:2] if n >= 0})
    lines = shapely.STRtree([s.line for s, _c in met])
    for n, m in lines.query(lines.geometries, predicate="dwithin", distance=_HOP_M).T:
        (s, c), (o, c_o) = met[n], met[m]
        way = shapely.shortest_line(s.line, o.line)
        if n < m and plan.covers(way):
            a, b = (float(e.at([xy])[0]) for e, xy in zip((s, o), way.coords, strict=True))
            if s.structure == o.structure and abs(a - b) <= min(c, c_o) * way.length + STEP_M:
                continue
            rows.append((len(pts), len(pts) + 1, -1, 0.0, min(c, c_o) * way.length))
            pts += [(-1, e.structure, z, e.line.length, 0.0, 0.0, rank(e), *xy, e.n)
                    for e, z, xy in zip((s, o), (a, b), way.coords, strict=True)]
    flush = float(law.tables.structures.bridge.deck_flush_m)
    for e, s, z, h in ref.authored_ground.at_ends:
        rows.append((len(pts), len(pts) + 1, -1, 0.0, flush))
        pts += [(-1, k, a, e.line.length, 0.0, 0.0, r, *e.line.centroid.coords[0], e.n)
                for k, a, r in ((e.structure, z, 2), (s.structure, h, 3))]
    q = np.array(rows, float).reshape(-1, 5)
    p = np.array(pts, float).reshape(-1, 10)
    return _Net(p[:, 1].astype(int), p[:, 2], p[:, 3], p[:, 6].astype(int), p[:, 7:9],
                *(q[:, c].astype(int) for c in range(3)), q[:, 3], q[:, 4]
                ), list(index), found - no_route, no_route


def _evidence(g: Ground) -> _t.Callable[[_t.Any], int]:
    """``rank(contact)``: what the height of the ground it is the edge of rests
    on (:data:`_EVIDENCE`)."""
    found, ours = {n for p in g.pads for n in p["n"]}, g.unstated()
    land = list(g.ground())
    tree = shapely.STRtree([s.polygon for s in land])

    def rank(c) -> int:
        on = {land[int(i)].n for i in tree.query(c.line, predicate="dwithin", distance=STEP_M)
              if land[int(i)].structure == c.structure}
        if on and on <= g.added:
            return 0 if on & found else 2
        return 1 if c.structure in ours else 3
    return rank


def _beside(g: Ground) -> dict[int, int]:
    """Per bridge the structure of his ground that comes to its ends."""
    his = [s for s in g.ground() if s.n not in g.added]
    met = [(e.structure, s.structure, s.polygon.area) for e in g.bridge_ends for s in his
           if s.structure != e.structure and e.line.dwithin(s.polygon, 2.0 * NEAR_M)]
    return {k: s for k, s, _m2 in sorted(met, key=lambda q: q[2])}


def _pavement(ref: PlanarMap, law: Law) -> tuple[_t.Any, _t.Callable[[int], "float | None"]]:
    """The airside pavement in one shape (within ``NEAR_M``, prepared), and
    ``cap(v)``: the least cap of what stands on it at ``v`` (``None``:
    nothing)."""
    from .precedence import face_cap
    from .routes import route_roles
    from .unrouted_pavement import _face_poly
    roles = route_roles(law)
    plan = shapely.union_all([_face_poly(ref, f) for f, face in ref.faces.items()
                              if face.role in roles]).buffer(NEAR_M)
    shapely.prepare(plan)

    def cap(v: int) -> "float | None":
        return min((c[0] for f in ref.vertices[v].incident_faces if ref.faces[f].role in roles
                    and (c := face_cap(law, ref.faces[f], ref)) is not None), default=None)
    return plan, cap


def _hop(ref: PlanarMap, g, plan, cap) -> _t.Callable[[int], "tuple[int, float, float] | None"]:
    """``hop(v) -> (a vertex of the route graph ``g``, metres, law budget)``:
    ``v`` itself where it stands on the graph, else the nearest one a straight
    line over the airside pavement ``plan`` reaches, at the ``cap`` at ``v``
    (an apron with no centreline is on no route of the graph); ``None``:
    none.  Such a line stays on one part of ``plan``: only that part's
    vertices are tried, nearest first."""
    from .geometry import chord_samples_hit
    parts = shapely.get_parts(plan)
    tree = shapely.STRtree(parts)
    shapely.prepare(plan)
    ids = np.array(sorted(v for v in g.nodes if v < g.n_planar), int)
    xy = np.array([ref.vertices[v].xy for v in ids], float).reshape(-1, 2)
    node, part = tree.query(shapely.points(xy), predicate="within")
    on = {k: node[part == k] for k in np.unique(part)}      # part -> its graph vertices

    def hop(v: int) -> "tuple[int, float, float] | None":
        if v in g.nodes:
            return v, 0.0, 0.0
        top = cap(v)
        at = shapely.Point(ref.vertices[v].xy)
        mine = np.concatenate([on.get(k, ()) for k in tree.query(at, predicate="within")]
                              + [np.zeros(0, int)]).astype(int) if top is not None else ()
        if not len(mine):
            return None
        d = hypot_array(xy[mine, 0] - at.x, xy[mine, 1] - at.y)
        order = mine[np.argsort(d, kind="stable")]
        lo, hi = 0, 64
        while lo < len(order):
            to = xy[order[lo:hi]]
            ways = np.stack([np.broadcast_to((at.x, at.y), to.shape), to], axis=1)
            live = np.flatnonzero(chord_samples_hit(plan, ways))
            if (seen := live[shapely.covers(plan, shapely.linestrings(ways[live]))]).size:
                w = order[lo + seen[0]]
                far = hypot(float(xy[w, 0] - at.x), float(xy[w, 1] - at.y))
                return int(ids[w]), far, top * far
            lo, hi = hi, 4 * hi
        return None
    return hop


# ── the linear programs ───────────────────────────────────────────────────

#: a height the programs read as none (m, their own arithmetic)
_MET = 1e-5
#: the steps in which a shift off the terrain counts for more (:func:`_lean`)
_SHARE_M, _SHARES = 0.1, 100


class _Lp:
    """One linear program solved for several aims in order, each held at its
    least while the next is sought."""

    def __init__(self) -> None:
        self.h, self.n = highspy.Highs(), 0
        self.h.setOptionValue("output_flag", False)

    def cols(self, n: int, lo: float = -highspy.kHighsInf, hi: float = highspy.kHighsInf
             ) -> np.ndarray:
        self.h.addVars(n, np.full(n, lo), np.full(n, hi))
        self.n += n
        return np.arange(self.n - n, self.n)

    def at_most(self, terms: _t.Sequence[tuple[np.ndarray, _t.Any]], hi) -> None:
        """``sum coef * x[cols] <= hi`` row by row: every term's ``cols`` (a
        negative one: no term) and ``coef`` one per row, or one column of
        them per row (two-dimensional)."""
        m = len(hi)
        if not m:
            return
        c = np.column_stack([np.asarray(c).reshape(m, -1) for c, _v in terms])
        v = np.column_stack([np.broadcast_to(np.asarray(v, float).reshape(
            (m, -1) if np.ndim(v) else (1, 1)), np.asarray(c).reshape(m, -1).shape)
            for c, v in terms])
        use = (c >= 0) & (v != 0.0)
        start = np.r_[0, np.cumsum(use.sum(axis=1))[:-1]]
        self.h.addRows(m, np.full(m, -highspy.kHighsInf), np.asarray(hi, float), int(use.sum()),
                       start.astype(np.int32), c[use].astype(np.int32), v[use])

    def least(self, cols: np.ndarray, w=1.0) -> tuple[float, np.ndarray]:
        cost = np.zeros(self.n)
        cost[cols] = w
        unit = cost.max() or 1.0            # (a plan's m2 against 1: MEASURED KDFW, no optimum)
        cost /= unit
        self.h.changeColsCost(self.n, np.arange(self.n, dtype=np.int32), cost)
        self.h.run()
        if self.h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
            self.h.clearSolver()            # (from the last aim's basis: MEASURED KDFW)
            self.h.run()
        if self.h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
            raise RuntimeError("authored ground: the shift program ended "
                               f"{self.h.modelStatusToString(self.h.getModelStatus())}")
        x = np.asarray(self.h.getSolution().col_value, float)
        got = float(cost @ x)
        self.at_most([(np.arange(self.n)[None], cost[None])], [got + 1e-7 * (1.0 + abs(got))])
        return got * unit, x


class _Heights:
    """The program's heights: a shift per structure and what each point keeps
    off it (``over`` / ``under``), with every route's height difference
    within its budget.  ``coef``: the metres a runway point answers per metre
    of every threshold's move (``moves``: their columns)."""

    def __init__(self, net: _Net, z: np.ndarray,
                 coef: "np.ndarray | None" = None) -> None:
        self.net, self.lp = net, _Lp()
        self.ids = sorted(set(net.k[net.i]) | set(net.k[net.j[net.j >= 0]]))
        col = {k: n for n, k in enumerate(self.ids)}
        lp, inner = self.lp, net.j >= 0
        self.s = lp.cols(len(self.ids))
        k = np.array([col.get(q, -1) for q in net.k], int)
        self.over, self.under = lp.cols(len(net.k), 0.0), lp.cols(len(net.k), 0.0)
        self.moves = lp.cols(coef.shape[1]) if coef is not None else np.zeros(0, int)
        # D = (a_i + s + over_i - under_i) - (the other point's, or the runway's z)
        # (a structure's own shift is on neither side of two points of it)
        far = np.where(inner, net.j, 0)
        s = np.where(k >= 0, self.s[k], -1)
        both = inner & (net.k[net.i] == net.k[far])
        self.terms = [(np.where(both, -1, s[net.i]), 1.0),
                      (self.over[net.i], 1.0), (self.under[net.i], -1.0),
                      (np.where(inner & ~both, s[far], -1), -1.0),
                      *((np.where(inner, c[far], -1), v) for c, v in (
                          (self.over, -1.0), (self.under, 1.0)))]
        if coef is not None:
            self.terms.append((np.where(inner[:, None], -1, self.moves[None]),
                               -coef[np.where(inner, 0, net.r)]))
        self.base = net.a[net.i] - np.where(inner, net.a[far], z[net.r] if z.size else 0.0)
        self.within(net.b)

    def within(self, hi, more: _t.Sequence = ()) -> None:
        """``|D| <= hi`` (plus ``more`` terms)."""
        self.lp.at_most([*self.terms, *more], hi - self.base)
        self.lp.at_most([*((c, -np.asarray(v)) for c, v in self.terms), *more], hi + self.base)

    def slack(self) -> float:
        """The least height no shift can meet within law, by the contacts'
        length, on those with the least evidence (:attr:`_Net.e`); its metres
        at the worst contact."""
        most = 0.0
        for r in sorted(set(self.net.e.tolist()), reverse=True):
            on = self.net.e == r
            e = np.r_[self.over[on], self.under[on]]
            _total, x = self.lp.least(e, np.r_[self.net.w[on], self.net.w[on]])
            most = max(most, float(x[e].max(initial=0.0)))
        return most


def _room_of(g: Ground, ids: _t.Sequence[int]) -> np.ndarray:
    """What each structure takes up in plan, his ground and his models, as a
    share of the largest; next to nothing for the bare end of a ramp."""
    m2 = dict.fromkeys(ids, 0.0)
    for k, a in (*((s.structure, s.polygon.area) for s in g.ground()),
                 *((p.group, 0.5 * p.size * p.size) for p in g.placed)):
        if k in m2:
            m2[k] += a
    w = np.array([m2[k] for k in ids])
    return np.maximum(w / max(w.max(initial=0.0), 1e-9), 1e-3)


def _lean(net: _Net, z: np.ndarray, terrain: _t.Mapping[int, float], g: Ground
          ) -> tuple[dict[int, float], float, float, np.ndarray]:
    """``(shifts, the height no shift meets, the steepest route, what each
    point keeps off its height)`` with the
    runway points at ``z`` (module doc).  With his outlines (``g``): of the
    legal shifts the one nearest the terrain -- every ``_SHARE_M`` further off
    counts for more, as squares do, so that two that cannot both have theirs
    share it, each by the plan it takes up (:func:`_room_of`: a terminal is not
    held down by a kerb), and of a bridge the one nearest his ground at its ends
    (:func:`_beside`: his file states the difference) -- not the one of the least
    grade (owner 2026-12-20 16:39Z "to better match the real terrain in a way that allows legal
    taxiway grading"; MEASURED: the least grade stood KDFW's terminals 2.7 m
    under and KPHX's 1.8 m over what the author drew, both legal without)."""
    if not len(net.i):
        return {}, 0.0, 0.0, np.zeros(len(net.k))
    survey = g.outlines is not None
    h = _Heights(net, z)
    lp, slack = h.lp, h.slack()
    top = lp.cols(1, 0.0)
    h.within(np.where(net.d > 0.0, 0.0, net.b), [(np.full(len(net.i), top[0]), -net.d)])
    grade = None if survey else lp.least(top)[0]
    by = _beside(g)
    j = np.array([h.ids.index(by[k]) if by.get(k) in h.ids else -1 for k in h.ids], int)
    t = np.where(j < 0, [terrain[k] for k in h.ids], 0.0)
    u = np.array([lp.cols(len(t), 0.0, _SHARE_M) for _n in range(_SHARES - 1)]
                 + [lp.cols(len(t), 0.0)])
    for sign in (1.0, -1.0):
        lp.at_most([(h.s, sign), (np.where(j < 0, -1, h.s[j]), -sign),
                    (u.T, np.full(u.T.shape, -1.0))], sign * t)
    lp.least(u.ravel(), np.outer(np.arange(_SHARES) + 0.5, _room_of(g, h.ids)).ravel())
    q = lp.cols(len(net.i), 0.0)
    h.within(np.zeros(len(net.i)), [(q, -1.0)])
    _total, x = lp.least(q, np.where(net.j >= 0, 0.5 * (net.w[net.i] + net.w[net.j]),
                                     net.w[net.i]))
    if grade is None:
        grade = lp.least(top)[0]            # what the shift asks for
    return ({k: float(x[c]) for k, c in zip(h.ids, h.s, strict=True)}, slack, grade,
            x[h.over] - x[h.under])


def _pull(ref: PlanarMap, law: Law, airport: Airport, net: _Net, runway: _t.Sequence[int]
          ) -> tuple[dict[str, tuple[float, float]], tuple[tuple[str, str, float], ...]]:
    """THE LEAST THRESHOLD MOVE that leaves the least height unmet (module
    doc): ``(every runway's end heights, the moves)``, both empty where none
    helps.  A runway point answers a threshold by its target profile, read
    with that end moved; the answer is read again at the heights found."""
    from .runway_chord import _chords
    was = {r: (c.z0, c.z1) for r, c in _chords(ref, law, airport)[0].items()}
    ends = [(r, e) for r in sorted(was) for e in (0, 1)]
    start = np.array([was[r][e] for r, e in ends])
    at, step = start.copy(), 0.01

    def heights(v) -> dict[str, tuple[float, float]]:
        return {r: (float(v[2 * n]), float(v[2 * n + 1])) for n, r in enumerate(sorted(was))}
    for _again in range(3):
        now = with_thresholds(airport, heights(at))
        z = _profile(ref, law, now) | _control(ref, law, now)
        vs = {v: n for n, v in enumerate(z)}
        coef = np.zeros((len(vs), len(ends)))
        for n in range(len(ends)):
            then = with_thresholds(airport, heights(at + step * (np.arange(len(ends)) == n)))
            moved = _profile(ref, law, then) | _control(ref, law, then)
            coef[[vs[v] for v in z], n] = [(moved[v] - z[v]) / step for v in z]
        h = _Heights(net, np.array([z[v] for v in runway]),
                     coef[[vs[v] for v in runway]])
        lp = h.lp
        rows, hi = _profile_rows(ref, law, now, z, vs, coef)
        if len(hi):
            lp.at_most([(np.broadcast_to(h.moves, rows.shape), rows)], hi)
        h.slack()
        size, most = lp.cols(len(ends), 0.0), lp.cols(1, 0.0)
        for sign in (1.0, -1.0):
            lp.at_most([(h.moves, sign), (size, -1.0)], sign * (start - at))
        lp.at_most([(size, 1.0), (np.full(len(ends), most[0]), -1.0)], np.zeros(len(ends)))
        lp.least(size)
        _m, x = lp.least(most)
        at = at + x[h.moves]
        if np.abs(x[h.moves]).max(initial=0.0) < 5e-4:
            break
    at = start + np.round(at - start, 3)
    moves = tuple((r, next(w for w in airport.runways if w.id == r).ends[e].name,
                   round(float(d), 3)) for (r, e), d in zip(ends, at - start, strict=True)
                  if abs(d) >= 5e-4)
    return (heights(at), moves) if moves else ({}, ())


def _profile(ref: PlanarMap, law: Law, airport: Airport) -> dict:
    from .runway_chord import runway_chord_targets
    return runway_chord_targets(ref, law, airport)


def _control(ref: PlanarMap, law: Law, airport: Airport) -> dict[tuple, float]:
    """The height of every control point of the runways' target profiles
    (the two thresholds, the crossings, the tile seams), ``(runway,
    station)`` in station order."""
    from .runway_chord import fitted_chords
    return {(r, s): z for r, c in sorted(fitted_chords(ref, law, airport)[0].items())
            for s, z in ((c.s0, c.z0), *c.knots, (c.s1, c.z1))}


def _profile_rows(ref: PlanarMap, law: Law, airport: Airport, z: _t.Mapping,
                  vs: _t.Mapping, coef: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The runways' profile laws on the moves, ``rows @ moves <= hi``: the
    longitudinal caps of the target profile ``z``, and at every control
    point a grade change the law's vertical curve can round within the two
    grades that meet there (the target turns sharply; the built runway is
    held to the curve).  None is made worse than it stands."""
    from ..law.tables import runway_vertical_curve_bound
    from .runway_profile import runway_profile
    laws = [(((r.a, 1.0), (r.b, -1.0)), float(r.ceiling or r.cap) * r.d)
            for r in runway_profile(ref, law, airport) if isinstance(r, Diff)]
    for rw in airport.runways:
        own = [k for k in z if isinstance(k, tuple) and k[0] == rw.id]
        curve = getattr((getattr(ref, "runway_caps", None) or {}).get(rw.id), "curve_k_m", None)
        for p, c, n in zip(own, own[1:], own[2:], strict=False):
            d1, d2 = c[1] - p[1], n[1] - c[1]
            most = runway_vertical_curve_bound(law, 0.5 * (d1 + d2), rw.code_number, rw.code_letter,
                                               yield_k_m=curve)
            if most is not None:
                laws.append((((p, 1.0 / d1), (c, -(1.0 / d1 + 1.0 / d2)), (n, 1.0 / d2)), most))
    rows, hi = [], []
    for terms, most in laws:
        if not all(v in z for v, _c in terms):
            continue
        now = sum(c * z[v] for v, c in terms)
        row = sum(c * coef[vs[v]] for v, c in terms)
        rows += [row, -row]
        hi += [max(most - now, 0.0), max(most + now, 0.0)]
    return np.array(rows).reshape(-1, coef.shape[1]), np.array(hi)


def with_thresholds(airport: Airport, ends: _t.Mapping[str, tuple[float, float]],
                    moves: tuple = ()) -> Airport:
    """``airport`` with the runways of ``ends`` pinned at those heights (as
    it is with none); ``moves`` what was moved of them."""
    if not ends:
        return airport
    return _dc.replace(airport, threshold_moves=tuple(moves), runways=tuple(
        r if r.id not in ends else _dc.replace(r, ends=tuple(
            _dc.replace(e, threshold_elev_m=float(h), pin_source=PIN_SOURCE)
            for e, h in zip(r.ends, ends[r.id], strict=True))) for r in airport.runways))


def _dem(airport: Airport, xs, ys) -> np.ndarray:
    many = getattr(airport.dem, "z_many", None)
    if callable(many):
        return np.asarray(many(np.asarray(xs, float), np.asarray(ys, float)), float)
    return np.array([airport.dem.z(float(x), float(y)) for x, y in zip(xs, ys, strict=True)])


def _seated(g, law: Law, airport: Airport) -> tuple[dict[int, float], list]:
    """``(terrain fit, kept as delivered)``: :func:`_terrain`'s, but for a
    structure that would move over a storey more than the rest do with no
    second witness (contract C2): its edge agrees with itself on it, or the
    nearest structure whose edge does agree moves within a storey of it (the
    survey under the whole quarter lies off his; MEASURED KPHX, whose west is
    7 m under his: 15 that sloped were left 3 to 5 m up, 1,432 m of edge).
    With none the survey there is a cut, a bank or a building's, no level of
    its ground: it moves as the rest, ``(structure, metres not moved, x, y)``;
    so does one that nothing can be read of.  One of models whose height was
    only found (``Ground.unstated``) states nothing the survey could be wrong about:
    it moves as the survey says, and a bridge as its ends do."""
    fit = _terrain(g, law, airport)
    land = {s.structure for s in g.ground()}
    if not land or g.outlines is None:
        return {k: m for k, (m, _s) in fit.items()}, []
    rest = float(np.median([fit[k][0] for k in sorted(land)]))
    agree = float(law.tables.emit.terrace.pad_terrace_floor_m)
    of = {k: shapely.union_all([s.polygon for s in g.ground() if s.structure == k]) for k in land}
    sure = [k for k in sorted(land) if fit[k][1] <= agree]
    tree = shapely.STRtree([of[k] for k in sure])

    def alone(k: int) -> bool:
        if k not in land or not sure:
            return True
        near = sure[int(tree.nearest(of[k]))]
        return abs(fit[k][0] - fit[near][0]) > storey_m(law)
    found = g.unstated().keys() | {e.structure for e in g.bridge_ends}
    kept = [k for k, (m, spread) in fit.items() if abs(m - rest) > storey_m(law) and (
        k not in land or spread > agree) and k not in found and alone(k)]
    lost = {k for k, (_m, spread) in fit.items() if math.isinf(spread)}
    kept = [k for k in kept if k not in lost]
    where = {p.group: p.xy for p in g.placed} | {
        s.structure: s.polygon.representative_point().coords[0] for s in g.ground()}
    return ({k: rest if k in lost or k in kept else m for k, (m, _s) in fit.items()},
            [(k, round(fit[k][0] - rest, 2), *map(float, where[k])) for k in kept])


def _terrain(g, law: Law, airport: Airport) -> dict[int, tuple[float, float]]:
    """Per structure ``(median, spread p10 to p90)`` of DEM minus authored
    height where its ground meets the surroundings at its own level: the
    outline of its pads, ramps and roads where nothing of his lies beside it,
    and its airside contacts; with none, its road contacts; with none, its wall
    tops; with none, its floors.  Never a cut's floor nor a wall's low side
    else: a cut lies under the terrain on purpose (master 2026-12-20).  One of
    models alone: where they stand, his ground there or their lowest point.
    What meets the airside stands where it does most: ground of his a storey
    under that is not read (his road and garage floors under a terminal's apron);
    where its airside contacts agree with each other they alone are read (the
    touch points set the height: MEASURED KDFW, a pad 319 m along the apron was
    left 3.8 m under it for the drop at its far side).
    A bridge: where its ends meet the survey (:func:`_ends_terrain`).
    The spread is infinite where nothing could be read."""
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    gap = NEAR_M
    pad_floor = float(law.tables.emit.terrace.pad_terrace_floor_m)
    by: dict[int, list] = {}
    for s in g.shapes:
        if s.z and not s.derived:
            by.setdefault(s.structure, []).append(s)
    out = {}

    def read(lines) -> tuple[float, float]:
        off = [np.zeros(0)]
        for s, geom in lines:
            for ln in shapely.get_parts(geom):
                n = max(1, int(math.ceil(ln.length / step)))
                xy = shapely.get_coordinates(ln.interpolate((np.arange(n) + 0.5) / n,
                                                            normalized=True))
                off.append(_dem(airport, xy[:, 0], xy[:, 1]) - s.at(xy))
        return _middle(np.concatenate(off))
    for k, shapes in by.items():
        rim = shapely.MultiPolygon(polygon_parts_with_area(shapely.union_all(
            [s.polygon for s in shapes if s.kind in ("pad", "floor", "deck")]))
            ).boundary.buffer(0.1)
        walls = shapely.union_all([s.line for s in shapes if s.kind == "wall"]).buffer(gap)
        lines = [(s, s.polygon.boundary.intersection(rim).difference(walls))
                 for s in shapes if (s.kind == "pad" or s.cls and s.kind == "floor")
                 and s.cls != "cut"]
        met = [(s, s.line) for s in shapes if s.kind == "contact" and s.meets == "airside"]
        if met:
            out[k] = read(met)
            if out[k][1] <= pad_floor:
                continue
            low = min(max(met, key=lambda m: m[1].length)[0].z) - storey_m(law)
            lines = [(s, ln) for s, ln in lines if max(s.z) > low]
        lines = [*lines, *met]
        for pick in ("contact", "wall", "floor"):
            if any(ln.length >= 1.0 for _s, ln in lines):
                break
            lines = [(s, s.polygon.boundary if pick == "floor" else s.line)
                     for s in shapes if s.kind == pick]
        out[k] = read(lines)
    feet: dict[int, list] = {}
    for p in g.placed:
        if p.group not in out and not p.over > pad_floor:
            feet.setdefault(p.group, []).append((*p.foot_xy, p.z + p.foot - np.nan_to_num(p.over)))
    for k, rows in feet.items():
        a = np.array(rows)
        out[k] = _middle(_dem(airport, a[:, 0], a[:, 1]) - a[:, 2])
    land = {s.structure for s in g.ground() if s.n not in g.added}
    ends: dict[int, list] = {}
    for e in g.bridge_ends:
        ends.setdefault(e.structure, []).append(e)
    for k, own in ends.items():
        if k not in land:
            out[k] = _ends_terrain(own, law, airport)
    return {k: out.get(k, (0.0, math.inf)) for k in g.moving()}


def _ends_terrain(ends: _t.Sequence, law: Law, airport: Airport) -> tuple[float, float]:
    """``(median, spread)`` over the ``ends`` of one bridge of how far the
    pavement that meets each stands over the deck there: the lowest that pavement
    no steeper than a taxiway can come down to from the survey anywhere outside
    the end, as far out as the bridge is long -- at its edge the survey dips into
    the cut it spans (MEASURED KDFW: 3 m)."""
    cap = role_cap(law, "primary_parallel").longitudinal
    mid = np.array([np.mean(e.pts, axis=0) for e in ends])
    span = float(hypot_array(*(mid[:, None] - mid).T).max())
    far = np.arange(0.0, span + _END_STEP_M, _END_STEP_M)
    return _middle(np.array([np.nanmax([np.nanmedian(_dem(airport, *(
        np.array(e.pts) + d * outward(e.pts, e.low)).T)) - cap * d for d in far]) - np.mean(e.z)
        for e in ends]))


def _middle(d: np.ndarray) -> tuple[float, float]:
    d = d[np.isfinite(d)]
    return (float(np.median(d)), float(np.ptp(np.percentile(d, [10, 90])))) if d.size else (
        0.0, math.inf)


def with_shift(pm: PlanarMap, of: _t.Mapping[int, float]) -> PlanarMap:
    """``pm`` with every authored height moved by its structure's shift
    (module doc), the undersides our ground stays under (``Shape.derived``)
    with their area's: a reader of those adds none."""
    def low(s):
        d = of.get(s.structure, 0.0)
        return _dc.replace(s, z=tuple(z + d for z in s.z), z2=tuple(
            z + d for z in s.z2)) if s.derived else s
    ground = _dc.replace(pm.authored_ground, shapes=tuple(map(low, pm.authored_ground.shapes)))

    def mine(ref: str) -> "int | None":
        head = OBJECT_FLOOR_REF + AUTHORED_MARK
        k = int(ref[len(head):].split(".")[0]) if ref.startswith(head) else None
        return k if k in of else None

    def floor(f):
        k = mine(f.id)
        if k is None:
            return f
        return _dc.replace(f, faces=f.faces + [0.0, 0.0, of[k]], floor_z=f.floor_z + of[k])

    def cut(c):
        k = mine(c.id)
        return c if k is None else _dc.replace(c, faces=tuple(_dc.replace(
            f, crest=tuple((x, y, z + of[k]) for x, y, z in f.crest)) for f in c.faces))

    def carved(d):
        def path(p):
            by = {i: of.get(k, 0.0) for i, k in p.his}
            return _dc.replace(p, his=(), terrain=tuple(
                (s, z + by.get(i, 0.0)) for i, (s, z) in enumerate(p.terrain)))
        return d if d.carve is None else _dc.replace(d, carve=_dc.replace(
            d.carve, paths=tuple(map(path, d.carve.paths))))
    return _dc.replace(pm, authored_shift=dict(of),
                       decks=tuple(map(carved, pm.decks)),
                       authored_ground=ground,
                       object_floors=tuple(floor(f) for f in pm.object_floors),
                       walled_cuts=tuple(cut(c) for c in pm.walled_cuts))


def record(pm: PlanarMap, z: _t.Sequence[float], law: Law, to_ll,
           moves: _t.Sequence = (), dem=None) -> "dict | None":
    """What the sidecar and the report carry (``None`` without the file): the
    shifts, the thresholds moved (``moves``), every airside contact vertex
    the solved surface ``z`` leaves more than the format's step off its moved
    height (``unmet``: where, how far; ``tile_seam`` on a tile's edge, whose own
    height comes before every other), the same at the road contacts
    (``road_unmet``), the airside contacts our map has only a road or
    groundside pavement at (``airside_contacts_on_road``: road contacts, the
    floor's own level their fixed end), those with no pavement at all
    (``contacts_no_pavement``: no anchor), the road contacts no road reaches,
    the portals under no deck, every pad or floor a runway crosses
    (``on_runway``: the runway keeps its own law there; its area and the
    worst height between the runway and the file), the planar stage's notes,
    our pads where he shaped no ground (``pads``: how each level was
    found, ``airport/underside_grid.with_pads``), and the models that move
    with a structure and what joins them (:func:`_links`)."""
    g, of = pm.authored_ground, pm.authored_shift
    if g is None or of is None:
        return None
    paved = rolled_on_roles(law) | set(law.tables.precedence.runway_family.members)
    roads = set(road_family_roles(law))
    by = {v: {pm.faces[f].role for f in vx.incident_faces} for v, vx in pm.vertices.items()}
    vs = [v for v, r in by.items() if r & (paved | roads)]
    fixed = {v for v in vs if any(str(pm.faces[f].ref).startswith(OBJECT_FLOOR_REF)
                                  for f in pm.vertices[v].incident_faces)}
    tree = shapely.STRtree(shapely.points([pm.vertices[v].xy for v in vs]))
    decks = shapely.union_all([d.polygon for d in g.of("deck")]).buffer(NEAR_M)
    lying = _lying(pm, g, of, z, law, to_ll, dem)
    out: dict = {"file": g.sha256, "converter": g.converter,
                 "shifts": {str(k): s for k, s in sorted(of.items())},
                 "threshold_moves": [list(m) for m in moves],
                 "unmet": [], "tile_seam": [], "road_unmet": [], "airside_contacts_on_road": [],
                 "contacts_no_pavement": [], "road_contacts_no_road": [],
                 "authored_portal_no_deck": [], "on_runway": [],
                 "notes": list(g.notes), "storey_m": storey_m(law)}

    def ll(x, y):
        lat, lon = to_ll(x, y)
        return [round(float(lat), 6), round(float(lon), 6)]
    for c in g.of("contact"):
        on = [vs[int(k)] for k in tree.query(c.line, predicate="dwithin", distance=NEAR_M)]
        mid = c.line.interpolate(0.5, normalized=True)
        at = [f"{c.structure}.{c.n}", *ll(mid.x, mid.y)]
        air = c.meets == "airside" and any(by[v] & paved for v in on)
        on = [v for v in on if by[v] & (paved if air else roads)]
        # beside a contact's end the band's outer corner stands off the line:
        # where the line's own vertices are the author's, they alone are read
        # (a deck's end has none: every vertex on it is)
        if not decks.intersects(c.line):
            on = [v for v in on if v in fixed] or on
        if not on:
            out["contacts_no_pavement" if c.meets == "airside" else
                "road_contacts_no_road"].append(at)
            continue
        if c.meets == "airside" and not air:
            out["airside_contacts_on_road"].append(at)
        for v, top in zip(on, c.at([pm.vertices[v].xy for v in on]) + of[c.structure],
                          strict=True):
            off = float(z[v]) - float(top)
            if abs(off) > STEP_M:
                out["road_unmet" if not air else "tile_seam" if v in pm.seam_vertices
                    else "unmet"].append(
                    [at[0], *ll(*pm.vertices[v].xy), round(off, 3)])
    for q in g.of("portal"):
        if not decks.covers(q.line):
            mid = q.line.interpolate(0.5, normalized=True)
            out["authored_portal_no_deck"].append([f"{q.structure}.{q.n}", *ll(mid.x, mid.y)])
    for k in ("unmet", "tile_seam", "road_unmet"):
        out[k].sort(key=lambda r: -abs(r[3]))
    out["on_runway"] = _on_runway(pm, g, of, z, law, ll)
    out["pads"] = [{**{k: v for k, v in p.items() if k not in ("n", "xy")},
                    "ll": ll(*p["xy"])} for p in g.pads]
    return out | {"lying": lying} | _links(pm, g, of, z, law, to_ll, dem, lying)


#: the fields of a row of the sidecar's ``models`` and ``links``
MODEL = ("name", "lat", "lon", "structure", "how", "size_m", "z", "foot", "over_his", "ours",
         "ours_at_zero", "agl", "dsf", "rows", "foot_ll")
LINK = ("a", "b", "kind", "lat", "lon", "size", "bend_a", "bend_b")


def _ours(pm: PlanarMap, z, xy: np.ndarray, dem) -> np.ndarray:
    """Our solved ground at points, the survey where the map has none."""
    from ..geom.triangulate import surface_at
    h = surface_at(pm, z, *xy.T)[0]
    off = ~np.isfinite(h)
    if dem is not None and off.any():
        h[off] = np.asarray(dem.z_many(*xy[off].T), float)
    return h


def _lying(pm: PlanarMap, g: Ground, of, z, law: Law, to_ll, dem) -> list[dict]:
    """THE LOW MODELS THAT FOLLOW THE GROUND (``Ground.lying``), each cell at
    the height over it that he drew: his kept ground moves by its structure's
    shift, elsewhere ours is the solved one.  Per model its number there
    (``n``), its own and its riders' in ``models``, the ``moves_mm`` of its cells, and
    per cell ``[lat, lon, metres it stands off that height]``
    (``cells``).  One that stands within ``split_tol_m`` of it everywhere by
    its group's shift alone keeps that."""
    tol = float(law.tables.structures.placement.split_tol_m)
    kept = _dc.replace(g, shapes=tuple(
        _dc.replace(s, z=tuple(h + of[s.structure] for h in s.z))
        for s in g.ground() if s.n not in g.added))
    out = []
    for n, b in enumerate(g.lying):
        now = kept.height(b.at_xy)
        if g.ours is not None:
            now[shapely.contains_xy(g.ours, *b.at_xy.T)] = math.nan
        bare = np.isnan(now) & np.isfinite(b.his)
        now[bare] = _ours(pm, z, b.at_xy[bare], dem)
        to = now - b.his
        shift = of[b.structure]
        if not np.isfinite(to).any() or np.nanmax(np.abs(to - shift)) <= tol:
            continue
        moves = b.follow(to)
        moves = np.round(np.where(np.isfinite(moves), moves, shift), 3)
        on = np.flatnonzero(np.isfinite(to))
        off = moves[on] - (_ours(pm, z, b.at_xy[on], dem) - b.his[on])
        out.append({"n": n, "models": [k for k, _axes in b.frames],
                    "moves_mm": np.round(1000.0 * moves).astype(int).tolist(),
                    "cells": [[*(round(float(v), 6) for v in to_ll(*xy)), round(float(d), 3)]
                              for xy, d in zip(b.at_xy[on], off, strict=True)]})
    return out


def _links(pm: PlanarMap, g, of, z, law: Law, to_ll, dem, lying: _t.Sequence = ()) -> dict:
    """WHAT THE LINK CHECK READS (``tools/harness/group_integrity``, G10): every
    model that moves with a structure -- where, his height of its zero and of
    its lowest point over it, how far that stood over his ground, OUR ground
    under it and at its zero -- every link between two of them (what of a model
    that bends moves there more than its lowest point: ``bend_a``,
    ``bend_b``), and every ramp
    of his with its slope as drawn and as its ends stand now.  ``alone``: the
    shift that stands a structure of models with no ground of his on our solved
    ground, the median of those that stood on the ground, within a storey of
    the survey's."""
    def ll(x, y):
        return [round(float(v), 6) for v in to_ll(x, y)]
    p = g.placed
    at = np.array([[*m.foot_xy, *m.xy] for m in p], float).reshape(-1, 4)
    ours = [_ours(pm, z, xy, dem) for xy in (at[:, :2], at[:, 2:])]

    def m(v: float) -> "float | None":
        return round(float(v), 3) if math.isfinite(v) else None
    # (by model: what moves it at a point, where that is no one shift)
    move = {k: _ft.partial(g.lying[q["n"]].at, moves=np.array(q["moves_mm"]) / 1000.0)
        for q in lying for k in q["models"]}
    land = {s.structure for s in g.ground()}
    floor, stood = float(law.tables.emit.terrace.pad_terrace_floor_m), {}
    for q, h in zip(p, ours[0], strict=True):
        if q.group not in land and not q.over > floor and math.isfinite(h):
            over = q.over if math.isfinite(q.over) else 0.0
            stood.setdefault(q.group, []).append(float(h) - (q.z + q.foot - over))
    alone = {k: round(float(np.median(v)), 3) for k, v in sorted(stood.items())}
    drawn, ramps = g.drawn(), []
    for k in g.links(law) if g.outlines is not None else ():
        s = drawn[k.get("shape", k["low"])][0]
        # (of a shape in parts the one the ramp meets)
        a, b = (min(drawn[k[e]], key=lambda q: q.polygon.distance(s.polygon)).structure
                if k[e] in drawn else None for e in ("low", "high"))
        rise = 0.0 if a is None or b is None else of[b] - of[a]
        c = s.polygon.representative_point()
        ramps.append({**{n: v for n, v in k.items() if n != "shape"},
                      "length": round(k["length"], 1), "moved": round(rise, 3), "ll": ll(c.x, c.y)})
    return {"alone": {str(k): v for k, v in alone.items() if abs(v - of[k]) <= storey_m(law)},
            "model_fields": MODEL, "link_fields": LINK, "models": [
        [q.name, round(q.lat, 7), round(q.lon, 7), q.group, q.how, round(q.size, 1), q.z,
         round(q.foot, 3), m(q.over), m(h), m(o),
         None if q.fixed else round(q.agl, 3), q.dsf, list(q.rows),
         [round(float(v), 8) for v in to_ll(*q.foot_xy)]]
        for q, h, o in zip(p, *ours, strict=True)],
        "links": [[t.a, t.b, t.kind, *ll(*t.xy), round(t.size, 1), *(
            round(float(np.subtract(*move[k]([t.xy, p[k].foot_xy]))), 4)
            if k in move else 0.0 for k in (t.a, t.b))] for t in g.ties],
        "ramps": ramps, "height_unknown": [
            [q.name, round(q.lat, 7), round(q.lon, 7), round(q.size, 1)] for q in g.unknown]}


def _on_runway(pm: PlanarMap, g, of, z, law: Law, ll) -> list:
    """``[name, lat, lon, m2, worst runway minus file (m)]`` per pad or floor
    a runway face crosses."""
    runway = set(law.tables.precedence.runway_family.members)
    faces = [f for f in pm.faces.values() if f.role in runway]
    if not faces:
        return []
    tree = shapely.STRtree([shapely.make_valid(shapely.Polygon(
        [pm.vertices[v].xy for v in pm.ring_vertices(f.ring)])) for f in faces])
    out = []
    for s in g.ground():
        hit = tree.query(s.polygon, predicate="intersects")
        if not len(hit):
            continue
        over = shapely.union_all([tree.geometries[int(i)] for i in hit]).intersection(s.polygon)
        if over.area <= 0.0:
            continue
        vs = {v for i in hit for v in pm.ring_vertices(faces[int(i)].ring)}
        vs = [v for v in vs if s.polygon.covers(shapely.Point(pm.vertices[v].xy))]
        off = [float(z[v]) - float(s.at([pm.vertices[v].xy])[0]) - of[s.structure] for v in vs]
        mid = over.representative_point()
        out.append([f"{s.kind} {s.structure}.{s.n}", *ll(mid.x, mid.y), round(over.area, 1),
                    round(max(off, key=abs), 3) if off else None])
    return out


def said(rec: dict) -> str:
    """:func:`record` in one line of the log."""
    n = {k: len(v) for k, v in rec.items() if isinstance(v, list)}
    return (f"authored ground: {n['unmet']} place(s) at airside contacts off their height, "
            f"{n['road_unmet']} at road contacts; {n['airside_contacts_on_road']} airside "
            f"contact(s) on road pavement only, {n['contacts_no_pavement']} on none, "
            f"{n['road_contacts_no_road']} road contact(s) with no road, "
            f"{n['authored_portal_no_deck']} authored_portal_no_deck, "
            f"{n.get('on_runway', 0)} pad(s) or floor(s) a runway crosses")


def lines(rec: dict) -> list[str]:
    """One line for the user per thing of :func:`record` that is not as the
    file or the survey states it: the thresholds moved, the contacts not met
    (each structure's worst) and the pads and floors a runway crosses."""
    worst: dict[str, list] = {}
    for r in rec["unmet"]:
        worst.setdefault(r[0].split(".")[0], []).append(r)
    out = [f"authored ground: runway {end}'s threshold moved {m:+.3f} m so the pavement can meet "
           f"the pack's ground within law" for _r, end, m in rec["threshold_moves"]]
    out += [f"authored ground: structure {k}: {len(rows)} place(s) where the pavement does not "
           f"meet it, worst {rows[0][3]:+.2f} m at {rows[0][1]:.6f},{rows[0][2]:.6f}"
            for k, rows in worst.items()]
    out += [f"authored ground: contact {name} lies on the tile edge, which keeps its own height, "
            f"{off:+.2f} m off, at {lat:.6f},{lon:.6f}"
            for name, lat, lon, off in rec.get("tile_seam", ())]
    return out + [f"authored ground: {name} lies under a runway: {m2:.0f} m2 at {lat:.6f},{lon:.6f}"
                  + (f", worst {dz:+.2f} m from the file" if dz is not None else "")
                  + "; the runway keeps its own law there"
                  for name, lat, lon, m2, dz in rec.get("on_runway", ())]
