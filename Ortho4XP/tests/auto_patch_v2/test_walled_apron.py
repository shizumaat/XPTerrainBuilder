"""RULINGS 2026-12-09n (owner choice B, lane lldspB): the wall-enclosed
apron -- its pocket (``airport/walled_apron``), the pre-solve gate, the
cut (``planar/walled_cut``) and the rise between the stages
(``constraints/walled_apron_rise``).  Headless, synthetic."""
from __future__ import annotations

import types

import numpy as np
import pytest
from auto_patch_v2.airport import walled_apron as wa_mod
from auto_patch_v2.constraints import walled_apron_rise as rise_mod
from auto_patch_v2.law import Law
from shapely.geometry import Polygon, box


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _part(pid, base, height, poly):
    return (types.SimpleNamespace(pid=pid, base_y=base, height_m=height,
                                  area_m2=poly.area), poly)


# an L-shaped wall (S and E sides, 4 m thick) with its walkway top at the
# door (y 3.2 over a door line at 3.25), a terminal part at door level on
# the N side (its floor at the door); the airside fills the 100 x 100 square
AIR = box(0, 0, 100, 100)
WALL = box(0, 0, 100, 4).union(box(96, 0, 100, 100))
TERMINAL = box(0, 96, 96, 100)


def test_a_retaining_wall_and_its_door_level_neighbour_enclose_a_pocket(law):
    parts = [_part(1, -0.9, 4.1, WALL), _part(2, 3.0, 12.0, TERMINAL)]
    got = wa_mod._pockets(parts, 3.25, AIR, law)
    assert [pid for _a, _w, pid in got] == [1]
    pocket = got[0][0]
    # the hull of the wall and the terminal, off both parts
    assert pocket.area == pytest.approx(96 * 92, rel=0.02)
    assert not pocket.intersects(WALL.buffer(-0.01))


def test_a_building_rising_over_the_door_or_ground_under_it_retains_nothing(law):
    tall = [_part(1, -0.9, 20.0, WALL), _part(2, 3.0, 12.0, TERMINAL)]
    low = [_part(1, -2.7, 0.7, WALL), _part(2, 3.0, 12.0, TERMINAL)]
    shallow = [_part(1, 1.0, 2.2, WALL), _part(2, 3.0, 12.0, TERMINAL)]
    assert wa_mod._pockets(tall, 3.25, AIR, law) == []
    assert wa_mod._pockets(low, 3.25, AIR, law) == []
    assert wa_mod._pockets(shallow, 3.25, AIR, law) == []


def test_a_floor_whose_hull_reaches_over_open_apron_encloses_nothing(law):
    """CYYZ Terminal 1: its lower floor (y -7.5, up to the door) stands round
    no apron; its hull reaches over the bay between two piers.  A strip no
    door-level part touches encloses nothing either: no door to rise to."""
    air = box(0, 0, 100, 100)
    floor = box(-300, -200, 400, 0).union(box(-300, 0, 0, 200)).union(box(100, 0, 400, 200))
    assert wa_mod._pockets([_part(1, -7.5, 7.5, floor)], 0.0, air, law) == []
    strip = box(0, 0, 100, 2).union(box(0, 0, 2, 100))
    lower = _part(2, -7.5, 0.5, box(-31, 0, 0, 100))
    assert wa_mod._pockets([_part(1, -6.0, 6.0, strip), lower], 0.0, air, law) == []
    door = _part(3, 0.0, 9.0, box(0, 100, 100, 130))
    assert len(wa_mod._pockets([_part(1, -6.0, 6.0, strip), lower, door], 0.0, air, law)) == 1


def test_the_ground_at_the_walls_foot_parts_nothing(law):
    """LDSP: the pack's ground sheet (y -2.7 to -2.0 under a door at 3.0) runs
    on under the wall into the pocket; the wall still stands along it."""
    parts = [_part(1, -0.9, 4.1, WALL), _part(2, 3.0, 12.0, TERMINAL)]
    sheet = _part(3, -2.7, 0.7, box(-20, -20, 130, 30))
    (bare, _w, _p), = wa_mod._pockets(parts, 3.25, AIR, law)
    (got, walls, _p), = wa_mod._pockets([*parts, sheet], 3.25, AIR, law)
    assert got.equals(bare) and not walls.contains(got.representative_point())


class _Dem:
    def __init__(self, z):
        self.z_ = z

    def z(self, x, y):
        return self.z_


def test_the_gate_reads_the_door_estimate_over_the_dem(law):
    wa = wa_mod._WalledApron(7, 3.25, box(10, 10, 60, 60), Polygon(), (1,))
    rec = types.SimpleNamespace(z0_est=10.0)
    assert wa_mod._rises(wa, rec, _Dem(12.0), law)          # 13.25 - 12.0 > 0.5
    assert not wa_mod._rises(wa, rec, _Dem(12.9), law)      # 0.35, meets the door
    assert not wa_mod._rises(wa, types.SimpleNamespace(z0_est=None), _Dem(0.0), law)


def _planar(xy):
    return types.SimpleNamespace(vertices={v: types.SimpleNamespace(xy=p)
                                           for v, p in xy.items()})


def test_the_rise_is_flat_at_the_door_and_grades_down_to_the_mouth():
    # pocket 0..100 x 0..100, walled on S/E/N, open on the W side (x = 0)
    pocket = box(0, 0, 100, 100)
    walls = box(-1, -5, 105, 1).union(box(99, -5, 105, 105)).union(box(-1, 99, 105, 105))
    wa = wa_mod._WalledApron(7, 3.0, pocket, walls, (1,))
    xy = {1: (50.0, 50.0), 2: (95.0, 50.0), 3: (5.0, 50.0), 4: (60.0, 99.5),
          10: (-10.0, 50.0), 11: (120.0, 50.0)}
    levels = {1: 10.0, 2: 10.0, 3: 10.0, 4: 10.0, 10: 10.0, 11: 5.0}
    s = 0.015
    move = {1, 2, 3, 4, 10, 11}
    got, row = rise_mod._rise(_planar(xy), wa, 11.0, levels, move,
                              {v: s for v in move}, set(), 2.0)
    assert row["status"] == "raised"
    # the mouth's vertex (10, outside, nearer the open side) bounds the rise;
    # vertex 11 is across a wall and bounds nothing
    assert got[1] == pytest.approx(min(11.0, 10.0 + s * 60.0))
    assert got[2] == pytest.approx(11.0)                   # flat at the door
    assert got[3] == pytest.approx(10.0 + s * 15.0)        # the ramp
    assert got[4] == pytest.approx(11.0)                   # along the wall
    assert 10 not in got and 11 not in got                 # nothing outside moves
    assert row["step"] == 0.0
    # ... and at most the lock's give: a step is left at the door, reported
    got, row = rise_mod._rise(_planar(xy), wa, 11.0, {k: z for k, z in levels.items() if k != 2},
                              move, {v: s for v in move}, set(), 0.5)
    assert max(got.values()) == pytest.approx(10.5) and got[2] == pytest.approx(10.5)
    assert row["step"] == pytest.approx(0.5)


def test_the_rise_never_lowers_and_holds_pins():
    pocket = box(0, 0, 100, 100)
    wa = wa_mod._WalledApron(7, 3.0, pocket, box(-5, -5, 105, 1), (1,))
    xy = {1: (50.0, 50.0), 2: (60.0, 60.0)}
    levels = {1: 12.0, 2: 10.0}
    got, _row = rise_mod._rise(_planar(xy), wa, 11.0, levels, {1, 2},
                               {1: 0.015, 2: 0.015}, {2}, 0.5)
    assert 1 not in got and 2 not in got


def test_the_cut_takes_the_pocket_out_of_an_airside_region(law):
    from auto_patch_v2.planar.walled_cut import WALLED_SUFFIX, _cut
    reg = types.SimpleNamespace(role="apron", ref="pav9", polygon=box(0, 0, 200, 100))
    import dataclasses as _dc

    @_dc.dataclass(frozen=True)
    class R:
        role: str
        ref: str
        polygon: object

    out, n, m2 = _cut([R("apron", "pav9", reg.polygon), R("runway", "rwy", box(0, 100, 200, 160))],
                      box(50, 0, 150, 100), frozenset({"apron"}), law, 0.0)
    assert n == 1 and m2 == pytest.approx(100 * 100, rel=0.01)
    refs = sorted(r.ref for r in out)
    assert refs.count("pav9" + WALLED_SUFFIX) == 1 and "rwy" in refs
    assert sum(r.polygon.area for r in out if r.ref.startswith("pav9")) == \
        pytest.approx(200 * 100, rel=1e-6)


def test_stage_one_never_sees_the_cut(law):
    from auto_patch_v2.model.stage_one import stage_one
    from auto_patch_v2.planar.walled_cut import walled_cut
    ap = types.SimpleNamespace(dem=_Dem(0.0), group_records=())
    regs = [object()]
    with stage_one():
        out, counts = walled_cut(regs, law, ap)
    assert out is regs and counts["walled_pockets"] == 0
    np.testing.assert_equal(counts["walled_m2"], 0.0)


@pytest.mark.parametrize("pad, at, all_ride, want", [
    (10.3, 20, True, 10.3),       # an apron meets the pad beside it
    (11.4, 30, True, 10.5),       # by half a metre at most
    (8.6, 30, True, 9.5),
    (10.3, 10, True, 10.2),       # beside a runway, which holds: by the slope between them
    (10.3, 20, False, 10.0),      # a file that outlines its models: locked
])
def test_locked_pavement_gives_to_a_pad_by_half_a_metre_at_most(
        law, monkeypatch, pad, at, all_ride, want):
    """SEATING-CONTRACT, order 4: up to 0.5 m, every grade legal, what touches it follows."""
    from auto_patch_v2.constraints.object_floor import AUTHORED_CONTACT
    from auto_patch_v2.model.constraints import Band, ConstraintSet, Source
    n, step, cap = 60, 2.0, 0.01
    monkeypatch.setattr(rise_mod, "_movable", lambda _pm, _law: (
        set(range(1, n)), dict.fromkeys(range(n), cap)))
    pm = types.SimpleNamespace(
        vertices={v: types.SimpleNamespace(xy=(v * step, 0.0)) for v in range(n)},
        authored_ground=types.SimpleNamespace(all_ride=all_ride))
    z1 = dict.fromkeys(range(n), 10.0)
    cs = ConstraintSet(bands=(Band(at, pad, pad, Source("object_floor", AUTHORED_CONTACT, ())),))
    got, _rep = rise_mod.gives_to_pads(pm, law, cs, z1)
    z = {**z1, **got}
    assert z[at] == pytest.approx(want) and z[0] == 10.0
    assert max(abs(z[v] - z[v - 1]) for v in range(1, n)) <= cap * step + 1e-9
