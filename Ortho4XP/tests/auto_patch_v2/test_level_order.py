"""WHO WINS WHERE TWO LEVELS MEET (docs/SEATING-CONTRACT.md, "The order";
``[design] level_ranks``): one register, one resolver, one check."""
import ast
import inspect
from pathlib import Path

import pytest

from auto_patch_v2 import constraints
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import level_rank
from auto_patch_v2.model.constraints import Band, ConstraintSet, Flat, Pin, Source
from auto_patch_v2.solve.design_stage import held_as, level_lines, level_rows, levels_off


@pytest.fixture(scope="module")
def law():
    return Law.load()


SEAM = Source("seams", "tile seam DEM pin", ())
HIS = Source("object_floor", "authored_ground.level (x)", ("object_floor:ag1.2",))
OURS = Source("object_floor", "authored_ground.level yields along a way", ("object_floor:ag1.3",))
CREST = Source("structures", "tunnel.crest = dem: the rim (x)", ("tunnel:-1@0",))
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
        (0, True, "author"), (0, False, "mapped"), (1, False, "mapped")]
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
