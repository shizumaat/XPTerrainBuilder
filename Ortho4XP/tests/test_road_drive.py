"""The drive check (``tools/harness/road_drive.py``): every mapped road, over our ground and
the models, on synthetic roads."""
import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "harness"))

import road_drive as RD  # noqa: E402

FR = RD.GL.DS.Frame(10.0, 20.0)

def _way(n, x0, x1, y=0.0, bridge=False):
    x = np.arange(x0, x1, RD.SAMPLE_M)
    return RD.Way(n, "primary", bridge, np.c_[x, np.full(len(x), y)])

def _read(ground, faces, *ways):
    world = SimpleNamespace(p=SimpleNamespace(fr=FR), ground=lambda q: ground(q[:, 0]),
                            over=lambda q: [faces(x) for x in q[:, 0].tolist()])
    return [(r["what"], round(float(FR.enter(r["lat"], r["lon"])[0])), r["much"])
            for r in RD.read(world, ways)]

def _valley(x):
    return np.where((x > 99) & (x < 161), 94.0, 100.0)

@pytest.mark.parametrize("name, deck, want", [
    ("a deck level with both banks", 100.0, []),
    ("a deck 1.2 m over them", 101.2, [("step", 98, 1.2), ("step", 160, -1.2)]),
    ("a kerb under the bar", 100.3, []),
])
def test_a_road_is_driven_over_the_bridge_and_its_ends_are_read(name, deck, want):
    def over(x):
        return [(deck, "deck.obj")] if 99 < x < 161 else []
    assert sorted(_read(_valley, over, _way(1, 0, 260))) == sorted(want), name

def test_a_way_goes_on_in_the_next_and_the_step_between_them_is_read():
    def over(x):
        return [(101.0, "deck.obj")] if 99 < x < 161 else []
    got = _read(_valley, over, _way(1, 0, 100), _way(2, 100, 160, bridge=True), _way(3, 160, 260))
    assert [q[0] for q in got] == ["step", "step"] and {q[2] for q in got} == {1.0, -1.0}
    # (a way beside it, and one that comes back, are not the way on)
    assert RD.onward([_way(1, 0, 100), _way(2, 100, 160, 5.0)]) == [None, None]

@pytest.mark.parametrize("deck, want", [(104.0, []), (103.0, [("low", 3.0)])])
def test_the_room_under_a_bridge(deck, want):
    got = _read(lambda x: np.full(len(x), 100.0),
                lambda x: [(deck, "deck.obj")] if 50 < x < 60 else [], _way(1, 0, 120))
    assert [(w, m) for w, _x, m in got] == want

def test_the_lip_of_a_deck_is_a_step_and_no_low_bridge():
    """KDFW 32.883396,-97.041092: the deck of a bridge began 0.45 m over the road before it,
    which came up to it under the deck: read as 0.45 m of headroom."""
    got = _read(lambda x: np.clip(99.0 + 0.1 * (x - 50), 99.0, 100.0),
                lambda x: [(100.0, "deck.obj")] if 51 < x else [], _way(1, 0, 120))
    assert got == [("step", 50, 1.0)]


def test_a_slope_a_car_does_not_take_and_ground_over_the_road():
    steep = _read(lambda x: 100.0 + 0.15 * np.clip(x - 40, 0, 40), lambda _x: [], _way(1, 0, 120))
    assert [q[0] for q in steep] == ["steep"] and steep[0][2] == 0.15
    # (the deck our ground lies over is not driven on)
    assert [q.on for q in RD.surfaces(100.0, [(99.0, "deck.obj"), (99.9, "shade.obj")])] == [
        "shade.obj", "ground"]

def test_what_is_new_against_an_earlier_reading():
    def row(what, x):
        la, lo = FR.leave(x, 0.0)
        return {"what": what, "lat": float(la), "lon": float(lo)}
    base = [row("step", 0), row("low", 200)]
    rows = [row("step", 10), row("step", 100), row("steep", 200)]
    assert RD.new_ones(rows, base, FR) == rows[1:]
    assert RD.new_ones(base, rows, FR) == base[1:]
