"""#2144 P2: A DECK TOUCHING TWO BUILDINGS AT TWO LEVELS IS WARPED, NOT
STEPPED (``airport/obj8_warp`` + ``obj8_split.BodyCut.warp``).

Synthetic and hermetic: a hand-built OBJ8 deck between two building boxes,
cut and read back through the engine's own reader.
"""
from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace as NS

import numpy as np
from auto_patch_v2.airport import deck_profile as DP
from auto_patch_v2.airport import obj8
from auto_patch_v2.airport import obj8_split as OS
from auto_patch_v2.airport import obj8_warp as OW


def _write(path, verts, tris, anim: bool = False) -> str:
    idx = [q for t in tris for q in t]
    cmds = []
    if anim:
        cmds += ["ANIM_begin", "ANIM_trans\t0 0 0\t0 0 0\t0 1\tsim/none"]
    cmds.append(f"TRIS\t0 {len(idx)}")
    if anim:
        cmds.append("ANIM_end")
    out = ["I", "800", "OBJ", "", "TEXTURE\ttest.dds",
           f"POINT_COUNTS\t{len(verts)} 0 0 {len(idx)}", ""]
    out += [f"VT\t{x:.3f} {y:.3f} {z:.3f}\t0.0 1.0 0.0\t0.5 0.5" for x, y, z in verts]
    out += [f"IDX\t{q}" for q in idx]
    out += [""] + cmds
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    return str(path)


def _deck(tmp_path, anim: bool = False) -> str:
    """A 100 m deck at y 6 along x, 4 m wide, cut every 10 m."""
    v, t = [], []
    xs = np.arange(-50.0, 50.01, 10.0)
    for x in xs:
        v += [(float(x), 6.0, 0.0), (float(x), 6.0, 4.0)]
    for k in range(len(xs) - 1):
        a = 2 * k
        t += [(a, a + 3, a + 2), (a, a + 1, a + 3)]
    return _write(tmp_path / ("deck_a.obj" if anim else "deck.obj"), v, t, anim)


def _track(d_east: float):
    """The deck's track along its centreline z 2: flat at D 0 inside
    building A (x <= -40), flat at ``d_east`` inside building B (x >= 40),
    linear along the track between."""
    return (("track", ((-60.0, 2.0, 0.0), (-40.0, 2.0, 0.0),
                       (40.0, 2.0, d_east), (60.0, 2.0, d_east))),)


#: building B 0.4 m lower than building A (a 0.4 m step over 80 m: 0.5 %)
NODES = _track(-0.4)


def _ys(text: str) -> dict:
    out = {}
    for ln in text.splitlines():
        if ln.startswith("VT"):
            x, y, _z = (float(q) for q in ln.split()[1:4])
            out[round(x, 2)] = y
    return out


def test_field_is_exact_inside_each_node_and_straight_along_the_track():
    f = OW.Field(NODES)
    d = f.at(np.asarray([-50.0, -40.0, 0.0, 40.0, 50.0]), np.zeros(5))
    assert abs(d[0]) < 1e-9 and abs(d[1]) < 1e-9
    assert abs(d[3] + 0.4) < 1e-9 and abs(d[4] + 0.4) < 1e-9
    assert abs(d[2] + 0.2) < 1e-6          # the midpoint of two nodes
    gx, _gz = f.grad(np.asarray([0.0]), np.asarray([0.0]))
    assert abs(gx[0] + 0.4 / 80.0) < 1e-3
    # off the line a point takes its nearest station's D (no bow sideways)
    off = f.at(np.asarray([0.0, 0.0]), np.asarray([-30.0, 30.0]))
    assert np.allclose(off, -0.2, atol=1e-9)


def test_a_curving_track_is_linear_in_distance_along_it():
    """Owner 2026-11-17T23:33Z: the field is linear in distance ALONG the
    track between nodes, round a bend too (an L: 50 m east, 50 m north)."""
    f = OW.Field((("track", ((0.0, 0.0, 0.0), (50.0, 0.0, -1.0), (50.0, 50.0, -2.0))),))
    d = f.at(np.asarray([25.0, 50.0, 50.0]), np.asarray([0.0, 25.0, 50.0]))
    assert np.allclose(d, [-0.5, -1.5, -2.0], atol=1e-9)


def test_a_warped_deck_lands_on_both_buildings_within_a_centimetre(tmp_path):
    path = _deck(tmp_path)
    comps = tuple(range(len(obj8.solid_components(obj8.parse_obj8(path)))))
    res = OS.split_obj8(path, [OS.BodyCut(0, comps, warp=NODES)], "objects/deck.obj",
                        allow_single=True)
    assert len(res.files) == 1 and res.files[0].warped
    ys = _ys(res.files[0].text)
    assert abs(ys[-50.0] - 6.0) < 0.01 and abs(ys[-40.0] - 6.0) < 0.01
    assert abs(ys[50.0] - 5.6) < 0.01 and abs(ys[40.0] - 5.6) < 0.01
    assert 5.6 < ys[0.0] < 6.0
    # x and z never move
    assert sorted(ys) == [round(float(x), 2) for x in np.arange(-50.0, 50.01, 10.0)]


def test_no_warp_writes_the_same_bytes(tmp_path):
    path = _deck(tmp_path)
    comps = tuple(range(len(obj8.solid_components(obj8.parse_obj8(path)))))
    a = OS.split_obj8(path, [OS.BodyCut(0, comps, (1.0, 2.0, 3.0))], "objects/deck.obj",
                      allow_single=True)
    b = OS.split_obj8(path, [OS.BodyCut(0, comps, (1.0, 2.0, 3.0), warp=())],
                      "objects/deck.obj", allow_single=True)
    assert a.files[0].text == b.files[0].text and not a.files[0].warped
    assert a.files[0].resource == OS.body_resource_name("objects/deck.obj", 0, (1.0, 2.0, 3.0))


def test_the_file_name_follows_the_warp():
    n0 = OS.body_resource_name("objects/deck.obj", 0, (0.0, 0.0, 0.0))
    n1 = OS.body_resource_name("objects/deck.obj", 0, (0.0, 0.0, 0.0), warp=NODES)
    n2 = OS.body_resource_name("objects/deck.obj", 0, (0.0, 0.0, 0.0),
                               warp=_track(-0.3))
    assert len({n0, n1, n2}) == 3


def test_an_anim_body_is_refused(tmp_path):
    path = _deck(tmp_path, anim=True)
    comps = tuple(range(len(obj8.solid_components(obj8.parse_obj8(path)))))
    res = OS.split_obj8(path, [OS.BodyCut(0, comps, warp=NODES)], "objects/deck_a.obj",
                        allow_single=True)
    assert res.counts.get("warp_refused_anim") == 1
    assert all(not f.warped for f in res.files)


def _pier(tmp_path) -> str:
    """A 1 m square pier from y -10 to the deck soffit at y 6, at x 0."""
    ring = ((-0.5, 1.5), (0.5, 1.5), (0.5, 2.5), (-0.5, 2.5))
    v = [(x, y, z) for y in (-10.0, 6.0) for x, z in ring]
    t = [(0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return _write(tmp_path / "pier.obj", v, t)


def test_a_pier_foot_stretches_down_and_its_top_stays_with_the_deck(tmp_path):
    """Owner 2026-11-17T20:43Z: a floating pier foot is lowered (at most
    3 m, ``[deck] pier_foot_stretch_max_m``); the foot item lowers only
    the bottom band within reach of its point, and names the file."""
    path = _pier(tmp_path)
    comps = tuple(range(len(obj8.solid_components(obj8.parse_obj8(path)))))
    foot = ("foot", 0.0, 2.0, -9.99, 1.7)
    res = OS.split_obj8(path, [OS.BodyCut(0, comps, warp=NODES + (foot,))], "objects/pier.obj",
                        allow_single=True)
    got = [tuple(float(q) for q in ln.split()[1:4]) for ln in res.files[0].text.splitlines()
           if ln.startswith("VT")]
    src = [tuple(float(q) for q in ln.split()[1:4]) for ln in open(path,
        encoding="utf-8").read().splitlines()
           if ln.startswith("VT")]
    field = OW.Field(NODES)
    assert len(got) == len(src) == 8
    for (x, z, y), (x1, z1, y1) in zip(sorted((a, c, b) for a, b, c in src),
                                       sorted((a, c, b) for a, b, c in got), strict=True):
        want = y + float(field.at(np.asarray([x]), np.asarray([z]))[0]) - (1.7 if y < 0 else 0.0)
        assert (x1, z1) == (x, z) and abs(y1 - want) < 2e-3
    assert (OS.body_resource_name("objects/pier.obj", 0, (0.0, 0.0, 0.0), warp=NODES)
            != OS.body_resource_name("objects/pier.obj", 0, (0.0, 0.0, 0.0),
                                     warp=NODES + (foot,)))
    # a foot alone is still a warp; far from it nothing moves
    f = OW.Field((foot,))
    assert bool(f) and f.drop(np.asarray([10.0]), np.asarray([-10.0]), np.asarray([2.0]))[0] == 0.0


def test_the_centreline_follows_a_curving_deck_across_a_gap():
    """``deck_profile._centreline``: an L-shaped deck (100 m east, 80 m
    north) cut by a 20 m gap where a station stands is ONE line along it,
    and a side piece hanging off it is no part of it."""
    from auto_patch_v2.airport import deck_profile as DP
    from shapely.geometry import LineString, box
    from shapely.ops import unary_union
    leg = LineString([(0.0, 0.0), (100.0, 0.0), (100.0, 80.0)]).buffer(5.0)
    plan = unary_union([leg.difference(box(40.0, -10.0, 60.0, 10.0)),
                        box(70.0, -40.0, 76.0, -20.0)])          # the side piece
    line = DP._centreline(plan)
    assert 160.0 < line.length < 195.0
    c = np.asarray(line.coords)
    assert c[:, 1].min() > -6.0                                   # never into the side piece
    assert abs(c[0][1]) < 3.0 and abs(c[-1][0] - 100.0) < 3.0


def test_the_knots_hold_each_node_flat_in_order_along_the_track():
    """``deck_profile._knots``: flat over each node's stretch, in station
    order; two overlapping stretches of different D part at the middle."""
    from auto_patch_v2.airport import deck_profile as DP
    k = DP._knots([(100.0, 120.0, -1.0), (0.0, 10.0, 0.0), (115.0, 140.0, -2.0)], 0.05)
    st = [q[0] for q in k]
    assert st == sorted(st)
    assert k[0] == (0.0, 0.0) and k[1] == (10.0, 0.0)
    assert k[2] == (100.0, -1.0) and k[-1] == (140.0, -2.0)
    assert k[3][0] < k[4][0] and k[3][1] == -1.0 and k[4][1] == -2.0


def _bent(ground, *, length=400.0, d_a=0.0, d_b=0.0, radius=1000.0):
    """``deck_track_bend.bend`` over a straight track: node A flat over
    [0, 20] at ``d_a``, node B flat over [length - 20, length] at ``d_b``,
    a foot every 8 m between asking for ``ground(s)``."""
    from auto_patch_v2.airport import deck_track_bend as DB
    st = np.arange(0.0, length + 1e-9, 4.0)
    kn = [(0.0, d_a), (20.0, d_a), (length - 20.0, d_b), (length, d_b)]
    d = np.interp(st, [q[0] for q in kn], [q[1] for q in kn])
    feet = [(float(s), float(ground(s))) for s in np.arange(24.0, length - 20.0, 8.0)]
    out, rep = DB.bend(st, d, kn, feet, grade_max=0.035, radius_m=radius, stretch_m=3.0)
    return st, d, out, rep, feet


def _grades(st, d):
    return np.diff(d) / np.diff(st)


def test_the_track_bends_to_follow_gentle_ground_and_keeps_its_nodes():
    """Owner 2026-11-18T00:32Z (RULINGS 2026-11-17t (3)): between nodes the
    track follows the ground under it (a 1.5 m hump, 1 % flanks) and the
    nodes stay exactly where they were."""
    hump = lambda s: max(0.0, 1.5 - abs(s - 200.0) * 0.01)      # noqa: E731
    st, d, out, rep, feet = _bent(hump)
    assert rep["bent"] == 1 and rep["infeasible"] == 0
    at = np.interp([f[0] for f in feet], st, out)
    assert np.abs(at - np.asarray([f[1] for f in feet])).max() < 0.25
    node = (st <= 20.0) | (st >= 380.0)
    assert np.array_equal(out[node], d[node])


def test_the_bent_track_never_passes_the_rail_cap_and_curves_smoothly():
    """A 9 m fall over 60 m (15 %): the track keeps the capped grade, and
    its grade changes by at most 1/R per metre (a node reads grade 0)."""
    cliff = lambda s: 8.0 if s < 100.0 else (-1.0 if s > 160.0 else 8.0 - 0.15 * (s - 100.0))  # noqa: E731
    st, _d, out, rep, _feet = _bent(cliff, d_a=8.0, d_b=-1.0)
    assert rep["bent"] == 1
    g = _grades(st, out)
    assert np.abs(g).max() <= 0.035 + 1e-6
    dg = np.abs(np.diff(np.concatenate([[0.0], g, [0.0]])))
    run = np.concatenate([[2.0], np.full(len(g) - 1, 4.0), [2.0]])
    assert (dg <= run / 1000.0 + 1e-6).all()
    # past the cliff's foot the track still comes down the capped grade
    assert out[np.searchsorted(st, 160.0)] > -1.0 + 0.5


def test_no_feet_or_no_radius_keeps_the_straight_grade():
    from auto_patch_v2.airport import deck_track_bend as DB
    st = np.arange(0.0, 100.0 + 1e-9, 4.0)
    kn = [(0.0, 0.0), (10.0, 0.0), (90.0, -1.0), (100.0, -1.0)]
    d = np.interp(st, [q[0] for q in kn], [q[1] for q in kn])
    out, rep = DB.bend(st, d, kn, [], grade_max=0.035, radius_m=1000.0, stretch_m=3.0)
    assert np.array_equal(out, d) and rep["bent"] == 0
    # a stretch too short to curve at R takes a tighter radius (counted) ...
    kn2 = [(0.0, 0.0), (32.0, 0.0), (68.0, 0.35), (100.0, 0.35)]
    d2 = np.interp(st, [q[0] for q in kn2], [q[1] for q in kn2])
    out2, rep2 = DB.bend(st, d2, kn2, [(50.0, 3.0)], grade_max=0.035, radius_m=1000.0,
                         stretch_m=3.0)
    assert rep2["tight"] == 1 and rep2["bent"] == 1
    assert np.abs(np.diff(np.diff(out2) / 4.0)).max() <= 4.0 / 500.0 + 1e-6
    # ... and one too short for R/8 keeps its straight grade, counted
    kn3 = [(0.0, 0.0), (46.0, 0.0), (54.0, 0.25), (100.0, 0.25)]
    d3 = np.interp(st, [q[0] for q in kn3], [q[1] for q in kn3])
    out3, rep3 = DB.bend(st, d3, kn3, [(50.0, 3.0)], grade_max=0.035, radius_m=1000.0,
                         stretch_m=3.0)
    assert rep3["infeasible"] == 1 and np.array_equal(out3, d3)


# ── guideway spec 2026-12-17 rule D/E: a cut guideway span between stations ──

_LA0, _LO0 = 33.0, -112.0
_ML, _MO = 111132.0, 111320.0 * math.cos(math.radians(_LA0))


def _gw_part(pid, x0, x1, base_y, height):
    ring = [(_LA0 + y / _ML, _LO0 + x / _MO) for x, y in ((x0, -3), (x1, -3), (x1, 3), (x0, 3))]
    return NS(pid=pid, rings=[ring], box=None, base_y=base_y, height_m=height)


def _gw_pieces(zero_b):
    """Station A (x 0..40, zero 100), the span (x 40..240, its own seat
    101, authored 8..10 m up), station B (x 240..280, zero ``zero_b``):
    one anchor, one authored datum -- seated apart by the cut."""
    def pc(k, name, zero, part, cls="other"):
        body = NS(body_class=cls, merged_into=None, anchor=NS(reason=""), band=None,
                  seat=NS(applied=False))
        return DP._Piece((k, 0), "unit:1", name, zero, [part], True, True, body, NS(),
                         datum=(_LA0, _LO0, 0.0))
    return [pc(0, "station_a.obj", 100.0, _gw_part(1, 0, 40, 0.0, 12.0)),
            pc(1, "span.obj", 101.0, _gw_part(2, 40, 240, 8.0, 2.0)),
            pc(2, "station_b.obj", zero_b, _gw_part(3, 240, 280, 0.0, 12.0))]


def _gw_law():
    return DP._WarpLaw(0.035, 0.5, 2.0, 0.05, 0.05, 3.0, 0.0, 0.0)


def _gw_spans():
    return [("guideway:g2", frozenset({2}), (frozenset({1}), frozenset({3})))]


def test_a_guideway_span_reads_one_node_at_each_station_seat():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps = _gw_pieces(102.0)
    (gid, ks, nodes, riders, z0), = guideway_groups(ps, _gw_spans(), local_metres(_LA0, _LO0),
                                                     _gw_law(), set())
    assert ks == [1] and z0 == 101.0 and riders == []
    assert sorted(round(d, 3) for d, _g, _c in nodes) == [-1.0, 1.0]
    assert sorted(c for _d, _g, c in nodes) == [0, 2]


def test_the_span_meets_both_stations_on_a_grade_under_the_rail_cap():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps, law = _gw_pieces(102.0), _gw_law()
    xy = local_metres(_LA0, _LO0)
    (_gid, ks, nodes, _r, _z0), = guideway_groups(ps, _gw_spans(), xy, law, set())
    track = DP._track(nodes, ps, ks, xy, law)
    # each end meets its station's seat (the field is exact inside a node)
    assert abs(track[0, 2] - (-1.0)) <= 0.05 and abs(track[-1, 2] - 1.0) <= 0.05
    assert DP._grade(track) <= law.grade_max


def test_a_span_steeper_than_the_rail_cap_is_refused_and_listed():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps, law = _gw_pieces(110.0), _gw_law()
    xy = local_metres(_LA0, _LO0)
    (gid, ks, nodes, riders, z0), = guideway_groups(ps, _gw_spans(), xy, law, set())
    counts, table = {}, []
    ctx = DP._Pass([], ps, xy, None, None, counts, table, set())
    DP._warp_group(ctx, gid, ks, nodes, riders, [], z0, law)
    (row,) = table
    assert row["refused"] == "grade" and counts == {"warp_refused_grade": 1}
    assert sorted(d for d, _n in row["nodes"]) == [-1.0, 9.0]      # the end steps, listed


def test_a_guideway_span_steeper_than_the_rail_cap_tilts_to_its_stations_and_is_listed(
        monkeypatch):
    # RULINGS 2026-12-17b AMENDED (owner 2026-12-18T07:01Z: "we should allow
    # the steeper grade"): a guideway span (to_ground) meets both stations
    # whatever the grade; any other deck over the cap is still refused
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    monkeypatch.setattr(DP, "_has_anim", lambda m: False)
    monkeypatch.setattr(DP, "named_body", lambda m, b, **k: k)
    ps, law = _gw_pieces(110.0), _gw_law()
    xy = local_metres(_LA0, _LO0)
    (gid, ks, nodes, riders, z0), = guideway_groups(ps, _gw_spans(), xy, law, set())
    counts, table = {}, []
    splits = [_Rec(_LA0, _LO0, 0.0, (None,)) for _ in range(3)]
    ctx = DP._Pass(splits, ps, xy, lambda x, y: (_LA0 + y / _ML, _LO0 + x / _MO),
                   None, counts, table, set())
    assert DP._rail_span(ps, ks, xy)
    DP._warp_group(ctx, gid, ks, nodes, riders, [], z0, law, to_ground=True,
                   over_cap=DP._rail_span(ps, ks, xy))
    (row,) = table
    assert "refused" not in row and row["over_cap"] and row["grade"] > law.grade_max
    assert counts["warp_guideway_over_cap"] == 1 and counts["deck_warp_groups"] == 1
    track = dict(splits[1].bodies[0]["warp"])["track"]
    assert abs(track[0][2] - (-1.0)) <= 0.05 and abs(track[-1][2] - 9.0) <= 0.05


def test_a_guideway_span_of_building_bodies_keeps_the_rail_cap(monkeypatch):
    # master ruling 2026-12-18 (lane lhecarail2): the over-cap tilt is for
    # RAIL members only; a span whose plan is mostly building bodies (a
    # terminal wing the link law read as a guideway) is refused over the cap
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    monkeypatch.setattr(DP, "_has_anim", lambda m: False)
    monkeypatch.setattr(DP, "named_body", lambda m, b, **k: k)
    ps, law = _gw_pieces(110.0), _gw_law()
    ps[1] = dataclasses.replace(ps[1], body=NS(**{**vars(ps[1].body), "body_class": "building"}))
    xy = local_metres(_LA0, _LO0)
    (gid, ks, nodes, riders, z0), = guideway_groups(ps, _gw_spans(), xy, law, set())
    assert not DP._rail_span(ps, ks, xy)
    counts, table = {}, []
    splits = [_Rec(_LA0, _LO0, 0.0, (None,)) for _ in range(3)]
    ctx = DP._Pass(splits, ps, xy, lambda x, y: (_LA0 + y / _ML, _LO0 + x / _MO),
                   None, counts, table, set())
    DP._warp_group(ctx, gid, ks, nodes, riders, [], z0, law, to_ground=True,
                   over_cap=DP._rail_span(ps, ks, xy))
    (row,) = table
    assert row["refused"] == "grade" and "over_cap" not in row
    assert counts == {"warp_refused_grade": 1}


@dataclasses.dataclass(frozen=True)
class _Rec:
    lat: float
    lon: float
    heading: float
    bodies: tuple


def test_a_guideway_span_keeps_its_tilt_and_its_piers_reach_the_ground(monkeypatch):
    # owner 2026-12-18T02:07Z: "Keep the tilt and grade, extend the piers to
    # reach the ground if needed": a guideway span's foot 11 m over the
    # ground stretches the whole way (past pier_foot_stretch_max_m 3.0),
    # the span is warped, nothing is left floating
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    monkeypatch.setattr(DP, "_has_anim", lambda m: False)
    monkeypatch.setattr(DP, "named_body", lambda m, b, **k: k)
    ps, law = _gw_pieces(102.0), _gw_law()
    foot = (_LA0, _LO0 + 140.0 / _MO, -10.0)        # mid-span, authored 10 m under
    ps[1] = dataclasses.replace(ps[1], body=NS(**{**vars(ps[1].body), "feet": (foot,)}))
    xy = local_metres(_LA0, _LO0)
    (gid, ks, nodes, riders, z0), = guideway_groups(ps, _gw_spans(), xy, law, set())
    counts, table = {}, []
    splits = [_Rec(_LA0, _LO0, 0.0, (None,)) for _ in range(3)]
    ctx = DP._Pass(splits, ps, xy, lambda x, y: (_LA0 + y / _ML, _LO0 + x / _MO),
                   lambda la, lo: 80.0, counts, table, set())
    DP._warp_group(ctx, gid, ks, nodes, riders, [], z0, law, to_ground=True)
    (row,) = table
    assert "refused" not in row and row["feet_floating"] == []
    assert row["feet_extended"]["over_cap"] == 1 and row["feet_extended"]["longest"][0] > 10.0
    foot_items = [t for t in splits[1].bodies[0]["warp"] if t[0] == "foot"]
    assert len(foot_items) == 1 and foot_items[0][-1] > 10.0
    # any other deck keeps the cap: the same foot is lowered 3 m and listed
    counts, table = {}, []
    ctx = DP._Pass(splits, ps, xy, lambda x, y: (_LA0 + y / _ML, _LO0 + x / _MO),
                   lambda la, lo: 80.0, counts, table, set())
    DP._warp_group(ctx, gid, ks, nodes, riders, [], z0, law)
    assert len(table[0]["feet_floating"]) == 1 and "feet_extended" not in table[0]


def test_a_station_of_another_anchor_gives_the_span_no_node():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps = _gw_pieces(102.0)
    ps[2] = dataclasses.replace(ps[2], datum=(_LA0 + 0.001, _LO0, 0.0))
    (_gid, _ks, nodes, _r, _z0), = guideway_groups(ps, _gw_spans(), local_metres(_LA0, _LO0),
                                                    _gw_law(), set())
    assert [c for _d, _g, c in nodes] == [0]       # warp_decks lists it: refused "nodes"


def test_18f_on_a_level_built_pack_another_anchor_gives_the_end_node():
    # RULINGS 2026-12-18f (owner 2026-12-18T17:44Z "Yes"): on a pack drawn
    # for a level airport the heights of different anchors are exact to
    # each other -- the far station of another anchor gives its node
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps = _gw_pieces(102.0)
    ps[2] = dataclasses.replace(ps[2], frame="unit:2", datum=(_LA0 + 0.001, _LO0, 0.0))
    (_gid, _ks, nodes, _r, _z0), = guideway_groups(ps, _gw_spans(), local_metres(_LA0, _LO0),
                                                    _gw_law(), set(), level=True)
    assert sorted((round(d, 3), c) for d, _g, c in nodes) == [(-1.0, 0), (1.0, 2)]


def test_18f_an_end_with_no_node_takes_the_seat_of_another_anchor_it_runs_into():
    # the span runs into a terminal of another unit that its far end group
    # does not hold (the verdict names a stub there): on a level-built pack
    # that terminal gives the far node; on any other pack the span is held
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps = _gw_pieces(105.0)
    ps[2] = dataclasses.replace(ps[2], frame="unit:2")
    spans = [("guideway:g2", frozenset({2}), (frozenset({1}), frozenset({99})))]
    xy = local_metres(_LA0, _LO0)
    (_gid, _ks, nodes, _r, _z0), = guideway_groups(ps, spans, xy, _gw_law(), set())
    assert [c for _d, _g, c in nodes] == [0]
    (_gid, _ks, nodes, _r, _z0), = guideway_groups(ps, spans, xy, _gw_law(), set(), level=True)
    assert sorted((round(d, 3), c) for d, _g, c in nodes) == [(-1.0, 0), (4.0, 2)]


def test_18f_a_guideway_verdict_carries_the_level_built_stamp():
    from auto_patch_v2.airport.footprint_connector import ConnectorVerdict
    v = ConnectorVerdict((1, 2), "", 40.0, "g1", "g3", 1.0, 0.0, False, False, False,
                         guideway=True, level_built=True)
    back = ConnectorVerdict.from_dict(v.to_dict())
    assert back == v and back.level_built
    assert not ConnectorVerdict.from_dict({k: x for k, x in v.to_dict().items()
                                           if k != "level_built"}).level_built


# ── guideway misses spec 2026-12-17 rule J: one node per station; a line
# with one station is held; an end read by its first part's group ──────

def test_j_two_seats_at_one_station_give_one_node():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps = _gw_pieces(102.0)
    body = NS(body_class="other", merged_into=None, anchor=NS(reason=""), band=None,
              seat=NS(applied=False))
    ps.append(DP._Piece((3, 0), "unit:1", "station_a2.obj", 100.253,
                        [_gw_part(4, 36, 40, 0.0, 12.0)], True, True, body, NS(),
                        datum=(_LA0, _LO0, 0.0)))
    spans = [("guideway:g2", frozenset({2}), (frozenset({1, 4}), frozenset({3})))]
    (_gid, _ks, nodes, _r, _z0), = guideway_groups(ps, spans, local_metres(_LA0, _LO0),
                                                    _gw_law(), set())
    assert sorted(round(d, 3) for d, _g, _c in nodes) == [-1.0, 1.0]   # not 4 m apart twice


def test_j_a_line_with_one_station_is_held_at_its_displacement():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps, law = _gw_pieces(102.0), _gw_law()
    ps[2] = dataclasses.replace(ps[2], datum=(_LA0 + 0.001, _LO0, 0.0))
    xy = local_metres(_LA0, _LO0)
    (_gid, ks, nodes, _r, _z0), = guideway_groups(ps, _gw_spans(), xy, law, set())
    track = DP._track(nodes, ps, ks, xy, law)
    assert len(nodes) == 1 and np.allclose(track[:, 2], -1.0)   # rigid at station A


def test_j_an_end_is_read_by_the_group_holding_its_first_part():
    # a line node parted out by the object stage is renumbered; the span's
    # end still names it by its first part (outline_groups)
    from auto_patch_v2.airport.connector_warp import guideway_spans
    from auto_patch_v2.airport.footprint_connector import ConnectorVerdict
    v = ConnectorVerdict((2,), "", 200.0, "g10", "g3", 0.0, 0.0, False, False, False,
                         guideway=True)
    plan = NS(connectors=(v,))
    groups = {2: 50, 10: 77, 11: 77, 3: 3}
    ((name, span, ends),) = guideway_spans(plan, groups)
    assert span == {2} and ends == (frozenset({10, 11}), frozenset({3}))


def test_j_a_region_meeting_four_stations_is_one_span_with_every_end():
    # HECA (#2447): one link region touching four cores is cut once per
    # pair, all into ONE group; the span keeps every station the verdicts
    # name, never the first pair's alone (rule J: one node per station)
    from auto_patch_v2.airport.connector_warp import guideway_spans
    from auto_patch_v2.airport.footprint_connector import ConnectorVerdict

    def v(a, b):
        return ConnectorVerdict((2,), "", 200.0, a, b, 0.0, 0.0, False, False, False,
                                guideway=True)
    plan = NS(connectors=(v("g10", "g3"), v("g10", "g5"), v("g3", "g5"), v("g5", "g7")))
    groups = {2: 50, 10: 10, 3: 3, 5: 5, 7: 7}
    ((name, span, ends),) = guideway_spans(plan, groups)
    assert name == "guideway:g50" and span == {2}
    assert ends == (frozenset({10}), frozenset({3}), frozenset({5}), frozenset({7}))


# ── rule J/K: a span with no node of its own is held with its LINE, else at
# its unit's authored zero -- never on its own ground ────────────────────

def test_jk_spans_meeting_at_one_end_group_are_one_line():
    from auto_patch_v2.airport.connector_warp import guideway_lines
    a, b, c = frozenset({1}), frozenset({3}), frozenset({9})
    spans = [("g2", frozenset({2}), (a, b)), ("g4", frozenset({4}), (b, frozenset())),
             ("g8", frozenset({8}), (c, frozenset()))]
    ln = guideway_lines(spans)
    assert ln[0] == ln[1] != ln[2]


def _held(monkeypatch, ps, spans, surface):
    from auto_patch_v2.airport.touch_graph import local_metres
    got = []
    monkeypatch.setattr(DP, "_warp_group", lambda ctx, gid, ks, nodes, *a, **k: (
        got.append((gid, [round(d, 3) for d, _g, _c in nodes])),
        ctx.table.append({"group": gid})))
    ctx = DP._Pass([], ps, local_metres(_LA0, _LO0), None, surface, {}, [], set())
    DP._guideways(ctx, spans, set(), _gw_law())
    return got, ctx.table


def test_jk_a_span_without_a_node_is_held_at_its_lines_node(monkeypatch):
    ps = _gw_pieces(102.0)
    ps[2] = dataclasses.replace(ps[2], datum=(_LA0 + 0.001, _LO0, 0.0))  # B gives no node
    body = NS(body_class="other", merged_into=None, anchor=NS(reason=""), band=None,
              seat=NS(applied=False))
    ps.append(DP._Piece((3, 0), "unit:1", "span2.obj", 107.0,
                        [_gw_part(5, -200, -10, 8.0, 2.0)], True, True, body, NS(),
                        datum=(_LA0, _LO0, 0.0)))
    spans = [("guideway:g2", frozenset({2}), (frozenset({1}), frozenset({3}))),
             ("guideway:g5", frozenset({5}), (frozenset({1}), frozenset({77})))]
    got, table = _held(monkeypatch, ps, spans, None)
    # span 2 meets station A (-1); span 5 meets no seat but shares A: one line
    assert got == [("unit:1|guideway:g2", [-1.0]), ("unit:1|guideway:g5", [-1.0])]
    assert table[0]["held"] == "one node" and table[1]["held"] == "line"


def test_jk_a_line_with_no_node_is_held_at_its_authored_zero(monkeypatch):
    ps = _gw_pieces(102.0)
    spans = [("guideway:g2", frozenset({2}), (frozenset({77}), frozenset({78})))]
    got, table = _held(monkeypatch, ps, spans, lambda la, lo: 95.0)
    # the unit's authored zero is 95 + 0 (agl): the span (zero 101) drops 6
    assert got == [("unit:1|guideway:g2", [-6.0])] and table[0]["held"] == "authored"
    got, table = _held(monkeypatch, ps, spans, None)
    assert got == [] and table[0]["refused"] == "nodes"


# ── #2447: a station G4 wrote (``written_pieces``) is read, never moved ──

def test_a_station_g4_wrote_gives_its_node_and_is_never_a_span_body():
    from auto_patch_v2.airport.connector_warp import guideway_groups
    from auto_patch_v2.airport.touch_graph import local_metres
    ps = _gw_pieces(102.0)
    ps[2] = dataclasses.replace(ps[2], key=(-1, 0))      # station B: a row G4 wrote
    spans = [("guideway:g2", frozenset({2, 3}), (frozenset({1}), frozenset({3})))]
    (gid, ks, nodes, riders, z0), = guideway_groups(ps, spans, local_metres(_LA0, _LO0),
                                                     _gw_law(), set())
    assert ks == [1] and riders == []
    assert sorted(round(d, 3) for d, _g, _c in nodes) == [-1.0, 1.0]


def test_written_pieces_read_every_row_g4_wrote_at_its_written_zero():
    from auto_patch_v2.airport import written_pieces as WP
    parts = [NS(pid=7, comp=0, height_m=12.0, line=False, rings=[], base_y=0.0),
             NS(pid=8, comp=1, height_m=1.0, line=False, rings=[], base_y=0.0)]
    m = NS(id="dsf:obj5", resource="Airport/station.obj", parts=parts)
    u = NS(id="unit:1", anchor=(_LA0, _LO0), agl_m=0.0, members=(m,))
    seat = NS(placement=NS(index=5), bodies=(NS(components=(0, 1), surface_z=90.5, y_zero=0.0),))
    cut = NS(placement=NS(index=5), bodies=(NS(components=(1,), surface_z=None, y_zero=0.0),))
    rows = WP.seats(NS(units=(u,)), NS(frames=(seat,), splits=(cut,)))
    assert [(r[2], [p.pid for p in r[3]]) for r in rows] == [(90.5, [7, 8])]
    (pc,) = WP.pieces(rows, 2.0)
    assert pc.key == (-1, 0) and pc.zero == 90.5 and pc.walled and pc.frame == "unit:1"
    assert WP.seats(NS(units=(u,)), None) == ()
