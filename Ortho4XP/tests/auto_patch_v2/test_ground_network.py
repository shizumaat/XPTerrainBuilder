"""Twins of the groundside network (spec groundside-network-v2-20261210
§3 T1-T8; v1 groundside-free-20261210 §2A G0-G1; owner RULINGS 2026-12-10c):
the profile's feasibility, the ladder, a vertex's own way, the classes and
the walk, the corridor cut, inertness, the constants and the rounding --
synthetic, no capture."""
from __future__ import annotations

import types

import numpy as np
from shapely.geometry import LineString, box

from auto_patch_v2.airport import ground_network as gn
from auto_patch_v2.airport import ground_profile as gp
from auto_patch_v2.law import Law
from auto_patch_v2.pipeline import ground_network_stage as gs

LAW = Law.for_airport("HECA")
RUNGS = gn._rungs(LAW)
CAP = RUNGS[1]


def _line(n: int, step: float = 5.0):
    """A straight route of ``n`` nodes ``step`` apart."""
    return [(i, i + 1, step) for i in range(n - 1)]


def _solve(n, pins, floor, rank=None, half=20.0):
    edges = _line(n)
    net = np.ones(n, bool)
    net[list(pins)] = False
    return edges, gp.solve_profile(n, edges, net, pins, floor, RUNGS, CAP,
                                   rank or dict.fromkeys(pins, 0), half)


def _grades(z, edges):
    return np.array([abs(z[a] - z[b]) / w for a, b, w in edges])


def test_t1_profile_is_feasible_on_a_rough_floor_and_pins_are_exact():
    n = 81
    floor = np.full(n, 90.0)
    floor[20], floor[50] = 93.0, 88.0                   # a 3 m spike, a 2 m pit
    pins = {0: 96.0, 40: 91.0, n - 1: 90.0}
    edges, pr = _solve(n, pins, floor)
    assert not pr.conflicts and pr.report["edges_over_limit"] == 0
    assert np.all(_grades(pr.z, edges) <= pr.limit + 1e-6)
    assert all(abs(pr.z[p] - v) < 1e-9 for p, v in pins.items())


def test_t1_clamp_is_the_cores_on_a_straight_route():
    from auto_patch_v2.geom.core_clamp import core_vector_utils
    n = 41
    s = np.arange(n) * 5.0
    floor = 90.0 + 3.0 * np.sin(s / 17.0) + (s > 100) * 2.0
    net = np.ones(n, bool)
    ours = gp._clamp(n, _line(n), net, floor, CAP)
    core = np.asarray(core_vector_utils().cap_lipschitz_profile(s, floor, CAP), float)
    assert np.max(np.abs(ours - core)) < 1e-6


def _run_m(n_run, rise=10.0):
    """A kerb ``rise`` up, ``n_run`` m of road to a pin at the floor, and a
    flat tail beyond that pin."""
    k = int(n_run / 5) + 1
    n = k + 20
    floor = np.full(n, 90.0)
    pins = {0: 90.0 + rise, k - 1: 90.0}
    return pins, floor, n, k


def test_t2_the_ladder_takes_each_rung_only_where_the_run_needs_it():
    for run, rung in ((250.0, RUNGS[0]), (120.0, RUNGS[1]), (60.0, RUNGS[2])):
        pins, floor, n, k = _run_m(run)
        edges, pr = _solve(n, pins, floor)
        assert not pr.conflicts
        assert max(pr.rung[: k - 1]) == rung and max(pr.rung[k:]) == RUNGS[0]
        assert np.all(_grades(pr.z, edges)[: k - 1] <= max(rung, CAP) + 1e-6)


def test_t2_a_run_too_short_lists_one_conflict_at_the_junior_pin():
    pins, floor, n, k = _run_m(30.0)
    _e, pr = _solve(n, pins, floor, rank={0: 3, k - 1: 5})       # kerb > boundary
    assert len(pr.conflicts) == 1 and pr.conflicts[0]["pin"] == k - 1
    assert pr.conflicts[0]["height"] > 0.5


def _network(ways, z_of):
    xy, run_of, zs = [], {}, []
    for w, pts in ways.items():
        run_of[w] = tuple(range(len(xy), len(xy) + len(pts)))
        xy += pts
        zs += [z_of[w]] * len(pts)
    n = len(xy)
    return gn.GroundNetwork(np.asarray(xy, float), np.full(n, gn.RIBBON, dtype=object),
                            np.ones(n, bool), np.asarray(zs, float), {}, run_of, (),
                            np.zeros(0), (), {})


def test_t3_a_vertex_takes_its_own_ways_level():
    a = [(float(x), 0.0) for x in range(0, 101, 5)]
    b = [(float(x), 8.0) for x in range(0, 101, 5)]
    net = _network({1: a, 2: b}, {1: 100.0, 2: 91.0})        # a deck over a road
    kerbs_a = [(x, y) for x in (10.0, 52.5) for y in (-3.0, 3.0, 5.0)]
    kerbs_b = [(x, y) for x in (10.0, 52.5) for y in (5.0, 8.0, 11.0)]
    assert np.allclose(net.level_at(1, kerbs_a), 100.0)
    assert np.allclose(net.level_at(2, kerbs_b), 91.0)


def _routes(n):
    xy = np.array([(5.0 * i, 0.0) for i in range(n)])
    return gn._Routes(xy, _line(n), np.zeros(n, bool), [], {7: list(range(n))},
                      np.full(n, 7))


def test_t4_the_walk_releases_the_ribbon_to_its_reach_then_an_exit_pin():
    # a kerb 9 m up, 100 m of corridor, 300 m of base ribbon
    n = 1 + 20 + 60
    cls = np.array([gn.KERB] + [gn.CORRIDOR] * 20 + [gn.RIBBON] * 60, dtype=object)
    piece = np.array([-1] + [0] * 20 + [-1] * 60)
    reach = 9.0 / RUNGS[0]
    W = gn._walk(_routes(n), cls, np.array([0]), piece, reach, gn.FREE)
    exits = [v for v, c in W.pins.items() if c == gn.EXIT]
    assert len(exits) == 1 and W.dist[exits[0]] > reach >= W.dist[exits[0] - 1]
    assert W.net[1:exits[0]].all() and not W.net[exits[0]:].any()
    floor = np.full(n, 90.0)
    pins = {0: 99.0, exits[0]: 90.0}
    pr = gp.solve_profile(n, _line(n), W.net, pins, floor, RUNGS, CAP,
                          {0: 3, exits[0]: 4}, 20.0)
    # the invariant: either side of every class boundary agrees
    assert abs(pr.z[0] - 99.0) < 1e-9 and abs(pr.z[exits[0]] - 90.0) < 1e-9
    assert np.all(_grades(pr.z, _line(n))[: exits[0]] <= CAP + 1e-6)


def test_t4_a_pin_ends_the_walk_and_a_bank_is_passed_through():
    n = 30
    cls = np.array([gn.KERB] + [gn.BANK] * 3 + [gn.CORRIDOR] * 10 + [gn.CARRIED]
                   + [gn.CORRIDOR] * 15, dtype=object)
    piece = np.array([-1] * 4 + [0] * 10 + [-1] + [1] * 15)
    W = gn._walk(_routes(n), cls, np.array([0]), piece, 1e9, gn.FREE)
    assert all(W.pins[v] == gn.BANK for v in (1, 2, 3)) and W.net[4:14].all()
    assert W.pins[14] == gn.CARRIED and not W.net[15:].any()
    W3 = gn._walk(_routes(n), cls, np.array([0]), piece, 1e9, gn.FREE | {gn.BANK})
    assert W3.net[1:4].all() and 1 not in W3.pins


def test_t4_classes_take_the_first_matching_row():
    faces = {0: types.SimpleNamespace(role="building", ref="b1/landing1", side="groundside"),
             1: types.SimpleNamespace(role="apron", ref="a", side="airside"),
             2: types.SimpleNamespace(role="service_road", ref="small_roads:5",
                                      side="groundside"),
             3: types.SimpleNamespace(role="building", ref="b1/landing1#collar",
                                      side="groundside"),
             4: types.SimpleNamespace(role="car_lot", ref="lot", side="groundside")}
    pm = types.SimpleNamespace(faces=faces,
                               registries=types.SimpleNamespace(held={"b1": object()}))
    host = np.array([0, 1, 2, 3, 4, -1, -1, 3, 1])
    piece = np.array([-1, -1, -1, -1, -1, 0, -1, -1, -1])
    deck = np.array([False] * 8 + [True])
    kerb = np.array([-1] * 7 + [0, -1])
    wit = np.array([""] * 7 + ["landing", ""], dtype=object)
    got = gn.node_classes(pm, host, piece, deck, kerb, wit, {0: "held_landing"}, frozenset())
    assert list(got) == [gn.RIGID, gn.AIRSIDE, gn.RIBBON, gn.BANK, gn.CARRIED, gn.CORRIDOR,
                         gn.BOUNDARY, gn.KERB, gn.DECK]


def _plan(body, net=None, hw=3.0):
    return gs.CorridorPlan(net or types.SimpleNamespace(report={}),
                           ((7, "small_roads:7", "service", body),), 5.0, hw)


def _cell(piece):
    from auto_patch_v2.classify.roles import Cell
    return Cell(1, "groundside_pavement", "gap:3", tuple(piece.exterior.coords)[:-1], (),
                None, None, "groundside", "gap_piece", {})


def test_t5_a_corridor_is_cut_from_the_piece_with_no_knife_and_rim_stations():
    from auto_patch_v2.classify.gap_terrace import ROAD, Station
    piece = box(0, 0, 100, 40)
    body = LineString([(-10, 20), (110, 20)]).buffer(3.0, cap_style="flat")
    net = _network({7: [(float(x), 20.0) for x in range(-10, 111, 5)]}, {7: 97.0})
    plan = _plan(body, net)
    corr, rest = gs.corridor_split(_cell(piece), piece, plan)
    assert [c.ref for c in corr] == ["small_roads:7#gz0"]
    assert corr[0].role == "service_road" and corr[0].kind == "service_road"
    assert len(rest) == 2 and all(p.distance(body) < 1e-6 for p in rest)
    st = gs.corridor_stations(corr, plan, LAW, 0.05, Station)
    assert st and all(s.cls == ROAD and abs(s.z - 97.0) < 1e-9 for s in st)
    assert {s.ring for s in st} == {"service_road:small_roads:7"}
    jobs = gs.rest_jobs(piece, st, rest, LAW)
    assert all(j[1] for j in jobs)


def test_t5_rest_parts_are_step_parts_of_the_piece():
    piece = box(0, 0, 100, 40)
    jobs = gs.rest_jobs(piece, [], [box(0, 0, 100, 16), box(0, 24, 100, 40)], LAW)
    names = [r(s) for _p, _st, r in jobs for s in ("", "/lot", "/s0", "/s0/lot", "/s1/ramp0")]
    assert names[:2] == ["/s0", "/s0/lot"]
    assert names[2:5] == ["/s1", "/s1/lot", "/s2/ramp0"]
    assert names[5:7] == ["/s3", "/s3/lot"]
    (whole,) = gs.rest_jobs(piece, [], None, LAW)
    assert whole[2]("/s4/lot") == "/s4/lot"


def test_t6_nothing_traced_is_the_control():
    pm = types.SimpleNamespace(registries=types.SimpleNamespace(held={}), faces={},
                               vertices={})
    assert gn.trace(pm, (), [box(0, 0, 10, 10)], (), ("service",), LAW,
                    surface=None, rigid_level=None) is None
    piece = box(0, 0, 100, 40)
    assert gs.corridor_split(_cell(piece), piece, None) == ([], None)
    base = {"pm": pm, "z": (1.0, 2.0)}
    assert gs.base_with_network(base, None) == (base, {})
    assert gs.network_levels(pm, None) == ({}, {})
    with gs.no_network_arm():
        assert gs.plan_corridors(types.SimpleNamespace(cells=()), None, LAW, None,
                                 pm, ()) is None


def test_t7_rows_on_network_constants_alone_leave_the_stage():
    from auto_patch_v2.model.constraints import ConstraintSet, Linear, Source
    from auto_patch_v2.pipeline.stage_one_map import late_constraints
    src = Source("g", "r", ())
    rows = [Linear(((1, 1.0), (2, -1.0)), -0.5, 0.5, src),
            Linear(((2, 1.0), (3, -1.0)), -0.5, 0.5, src)]
    cs, _d = late_constraints(ConstraintSet.from_rows(rows), {1: 90.0, 2: 90.2})
    kept = cs.rows()
    assert len(kept) == 1 and {v for v, _w in kept[0].terms} == {2, 3}


def test_t8_rounding_keeps_pins_junctions_and_every_edges_limit():
    n = 61
    floor = 90.0 + 2.0 * (np.arange(n) % 2)                  # a saw floor
    pins = {0: 92.0, 30: 90.0, n - 1: 91.0}
    edges, pr = _solve(n, pins, floor)
    assert all(abs(pr.z[p] - v) < 1e-9 for p, v in pins.items())
    assert np.all(_grades(pr.z, edges) <= pr.limit + 1e-6)
    assert pr.report["breaks"]["after"] <= pr.report["breaks"]["before"]
    # a window that would pass a limit keeps the chain unrounded (counted)
    z = np.array([0.0, 0.5, 0.0, 0.5, 0.0])
    ch = gp._chains(5, _line(5), np.array([False, True, True, True, False]), {0: 0, 4: 0})
    out, kept = gp._rounded(z, ch, _line(5), np.full(4, 0.01), 20.0)
    assert kept == 1 and np.array_equal(out, z)
