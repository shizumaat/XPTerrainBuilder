"""WHO WINS WHERE TWO LEVELS MEET (docs/SEATING-CONTRACT.md, "The order";
``[design] level_ranks``): one register, one resolver, one check."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from auto_patch_v2 import constraints
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import level_rank, standing_levels
from auto_patch_v2.model.constraints import Band, ConstraintSet, Flat, Pin, Source
from auto_patch_v2.solve.design_stage import held_as, levels_off, stage_two_levels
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
    assert level_rank(law, HIS.generator, "authored_ground.level") \
        < level_rank(law, OURS.generator, "authored_ground.level yields along a way")
    assert level_rank(law, "roads", "roads.no step along a way") is None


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
    pins += [Pin(0, 100.0, HIS), Pin(1, 101.0, SEAM), Pin(2, 102.0, TOE), Pin(3, 103.0, OURS)]
    assert _fixed(law, ConstraintSet(pins=tuple(pins)), 5) == {
        0: 100.0, 1: 101.0, 2: 102.0, 3: 90.0, 4: 90.0}


def test_a_rewrite_moves_the_lock_by_at_most_its_give(law):
    got = stage_two_levels({0: 10.0, 1: 10.0, 2: 10.0},
                           {"stage2_fixed": {0: 13.0, 1: 10.2, 3: 7.0}, "stage2_free": [2]}, law)
    assert got == {0: 10.5, 1: 10.2, 3: 7.0}


def test_a_follower_inside_a_cut_takes_the_cuts_level(law):
    """The last stage derives its rows anew: the bore's old floor and not the
    cut that took it over."""
    from auto_patch_v2.pipeline.car_lot_stage import carry_cut
    base = {"pm": NS(vertices={7: NS(xy=(1.0, 2.0))}),
            "levels": [Pin(7, 90.0, CUT), Pin(7, 96.0, HIS)]}
    late = NS(vertices={0: NS(xy=(1.0, 2.0), dem_z=100.0)})
    floor = Pin(0, 95.0, Source("structures", "tunnel.mouth_depth_m", ()))
    cs = ConstraintSet(pins=(floor, *carry_cut(base, late)))
    assert _reduce(late, cs, law).fixed[0][1] == 90.0
