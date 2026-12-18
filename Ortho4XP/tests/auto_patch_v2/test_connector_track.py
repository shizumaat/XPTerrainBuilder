"""Owner RULINGS 2026-12-04c/g, round A1 r3: a long thin connector (12-04g
(1)-(4)) is cut only when, held rigid, it would leave a support or an end
off the ground by more than the visual bar, or its two end clusters' own
seats differ by more (5); it parts out with its supports."""
from __future__ import annotations

import types

from auto_patch_v2.airport import connector_track as CT
from auto_patch_v2.airport.footprint_connector import ConnectorVerdict
from auto_patch_v2.airport.footprint_view import FREE

D = 1e-5                                           # ~1.1 m


def _verdict(pids, walled=False, solid=False, thin=True):
    return ConnectorVerdict(tuple(pids), "r.obj", 400.0, "u/c0", "u/c1", 0.0, 120.0, walled,
                            False, solid, thin=thin)


def _member(parts):
    return types.SimpleNamespace(id="m", elevated_deck=True, parts=parts,
                                 deck_kind="", plate_kind="", resource="r.obj")


def _bar(pid, lat0, lat1, h, base=0.0, lon1=4.0):
    return types.SimpleNamespace(pid=pid, line=False, scatter=False, height_m=h,
                                 base_y=base, box=(lat0 * D, 0.0, lat1 * D, lon1 * D),
                                 rings=(), feet=((0, 0, 0),))


def _conn(parts, a="u/c0", b="u/c1", boxes_a=(), boxes_b=()):
    return types.SimpleNamespace(pids=frozenset(p.pid for p in parts), resource="r.obj",
                                 span_m=400.0, end_a=a, end_b=b, own_a=(), own_b=(),
                                 boxes_a=boxes_a, boxes_b=boxes_b)


LAW = CT.LongThinLaw(8.0, 2.5, 20.0, span_m=200.0, stand_m=0.5)
JUDGE = dict(visual_m=0.5, chain_min_height_m=2.5, gap_max_m=20.0, step_max_m=4.95,
             thin_ratio=8.0, span_m=200.0, stand_m=0.5)


def _track():
    """A deck 4 m wide on piers every 60 m over 400 m (12-04g (1)-(4))."""
    piers = [_bar(i, 60.0 * i, 60.0 * i + 4.0, 8.0) for i in range(7)]
    return piers + [_bar(10, 0.0, 400.0, 0.5, base=8.0)]


def test_the_five_criteria_of_a_long_thin_connector():
    t = _track()
    assert CT.long_thin(_conn(t), t, LAW)
    assert not CT.long_thin(_conn(t, b=""), t, LAW)                      # (2) open end
    assert not CT.long_thin(_conn(t, b="u/c0"), t, LAW)                  # (2) one unit
    walls = [_bar(i, 30.0 * i, 30.0 * i + 30.0, 8.0) for i in range(14)]
    assert not CT.long_thin(_conn(walls), walls, LAW)                    # (3) a wall
    wide = [_bar(i, 60.0 * i, 60.0 * i + 4.0, 8.0, lon1=80.0) for i in range(7)]
    assert not CT.long_thin(_conn(wide), wide, LAW)                      # (1) not thin
    roofed = t + [_bar(11, 0.0, 400.0, 0.5, base=12.0)]
    assert not CT.long_thin(_conn(roofed), roofed, LAW)                  # (4) enclosed
    hung = [_bar(i, 60.0 * i, 60.0 * i + 4.0, 3.0, base=4.0) for i in range(7)]
    hung += [_bar(10, 0.0, 400.0, 0.5, base=7.0)]
    assert not CT.long_thin(_conn(hung), hung, LAW)          # (3) no pier on the ground
    apart = [_bar(i, 30.0 * i, 30.0 * i + 4.0, 8.0) for i in range(4)]
    apart += [_bar(9, 100.0, 104.0, 8.0), _bar(10, 0.0, 100.0, 0.5, base=8.0)]
    apart += [_bar(20, 400.0, 404.0, 8.0)]                   # 296 units (~330 m) of nothing
    assert not CT.long_thin(_conn(apart), apart, LAW)                    # (1) not one run


def test_the_slope_decides_cut_or_rigid():
    t = _track()
    parts = {p.pid: (p, _member(t)) for p in t}
    flat = CT.judge([_conn(t)], parts, lambda la, lo: 10.0, **JUDGE)
    assert len(flat) == 1 and flat[0].solid and flat[0].thin            # (5) no need: rigid
    slope = CT.judge([_conn(t)], parts, lambda la, lo: la / D * 0.05, **JUDGE)
    assert len(slope) == 1 and not slope[0].solid and slope[0].thin     # 20 m drop: cut
    gentle = CT.judge([_conn(t)], parts, lambda la, lo: la / D * 0.001, **JUDGE)
    assert gentle[0].solid                                   # 0.4 m: within the visual bar
    steep = CT.judge([_conn(t)], parts, lambda la, lo: la / D * 0.002, **JUDGE)
    assert not steep[0].solid                                # 0.8 m off the ground: cut
    # the two end clusters' own seats 3 m apart over level ground under the track
    ends = _conn(t, boxes_a=((-50 * D, 0.0, -10 * D, 4 * D),),
                 boxes_b=((410 * D, 0.0, 450 * D, 4 * D),))
    seats = CT.judge([ends], parts, lambda la, lo: 3.0 if la > 405 * D else 0.0, **JUDGE)
    assert not seats[0].solid


def test_only_a_long_thin_connector_is_ever_cut():
    walls = [_bar(i, 30.0 * i, 30.0 * i + 30.0, 8.0) for i in range(14)]
    parts = {p.pid: (p, _member(walls)) for p in walls}
    got = CT.judge([_conn(walls)], parts, lambda la, lo: la / D * 0.05, **JUDGE)
    assert len(got) == 1 and got[0].solid and not got[0].thin   # 12-04h: S4 would cut it


def test_a_cut_long_thin_connector_parts_out_with_each_stretch_of_its_member():
    ps = [_bar(q, 90.0 * q, 90.0 * q + 80.0, 0.5) for q in (1, 2, 3, 4, 5)]
    plan = types.SimpleNamespace(units=[types.SimpleNamespace(members=[_member(ps)])])
    groups = {1: 10, 2: 10, 3: 20, 4: 30, 5: FREE}
    got = CT.track_parts(plan, [_verdict((1, 2))], groups)
    assert got == [frozenset({1, 2}), frozenset({3}), frozenset({4})]
    assert CT.track_parts(plan, [_verdict((1, 2), thin=False)], groups) == [frozenset({1, 2})]
    assert CT.track_parts(plan, [_verdict((1, 2), solid=True)], groups) == []


def test_a_stretch_of_the_member_far_off_the_run_is_no_stretch_of_the_track():
    """One file holds the track, its next span 30 units on, and a building's
    columns 900 units away: the building keeps its columns."""
    ps = [_bar(1, 0.0, 400.0, 0.5), _bar(2, 430.0, 500.0, 0.5), _bar(3, 1400.0, 1404.0, 8.0)]
    plan = types.SimpleNamespace(units=[types.SimpleNamespace(members=[_member(ps)])])
    got = CT.track_parts(plan, [_verdict((1,))], {1: 10, 2: 20, 3: 30}, 200.0)
    assert got == [frozenset({1}), frozenset({2})]


def test_a_line_ends_in_the_building_past_its_last_pier_not_on_the_lawn():
    """The end is read out to the line's tip: the deck runs 15 m past its
    last pier into the hall; the ground sheet under the pier is no end."""
    import numpy as np
    from auto_patch_v2.airport.group_record import _ends
    box = {1: (0, 0, 2, 2), 2: (300, 0, 302, 2), 3: (0, 0, 317, 2),
           7: (-9, -9, 3, 9), 8: (317.5, -9, 340, 9), 9: (200, -60, 340, 60)}
    box = {k: tuple(float(x) for x in v) for k, v in box.items()}
    ring = {k: np.array([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
            for k, b in box.items()}
    groups = {1: 5, 2: 5, 3: 5, 7: 70, 8: 80, 9: 90}
    cls = {5: "long_connector", 70: "building", 80: "building", 90: "soft"}

    def ends():
        return _ends(5, [1, 2, 3], {}, box, groups, {1: {3}, 2: {3}}, lambda e, n: (n, e), cls,
                     ring)
    assert {ends().a.gid, ends().b.gid} == {70, 80}
    del box[8], groups[8]
    assert {ends().a.gid, ends().b.gid} == {70, 90}         # nothing else there: the sheet


def test_a_line_long_part_names_the_group_met_at_each_end():
    """One track mesh runs the whole line (it touches a hall at each end
    and a third building half way): each end names the hall it meets
    there, never the same group at both ends."""
    import numpy as np
    from auto_patch_v2.airport.group_record import _ends
    box = {1: (0, 0, 4000, 4), 2: (1990, 0, 1994, 4), 7: (-50, -20, 0.5, 20),
           8: (3999.5, -20, 4050, 20), 9: (1900, 4, 2100, 80)}
    box = {k: tuple(float(x) for x in v) for k, v in box.items()}
    ring = {k: np.array([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
            for k, b in box.items()}
    groups = {1: 5, 2: 5, 7: 70, 8: 80, 9: 90}
    cls = {5: "long_connector", 70: "building", 80: "building", 90: "building"}
    got = _ends(5, [1, 2], {}, box, groups, {1: {7, 8, 9, 9, 2}}, lambda e, n: (n, e), cls,
                ring)
    assert {got.a.gid, got.b.gid} == {70, 80}
    assert abs(abs(got.a.at[1] - got.b.at[1]) - 4000.0) < 2.0     # each end at its tip
