"""#2434 follow-up (lane l2434b; owner RULINGS 2026-12-11b (2)): the RSA
CROSS-FALL from the end box's ridge, the ridge cut along the extended centre
line, and the two narrower-RSA regressions — a runway-zone sliver never
dissolves into a groundside road, a runway-zone vertex a taxi band shares is
the end law's."""
from __future__ import annotations

import pytest
from shapely.geometry import box

from auto_patch_v2.constraints.resa_cross_fall import (
    cross_fall_bounds, cross_fall_governed, ground_rises, resa_cross_cap, _resa_near_min,
    ridge_bracket, _ridge_profile, ridge_tol_m)
from auto_patch_v2.law import Law


@pytest.fixture(scope="module")
def faa() -> Law:
    return Law.for_airport("KBIL")


def test_ridge_interpolates_from_the_end_edge(faa):
    foot = (("a", 0.5), ("b", 0.5))
    ridge = _ridge_profile([(1, 30.0, 0.2), (2, 61.0, -0.3), (3, 40.0, 22.9)], foot,
                          ridge_tol_m(faa))
    assert [d for d, _t in ridge] == [0.0, 30.0, 61.0]
    got = dict(ridge_bracket(ridge, 15.0))
    assert got == pytest.approx({"a": 0.25, "b": 0.25, 1: 0.5})
    assert ridge_bracket(ridge, 70.0) is None


def test_the_cap_and_the_near_zone_minimum(faa):
    near = faa.ruleset.end_skirt.near_zone_m
    assert resa_cross_cap(faa, near - 1.0, "B") == pytest.approx(0.05)
    assert resa_cross_cap(faa, near + 1.0, "B") == pytest.approx(faa.ruleset.resa.transverse_max)
    assert _resa_near_min(faa, near - 1.0, "B") == pytest.approx(0.015)
    assert _resa_near_min(faa, near + 1.0, "B") is None
    lo, hi = cross_fall_bounds(faa, 10.0, 20.0, "B", 0.0)
    assert (lo, hi) == pytest.approx((-1.0, 1.0))
    # toward the real ground: the falling side falls at least 1.5 %
    lo, hi = cross_fall_bounds(faa, 10.0, -20.0, "B", 0.0, rises=False)
    assert hi == pytest.approx(-0.3) and lo == pytest.approx(-1.0)
    lo, hi = cross_fall_bounds(faa, 10.0, 20.0, "B", 0.0, rises=True)
    assert lo == pytest.approx(0.3) and hi == pytest.approx(1.0)


def test_the_box_falls_away_unless_the_ground_climbs_past_the_minimum(faa):
    # 20 m out in the near zone the minimum is 0.3 m
    assert ground_rises(faa, 10.0, 20.0, "B", 100.5, 100.0)
    assert not ground_rises(faa, 10.0, 20.0, "B", 100.2, 100.0)    # climbs 1 %: drains
    assert not ground_rises(faa, 10.0, -20.0, "B", 99.0, 100.0)
    assert ground_rises(faa, 90.0, 20.0, "B", 100.01, 100.0)       # past the near zone


def test_only_off_width_stations_leave_the_corner_chord(faa):
    ridge = [(0.0, (("f", 1.0),)), (90.0, ((9, 1.0),))]
    st = [(1, 30.0, 5.0), (2, 30.0, 22.9), (3, 120.0, 22.9), (4, 30.0, -22.9)]
    assert cross_fall_governed(st, ridge, (-11.43, 11.43), ridge_tol_m(faa)) == {2, 4}


def test_the_ridge_cuts_each_end_band_along_its_centre_line(faa):
    from auto_patch_v2.planar.zones import _runway_end_ridges
    rec = ("01/19", (0.0, 0.0), (0.0, 1000.0), 30.0, 91.4, 0.0, 0)
    got = _runway_end_ridges((rec,), faa)["01/19"]
    assert len(got) == 1                      # no end area beyond b: no line
    (x0, y0), (x1, y1) = got[0].coords
    assert (x0, x1) == (0.0, 0.0) and y0 == pytest.approx(1.0) and y1 == pytest.approx(-92.4)


def test_a_runway_zone_sliver_never_welds_into_a_road():
    from auto_patch_v2.planar.overlay import Region, dissolve_sliver_zones
    sliver = box(0.0, 21.0, 1000.0, 22.9)                # between a shoulder and the RSA edge
    road = box(440.0, 21.0, 446.0, 100.0)
    faces = [(sliver, Region("graded_strip", "adjacent_ground:runway:3:zone2#0", sliver,
                             None, None, "airside", "zone")),
             (road, Region("service_road", "small_roads:-121", road, None, None,
                           "groundside", "cell"))]
    got, dissolved, dropped, _a, _r = dissolve_sliver_zones(faces, 50.0, 3.0, ("apron",))
    assert (dissolved, dropped) == (0, 1) and got == [faces[1]]
    taxi = [(sliver, Region("graded_strip", "adjacent_ground:taxi:C:zone1#0", sliver,
                            None, None, "airside", "zone")), faces[1]]
    assert dissolve_sliver_zones(taxi, 50.0, 3.0, ("apron",))[1] == 1
