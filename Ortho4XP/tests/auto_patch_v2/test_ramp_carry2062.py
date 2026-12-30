"""#2062 spec R4 / R5: the front wall (C), the one lateral fit (C′ + F), a
stop carried over a ramp only by a deck with a bridge read (E′1), the kept
stack over the floor (E′2, E′4, E′5) and the airside run-out of its road
(master ruling 2026-11-15).  Synthetic: no pack, no airport."""
from __future__ import annotations

import types

import numpy as np
import pytest
from auto_patch_v2.law import Law
from auto_patch_v2.planar.front_band import _fit_halves as fit_halves
from auto_patch_v2.planar.front_band import halves_fn
from auto_patch_v2.planar.ramp_carry import carry_of
from shapely.geometry import LineString, Polygon, box

LAW = Law.for_airport("")
BR = LAW.tables.structures.bridge


# ── C: the front wall ───────────────────────────────────────────────────

def _wall(x0, x1, y0, y1, zz=0.0):
    v = [(x0, y0, zz), (x1, y0, zz), (x1, y1, zz), (x0, y1, zz)]
    return v, [(0, 1, 2), (0, 2, 3)]


def _geometry(*quads):
    vs, ts = [], []
    for v, t in quads:
        k = len(vs)
        vs += v
        ts += [tuple(k + i for i in tri) for tri in t]
    return types.SimpleNamespace(vertices=np.array(vs, float), solid=np.array(ts, int))


def test_the_front_wall_is_the_full_height_wings_never_the_lintel_or_the_back_plug():
    from auto_patch_v2.airport.entrance_front import front_of
    o = types.SimpleNamespace(xy=(0.0, 0.0), heading_deg=0.0)
    g = _geometry(_wall(-30, -5, -6, 0), _wall(5, 30, -6, 0), _wall(-5, 5, -1, 0),
                  _wall(-5, 5, -6, 0, zz=3.0))
    into = (0.0, -1.0)
    w, _ends = front_of(o, g, (0.0, 0.0), into, 10.0, LAW, ((-5.0, 0.0), (5.0, 0.0)), -6.0, 0.0)
    assert w == pytest.approx(60.0, abs=1.0)
    g2 = _geometry(_wall(-30, -10, -6, 0), _wall(-1, 0, -6, 0), _wall(9, 30, -6, 0))
    w2, _e = front_of(o, g2, (-5.0, 0.0), into, 10.0, LAW, ((-10.0, 0.0), (-1.0, 0.0)),
                      -6.0, 0.0, others=[((0.0, 0.0), (9.0, 0.0))])
    assert w2 == pytest.approx(60.0, abs=1.0)


# ── C′ + F: the one lateral fit ─────────────────────────────────────────

AXIS = LineString([(0.0, 0.0), (0.0, -100.0)])        # mouth first, running south


def _axis_fn(s):
    return (0.0, -s)


RIM, GAP, GRID, SPACING = 1.6, 0.6, 0.5, 12.0
SS = [0.0, 5.0, 12.0, 24.0, 36.0, 48.0, 60.0]


def _ring(hfn):
    left = [(hfn(s)[0] + RIM, -s) for s in SS]
    right = [(-(hfn(s)[1] + RIM), -s) for s in SS]
    return Polygon(left + right[::-1])


def _fit(stops, target=(15.0, 15.0), minimum=(5.0, 5.0)):
    """The fit on a ring offset ``half + RIM`` each side (left = +x)."""
    def hit_of(pr):
        return next((r for p, r in stops if p.distance(pr) < GAP - 1e-9), None)

    def part_of(ref, pr):
        return next(p for p, r in stops if r == ref).intersection(pr.buffer(GAP))
    return fit_halves(SS, lambda s: target, lambda s: minimum, _ring, hit_of, part_of,
                      _axis_fn, AXIS, RIM, GAP, GRID, SPACING, (8.0, 8.0))


def test_no_stop_in_reach_leaves_the_targets():
    table, notes = _fit([(box(40, -60, 50, -20), "far")])
    assert all(table[s] == (15.0, 15.0) for s in SS) and notes == []


def test_a_stop_inside_the_stand_off_cuts_its_side_only_and_clears():
    stops = [(box(16.0, -40.0, 30.0, -20.0), "apron")]
    table, notes = _fit(stops)
    assert 5.0 <= table[24.0][0] < 15.0 and table[24.0][1] == 15.0
    assert table[60.0] == (15.0, 15.0)
    assert stops[0][0].distance(_ring(halves_fn(table))) >= GAP - 1e-9
    assert notes and "left side" in notes[0]


def test_a_stop_across_the_floor_is_left_to_the_clip_loop():
    table, notes = _fit([(box(6.0, -40.0, 30.0, -20.0), "road")])
    assert all(table[s] == (15.0, 15.0) for s in SS)
    assert "across the floor" in notes[-1]


def test_the_halves_table_is_exact_at_stations_and_linear_between():
    fn = halves_fn({0.0: (10.0, 10.0), 10.0: (20.0, 0.0)})
    assert fn(0.0) == (10.0, 10.0) and fn(5.0) == pytest.approx((15.0, 5.0))
    assert fn(-1.0) == (10.0, 10.0) and fn(30.0) == (20.0, 0.0)


# ── E′1: carried only by a deck with a bridge read and the clearance ───

class _Reads:
    def __init__(self, tops):
        self.tops = tops

    def top(self, oid):
        return self.tops.get(oid)


DECK = box(-20.0, -31.0, 20.0, -14.0)
ROAD = box(-4.0, -40.0, 4.0, -5.0)
IVALS = [("D", 14.0, 31.0, DECK, 33.6)]


def _carry(tops, floor=25.14):
    probe = box(-16.0, -31.0, 16.0, -14.0)       # the corridor's part under the deck
    return carry_of("road", probe, [(ROAD, "road")], IVALS, GAP,
                    lambda s0, s1: floor, float(BR.clearance_m), _Reads(tops))


def test_a_stop_is_carried_only_by_a_deck_with_a_bridge_read_and_the_clearance():
    clearance = float(BR.clearance_m)
    assert _carry({"D": 25.14 + clearance + 0.01}) == (("D",), "")
    by, why = _carry({"D": 25.14 + clearance - 0.1})
    assert by == () and "deck_too_low" in why
    by, why = _carry({})
    assert by == () and "deck_without_bridge_read" in why
    far = carry_of("road", box(-16.0, -60.0, 16.0, -45.0), [(ROAD, "road")], IVALS, GAP,
                   lambda s0, s1: 0.0, clearance, _Reads({"D": 99.0}))
    assert far == ((), "")


# ── E′2 / E′4 / E′5: the kept stack over the floor ─────────────────────


# ── the airside run-out ──────────────────────────────────────────────


def test_the_driven_layer_is_read_never_the_underside_or_a_far_plane():
    from auto_patch_v2.geom.plate_heights import driven_y_at
    sq = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)], [(0.0, 0.0), (10.0, 10.0), (0.0, 10.0)]

    def layer(y):
        return [[(x, yy, y) for x, yy in t] for t in sq]
    plate = np.asarray(layer(-1.0) + layer(-0.3) + layer(0.5), float)
    got = driven_y_at(plate, [5.0], [5.0], -0.3, 0.0)
    assert got[0] == pytest.approx(-0.3)
    # a steep face read off its edge lands metres off the top: no driven layer
    wall = np.asarray([[(10.0, 0.0, -6.0), (10.0, 10.0, -6.0), (10.1, 5.0, 0.5)]], float)
    assert np.isnan(driven_y_at(wall, [14.0], [5.0], -0.3, 5.0)[0])


def test_a_hard_deck_bridge_seated_at_both_end_lines_is_a_bridge_read():
    """RULINGS 2026-12-18a (KPHX taxiway bridges): a map hard-deck bridge
    (``DeckBridge``) with both seat lines carries a stop at its deck top;
    one with a single seat line has no bridge read."""
    from auto_patch_v2.planar.ramp_carry import DeckReads
    ap = types.SimpleNamespace(deck_stacks=(), kept_candidates=())
    objs = [types.SimpleNamespace(id="o1"), types.SimpleNamespace(id="o2")]
    both = types.SimpleNamespace(object_id="o1", seats_a=((0.0, 0.0),), seats_b=((9.0, 0.0),),
                                 deck_z=12.5)
    one = types.SimpleNamespace(object_id="o2", seats_a=((0.0, 0.0),), seats_b=(), deck_z=9.0)
    r = DeckReads(ap, objs, (both, one))
    assert r.top("o1") == pytest.approx(12.5) and r.stack("o1") is None
    assert r.top("o2") is None
    assert DeckReads(ap, objs).top("o1") is None
    ivals = [("o1", 0.0, 10.0, box(-1, -1, 1, 1), 0.0)]
    stops = [(box(-0.5, -0.5, 0.5, 0.5), "r")]
    ids, note = carry_of("r", box(-0.4, -0.4, 0.4, 0.4), stops, ivals, 0.5,
                         lambda s0, s1: 5.0, float(BR.clearance_m), r)
    assert ids == ("o1",) and note == ""
