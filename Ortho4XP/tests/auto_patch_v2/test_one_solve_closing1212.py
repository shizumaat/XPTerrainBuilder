"""Spec ``groundside-one-solve-closing-spec-20261212.md`` §4 F4: a road leaves
a pad at the pad's level and comes down within the road cap along its own run;
the steep cap is the ground's, never a ramp's; a road end across a stand-off
meets the apron inside the cap."""
from __future__ import annotations

import dataclasses as _dc

import pytest
from auto_patch_v2.airport.pad_exits import bank_seeds
from auto_patch_v2.airport.road_profile import preferred_road_z
from auto_patch_v2.airport.road_ramp import with_road_ramp
from auto_patch_v2.classify.roles import Cell, Classification
from auto_patch_v2.classify.rules import load_rules
from auto_patch_v2.constraints.road_ramp import road_ramp_rows, reach_seed_rewrite
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.model.constraints import ConstraintSet
from auto_patch_v2.planar.build import build
from shapely.geometry import box
from tests.auto_patch_v2.test_v2roadramp import _airport, _cells

PAD, GROUND = 108.0, 100.0


class _Dem:
    provenance = {"synthetic": "flat, or one grade along x"}

    def __init__(self, grade=0.0, apron=GROUND):
        self.grade, self.apron = grade, apron

    def z(self, x, y):
        return GROUND + self.grade * max(0.0, x - 144.0)

    def bounds(self):
        return (-9000.0, -9000.0, 9000.0, 9000.0)


def _cell(i, role, ref, b, side="groundside"):
    return Cell(i, role, ref, tuple(b.exterior.coords)[:-1], (), None, None, side, role, {})


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _banked(law, dem, road_end=344.0):
    """Block ``b`` on 8 m of fill, its landing, the landing's 1:3 bank to the
    ground 24 m on, and a mapped road off the landing's rim through it."""
    airport, r = _airport(law, dem)
    airport = _dc.replace(airport, osm_ways=(OsmWay(
        -1, "airport_small_roads", ((50.0, 350.0), (road_end, 350.0)), False,
        {"highway": "service"}),))
    road = box(120.0, 346.0, road_end, 354.0)
    bank = box(120.0, 300.0, 144.0, 400.0)
    north, south = bank.difference(road).geoms
    cells = (_cells(r)[0], _cell(1, "building", "b", box(0, 300, 100, 400)),
             _cell(2, "building", "b/landing0", box(100, 300, 120, 400)),
             _cell(3, "building", "b/landing0#collar", north),
             _cell(4, "building", "b/landing0#collar", south),
             _cell(5, "service_road", "small_roads:-1", road))
    pm, _st = build(airport, Classification(cells, (), {}, ()), law)
    reg = _dc.replace(pm.registries, held={"b": {"datum_pred": PAD}},
                      landings={"b/landing0": {"block": "b", "y": 0.0, "kind": "deck"}})
    return _ramped(law, airport, _dc.replace(pm, registries=reg))


def _ramped(law, airport, pm):
    pref, _rep, _p = preferred_road_z(airport, pm, law)
    rep: dict = {}
    return with_road_ramp(_dc.replace(pm, preferred_z=pref), law, airport, rep,
                          service=load_rules().service), rep


def _profile(pm, ref="small_roads:-1"):
    """``[(x, target)]`` over the road's own vertices."""
    vs = {v for f in pm.faces.values() if f.ref == ref for v in pm.ring_vertices(f.ring)}
    return sorted((pm.vertices[v].xy[0], pm.road_ramp_z[v]) for v in vs if v in pm.road_ramp_z)


def _grades(prof):
    out = []
    for (x0, z0), (x1, z1) in zip(prof, prof[1:]):
        if x1 - x0 > 1.0:
            out.append(abs(z1 - z0) / (x1 - x0))
    return out


def test_a_road_through_a_landings_bank_is_one_ramp_inside_the_cap(law):
    pm, rep = _banked(law, _Dem())
    cap = law.tables.common.road_max_grade
    # F1: no seed more than the visibility bar under its pad's bank
    for v, (z, pid) in bank_seeds(pm, law).items():
        x = pm.vertices[v].xy[0]
        assert pid == "pad:b" and z == pytest.approx(PAD - (x - 120.0) / 3.0, abs=0.1)
        assert pm.road_ramp_z.get(v, PAD) >= z - 0.05
    prof = _profile(pm)
    assert prof[0][1] >= PAD - cap * (prof[0][0] - 120.0) - 0.05
    assert prof[-1][1] == pytest.approx(GROUND, abs=0.05)
    assert max(_grades(prof)) <= cap + 1e-3
    assert not pm.steep_road_lifted and not pm.public_road_lifted
    assert rep["ramps_over_cap"] == 0


def test_real_steep_ground_still_takes_the_steep_cap(law):
    pm, _rep = _banked(law, _Dem(grade=0.15), road_end=400.0)
    assert list(pm.steep_road_lifted.values()) == [pytest.approx(0.20)]


def test_a_road_end_across_a_stand_off_meets_the_apron_inside_the_cap(law):
    """8 m short of an apron 3 m over it, past the one lane a touch is read
    at: the ramp climbs to stage 1's level, the side street with it."""
    airport, r = _airport(law, _Dem())
    airport = _dc.replace(airport, osm_ways=tuple(
        OsmWay(-k, "airport_small_roads", pts, False, {"highway": "service"})
        for k, pts in ((1, ((108.0, 350.0), (300.0, 350.0))), (2, ((130.0, 354.0), (130.0, 440.0))))))
    cells = (_cells(r)[0], _cell(1, "apron", "apronA", box(0, 300, 100, 400), "airside"),
             _cell(2, "service_road", "small_roads:-1", box(108.0, 346.0, 300.0, 354.0)),
             _cell(3, "service_road", "small_roads:-2", box(126.0, 354.0, 134.0, 440.0)))
    pm, _st = build(airport, Classification(cells, (), {}, ()), law)
    pm, _rep = _ramped(law, airport, pm)
    apron = {v for f in pm.faces.values() if f.role == "apron" for v in pm.ring_vertices(f.ring)}
    rows = ConstraintSet.from_rows(road_ramp_rows(pm, law, airport))
    got, rep = reach_seed_rewrite(pm, law, rows, {v: GROUND + 3.0 for v in apron})
    cap = law.tables.common.road_max_grade
    z = {int(q.source.inputs[0][7:]): q.hi for q in got.linears}
    assert rep["raised"] > 0 and not set(z) & apron
    main = sorted((pm.vertices[v].xy[0], t) for v, t in z.items() if pm.vertices[v].xy[1] <= 354.0)
    assert main[0][1] >= GROUND + 3.0 - cap * (main[0][0] - 100.0) - 0.05
    assert max(_grades(main)) <= cap + 1e-3 and main[-1][1] == pytest.approx(GROUND, abs=0.05)
    side = sorted((pm.vertices[v].xy[1], t) for v, t in z.items()
                  if pm.vertices[v].xy[1] >= 354.0 and abs(pm.vertices[v].xy[0] - 130.0) < 5.0)
    assert side[0][1] > GROUND + 0.5 and max(_grades(side)) <= cap + 1e-3


class _Slope(_Dem):
    """Ground falling 2 % toward +x past the pad."""

    def z(self, x, y):
        return GROUND - 0.02 * max(0.0, x - 100.0)


@pytest.fixture(scope="module")
def free(law):
    """A free pad solved 2.5 m over its ground and two mapped roads leaving
    its east rim 2 m apart: the base of the last stages."""
    from auto_patch_v2.pipeline.prefix import Deriver
    from tests.auto_patch_v2.test_solve_late_records import INPUTS, PACK
    airport, r = _airport(law, _Slope())
    airport = _dc.replace(airport, osm_ways=tuple(
        OsmWay(-k, "airport_small_roads", ((50.0, y), (300.0, y)), False,
               {"highway": "service"}) for k, y in ((1, 346.0), (2, 354.0))))
    cells = (_cells(r)[0], _cell(1, "building", "b", box(0, 300, 100, 400)),
             _cell(2, "service_road", "small_roads:-1", box(100.0, 343.0, 300.0, 349.0)),
             _cell(3, "service_road", "small_roads:-2", box(100.0, 351.0, 300.0, 357.0)))
    pm, cs, _strips, _hold = Deriver(airport, law, INPUTS, PACK)(Classification(cells, (), {}, ()))
    pm = _dc.replace(pm, registries=_dc.replace(pm.registries, held={}))   # no pad of record
    pad = {v for f in pm.faces.values() if f.role == "building" for v in pm.ring_vertices(f.ring)}
    z = [GROUND + 2.5 if v in pad else float(pm.vertices[v].dem_z)
         for v in range(len(pm.vertices))]
    return airport, {"pm": pm, "z": z, "cs": cs}, pad


def test_two_exits_of_a_free_pad_come_down_inside_the_cap(law, free):
    from auto_patch_v2.pipeline.free_pad_run import with_free_pad_runs
    airport, base, pad = free
    said: list[str] = []
    got = with_free_pad_runs(base, airport, law, out=said.append)
    pm, z = base["pm"], got["z"]
    assert {v: z[v] for v in pad} == {v: base["z"][v] for v in pad}   # no road moves the pad
    cap = law.tables.common.road_max_grade
    for ref in ("small_roads:-1", "small_roads:-2"):
        vs = {v for f in pm.faces.values() if f.ref == ref for v in pm.ring_vertices(f.ring)}
        prof = sorted((pm.vertices[v].xy[0], z[v]) for v in vs)
        assert max(_grades(prof)) <= cap + 5e-3
        assert prof[-1][1] == pytest.approx(base["z"][max(vs, key=lambda v: pm.vertices[v].xy[0])],
                                            abs=0.05)
        near = [q for x, q in prof if x <= 112.0]
        assert min(near) >= GROUND + 2.5 - cap * 12.0 - 0.1
    assert any("2 exits of 1 pads" in line for line in said)


def test_a_free_pad_a_storey_off_its_estimate_is_listed_not_chased(law, free):
    from auto_patch_v2.pipeline.free_pad_run import with_free_pad_runs
    airport, base, pad = free
    high = {**base, "z": [q + 6.0 if v in pad else q for v, q in enumerate(base["z"])]}
    said: list[str] = []
    assert with_free_pad_runs(high, airport, law, out=said.append) is high
    assert len(said) == 1 and "over a storey" in said[0]
