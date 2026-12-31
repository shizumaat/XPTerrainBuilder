"""The cut is the deck's (owner 2026-11-19T23:07Z / 23:09Z; RULINGS
2026-11-19s (2)-(4)): every generated deck owns its cut -- the floor at
``min(lidar road floor, underside - clearance)``, ramps back along the
road (or the cut's own axis) at the grade cap with vertical curves until
they meet the terrain, the abutments' embankments at 1V:1.5H -- and stage
2 levels it without touching an airside vertex.  Headless, synthetic."""
from __future__ import annotations

import types

import numpy as np
import pytest
from auto_patch_v2.geom.authored_ground import Ground, Shape
from auto_patch_v2.geom.carve_profile import (
    PathFrame,
    carried_road,
    dug,
    floor_profile,
    lateral,
    ramp_lengths,
)
from shapely.geometry import LineString

CAP, RATE = 0.10, 0.01 / 3.0


def test_floor_is_level_under_the_deck_and_ramps_out_at_the_cap():
    s = np.arange(-200.0, 201.0, 2.0)
    terrain = np.full(len(s), 173.0)
    z = floor_profile(s, terrain, [(-20.0, 20.0, 165.3)], CAP, RATE)
    under = z[(s >= -20.0) & (s <= 20.0)]
    assert np.allclose(under, 165.3, atol=1e-6)            # the rule's floor, level
    g = np.diff(z) / np.diff(s)
    assert np.abs(g).max() <= CAP + 1e-6                   # the grade cap
    assert np.abs(np.diff(g)).max() / 2.0 <= RATE + 1e-6   # the vertical curves
    before, after = ramp_lengths(s, z, terrain, [(-20.0, 20.0, 165.3)])
    # 7.7 m at 10 % is 77 m, plus half of each of the two curves (30 m)
    assert 77.0 <= before <= 120.0 and before == after
    assert z.max() <= 173.0 + 0.3                          # never fills over the ground


def test_two_decks_over_one_road_share_one_cut_straight_through_the_gap():
    s = np.arange(-200.0, 201.0, 2.0)
    terrain = np.full(len(s), 173.0)
    st = [(-50.0, -20.0, 165.3), (0.0, 30.0, 165.6)]
    z = floor_profile(s, terrain, st, CAP, RATE)
    gap = z[(s > -20.0) & (s < 0.0)]
    assert gap.max() <= 165.6 + 0.05                       # no crest between the decks


def test_the_ramp_follows_the_lidar_road_where_it_is_lower():
    s = np.arange(-150.0, 151.0, 2.0)
    terrain = np.maximum(173.0 - 0.05 * np.abs(s), 160.0)  # the road falls away
    z = floor_profile(s, terrain, [(-20.0, 20.0, 165.0)], CAP, RATE)
    far = np.abs(s) > 120.0
    assert np.all(z[far] <= terrain[far] + 0.3)


def test_lateral_bank_and_projection():
    f = PathFrame([(0.0, 0.0), (100.0, 0.0)])
    s, n = f.project([50.0, 10.0], [4.0, -9.0])
    assert s.tolist() == pytest.approx([50.0, 10.0])
    assert n.tolist() == pytest.approx([4.0, 9.0])
    _s, ns = f.project_signed([50.0, 10.0], [4.0, -9.0])
    assert ns.tolist() == pytest.approx([4.0, -9.0])         # left of the path positive
    z = lateral([165.0, 165.0], n, -5.0, 5.0, 1.0 / 1.5)
    assert z[0] == pytest.approx(165.0)                    # on the floor
    assert z[1] == pytest.approx(165.0 + 4.0 / 1.5)        # on the bank


def _deck():
    from auto_patch_v2.model.deck_carve import CarvePath, DeckCarve
    from auto_patch_v2.model.structures import GENERATED_WITNESS, DeckBridge
    # the taxiway runs along y over a road along x; the ring is 40 m along
    # the taxiway (y -20..20) and 25 m across it (x -12.5..12.5)
    ring = ((-12.5, -20.0), (12.5, -20.0), (12.5, 20.0), (-12.5, 20.0))
    sa = ((-12.5, -17.6), (12.5, -17.6))
    sb = ((-12.5, 17.6), (12.5, 17.6))
    terrain = tuple((float(s), 173.0) for s in np.arange(0.0, 401.0, 2.0))
    p = CarvePath("-1", "road", 5.0, 5.0, CAP, RATE,
                  ((-200.0, 0.0), (200.0, 0.0)), ((185.0, 215.0, "o4gen_t"),), terrain)
    dc = DeckCarve(("OSM road -1 highway=primary",), "along OSM road -1 (primary)", (p,))
    return DeckBridge("o4gen_t", "x.obj", (), ring, sa, sb, 0.0, 0.0, -6.0, 173.0,
                      walls=(), floor_min_m=6.0, witness=GENERATED_WITNESS, family="taxi",
                      covered=(("-1", (("highway", "primary"),), ((-100.0, 0.0), (100.0, 0.0))),),
                      carve=dc)


def _Top():
    """A flat top at 173.0 over the ring: end A at y = -20, end B at y = 20."""
    from auto_patch_v2.geom.coons_patch import CoonsPatch
    flat = ((0.0, 173.0), (1.0, 173.0))
    return CoonsPatch((-12.5, -20.0), (0.0, 40.0), (25.0, 0.0), flat, flat, flat, flat)


def _pm():
    xs = np.arange(-120.0, 121.0, 4.0)
    ys = np.arange(-40.0, 41.0, 4.0)
    verts, faces, air = {}, {0: types.SimpleNamespace(ref="deck_carve:o4gen_t:floor",
                                                     role="graded_strip")}, set()
    k = 0
    for x in xs:
        for y in ys:
            verts[k] = types.SimpleNamespace(xy=(float(x), float(y)), dem_z=173.0,
                                             incident_faces=(0,))
            if abs(y) >= 20.0 and abs(x) <= 12.5:
                air.add(k)          # the taxiway beyond the deck's ends
            k += 1
    return types.SimpleNamespace(vertices=verts, faces=faces), air


def test_a_wide_floor_ends_where_its_way_does():
    """KPHX: a floor 131 m wide lay as far round the end of its way, 4 m into the
    ground beside the roads there: past the end the cut is its bank."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    pm, air = _pm()
    d = _deck()
    (p,) = d.carve.paths
    p = dataclasses.replace(p, coords=((-60.0, 0.0), (60.0, 0.0)), need=(-19.0, 19.0),
                            stretches=((45.0, 75.0, "o4gen_t"),),
                            terrain=tuple((float(s), 168.0) for s in np.arange(0.0, 121.0, 2.0)))
    d = dataclasses.replace(d, carve=dataclasses.replace(d.carve, paths=(p,)))
    got = carve_levels(pm, [d], {"o4gen_t": _Top()}, air, {v: 173.0 for v in air}, {},
                       Law.load())[0]
    z = {vx.xy: got[v] for v, vx in pm.vertices.items() if v in got}
    assert z[(56.0, 0.0)] == z[(56.0, 16.0)] < 168.5           # the floor, to its way's end
    assert z[(64.0, 0.0)] == pytest.approx(z[(56.0, 0.0)] + 4.0 / 1.5, abs=0.4)
    assert z[(72.0, 0.0)] == 173.0                             # and the ground is the ground


def test_carve_levels_the_cut_and_never_an_airside_vertex():
    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    law = Law.load()
    pm, air = _pm()
    values = {v: 173.0 for v in air}
    got, rep = carve_levels(pm, [_deck()], {"o4gen_t": _Top()}, air, values, {}, law)
    assert got and not (set(got) & air)                    # 19s (1)
    path = rep["o4gen_t"]["paths"][0]
    st = path["stretches"][0]
    # the floor is the underside (173 - 1.0 slab) less the 5 m clearance
    assert st["floor"] == pytest.approx(173.0 - 1.0 - 5.0)
    assert st["clearance"] >= 5.0 - 1e-6
    assert path["max_grade"] <= CAP + 1e-6
    assert all(r is not None for r in path["ramp_m"])
    centre = [v for v, vx in pm.vertices.items() if vx.xy == (0.0, 0.0)][0]
    assert got[centre] == pytest.approx(167.0, abs=0.01)   # the floor under the deck
    # the abutment's embankment: 4 m inside the ring from the end line at
    # y = 20 the cut stands no deeper than the bank from the pavement allows
    bank = [v for v, vx in pm.vertices.items() if vx.xy == (0.0, 16.0)][0]
    assert got[bank] == pytest.approx(173.0 - 4.0 / 1.5, abs=0.01)   # on the embankment
    assert rep["o4gen_t"]["evidence"] == ["OSM road -1 highway=primary"]


@pytest.mark.parametrize("foot_y, floor", [(-8.5, 164.5), (-7.5, 165.5), (-5.0, 168.0)])
def test_a_deck_on_supports_is_cut_to_their_foot(foot_y, floor):
    """Owner 2026-12-23T13:54Z: "if the bridge has a support structure we cut
    based on that" -- off its two ends as stage 1 solved them, whatever the
    survey or a clearance asks, and as wide as its supports stand; between a
    footing's foot (8.5 m down) and the highest one the surveyed road decides,
    and here it is the deck's own level."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.structures import AUTHOR_WITNESS
    law = Law.load()
    pm, air = _pm()
    d = dataclasses.replace(_deck(), object_id="author1.0.0", witness=AUTHOR_WITNESS,
                            bottom_y=-8.5, foot_y=foot_y, floor_min_m=0.0,
                            feet=((0.0, 19.0), (0.0, -19.0)))
    assert d.stated
    (p,) = d.carve.paths
    d = dataclasses.replace(d, carve=dataclasses.replace(d.carve, paths=(dataclasses.replace(
        p, stretches=((185.0, 215.0, d.object_id),), need=(-19.0, 19.0), span=(-20.0, 20.0)),)))
    got, rep = carve_levels(pm, [d], {d.object_id: _Top()}, air, {v: 173.0 for v in air}, {}, law)
    assert rep[d.object_id]["floor"] == pytest.approx(floor)
    by = {pm.vertices[v].xy: z for v, z in got.items()}
    assert by[(0.0, 0.0)] == by[(0.0, 16.0)] == pytest.approx(floor, abs=0.01)


@pytest.mark.parametrize("shipped", [False, True])
def test_the_ground_under_a_bridge_on_supports_stands_at_their_feet(shipped):
    """KPHX, two taxiway bridges on piers that end at 339.38 over ground surveyed at
    337.5: the whole underside stands at the feet, the ground between the two as
    well, and beside them it goes down at a road's grade."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import _Below, carve_levels
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.structures import AUTHOR_WITNESS
    pm, air = _pm()
    if shipped:
        pm.authored_ground = Ground("", "", "", (Shape("floor", 0, 0, (
            (-9.0, -19.0), (9.0, -19.0), (9.0, 19.0), (-9.0, 19.0)), (165.5,) * 4),), {})
        pm.faces[1] = types.SimpleNamespace(ref="small_roads:-1", role="service_road")
        for vx in pm.vertices.values():                 # a road along the edge of the cut
            if vx.xy[1] == 0.0 and 12.5 < vx.xy[0] < 23.5:
                vx.incident_faces = (0, 1)
    d = dataclasses.replace(_deck(), object_id="author1.0.0", witness=AUTHOR_WITNESS,
                            bottom_y=-7.5, foot_y=-7.5, floor_min_m=0.0,
                            feet=((0.0, 19.0), (0.0, -19.0)))
    x = 36.0                                            # the second bridge, 11 m on
    ring = tuple((a + x, b) for a, b in d.ring)
    two = dataclasses.replace(d, object_id="author1.1.0", ring=ring)
    (p,) = d.carve.paths
    p = dataclasses.replace(p, terrain=tuple((s, 163.7) for s, _z in p.terrain), need=(-19.0, 19.0),
                            span=(-20.0, 20.0), stretches=(
        (187.5, 212.5, d.object_id), (187.5 + x, 212.5 + x, two.object_id)))
    d, two = (dataclasses.replace(q, carve=dataclasses.replace(d.carve, paths=(p,)))
              for q in (d, two))
    top = _Top()
    tops = {d.object_id: top, two.object_id: dataclasses.replace(top, o=(x - 12.5, -20.0))}
    got = carve_levels(pm, [d, two], tops, air,
                       {v: 173.0 for v in air}, {}, Law.load(),
                       dem=types.SimpleNamespace(z=lambda _x, _y: 163.7))[0]
    road = {vx.xy[0]: got[v] for v, vx in pm.vertices.items() if v in got and vx.xy[1] == 0.0}
    assert {16.0, 20.0} <= set(road)
    for at, z in road.items():
        if -12.5 <= at <= 48.5:
            assert z == pytest.approx(165.5, abs=0.15), at     # both undersides and between them
        elif -26.0 < at < 62.0:
            off = max(-12.5 - at, at - 48.5)
            assert z == pytest.approx(165.5 - 0.1 * off, abs=0.15), at
    assert road[-60.0] == road[96.0] == pytest.approx(163.7, abs=0.05)      # the survey
    # piers 2 m under the walls' foot are footings where the survey has the road at the walls'
    p = dataclasses.replace(p, terrain=tuple((s, 166.0) for s, _z in p.terrain))
    deep = [dataclasses.replace(q, bottom_y=-9.5, carve=dataclasses.replace(q.carve, paths=(p,)))
            for q in (d, two)]
    below = _Below(pm, deep, tops, Law.load())
    if not shipped:
        assert below([(0.0, 0.0), (36.0, 0.0)]) == pytest.approx([165.5, 165.5])


@pytest.mark.parametrize("slab", [False, True])
def test_under_a_bridge_the_ground_is_what_its_author_draws_there(slab):
    """KDFW, taxiway bridges with walls that end 2-6 m under the ground he draws below
    them: the road stands on his ground, not on their footings, and past its edge it
    comes down to the survey at a road's grade.  A floor of his in the bridge itself
    (0.3 m under its top) is no ground of the road."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels, in_slab
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.structures import AUTHOR_WITNESS
    law, (pm, air) = Law.load(), _pm()

    def floor(n, x0, x1, z):
        return Shape("floor", 0, n, ((x0, -19.0), (x1, -19.0), (x1, 19.0), (x0, 19.0)), (z,) * 4)
    shapes = (floor(0, -12.5, 2.0, 167.0), floor(1, 2.0, 24.0, 172.7) if slab
              else floor(1, 2.0, 12.5, 167.0))
    pm.authored_ground = Ground("", "", "", shapes, {})
    d = dataclasses.replace(_deck(), object_id="author1.0.0", witness=AUTHOR_WITNESS,
                            bottom_y=-9.0, foot_y=-9.0, floor_min_m=0.0,
                            feet=((0.0, 19.0), (0.0, -19.0)))
    (p,) = d.carve.paths
    p = dataclasses.replace(p, terrain=tuple((s, 163.7) for s, _z in p.terrain),
                            need=(-19.0, 19.0), span=(-20.0, 20.0),
                            stretches=((187.5, 212.5, d.object_id),))
    d = dataclasses.replace(d, carve=dataclasses.replace(d.carve, paths=(p,)))
    tops = {d.object_id: _Top()}
    got = carve_levels(pm, [d], tops, air, {v: 173.0 for v in air}, {}, law,
                       dem=types.SimpleNamespace(z=lambda _x, _y: 163.7))[0]
    road = {vx.xy[0]: got[v] for v, vx in pm.vertices.items() if v in got and vx.xy[1] == 0.0}
    cap = law.tables.structures.tunnel.ramp_max_grade
    his = 2.0 if slab else 12.5
    for at, z in road.items():
        off = max(-12.5 - at, at - his, 0.0)
        assert z == pytest.approx(max(163.7, 167.0 - cap * off), abs=0.05), at
    up = in_slab(pm, [d], tops, law)([(10.0, 0.0), (20.0, 0.0), (0.0, 0.0)], [172.7, 172.7, 167.0])
    assert up.tolist() == [True, slab, False]


def test_the_cut_never_raises_the_ground_a_pack_ships():
    """A vertex the author states a level for is never the cut's, on the bridge's
    own floor included (owner: his levels are the map of the ground under it;
    KPHX, his ramp 2.5 m down on the floor of the bridge beside it)."""
    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    law = Law.load()
    pm, air = _pm()
    low = {v for v, vx in pm.vertices.items() if abs(vx.xy[0]) >= 40.0}
    run = lambda stands: carve_levels(pm, [_deck()], {"o4gen_t": _Top()}, air,  # noqa: E731
                                      {v: 173.0 for v in air}, {}, law, (), stands)[0]
    under = {v for v, vx in pm.vertices.items() if vx.xy == (0.0, 0.0)}
    got, free = run(low | under), run(frozenset())
    assert (low | under) & set(free) and not (low | under) & set(got)


def test_an_embankment_ends_at_the_lower_ground_before_it():
    """KPHX 33.434720,-112.004270: the bank from a taxiway ran on over the low ground at the
    foot of its wall and stood as a mound 3 m high on the far side."""
    from auto_patch_v2.constraints.deck_carve import _over_lower_ground
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    low = Shape("floor", 1, 1, ((4.0, -9.0), (6.0, -9.0), (6.0, 9.0), (4.0, 9.0)), (100.0,) * 4)
    pm = types.SimpleNamespace(authored_ground=Ground("", "", "", (low,), {}),
                               authored_shift={1: 1.0})
    crosses = _over_lower_ground(pm, Law.load())
    assert crosses((0.0, 0.0), (9.0, 0.0), 104.0)
    assert not crosses((0.0, 0.0), (9.0, 0.0), 101.0)       # as low as that ground
    assert not crosses((0.0, 0.0), (3.0, 0.0), 104.0)       # before it
    pm.authored_ground = None
    assert not _over_lower_ground(pm, Law.load())((0.0, 0.0), (9.0, 0.0), 104.0)


def test_the_cuts_own_ground_past_its_ramp_is_the_surveys():
    """Beside a pack's ground a ramp that has met its way's ground is over: the
    cut's own cells there keep the survey's level, a road there its own rows
    (KDFW: banks with no level at all, 22 m under the ground)."""
    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    pm, air = _pm()
    pm.faces[1] = types.SimpleNamespace(ref="small_roads:-1", role="service_road")
    far = {vx.xy: v for v, vx in pm.vertices.items() if vx.xy[0] == 120.0}
    pm.vertices[far[(120.0, 40.0)]].incident_faces = (0, 1)
    his = next(v for v, vx in pm.vertices.items() if vx.xy == (0.0, 0.0))
    pm.authored_ground = Ground("", "", "", (), {})
    got = carve_levels(pm, [_deck()], {"o4gen_t": _Top()}, air, {v: 173.0 for v in air}, {},
                       Law.load(), (), {his})[0]
    assert got[far[(120.0, 36.0)]] == 173.0 and far[(120.0, 40.0)] not in got


def test_a_bore_past_the_ramp_keeps_the_floor_not_its_corridors_level():
    """Where the road already lies at the floor the cut's ground is the survey's,
    but a bore's ground reads its corridor, no survey: it stays on the floor
    (KPHX: the road between two bridges raised 1.1 m)."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    pm, air = _pm()
    deck = _deck()
    p = deck.carve.paths[0]
    level = dataclasses.replace(p, terrain=tuple((s, 160.0) for s, _z in p.terrain))
    deck = dataclasses.replace(deck, carve=dataclasses.replace(deck.carve, paths=(level,)))
    at = {vx.xy: v for v, vx in pm.vertices.items()}
    his = {at[(0.0, 0.0)]}
    pm.authored_ground = Ground("", "", "", (), {})
    run = lambda: carve_levels(pm, [deck], {"o4gen_t": _Top()}, air,  # noqa: E731
                               {v: 173.0 for v in air}, {}, Law.load(), (), his)[0]
    v, road = at[(120.0, 0.0)], at[(120.0, 4.0)]
    pm.faces[1] = types.SimpleNamespace(ref="big_roads:-1", role="service_road")
    pm.vertices[road].incident_faces = (0, 1)
    assert run()[v] == 173.0 and road not in run()
    pm.structures = (types.SimpleNamespace(deck_bridge="o4gen_t", half_width_m=6.0, wall_path=(),
                                           axis=((-150.0, 0.0), (150.0, 0.0))),)
    assert run()[v] < 161.0 and run()[road] == run()[v]        # the road between two bridges too


@pytest.mark.parametrize("below, wall, banked", [
    (False, None, True),            # a deck alone, ours or the pack's: the bank
    (False, "his", True),           # ... whatever stands beside it
    (True, None, True),             # structure below, no wall on this side: the bank
    (True, "his", False),           # his wing wall: no bank behind it
    (True, "model", False),         # a wall model of the pack's: the same
])
def test_a_bank_never_runs_on_behind_a_wall_at_a_bridge_with_structure_below(below, wall, banked):
    """Owner 2026-12-23T20:53Z: "if the bridge has a wall or structure below it, we
    have to see and grade to that"; a deck alone keeps its banked cut."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    pm, air = _pm()
    pm.faces[0] = types.SimpleNamespace(ref="open", role="graded_strip")
    deck = dataclasses.replace(_deck(), floor_min_m=0.0 if below else 6.0, foot_y=-6.0)
    assert deck.stated is below
    if wall == "his":
        line = Shape("wall", 0, 0, ((20.0, 6.0), (60.0, 6.0)))
        pm.authored_ground = Ground("", "", "", (line,), {})
    elif wall == "model":
        pm.road_terrace = {"wall": {0: {"retains": True, "height_m": 6.0, "line": [
            (20.0, 5.8), (60.0, 5.8), (60.0, 6.2), (20.0, 6.2)]}}}
    got = carve_levels(pm, [deck], {"o4gen_t": _Top()}, air, {v: 173.0 for v in air}, {},
                       Law.load())[0]
    at = {vx.xy: v for v, vx in pm.vertices.items()}
    assert got[at[(24.0, 0.0)]] < 168.0                       # the floor, either way
    assert (at[(24.0, 8.0)] in got) is banked
    if banked:
        assert 168.0 < got[at[(24.0, 8.0)]] < 173.0
    assert 168.0 < got[at[(24.0, -8.0)]] < 173.0              # the side without a wall


def test_behind_his_wall_the_ground_is_that_sides_own_up_to_the_wall():
    """KDFW 32.909262,-97.040104: between the taxiways' ends and his wall under a bridge the
    ground fell 5 m to the road's level before the wall.  It stands at the wall's top there,
    at the survey's level behind it, and under the deck at most just under it."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    pm, air = _pm()
    road = Shape("pad", 0, 0, ((-114.0, -8.0), (114.0, -8.0), (114.0, 8.0), (-114.0, 8.0)),
                 (165.0,) * 4)
    wall = Shape("wall", 0, 1, ((-60.0, 8.0), (60.0, 8.0)), (170.5, 170.5))
    pm.authored_ground = Ground("", "", "", (road, wall), {})
    pm.authored_shift = {0: 1.0}
    deck = dataclasses.replace(_deck(), floor_min_m=0.0, foot_y=-6.0)
    got = carve_levels(pm, [deck], {"o4gen_t": _Top()}, air, {v: 173.0 for v in air}, {},
                       Law.load(), dem=types.SimpleNamespace(z=lambda _x, _y: 172.5))[0]
    at = {vx.xy: got.get(v) for v, vx in pm.vertices.items()}
    assert (at[(24.0, 8.0)], at[(0.0, 8.0)]) == (171.5, 171.5)      # his wall's top, moved
    assert at[(24.0, 12.0)] == 172.5 and 171.5 < at[(0.0, 12.0)] < 173.0
    assert at[(0.0, 0.0)] < 168.0


@pytest.mark.parametrize("level, floor", [
    (165.0, 165.0),     # the road's ground on either side: carried through
    (166.5, 166.5),
    (170.0, 167.0),     # ... no higher than the bridge leaves room for
    (None, 162.0),      # no ground stated: the survey
])
def test_a_survey_under_the_roads_ground_puts_no_step_under_a_bridge(level, floor):
    """KPHX, two taxiway bridges: the ground 339.35 on either side of them and
    337.5 surveyed under and beside them, every road down 1.8 m at their edges.
    The road runs on at the level it has on both sides (owner 2026-12-23)."""
    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    pm, air = _pm()
    pads = () if level is None else tuple(
        Shape("pad", 0, n, ((x, -45.0), (x + 100.0, -45.0), (x + 100.0, 45.0), (x, 45.0)),
              (level - 1.0,) * 4) for n, x in enumerate((-114.0, 14.0)))
    pm.authored_ground = Ground("", "", "", pads, {}, added=frozenset({0, 1}))
    pm.authored_shift = {0: 1.0}
    stands = {v for v, vx in pm.vertices.items() if pads and 14.0 <= abs(vx.xy[0]) <= 114.0}
    got = carve_levels(pm, [_deck()], {"o4gen_t": _Top()}, air, {v: 173.0 for v in air}, {},
                       Law.load(), (), stands,
                       dem=types.SimpleNamespace(z=lambda _x, _y: 162.0))[0]
    road = {vx.xy[0]: got[v] for v, vx in pm.vertices.items()
            if v in got and vx.xy[1] == 0.0 and abs(vx.xy[0]) < 114.0}
    assert {x: z for x, z in road.items() if abs(x) <= 12.0} == {
        x: pytest.approx(floor, abs=0.01) for x in np.arange(-12.0, 13.0, 4.0)}
    if level is not None and level <= 167.0:
        assert set(road.values()) == {level}      # and beside it


@pytest.mark.parametrize("over, road", [
    (6.0, (167.0, 167.0)),      # his other bridge crosses it: straight from ground to ground
    (None, (167.7, 167.2)),     # the open road: its survey, as far as its grade reaches
    (0.5, (167.7, 167.2)),      # a plate laid on it is no bridge
])
def test_under_another_bridge_of_his_the_road_never_climbs_on_the_abutments_fill(over, road):
    """KPHX 33.436070,-111.991640: past the taxiway bridge the road runs under a road
    bridge of his; the survey there has the fill behind the abutment, and one edge of
    the road stood 2.7 m over the foot of the wall beside it."""
    from auto_patch_v2.constraints.deck_carve import _road_ground
    from auto_patch_v2.law import Law
    pads = tuple(Shape("pad", 0, n, ((x, -9.0), (x + 50.0, -9.0), (x + 50.0, 9.0), (x, 9.0)),
                       (z,) * 4) for n, x, z in ((0, -60.0, 165.0), (1, 10.0, 167.0)))
    deck = () if over is None else (Shape("deck", 0, 2, (
        (-5.0, -9.0), (5.0, -9.0), (5.0, 9.0), (-5.0, 9.0)), (166.0 + over,) * 4,
        z2=(165.0 + over,) * 4, derived=True),)
    pm = types.SimpleNamespace(authored_shift={0: 1.0}, authored_ground=Ground(
        "", "", "", (*pads, *deck), {}, added=frozenset({0, 1})))
    below = types.SimpleNamespace(cap=0.17, under=lambda q: np.full(len(q), np.nan),
                                  slab=lambda q, _z: np.zeros(len(q), bool))
    xy = np.array([(0.0, 4.0), (0.0, -4.0)])
    z, carried, run = _road_ground(pm, xy, np.array([(1.0, 0.0)] * 2), np.full(2, np.inf),
                                   np.array([170.0, 167.2]), 100.0, below, Law.load())
    assert z == pytest.approx(road, abs=0.01)
    assert carried == pytest.approx(z) and not run.any()


def test_a_path_stops_where_its_way_leaves_the_ground_on_a_bridge():
    from auto_patch_v2.planar.deck_carve import _extended, _road_lines
    ways = [types.SimpleNamespace(points=((-50.0, 0.0), (50.0, 0.0)), tags={"railway": "tram"}),
            types.SimpleNamespace(points=((50.0, 0.0), (400.0, 0.0)),
                                  tags={"railway": "tram", "bridge": "yes", "layer": "2"})]
    lines, tree = _road_lines(types.SimpleNamespace(osm_ways=ways))
    got = _extended(LineString([(-10.0, 0.0), (10.0, 0.0)]), 100.0, lines, tree)
    assert got.coords[-1][0] == pytest.approx(50.0, abs=0.5)
    assert got.coords[0][0] < -100.0


def test_a_path_follows_its_mapped_road_and_runs_straight_on_past_its_end():
    from auto_patch_v2.planar.deck_carve import _extended, _road_lines
    # the covered piece runs east; the mapped road bends north-east past it
    ways = [types.SimpleNamespace(points=((-50.0, 0.0), (50.0, 0.0)), tags={"highway": "primary"}),
            types.SimpleNamespace(points=((50.0, 0.0), (90.0, 30.0)), tags={"highway": "primary"})]
    airport = types.SimpleNamespace(osm_ways=ways)
    lines, tree = _road_lines(airport)
    got = _extended(LineString([(-10.0, 0.0), (10.0, 0.0)]), 100.0, lines, tree)
    from shapely.geometry import Point
    assert got.distance(Point(90.0, 30.0)) < 1e-6        # followed the bend
    assert got.coords[-1][0] > 90.0                       # ... and straight on past it
    assert got.length == pytest.approx(20.0 + 2 * 100.0, abs=0.5)
    assert got.coords[0][0] < -50.0          # straight on past the map's west end


def test_a_deck_with_no_mapped_road_ramps_along_its_own_axis():
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.deck_carve import _deck_paths
    law = Law.load()
    d = _deck()
    import dataclasses
    d = dataclasses.replace(d, covered=(), replaces=("dsf:obj1",), carve=None)
    airport = types.SimpleNamespace(osm_ways=(), dem=types.SimpleNamespace(z=lambda x, y: 173.0),
                                    aeroways=())
    import auto_patch_v2.planar.structure_underpass as su
    old = su.aeroway_decks
    su.aeroway_decks = lambda a, law: []
    try:
        dc = _deck_paths(d, [d], airport, law, [], None)
    finally:
        su.aeroway_decks = old
    assert dc.direction.startswith("along the cut's own axis")
    assert "hidden pack frame" in dc.evidence
    (p,) = dc.paths
    assert p.kind == "axis" and p.stretches and len(p.terrain) > 10
    # the axis runs along the end lines (x), across the taxiway
    (x0, y0), (x1, y1) = p.coords[0], p.coords[-1]
    assert abs(y1 - y0) < 1e-6 and abs(x1 - x0) > 100.0


def test_two_decks_far_apart_are_two_cuts_close_ones_one():
    from auto_patch_v2.geom.carve_profile import merged
    # 8 m deep each, 10 %: a ramp up and back down needs 160 m
    assert merged(19.0, 165.0, 165.0, 173.0, CAP)
    assert not merged(200.0, 165.0, 165.0, 173.0, CAP)
    s = np.arange(-300.0, 301.0, 2.0)
    terrain = np.full(len(s), 173.0)
    z = floor_profile(s, terrain, [(-150.0, -120.0, 165.0), (120.0, 150.0, 165.0)], CAP, RATE)
    assert z[np.argmin(np.abs(s))] == pytest.approx(173.0, abs=0.31)   # ground between


def test_the_floor_is_the_decks_full_span_less_its_embankments():
    import dataclasses

    from auto_patch_v2.law import Law
    from auto_patch_v2.model.deck_carve import floor_band
    law = Law.load()
    # the deck spans 12 m left and 28 m right of its road; the road needs +-5
    p = dataclasses.replace(_deck().carve.paths[0], span=(-28.0, 12.0), need=(-5.0, 5.0))
    lo, hi = floor_band(p, 6.0, law)      # 6 m deep at 1V:1.5H: 9 m off each end
    assert lo == pytest.approx(-19.0, abs=0.01) and hi == pytest.approx(5.0)
    # never narrower than the road under it (a wall where it needs it)
    assert floor_band(p, 20.0, law) == (-5.0, 5.0)


def test_past_a_bridge_the_cut_goes_down_from_its_feet_to_the_road_without_a_step():
    """KPHX, two bridges by Terminal 3: past the deck the surveyed road lies 3 m under
    the foot of its supports, and a tunnel ramp's end stood across it at that level:
    from the feet down at a ramp's grade, whatever floor a corridor states."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.structures import AUTHOR_WITNESS
    pm, air = _pm()
    d = dataclasses.replace(_deck(), object_id="author1.0.0", witness=AUTHOR_WITNESS,
                            bottom_y=-6.0, foot_y=-6.0, floor_min_m=0.0,
                            feet=((0.0, 19.0), (0.0, -19.0)))
    (p,) = d.carve.paths
    d = dataclasses.replace(d, carve=dataclasses.replace(d.carve, paths=(dataclasses.replace(
        p, stretches=((185.0, 215.0, d.object_id),), need=(-19.0, 19.0), span=(-20.0, 20.0),
        terrain=tuple((s, 164.0) for s, _z in p.terrain)),)))
    at = {vx.xy: v for v, vx in pm.vertices.items()}
    ramp, road = at[(16.0, 0.0)], at[(20.0, 0.0)]
    pm.vertices[ramp].dem_z, pm.vertices[road].dem_z = 167.0, 164.0
    pm.faces[1] = types.SimpleNamespace(ref="tunnel_ramp", role="tunnel_ramp")
    pm.vertices[ramp].incident_faces = (0, 1)
    got = carve_levels(pm, [d], {d.object_id: _Top()}, air, {v: 173.0 for v in air}, {},
                       Law.load(), dem=types.SimpleNamespace(z=lambda _x, _y: 164.0))[0]
    assert got[ramp] == pytest.approx(167.0 - 0.1 * 3.5, abs=0.01)      # the ring ends at 12.5
    assert got[road] == pytest.approx(167.0 - 0.1 * 7.5, abs=0.01)
    assert got[at[(60.0, 0.0)]] == pytest.approx(164.0)


def test_the_ramp_owns_its_floor_over_a_corridor_that_lowered_its_ground():
    """lane lcarve2 (KRDU 1.0.565 ``-239``): a floor vertex whose own ground a
    corridor lowered to the deck's floor takes the ramp, not that ground."""
    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    law = Law.load()
    pm, air = _pm()
    low = [v for v, vx in pm.vertices.items() if vx.xy == (40.0, 0.0)][0]
    pm.vertices[low].dem_z = 167.0                 # a tunnel ramp's floor
    got, _rep = carve_levels(pm, [_deck()], {"o4gen_t": _Top()}, air,
                             {v: 173.0 for v in air}, {}, law,
                             dem=types.SimpleNamespace(z=lambda _x, _y: 173.0))
    ramp = [v for v, vx in pm.vertices.items() if vx.xy == (44.0, 0.0)][0]
    assert got[low] > 168.0                         # on the ramp, never the corridor's floor
    assert abs(got[ramp] - got[low]) / 4.0 <= CAP + 1e-6


def test_cut_cells_are_noded_along_every_ring():
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.deck_carve import RING_NODE_M, _ring_dense
    from shapely.geometry import Polygon
    law = Law.load()
    ring = Polygon([(-10, -10), (10, -10), (10, 10), (-10, 10)])
    # a corridor crossing the ring's side with no vertex on it
    c = Cell(0, "tunnel_ramp", "tunnel_ramp", ((-30.0, -3.0), (30.0, -3.0), (30.0, 3.0),
                                                (-30.0, 3.0)), (), None, None, "groundside",
             "structure", {})
    (got,), n = _ring_dense([c], ring.boundary, law)
    assert n == 1
    # a node where each edge crosses each side of the ring
    assert {(round(x, 6), y) for x, y in got.ring if abs(x) == 10.0} == \
        {(-10.0, -3.0), (10.0, -3.0), (-10.0, 3.0), (10.0, 3.0)}
    # an edge along the ring is noded every RING_NODE_M
    along = Cell(1, "tunnel_ramp", "tunnel_ramp", ((-10.0, 10.0), (10.0, 10.0), (10.0, 14.0),
                                                   (-10.0, 14.0)), (), None, None, "groundside",
                 "structure", {})
    (got,), _n = _ring_dense([along], ring.boundary, law)
    xs = sorted(x for x, y in got.ring if y == 10.0)
    assert max(b - a for a, b in zip(xs, xs[1:], strict=False)) <= RING_NODE_M + 1e-9


def test_one_cut_runs_along_one_road_its_most_senior():
    """lane lcarve2 (KPHX 1.0.565): two decks one cut joins, each over its
    own piece of road, share the most senior road's line."""
    import dataclasses

    from auto_patch_v2.law import Law
    from auto_patch_v2.model.deck_carve import CarvePath, DeckCarve
    from auto_patch_v2.planar.deck_carve import _shared_mains
    law = Law.load()
    a = _deck()
    ring_b = tuple((x + 40.0, y) for x, y in a.ring)

    def carve(way, st):
        p = CarvePath(way, "road", 5.0, 5.0, CAP, RATE, ((-200.0, 0.0), (200.0, 0.0)), st, ())
        return DeckCarve((), "", (p,))
    st = ((185.0, 215.0, "o4gen_t"), (225.0, 255.0, "o4gen_u"))
    a = dataclasses.replace(a, carve=carve("-1", st), covered=(
        ("-1", (("highway", "service"),), ((-100.0, 0.0), (100.0, 0.0))),
        ("-2", (("highway", "primary"),), ((-100.0, 1.0), (100.0, 1.0)))))
    b = dataclasses.replace(a, object_id="o4gen_u", ring=ring_b, carve=carve("-3", st), covered=(
        ("-3", (("highway", "service"),), ((-100.0, 0.0), (100.0, 0.0))),
        ("-2", (("highway", "primary"),), ((-100.0, 1.0), (100.0, 1.0)))))
    got = _shared_mains([a, b], {"o4gen_t": a.carve, "o4gen_u": b.carve}, law)
    assert {k: v[0] for k, v in got.items()} == {"o4gen_t": "-2", "o4gen_u": "-2"}
    # a deck whose path never runs under the other is its own cut
    lone = dataclasses.replace(b, carve=carve("-3", st[1:]))
    assert _shared_mains([a, lone], {"o4gen_t": a.carve, "o4gen_u": lone.carve}, law) == {}


def test_a_path_running_west_in_several_pieces_levels_both_its_ramps():
    """lane lcarve2 (KPHX 1.0.565 ``-4247``): the reach of a path is read off
    all its points -- a path of several pieces running west kept its ends
    out of the cut's reach and their ramps were never levelled."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.law import Law
    law = Law.load()
    pm, air = _pm()
    d = _deck()
    (p,) = d.carve.paths
    west = dataclasses.replace(p, coords=((200.0, 0.0), (0.0, 0.0), (-200.0, 0.0)))
    d = dataclasses.replace(d, carve=dataclasses.replace(d.carve, paths=(west,)))
    got, _rep = carve_levels(pm, [d], {"o4gen_t": _Top()}, air, {v: 173.0 for v in air}, {}, law)
    for x in (-60.0, 60.0):
        v = [k for k, vx in pm.vertices.items() if vx.xy == (x, 0.0)][0]
        assert v in got and got[v] < 173.0 - 0.5          # on the ramp, cut


def test_an_authors_skewed_deck_runs_between_his_end_lines_and_keeps_what_it_lands_on():
    """KDFW 05 and 06: the ring's rectangle took a side for an end, and the
    floor of a road running askew ran on under the pads past the end."""
    import dataclasses

    from auto_patch_v2.constraints.deck_carve import carve_levels
    from auto_patch_v2.geom.deck_frame import deck_frame
    from auto_patch_v2.law import Law
    d = dataclasses.replace(_deck(), datum=(173.0, 1), seats_a=((-40.0, -10.0), (0.0, -10.0)),
                            seats_b=((0.0, 10.0), (40.0, 10.0)),
                            ring=((-40.0, -10.0), (0.0, -10.0), (40.0, 10.0), (0.0, 10.0)))
    assert deck_frame(d) == ((-40.0, -10.0), (40.0, 20.0), (40.0, 0.0))
    pm, air = _pm()
    v = next(v for v, vx in pm.vertices.items() if vx.xy == (0.0, 24.0))     # past end B
    run = lambda stands: carve_levels(pm, [_deck()], {"o4gen_t": _Top()}, air - {v},  # noqa: E731
                                      {k: 173.0 for k in air}, {}, Law.load(), (), stands)[0]
    assert v in run(frozenset()) and v not in run({v})


def test_between_two_spans_of_a_bridge_he_drew_the_ground_stays_under_its_deck():
    """KDFW, two taxiways between their bridges: his concrete runs on over the ground
    between two spans, where the survey stood 1.3 m over it."""
    from auto_patch_v2.constraints.deck_carve import _between_spans
    from auto_patch_v2.geom.authored_ground import Deck
    from auto_patch_v2.geom.coons_patch import CoonsPatch
    from auto_patch_v2.law import Law

    def box(a, b):
        return ((a, 0.0), (b, 0.0), (b, 20.0), (a, 20.0))
    spans = [types.SimpleNamespace(object_id=f"author7.0.{i}", ring=box(a, a + 40.0),
                                   seats_a=(), seats_b=(), datum=(100.0, 7))
             for i, a in enumerate((0.0, 70.0))]
    flat = [((0.0, 100.0 + i), (1.0, 100.0 + i)) for i in range(2)]
    tops = {d.object_id: CoonsPatch((d.ring[0][0], 0.0), (40.0, 0.0), (0.0, 20.0), z, z, z, z)
            for d, z in zip(spans, flat, strict=True)}
    pm = types.SimpleNamespace(authored_ground=types.SimpleNamespace(
        decks=(Deck((0, 1), box(0.0, 110.0), np.zeros((0, 3))),)))
    xy = np.array([(45.0, 10.0), (65.0, 10.0), (45.0, 26.0), (55.0, 500.0)])
    lid = _between_spans(pm, spans, tops, Law.load(), xy)
    assert lid[:2] == pytest.approx([99.95, 100.95])        # just under the nearer span's end
    assert 102.0 < lid[2] < 105.0 and lid[3] > 300.0        # beside it a bank up
    assert np.isinf(_between_spans(pm, spans[:1], tops, Law.load(), xy)).all()


def test_a_road_that_lies_at_its_floor_is_one_cut_whatever_the_surveys_noise():
    s = np.arange(0.0, 201.0, 2.0)
    r = 100.0 + 0.05 * np.where(np.arange(len(s)) % 2, 1.0, -1.0)      # the survey, noisy
    z = np.full(len(s), 100.0)
    z[(s >= 60.0) & (s <= 140.0)] = 98.0
    cut = dug(s, z, r, [(90.0, 110.0, 98.0)])
    assert np.count_nonzero(np.diff(cut.astype(int))) == 2              # in once, out once
    assert s[cut].min() >= 56.0 and s[cut].max() <= 144.0


def test_the_road_under_a_deck_keeps_its_own_slope():
    s = np.arange(0.0, 201.0, 2.0)
    road = 100.0 + 0.03 * s
    survey = np.where((s > 80.0) & (s < 120.0), 110.0, road)            # the deck, not the road
    at = np.arange(80.0, 121.0, 5.0)
    assert np.allclose(carried_road(s, survey, 80.0, 120.0, 30.0, at), 100.0 + 0.03 * at)
    assert np.isinf(carried_road(s[:0], survey[:0], 80.0, 120.0, 30.0, at)).all()


def test_a_rule_read_station_by_station_is_never_exceeded_and_keeps_the_cap():
    s = np.arange(0.0, 401.0, 2.0)
    terrain = np.full(len(s), 173.0)
    rule = [(q, q, 166.0 + 0.03 * (q - 180.0)) for q in np.arange(180.0, 221.0, 2.0)]
    z = floor_profile(s, terrain, rule, CAP, RATE, eased=[(180.0, 220.0)])
    under = (s >= 180.0) & (s <= 220.0)
    want = np.array([q[2] for q in rule])
    assert np.all(z[under] <= want + 1e-6)
    assert np.all(z[under] >= want - 0.05)                              # and no deeper than it
    assert np.abs(np.diff(z) / np.diff(s)).max() <= CAP + 1e-6


_CROSSING_APT = """I
1100 made up

1 330 0 0 TEST Made-up airport
100 45 1 0 0.25 1 2 1 09 10.007 19.994531546 0 0 3 0 0 0 27 10.007 20.012759726 0 0 3 0 0 0
110 1 0.25 0 taxi
111 10.000994513 19.998177182
111 10.000994513 20.008
111 10.001356154 20.008
111 10.001356154 19.998541746
111 10.0068 19.998541746
113 10.0068 19.998177182
1201 10.001175334 19.998359464 both 0 n0
1201 10.001175334 20.0075 both 1 n1
1201 10.007 19.998359464 both 2 n2
1201 10.007 20.01 both 3 n3
1202 0 1 twoway taxiway_E A
1202 0 2 twoway taxiway_E A
1202 2 3 twoway runway 09/27
130 boundary
111 9.9990 19.9940
111 9.9990 20.0130
111 10.0085 20.0130
113 10.0085 19.9940
99
"""


_APRON_APT = """110 1 0.25 0 apron
111 10.00020 20.003146
111 10.00020 20.003602
111 10.00065 20.003602
113 10.00065 20.003146
"""


def _crossing(tmp_path, monkeypatch, *, skew=0.0, dual=False, slope=0.0, cutting=0.0, along=0.0,
              rail=False, bridge=0.0, apron=False):
    """The made-up airport whose taxiway passes over a road (or railway) with no bridge in
    the pack: ``(world, z, its surface by the road, the roads' ends, the tops, the pieces
    of the service road whose mapped bridge, ``bridge`` each way, is over it 60 m off)``;
    ``apron``: with one beside the road, south of the taxiway."""
    import math
    from pathlib import Path

    import authored_world as aw
    from auto_patch_v2.constraints.deck_floor_follow import _StageTwo
    from auto_patch_v2.model.airport import OsmWay
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "tools"))
    from deck_bank_perimeter import _interp
    u = (math.sin(math.radians(skew)), math.cos(math.radians(skew)))
    lines, over, tops = [], [], {}
    way = {"railway": "rail"} if rail else {"highway": "primary", "lanes": "2"}

    def dem(to_xy):
        x0, y0 = to_xy(20.003, 10.001175)

        class Survey(aw.Dem):
            def z_many(self, xs, ys):
                x, y = np.asarray(xs, float) - x0, np.asarray(ys, float) - y0
                s, n = x * u[0] + y * u[1], np.abs(x * u[1] - y * u[0])
                deep = np.clip(cutting + along * s - 0.05 * np.maximum(np.abs(s) - 60.0, 0.0),
                               0.0, None)
                deep = np.maximum(deep - np.maximum(n - 4.5, 0.0) / 1.5, 0.0)
                noise = 0.05 * np.sin(1.7 * x) * np.cos(1.3 * y) if cutting else 0.0
                return aw.FIELD + slope * x - deep + noise
        return Survey()

    def roads(to_xy, _south):
        x0, y0 = to_xy(20.003, 10.001175)
        under, k = 30.0 / u[1], 0
        for off in (-9.0, 9.0) if dual else (0.0,):
            cx, cy = x0 + u[1] * off, y0 - u[0] * off
            ends = [(cx + u[0] * s, cy + u[1] * s) for s in (-600.0, -under, under, 430.0 / u[1])]
            lines.append((ends[0], ends[-1]))
            for a, b, tags in zip(ends[:-1], ends[1:], ({}, {"tunnel": "yes", "layer": "-1"}, {}),
                                  strict=True):
                yield OsmWay(-100 - k, "airport_railways" if rail else "airport_big_roads",
                             (a, b), False, {**way, **tags})
                k += 1
        x, y = x0 - 60.0 * u[0] / u[1], y0 - 60.0       # a service road over it, beside us
        ends = [(x + s, y) for s in (-150.0, -bridge, bridge, 150.0)] if bridge else []
        for a, b, tags in zip(ends[:-1], ends[1:], ({}, {"bridge": "yes", "layer": "1"}, {}),
                              strict=bool(bridge)):
            yield OsmWay(-200 - k, "airport_small_roads", (a, b), False,
                         {"highway": "service", **tags})
            k += 1
            over.append((a, b))

    stage_two = _StageTwo.stage_two
    monkeypatch.setattr(_StageTwo, "stage_two",
                        lambda self, rep: (tops.update(self.tops), stage_two(self, rep))[1])
    monkeypatch.setattr(aw, "_roads", roads)
    w = aw.build(tmp_path, monkeypatch, doc=None, dem=dem, apt=_CROSSING_APT.replace(
        "130 boundary\n", _APRON_APT + "130 boundary\n" if apron else "130 boundary\n"),
        verify=False)
    z = {v: float(w.z[v]) for v in w.pm.vertices}
    return w, z, _interp(w.pm, z, LineString(lines[0]).buffer(60.0)), lines, tops, over


@pytest.mark.parametrize("skew, dual, slope, cutting, along", [
    (0.0, False, 0.0, 0.0, 0.0),
    (35.0, False, 0.02, 0.0, 0.0),
    (0.0, True, 0.02, 0.0, 0.0),
    # the road in its own cutting, 5 cm of noise on the survey
    (35.0, False, 0.0, 6.5, 0.0),
    (0.0, False, 0.0, 6.5, 0.02),
], ids=["straight", "skewed on 2 %", "dual on 2 %", "skewed in a cutting", "sloping in a cutting"])
def test_a_generated_crossing_clears_its_road_and_no_more(tmp_path, monkeypatch, skew, dual,
                                                          slope, cutting, along):
    """End to end: a taxiway over a road the pack ships no bridge for.  The road keeps
    its clearance (deeper only where the survey has it deeper), its grade cap from end to
    end, and the foot of the cut's side under the deck runs along it."""
    from auto_patch_v2.law import Law
    w, z, surf, lines, tops, _over = _crossing(
        tmp_path, monkeypatch, skew=skew, dual=dual, slope=slope, cutting=cutting, along=along)
    from deck_carve_bars import carve_bars
    rows = carve_bars(w.pm, z, Law.load(), tops)
    assert rows
    edge = w.airport.frame.transformers()[0](20.003, 10.0)[1]
    for r in rows:
        assert r["clearance_short_m"] >= -0.01
        # "whichever is greater": the survey's own road may lie deeper
        assert r["clearance_min_m"] <= r["need_m"] + (0.3 if cutting else 0.1)
    for ends in lines:
        frame = PathFrame(ends)
        road = surf(*zip(*(frame.at(s)[0] for s in np.arange(0.0, frame.length, 1.0)),
                         strict=True))
        g = np.abs(np.diff(road))
        # (at the tile's edge the ground is held at the survey: ``constraints/seams``)
        y = [frame.at(s)[0][1] for s in np.arange(0.5, frame.length - 0.5, 1.0)]
        g[np.abs(np.array(y) - edge) <= 12.0] = 0.0
        assert np.nanmax(g) <= CAP + 0.005
    # the foot of the side: how far off the road the ground stands 0.5 m over it
    (path,) = {d.carve.paths[0] for d in w.pm.decks if d.carve is not None}
    frame = PathFrame(path.coords)
    a, b, _oid = path.stretches[0]
    off = np.arange(0.0, 45.0, 0.25)
    for side in (1.0, -1.0):
        foot = []
        for s in np.arange(a, b, 1.0):
            (x, y), (ux, uy) = frame.at(s)
            q = surf(x - uy * side * off, y + ux * side * off)
            foot.append(off[np.flatnonzero(q > q[0] + 0.5)[0]])
        assert np.ptp(foot) <= 2.0


@pytest.mark.parametrize("how", [
    {}, {"rail": True}, {"slope": 0.02}, {"dual": True}, {"rail": True, "skew": 25.0}],
    ids=["road", "rail", "on 2 %", "dual", "skewed rail"])
def test_a_mapped_road_bridge_over_our_cut_keeps_its_ends_up(tmp_path, monkeypatch, how):
    """Owner 2026-11-13T22:48Z: "keep the lower road cut, and don't try to grade the bridge
    at all".  Our cut runs on under a mapped bridge we build no deck for: the road's two
    ends stand at the ground there, and none of it is held down in the cut."""
    w, _z, surf, _lines, _tops, over = _crossing(
        tmp_path, monkeypatch, bridge=32.0 if how.get("dual") else 26.0, **how)
    (a, west), (_w, east), (_e, b) = over
    x0, y0 = 0.5 * (west[0] + east[0]), west[1]
    assert surf([x0], [y0])[0] < w.airport.dem.z(x0, y0) - 3.0          # the cut is under it
    for end, sign in ((west, -1.0), (east, 1.0)):
        x = end[0] + sign * np.arange(1.0, 30.0)
        z = np.array(surf(x, np.full(len(x), y0)))
        assert np.abs(np.diff(z)).max() <= 0.055
        assert z[0] >= w.airport.dem.z(x[0], y0) - 0.6


@pytest.mark.parametrize("how", [{"apron": True}, {"bridge": 14.0}, {"skew": 35.0}],
                         ids=["an apron", "a crossing road", "a skewed bridge"])
def test_the_cut_has_its_banks_to_its_very_end(tmp_path, monkeypatch, how):
    """Owner 2026-11-17T20:43Z: the cut runs past the bridge, "then blends back to the
    cut and natural terrain".  A road in a cutting narrower than our floor: at every
    station, and on out over the patch's edge, the ground comes up from the road's floor
    as a bank, never as a wall, with an apron or another road at the end of it too."""
    w, _z, surf, _lines, _tops, over = _crossing(tmp_path, monkeypatch, cutting=6.5, **how)
    (path,) = {d.carve.paths[0] for d in w.pm.decks if d.carve is not None}
    frame = PathFrame(path.coords)
    a, b, _oid = path.stretches[0]
    n = np.arange(-40.0, 40.5, 0.5)
    walls = {}
    for s in np.arange(a - 78.0, b + 78.0, 2.0):
        (x, y), (ux, uy) = frame.at(s)
        if a - 2.0 <= s <= b + 2.0 or over and abs(y - over[0][0][1]) <= 8.0:
            continue                            # under the two bridges
        x, y = x - uy * n, y + ux * n
        z = np.array(surf(x, y))
        z = np.where(np.isnan(z), w.airport.dem.z_many(x, y), z)
        step = np.abs(z[2:] - z[:-2]).max()
        if step > 1.0:
            walls[float(s)] = round(float(step), 2)
    assert not walls
