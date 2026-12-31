"""STAGE 1 IS ASSEMBLED ON THE RIBBON-FREE MAP (issue #100, round 8; owner
RULINGS 2026-09-30z (1) "airside is king", 30aa rule 1; PM master decision
option (c), 2026-10-03).

THE RULE.  §20b's stage 1 — the airside problem, solved first — is built
from the planar map WITHOUT any mapped-road ribbon: the classification with
its ribbon cells removed goes through the caller's OWN prefix (the planar
build, the target channels, the shape stage, the constraint generators, the
jetway strips and the hold binding).  That is exactly the problem the build
had before ribbons existed, so every stage-1 row, column, triangle and sheet
face is the ribbon-free map's BY CONSTRUCTION, and a ribbon can reach no
stage-1 row however it displaces a groundside face along the airside rim.
The ribbons are minted onto the finished map (``planar/ribbons``, pass C)
and contribute ONLY stage-2 rows: stage 2 solves the full map with every
airside column stage 1 levelled substituted as a constant.

WHY NOT A VIEW.  Rounds 4-7 tried to keep one map and veto the ribbons'
effect per consumer (separators, shape labels, edge portions, then ghost
rings re-minting the displaced face's rows): every veto left a residue
(round 7, HECA: 82 one-sided stage-1 rows removed -> 8, but 22 -> 292
added).  Deriving stage 1 off its own map trims at the single derivation
site (owner RULINGS 2026-08-30l) — there is nothing to veto.

THE JOIN between the two maps is CANONICAL: by vertex coordinate, which
pass C keeps byte-identical for every airside and pad vertex (the round-6
bar ``ribbon_airside_added / _removed`` 0 / 0).  Stage 1's levels, its
released pins, its fronting set and its hold rows cross by that join; a
vertex the full map does not carry is COUNTED (``unmapped``), never guessed.

THE REGISTRIES the planar stage fills and the generators read
(``model.registries``, carried by each map since #841) are the ribbon-free
map's while stage 1 is derived and solved — every pass reads them off
``StageOne.pm`` — and the full map's everywhere else; :meth:`StageOne.scope`
re-installs the ribbon-free map's from its record and carries the hold's
report into the full map's (``pipeline/capture_state``).
"""
from __future__ import annotations

import contextlib
import dataclasses as _dc
import typing as _t

from ..model.constraints import (Band, ConstraintSet, Diff, Flat, Linear,
                                 Offset, Pin)

__all__ = ["StageOne", "base_pad_map", "ribbon_free", "stage_one_classification",
           "stage_one_problem", "remap_row",
           "gap_free", "late_constraints", "over_standing",
           "row_vertices", "stage_head"]


def base_pad_map(cl):
    """``cl`` with MAIN'S PAD SET in place of its own (``Classification.
    base_pads``: the pads minted with the 19w slope witness disarmed), or
    ``None`` when the witness changed no pad.  PADS FOLLOW THE SOLVED
    AIRSIDE, THEY NEVER LEAD IT (master 2026-10-20 on owner RULINGS
    2026-10-19w): stage 1 is the airside's problem with the pads the airport
    had before 19w — the aprons cut back to THOSE pads (23a) — and the 19w
    pads, their cluster outlines, the door lines and the blend
    (``constraints/door_pad``, not armed on this map) are stage 2's,
    against stage 1's constants.  MEASURED (HECA replay against no slope
    pads): leading the airside, 19w moved 1,902 airside vertices up to
    0.74 m and the door pads 1,974 more up to 2.27 m, far from any pad;
    dropping the pads from stage 1 instead (main's 69 footprint pads on
    the slope region among them) re-cut the aprons and still moved 545 up
    to 1.10 m.  The pads left out stay named (``unborne_pads``): what they
    close to aircraft on the full map is no apron on this one."""
    base = getattr(cl, "base_pads", None)
    if base is None:
        return None
    pads = tuple(c for c in cl.cells if c.role == "building" and c.kind == "building")
    cells = tuple(c for c in cl.cells if c not in pads) + tuple(base)
    return _dc.replace(cl, cells=cells, base_pads=None, unborne_pads=pads)


def ribbon_free(cl):
    """``cl`` without its mapped-road ribbon cells, or ``None`` when it has
    none (then the map IS ribbon-free and stage 1 is assembled on it)."""
    from ..classify.roles import is_late_cell
    cells = tuple(c for c in cl.cells if not is_late_cell(c))
    if len(cells) == len(cl.cells):
        return None
    return _dc.replace(cl, cells=cells)


def _items(vertices):
    """``(id, vertex)`` of a map's vertex table (a dict, or a list)."""
    return vertices.items() if isinstance(vertices, dict) else enumerate(vertices)


def gap_free(cl):
    """``cl`` without its LAST-STAGE cells — the #2114 car lots
    (``classify/car_lot``) — or ``None`` when it has none: THE BASE MAP of
    the last stage (below)."""
    from ..model.planar import is_car_lot_ref
    cells = tuple(c for c in cl.cells if not is_car_lot_ref(getattr(c, "ref", "")))
    if len(cells) == len(cl.cells):
        return None
    return _dc.replace(cl, cells=cells)


def row_vertices(row) -> tuple[int, ...]:
    """Every vertex ``row`` names (its ``follows`` leaders are not unknowns
    of the row and are not counted)."""
    if isinstance(row, (Pin, Band)):
        return (int(row.v),)
    if isinstance(row, (Diff, Offset)):
        return (int(row.a), int(row.b))
    if isinstance(row, Flat):
        return tuple(int(v) for v in row.group)
    if isinstance(row, Linear):
        return tuple(int(v) for v, _c in row.terms)
    raise TypeError(f"stage_one_map: unknown row type {type(row).__name__}")


#: the head suffix of a ceiling row the last stage widens (below)
LAST_STAGE_SUFFIX = ", last stage"


#: the head suffix of a connected pavement piece's own grade cap
#: (``pipeline/connected_pavement``): ranked under the roads' rows
PAVEMENT_SUFFIX = ", connected pavement"


def stage_head(ruling: str, suffix: str = LAST_STAGE_SUFFIX) -> str:
    """``ruling`` with its HEAD (the text before the first parenthesis)
    suffixed ``suffix``, the ruling text kept."""
    head, sep, rest = str(ruling).partition("(")
    return f"{head.strip()}{suffix}{' ' + sep + rest if sep else ''}"


def late_constraints(cs: ConstraintSet, fixed: _t.Mapping[int, float],
                     yield_heads: _t.AbstractSet[str] = frozenset(),
                     widen_heads: _t.AbstractSet[str] = frozenset(),
                     widen_floor_m: float = 0.0,
                     no_widen: _t.AbstractSet[int] = frozenset(),
                     alone: bool = False
                     ) -> tuple[ConstraintSet, dict]:
    """THE LAST STAGE'S OWN ROWS (spec §53 (10), master 2026-10-04): a row
    with NO unknown is not the last stage's.  Every row whose vertices are
    ALL constants of the earlier stages is dropped — so a PIN restated on
    the full map never moves an earlier stage's level, and a law row between two fixed
    vertices is the earlier stage's residual, already published there, not
    a row this stage can answer for.  ``(set, {type: dropped})``.

    A HARD CEILING BETWEEN TWO UNKNOWNS CARRIES THE CUT'S OWN PAIR TEST
    (spec §55 (5), §55 (14) Q-F): a ``Diff`` of a ``widen_heads`` head whose
    vertices are ALL unknowns of this stage is widened to ``|dz| <= cap x d
    + widen_floor_m`` (``cap + floor / d``; the floor is the law's
    ``terrace.pad_terrace_floor_m``, the caller's) and re-sourced under
    :func:`stage_head`, which ``[design] hard_conflict_ranks`` lists
    in the groundside tier.  The stations the cut grouped are pairwise
    consistent under exactly this inequality, so a follow row and a widened
    cap never conflict by construction and the cap gives by the floor over
    its chord and no more.  (A TIER alone does not bound it: a relaxed row
    is demoted to a soft penalty — probed, 22 chords stood over the floor.)
    A row touching a node of ``no_widen`` (a released neck station, #1918
    R4) is never widened: its kerb holds the pad road's own law.

    ``alone`` (THE CAR LOTS' STAGE, #2114 round 2 P1/P3): the followers are
    SOLVED ALONE against the constants — every row naming both an unknown
    and a constant leaves too (``coupled``), whatever generator minted it
    (§28's frontage, the apron-edge ramp, the road-end contact, ...): the
    stage's own follow rows (``constraints/car_lot_follow``) are the one
    relation between a car lot and the ground standing beside it."""
    kept, dropped = [], {}
    widened = 0
    for r in cs.rows():
        if widen_heads and str(r.source.ruling).split("(")[0].strip() in widen_heads \
                and not any(v in fixed or v in no_widen for v in row_vertices(r)):
            r = _dc.replace(r, source=_dc.replace(
                r.source, ruling=stage_head(r.source.ruling)))
            if isinstance(r, Diff) and r.d > 0.0 and widen_floor_m > 0.0:
                r = _dc.replace(r, cap=r.cap + widen_floor_m / r.d)
            widened += 1
        if isinstance(r, Pin) and int(r.v) not in fixed \
                and str(r.source.ruling).split("(")[0].strip() in yield_heads:
            # A YIELDING PIN ON A FOLLOWER IS RELEASED (spec §53 (17)): a
            # follower ribbon's §37 (9) join pin is the core ribbon's level,
            # restated on the full map; the stage has no pin-yield pass, and
            # held hard it keeps the ribbon on its terrain against the fixed
            # ground beside it (MEASURED: ``small_roads:-18733`` pinned at
            # 87.51 beside an apron at 82.41)
            dropped["Pin (yielding, on a follower)"] = \
                dropped.get("Pin (yielding, on a follower)", 0) + 1
            continue
        vs = row_vertices(r)
        if all(v in fixed for v in vs):
            k = type(r).__name__
            dropped[k] = dropped.get(k, 0) + 1
        elif alone and any(v in fixed for v in vs):
            k = f"coupled: {r.source.generator}"
            dropped[k] = dropped.get(k, 0) + 1
        else:
            kept.append(r)
    if widened:
        dropped["widened by the floor (ceiling, all unknowns)"] = widened
    return ConstraintSet.from_rows(kept), dropped


def over_standing(standing: ConstraintSet, own: ConstraintSet, led: _t.AbstractSet[int],
                  new: _t.AbstractSet[int]) -> ConstraintSet:
    """THE ROWS OVER A LAST STAGE'S MAP: ``standing``, the base's, less those of
    a vertex the stage leads (``led``: the stage made them again), with
    ``own``'s that name one of ``new``."""
    rows = {}
    for f in _dc.fields(standing):
        was, got = getattr(standing, f.name), getattr(own, f.name)
        rows[f.name] = (
            *(was if not led else (r for r in was if led.isdisjoint(row_vertices(r)))),
            *(r for r in got if not new.isdisjoint(row_vertices(r))))
    return ConstraintSet(**rows)


def remap_row(row, vmap: _t.Mapping[int, int]):
    """``row`` with every vertex id read through ``vmap``; ``None`` when a
    vertex has no counterpart."""
    def m(v):
        return vmap.get(int(v))

    def mf(f):
        if f is None:
            return None
        if isinstance(f, tuple):
            out = tuple(m(v) for v in f)
            return None if None in out else out
        return m(f)
    if isinstance(row, Pin):
        v = m(row.v)
        return None if v is None else _dc.replace(row, v=v)
    if isinstance(row, Band):
        v = m(row.v)
        return None if v is None else _dc.replace(row, v=v)
    if isinstance(row, (Diff, Offset)):
        a, b = m(row.a), m(row.b)
        if a is None or b is None:
            return None
        if isinstance(row, Diff):
            fo = mf(row.follows)
            if row.follows is not None and fo is None:
                return None
            return _dc.replace(row, a=a, b=b, follows=fo)
        return _dc.replace(row, a=a, b=b)
    if isinstance(row, Flat):
        g = tuple(m(v) for v in row.group)
        return None if None in g else _dc.replace(row, group=g)
    if isinstance(row, Linear):
        ts = tuple((m(v), c) for v, c in row.terms)
        if any(v is None for v, _c in ts):
            return None
        fo = mf(row.follows)
        if row.follows is not None and fo is None:
            return None
        return _dc.replace(row, terms=ts, follows=fo)
    raise TypeError(f"stage_one_map: unknown row type {type(row).__name__}")


@_dc.dataclass
class StageOne:
    """The ribbon-free map's stage-1 problem, bound to the full map by
    coordinate.  ``solve.design.solve_design(stage1=...)`` reads it
    duck-typed (``solve`` may not import ``pipeline``)."""

    pm: _t.Any                 #: the ribbon-free PlanarMap
    cs: ConstraintSet          #: its constraint set
    strips: _t.Any             #: its jetway strips
    hold: _t.Any               #: its hold binding (``no_step.HoldPass``)
    state: dict                #: its capture-state record
    vmap: dict = _dc.field(default_factory=dict)   #: ribbon-free vid -> full vid
    unmapped: int = 0          #: ribbon-free vertices the full map lacks
    #: stage 1's solved levels on ITS ids (``solve/design_stage.stage_one_on``):
    #: the no-bridge pavement a generated deck takes (``constraints/
    #: deck_floor_follow``)
    solved: dict = _dc.field(default_factory=dict)
    report: dict = _dc.field(default_factory=dict)
    #: the levels on a withheld deck's fill that were left out, who and where
    #: (``solve/design_stage.stage_one_entry``)
    on_fill: list = _dc.field(default_factory=list)
    #: the levels of a tier that may set no airside, left out likewise;
    #: ``None`` (a harness build): one stops the build
    refused: "list | None" = None
    #: the FULL map's registries (:meth:`bind`): stage 1's hold report is
    #: carried into them at every :meth:`scope` exit
    full: _t.Any = None

    def bind(self, pm_full) -> "StageOne":
        """The canonical join to the full map (vertex coordinate)."""
        self.full = pm_full.registries
        at = {tuple(v.xy): i for i, v in _items(pm_full.vertices)}
        self.vmap = {}
        miss = 0
        for i, v in _items(self.pm.vertices):
            j = at.get(tuple(v.xy))
            if j is None:
                miss += 1
            else:
                self.vmap[i] = j
        self.unmapped = miss
        self.report.update(vertices=len(self.pm.vertices),
                           full_vertices=len(pm_full.vertices), unmapped=miss)
        return self

    @contextlib.contextmanager
    def scope(self):
        """The ribbon-free map's registries re-installed from its record for
        the duration (every pass reads them off ``self.pm``, #841); its
        mutations recorded and the full map's record restored after."""
        from . import capture_state as _cs
        reg = self.pm.registries
        saved = _cs.collect(self.full) if self.full is not None else None
        _cs.install(reg, self.state)
        try:
            yield self
        finally:
            self.state = _cs.collect(reg)   # stage 1's own mutations stay its own
            if self.full is not None:
                _cs.install(self.full, saved)
                # ... but the hold's per-block REPORT (the reach interval, the
                # datum's median — no vertex id) is the BUILD's: the sidecar's
                # ``platforms[]`` and the frontage warning read it off the full
                # map's registry (spec §56 (3))
                from ..model.platform import hold_report, install_hold_report
                install_hold_report(self.full.held, hold_report(reg.held))

    def to_full(self, vid: int) -> int | None:
        return self.vmap.get(int(vid))

    def rows_to_full(self, rows) -> tuple[list, int]:
        out, lost = [], 0
        for r in rows:
            q = remap_row(r, self.vmap)
            if q is None:
                lost += 1
            else:
                out.append(q)
        return out, lost

    def apply_full(self, cs_full: ConstraintSet, free: frozenset = frozenset()
                   ) -> ConstraintSet:
        """``HoldPass.apply`` on the FULL map's set: the hold rows pass 1b
        derived on the ribbon-free map, carried by the join -- less every
        carried row naming a vertex of ``free``, stage 2's own (a generated
        deck's carve, ``constraints/deck_floor_follow``)."""
        res = getattr(self.hold, "result", None)
        if self.hold is None or res is None:
            return cs_full
        base = self.hold.strip(cs_full) or cs_full
        if hasattr(self.hold, "widened"):
            base = self.hold.widened(base, self.to_full)   # 08d (2), by the join
        rows, lost = self.rows_to_full(res.rows)
        if free:
            from ..solve.pin_yield import row_vertices
            kept = [r for r in rows if not free.intersection(row_vertices(r))]
            self.report["hold_rows_stage_two"] = len(rows) - len(kept)
            rows = kept
        self.report["hold_rows_unmapped"] = lost
        return ConstraintSet.from_rows([*base.rows(), *rows])

    def planar_of_full(self, pm_full):
        """``HoldPass.planar_of`` on the FULL map: the fronting set pass 1b
        published, carried by the join."""
        res = getattr(self.hold, "result", None)
        fr = getattr(res, "fronting", None)
        if not fr:
            return pm_full
        fv = frozenset(j for j in (self.to_full(v) for v in fr) if j is not None)
        fref = {j: z for v, z in dict(res.fronting_ref).items()
                if (j := self.to_full(v)) is not None}
        return _dc.replace(pm_full, fronting_vertices=fv, fronting_ref=fref)


def stage_one_classification(cl, full=None) -> tuple | None:
    """``(cl0, cl_b, cl_r)``: the classification stage 1 is derived on
    (main's pad set, :func:`base_pad_map`, then no ribbon,
    :func:`ribbon_free`) and the two steps' own results, or ``None`` when
    ``cl`` carries no ribbon and no 19w pad -- unless ``full`` (the full
    map) carries a GENERATED deck: stage 1 is then the no-bridge airside
    on ``cl`` itself (RULINGS 2026-11-19s (1), ``planar/deck_airside``) --
    or ground of his that binds no aircraft pavement, which stage 1's map
    leaves out (``geom/authored_ground.Ground.without_ground``)."""
    cl_b = base_pad_map(cl)
    cl_r = ribbon_free(cl_b if cl_b is not None else cl)
    cl0 = cl_r if cl_r is not None else cl_b
    if cl0 is None and full is not None:
        from ..model.structures import is_carved
        his = getattr(full, "authored_ground", None)
        if any(is_carved(d) for d in getattr(full, "decks", ()) or ()) or (
                his is not None and his.without_ground() is not his):
            return (cl, None, None)
    return None if cl0 is None else (cl0, cl_b, cl_r)


def stage_one_problem(cl, derive: _t.Callable[[_t.Any], tuple],
                      caller: _t.Any = None, full: _t.Any = None,
                      split: tuple | None = None) -> StageOne | None:
    """THE RIBBON-FREE STAGE-1 PROBLEM: ``derive(cl0) -> (pm, cs, strips,
    hold)`` is the CALLER's own prefix (the build's, the replay's) run on
    the classification without ribbons.  ``None`` when ``cl`` carries no
    ribbon.  The registries the derivation fills (the ribbon-free map's
    own) are recorded as the problem's, and ``caller`` (the full map's
    ``registries``) is re-installed from its snapshot around it.  ``full``
    (the full map): its decks and deck anchors are stage 1's
    (``model/stage_one.from_full``, deck redesign §1).  ``split``: what
    :func:`stage_one_classification` already gave for ``cl`` (the build's
    stage 1 run ahead, ``pipeline/stage_one_ahead``)."""
    split = stage_one_classification(cl, full) if split is None else split
    if split is None:
        return None
    cl0, cl_b, cl_r = split
    from ..constraints.door_pad import stage_one as _no_door_pads
    from ..model.stage_one import from_full
    from . import capture_state as _cs
    saved = _cs.collect(caller) if caller is not None else None
    try:
        with _no_door_pads(), \
                (from_full(full) if full is not None else contextlib.nullcontext()):
            pm0, cs0, strips0, hold0 = derive(cl0)
        state0 = _cs.collect(pm0.registries)
    finally:
        if caller is not None:
            _cs.install(caller, saved)
    n_base = 0 if cl_b is None else len(cl.base_pads)
    n_pads = 0 if cl_b is None else len(cl.cells) - len(cl_b.cells) + n_base
    # (the ONE strict reader, as ``airport/group_integrity.hold``)
    from O4_Unpatched_Airports import strict
    return StageOne(pm0, cs0, strips0, hold0, state0,
                    report={"ribbon_cells": 0 if cl_r is None else
                            len(cl_b.cells if cl_b is not None else cl.cells)
                            - len(cl_r.cells),
                            "pads_main": n_base, "pads_19w": n_pads},
                    refused=None if strict() else [])
