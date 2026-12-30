"""WHO WINS WHERE TWO LEVELS MEET (docs/SEATING-CONTRACT.md, "The order";
``[design] level_ranks``): one register, one resolver, one check."""
import ast
import dataclasses as dc
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from auto_patch_v2 import constraints
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import level_rank, standing_levels
from auto_patch_v2.model.constraints import Band, ConstraintSet, Flat, Pin, Source
from auto_patch_v2.model.deck_withheld import FILL_MARK
from auto_patch_v2.solve.design_stage import (
    held_as,
    level_lines,
    levels_off,
    off_survey,
    settle_lines,
    stage_one_entry,
    stage_one_on,
    stage_split,
    stage_two_levels,
)
from auto_patch_v2.solve.rows import _reduce


@pytest.fixture(scope="module")
def law():
    return Law.load()


SEAM = Source("seams", "tile seam DEM pin", ())
HIS = Source("object_floor", "authored_ground.level (x)", ("object_floor:ag1.2",))
OURS = Source("object_floor", "authored_ground.level yields along a way", ("object_floor:ag1.3",))
CREST = Source("structures", "tunnel.crest = dem (the rim)", ("tunnel:-1@0",))
LID = Source("object_floor", "authored_ground.road under a drawn road (x)", ())


def test_every_generator_that_mints_a_pin_is_ranked(law):
    """The order is a decision, never a default: a module that writes a ``Pin``
    has a tier (its generator's, or its head's)."""
    d = law.tables.emit.design
    flat = {h for tier in d.level_ranks for h in tier}
    for p in Path(constraints.__file__).parent.glob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        mints = any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Pin"
                    for n in ast.walk(tree))
        imports = any(isinstance(n, ast.ImportFrom) and (n.module or "").endswith("constraints")
                      and any(a.name == "Pin" for a in n.names) for n in ast.walk(tree))
        if mints and imports:
            mod = __import__(f"auto_patch_v2.constraints.{p.stem}", fromlist=["x"])
            gens = {getattr(mod, k) for k in ("GEN", "PIN_GEN", "_GEN") if hasattr(mod, k)}
            assert gens & flat, p.name


def test_a_head_outranks_its_generator(law):
    assert level_rank(law, Pin(0, 0.0, HIS)) < level_rank(law, Pin(0, 0.0, OURS))
    ramp = Source("road_ramp", "roads.groundside_road ramp ceiling (x)", ())
    assert level_rank(law, Pin(0, 0.0, ramp)) is not None
    assert level_rank(law, Band(0, None, 0.0, ramp)) is None, "a grade's bound, no level"


def test_the_check_names_a_level_a_lower_one_took(law):
    """The author's level at 2 left for a mapped tunnel's rim at 5: a fault
    that names both; the rim that lost to it where he holds: no fault."""
    rows = [Pin(0, 2.0, HIS), Pin(0, 5.0, CREST), Pin(1, 2.0, HIS), Pin(1, 5.0, CREST)]
    off = levels_off(rows, [5.0, 2.0], law)
    assert [(o.v, o.fault, o.tier) for o in off] == [
        (0, True, "author"), (0, False, "rim"), (1, False, "rim")]
    assert "tunnel.crest" in off[0].holds and off[0].off_m == pytest.approx(3.0)


def test_a_give_is_named_and_bounded(law):
    rows = [Pin(0, 1.0, OURS), Pin(1, 1.0, OURS), Pin(2, 1.0, OURS)]
    off = levels_off(rows, [1.4, 3.0, 1.4], law, {0: "a road", 1: "a road"})
    assert {o.v: o.fault for o in off} == {0: False, 1: True, 2: True}


def test_a_ceiling_is_a_level_too(law):
    """Our ground through his drawn road; and the pad's own level under it."""
    rows = [Band(0, None, 4.0, LID), Band(1, None, 4.0, LID), Pin(1, 3.0, OURS)]
    off = levels_off(rows, [4.5, 3.0], law)
    assert [(o.v, o.fault) for o in off] == [(0, True)]


def test_the_lock_against_the_author(law):
    """The locked airside wins; more than its give apart, one was read wrong."""
    rows = [*held_as({0: 10.0, 1: 10.0}), Pin(0, 10.3, HIS), Pin(1, 12.0, HIS)]
    assert [(o.v, o.fault) for o in levels_off(rows, [10.0, 10.0], law)] == [
        (1, True), (0, False)]


def test_a_level_that_yields_by_name_gives_what_the_name_allows(law):
    """At the locked airside a road's grade is the bound (KMRY, 2.3 m), not the
    author tier's 0.5 m; another named reason leaves that bound."""
    lock = "gives way, named: authored_ground.level yields to the locked airside along a way"
    for why, fault in ((lock, False), ("gives way, named: its own rows", True)):
        (off,) = levels_off([Pin(0, 2.0, HIS)], [-0.3], law, {0: why})
        assert off.fault == fault, why


# ── who wins (``law.tables.standing_levels``, ``solve/rows._reduce``) ────

CUT = Source("deck_floor_follow", "deck.cut (RULINGS 2026-11-19s)", ())
TOE = Source("fill_toe_pins", "fill toe", ())


def _pm(n, dem=0.0):
    return NS(vertices=[NS(dem_z=dem)] * n)


def _fixed(law, cs, n, fixed=None, dem=0.0):
    return {v: z for v, (_k, z) in _reduce(_pm(n, dem), cs, law, fixed).fixed.items()}


def test_the_higher_level_stands_whatever_the_rows_order(law):
    pins = (Pin(0, 5.0, CREST), Pin(0, 2.0, HIS), Pin(0, 3.0, OURS))
    for order in (pins, pins[::-1]):
        assert _fixed(law, ConstraintSet(pins=order), 1) == {0: 2.0}
    # ... of two of one rank the nearer the survey, then the lower
    two = (Pin(0, 5.0, HIS), Pin(0, 3.0, HIS))
    for o in (two, two[::-1]):
        assert _fixed(law, ConstraintSet(pins=o), 1, dem=9.0) == {0: 5.0}
    assert standing_levels(law, two)[0][1] == standing_levels(law, two[::-1])[0][1] == 3.0


def test_a_groups_level_is_its_highest_members(law):
    """A flat pad with one corner on the locked airside and one on a level of
    ours stands at the lock's."""
    cs = ConstraintSet(pins=(Pin(1, 3.0, OURS),), flats=(Flat((0, 1, 2), OURS),))
    red = _reduce(_pm(3), cs, law, {0: 4.0})
    assert red.value.tolist() == [4.0] * 3 and not red.n_cols


def test_our_cut_stays_out_of_every_higher_level(law):
    pins = [Pin(v, 90.0, CUT) for v in range(5)]
    pins += [Pin(0, 100.0, HIS), Pin(1, 101.0, SEAM), Pin(2, 102.0, TOE)]
    assert _fixed(law, ConstraintSet(pins=tuple(pins)), 5) == {
        0: 100.0, 1: 101.0, 2: 102.0, 3: 90.0, 4: 90.0}


def test_the_room_under_his_road_bounds_the_cut(law):
    """MEASURED KPHX: our cut 3.2 m through the ramp he draws west of Terminal 4."""
    cs = ConstraintSet(pins=(Pin(0, 90.0, CUT), Pin(1, 90.0, HIS)),
                       bands=(Band(0, None, 87.0, LID), Band(1, None, 87.0, LID)))
    assert _fixed(law, cs, 2) == {0: 87.0, 1: 90.0}


def test_a_cut_carves_a_pad_of_ours_by_its_give_and_never_fills(law):
    """MEASURED KPHX: Terminal 4's lower level in the west bridges' bank, 6.4 m
    up; an upper pad's edge in their floor, 5.6 m down."""
    cut = [Pin(v, 90.0, CUT) for v in range(3)]
    pads = [Pin(0, 84.0, OURS), Pin(1, 95.6, OURS), Pin(2, 90.4, OURS)]
    for pins in (cut + pads, pads + cut):
        assert _fixed(law, ConstraintSet(pins=tuple(pins)), 3) == {0: 84.0, 1: 95.6, 2: 90.0}
    assert not [o for o in levels_off(cut + pads, [84.0, 95.6, 90.0], law) if o.fault]


def test_a_rewrite_moves_the_lock_by_at_most_its_give(law):
    got = stage_two_levels({0: 10.0, 1: 10.0, 2: 10.0},
                           {"stage2_fixed": {0: 13.0, 1: 10.2, 3: 7.0}, "stage2_free": [2]}, law)
    assert got == {0: 10.5, 1: 10.2, 3: 7.0}


# ── what may state a level in the first solve (``stage_one_entry``) ──────

@pytest.fixture(scope="module")
def flat_field():
    from auto_patch_v2.classify import Classification
    from auto_patch_v2.planar.build import build
    from test_v2staged import _airport, _cells
    lw = Law.for_airport("ZZZZ")
    return build(_airport(lw), Classification(tuple(_cells()), (), {}, ()), lw)[0]


def test_a_level_of_another_tier_on_the_airside_stops_stage_one(law, flat_field):
    """Nothing is locked yet: the pavement bent to such a level (KPHX, 6 m)."""
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    air = airside_stage_vertices(flat_field, law)
    v, off = min(air), min(set(range(len(flat_field.vertices))) - air)
    ok = (Pin(off, 90.0, CUT), Pin(v, 100.0, SEAM), Pin(v, 100.0, HIS), Pin(v, 100.0, OURS),
          Pin(v, 100.0, Source("eat_anchor_rect", "RULINGS 2026-10-16d (x)", ())))
    stage_split(flat_field, ConstraintSet(pins=ok), law)
    with pytest.raises(ValueError, match=rf"'cut' on the airside at vertex {v} .*deck.cut"):
        stage_split(flat_field, ConstraintSet(pins=(*ok, Pin(v, 90.0, CUT))), law)


def test_the_first_solves_tiers_are_tiers(law):
    d = law.tables.emit.design
    assert set(d.stage1_fill_tiers) < set(d.stage1_level_tiers) < set(d.level_tiers)


def test_a_level_on_a_bridges_fill_is_left_out_but_its_ends(law):
    ring = NS(ring="r", holes=(), ref="taxiwayA#deck_fill:author7.0.0", role="primary_parallel")
    pm = NS(faces={0: ring}, ring_vertices=lambda _r: [0, 1],
            vertices=[NS(xy=(1.0, 2.0), incident_faces=(0,))] * 3)
    end = Source("deck_anchor", "structures.deck end line anchor", ())
    cs = ConstraintSet(pins=(Pin(0, 6.0, end), Pin(1, 0.0, HIS), Pin(2, 6.0, HIS)))
    kept, got = stage_one_entry(pm, cs, law, {0, 1, 2})
    assert [p.v for p in kept.pins] == [0, 2], "his level beside the fill stays"
    assert got == [("authored_ground.level object_floor:ag1.2", (1.0, 2.0))]
    assert level_lines([], 0, pm, lambda x, y: (x, y), on_fill=got)[-1].startswith(
        "stage 1: 1 level(s)")


def test_his_floor_at_a_bridges_corner_never_reaches_the_first_solve(law, flat_field):
    """MEASURED KPHX: his floor 5.7 m under a taxi bridge met the bridge's corner, and
    the apron beside it was solved 1.26 m down and locked there."""
    fid, face = next((i, f) for i, f in flat_field.faces.items() if f.role == "apron")
    fill = dc.replace(face, ref=f"{face.ref}#{FILL_MARK}:author7.0.0")
    pm = dc.replace(flat_field, faces={**flat_field.faces, fid: fill})
    corner, other = pm.ring_vertices(fill.ring)[:2]
    end = Source("deck_anchor", "structures.deck end line anchor", ())
    s1 = NS(pm=pm, hold=None, strips=None, scope=nullcontext, report={}, to_full=lambda v: v,
            cs=ConstraintSet(pins=(Pin(corner, 94.3, HIS), Pin(other, 100.0, end))))
    seen = []

    def solve1(_pm, cs):
        seen.append([p.v for p in cs.pins])
        return NS(z={}), NS(), frozenset(), {}, {}, {}
    stage_one_on(s1, law, solve1, frozenset())
    assert seen == [[other]] and [p.v for p in s1.cs.pins] == [other], "nor does it lock"
    assert [who for who, _xy in s1.on_fill] == ["authored_ground.level object_floor:ag1.2"]


@pytest.mark.parametrize("how", ["fill", "wall", ""])
def test_the_survey_of_a_trench_is_no_ground_of_the_pavement_over_it(
        law, flat_field, monkeypatch, how):
    """KPHX 33.435851,-111.992611: a bridge's fill drawn 1.6 m under its ends;
    33.434760,-112.003169: an apron's end at a wall 0.7 m down."""
    from auto_patch_v2.solve import design_assemble as da
    from auto_patch_v2.solve.design import airside_stage_roles
    from auto_patch_v2.solve.design_report import DesignReport
    fid, face = next((i, f) for i, f in flat_field.faces.items() if f.role == "apron")
    ring = set(flat_field.ring_vertices(face.ring))
    if how == "fill":
        face = dc.replace(face, ref=f"{face.ref}#{FILL_MARK}:author7.0.0")
    elif how:
        monkeypatch.setattr(da, "_at_walls", lambda _pm: ring)
    pm = dc.replace(flat_field, apron_trend_z={}, faces={**flat_field.faces, fid: face})
    drop, fixed = stage_split(pm, ConstraintSet(), law)
    got = da.assemble(pm, ConstraintSet(), law, DesignReport(method="qp"), drop=drop,
                      fixed=fixed, stage_roles=airside_stage_roles(law))
    on = {int(got.red.col[v]) for v in ring}
    says = {rows.owner[r][0] for rows in (got.rows, got.body)
            for r, c in zip(rows.r, rows.c, strict=True) if c in on}
    assert bool(says & {"detached", "body_datum"}) == (not how)


def test_a_solve_that_did_not_settle_says_so():
    """KPHX 2026-12-29: six solves at the round limit, pavement 140 m down, no word of it."""
    at = {0: (0.0, 0.0), 1: (10.0, 0.0), 2: (500.0, 0.0), 3: (12.0, 0.0), 4: (600.0, 0.0)}
    faces = {0: NS(role="retaining_wall", ref="wall_body", ring=[0], holes=()),
             1: NS(role="stub", ref="pav1", ring=[1, 2, 3, 4], holes=())}
    pm = NS(vertices={v: NS(xy=p, dem_z=100.0, incident_faces=(int(v > 0),))
                      for v, p in at.items()}, faces=faces, ring_vertices=lambda r: r)
    pins = [Pin(4, 90.0, HIS)]
    off = off_survey(pm, [93.0, 94.0, 94.0, 60.0, 90.0], pins)
    assert off == [(-40.0, 3), (-6.0, 2)], "near a wall by a wall's height, or stated: explained"
    said = settle_lines([{"round_cap": 2, "optimal": 1}, {}], off, pm, lambda x, y: (y, x))
    assert said[0].startswith("WARNING SETTLED: 2 solve(s) at the round limit, 2 point(s)")
    assert settle_lines([{"optimal": 3}], [], pm, None)[0].startswith("SETTLED: 0 solve(s)")
