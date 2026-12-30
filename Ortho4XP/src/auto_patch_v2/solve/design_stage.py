"""§20b STAGE 1's SPLIT — which vertex the AIRSIDE problem owns, and which it
is FOREIGN to (owner RULINGS 2026-09-13dh, ordered 14an: "airside solves
first, everything else conforms"; split out of ``solve/design.py`` by the
1,500-line file law, 2026-10-02, when the pinned-groundside rule below landed).

THIS IS THE SINGLE DERIVATION SITE of stage 1's population (owner 2026-08-30l:
trim at the derivation, never per consumer).  ``solve/design.assemble`` reads
its two returns as ``drop`` / ``fixed`` and nothing re-derives them;
``solve.pin_yield.stage1_read_pins`` and ``tools/v2_solve_replay``'s
``--why-hard`` / stage-1 dump read the same set.  ``solve/design`` re-exports
:func:`stage_split`, so every importer and twin is unchanged.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np
from scipy.spatial import cKDTree

from ..law import Law
from ..law.tables import design as design_law, level_rank, standing_levels
from ..model.constraints import Band, ConstraintSet, Pin, Source
from ..model.deck_withheld import FILL_MARK
from ..model.planar import PlanarMap
from ..model.structures import OBJECT_FLOOR_REF, OBJECT_FLOOR_WALL_REF, WALL_GROUND_REF
from .design_roles import (airside_stage_vertices, groundside_pin_rulings,
                           ruling_head)
from .rows import _Reduction, _reduce

__all__ = ["LOCK", "held_as", "level_lines", "level_rows",
           "levels_off", "off_survey", "settle_lines", "stage_one_entry", "stage_split", "stage_two_levels"]


#: the head of what an earlier stage solved (``[design] level_ranks``)
LOCK = "lock"
#: ground this far off the survey has a wall, a floor or a height of the author's within
#: ``_NEAR_M``, and is no further off it than one of those puts it (``_DEEP_M``)
_OFF_M, _NEAR_M, _DEEP_M = 5.0, 15.0, 15.0
#: what puts the ground off the survey
_CUTS = frozenset({"retaining_wall", "object_pad", "building", "tunnel_trench", "tunnel_ramp"})


class _LevelOff(_t.NamedTuple):
    """One level the surface left, or one that lost to another at its vertex."""

    v: int
    #: the surface less the level (its nearest end), or the loser less the winner
    off_m: float
    tier: str
    #: who states it, and who holds the vertex instead (``""``: only rows)
    who: str
    holds: str
    why: str
    fault: bool


def held_as(levels: _t.Mapping[int, float], generator: str = LOCK, ruling: str = LOCK) -> list[Pin]:
    """A stage's solved ``levels`` as the ``Pin`` rows :func:`levels_off` ranks."""
    src = Source(generator, ruling, ())
    return [Pin(int(v), float(z), src) for v, z in levels.items()]


def stage_two_levels(levels: _t.Mapping[int, float], rep: _t.Mapping[str, _t.Any],
                     law: Law) -> dict[int, float]:
    """THE LOCK stage 2 is handed (docs/SEATING-CONTRACT.md, order 4):
    ``levels`` less those the rewrites' report ``rep`` hands to stage 2 (``stage2_free``:
    the ground stage 1, which has no bridges, carried where one now is), with
    the airside it states itself (``stage2_fixed``: beside a generated deck, on a
    wall-enclosed apron) -- on a level stage 1 solved by at most the lock's give."""
    d = design_law(law)
    most = float(d.level_give_m[d.level_tiers.index(LOCK)])
    free = {int(v) for v in rep.get("stage2_free") or ()}
    out = {int(v): float(z) for v, z in levels.items() if int(v) not in free}
    for v, z in (rep.get("stage2_fixed") or {}).items():
        h = out.get(int(v), float(z))
        out[int(v)] = min(max(float(z), h - most), h + most)
    return out


def level_rows(cs: ConstraintSet, law: Law) -> list["Pin | Band"]:
    """The rows of ``cs`` that state a LEVEL: a ``Pin``, or a ``Band``,
    ``[design] level_ranks`` ranks."""
    ranked: dict[tuple[str, str, bool], bool] = {}
    out = []
    for r in (*cs.pins, *cs.bands):
        key = (r.source.generator, r.source.ruling, isinstance(r, Pin))
        if key not in ranked:
            ranked[key] = level_rank(law, r) is not None
        if ranked[key]:
            out.append(r)
    return out


def stage_one_entry(planar: PlanarMap, cs: ConstraintSet, law: Law,
                    air: _t.AbstractSet[int]
                    ) -> tuple[ConstraintSet, list[tuple[str, tuple[float, float]]]]:
    """WHAT STATES A LEVEL ON THE AIRSIDE IN STAGE 1 (``[design]
    stage1_level_tiers``; docs/SEATING-CONTRACT.md, "The order"): a level of
    another tier on a vertex of ``air`` RAISES and is named -- nothing is locked
    yet, so the pavement would bend to it.  On the fill of a withheld deck
    (``model/deck_withheld.FILL_MARK``) its two ends alone state one
    (``stage1_fill_tiers``): the author's ground there is what the deck spans.
    Returned: ``cs`` without any other, and those, who and where
    (:func:`level_lines` says them).  MEASURED KPHX: a floor 5.7 m under a taxi
    bridge met its corner, and the apron beside it was solved 1.26 m down."""
    d = design_law(law)
    may, on_fill = ({d.level_tiers.index(t) for t in q}
                    for q in (d.stage1_level_tiers, d.stage1_fill_tiers))
    fill = {v for f in planar.faces.values() if FILL_MARK in f.ref
            for ring in (f.ring, *f.holes) for v in planar.ring_vertices(ring)}
    tiers: dict[tuple[str, str, bool], int] = {}
    out, off = [], set()
    for r in level_rows(cs, law):
        if r.v not in air:
            continue
        key = (r.source.generator, r.source.ruling, isinstance(r, Pin))
        if key not in tiers:
            tiers[key] = _t.cast(int, level_rank(law, r))
        if (k := tiers[key]) not in may:
            x, y = planar.vertices[r.v].xy
            raise ValueError(
                f"stage 1: a level of tier {d.level_tiers[k]!r} on the airside at vertex {r.v} "
                f"({x:.2f}, {y:.2f}): {r.source.generator} [{ruling_head(r)}] of "
                f"{next(iter(r.source.inputs), 'no input')} (docs/SEATING-CONTRACT.md, the order)")
        if r.v in fill and k not in on_fill:
            out.append((_said(r), planar.vertices[r.v].xy))
            off.add(r)
    if off:
        cs = _dc.replace(cs, pins=tuple(r for r in cs.pins if r not in off),
                         bands=tuple(r for r in cs.bands if r not in off))
    return cs, out


def _said(row: "Pin | Band") -> str:
    """Who states a level: its head (its generator's, where that is a sentence)
    and what it was read from."""
    head = ruling_head(row)
    return " ".join((head if len(head) < 60 else row.source.generator, *(
        q[:40] for q in row.source.inputs[:1] if not q.startswith("vertex:"))))


def levels_off(rows: "_t.Iterable[Pin | Band]", z: _t.Sequence[float], law: Law,
               gives: _t.Mapping[int, str] | None = None) -> list[_LevelOff]:
    """THE ORDER'S BAR (docs/SEATING-CONTRACT.md, "The order"; ``[design]
    level_ranks``): every level of ``rows`` (:func:`level_rows`) the surface
    ``z`` left by more than ``hard_tol_m``, and every one that lost to another at
    its vertex; the faults first, the worst first.

    At a vertex the levels are taken by rank; one that does not fit what the
    ranks before it leave is LOST to them, any other is held.  A FAULT is a held
    level the surface left with no named reason (``gives``) or by more than its
    tier, or the yielding head that names it, may give (``level_give_m``); two of
    one tier apart; and the locked airside against the author's level or a pad
    there by more than the lock may give -- one of the two was read wrong
    (RULINGS 2026-12-23n)."""
    if not len(z):
        return []
    d = design_law(law)
    tol, tiers, bar = float(d.hard_tol_m), d.level_tiers, d.level_give_m
    named = {f"gives way, named: {h}": m
             for t, m in zip(d.level_ranks, bar, strict=True) for h in t}
    lock = tiers.index(LOCK)
    disputes = {tiers.index("author"), tiers.index("pad")}
    rank: dict[tuple[str, str], int] = {}
    at: dict[int, list[tuple[int, Pin | Band]]] = {}
    for r in rows:
        key = (r.source.generator, r.source.ruling)
        if key not in rank:
            rank[key] = _t.cast(int, level_rank(law, r))
        at.setdefault(int(r.v), []).append((rank[key], r))
    out: list[_LevelOff] = []
    carve, stand = (tiers.index(t) for t in d.level_carves)
    won = standing_levels(law, (r for q in at.values() for _k, r in q if isinstance(r, Pin)))
    for v, q in at.items():
        # (a cut that may not carve the pad there comes after it)
        late = {carve: stand + 0.5} if v in won and won[v][0] == stand else {}
        q.sort(key=lambda t, late=late: late.get(t[0], t[0]))
        lo, hi = -float("inf"), float("inf")
        first, h, why = q[0], float(z[v]), (gives or {}).get(v, "")
        for k, r in q:
            a, b = (r.z, r.z) if isinstance(r, Pin) else (
                -float("inf") if r.lo is None else r.lo, float("inf") if r.hi is None else r.hi)
            if (short := max(a - hi, lo - b)) > tol:
                out.append(_LevelOff(v, short if a > hi else -short, tiers[k], _said(r),
                                    _said(first[1]), "", k == first[0] or (
                                        first[0] == lock and k in disputes and short > bar[lock])))
                continue
            lo, hi = max(lo, a), min(hi, b)
            if (left := max(a - h, h - b)) > tol:
                on = next((_said(p) for _k, p in q if isinstance(p, Pin) and p is not r
                           and abs(p.z - h) <= tol), "")
                out.append(_LevelOff(v, left if h > b else -left, tiers[k], _said(r), on, why,
                                    not why or left > max(bar[k], named.get(why, 0.0))))
    return sorted(out, key=lambda o: (not o.fault, -abs(o.off_m)))


def off_survey(pm: PlanarMap, z: _t.Sequence[float], pins: _t.Iterable[Pin]) -> list[tuple]:
    """``(metres off, vertex)`` of the ground over 5 m off the survey that no wall, floor or
    stated height explains, the worst first: a solve that did not settle (KPHX 2026-12-29:
    pavement 140 m down, 1 km from any wall)."""
    def of(says: _t.Callable) -> set[int]:
        return {v for f in pm.faces.values() if says(f) for r in (f.ring, *f.holes)
                for v in pm.ring_vertices(r)}
    his = {p.v for p in pins} | of(lambda f: f.ref.startswith(OBJECT_FLOOR_WALL_REF) or (
        f.role in _CUTS and f.ref.startswith(OBJECT_FLOOR_REF)))
    made = his | of(lambda f: f.role in _CUTS or f.ref.startswith(
        (OBJECT_FLOOR_REF, WALL_GROUND_REF)))
    ids = list(pm.vertices)
    off = np.array([0.0 if x.dem_z is None else z[v] - x.dem_z
                    for v, x in pm.vertices.items()])
    k = np.array([i for i in np.flatnonzero(~(np.abs(off) <= _OFF_M)) if ids[i] not in his], int)
    if not len(k):
        return []
    xy = np.array([x.xy for x in pm.vertices.values()])
    by = np.array([v in made for v in ids])
    near = cKDTree(xy[by]).query(xy[k])[0] if by.any() else np.full(len(k), np.inf)
    k = k[(near > _NEAR_M) | ~(np.abs(off[k]) <= _DEEP_M)]
    return sorted(((float(off[i]), ids[i]) for i in k), key=lambda t: -abs(t[0]))


def settle_lines(exits: _t.Iterable[_t.Mapping[str, int]], off: _t.Sequence[tuple],
                 pm: PlanarMap, to_ll: _t.Callable) -> list[str]:
    """Did the solve settle, in words: the solves that reached their round limit (``exits``:
    each stage's ``qp_exits``) and the ground :func:`off_survey`; both are 0 where it did."""
    caps = sum(int(e.get("round_cap", 0)) for e in exits)
    bad = "WARNING " if caps or off else ""
    out = [f"{bad}SETTLED: {caps} solve(s) at the round limit, {len(off)} point(s) over "
           f"{_OFF_M:.0f} m off the survey with no wall, floor or stated height to explain it"]
    for d, v in off[:5]:
        lat, lon = to_ll(*pm.vertices[v].xy)
        out.append(f"    {d:+.1f} m at {lat:.6f},{lon:.6f} "
                   + "/".join(sorted({pm.faces[f].ref for f in pm.vertices[v].incident_faces})))
    return out


def level_lines(off: _t.Sequence[_LevelOff], of: int, pm: PlanarMap, to_ll: _t.Callable,
                limit: int = 40, on_fill: "_t.Sequence | None" = None) -> list[str]:
    """:func:`levels_off` in words, one line per pair of sources with its count
    and its worst place, the faults first (the build's log and the replay's);
    ``on_fill`` (:func:`stage_one_entry`) in one line, its first ten."""
    groups: dict[tuple, list[_LevelOff]] = {}
    for o in off:
        groups.setdefault((not o.fault, o.tier, o.who, o.holds, o.why), []).append(o)
    n = sum(o.fault for o in off)
    out = [f"LEVELS (docs/SEATING-CONTRACT.md, the order): {of} stated, {n} FAULT, "
           f"{len(off) - n} given or outranked"]
    for (ok, tier, who, holds, why), q in sorted(
            groups.items(), key=lambda t: (t[0][0], -abs(t[1][0].off_m)))[:limit]:
        w = q[0]
        lat, lon = to_ll(*pm.vertices[w.v].xy)
        roles = "/".join(sorted({pm.faces[f].role for f in pm.vertices[w.v].incident_faces}))
        out.append(f"    {'' if ok else 'FAULT '}{tier} [{who}] {len(q)} x, worst {w.off_m:+.2f} m "
                   f"at {lat:.6f},{lon:.6f} {roles}: "
                   + (why or (f"held by {holds}" if holds else "moved by rows, NO REASON")))
    if len(groups) > limit:
        out.append(f"    ... and {len(groups) - limit} more")
    if on_fill is not None:
        out.append("; ".join([f"stage 1: {len(on_fill)} level(s) on a bridge's stand-in "
                              "pavement left out, not its ends'", *(
            "{} at {:.6f},{:.6f}".format(who, *to_ll(*xy)) for who, xy in on_fill[:10])]))
    return out


def stage_split(planar: PlanarMap, cs: ConstraintSet, law: Law,
                stage_v: _t.AbstractSet[int] | None = None
                ) -> tuple[frozenset[int], dict[int, float]]:
    """§20b STAGE 1's SPLIT: the vertices whose columns are FOREIGN to the
    airside problem, and the dummy values they are fixed at.

    A column is AIRSIDE when any vertex mapped to it is a vertex of an
    airside-pavement face (:func:`airside_stage_vertices`) — the test is on
    the COLUMN, because a rigid ``Flat`` group welded to an apron vertex is
    ONE unknown and the airside's own weld decides it.  Every other FREE
    vertex is foreign: it is fixed (so it carries no column) and every row
    touching it is dropped (``_Rows.drop``), which is the brief's "every row
    whose every column is airside".  A vertex already FIXED — a ``Pin``, a
    threshold, a seam pin (§38) — is never foreign WHERE THE PIN IS THE
    AIRSIDE'S OWN: a constant is not a column, and the rows footed on it
    belong to stage 1 exactly as the law states them.

    A PINNED GROUNDSIDE VERTEX IS FOREIGN (owner RULINGS 2026-10-02v (1),
    issue #143; 2026-09-30aa rule 1 read for EVERY road face, not only the
    mapped-road ribbons — :func:`_groundside_pinned`).  The sentence above was
    the whole rule, and it left the groundside road one door onto the airside:
    a §37 (9) coverage-edge join pin IS a constant, so every road row footed on
    it entered the AIRSIDE problem and held the apron at the core ribbon's
    level — MEASURED 10 such rows at HECA and 21 at KCLT, every one through a
    ``roads.coverage_edge join`` pin, the worst holding an apron ring vertex
    1.00 m up at 30.13577666876, 31.41073906739.  Lane ``roadrows143`` shut
    that door ONE GENERATOR AT A TIME (``roads``, ``transverse``,
    ``pavement_cap`` and the ceiling twin: a row with airside AND groundside
    feet minted one-way on its groundside feet,
    ``constraints/roads.road_pair_side`` — which stays, because it also decides
    who FOLLOWS in stage 2).  This is the same law at stage 1's own site, so it
    holds for every generator there is and for every road face: ``road_ramp``'s
    own ramp and ceiling rows, ``road_cross_section``, and whatever is minted
    next.  The airside vertex solves FREE and the road conforms in stage 2.

    AN UNHELD DATUM COLUMN IS FOREIGN (spec §61 (11), :func:`_unheld_datums`).

    ``stage_v`` names a narrower stage's own vertices in place of the
    airside's — STAGE 0, the runway family alone (``solve/runway_first``,
    owner RULINGS 2026-11-02a (4)); the split is otherwise the same."""
    red0 = _reduce(planar, cs, law)
    air_v = airside_stage_vertices(planar, law) if stage_v is None else stage_v
    if stage_v is None:
        stage_one_entry(planar, cs, law, air_v)
    air_cols = {int(red0.col[v]) for v in air_v if red0.col[v] >= 0}
    air_cols -= _unheld_datums(planar, cs, law, red0)
    foreign: dict[int, float] = dict(
        _groundside_pinned(planar, cs, law, red0, air_v))
    for vid in range(len(planar.vertices)):
        col = int(red0.col[vid])
        if col < 0 or col in air_cols:
            continue
        dz = planar.vertices[vid].dem_z
        foreign[vid] = float(dz) if dz is not None else 0.0
    return frozenset(foreign), foreign


def _unheld_datums(planar: PlanarMap, cs: ConstraintSet, law: Law,
                   red: _Reduction) -> set[int]:
    """THE HELD PAD'S DATUM COLUMNS NO HOLD ROW NAMES IN ``cs`` — the columns
    stage 1 is FOREIGN to (spec §61 (11); §62 (4)).

    A held pad's frontage datum column (``model.platform.datum_vertices``)
    is an unknown of the airside problem FOR ITS HOLD: the weld's two-way
    rows tie the apron contacts to it (``airside_stage_vertices``' own
    reason).  PASS 1a strips every hold row (``HoldPass.strip``: the
    UNPULLED airside), and there the column carries no bending, trend,
    mean or membrane of its own — at most the hard 5 % ceiling twins of its
    pad's dropped frontage rows: a §61 (0) valley the QP's exit lands
    anywhere inside (MEASURED, lane ``holering``: a HECA datum moved
    0.914 m on a null change under 30 satisfied ceilings).  So a datum
    column is airside ONLY while a row of the hold (head
    :data:`HOLD_RULING` or :data:`HOLD_DATUM_RULING`) names it; with none
    it is foreign — fixed at its dummy value, every row touching it
    dropped — and a pad pulls nothing in pass 1a by construction.  A
    column that is airside through a WELD (a stage-1 face's vertex in the
    same rigid class) stays airside: the weld, not the hold, decides it.
    Pass 1b and stage 1 carry the hold's rows, so the column is an unknown
    there exactly as before."""
    from ..model.platform import (HOLD_DATUM_RULING, HOLD_RULING,
                                  datum_vertices, stage_air_vertices)
    stage_v = stage_air_vertices(planar, law)
    dvs = datum_vertices(planar, law, stage_v).values()
    if not dvs:
        return set()
    heads = (HOLD_RULING, HOLD_DATUM_RULING)
    named = ConstraintSet.from_rows(
        r for r in cs.rows() if ruling_head(r) in heads).vertices()
    held_cols = {int(red.col[v]) for v in named if red.col[v] >= 0}
    weld_cols = {int(red.col[v]) for v in stage_v if red.col[v] >= 0}
    return {int(red.col[v]) for v in dvs if red.col[v] >= 0} - held_cols - weld_cols


def _groundside_pinned(planar: PlanarMap, cs: ConstraintSet, law: Law,
                       red: _Reduction, air: _t.AbstractSet[int]
                       ) -> dict[int, float]:
    """THE PINNED GROUNDSIDE VERTICES §20b stage 1 is FOREIGN to, at the value
    the reduction fixed them at (owner RULINGS 2026-10-02v (1), issue #143) —
    ``{vertex: z}``.

    A pin qualifies by its ruling HEAD (``[design] groundside_pin_rulings``,
    the law's own register — there is no hand list here) and by its SIDE:

    * THE TEST IS ON THE RIGID CLASS, not the vertex, exactly as the airside
      test in :func:`stage_split` is on the COLUMN.  A pin welded into a
      ``Flat`` group that contains an airside vertex fixes that whole group —
      the apron's value is in it — so the class is AIRSIDE and keeps every
      row: that road IS the apron (the free-road ruling,
      ``roads.road_pair_side``'s ``PAIR_AIRSIDE``), and dropping the apron's
      own rows there is the one way this rule could MOVE the airside instead
      of freeing it.
    * every vertex of a qualifying class is foreign, not only the pinned one:
      the class is ONE value, so a row footed on any member of it is footed on
      the pin.

    The value is ``red.value`` — the constant the reduction itself assigned —
    so no second reading of the pin's ``z`` can drift from it.  ``assemble``
    substitutes it exactly as a ``Pin`` is substituted (``_reduce``'s
    ``setdefault``: the pin still outranks) and DROPS every row touching the
    class, which is the whole effect.  Stage 2 is untouched: the pin is a pin
    there, and ``road_ramp.welded_join_release`` between the stages still
    releases the join whose welded row cannot hold against stage 1's value."""
    heads = groundside_pin_rulings(law)
    if not heads:
        return {}
    roots = {red.find(int(p.v)) for p in cs.pins if ruling_head(p) in heads}
    if not roots:                       # no such pin: not one find over ``air``
        return {}
    roots -= {red.find(int(v)) for v in air}
    if not roots:
        return {}
    return {vid: float(red.value[vid]) for vid in range(len(planar.vertices))
            if red.find(vid) in roots}


def _welded_faces(planar: PlanarMap) -> set[int]:
    """The WELDED road faces (RULINGS 2026-09-30aa): the mapped-road
    RIBBONS (``model.planar.is_osm_ribbon_ref``) — the same predicate as
    ``constraints/roads.welded_road`` (``solve`` may not import
    ``constraints``).  Measured (lane ``roadweld100``, HECA replay): the
    rule over the apt.dat 1206 routes' own faces moves the reference
    airside (3,537 nodes, worst 1.00 m) — an owner question."""
    from ..model.planar import is_osm_ribbon_ref
    return {f.id for f in planar.faces.values()
            if f.role == "service_road" and is_osm_ribbon_ref(f.ref)}


#: the generators whose rows a WELDED road face MINTS (``constraints/
#: roads.GEN``, ``road_ramp.GEN``, ``pavement_cap.GEN``, ``ceiling.GEN``;
#: ``solve`` may not import ``constraints``, so the names are spelled here
#: and ``tests/auto_patch_v2/test_roadmint100.py`` holds them equal)
_ROAD_GENERATORS = frozenset({"roads", "road_ramp", "pavement_road_cap",
                              "pavement_ceiling"})


def _groundside_minter(planar: PlanarMap, law: Law
                       ) -> _t.Callable[[_t.Any], bool]:
    """RULINGS 2026-09-30aa rule 1: ``row -> True`` when the row names a
    ``face:N`` input whose face is a WELDED road face — the row that face
    MINTED, stage 2's whatever its columns."""
    gs = _welded_faces(planar)

    def _is(row) -> bool:
        if not gs:
            return False
        src = getattr(row, "source", None)
        # THE ROAD'S OWN GENERATORS ONLY (lane roadmint100b, measured
        # CYXY): the apron's edge-portion cap along an edge it shares with
        # a ribbon names the ribbon face as its input too, and dropping
        # those 124 APRON rows from stage 1 moved a pad-welded taxiway
        # 2.26 m at 60.70471799655, -135.07455343850 — the apron's law on
        # its own edge is stage 1's whatever face it reads
        if getattr(src, "generator", None) not in _ROAD_GENERATORS:
            return False
        for t in getattr(src, "inputs", ()) or ():
            if isinstance(t, str) and t.startswith("face:"):
                try:
                    if int(t[5:]) in gs:
                        return True
                except ValueError:
                    continue
        return False
    return _is


def stage_one_on(stage1: _t.Any, law: Law, solve1: _t.Callable, yield_heads
                 ) -> tuple:
    """§20b STAGE 1 ASSEMBLED ON THE RIBBON-FREE MAP (issue #100 round 8,
    master decision option (c); ``pipeline/stage_one_map.StageOne``, read
    duck-typed: ``solve`` may not import ``pipeline``).  Pass 1a, the
    interval, pass 1b and the jetway-strip projection run on
    ``stage1.pm`` / ``stage1.cs`` under that map's own module registries
    (``stage1.scope()``), so every stage-1 row, column, triangle and sheet
    face is the ribbon-free map's by construction.  Returns ``(solve1's
    answer, pass-1a record, released pins, levels, stage-1-read pins,
    strip report)`` with the levels, the released pins and the read pins
    carried onto the FULL map by the coordinate join (``stage1.to_full``);
    the answer itself keeps the ribbon-free ids (``hold.finish`` reads
    them)."""
    from .flex import stage_one
    from .pin_yield import stage1_read_pins
    strip_rep = None
    with stage1.scope():
        stage1.cs, stage1.on_fill = stage_one_entry(
            stage1.pm, stage1.cs, law, airside_stage_vertices(stage1.pm, law))
        pm1, cs1, got, pass1a, yielded1 = stage_one(stage1.pm, stage1.cs, law,
                                                    stage1.hold, solve1)
        drop, levels1 = got[2], got[4]
        read1 = (stage1_read_pins(cs1, yield_heads, drop)
                 | {int(r["v"]) for r in yielded1} if yield_heads else frozenset())
        if stage1.strips:
            from .project_strip import project_strips
            strip_rep = project_strips(pm1, law, stage1.strips, levels1,
                                       got[0].z, cs1.flats)
    to = stage1.to_full
    if strip_rep is not None:
        # the report's vertex ids (targets, clamps) onto the FULL map, which
        # the sidecar publishes the strips on (measured HECA: unmapped, the
        # census read strip:unit:43#16's apron vertices 0.49 m off targets
        # looked up under the wrong ids)
        for d in strip_rep.strips:
            d["targets"] = {j: z for v, z in (d.get("targets") or {}).items()
                            if (j := to(v)) is not None}
            d["clamps"] = [[to(c[0]), *c[1:]] for c in d.get("clamps") or ()
                           if to(c[0]) is not None]
    levels = {j: z for v, z in levels1.items() if (j := to(v)) is not None}
    # RULINGS 2026-11-19s (1): a generated deck takes stage 1's own levels
    # along its ring (``constraints/deck_floor_follow``)
    stage1.solved = dict(levels1)
    s1_read = frozenset(j for j in map(to, read1) if j is not None)
    released = [dict(r, v=to(r["v"]), v_stage1=int(r["v"]))
                for r in yielded1 if to(r["v"]) is not None]
    stage1.report.update(levels=len(levels1), levels_unmapped=len(levels1) - len(levels),
                         released_unmapped=len(yielded1) - len(released))
    return got, pass1a, released, levels, s1_read, strip_rep
