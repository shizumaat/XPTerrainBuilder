"""THE STEP BETWEEN THE NODES OF A GROUP (``airport/group_blocks``; owner
RULINGS 2026-12-17a as AMENDED, owner 2026-12-17T22:02Z): the files offer
the levels, the ground picks between them only where it was sampled (a
credible lidar DEM), with a margin; else the files choose."""
from __future__ import annotations

import dataclasses as _dc

import pytest

from auto_patch_v2.airport import group_blocks as gb

R = gb._Rules(min_m2=50.0, storey=3.0, touch_m=0.5, band=0.6, margin=1.0)
LAND, AIR, AIR2 = ("unit", 0), ("unit", 1), ("unit", 2)


def _land(own=()):
    """A central building: road slab at 0.25, its upper floor 6.75 under a
    roof at 12 (the KPHX T4 shape)."""
    return gb.Node(LAND, 5000.0, {0.25: 4000.0, 6.75: 3000.0, 12.0: 3000.0},
                   grounded=0.9, edge=0.0, own_z=tuple(own))


def _air(key, apron=()):
    """A concourse on the apron: ground line 0, a floor at 4.25."""
    return gb.Node(key, 3000.0, {0.0: 2000.0, 4.25: 2000.0}, grounded=0.5, edge=0.9,
                   apron_z=tuple(apron))


def _choose(nodes, touches):
    return gb.choose({n.key: n for n in nodes}, touches, {}, R)


def test_the_files_stand_the_apron_on_the_landside_upper_floor():
    """No ground sampled (no credible lidar): the contact rule, +6.75."""
    c = _choose([_land(), _air(AIR)], {(LAND, AIR)})
    assert c.root == LAND and c.offset[AIR] == 6.75 and c.rule[AIR] == "contact"
    assert c.picks == {}


def test_the_ground_picks_between_the_files_levels_on_credible_lidar():
    """KLAX-shaped: apron and road on one ground; the files offer {0, 6.75},
    the ground picks 0 (margin 6.75)."""
    c = _choose([_land([100.0] * 9), _air(AIR, [100.2] * 9)], {(LAND, AIR)})
    assert c.offset[AIR] == 0.0 and c.rule[AIR] == "contact/ground"
    assert c.picks[AIR][:2] == (6.75, 0.0) and c.picks[AIR][3] >= R.margin


def test_inside_the_margin_the_files_choice_stands():
    c = _choose([_land([100.0] * 9), _air(AIR, [103.2] * 9)], {(LAND, AIR)})
    assert c.offset[AIR] == 6.75 and c.rule[AIR] == "contact/margin"
    assert c.picks[AIR][3] < R.margin


def test_the_ground_never_invents_a_level():
    """Want +3.0 lies between the files' 0 and 6.75: never a 3.0 step."""
    for z in (99.0, 101.5, 103.0, 104.0, 108.0):
        c = _choose([_land([100.0] * 5), _air(AIR, [z] * 5)], {(LAND, AIR)})
        assert c.offset[AIR] in (0.0, 6.75)


def test_one_apron_one_level():
    """The KPHX south row: alone its ground would pick 0 (want +2.8, margin
    1.1); with the north row (want +4.3) the apron is ONE pick, inside the
    margin, and both rows stand on the files' +6.75."""
    alone = _choose([_land([341.15] * 9), _air(AIR2, [343.97] * 9)], {(LAND, AIR2)})
    # review group-integrity §4.2 (3): 0 is nearer than 6.75 by 1.1 but
    # itself 2.8 m off the ground: no near candidate, the files' step holds
    assert alone.offset[AIR2] == 6.75 and alone.rule[AIR2] == "contact/far"
    c = _choose([_land([341.15] * 9), _air(AIR, [345.40] * 9), _air(AIR2, [343.97] * 9)],
                {(LAND, AIR), (LAND, AIR2)})
    assert c.offset[AIR] == c.offset[AIR2] == 6.75
    assert c.picks[AIR] == c.picks[AIR2]


def test_a_split_frames_floor_is_a_candidate_the_ground_may_pick():
    """KATL #2436-shaped: a split frame (road at its ground, apron at D 15)
    and a landside wall touching it; the files say the same road (0); on
    credible lidar the wall's ground 15 m up picks D."""
    split = gb.Node(LAND, 8000.0, {0.0: 4000.0, 15.0: 4000.0, 20.0: 4000.0}, grounded=0.5,
                    split=15.0, own_z=(290.0,) * 9)
    wall = gb.Node(AIR, 3000.0, {0.25: 2000.0}, grounded=1.0, edge=0.2, own_z=(305.2,) * 9)
    assert _choose([split, gb.Node(AIR, 3000.0, {0.25: 2000.0}, grounded=1.0, edge=0.2)],
                   {(LAND, AIR)}).offset[AIR] == 0.0
    c = _choose([split, wall], {(LAND, AIR)})
    assert c.offset[AIR] == 15.0 and c.rule[AIR] == "road/ground" and c.root == LAND


def test_the_steps_are_dem_free_without_samples():
    """The same nodes with and without their ground samples give the files'
    steps whenever the ground is inside the margin or unread."""
    a = _choose([_land(), _air(AIR), _air(AIR2)], {(LAND, AIR), (AIR, AIR2)})
    b = _choose([_land([10.0] * 3), _air(AIR, [13.0] * 3), _air(AIR2, [13.0] * 3)],
                {(LAND, AIR), (AIR, AIR2)})
    assert a.offset == b.offset


def test_the_root_is_never_a_flagged_node():
    nodes = {n.key: n for n in (_land(), _air(AIR))}
    c = gb.choose(nodes, {(LAND, AIR)}, {}, R, never_root=frozenset({LAND}))
    assert c.root == AIR and c.offset[LAND] == -6.75
    # nor as the node of a component of its own, whatever its area
    c = gb.choose(nodes, set(), {}, R, never_root=frozenset({LAND}))
    assert c.root == AIR


def test_an_undecided_node_keeps_the_packs_own_relation():
    """Rule 5 (owner 2026-12-18 call 1): nothing joins the walkway (on
    piers, touching nothing) to the root, so it keeps its own declared
    ground against the root's (here 7.8 m higher), listed -- never step 0
    on the root's ground."""
    land = _dc.replace(_land(), land=339.8)
    corr = gb.Node(AIR, 900.0, {6.0: 800.0}, grounded=0.0, edge=0.0, land=347.6)
    c = _choose([land, corr], set())
    assert c.offset[AIR] == pytest.approx(7.8) and c.rule[AIR] == "authored"
    assert c.listed() == [AIR] and c.excess[AIR] == pytest.approx(0.0)
    # a ground unread: 0, still listed
    c = _choose([_land(), gb.Node(AIR, 900.0, {6.0: 800.0}, grounded=0.0)], set())
    assert c.offset[AIR] == 0.0 and c.rule[AIR] == "none" and c.listed() == [AIR]


def test_a_decided_file_level_holds_within_a_storey_of_the_pack():
    """Owner 2026-12-18 call 2 ("hold and cut"): the contact's +6.75 holds
    where it stands within a storey of the pack's own relation (KPHX T4:
    the concourse's ground 4.5 m over the central building's); the excess
    is published."""
    c = _choose([_dc.replace(_land(), land=339.8), _dc.replace(_air(AIR), land=344.3)],
                {(LAND, AIR)})
    assert c.offset[AIR] == 6.75 and c.rule[AIR] == "contact"
    assert c.excess[AIR] == pytest.approx(2.25)


def test_an_unwitnessed_step_over_a_storey_takes_the_packs_relation():
    """THE STOREY BOUND (RULINGS 2026-12-07a (2), owner call 6): the files'
    +6.75 would stand the node 6.35 m off the pack's relation with no
    second witness; it takes that relation, listed."""
    c = _choose([_dc.replace(_land(), land=339.8), _dc.replace(_air(AIR), land=340.2)],
                {(LAND, AIR)})
    assert c.offset[AIR] == pytest.approx(0.4) and c.rule[AIR] == "authored/bound"
    assert c.listed() == [AIR] and c.excess[AIR] == pytest.approx(0.0)
