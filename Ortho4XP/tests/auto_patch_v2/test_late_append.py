"""THE LAST STAGES' NEW FACES ON THE SOLVED MAP (``pipeline/late_append``,
owner 2026-12-24 "no step done twice"): a new road is ADDED to the map the
base solve read, its rows are made on the window of its faces, and nothing
standing moves."""
from __future__ import annotations

import dataclasses as dc
import inspect

import pytest
from auto_patch_v2.classify.roles import Cell
from auto_patch_v2.law import Law
from auto_patch_v2.model.planar import PIT_BANK_PREFIX, face_vertex_set, validate
from auto_patch_v2.pipeline import late_append as la
from auto_patch_v2.pipeline.late_append import append_cells, unknowns, window
from auto_patch_v2.pipeline.late_stage import late_cut, run_last_stages
from auto_patch_v2.solve import Options
from shapely.geometry import Polygon
from tests.auto_patch_v2.test_graded_road_exit import ROAD, THROUGH, _base
from tests.auto_patch_v2.test_pad_touch import _rect
from tools.replay_arms import late_oracle

GRADE = 0.01


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


@pytest.fixture(scope="module")
def world(law):
    airport, cl, pm = _base(law, [THROUGH])
    return airport, cl, pm, {v: 700.0 + GRADE * q.xy[0] for v, q in pm.vertices.items()}


def _road(ref, ring):
    return Cell(90, "service_road", ref, tuple(ring), (), None, None, "groundside",
                "service_road", {"road_run": 1.0})


def _sides(pm):
    """Each pair of vertices has one edge, each face it on its own side."""
    pairs = [e.length_key for e in pm.edges.values()]
    assert len(set(pairs)) == len(pairs)
    seen = [(i, f.id) for f in pm.faces.values() for cyc in (f.ring, *f.holes) for i in cyc]
    assert len(set(seen)) == len(seen)
    for i, f in seen:
        assert f in (pm.edges[i].left_face, pm.edges[i].right_face)


def test_a_piece_lands_on_a_vertex_on_an_edge_and_across_a_gap(world, law):
    """One corner ON the road's, one 0.3 m off its edge, one in its middle."""
    airport, _cl, pm, z = world
    x1, y1 = max(x for x, _y in ROAD), max(y for _x, y in ROAD)
    piece = _road("small_roads:-9", [(x1, y1), (x1, y1 + 30.0), (x1 - 70.5, y1 + 30.0),
                                     (x1 - 70.5, y1 + 0.3), (x1 - 40.5, y1)])
    out, added = append_cells(pm, [piece], law, airport)
    validate(out)
    _sides(out)
    assert len(added.faces) == 1 and not added.report["refused"]
    for v, q in pm.vertices.items():
        got = out.vertices[v]
        assert (got.xy, got.dem_z) == (q.xy, q.dem_z)
        assert set(q.incident_faces) <= set(got.incident_faces)
    assert all((out.faces[f].role, out.faces[f].ref) == (q.role, q.ref)
               for f, q in pm.faces.items())
    ring = face_vertex_set(out, out.faces[min(added.faces)])
    corner = next(v for v, q in pm.vertices.items() if q.xy == (x1, y1))
    assert corner in ring and added.splits
    for v, (a, b, t) in added.splits.items():          # on the road's edge, at its level
        assert v in ring and out.vertices[v].xy[1] == y1
        assert (1.0 - t) * z[a] + t * z[b] == pytest.approx(700.0 + GRADE * out.vertices[v].xy[0])
    free, led = unknowns(out, added)
    assert free == ring - set(pm.vertices) - set(added.splits) and not led


def _dense(pm):
    """The solve reads the vertices by position: no id is missing."""
    assert sorted(pm.vertices) == list(range(len(pm.vertices)))


@pytest.mark.parametrize("near", [(68.0, 180.0), (72.0, 182.5), (75.0, 184.5)])
def test_a_side_folded_onto_a_standing_edge_is_no_part_of_the_piece(world, law, near):
    """MEASURED KPDX (1.0.643): the corner before a road's own corner landed on
    the slanted edge the two share, which left a fold of no width along it; the
    road was refused and its corners stood on the map with no face."""
    airport, _cl, pm, _z = world
    beside = _road("small_roads:-8", [(20.5, 150.0), (80.5, 188.5), (60.5, 220.0), (0.5, 181.5)])
    piece = _road("small_roads:-9", [(20.5, 150.0), (40.0, 130.0), (72.0, 150.0), near,
                                     (80.5, 188.5)])
    out, added = append_cells(pm, [beside, piece], law, airport)
    validate(out)
    _sides(out)
    _dense(out)
    assert not added.report["refused"] and len(added.faces) == 2


def test_a_piece_with_no_room_leaves_nothing(world, law, monkeypatch):
    """A refused piece (one that touches itself at a corner): no vertex
    without a face, no edge split, no id skipped, and the next piece stands."""
    airport, _cl, pm, _z = world
    y1 = max(y for _x, y in ROAD)
    pinched = Polygon([(20.5, y1), (40.5, y1 + 20.0), (60.5, y1), (60.5, y1 + 40.0),
                       (40.5, y1 + 20.0), (20.5, y1 + 40.0)])
    settled = la._settled
    monkeypatch.setattr(la, "_settled", lambda t, q, weld, off: (
        [pinched] if q.bounds[0] < 100.0 else settled(t, q, weld, off)))
    good = _road("small_roads:-9", _rect(200.0, y1, 210.0, y1 + 30.0))
    out, added = append_cells(
        pm, [_road("small_roads:-8", _rect(20.0, y1, 60.0, y1 + 40.0)), good], law, airport)
    validate(out)
    _dense(out)
    assert [r[0] for r in added.report["refused"]] == ["small_roads:-8"]
    alone, one = append_cells(pm, [good], law, airport)
    assert (out.vertices, out.edges) == (alone.vertices, alone.edges)
    assert added.splits == one.splits


def test_a_road_leads_the_bank_it_meets_and_a_lot_none(world, law):
    airport, cl, _pm, _z = world
    from auto_patch_v2.planar import build
    bank = Cell(91, "graded_strip", PIT_BANK_PREFIX + "p:0", _rect(400.0, 80.0, 420.0, 120.0), (),
                None, None, "groundside", "graded_strip", {})
    pm = build(airport, dc.replace(cl, cells=(*cl.cells, bank)), law)[0]
    foot = {v for f in pm.faces.values() if f.ref == bank.ref for v in pm.ring_vertices(f.ring)}
    out, added = append_cells(pm, [_road("small_roads:-9", _rect(380.0, 80.0, 400.0, 120.0))],
                              law, airport)
    free, led = unknowns(out, added)
    assert led and led <= foot and led <= free
    assert {out.vertices[v].xy[0] for v in led} == {400.0}
    assert unknowns(out, added, leads=False)[1] == frozenset()


@pytest.fixture(scope="module")
def late(world, law):
    from auto_patch_v2.airport.road_profile import core_profiles
    from auto_patch_v2.constraints import generate
    airport, cl, pm0, _z = world
    road = {v for f in pm0.faces.values() if f.ref == "small_roads:-1"
            for v in pm0.ring_vertices(f.ring)}
    z = [703.0 if v in road else 700.0 for v in sorted(pm0.vertices)]
    base = {"pm": dc.replace(pm0, authored_shift={4: -0.5}), "z": z, "cs": generate(pm0, law, airport)[0],
            "road_profiles": core_profiles(airport, pm0, law, None, 5.0)[0]}
    lines: list[str] = []
    pm, sol, rep = run_last_stages(cl, airport, law, base, options=Options(), out=lines.append)
    return base, pm, sol, rep, lines


def test_the_rows_of_the_window_are_the_whole_maps(late, world, law):
    """Every generator, whole map against window: the same rows on an unknown."""
    _base, pm, _sol, rep, _lines = late
    got = late_oracle(pm, rep, law, world[0])
    assert len(got) == 1 and not got[0].startswith("LATE ORACLE: 0 rows"), got


def test_nothing_standing_moves(late):
    base, pm, sol, rep, lines = late
    assert set(base["pm"].vertices) <= set(pm.vertices)
    assert [sol.z[v] for v in base["pm"].vertices] == base["z"]
    assert any("none moved" in ln for ln in lines) and rep["join"]["banks_led"] == []
    # (KLAX: about 45 buildings went down twice, 0.1 to 0.6 m into the ground they stood on)
    from auto_patch_v2.pipeline.build import _build
    assert pm.authored_shift == {4: -0.5} and inspect.getsource(_build).count("= restood(") == 1
    assert len(rep["cs_full"].rows()) > len(rep["cs"].rows())


def test_a_window_keeps_the_ids_and_the_neighbours(late):
    _b, pm, _sol, rep, _lines = late
    near = window(pm, rep["added"])
    assert rep["added"] < set(near.faces) and set(near.faces) < set(pm.faces)
    assert set(near.vertices) == set(pm.vertices)
    assert near.registries.held is not pm.registries.held
    for f in rep["added"]:
        assert near.ring_vertices(near.faces[f].ring) == pm.ring_vertices(pm.faces[f].ring)


def test_no_graded_road_no_ramp_foot_and_no_car_lot_is_no_last_stage(world, law):
    airport, cl, pm, _z = world
    level = {"pm": pm, "z": [700.0] * len(pm.vertices)}
    assert late_cut(cl, airport, law, level, out=lambda m: None).added == ()
    assert run_last_stages(cl, airport, law, level, out=lambda m: None) is None
