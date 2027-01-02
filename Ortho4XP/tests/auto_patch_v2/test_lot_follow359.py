"""Issue #359 (HECA lot ``dsf:objpav394`` around ``building8``): THE LOT
OVER A DECLARED WALL GRADES FLAT OUT FROM ITS PAD — in a follower pass
after stage 2 (``solve/follow_stage``, ``pipeline/lot_follow``), where the
pad is a constant and the coupling cannot form a loop.

Synthetic (``test_wallterrace291``'s lot arm): an apron at 100 m, a 3 m wall
along its north edge, a lot below it on ground rising 0.06 per metre and a
building on the lot.  Stage 2 alone leaves the lot on its own ground (only
the wall-foot pairs take the pad's level); the follower pass puts every
paired lot vertex at its pad's level and moves nothing else."""
from __future__ import annotations

import dataclasses as _dc

import pytest
import test_wallterrace291 as wt
from auto_patch_v2.law import Law


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("SYNT")


@pytest.fixture(scope="module")
def arms(law):
    """(stage 2 alone, with the follower pass) on the walled lot airport."""
    from auto_patch_v2.airport import road_ramp as rr
    from auto_patch_v2.airport.road_ramp import WallPiece
    from auto_patch_v2.pipeline import lot_follow as lf
    from auto_patch_v2.solve import design as dz
    mp = pytest.MonkeyPatch()
    walls = (WallPiece(wt.WALL, 3.0, "wall.obj#comp0"),)
    try:
        mp.setattr(rr, "wall_pieces", lambda _ap, _cfg=None: walls)
        base = wt._solve(wt._lot_airport(), law)
        inner = dz.solve_design

        def with_follow(pm, cs, law_, *a, **kw):
            kw["follow_rewrite"] = lambda cs_x, z, _moved: lf.lot_follow_rewrite(pm, cs_x, z, law_)
            return inner(pm, cs, law_, *a, **kw)
        import auto_patch_v2.solve as sv
        mp.setattr(sv, "solve_design", with_follow)
        follow = wt._solve(wt._lot_airport(), law)
    finally:
        mp.undo()
    return base, follow


def test_the_lot_level_map_pairs_the_lot_with_its_pad(arms):
    (pm, _sol, _rep), _f = arms
    rec = pm.road_terrace["lot_level"]
    assert rec["lots"] and rec["pairs"]
    pad_v = {v for f in pm.faces.values() if f.ref == "building2"
             for v in pm.ring_vertices(f.ring)}
    assert set(rec["pairs"].values()) <= pad_v


def test_the_follower_pass_levels_the_lot_to_its_pad_and_moves_nothing_else(arms):
    (pm0, sol0, _r0), (pm1, sol1, rep1) = arms
    assert rep1.follow_stage.get("kept") is True, rep1.follow_stage
    assert rep1.follow_stage["lot_level_rows"] > 0
    from auto_patch_v2.pipeline.lot_follow import _followers
    free = _followers(pm1)
    pairs = pm1.road_terrace["lot_level"]["pairs"]
    # same map, same stage 2: every non-follower is byte-identical
    assert len(sol0.z) == len(sol1.z)
    assert all(sol0.z[v] == sol1.z[v] for v in range(len(sol0.z)) if v not in free)
    lvl = [(v, q) for v, q in pairs.items() if v in free]
    assert lvl
    off0 = max(abs(sol0.z[v] - sol0.z[q]) for v, q in lvl)
    off1 = max(abs(sol1.z[v] - sol1.z[q]) for v, q in lvl)
    assert off0 > 0.5, off0                 # stage 2 alone: on its ground
    assert off1 <= 0.10, (off0, off1)       # the follower pass: at the pad


def test_no_lot_no_pass(law):
    """A map with no lot-level record: the rewrite returns None."""
    from auto_patch_v2.model.constraints import ConstraintSet
    from auto_patch_v2.pipeline.lot_follow import lot_follow_rewrite

    class _Pm:
        road_terrace: dict = {}
        faces: dict = {}
    assert lot_follow_rewrite(_Pm(), ConstraintSet.from_rows([]), (0.0,), law) is None



def test_where_no_height_is_stated_the_lot_is_its_survey_inside_the_caps():
    """KBIL 45.802676,-108.536094: a lot beside an apron, 1.5 m of step at a wall in it.
    Solved, it stood at half the step; now each vertex is the survey's, the one beside the
    apron as near as a service road's 10 % leaves it (its own cap is 5 %), one off the
    survey solved, the apron as it was."""
    import types

    import numpy as np
    from auto_patch_v2.model.constraints import ConstraintSet, Diff, Source
    from auto_patch_v2.pipeline.lot_follow import lot_follow_rewrite
    from auto_patch_v2.solve.api import Solution, Status
    from auto_patch_v2.solve.follow_stage import solve_follow
    law = Law.for_airport("SYNT")
    faces = {i: types.SimpleNamespace(id=i, role=role, ref=f"f{i}", ring=ring, holes=())
             for i, role, ring in ((1, "apron", (0, 1)), (2, "parking_lot", (1, 2, 3, 4, 5)))}
    pm = types.SimpleNamespace(
        faces=faces, ring_vertices=tuple, road_terrace={}, preferred_z={},
        vertices=[types.SimpleNamespace(xy=(10.0 * v, 0.0), key=(45.0, float(v)), dem_z=100.0)
                  for v in range(6)])
    src = Source("test", "common.roles longitudinal", ())
    cs = ConstraintSet.from_rows([Diff(v, v + 1, 0.05, 10.0, src) for v in range(5)])
    level = np.array([90.0, 90.0, 101.5, 100.5, 102.0, np.nan])

    def survey(x, _y):
        return level[np.rint(x / 10.0).astype(int)]
    was = Solution((100.0,) * 6, Status.OPTIMAL, None)
    calls = []

    def solve(cs_f, fixed):
        calls.append(sorted(set(range(6)) - fixed.keys()))
        return _dc.replace(was, z=(0.0,) * 5 + (102.0,)), types.SimpleNamespace(
            rows=1, unknowns=1, lot_datum_rows=0, hard_settled=True, hard_max_violation_m=0.0)

    def run():
        return solve_follow(cs, was, lambda c, z: lot_follow_rewrite(
            pm, c, z, law, survey=survey), solve)
    sol, rep = run()
    assert sol.z == pytest.approx((100.0, 100.0, 101.0, 100.5, 102.0, 102.0))
    assert calls == [[5]] and rep["kept"] and rep["on_survey"] == 3
    assert rep["clipped_by_caps"] == 1 and rep["worst_clipped"][0] == (45.0, 2.0, -0.5)
    level[5] = 102.0                                   # every one known: nothing to solve
    sol, rep = run()
    assert sol.z[5] == 102.0 and calls == [[5]] and rep["kept"]


def test_a_lot_at_a_wall_takes_its_own_side_s_ground_past_the_smear():
    """KBIL 45.803600,-108.534784: the survey draws a wall's 1.2 m step as a slope 4 m wide,
    and the lot at its foot stood 0.6 m up on it: every vertex is its own side's."""
    import types

    import numpy as np
    import shapely
    from auto_patch_v2.airport.wall_sides import WallSides, _wall_faces
    from auto_patch_v2.model.constraints import ConstraintSet
    from auto_patch_v2.model.wall_reach import ON_GROUND
    from auto_patch_v2.pipeline import lot_follow as lf
    law = Law.for_airport("SYNT")
    wall = shapely.box(-0.2, -50.0, 0.2, 50.0)
    up, low = sorted(_wall_faces(wall), key=lambda f: f.centroid.x)
    w = WallSides(wall, 1.2, 3.0, shapely.box(-3.2, -50.0, -0.2, 50.0),
                  shapely.box(0.2, -50.0, 3.2, 50.0), 1.2, "w", None, up,
                  ((0.0, 101.2), (100.0, 101.2)), low, ((0.0, 100.0), (100.0, 100.0)), ON_GROUND)
    at = [-9.0, -0.7, 0.2, 0.7, 9.0, 40.0]
    faces = {1: types.SimpleNamespace(id=1, role="parking_lot", ref="l", ring=(0, 1, 2, 3, 4),
                                      holes=())}
    pm = types.SimpleNamespace(
        faces=faces, ring_vertices=tuple, road_terrace={}, preferred_z={}, islands=(),
        authored_ground=types.SimpleNamespace(stated=False), lot_ground=None,
        vertices=[types.SimpleNamespace(xy=(x, 0.0), key=(45.0, x), dem_z=100.0) for x in at])

    def smeared(xs, _ys):
        return 100.6 - 0.6 * np.clip(np.asarray(xs) / 2.0, -1.0, 1.0)
    airport = types.SimpleNamespace(retaining_walls=(w,), dem=types.SimpleNamespace(
        survey=lambda _m: types.SimpleNamespace(z_many=smeared), z_many=smeared))
    mp = pytest.MonkeyPatch()
    mp.setattr(lf, "hung", lambda *_a: {})
    try:
        _cs, z, rep = lf.with_buildings(pm, ConstraintSet.from_rows([]), [90.0] * 6, law,
                                        airport, None)
    finally:
        mp.undo()
    assert rep["on_survey"] == 5
    assert [z[v] for v in range(5)] == pytest.approx([101.2, 101.2, 100.0, 100.0, 100.0])


def test_the_paving_at_a_building_s_front_arrives_at_its_floor():
    """KMSO 46.919350,-114.083650 (owner 2026-12-31): a terminal's floor (0), a strip of
    paving in front of it (1 beside it, 2) and a lot (3 beside the strip, 4 far off), the
    survey 0.7 m up and in a pit at the strip.  The lot went back to the survey over the
    strip.  The strip stands at the floor, the rest climbs from there; a floor that comes
    down takes the strip with it, the lot's own link to it two-way or read from its end."""
    import types

    import numpy as np
    from auto_patch_v2.constraints.gap_follow import GEN
    from auto_patch_v2.model.constraints import ConstraintSet, Diff, Linear, Pin, Source
    from auto_patch_v2.pipeline.lot_follow import _cap_windows, lot_follow_rewrite
    law = Law.for_airport("SYNT")
    faces = {i: types.SimpleNamespace(id=i, role=role, ref=ref, ring=ring, holes=())
             for i, role, ref, ring in ((1, "object_pad", "object_floor:ag7.1", (0,)),
                                        (2, "groundside_pavement", "gap:0", (1, 2)),
                                        (3, "parking_lot", "lot", (3, 4)))}
    pm = types.SimpleNamespace(
        faces=faces, ring_vertices=tuple, road_terrace={}, preferred_z={}, islands=(),
        authored_ground=types.SimpleNamespace(stated=False), lot_ground=None,
        vertices=[types.SimpleNamespace(xy=(x, 0.0), key=(45.0, x), dem_z=100.7,
                                        incident_faces=(f,))
                  for x, f in ((0.0, 1), (2.0, 2), (4.0, 2), (6.0, 3), (26.0, 3))])
    src = Source("test", "common.roles longitudinal", ())
    pad = "object_pad:object_floor:ag7.1"
    cs = ConstraintSet.from_rows([
        Pin(0, 100.0, Source("object_floor", "p", ("object_floor:ag7.1", "structure 7"))),
        Diff(1, 2, 0.05, 2.0, src), Diff(3, 4, 0.05, 20.0, src),
        Linear(((1, 1.0),), 99.9, 100.1, Source(GEN, "r", (pad, pad))),
        Linear(((3, 1.0), (2, -1.0)), -0.1, 0.1, Source(GEN, "r", ("face:3", "lot", "gap:0")))])
    survey = np.array([95.0, 95.0, 100.7, 100.7, 100.7])

    def run(by=None):
        return lot_follow_rewrite(pm, cs, [100.0] * 5, law, by, lambda x, _y: survey[
            np.searchsorted([0.0, 2.0, 4.0, 6.0, 26.0], x)])
    _cs, z, rep = run()
    assert [z[v] for v in range(1, 5)] == pytest.approx([100.0, 100.3, 100.4, 100.7])
    assert rep["at_contact"] == 1
    _cs, z, _rep = run({7: -0.5})
    assert [z[v] for v in range(1, 5)] == pytest.approx([99.5, 99.8, 99.9, 100.7])
    # (met a quarter along the edge 0-1 of a lot, 4 m at 5 %: as far as each end)
    cs = ConstraintSet.from_rows([Diff(0, 1, 0.05, 4.0, src), Linear(
        ((2, 1.0), (0, -0.75), (1, -0.25)), -0.1, 0.1, Source(GEN, "r", ("a", "b", "c")))])
    win = _cap_windows(cs, {0: 100.0}, {1, 2})
    assert win[2] == pytest.approx((99.85, 100.15))
    # (both ends stand: the level between them)
    win = _cap_windows(cs, {0: 100.0, 1: 100.2}, {2})
    assert win[2] == pytest.approx((99.95, 100.15))


def test_the_cap_window_is_every_cap_chain_from_a_constant():
    """A follower 10 m from a road held at 97 m under a 5 % cap may stand
    within 0.5 m of it, and one 10 m further within 1.0 m: the lot ramps AT
    its cap to the road and is flat at its pad beyond."""
    from auto_patch_v2.model.constraints import ConstraintSet, Diff, Source
    from auto_patch_v2.pipeline.lot_follow import _cap_windows
    src = Source("test", "common.roles longitudinal", ())
    cs = ConstraintSet.from_rows([Diff(0, 1, 0.05, 10.0, src), Diff(1, 2, 0.05, 10.0, src)])
    win = _cap_windows(cs, {0: 97.0}, {1, 2})
    assert win[1] == pytest.approx((96.5, 97.5))
    assert win[2] == pytest.approx((96.0, 98.0))
