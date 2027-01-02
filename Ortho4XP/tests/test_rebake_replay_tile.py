"""``tools/v2_rebake_replay.py plan`` refuses a tile its plan has no rows of:
it placed nothing there and printed a plan of 0 splits as if clean (CYYZ with
the default ``--tile``)."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_ROOT / "src"), str(_ROOT / "tools")]

import v2_rebake_replay as R  # noqa: E402
from auto_patch_v2.model.rebake import Member, RebakePlan, Unit  # noqa: E402


def test_a_tile_the_plan_has_no_rows_of_is_refused():
    m = Member("dsf:obj3", "a.obj", "a.obj", "a.obj", 0.0, ())
    unit = Unit("unit:0", (43.7, -79.6), 0.0, (m,))
    plan = RebakePlan("XXXX", "p", "", skipped=(), counts={}, units=(unit,), origin_tile=(43, -80))
    assert R._no_rows_of(plan, (40, -4)) and not R._no_rows_of(plan, (43, -80))
    # a plan with no rows at all places nothing anywhere: nothing to refuse
    empty = RebakePlan("XXXX", "p", "", skipped=(), counts={}, units=(), origin_tile=(43, -80))
    assert not R._no_rows_of(empty, (40, -4))
