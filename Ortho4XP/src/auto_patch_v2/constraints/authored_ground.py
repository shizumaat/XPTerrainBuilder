"""ONE SHIFT PER STRUCTURE of a pack's authored ground (owner 2026-12-20:
"moving the whole authored complex and mesh patch to minimize the required
grade between it and runways"; ``airport/authored_ground``, spec
msfs-terrain-schema2 §2).

The airside contacts of every structure -- the ANCHORS of the airside solve --
and the runways they are reached from stand on the route graph; between two of
them the law grants a height difference (the route's budget).  One linear program
over all structures together (:func:`_lean`): the least height no shift can meet
within law of what holds one structure by itself, then every anchor as near the
survey where it touches the pavement as the law lets it ("better match the real
terrain in a way that allows legal taxiway grading"): of two that cannot both be
met the one farther from the survey is wrong, stands at the nearest legal height and
is named (``authored_anchor_wrong``, owner RULINGS 2026-12-23e, 2026-12-23n).  A
structure no route reaches takes the terrain fit.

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
import itertools
import math
import time
import typing as _t

import highspy
import numpy as np
import shapely

from ..geom.authored_ground import NEAR_M, STEP_M, Bend, Ground, ground_fit, outward, survey_off
from ..geom.exact import dist, hypot_array
from ..geom.wall_faces import _wall_faces
from ..law import Law
from ..law.tables import ground_fit_figures, road_family_roles, rolled_on_roles, storey_m
from ..model.airport import Airport
from ..model.constraints import Diff
from ..model.planar import PlanarMap, face_cycles
from ..model.structures import AUTHORED_MARK, OBJECT_FLOOR_REF

__all__ = ["Shifts", "shifts", "with_shift", "with_thresholds", "restood", "record",
           "said", "lines"]

#: the contacts and the runway points a contact is paired with (the nearest by
#: route): a farther one is bounded through these
_NEAREST = 8
#: ``RunwayEnd.pin_source`` of an end the file's contacts moved
PIN_SOURCE = "authored_ground"
#: how far before the end of a bridge the ground is published at the deck's height (m)
_END_M = 2.0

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
                f"(authored_contact_no_route), at most {100.0 * f['grade']:.0f} % of the grade the "
                f"law grants to a runway, not within "
                f"law {f['slack_m']:.3f} m; {len(self.moves)} threshold(s) moved "
                f"({f['routes_s']:.1f} s routes, {f['lp_s']:.1f} s LP)")


class _Net(_t.NamedTuple):
    """The contacts and their routes: per point its structure, authored
    height, anchor (a contact, then an end of a bridge or his ground there), place,
    the metres of its anchor's line it speaks for, the shift the survey asks for
    there (nan: its structure's), and whether it may be off the pack's height:
    the edge of a pad of ours (3: it is held to the runways alone, and none of his
    anchors nor a runway gives for it), an airside contact (2), the deck at a
    bridge's end (1: only where nothing else can), his ground there (0: never); per
    route its point, its other point
    (``-1``: a runway's), its runway point and its law budget."""

    k: np.ndarray
    a: np.ndarray
    n: np.ndarray
    xy: np.ndarray
    w: np.ndarray
    t: np.ndarray
    may: np.ndarray
    i: np.ndarray
    j: np.ndarray
    r: np.ndarray
    b: np.ndarray


def shifts(pm: PlanarMap, law: Law, airport: Airport) -> Shifts:
    """The shifts of ``pm.authored_ground`` (module doc), ``pm`` the planar
    map before any shift and before the target channels."""
    from .runway_chord import with_runway_chord
    g = pm.authored_ground
    terrain, kept = _seated(g, law, airport)
    if not g.stated:
        # (nothing here is one complex to place, and a pad of ours asks for its level by a
        # row every airside grade outranks: the airside as solved decides, its routes
        # yielding between two held places.  MEASURED KBIL 45.804134,-108.542393: one
        # building sunk 2.6 m to the plain budget, the apron and the next one's edge with it)
        of = {k: round(float(terrain[k]), 3) for k in g.moving()}
        return Shifts(of, terrain, tuple(of), {}, (), {
            "points": 0, "pairs": 0, "no_route": 0, "grade": 0.0, "slack_m": 0.0, "wrong": [],
            "corrected": (), "as_delivered": kept, "steep": [], "routes_s": 0.0, "lp_s": 0.0,
            "inputs": []})
    aside = {k for k, *_more in kept} | g.bridges
    t0 = time.perf_counter()
    ref = with_runway_chord(pm, law, airport)
    level = _profile(ref, law, airport)
    net, runway, met, routed = _net(ref, law, airport, level, aside)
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
    of, steep = _within_grade(g, {k: float(of.get(k, terrain[k])) for k in g.moving()}, alone,
                              float(law.tables.structures.tunnel.rail_ramp_grade))
    of = {k: round(m, 3) for k, m in of.items()}
    return Shifts(of, terrain, alone, ends, moves, {
        "points": routed, "pairs": len(net.i), "no_route": len(met) - routed,
        "grade": grade, "slack_m": slack,
        "wrong": [(int(net.k[p]), *map(float, net.xy[p]), round(float(off[p]), 3), round(
                       float(net.a[p] + of[int(net.k[p])] + off[p]), 2), round(float(
                           net.t[p] - of[int(net.k[p])]), 2))
                  for n in np.unique(net.n[np.abs(off) > STEP_M])
                  for p in [max(np.flatnonzero(net.n == n), key=lambda p: abs(off[p]))]],
        "corrected": tuple(
            (met[n].n, _along_it(met[n].line, net.xy[net.n == n], off[net.n == n]))
            for n in np.unique(net.n[(np.abs(off) > STEP_M) & (net.may == 2)])),
        "as_delivered": kept, "steep": steep, "routes_s": t1 - t0, "lp_s": time.perf_counter() - t1,
        "inputs": [sorted((int(k), round(float(a), 3)) for k, a in zip(net.k, net.a, strict=True)),
                   [round(float(v), 2) for v in sorted(z)],
                   round(float(np.sum(net.b)), 2)]})


def _within_grade(g: Ground, of: _t.Mapping[int, float], alone: _t.Collection[int],
                  cap: float) -> tuple[dict[int, float], list[tuple[int, float, float, float]]]:
    """``(shifts, given)``: the shifts ``of`` with the complexes a rail track tilts between
    (:attr:`Ground.tracks`) no further apart than the grade ``cap`` lets it, from those
    that meet aircraft pavement (all but ``alone``) outward: the farther one gives, and
    its ground takes the rest: ``(structure, metres given, x, y)``.  Of two that both meet
    it neither gives; the log states the grade."""
    of, given, firm = dict(of), [], set(of) - set(alone)
    spans = [(b.structure, p, q) for b in g.tracks for p, q in itertools.pairwise(b.ends)
             if p[2] != q[2]]
    while spans:
        own, p, q = spans.pop(next((n for n, (_s, p, q) in enumerate(spans)
                                    if (p[2] in firm) != (q[2] in firm)), 0))
        if q[2] in firm or q[2] == own and p[2] not in firm:
            p, q = q, p                                     # (``q`` gives)
        most, up = cap * dist(p[:2], q[:2]), of[q[2]] - of[p[2]]
        both, firm = firm >= {p[2], q[2]}, firm | {p[2], q[2]}
        if abs(up) > most and not both:
            of[q[2]] = of[p[2]] + math.copysign(most, up)
            given.append((q[2], round(of[q[2]] - of[p[2]] - up, 3), *q[:2]))
    return of, given


def _net(ref: PlanarMap, law: Law, airport: Airport, level: _t.Mapping[int, float],
         aside: _t.Container[int]) -> tuple[_Net, list[int], list, int]:
    """The contacts' routes, the runway vertices they end at, the contacts and how
    many of them are on a route: the others reach neither a runway nor another
    contact.  The
    height the law grants between two contacts, or one and a runway (``level``: the
    runways' target profiles), is the least over every way across the pavement's own
    hard rows (:func:`_pavement`; ``routes.reach_anchored`` from each contact's
    vertices at his heights): a row per side, between the two vertices it binds
    at; and between the vertices of one contact so found, which may tilt as far as
    that pavement may (or as he drew it, where that is more).  The end of a bridge
    and his own ground along it are one place.  The survey says nothing at the
    contacts of a structure ``aside``: a bridge's (:func:`ground_fit`) and one
    :func:`_seated` moves as the rest."""
    from .routes import reach_anchored, route_neighbours
    from .water_deck import anchors
    g, ground = _pavement(ref, law, airport), ref.authored_ground
    shape = {s.n: s for s in ground.of("contact")}
    still = _dc.replace(ref, authored_shift=dict.fromkeys(ground.moving(), 0.0))
    met = [(shape[int(a.end[1:])], dict(zip(a.stations, a.station_tops, strict=True)))
           for a in anchors(still, law, {}, ("airside", "pad"))
           if a.object_id.startswith(AUTHORED_MARK)]
    firm = [s.meets == "airside" for s, _top in met]
    runway = sorted(level.keys() & g.nodes)
    z = np.array([level[v] for v in runway])
    at: dict[tuple[int, int], int] = {}                    # (anchor, vertex) -> its number
    index: dict[int, int] = {}
    rows: dict[tuple[int, int, int], float] = {}
    for n, (_s, top) in enumerate(met):
        way = reach_anchored(g, {v: (h, 0.0) for v, h in top.items()})
        for side, sign, to in (("hi", 1.0, way.hi), ("lo", -1.0, way.lo)):
            near = np.argsort(sign * (to[runway] - z), kind="stable")[:_NEAREST]
            ends = [(-1, runway[q]) for q in near] + [
                (m, min(met[m][1], key=lambda v, m=m, to=to, sign=sign: sign * (
                    to[v] - met[m][1][v]))) for m in range(n + 1, len(met))
                if firm[n] and firm[m]]
            for m, v in ends:
                if math.isfinite(to[v]):
                    u = way.binding(v, side)[0]
                    rows[at.setdefault((n, u), len(at)), -1 if m < 0 else at.setdefault(
                        (m, v), len(at)), index.setdefault(v, len(index)) if m < 0 else -1
                         ] = max(sign * float(to[v] - top[u]), 0.0)
    of: dict[int, list[int]] = {}
    for n, v in at:
        of.setdefault(v, []).append(n)
    far = {v: {u for u in of if not set(of[u]) & set(ns)} for v, ns in of.items()}
    for u, v, _d, b in route_neighbours(g, of, max((s.line.length for s, _top in met),
                                                   default=0.0), len(of), of, exclude=far):
        for n in {n for n in set(of[u]) & set(of[v]) if firm[n]}:
            rows[at[n, u], at[n, v], -1] = max(b, abs(met[n][1][u] - met[n][1][v]))
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    pts: list[tuple] = [()] * len(at)
    stated = {s.structure for s, _top in met if s.meets == "airside"}
    for n, (s, top) in enumerate(met):
        own = [v for m, v in at if m == n]
        m = max(1, int(math.ceil(s.line.length / step)))
        xy = shapely.get_coordinates(s.line.interpolate((np.arange(m) + 0.5) / m, normalized=True))
        off = survey_off(ground, s, xy, airport.dem, ground_fit_figures(law)["cap"])
        by = np.argmin([hypot_array(*(xy - ref.vertices[v].xy).T) for v in own]
                       or [[0] * m], axis=0)
        for q, v in enumerate(own):
            # (where pads alone say how a structure moves, each edge is one level and
            # the survey asks one thing of it.  MEASURED KMRY 36.5875,-121.8504: its
            # two halves asked for 1.03 and -0.10 m, and 2 m of edge more in one
            # lowered the terminal by 0.3 m)
            mine = off[np.isfinite(off) & ((by == q) | (s.structure not in stated))]
            fit = float(np.median(mine)) if len(mine) and s.structure not in aside else math.nan
            pts[at[n, v]] = (s.structure, top[v], n, *ref.vertices[v].xy, len(
                off[(by == q) & np.isfinite(off)]) * s.line.length / m, fit,
                2 + (s.meets == "pad"))
    routed, k = len({n for n, _v in at}), len(met)
    for e, s, z_e, z_s in ground.at_ends:
        rows[len(pts), len(pts) + 1, -1] = float(law.tables.structures.bridge.deck_flush_m)
        pts += [(q, a, k + 1 - may, *e.line.centroid.coords[0], e.line.length, math.nan, may)
                for q, a, may in ((e.structure, z_e, 1), (s.structure, z_s, 0))]
        k += 2
    p = np.array(pts, float).reshape(-1, 8)
    q = np.array(list(rows), int).reshape(-1, 3)
    return (_Net(p[:, 0].astype(int), p[:, 1], p[:, 2].astype(int), p[:, 3:5], *p[:, 5:].T,
                 *q.T, np.array(list(rows.values()))), list(index), [s for s, _t in met], routed)


def _pavement(ref: PlanarMap, law: Law, airport: Airport):
    """The pavement's own hard rows (``taxi_route_yield.hard_pairs``: none is
    an object's) as a graph a way passes every vertex of."""
    from .routes import CENTRELINE, RouteGraph
    from .stretches import build_stretches
    from .taxi_route_yield import hard_pairs
    rows = np.array([r[:4] for r in hard_pairs(ref, law, airport, build_stretches(ref, law))],
                    float).reshape(-1, 4)
    a, b = np.sort(rows[:, :2].astype(np.int64), axis=1).T
    order = np.lexsort((rows[:, 2] * rows[:, 3], b, a))
    keep = order[np.unique(np.stack([a, b])[:, order], axis=1, return_index=True)[1]]
    n = max(ref.vertices, default=-1) + 1
    return RouteGraph(n, frozenset(np.unique([a, b]).tolist()), a[keep], b[keep], rows[keep, 3],
                      rows[keep, 2], np.full(len(keep), CENTRELINE, np.int8), np.ones(n, bool))


def _beside(g: Ground) -> dict[int, int]:
    """Per bridge the structure of his ground that comes to its ends."""
    his = [s for s in g.ground() if s.n not in g.added]
    met = [(e.structure, s.structure, s.polygon.area) for e in g.bridge_ends for s in his
           if e.structure in g.bridges and e.line.dwithin(s.polygon, 2.0 * NEAR_M)]
    return {k: s for k, s, _m2 in sorted(met, key=lambda q: q[2])}


# ── the linear programs ───────────────────────────────────────────────────

#: a height the programs read as none (m, their own arithmetic)
_MET = 1e-5
#: what decides between two answers of one cost (their own arithmetic)
_TIE = 1e-3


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
        return got, x


class _Heights:
    """The program's heights: a shift per structure and what a point is off it,
    with every route's height difference within its budget.  ``coef``: the metres
    a runway point answers per metre of every threshold's move (``moves``: their
    columns)."""

    def __init__(self, net: _Net, z: np.ndarray,
                 coef: "np.ndarray | None" = None) -> None:
        self.net, self.lp = net, _Lp()
        self.ids = np.unique(net.k).tolist()
        lp, self.inner = self.lp, net.j >= 0
        self.s = lp.cols(len(self.ids))
        self.k = self.s[np.searchsorted(self.ids, net.k)]
        self.moves = lp.cols(coef.shape[1]) if coef is not None else np.zeros(0, int)
        far = np.where(self.inner, net.j, 0)
        # D = (a_i + s + over_i - under_i) - (the other point's, or the runway's z)
        # (a structure's own shift is on neither side of two points of it)
        self.one = self.inner & (net.k[net.i] == net.k[far])
        self.terms = [(np.where(self.one, -1, self.k[net.i]), 1.0),
                      (np.where(self.inner & ~self.one, self.k[far], -1), -1.0)]
        if coef is not None:
            self.terms.append((np.where(self.inner[:, None], -1, self.moves[None]),
                               -coef[np.where(self.inner, 0, net.r)]))
        self.base = net.a[net.i] - np.where(self.inner, net.a[far], z[net.r] if z.size else 0.0)

    def give(self, least: int) -> np.ndarray:
        """Columns ``(over, under)`` per point that may be off by ``least``
        (:attr:`_Net.may`; ``-1``: none)."""
        may = np.flatnonzero(self.net.may >= least)
        out = np.full((2, len(self.net.may)), -1)
        out[:, may] = self.lp.cols(2 * len(may), 0.0).reshape(2, -1)
        return out

    def within(self, hi, gives: _t.Sequence[np.ndarray], more: _t.Sequence = (),
               on: _t.Any = slice(None)) -> None:
        """``|D| <= hi`` (plus ``more`` terms) on the rows ``on``, the points off
        by ``gives``."""
        d, net = list(self.terms), self.net
        for over_under in gives:
            for c, v in zip(over_under, (1.0, -1.0), strict=True):
                d += [(c[net.i], v), (np.where(self.inner, c[net.j], -1), -v)]
        for sign in (1.0, -1.0):
            rows = [*((c, sign * np.asarray(v)) for c, v in d), *more]
            self.lp.at_most([(c[on], v[on] if np.ndim(v) else v) for c, v in rows],
                            (hi - sign * self.base)[on])

    def slack(self) -> tuple[float, np.ndarray]:
        """The least height no shift can meet within law of what holds a
        structure by itself: its own levels, the runways and the ends of a
        bridge.  By the anchors, a long one as a short one: which of two is off is
        not told here.  Its metres at the worst point, its columns."""
        net, give = self.net, self.give(1)
        self.within(net.b, [give], on=np.where(self.inner, self.one | (net.may[net.i] == 1),
                                               net.may[net.i] < 3))
        share = np.broadcast_to(1.0 / np.bincount(net.n)[net.n], give.shape)
        _total, x = self.lp.least(give[give >= 0], share[give >= 0])
        return float(x[give[give >= 0]].max(initial=0.0)), give


def _lean(net: _Net, z: np.ndarray, terrain: _t.Mapping[int, float], g: Ground
          ) -> tuple[dict[int, float], float, float, np.ndarray]:
    """``(shifts, the height no shift meets, the largest share of the law's grade
    to a runway, what each point keeps off its height)`` with the
    runway points at ``z`` (module doc).  First the least height no shift meets
    (:meth:`_Heights.slack`).  Then every anchor as near the survey at its own
    place as the law lets it, by its length, and what one is off its structure
    counting as much: of the anchors of two structures that cannot both be met the
    one farther from the survey gives (RULINGS 2026-12-23e; MEASURED KMRY: an apron
    2.6 m down between two pads whose anchors were each within 0.7 m).  Of a bridge
    the survey is his ground's at its ends (:func:`_beside`: his file states the
    difference).  Then the fewest metres off, then the least of the routes' height
    differences.  Without his outlines the least grade comes first."""
    if not len(net.i):
        return {}, 0.0, 0.0, np.zeros(len(net.k))
    h = _Heights(net, z)
    lp, (slack, held) = h.lp, h.slack()
    gives = [held, h.give(2)]
    h.within(net.b, gives)
    top = lp.cols(1, 0.0)
    h.within(np.where(h.inner | (net.b <= _MET), net.b, 0.0), gives,
             [(np.where(h.inner, -1, top[0]), -net.b)])
    if g.outlines is None:
        lp.least(top)
    by = _beside(g)
    beside = np.array([h.s[h.ids.index(by[k])] if by.get(k) in h.ids else -1
                       for k in net.k.tolist()])
    want = np.where(np.isnan(net.t), [terrain[k] for k in net.k.tolist()], net.t)
    off = lp.cols(len(want), 0.0)
    for sign in (1.0, -1.0):
        lp.at_most([(h.k, sign), (beside, -sign), (off, -1.0), *(
            (c, sign * v) for q in gives for c, v in zip(q, (1.0, -1.0), strict=True))],
                   sign * np.where(beside < 0, want, 0.0))
    given = np.concatenate(gives, axis=None)
    w = np.tile(net.w, len(given) // len(net.w))[given >= 0]
    given = given[given >= 0]
    # (of equals the point stays on its structure: a tilt that brings one point of a
    # structure no nearer the survey than it takes another off it is none)
    lp.least(np.r_[off, given], np.r_[net.w, w * (1.0 + _TIE)])
    lp.least(given, w)
    q = lp.cols(len(net.i), 0.0)
    h.within(np.zeros(len(net.i)), gives, [(q, -1.0)])
    lp.least(q)
    _share, x = lp.least(top)
    x = np.r_[x, 0.0]                                       # (column -1: none)
    return ({k: float(x[c]) for k, c in zip(h.ids, h.s, strict=True)}, slack, float(x[top[0]]),
            sum(x[v[0]] - x[v[1]] for v in gives))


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


def _seated(g, law: Law, airport: Airport) -> tuple[dict[int, float], list]:
    """``(terrain fit, kept as delivered)``: :func:`ground_fit`'s, but for a
    structure that would move over a storey more than the rest do (the shift half of
    his ground lies under: a count of structures follows how it was cut) with no
    second witness (contract C2): its edge agrees with itself on it, or the survey
    under it does within a storey (MEASURED KDFW 32.91333,-97.08215: 4.5 ha of cargo
    building 5.3 m down in the ground), or the
    nearest structure whose edge does agree moves within a storey of it (the
    survey under the whole quarter lies off his; MEASURED KPHX, whose west is
    7 m under his: 15 that sloped were left 3 to 5 m up, 1,432 m of edge).
    With none the survey there is a cut, a bank or a building's, no level of
    its ground: it moves as the rest, ``(structure, metres not moved, x, y)``;
    so does one that nothing can be read of.  Models no ground of his is with
    follow ours (owner RULINGS 2026-12-24c; MEASURED KPHX: 202 parked cars, lot walls
    and containers off the complexes, 5 to 9 m over it as the rest moved), and one of
    models whose height was only found (``Ground.unstated``) states nothing the survey
    could be wrong about: they move as the survey says, and a bridge as its ends do;
    so does every structure of a pack that ships no ground (``Ground.stated``)."""
    fit = ground_fit(g, airport.dem, **ground_fit_figures(law))
    land = {s.structure for s in g.ground()}
    if not land or g.outlines is None or not g.stated:
        return {k: m for k, (m, _s) in fit.items()}, []
    agree = float(law.tables.emit.terrace.pad_terrace_floor_m)
    of = {k: shapely.union_all([s.polygon for s in g.ground() if s.structure == k]) for k in land}
    by = sorted(land, key=lambda k: (fit[k][0], k))
    size = np.cumsum([of[k].area for k in by])
    rest = fit[by[int(np.searchsorted(size, size[-1] / 2.0))]][0]
    sure = [k for k in sorted(land) if fit[k][1] <= agree]
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    tree = shapely.STRtree([of[k] for k in sure])

    def alone(k: int) -> bool:
        if abs(g.under(k, airport.dem, step) - fit[k][0]) < storey_m(law):
            return False
        if not sure:
            return True
        near = sure[int(tree.nearest(of[k]))]
        return abs(fit[k][0] - fit[near][0]) > storey_m(law)
    found = g.unstated().keys() | g.bridges
    kept = [k for k, (m, spread) in fit.items() if k in land and abs(m - rest) > storey_m(law)
            and spread > agree and k not in found and alone(k)]
    lost = {k for k, (_m, spread) in fit.items() if math.isinf(spread)}
    kept = [k for k in kept if k not in lost]
    where = {p.group: p.xy for p in g.placed} | {
        s.structure: s.polygon.representative_point().coords[0] for s in g.ground()}
    return ({k: rest if k in lost or k in kept else m for k, (m, _s) in fit.items()},
            [(k, round(fit[k][0] - rest, 2), *map(float, where[k])) for k in kept])


def _along(line, xy) -> np.ndarray:
    """How far along ``line`` each of ``xy`` lies (m)."""
    return shapely.line_locate_point(line, shapely.points(np.asarray(xy, float)))


def _arc(line) -> np.ndarray:
    """How far along ``line`` its own points lie (a ring's last at its length)."""
    return np.r_[0.0, np.cumsum(hypot_array(*np.diff(shapely.get_coordinates(line), axis=0).T))]


def _along_it(line, xy: np.ndarray, off: np.ndarray) -> tuple[tuple[float, float, float], ...]:
    """``(x, y, metres)`` along a contact, at its own points and at those that say what
    it keeps off its height (``xy``): between them in proportion, round a ring too, past
    the last as the last."""
    by = _along(line, xy)
    order = np.argsort(by, kind="stable")
    at = np.unique(np.round(np.r_[_arc(line), by], 3))
    d = np.interp(at, by[order], off[order], period=line.length if line.is_ring else None)
    return tuple((*map(float, line.interpolate(a).coords[0]), round(float(v), 3))
                 for a, v in zip(at, d, strict=True))


def with_shift(pm: PlanarMap, of: _t.Mapping[int, float]) -> PlanarMap:
    """``pm`` with every authored height moved by its structure's shift
    (module doc), the undersides our ground stays under (``Shape.derived``)
    with their area's: a reader of those adds none.  A contact that was corrected
    (:attr:`Ground.corrected`) is at its corrected height, and his floor's edge there
    with it: the floor slopes from it to his own level.  The pavement cut off at the end
    of a road's bridge is a road's from here on, on every map."""
    way = {n: (shapely.LineString([q[:2] for q in was]), [q[2] for q in was])
           for n, was in pm.authored_ground.corrected}
    of_his: dict[int, list] = {}
    for s in pm.authored_ground.of("contact"):
        if s.n in way:
            of_his.setdefault(s.structure, []).append(way[s.n])

    def off(ways: _t.Sequence, xy: np.ndarray) -> np.ndarray:
        """What the nearest of the contacts ``ways`` keeps off at the points on it."""
        d, far = np.zeros(len(xy)), np.full(len(xy), NEAR_M)
        for line, was in ways:
            by = shapely.distance(line, shapely.points(xy))
            d = np.where(by < far, np.interp(_along(line, xy), _arc(line), was), d)
            far = np.minimum(far, by)
        return d

    def low(s):
        if s.n in way and s.kind == "contact":
            # (with the points the correction turns at: it is not straight between his)
            at = np.unique(np.round(np.r_[_arc(s.line), _along(s.line, shapely.get_coordinates(
                way[s.n][0]))], 3))
            pts = shapely.get_coordinates(s.line.interpolate(at))
            return _dc.replace(s, pts=tuple(map(tuple, pts.tolist())), z=tuple(
                (s.at(pts) + off([way[s.n]], pts)).tolist()))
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
        faces = f.faces + [0.0, 0.0, of[k]]
        faces[..., 2] += off(of_his.get(k, ()), faces[..., :2].reshape(-1, 2)).reshape(
            faces.shape[:-1])
        return _dc.replace(f, faces=faces, floor_z=f.floor_z + of[k])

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

    def rolled(f):
        # (:attr:`Ground.cut_off`: with his heights set it is the roads')
        if f.side != "airside" or ground.cut_off is None:
            return f
        ring, *holes = ([pm.vertices[v].xy for v in c] for c in face_cycles(pm, f))
        plan = shapely.make_valid(shapely.Polygon(ring, holes))
        return f if 2.0 * plan.intersection(ground.cut_off).area <= plan.area else _dc.replace(
            f, role="groundside_pavement", side="groundside", code_number=None,
            code_letter=None, default_road=True)
    return _dc.replace(pm, authored_shift=dict(of),
                       faces={k: rolled(f) for k, f in pm.faces.items()},
                       decks=tuple(map(carved, pm.decks)),
                       authored_ground=ground,
                       object_floors=tuple(floor(f) for f in pm.object_floors),
                       walled_cuts=tuple(cut(c) for c in pm.walled_cuts))


def restood(pm: PlanarMap, by: "_t.Mapping[int, float] | None") -> PlanarMap:
    """``pm`` with the structures ``constraints/agp_level.restand`` moved where they
    stand now."""
    if not by:
        return pm
    of = {k: d + by.get(k, 0.0) for k, d in pm.authored_shift.items()}
    return _dc.replace(with_shift(pm, dict(by)), authored_shift=of,
                       authored_recorded=pm.authored_recorded or pm.authored_shift)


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
    found, ``airport/underside_grid.with_pads``), the ground before each end of his
    bridges and what is laid level at a road bridge's, with the height each should
    have (``landings``: ``tools/drawn_deck_trench.landing_rows``),
    the rail tracks that tilt (:func:`_tracks`), the models that stand at the height we
    took for them (:func:`_assumed`), and the models that move
    with a structure (:func:`_models`)."""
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
        if c.meets == "pad":
            continue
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
    out["landings"] = [
        {"kind": kind, "structure": s.structure, "z": round(s.z[0] + of[s.structure], 3),
         "ring_ll": [ll(*q) for q in pts]} for kind, s, pts in (
            *(("landing", s, s.pts) for s in g.shapes if s.n in g.landings),
            *(("end", e, (*e.pts, *(np.array(e.pts[::-1]) + _END_M * outward(e.pts, e.low))))
              for e in g.bridge_ends))]
    out["tracks"] = _tracks(g, of, to_ll, lambda xy: _ours(pm, z, xy, dem))
    out["assumed"] = _assumed(pm, g)
    return out | _models(pm, g, of, z, law, to_ll, dem)


#: the fields of a row of the sidecar's ``models``
#: how far off a wall's faces our ground beside it is read (m)
_BESIDE_M = 1.0

MODEL = ("name", "lat", "lon", "structure", "how", "size_m", "z", "foot", "over_his", "ours",
         "ours_at_zero", "agl", "dsf", "rows", "foot_ll")
def _ours(pm: PlanarMap, z, xy: np.ndarray, dem) -> np.ndarray:
    """Our solved ground at points, the survey where the map has none."""
    from ..geom.triangulate import surface_at
    h = surface_at(pm, z, *xy.T)[0]
    off = ~np.isfinite(h)
    if dem is not None and off.any():
        h[off] = np.asarray(dem.z_many(*xy[off].T), float)
    return h


def _tracks(g: Ground, of: _t.Mapping[int, float], to_ll, ours: _t.Callable) -> list[dict]:
    """THE RAIL TRACKS THAT TILT (``Ground.tracks``) as they stand: per track its number
    there (``n``), its own and its riders' in ``models`` with the move of the lowest point
    of each (``own``), the ``moves_mm`` of its cells, its ``ends``, each ``[lat, lon, its
    shift]``, the ``grade`` it takes between them on top of its author's, and at its
    ``joints`` with other models how far it stands off them there, ``[lat, lon, metres]``;
    ``station``: where his ground was taken to its station's walls, and how far.  What
    stands by itself in such a model is on the finished ground ``ours`` (``Bend.lone``)."""
    moves = [np.round(1000.0 * b.on_ground(b.between(of)[0], ours)).astype(int)
             for b in g.tracks]
    at = {b.model: (b, m / 1000.0) for b, m in zip(g.tracks, moves, strict=True)}

    def ll(x, y):
        return [round(float(v), 6) for v in to_ll(x, y)]

    def off(b: Bend, m: np.ndarray, x: float, y: float, k: int) -> float:
        there = at[k][0].at([(x, y)], at[k][1])[0] if k in at else of[g.placed[k].group]
        return round(float(b.at([(x, y)], m)[0] - there), 4)
    out = []
    for n, b in enumerate(g.tracks):
        m, on = at[b.model][1], (b.model, *b.riders)
        out.append({"n": n, "models": list(on), "own": [round(float(v), 3) for v in b.at(
            [g.placed[k].foot_xy for k in on], m)], "moves_mm": moves[n].tolist(),
                    "grade": round(b.between(of)[1], 5),
                    "ends": [[*ll(x, y), of[k]] for x, y, k in b.ends],
                    "station": [*ll(*b.station[:2]), b.station[2]] if b.station else [],
                    "joints": [[*ll(x, y), off(b, m, x, y, k)] for x, y, k in b.joints]})
    return out


def _assumed(pm: PlanarMap, g: Ground) -> list[list]:
    """``[DSF, row, height]`` of every model that states no height, stands on ground we do
    not draw and hangs over ground we do: our ground stays under it as it would stand on
    the survey at its origin (``Ground.assumed``), the simulator would drop it on the mesh
    there.  MEASURED KPDX 45.576659,-122.561270: 0.29 m lower, our road through its deck.
    A model of many files stands as one, at the highest any of them was taken at."""
    if not g.assumed:
        return []
    from .unrouted_pavement import _face_poly
    ours = shapely.STRtree([p for f in pm.faces if (p := _face_poly(pm, f)) is not None])

    def drawn(shape) -> bool:
        return len(ours.query(shape, predicate="intersects")) > 0
    over = {s.n for s in g.limits() if drawn(s.polygon)}
    out: dict[tuple[str, int], float] = {}
    for dsf, rows, x, y, h, limits in g.assumed:
        if not over.isdisjoint(limits) and not drawn(shapely.Point(x, y)):
            out |= {(dsf, r): max(h, out.get((dsf, r), h)) for r in rows}
    return sorted([dsf, r, h] for (dsf, r), h in out.items())


def _models(pm: PlanarMap, g, of, z, law: Law, to_ll, dem) -> dict:
    """EVERY MODEL THAT MOVES WITH A STRUCTURE (``tools/harness/group_integrity``,
    G10 and G11): where, his height of its zero and of its lowest point over it,
    how far that stood over his ground, OUR ground under it and at its zero.
    ``alone``: the shift that stands a structure of models with no ground of his
    on our solved ground, the median of those that stood on the ground, within a
    storey of the survey's.  A bridge is at its ends whatever its feet stand on (RULINGS
    2027-01-01a; MEASURED KPHX 33.435988,-111.986669: 1.2 m over its seat)."""
    p = g.placed
    at = np.array([[*m.foot_xy, *m.xy] for m in p], float).reshape(-1, 4)
    ours = [_ours(pm, z, xy, dem) for xy in (at[:, :2], at[:, 2:])]

    def m(v: float) -> "float | None":
        return round(float(v), 3) if math.isfinite(v) else None
    land = {s.structure for s in g.ground()} | g.bridges
    floor, stood = float(law.tables.emit.terrace.pad_terrace_floor_m), {}
    for q, h in zip(p, ours[0], strict=True):
        if q.group not in land and not q.over > floor and math.isfinite(h):
            over = q.over if math.isfinite(q.over) else 0.0
            stood.setdefault(q.group, []).append(float(h) - (q.z + q.foot - over))
    over_low: list = []
    if not g.stated:
        shift, over_low = _walls_stood(pm, g, z, dem, ours[1])
        stood |= shift
    alone = {k: round(float(np.median(v)), 3) for k, v in sorted(stood.items())}
    return {"walls_over_low": [[p[i].name, round(p[i].lat, 6), round(p[i].lon, 6), over]
                               for i, over in over_low],
            "alone": {str(k): v for k, v in alone.items() if abs(v - of[k]) <= storey_m(law)},
            "model_fields": MODEL, "models": [
        [q.name, round(q.lat, 7), round(q.lon, 7), q.group, q.how, round(q.size, 1), q.z,
         round(q.foot, 3), m(q.over), m(h), m(o),
         None if q.fixed else round(q.agl, 3), q.dsf, list(q.rows),
         [round(float(v), 8) for v in to_ll(*q.foot_xy)]]
        for q, h, o in zip(p, *ours, strict=True)]}


def _stations(pm: PlanarMap, g, z, dem, wall, held: shapely.STRtree) -> np.ndarray:
    """``(low, high, top)`` every metre along what of ``wall`` holds ground
    (``Ground.retaining``): our solved ground before and behind it, a metre off its faces,
    and its own top over its zero there (``WallComponent.crest``).  Of one that holds none
    the low ground alone, on the lower of its long sides: a row's bottom is not over it
    (MEASURED KBIL 45.803721,-108.542116: 0.15 m over the ramp)."""
    def ours(face, on) -> np.ndarray:
        off = shapely.offset_curve(face, -_BESIDE_M)
        return _ours(pm, z, shapely.get_coordinates(off.interpolate(
            shapely.line_locate_point(off, on))), dem)
    out = [np.empty((0, 3))]
    for i in held.query(wall.pieces[0], predicate="intersects"):
        w = g.retaining[int(i)]
        if w.resource != wall.resource or not w.poly.intersection(wall.pieces[0]).area:
            continue
        on = _each_metre(w.upper_face)
        out.append(np.c_[ours(w.lower_face, on), ours(w.upper_face, on), _top_of(wall, on)])
    faces = _wall_faces(wall.pieces[0]) if len(out) == 1 else None
    if faces is not None:
        on = _each_metre(faces[0])
        low = min((ours(f, on) for f in faces), key=np.median)
        out.append(np.c_[low, np.full((len(on), 2), np.nan)])
    return np.concatenate(out)


def _each_metre(face) -> np.ndarray:
    """A point every metre along ``face``."""
    n = max(1, int(face.length))
    return face.interpolate((np.arange(n) + 0.5) / n, normalized=True)


def _top_of(wall, points) -> np.ndarray:
    """The top of ``wall`` over its zero at the place on it nearest to each of ``points``."""
    if not wall.crest:
        return np.full(len(points), float(wall.top_y))
    ends = np.array(wall.crest)
    lines = shapely.linestrings(ends[:, :, :2])
    k = np.argmin(shapely.distance(np.asarray(points)[:, None], lines), axis=1)
    t = shapely.line_locate_point(lines[k], points, normalized=True)
    return (1.0 - t) * ends[k, 0, 2] + t * ends[k, 1, 2]


def _rows_of_walls(walls: _t.Sequence) -> list[dict[int, float]]:
    """``walls`` in rows, a wall's end at the next one's: per row the zero of each over the
    first one's, their tops one line through every joint as they are drawn."""
    plans = np.array([shapely.union_all(w.pieces) for w in walls], object)
    near: dict[int, list[int]] = {}
    for a, b in shapely.STRtree(plans).query(plans, "dwithin", distance=NEAR_M).T.tolist():
        near.setdefault(a, []).append(b)
    out, seen = [], set()
    for first in range(len(walls)):
        if first in seen:
            continue
        row, todo = {first: 0.0}, [first]
        for a in todo:
            for b in near[a]:
                if b not in row:
                    joint = shapely.shortest_line(plans[a], plans[b]).interpolate(
                        0.5, normalized=True)
                    ta, tb = (float(_top_of(walls[k], [joint])[0]) for k in (a, b))
                    row[b] = row[a] + ta - tb
                    todo.append(b)
        seen |= row.keys()
        out.append(row)
    return out


def _walls_stood(pm: PlanarMap, g, z, dem, at_zero
                 ) -> tuple[dict[int, list[float]], list[tuple[int, float]]]:
    """Per wall of a pack that ships no ground its shift, and the walls (their place in
    ``Ground.placed``) whose bottom stays over the low ground, with how far.  THE LOW GROUND
    GRADES TO THE BOTTOM OF A WALL, the high ground meets its face below its top, and the
    wall stands where both are so (owner 2026-12-31T17:45Z): its bottom on our solved ground
    before it, no gap under it anywhere, higher only where its top would else be under the
    ground behind.  The walls of a row keep their joints (:func:`_rows_of_walls`): one height
    for all of it.  A row that holds none stands as the simulator drops it, each wall's zero
    on our ground (``at_zero``)."""
    held, walls = shapely.STRtree([w.poly for w in g.retaining]), []
    for i, q in enumerate(g.placed):
        if math.isfinite(q.over):
            continue
        # (its model may lie far from the point it is placed at: MEASURED YBBN, 100 m)
        same = [w for w in g.stood if w.resource == q.name and w.seat_z == q.z]
        walls.append((i, same[int(np.argmin(shapely.distance(
            shapely.Point(q.xy), [w.pieces[0] for w in same])))]))
    out: dict[int, list[float]] = {}
    over: list[tuple[int, float]] = []
    for row in _rows_of_walls([w for _i, w in walls]) if walls else ():
        read = {k: _stations(pm, g, z, dem, walls[k][1], held) for k in row}
        # (what each station asks of the row's zero: at most, at least)
        ask = {k: np.c_[r[:, 0] - (walls[k][1].top_y - walls[k][1].height_m) - row[k],
                        r[:, 1] - r[:, 2] - row[k]] for k, r in read.items()}
        most, least = (np.concatenate([a[np.isfinite(a[:, c]), c] for a in ask.values()])
                       for c in (0, 1))
        if not len(least):
            for k in row:
                i, _w = walls[k]
                if math.isfinite(at_zero[i]):
                    q = g.placed[i]
                    out[q.group] = [float(at_zero[i]) + q.agl - q.z]
            continue
        zero = max(float(least.max()), float(most.min(initial=np.inf))
                   if len(most) else -np.inf)
        for k in row:
            i, _w = walls[k]
            out[g.placed[i].group] = [zero + row[k] - g.placed[i].z]
            gap = zero - float(np.nanmin(ask[k][:, 0], initial=np.inf))
            if gap > STEP_M:
                over.append((i, round(gap, 3)))
    return out, over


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
            f"{n.get('on_runway', 0)} pad(s) or floor(s) a runway crosses, {n.get('assumed', 0)} "
            f"model(s) that state no height written at the one our ground under them took")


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
    out += [f"authored ground: authored_track_between: {rec['models'][q['models'][0]][0]} takes a "
            f"grade of {100.0 * q['grade']:.2f} % more than its author's between " + " and ".join(
                "{:+.2f} m at {:.6f},{:.6f}".format(e[2], *e[:2]) for e in q["ends"])
            for q in rec.get("tracks", ()) if q["ends"]]
    out += ["authored ground: authored_station_ground: his ground under the station of "
            f"{rec['models'][q['models'][0]][0]} at {{:.6f}},{{:.6f}} is {{:+.2f}} m off where he "
            "drew it, at the foot of the station's walls: the gap between them was his, the "
            "ground there is ours".format(*q["station"]) for q in rec.get("tracks", ())
            if q["station"]]
    out += [f"authored ground: authored_wall_over_low_ground: {name} at {lat:.6f},{lon:.6f} "
            f"stands with its bottom {over:.2f} m over the ground before it: its top would be "
            "under the ground it holds" for name, lat, lon, over in rec.get("walls_over_low", ())]
    return out + [f"authored ground: {name} lies under a runway: {m2:.0f} m2 at {lat:.6f},{lon:.6f}"
                  + (f", worst {dz:+.2f} m from the file" if dz is not None else "")
                  + "; the runway keeps its own law there"
                  for name, lat, lon, m2, dz in rec.get("on_runway", ())]
