"""THE CARVE UNDER A GENERATED DECK TAKES THE NO-BRIDGE AIRSIDE AS GIVEN
(owner RULINGS 2026-11-19s (1)-(2); ``docs/specs/airside-first-bridges-
spec.md`` section 1 row 4; spec 2123 A1 Q6).

Stage 1 solves the airside with no generated bridge (``planar/
deck_airside``: the deck withheld, its ring filled with the carried
pavement).  Between the two stages (``solve_design``'s ``stage2_rewrite``)
each generated deck of the full map reads that answer ONCE:

* ITS TOP is the stage-1 pavement over its ring -- a Coons patch of the
  stage-1 levels along the ring's four edges (``geom/coons_patch``), exact
  on each edge, so both ends are flush by construction at any slope;
* every full-map AIRSIDE vertex on or inside the ring the coordinate join
  left without a stage-1 level is FIXED at stage 1's surface there, else at
  that patch (``stage2_fixed``), and every vertex the join fixed there that
  the full map does not carry as airside (the deck's ground, the bank's crest
  under the ring's sides) is stage 2's to solve (``stage2_free``): the carve never moves airside;
* its FLOOR pins (``constraints/edge_floor.DECK_FLOOR``) drop to the
  deeper of the planar floor (the lidar road) and the deck's underside
  less the road's clearance: ``patch low - floor_min_m`` (the slab plus
  ``structure_approach.design_clearance_m``), never higher (19s (2)).

Its crest and its cut are ``Pin``s: a vertex a higher level stands at (the
author's, a threshold's) keeps that (``law.tables.standing_levels``).

The patches go to the object stage (``pipeline/generated_publication``)
through the design report (``reach_seed["generated_tops"]``).  A pack
hard deck's floor is the object's own and stays.  Pure: a new set, the
original untouched; no generated deck, no change.  Nothing here names an
airport.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from ..geom.coons_patch import CoonsPatch, edge_profiles
from ..geom.deck_frame import deck_frame as _deck_frame
from ..geom.exact import hypot
from ..model.constraints import Pin, Source
from ..model.planar import stood
from ..model.structures import AUTHORED_LEVEL
from ..model.structures import BRIDGE_GEN as GEN
from .edge_floor import DECK_FLOOR

__all__ = ["floor_follow_rewrite"]

#: the heads of a bridge's own levels (``[design] level_ranks``)
CREST_RULING = "deck.crest = the deck's end (RULINGS 2026-11-19s)"
CUT_RULING = "deck.cut (RULINGS 2026-11-19s)"

#: the cut's own floor and ramp roles (``emit/graded.FLOOR_ROLES``'s
#: tunnel members; ``constraints/edge_deck._FLOOR_ROLES`` reads the ramp)
_CUT_ROLES = ("tunnel_ramp", "tunnel_trench")

#: a vertex this near a ring (m) stands on it: the planar build snaps a
#: vertex to its identity lattice (``law.tables.snap_margin_m``, 0.35 m) and
#: welds a boundary to a pavement edge within ``weld_spacing_m``
_ON_RING_M = 0.6


@_dc.dataclass(frozen=True)
class _StageTwo:
    """What the rewrite hands stage 2 (module doc)."""

    report: dict
    fixed: dict = _dc.field(default_factory=dict)
    free: frozenset = frozenset()
    tops: dict = _dc.field(default_factory=dict)
    #: the stage-2 problem without the cut and the airside to hold at its
    #: answer (``solve/stage_shadow``)
    shadow: dict = _dc.field(default_factory=dict)

    def stage_two(self, rep: _t.Mapping) -> dict:
        """The keys the caller's rewrite report takes: this report, and the
        ``stage2_fixed`` / ``stage2_free`` / ``generated_tops`` that
        ``solve_design`` and the publication read (``stage2_free`` joined
        with what ``rep`` already frees)."""
        out: dict = {"deck_floor_follow": self.report}
        if self.fixed:
            out["stage2_fixed"] = dict(self.fixed)
        if self.free:
            out["stage2_free"] = frozenset(rep.get("stage2_free") or ()) | self.free
        if self.tops:
            out["generated_tops"] = dict(self.tops)
        if self.shadow:
            out["stage2_shadow"] = {**self.shadow, "free": frozenset(
                rep.get("stage2_free") or ()) | frozenset(self.shadow.get("free") or ())}
        return out


def _samples(pm, levels: _t.Mapping[int, float], ring) -> list[tuple[float, float, float]]:
    """``(x, y, z)`` of every ``pm`` vertex with a level on or inside ``ring``."""
    from shapely.geometry import Point
    from shapely.prepared import prep
    near = prep(ring.buffer(_ON_RING_M))
    out = []
    for v, z in levels.items():
        vx = pm.vertices.get(v) if isinstance(pm.vertices, dict) else pm.vertices[v]
        if vx is not None and near.contains(Point(vx.xy)):
            out.append((float(vx.xy[0]), float(vx.xy[1]), float(z)))
    return out


def _patch(db, stage1, pm, levels) -> "tuple[CoonsPatch | None, int]":
    """``(the deck's top, the samples read)`` (module doc): stage 1's levels
    along its ring, else the full map's (no stage-1 map: the end lines'
    stations alone)."""
    from ..geom.walled_trench import deck_polygon
    fr = _deck_frame(db)
    if fr is None:
        return None, 0
    if db.datum:
        # an author's: his ends, moved with the structure they are of
        z, who = db.datum
        a, b = (stood(pm, z, who) + top
                for top in (db.top_a, db.top_b))
        ends = ((0.0, a), (1.0, b))
        return CoonsPatch(*fr, ((0.0, a), (1.0, a)), ((0.0, b), (1.0, b)), ends, ends), 0
    ring = deck_polygon(db)
    solved = getattr(stage1, "solved", None) if stage1 is not None else None
    smp = _samples(stage1.pm, solved, ring) if solved else []
    if smp:
        # ... and stage 1's surface read along each edge every 2 m: its ring
        # filled with the carried pavement is no edge chain there, so its
        # few vertices near an edge miss the pavement between them (KPHX
        # o4gen_6494eed8 at the class width x 2: five samples over its 76 m
        # end, the top 0.9 m under the pavement past it); the full map's
        # airside the coordinate join missed takes the same surface
        # (``solve/design``, the lock)
        smp += _edge_tin(stage1, ring, fr)
    got = edge_profiles(*fr, smp, tol=_ON_RING_M) if smp else None
    if got is None:
        # stage 1 carried no pavement over the ring (a pack structure kept
        # the fill out): the full map's own airside on it, at stage 1's levels
        smp = _samples(pm, levels, ring)
        got = edge_profiles(*fr, smp, tol=_ON_RING_M)
    if got is None and solved:
        # ... else stage 1's surface round the ring, read across it (a TIN)
        smp = _edge_tin(stage1, ring, fr)
        got = edge_profiles(*fr, smp, tol=_ON_RING_M) if smp else None
    return got, len(smp)


def _edge_tin(stage1, ring, fr) -> list[tuple[float, float, float]]:
    """Stage 1's surface (:func:`_tin`) every 2 m round the parallelogram
    ``fr``, where it reads one."""
    from shapely.prepared import prep
    tin = _tin(stage1, prep(ring.buffer(_ON_RING_M)))
    if tin is None:
        return []
    return [(x, y, z) for x, y in _edge_points(*fr, 2.0) if (z := tin((x, y))) is not None]


def _edge_points(o, u, w, step: float) -> list[tuple[float, float]]:
    """Points every ``step`` metres round the parallelogram ``(o, u, w)``."""
    out = []
    for a, d in ((o, u), (o, w), ((o[0] + u[0], o[1] + u[1]), w),
                 ((o[0] + w[0], o[1] + w[1]), u)):
        n = max(1, int(hypot(*d) / step))
        out += [(a[0] + d[0] * k / n, a[1] + d[1] * k / n) for k in range(n + 1)]
    return out


def floor_follow_rewrite(pm, cs, levels: _t.Mapping[int, float], stage1=None, law=None,
                         roads: _t.Sequence[_t.Mapping] = ()) -> tuple[_t.Any, _StageTwo]:
    """``(cs with the generated decks' floor pins moved, _StageTwo)``
    (module doc).  ``levels``: stage 1's levels on the full map's ids;
    ``stage1``: the stage-1 problem (``pipeline/stage_one_map.StageOne``,
    duck-typed: ``.pm`` and ``.solved``), ``law`` for the airside set;
    ``roads``: the generated road bridges (``Airport.road_bridges``), whose
    decks over a deck's cut land at its ends (``deck_carve``)."""
    from shapely.geometry import Point
    from shapely.prepared import prep

    from ..geom.walled_trench import deck_polygon
    from ..model.structures import is_carved
    rep: dict = {"decks": 0, "pins": 0, "max_drop_m": 0.0, "fixed": 0, "freed": 0,
                 "floor": {}, "top_low": {}, "ring_off": {}, "samples": {}}
    decks = [d for d in getattr(pm, "decks", ()) or () if is_carved(d)]
    if not decks:
        return cs, _StageTwo(rep)
    from ..model.platform import stage_air_vertices
    air = stage_air_vertices(pm, law) if law is not None else set()
    # a road's and the cut's own vertices are never the abutment's crest
    from ..law.tables import family
    low = set(_CUT_ROLES) | (set(family(law, "road_cross_section").roles)
                             if law is not None else set())
    fixed: dict[int, float] = {}
    missed: list[int] = []
    # stage 1 ran without the bridges: ground beside one it carried as the pavement
    # over it, and the full map does not, is under it (MEASURED KPHX: a road held at
    # taxiway R's level 5 m over its ground)
    over = {stage1.pm.vertices[v].xy for v in stage_air_vertices(stage1.pm, law)} \
        if stage1 is not None and law is not None else set()
    free = {v for v in levels if v not in air and pm.vertices[v].xy in over}
    crest: dict[int, float] = {}
    tops: dict[str, dict] = {}
    patches: dict[str, CoonsPatch] = {}
    target: dict[str, float] = {}
    for d in decks:
        patch, n_smp = _patch(d, stage1, pm, levels)
        if patch is None:
            rep.setdefault("no_top", {})[d.object_id] = n_smp
            continue
        tops[d.object_id] = {"o": list(patch.o), "u": list(patch.u), "w": list(patch.w),
                             **patch.as_record()}
        patches[d.object_id] = patch
        target[d.object_id] = patch.low() - float(d.floor_min_m or d.depth_m)
        rep["top_low"][d.object_id] = round(patch.low(), 3)
        rep["samples"][d.object_id] = [len(patch.a), len(patch.b), len(patch.s0), len(patch.s1)]
        near = prep(deck_polygon(d).buffer(_ON_RING_M))
        lu = max(1e-9, hypot(patch.u[0], patch.u[1]))
        for v, vx in pm.vertices.items():
            if not near.contains(Point(vx.xy)):
                continue
            roles = {pm.faces[f].role for f in vx.incident_faces}
            s_, _t = patch.st(*vx.xy)
            on_end = min(abs(s_), abs(s_ - 1.0)) * lu <= _ON_RING_M
            if low & roles and not (d.datum and on_end):
                continue                # a road's or the cut's own vertex: stage 2's
            if v in air and v in levels:
                # the join's own level against the patch: the deck's flushness
                off = abs(float(levels[v]) - patch.z(*vx.xy))
                rep["ring_off"][d.object_id] = round(max(off, rep["ring_off"].get(
                    d.object_id, 0.0)), 3)
            if v not in air:
                if on_end:              # the abutment's crest under each end
                    crest[v] = round(patch.z(*vx.xy), 6)
                if on_end or v in levels:
                    free.add(v)
            elif v not in levels:       # the airside the join missed: flush
                fixed[v] = round(patch.z(*vx.xy), 6)
                missed.append(v)
    if missed and getattr(stage1, "solved", None):
        # ... on stage 1's own surface where it has one (``solve/design``, the
        # lock): a deck takes the airside's level, it never sets one (MEASURED
        # KDFW: a taxiway's edge beside an author's deck, 1 m up to its top)
        from ..geom.triangulate import stage_surface
        on = stage_surface(stage1, [pm.vertices[v].xy for v in missed])
        fixed.update((v, float(h)) for v, h in zip(missed, on, strict=True) if h == h)
    # owner 2026-11-19T23:07Z: the cut is the deck's -- its floor, banks,
    # abutment embankments and ramps back to the terrain, levelled from the
    # top just read (``constraints/deck_carve``); never an airside vertex
    #
    # A bridge's levels are LEVELS, stated with their source: which of them stand is
    # the order's to say (``law.tables.standing_levels``).  They carve, never fill
    # (owner 2026-12-23), and a pad of ours gives what its tier may: one already
    # lower, or metres higher, stands (MEASURED KPHX: Terminal 4's lower level,
    # 337.5, in the west bridges' bank at 343.9; a pad at 343.3 beside their floor)
    cut, pins, crests = {}, [], []
    if law is not None:
        from ..law.tables import snap_margin_m, standing_levels
        from .deck_carve import carve_levels
        d_ = law.tables.emit.design
        pad, at = d_.level_tiers.index("pad"), standing_levels(law, cs.pins)
        cut, rep["carve"] = carve_levels(
            pm, decks, patches, air, levels, {**fixed, **crest}, law, roads,
            {v for v, (k, _z) in at.items() if k < d_.level_tiers.index("cut")} - air)
        least = {v: z - d_.level_give_m[pad] for v, (k, z) in at.items() if k == pad}
        crests, pins = ([Pin(v, z, Source(GEN, head, ())) for v, z in own.items()
                         if v not in least or least[v] <= z < at[v][1]] for head, own in (
            (CREST_RULING, crest), (CUT_RULING, {v: z for v, z in cut.items() if v not in crest})))
    ground = getattr(pm, "authored_ground", None)
    if ground is not None and cut:
        # ... and his ground under a face that is not his states his level too
        his = Source(GEN, AUTHORED_LEVEL, ())
        pins += [Pin(v, round(stood(pm, *h), 4), his) for v, h in zip(cut, ground.standing(
            [pm.vertices[v].xy for v in cut], snap_margin_m(law)), strict=True) if h is not None]
    # the same problem without the cut: its answer holds the stage-2 airside
    shadow = {"pins": (*cs.pins, *crests), "flats": cs.flats, "fixed": dict(fixed),
              "free": frozenset(free), "hold": _stage_two_airside(pm, law)} if cut else {}
    pins = [*crests, *pins]
    free.update(cut)
    rep["fixed"], rep["freed"], rep["levels"] = len(fixed), len(free), len(pins)
    cs2 = _floor_pins(pm, cs, target, rep)
    if pins:
        cs2 = _dc.replace(cs2, pins=(*cs2.pins, *pins))
    if cut:
        # the depth a bore asked under its cap leaves with the cut the deck took
        # over: it would hang the cap from the deck's floor instead (one floor
        # per road: the deck's)
        bores = {tn.id for tn in getattr(pm, "structures", ()) or ()
                 if (rep["carve"].get(getattr(tn, "deck_bridge", "")) or {}).get("floor")
                 is not None}
        linears = tuple(r for r in cs2.linears if not (
            r.source.ruling == DECK_FLOOR and r.source.inputs and r.source.inputs[0] in bores))
        # ... and so does a flat group's (a floor held level with vertices
        # the deck did not take: its pin would reach them through the group)
        flats = tuple(f2 for f2 in (_dc.replace(f, group=tuple(v for v in f.group
                                                               if v not in cut))
                                    for f in cs2.flats) if len(f2.group) >= 2)
        rep["carve"]["_vertices"]["flats_left"] = sum(
            1 for f in cs2.flats if set(f.group) & set(cut))
        cs2 = _dc.replace(cs2, flats=flats, linears=linears)
    return cs2, _StageTwo(rep, fixed, frozenset(free), tops, shadow)


def _stage_two_airside(pm, law) -> frozenset:
    """The AIRSIDE-CLASS vertices: every vertex of a face whose role is
    stage 1's (``law.tables.airside_stage_roles``), a road's weld to the
    pavement among them.  Those stage 2 solves -- a plateau's or a lower
    level's pavement, a vertex the full map minted, a stage-1 level a
    rewrite hands stage 2 (``stage2_free``) -- are held
    (``solve/stage_shadow``); the rest are stage-2 constants already, the
    cut's own among them."""
    from ..law.tables import airside_stage_roles
    roles = set(airside_stage_roles(law))
    out: set[int] = set()
    for f in pm.faces.values():
        if f.role in roles:
            for ring in (f.ring, *f.holes):
                out.update(pm.ring_vertices(ring))
    return frozenset(out)


def _tin(stage1, opened) -> "_t.Callable | None":
    """``z(xy)``: stage 1's levelled surface (a linear TIN of its solved
    vertices) -- the no-bridge airside a vertex the full map minted where
    the cut opens pavement takes; ``None`` without a stage-1 answer."""
    solved = getattr(stage1, "solved", None) if stage1 is not None else None
    if not solved:
        return None
    import numpy as np
    from scipy.interpolate import LinearNDInterpolator
    x0, y0, x1, y1 = opened.context.bounds
    pts, zs = [], []
    for v, z in solved.items():
        vx = stage1.pm.vertices.get(v) if isinstance(stage1.pm.vertices, dict) \
            else stage1.pm.vertices[v]
        if vx is not None and x0 - 30.0 <= vx.xy[0] <= x1 + 30.0 \
                and y0 - 30.0 <= vx.xy[1] <= y1 + 30.0:
            pts.append(vx.xy)
            zs.append(float(z))
    if len(pts) < 3:
        return None
    f = LinearNDInterpolator(np.asarray(pts, float), np.asarray(zs, float))

    def z_at(xy) -> "float | None":
        got = float(f(xy[0], xy[1]))
        return got if got == got else None
    return z_at


def _floor_pins(pm, cs, target: _t.Mapping[str, float], rep: dict):
    """``cs`` with each generated deck's floor pins at ``min(pin, target)``;
    ``rep`` takes the counts and each deck's floor."""
    deck_of = {tn.id: getattr(tn, "deck_bridge", "") for tn in getattr(pm, "structures", ()) or ()}
    by_tn: dict[str, float] = {}
    for p in cs.pins:
        if p.source.ruling == DECK_FLOOR and p.source.inputs:
            tid = p.source.inputs[0]
            if deck_of.get(tid) in target:
                by_tn[tid] = max(by_tn.get(tid, -float("inf")), float(p.z))
    for tid, z in by_tn.items():
        oid = deck_of[tid]
        floor = min(z, target[oid])
        cur = rep["floor"].get(oid)
        rep["floor"][oid] = round(floor if cur is None else min(cur, floor), 3)
    drop = {tid: target[deck_of[tid]] - z for tid, z in by_tn.items()
            if target[deck_of[tid]] < z - 1e-6}
    if not drop:
        return cs
    pins = []
    for p in cs.pins:
        tid = p.source.inputs[0] if p.source.ruling == DECK_FLOOR and p.source.inputs else None
        if tid in drop:
            p = _dc.replace(p, z=float(p.z) + drop[tid])
            rep["pins"] += 1
        pins.append(p)
    rep["decks"] = len({deck_of[t] for t in drop})
    rep["max_drop_m"] = round(-min(drop.values()), 3)
    return _dc.replace(cs, pins=tuple(pins))
