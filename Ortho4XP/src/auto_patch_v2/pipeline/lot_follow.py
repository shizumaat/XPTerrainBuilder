"""THE LOT FOLLOWS ITS PAD AFTER STAGE 2 (issue #359; owner RULINGS
2026-10-03c, 2026-10-04p (B) b2) — the follower pass's rewrite, bound by
the caller into ``solve.design.solve_design(follow_rewrite=...)`` (``solve``
may not import ``constraints``, M0 §1; ``solve/follow_stage`` runs it).

THE FOLLOWERS: every vertex of a lot a declared wall terrace stands over
(``PlanarMap.road_terrace['lot_level']['lots']``, ``airport/lot_level``)
LESS every vertex another face
carries — the late stage's held rule (``late_append.unknowns``): a
pad, a road, an airside face, a neighbouring lot keeps the level stage 2
gave it and the lot grades up to it.  Everything else is a constant at its
stage-2 level.

THE ROWS: stage 2's own set less every row with no follower in it
(``stage_one_map.late_constraints``), plus one lot-level row
(:data:`LOT_FOLLOW_RULING`, 10-03c's lot level) per follower the derived map
pairs with a pad (``['lot_level']['pairs']``): ``z_lot - z_pad = 0``
wherever the lot's own caps allow it, and otherwise the pad's level CLAMPED
into the follower's cap window — the levels every chain of the set's
``Diff`` caps from a constant leaves it (:func:`_cap_windows`).  The row and
the caps then never disagree, so the lot is flat at the pad and ramps AT
its cap to a road or a neighbour that stands at another level.  MEASURED
HECA (``dsf:objpav394``): with the bare ``= 0`` row the caps and the row,
both at the law weight, met half way — the median follower 0.67 m off its
pad and 7 cap rows broken by up to 0.085 m; with the window, the lot's
bending to the roads beside it still held the median there until the row
was priced at the pad's own flatness (:data:`LOT_FOLLOW_RULING`).  The pad is a
constant here, so the row only ever moves the lot: no loop, no leader to
lose (stage 2's two-way coupling sank ``building8`` 1.13 m at HECA).

THE LOT THAT FOLLOWS ITS GROUND (owner RULINGS 2026-11-25e, #2283 EKVG) is
a follower too: every vertex of the lot and of the roads in it with no
pad level (``model/lot_ground.lot_follower_vertices``) is freed here,
carries the weak ``z = DEM`` row (``solve/design_assemble`` 9',
``lot_datum``) or its road profile's own ``road_fit`` row, and its road
leaving the lot at a neck is priced under the road law
(``pipeline/lot_neck.neck_release``, applied to this pass's rows only).
Stage 2 solved the lot at its body's plane, so the airside, the pads and
the roads round it are this pass's constants and the lot's ground pulls
none of them (airside is king; MEASURED EKVG with the datum in stage 2:
``building4`` landing collars 0.41 m).

WHERE THE PACK STATES NO HEIGHTS (``Ground.stated``) such a vertex IS its ground:
the airport's own survey there, brought into the window its constants leave it where a
lot may climb as steeply as a service road, and is not solved (:func:`_on_survey`).
In the solve the ground was the weakest of some 25
row families: MEASURED KBIL, 1,038 of 3,613 followers over 0.3 m off the survey with no
row binding them, the lots at the terminal front 1.1 m under it.  Between two followers
the survey decides, not their caps: it steps at walls and banks.  A CONTACT ACROSS THE
STAND-OFF (``constraints/gap_follow``) is a cap like any other here, and what touches a
standing level there stands AT it: the paving in front of a building arrives at its
floor and climbs to its own ground from there.  MEASURED KMSO 46.919350,-114.083650 (owner
2026-12-31): the lots there went back to the survey, 0.7 m over the strip between them and
the terminal that had met its floor.

THE BUILDING THAT FOLLOWS ITS GROUND (a pack that ships no ground; owner RULINGS
2026-12-24a) is one too: its level moves with it, the higher ground round it is graded
down to it (:func:`_stand`)."""
from __future__ import annotations

import dataclasses as _dc
import heapq
import typing as _t

import numpy as np

from ..airport.dem import on_survey
from ..airport.wall_sides import smear_sampler
from ..constraints.agp_level import hung
from ..constraints.gap_follow import GEN as CONTACT_GEN
from ..geom.authored_ground import PAD_ROLE
from ..law.tables import family, role_cap
from ..model.constraints import ConstraintSet, Linear, Source
from ..model.lot_ground import LOT_DATUM_ROLE, lot_follower_vertices
from ..model.planar import PlanarMap, face_vertex_set
from ..model.platform import stage_air_vertices
from ..model.structures import structure_said, with_structures_moved

__all__ = ["LOT_FOLLOW_RULING", "lot_follow_rewrite", "with_buildings"]

#: the follower pass's lot-level row: the 10-03c lot level, registered in
#: ``[design] one_way_rulings``, ``pad_level_rulings`` (a vertex it levels
#: follows its pad and leaves its body's terrain datum, as a fronting pad's
#: vertex does) and ``pad_flat_rulings`` (priced at the pad's own flatness,
#: ``[design] pad_flat``, over the caps' ``law``: its targets sit inside
#: the cap windows, so the price never buys a broken cap)
LOT_FOLLOW_RULING = ("structures.wall_terrace lot level, follower pass "
                     "(owner 2026-10-03c, 2026-10-04p (B) b2; issue #359)")

#: metres either side of the target: a BAND, not an equality — the design
#: solve prices an equality at ``law`` whatever its register, a band's two
#: one-sided rows at their register's price; under the 0.01 m elevation
#: materiality
_LEVEL_SLACK_M = 0.005


def _record(pm: PlanarMap) -> _t.Mapping:
    return (getattr(pm, "road_terrace", None) or {}).get("lot_level") or {}


def _followers(pm: PlanarMap) -> set[int]:
    """The follower vertices (module docstring)."""
    lots = {int(f) for f in _record(pm).get("lots") or ()} & set(pm.faces)
    if not lots:
        return set()
    free: set[int] = set()
    held: set[int] = set()
    for f in pm.faces.values():
        (free if f.id in lots else held).update(face_vertex_set(pm, f))
    return free - held


def _cap_windows(cs: ConstraintSet, fixed: _t.Mapping[int, float],
                free: _t.AbstractSet[int], contacts: bool = True
                ) -> dict[int, tuple[float, float]]:
    """``{follower: (lo, hi)}``: the levels the set's ``Diff`` caps leave
    each follower reachable from the constants — ``hi`` the least of
    ``z_u + sum(cap x d)`` over every cap chain from a constant ``u``, ``lo``
    the greatest of ``z_u - sum(cap x d)`` (a row's relief target ``rel``
    narrows its edge).  A contact across the stand-off is a link of a chain too: to
    the two ends of the edge it meets, as far along it as their own cap allows, or to
    the level it holds (``contacts``).  A follower no chain reaches is unbounded."""
    adj: dict[int, list[tuple[int, float]]] = {}
    for d in cs.diffs:
        a, b = int(d.a), int(d.b)
        if a not in free and b not in free:
            continue
        w = max(0.0, float(d.cap) * float(d.d) - abs(float(getattr(d, "rel", 0.0))))
        adj.setdefault(a, []).append((b, w))
        adj.setdefault(b, []).append((a, w))
    at = _contact_links(cs, fixed, free, adj) if contacts else []

    def walk(sign: float) -> dict[int, float]:
        # multi-source shortest path from every constant, in sign x z
        best: dict[int, float] = {}
        heap = [(sign * float(fixed[u]), u) for u in adj if u not in free and u in fixed]
        heap += [(sign * (hi if sign > 0.0 else lo), v) for v, lo, hi in at]
        heapq.heapify(heap)
        while heap:
            k, u = heapq.heappop(heap)
            if u in best:
                continue
            best[u] = k
            for w, dw in adj.get(u, ()):
                if w in free and w not in best:
                    heapq.heappush(heap, (k + dw, w))
        return {v: sign * k for v, k in best.items() if v in free}
    hi, lo = walk(1.0), walk(-1.0)
    inf = float("inf")
    return {v: (lo.get(v, -inf), hi.get(v, inf)) for v in free}


def _contact_links(cs: ConstraintSet, fixed: _t.Mapping[int, float],
                   free: _t.AbstractSet[int], adj: dict[int, list[tuple[int, float]]]
                   ) -> list[tuple[int, float, float]]:
    """The contacts across a stand-off (``constraints/gap_follow``) with a follower:
    ``(follower, lowest, highest)`` of each with a standing level, every other one
    added to the links ``adj``."""
    at, along = [], {}
    for r in cs.linears:
        if r.source.generator != CONTACT_GEN:
            continue
        (v, _one), *ends = r.terms
        if v in free and all(u in fixed and u not in free for u, _w in ends):
            z = -sum(w * fixed[u] for u, w in ends)
            at.append((v, z + r.lo, z + r.hi))
            continue
        for u, w in ends:
            # (the rest of the edge, to its end ``u``, at the edge's own cap)
            rest = 0.0
            for q in (q for q, _w in ends if q != u):
                if (u, q) not in along:
                    along[u, q] = min((d for n, d in adj.get(u, ()) if n == q),
                                      default=float("inf"))
                rest = (1.0 + w) * along[u, q]
            if rest < float("inf"):
                adj.setdefault(v, []).append((u, r.hi + rest))
                adj.setdefault(u, []).append((v, r.hi + rest))
    return at


def _stand(pm: PlanarMap, cs: ConstraintSet, z: _t.Sequence[float],
           by: _t.Mapping[int, float], law: _t.Any
           ) -> tuple[ConstraintSet, set[int], set[int]]:
    """``cs`` with the levels of the structures ``by`` moves, what follows them, and
    their vertices a road keeps.  What follows: their own vertices and, of the ground
    faces they stand in, what lies higher (the low ground they come down to stays), never
    the airside's or a road's (no step in one: MEASURED KBIL 45.803493,-108.544869, a road
    between a building and the apron)."""
    roads = set(family(law, "road_cross_section").roles)
    road = {v for f in pm.faces.values() if f.role in roads for v in face_vertex_set(pm, f)}
    # (what meets its floor across a stand-off meets it where it comes down to)
    moved = {f"{f.role}:{str(f.ref).split('#')[0]}": by[k] for r in cs.pins
             if (k := structure_said(r)) in by
             for f in (pm.faces[q] for q in pm.vertices[int(r.v)].incident_faces)
             if f.role == PAD_ROLE}
    cs = _dc.replace(cs, pins=with_structures_moved(cs.pins, by),
                     bands=with_structures_moved(cs.bands, by), linears=tuple(
                         _dc.replace(r, lo=r.lo + moved.get(r.source.inputs[0], 0.0),
                                     hi=r.hi + moved.get(r.source.inputs[1], 0.0))
                         if r.source.generator == CONTACT_GEN and len(r.terms) == 1 else r
                         for r in cs.linears))
    free: set[int] = set()
    for k in by:
        mine = {int(r.v): float(r.z) for r in cs.pins if structure_said(r) == k}
        low = min(mine.values(), default=0.0)
        free |= mine.keys() | {
            v for f in {f for v in mine for f in pm.vertices[v].incident_faces}
            for v in face_vertex_set(pm, pm.faces[f]) if float(z[v]) > low}
    mine = {int(r.v) for r in cs.pins if structure_said(r) in by}
    return cs, free - road - set(stage_air_vertices(pm, law)), mine & road


def with_buildings(pm: PlanarMap, cs: ConstraintSet, z: _t.Sequence[float], law: _t.Any,
                   airport, moved: "_t.Mapping[int, float] | None"):
    """The follower pass of a build: :func:`lot_follow_rewrite`, the buildings that hang
    over the ground stage 2 solved (``moved`` by its rewrite) coming down with it, and
    where the pack states no heights the ground at the airport's own survey."""
    own = airport if getattr(getattr(pm, "authored_ground", None), "stated", True) \
        else on_survey(airport)
    # beside a retaining wall the ground on its own side, past the step the survey smears
    # there, as the map reads it (``planar/build._structure_ground``; MEASURED KBIL
    # 45.803600,-108.534784: a lot at a wall's foot 0.6 m up on the smear)
    fine = None if own is airport else own.dem.survey_at.z_many
    return lot_follow_rewrite(pm, cs, z, law, hung(pm, cs, z, moved or {}, law, airport.dem),
                              fine and smear_sampler(fine, tuple(
                                  getattr(airport, "retaining_walls", ()) or ()), fine))


def _on_survey(pm: PlanarMap, cs: ConstraintSet, fixed: _t.Mapping[int, float],
               free: _t.AbstractSet[int], ground: _t.AbstractSet[int], survey, law: _t.Any
               ) -> tuple[dict[int, float], dict]:
    """``({vertex: level}, report)`` of the ``ground`` followers ``survey`` (of ``(xs, ys)``)
    covers: its height there (what touches a standing level across the stand-off: that
    level) within its cap window, a cap of the lot's or more at the
    service road's (the ground is real, the window only keeps it from tearing off what is
    fixed.  MEASURED KBIL 45.803758,-108.535071: it climbs 10.3 % from the apron to the lot
    over the wall, which 5 % held half a metre low)."""
    lot, road = (role_cap(law, r).longitudinal for r in (LOT_DATUM_ROLE, "service_road"))
    win = _cap_windows(_dc.replace(cs, diffs=tuple(
        _dc.replace(d, cap=road) if lot <= d.cap < road else d for d in cs.diffs)), fixed, free)
    ids = sorted(ground)
    own = survey(*np.array([pm.vertices[v].xy for v in ids], float).reshape(-1, 2).T)
    at = {v: float(s) for v, s in zip(ids, own, strict=True) if np.isfinite(s)}
    met = {int(r.terms[0][0]): 0.5 * (r.lo + r.hi) for r in cs.linears
           if r.source.generator == CONTACT_GEN and len(r.terms) == 1}
    at.update({v: z for v, z in met.items() if v in at})
    out = {v: min(max(s, win[v][0]), win[v][1]) for v, s in at.items()}
    off = sorted((v for v in out if out[v] != at[v]), key=lambda v: (-abs(out[v] - at[v]), v))
    return out, {"on_survey": len(out), "at_contact": len(met.keys() & at.keys()),
                 "clipped_by_caps": len(off), "worst_clipped": [
        (*pm.vertices[v].key, round(out[v] - at[v], 2)) for v in off[:5]]}


def lot_follow_rewrite(pm: PlanarMap, cs: ConstraintSet, z: _t.Sequence[float],
                       law: _t.Any, by: "_t.Mapping[int, float] | None" = None,
                       survey=None) -> tuple[ConstraintSet, dict[int, float], dict] | None:
    """``(rows, constants, report)`` of the follower pass, or ``None`` when
    nothing follows (the pass does not run).  ``by``: the buildings that come down to
    their ground (``constraints/agp_level.hung``; the report's ``restood``).  ``survey``:
    what the ground followers take (:func:`_on_survey`); ``None``: they are solved."""
    from .lot_neck import neck_release
    from .stage_one_map import late_constraints
    levelled = _followers(pm)
    pairs = _record(pm).get("pairs") or {}
    level = {v: q for v, q in pairs.items() if v in levelled and q not in levelled}
    ground = lot_follower_vertices(pm, law) - levelled
    cs, stood, road = _stand(pm, cs, z, by, law) if by else (cs, set(), set())
    free = (levelled if level else set()) | ground | stood
    if not free:
        return None
    fixed = {v: float(z[v]) for v in range(len(z)) if v not in free}
    # A FOLLOWER TWO CONSTANTS' CAPS CANNOT BOTH REACH (an empty window)
    # keeps stage 2's compromise between them: re-solved, the lot levelled
    # beside it pulls it to one side (MEASURED HECA: a lot vertex 0.7 m off
    # ``building10``'s ring, between that ring and a road 18 m away, moved
    # 0.02 m and broke the road-fallback cap by 0.04 m)
    # (a pack that states its heights: the solve reads the contacts, the windows do not.
    # MEASURED KPHX 33.436820,-112.011326: more followers torn there, a road 1.1 m up)
    near = survey is not None
    win = _cap_windows(late_constraints(cs, fixed)[0], fixed, free, near)
    torn = {v for v, (lo, hi) in win.items() if lo > hi}
    if torn:
        torn -= {int(r.v) for r in cs.pins if structure_said(r) in (by or {})}
        free = free - torn
        fixed.update({v: float(z[v]) for v in torn})
        level = {v: q for v, q in level.items() if v in free}
        if not level:
            # no lot left to level: its vertices keep stage 2's answer
            fixed.update({v: float(z[v]) for v in free & levelled})
            free = free - levelled
        if not free:
            return None
    kept, dropped = late_constraints(cs, fixed)
    said: dict = {}
    if survey is not None and ground & free:
        took, said = _on_survey(pm, kept, fixed, free, ground & free, survey, law)
        fixed.update(took)
        free, ground = free - took.keys(), ground - took.keys()
        kept, dropped = late_constraints(cs, fixed)
    win = _cap_windows(kept, fixed, free, near)
    rows, clamped = [], 0
    for v, q in sorted(level.items()):
        lo, hi = win[v]
        t = min(max(fixed[q], lo), hi)
        off = t - fixed[q]
        clamped += abs(off) > 0.0
        rows.append(Linear(((int(v), 1.0), (int(q), -1.0)),
                           off - _LEVEL_SLACK_M, off + _LEVEL_SLACK_M,
                           Source("wall_terrace", LOT_FOLLOW_RULING,
                                  (f"vertex:{v}",)),
                           follows=(int(v),)))
    own, necks = neck_release(kept.rows(), pm, law) if ground else (list(kept.rows()), 0)
    cs_f = ConstraintSet.from_rows([*own, *rows])
    return cs_f, fixed, {"followers": len(free), "lot_level_rows": len(rows),
                         "ground_followers": len(ground & free), "neck_rows": necks,
                         "clamped_to_cap": clamped, "held_torn": len(torn),
                         "dropped": dropped, "restood": dict(by or {}),
                         "road_keeps": sorted(road), **said}
