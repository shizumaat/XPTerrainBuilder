"""#2065 A3 (spec ``docs/specs/2065-bridge-class-A3.md`` C3): the grade-up to
every bridge end — the land-end states (``airport/bridge_end_state``), the
floorless free / kept stack's ground (``geom/deck_ground``), its rows
(``constraints/deck_stack``), the way rewrite (``airport/deck_stack``) and the
crossing seeds (``airport/deck_ends``).  Synthetic, headless."""
from __future__ import annotations

import types

from auto_patch_v2.law import Law

LAW = Law.for_airport("")
BR = LAW.tables.structures.bridge
STEP = float(BR.abutment_sample_step_m)


# ── the floorless stack ─────────────────────────────────────────────────


# ── the object stage (rules 9, 10) ──────────────────────────────────────

def _datum(graded=()):
    from auto_patch_v2.airport.anchor_rule import Datum
    ends = (((36.0, -86.0004), (36.00008, -86.0004)), ((36.0, -85.9996), (36.00008, -85.9996)))
    return Datum(0.0, (), "deck top", ends=ends, step_m=STEP, graded=tuple(graded))


def _surface(at_a, at_b, at_origin):
    def f(lat, lon):
        if lon < -86.0002:
            return at_a
        if lon > -85.9998:
            return at_b
        return at_origin
    return f


def test_a_kept_22m_bridge_keeps_its_seat_when_its_far_end_is_raised():
    from auto_patch_v2.airport.bridge_approach import approach_seat
    origin = (36.00004, -86.0)
    # today's seat: flush at end a (10.0, the higher; the road under is 4.0)
    base = approach_seat(_datum(), _surface(10.0, 8.0, 4.0), origin=origin, authored_agl_m=0.0)
    assert abs(base.zero - 10.0) < 1e-9
    # the terrain graded up end b to 10.5: without the flag the seat flips
    raised = _surface(10.0, 10.5, 4.0)
    assert abs(approach_seat(_datum(), raised, origin=origin, authored_agl_m=0.0).zero
               - 10.5) < 1e-9
    kept = approach_seat(_datum((False, True)), raised, origin=origin, authored_agl_m=0.0)
    assert abs(kept.zero - 10.0) < 1e-9


def test_a_kept_22p_bridge_with_both_ends_graded_keeps_its_clearance():
    from auto_patch_v2.airport.bridge_approach import approach_seat
    origin = (36.00004, -86.0)
    # 22p: no embankment at either end (6.0 / 6.1 over the road at 6.0, clearance 5 m)
    base = approach_seat(_datum(), _surface(6.0, 6.1, 6.0), origin=origin, authored_agl_m=5.0)
    assert "authored clearance" in base.reason and abs(base.zero - 11.0) < 1e-9
    # both ends graded up to the deck (11.0): the clearance stands
    graded = approach_seat(_datum((True, True)), _surface(11.0, 11.0, 6.0), origin=origin,
                           authored_agl_m=5.0)
    assert "authored clearance" in graded.reason and abs(graded.zero - 11.0) < 1e-9


def test_rule_10_an_unread_land_end_is_counted_never_dropped():
    from auto_patch_v2.airport.free_bridge_seat import _bridge_zero
    end = types.SimpleNamespace(ground=5.0, top=1.0, why="read")
    one = types.SimpleNamespace(ends=(end,), clearance=None, unread=(1,))
    zero, _why, unread = _bridge_zero([one], [[False, False]])
    assert abs(zero - 4.0) < 1e-9 and unread == 1
    # a joint read nowhere is no land end
    assert _bridge_zero([one], [[False, True]])[2] == 0
    # a deck read nowhere counts both its land ends
    assert _bridge_zero([one, None], [[False, False], [False, True]])[2] == 2
