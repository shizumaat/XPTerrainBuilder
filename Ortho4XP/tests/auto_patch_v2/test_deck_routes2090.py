"""l2090d twins (#2090; RULINGS 2026-11-14f (1)): a pack deck whose route the
load's feed box missed has it read at the pack stage (``airport/deck_routes``),
and a deck no mapped route crosses is read along its own axis when a mapped
way stands a lawful clearance under both its ends (``airport/bridge_axis``).
Synthetic frames in metres."""
from __future__ import annotations

import types

import numpy as np
from auto_patch_v2.airport import bridge_axis as BA
from auto_patch_v2.airport import bridge_witness as BW
from auto_patch_v2.law import Law
from shapely.geometry import Polygon
from shapely.geometry import box as _box

LAW = Law.for_airport("")


def _way(i, pts, **tags):
    return types.SimpleNamespace(id=i, points=tuple(pts), tags=dict(tags))


def _slab(poly: Polygon, z: float) -> np.ndarray:
    c = list(poly.exterior.coords)[:-1]
    return np.array([[(*c[0], z), (*c[k], z), (*c[k + 1], z)] for k in range(1, len(c) - 1)])


# a 60 x 12 m deck along x over a motorway crossing at x = 0 on the skew
DECK = _box(-30.0, -6.0, 30.0, 6.0)
MOTORWAY = _way(7, [(-20.0, -40.0), (20.0, 40.0)], highway="motorway")


def _embankment(xs, ys):
    """Ground 7 m up at both deck ends, 0 at the motorway under the span."""
    return 7.0 * np.minimum(np.abs(np.asarray(xs, float)) / 25.0, 1.0)


def test_an_unmapped_deck_over_a_way_on_its_embankment_holds_along_its_axis():
    up = _slab(DECK, 7.5)
    w = BW.deck_witness(DECK, up, up, [MOTORWAY], LAW, ground=_embankment)
    assert w.failed == "", w.failed
    assert w.route.ways == () and w.span.startswith("axis way 7")
    assert abs(abs(w.route.end_a[0]) - 30.0) < 1e-6 and abs(abs(w.route.end_b[0]) - 30.0) < 1e-6
    assert BW.any_route([DECK], [MOTORWAY], LAW, _embankment)
    assert not BW.any_route([DECK], [MOTORWAY], LAW)          # no ground: no span read


def test_an_unmapped_deck_on_level_ground_or_over_nothing_keeps_w1s_failure():
    up = _slab(DECK, 0.5)
    level = BW.deck_witness(DECK, up, up, [MOTORWAY], LAW,
                            ground=lambda xs, ys: np.zeros(len(xs)))
    assert level.route is None and level.failed.startswith("W1 route")
    nothing = BW.deck_witness(DECK, up, up, [], LAW, ground=_embankment)
    assert nothing.route is None and nothing.failed.startswith(BW.NO_ROUTE)
    assert not BW.any_route([DECK], [], LAW, _embankment)


def test_the_axis_span_needs_the_clearance_under_both_ends():
    r = BA.axis_route(DECK, LAW)
    st = BW._stations(r.path, r.s_a, r.s_b, 5.0)
    bar = float(LAW.tables.structures.bridge.clearance_minimum_m)

    def one_end_low(xs, ys):
        g = _embankment(xs, ys)
        return np.where(np.asarray(xs) < -20.0, bar - 0.5, g)
    assert BA.axis_span(r, st, [MOTORWAY], LAW, _embankment).startswith("way 7")
    assert BA.axis_span(r, st, [MOTORWAY], LAW, one_end_low) == ""
