"""Twins of the §53 (9) LAST STAGE's population (``pipeline/stage_one_map``):
the followers are the ramp-foot run-outs, less every vertex a leader carries;
the constants are the base map's levels by the coordinate join; a vertex
neither has is counted, never guessed."""
from __future__ import annotations

import types

import pytest
from auto_patch_v2.classify.roles import Cell
from auto_patch_v2.pipeline import stage_one_map as som


def _pm(coords, faces):
    """A map whose face rings are cycles of EDGE ids, as ``PlanarMap``'s are
    (an edge = an unordered vertex pair, numbered as first met)."""
    eid: dict = {}
    ends: dict = {}

    def edge(a, b):
        k = frozenset((a, b))
        if k not in eid:
            eid[k] = 1000 + len(eid)
            ends[eid[k]] = (a, b)
        return eid[k]
    fs = {}
    for i, (role, ref, ring) in enumerate(faces):
        n = len(ring)
        fs[i] = types.SimpleNamespace(
            id=i, role=role, ref=ref, holes=(),
            ring=tuple(edge(ring[k], ring[(k + 1) % n]) for k in range(n)))
    return types.SimpleNamespace(
        vertices={i: types.SimpleNamespace(xy=xy) for i, xy in enumerate(coords)},
        faces=fs, ramp_runouts={"runout:0": ()},
        ring_vertices=lambda cyc: tuple(v for e in cyc for v in ends[e]))


#   0---1---2---3---4      apron | run-out | road | lot, a far road beyond
#   |   |   |   |   |
#   5---6---7---8---9
COORDS = [(float(x), 1.0) for x in range(5)] + [(float(x), 0.0) for x in range(5)] \
    + [(10.0, 0.0), (11.0, 0.0), (11.0, 1.0), (10.0, 1.0)]
FACES = [("apron", "pav1", (0, 1, 6, 5)),
         ("service_road", "runout:0", (1, 2, 7, 6)),
         ("service_road", "small_roads:-7", (2, 3, 8, 7)),
         ("parking_lot", "dsf:pol10", (3, 4, 9, 8)),
         ("service_road", "small_roads:-9", (10, 11, 12, 13)),
         ("service_road", "route3", (4, 9, 10, 13))]


def test_gap_free_drops_the_car_lots_and_keeps_the_pad_roads():
    """RULINGS 2026-12-12a: a road admitted for a pad stands in the base."""
    import dataclasses as dc

    from auto_patch_v2.model.planar import CAR_LOT_PREFIX

    @dc.dataclass
    class CL:
        cells: tuple

    def cell(i, role, ref, ev=None):
        return Cell(i, role, ref, ((0, 0), (1, 0), (1, 1)), (), None, None, "groundside",
                    role, ev or {})
    cells = (cell(0, "apron", "pav1"), cell(1, "groundside_pavement", "gap:0"),
             cell(2, "service_road", "small_roads:-7", {"pad_road": 1.0}),
             cell(3, "parking_lot", CAR_LOT_PREFIX + ":0"))
    assert som.gap_free(CL(cells[:3])) is None
    assert [c.ref for c in som.gap_free(CL(cells)).cells] == ["pav1", "gap:0", "small_roads:-7"]


def test_a_row_with_no_unknown_is_not_the_last_stages():
    """A pin restated on the full map never moves an earlier stage's level,
    and a law row between two constants is the earlier stage's own."""
    from auto_patch_v2.model.constraints import ConstraintSet, Diff, Pin, Source
    src = Source("twin", "twin (2026-10-04)", ())
    rows = [Pin(v=1, z=99.0, source=src), Pin(v=7, z=50.0, source=src),
            Diff(a=1, b=2, cap=0.01, d=10.0, source=src),
            Diff(a=2, b=7, cap=0.01, d=10.0, source=src)]
    cs, dropped = som.late_constraints(ConstraintSet.from_rows(rows), {1: 10.0, 2: 11.0})
    kept = list(cs.rows())
    assert dropped == {"Pin": 1, "Diff": 1}
    assert sorted(som.row_vertices(r) for r in kept) == [(2, 7), (7,)]


def test_a_yielding_pin_on_a_follower_is_released():
    from auto_patch_v2.model.constraints import ConstraintSet, Pin, Source
    join = Source("road_coverage_join", "roads.coverage_edge join (27a (10))", ())
    other = Source("twin", "tunnel.mouth_depth_m (x)", ())
    rows = [Pin(v=7, z=87.51, source=join), Pin(v=8, z=50.0, source=other)]
    cs, dropped = som.late_constraints(ConstraintSet.from_rows(rows), {1: 10.0},
                                       frozenset({"roads.coverage_edge join"}))
    assert [r.v for r in cs.rows()] == [8]
    assert dropped == {"Pin (yielding, on a follower)": 1}
    # without the register nothing is released
    assert len(list(som.late_constraints(ConstraintSet.from_rows(rows), {1: 10.0})[0].rows())) == 2



def test_a_released_follower_join_is_published_as_a_yield():
    """#1093 (27a (10)): the join pin the last stage releases on a follower
    is recorded as a released join, so the core ribbon takes the patch's
    level there; a pin on a constant and a pin that is no join are not
    (KCLT ``small_roads:-8201``: 5.18 m)."""
    from auto_patch_v2.model.constraints import ConstraintSet, Pin, Source
    from auto_patch_v2.pipeline.late_stage import follower_join_yields
    join = Source("road_coverage_join", "roads.coverage_edge join (27a (10))", ())
    rows = [Pin(v=7, z=215.75, source=join), Pin(v=1, z=99.0, source=join),
            Pin(v=8, z=50.0, source=join)]
    pm = types.SimpleNamespace(
        road_coverage_join={7: 215.75, 1: 99.0},
        vertices={v: types.SimpleNamespace(xy=(float(v), 0.0)) for v in (1, 7, 8)})
    got = follower_join_yields(pm, ConstraintSet.from_rows(rows), {1: 10.0},
                               frozenset({"roads.coverage_edge join"}))
    assert [(r["v"], r["pinned_m"]) for r in got] == [(7, 215.75)]


def test_a_ceiling_between_two_unknowns_is_widened_by_the_floor_and_one_on_a_constant_is_not():
    """Spec §55 (5), §55 (14) Q-F: the two pavement ceilings on rows whose
    vertices are ALL last-stage unknowns carry the pair test's own
    inequality — the slack over the chord is the floor exactly — and rank
    with the stage's own rows; the law text stays."""
    from auto_patch_v2.constraints.ceiling import RULING as CEIL
    from auto_patch_v2.constraints.pavement_cap import RULING as FALLBACK
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.constraints import ConstraintSet, Diff, Source
    from auto_patch_v2.solve.design_roles import hard_rulings, ruling_head
    from auto_patch_v2.solve.feasibility import tier_of
    rows = [Diff(a=7, b=8, cap=0.05, d=10.0, source=Source("pavement_ceiling", CEIL, ())),
            Diff(a=2, b=7, cap=0.05, d=10.0, source=Source("pavement_ceiling", CEIL, ())),
            Diff(a=7, b=8, cap=0.08, d=10.0, source=Source("pavement_road_cap", FALLBACK, ())),
            Diff(a=7, b=8, cap=0.08, d=10.0, source=Source("roads", "other law (x)", ()))]
    heads = frozenset(r.split("(")[0].strip() for r in (CEIL, FALLBACK))
    cs, rep = som.late_constraints(ConstraintSet.from_rows(rows), {2: 11.0},
                                   widen_heads=heads, widen_floor_m=1.0)
    kept = list(cs.rows())
    assert rep == {"widened by the floor (ceiling, all unknowns)": 2}
    wide = [r for r in kept if ruling_head(r).endswith(som.LAST_STAGE_SUFFIX)]
    assert sorted(r.cap * r.d for r in wide) == pytest.approx([0.05 * 10.0 + 1.0, 0.08 * 10.0 + 1.0])
    assert sorted(r.cap * r.d for r in kept if r not in wide) == pytest.approx([0.5, 0.8])
    got = sorted(ruling_head(r) for r in kept)
    assert got == sorted(["other law", CEIL.split("(")[0].strip(),
                          CEIL.split("(")[0].strip() + som.LAST_STAGE_SUFFIX,
                          FALLBACK.split("(")[0].strip() + som.LAST_STAGE_SUFFIX])
    law = Law.for_airport("HECA")
    tiers, hard = tier_of(law), hard_rulings(law)
    ground = max(tiers.values())
    for r in (CEIL, FALLBACK):
        new = ruling_head(types.SimpleNamespace(source=Source("g", som.stage_head(r), ())))
        assert new in hard and tiers[new] == ground          # groundside, hard
        assert tiers[r.split("(")[0].strip()] < ground       # the law's own rank stands
        assert som.stage_head(r).endswith(r[r.index("("):])   # the text is kept


def test_the_build_enters_the_last_stage_once_at_every_airport():
    """Spec §55 (9), owner RULINGS 2026-12-12d: ``pipeline/build.build`` enters
    the last stage (``run_last_stages``: the graded roads' runs, the ramp
    feet's, the car lots) at ONE site, under NO condition -- a road may leave
    any airport's patch off its ground; with nothing to do it answers ``None``."""
    import ast
    import importlib
    import inspect
    _build = importlib.import_module("auto_patch_v2.pipeline.build")
    calls, guarded = [], []

    def walk(node, under):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call) and getattr(child.func, "id", "") == "run_last_stages":
                calls.append(child)
                guarded.append(under)
            walk(child, under or isinstance(child, ast.If))
    walk(ast.parse(inspect.getsource(_build)), False)
    assert len(calls) == 1 and guarded == [False]
    src = inspect.getsource(_build._build)          # build's body (#2206 step 3)
    assert "cl_gaps, _cl_base = None, gap_free(cl)" in src
    plain = types.SimpleNamespace(cells=(
        Cell(0, "apron", "pav1", ((0, 0), (1, 0), (1, 1)), (), None, None, "airside", "apron", {}),))
    assert som.gap_free(plain) is None
