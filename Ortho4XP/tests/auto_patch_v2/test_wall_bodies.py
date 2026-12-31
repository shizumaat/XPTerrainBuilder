"""The walls of the models and the map cut along them (``planar/wall_bodies``): Noah's rules
of 2026-12-29/30, each on a pit with one wall, in seconds."""
import dataclasses
import importlib
import itertools
import types

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport.authored_ground import _treads
from auto_patch_v2.airport.line_solidity import solid_bands
from auto_patch_v2.geom.authored_ground import Shape
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import pavement_roles, road_family_roles
from auto_patch_v2.model.stage_one import stage_one
from auto_patch_v2.model.structures import WALL_BODY_REF, WALL_GROUND_REF
from auto_patch_v2.planar import wall_bodies as wb
from auto_patch_v2.planar.object_floor_cells import _to_the_walls, _wall_faces

LAW = Law.for_airport("ZZZZ")
LOW, HIGH = 695.0, 700.0


class Dem:
    """High ground, a pit dug into it, the survey smeared 4 m either side of its edge."""

    def __init__(self, pit):
        self.pit = pit

    def z_many(self, x, y):
        q = shapely.points(np.asarray(x, float), np.asarray(y, float))
        d = np.where(shapely.contains(self.pit, q), 1.0, -1.0) * shapely.distance(
            self.pit.boundary, q)
        return HIGH - (HIGH - LOW) * np.clip((d + 4.0) / 8.0, 0.0, 1.0)


def offset(line, width):
    """``line`` set back ``width`` to its left, the high side."""
    p = np.array(line, float)
    d = np.diff(p, axis=0)
    n = np.c_[-d[:, 1], d[:, 0]] / np.hypot(*d.T)[:, None]
    out = [p[0] + width * n[0]]
    for k in range(1, len(p) - 1):
        out.append(np.linalg.solve(n[k - 1:k + 1], [
            (p[k] + width * n[k - 1]) @ n[k - 1], (p[k] + width * n[k]) @ n[k]]))
    return np.array([*out, p[-1] + width * n[-1]])


def upright(line, foot, top, inward):
    """The triangles of an upright face, clockwise seen from outside it."""
    out = []
    p = shapely.get_coordinates(shapely.segmentize(shapely.LineString(line), 2.0))
    for a, b in zip(p[:-1], p[1:], strict=True):
        a0, b0, b1, a1 = (*a, foot), (*b, foot), (*b, top), (*a, top)
        out += [(a0, b1, b0), (a0, a1, b1)] if inward else [(a0, b0, b1), (a0, b1, a1)]
    return out


def solid(line, thick, top, foot=LOW - 1.0):
    """A wall of ``thick`` whose front face runs along ``line`` (0: one sheet)."""
    return upright(line, foot, top, True) + (
        upright(offset(line, thick), foot, top, False) if thick else [])


def region(role, ref, polygon):
    return types.SimpleNamespace(role=role, ref=ref, polygon=polygon)


def case(line, tris, behind=(), edge=None, pit_to=-40.0, pad_=False,
         ours=False):
    """``(bodies, faces cut, report)`` of a pit dug along ``line`` (its ground drawn to
    ``edge``), ``behind``: ``(role, ref, polygon)`` of what of ours lies round it."""
    line = [tuple(map(float, p)) for p in line]
    pit = shapely.Polygon([*line, (line[-1][0], pit_to), (line[0][0], pit_to)])
    low = shapely.Polygon([*(edge or line), (line[-1][0], pit_to), (line[0][0], pit_to)])
    ring = tuple(low.exterior.coords)[:-1]
    pad = Shape("pad", 0, 0, ring, (LOW,) * len(ring), cls="level pad")
    ground = wb.Surface("object_floor:ag0.0", 0, low, pad.triangles(), 0.0, pad=pad_,
                        ours=ours)
    t = np.array(tris, float)
    dem = Dem(pit)
    walls = wb.read((t, np.zeros(len(t), int)), [ground], [
        (q.difference(low), role) for role, _ref, q in behind], dem, {}, LAW)
    if walls is None:
        return None, [], wb.CutReport()
    faces = [(low, region("object_pad", "object_floor:ag0.0", low))]
    taken = low
    for role, ref, q in behind:
        q = q.difference(taken)
        faces.append((q, region(role, ref, q)))
        taken = taken.union(q)
    out, report = wb.cut(faces, walls, [ground], dem, region)
    return walls, out, report


def lot(line, by=0.0, to=40.0, role="groundside_pavement"):
    """Pavement behind ``line``, drawn to ``by`` of it."""
    hi = offset(line, by)
    return (role, "lot", shapely.Polygon([*hi, (hi[-1][0], to), (hi[0][0], to)]))


def cut_faults(report):
    """The faults of the cut alone, on a map whose pavement lies on the low ground past the wall."""
    return wb.faults(dataclasses.replace(report, touch=[]))


STRAIGHT = [(-30, 0), (30, 0)]
SLANTED = [(-30, -8.3), (30, 9.1)]
BENT = [(-30, 0), (-8.3, 0), (9.7, 9.9), (30, 6.2)]


def reaches(faces, ref, line, tol=0.01):
    """The share of ``line`` the faces ``ref`` stand exactly at."""
    edge = shapely.union_all([p.boundary for p, r in faces if r.ref.startswith(ref)])
    mid = shapely.LineString(line)
    inner = shapely.ops.substring(mid, 2.0, mid.length - 2.0)
    return inner.intersection(edge.buffer(tol)).length / inner.length


@pytest.mark.parametrize("line", [STRAIGHT, SLANTED, BENT])
@pytest.mark.parametrize("thick", [0.0, 0.2, 1.5])
def test_both_sides_stand_exactly_at_the_wall(line, thick):
    """Exact welding on both sides, no rounding; a sheet's back 0.5 m behind its front."""
    walls, faces, report = case(line, solid(line, thick, HIGH + 1.0), [lot(line, 1.3)])
    assert not wb.faults(report)
    assert not report.off_face
    assert reaches(faces, "object_floor", line) > 0.99
    assert reaches(faces, "lot", offset(line, thick or wb.SHEET_M)) > 0.99
    assert len(walls.lengths()) == 1
    inner = np.abs(walls.front[:, 0]) < 22.0       # (no lot lies past the ends of a slanted one)
    assert np.allclose(walls.low, LOW) and np.allclose(walls.high[inner], HIGH, atol=0.05)


def test_ground_drawn_past_the_wall_is_cut_at_it():
    """Low ground drawn a metre past the wall ends at it, and the high ground comes to it."""
    line = STRAIGHT
    _w, faces, report = case(line, solid(line, 0.2, HIGH + 1.0), [lot(line)],
                             edge=[tuple(p) for p in offset(line, 1.0)])
    assert not wb.faults(report)
    assert reaches(faces, "object_floor", line) > 0.99
    assert reaches(faces, "lot", offset(line, 0.2)) > 0.99


def drawn_past(by, *more, behind=(), ours=True):
    """The low ground drawn ``by`` past the wall: the low ground cut, the bodies, the faces."""
    tris = solid(STRAIGHT, 0.6, HIGH + 1.0) + [t for m in more for t in m]
    walls, out, report = case(STRAIGHT, tris, behind or [lot(STRAIGHT, by)], ours=ours,
                              edge=[tuple(p) for p in offset(STRAIGHT, by)])
    return shapely.union_all([p for p, r in out if r.role == "object_pad"]), walls, out, report


@pytest.mark.parametrize("by", [4.5, 9.0])
@pytest.mark.parametrize("more", ["none", "parapet", "building"])
def test_one_step_has_one_wall_the_one_that_spans_it(by, more):
    """The road level we inferred runs on behind the wall as its foot and ends at it: a parapet or
    a building's front that stands on the higher ground where it ends holds none of the step (KPHX
    33.436113,-112.002757: the street behind the wall lay 5.9 m down)."""
    past = {"none": [], "parapet": upright(offset(STRAIGHT, by), HIGH - 0.2, HIGH + 1.1, True),
            "building": upright(offset(STRAIGHT, by), HIGH - 0.1, HIGH + 9.0, True)}[more]
    assert drawn_past(by, past, ours=False)[1] is None or by < 9.0      # (his own floor is one)
    low, walls, out, report = drawn_past(by, past)
    assert not wb.faults(report)
    x0, _y, x1, top = low.bounds
    assert top == pytest.approx(0.0, abs=0.01)
    assert np.allclose(walls.front[:, 1], 0.0, atol=1e-6)
    street = shapely.union_all([p for p, r in out if r.role == "groundside_pavement"])
    assert street.bounds[1] == pytest.approx(0.6, abs=0.01)


def test_a_floor_of_the_author_s_a_road_is_mapped_through_a_wall_on_stays():
    """KPHX 33.436148,-111.999673: a floor of the author's stays where the road runs."""
    tris = solid(STRAIGHT, 0.5, HIGH + 0.3)
    edge = [(-30, 0), (-12, 0), (-8, 5), (-4, 11), (6, 11), (10, 3), (12, 0), (30, 0)]
    _w, faces, _report = case(STRAIGHT, tris, [("apron", "pav", shapely.box(-30, 0, 30, 40))],
                              edge=edge)
    low = shapely.union_all([p for p, r in faces if r.role == "object_pad"])
    assert low.intersection(shapely.box(-30, 0.6, 30, 40)).area > 100.0


def test_the_survey_is_read_past_what_it_smears_at_a_wall():
    """KPHX 33.436219,-112.001835: the street behind a wall followed the survey 1 m down."""
    walls, _out, _report = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH + 1.0), [lot(STRAIGHT)])
    dem = Dem(shapely.box(-30, -40, 30, 0))
    y = np.array([0.7, 3.0, -0.2, -3.0, 20.0, -30.0])
    x = np.zeros(len(y))
    assert dem.z_many(x, y)[0] < HIGH - 1.5
    assert walls.past_smear(dem.z_many)(x, y) == pytest.approx([HIGH, HIGH, LOW, LOW, HIGH, LOW])


def test_low_ground_behind_a_building_in_the_yard_stays_low():
    """A building's back is no wall: the yard behind it is the yard."""
    house = upright([(-20, -7), (20, -7)], LOW - 0.5, HIGH + 6.0, False) + upright(
        [(-20, -30), (20, -30)], LOW - 0.5, HIGH + 6.0, True)
    assert case(STRAIGHT, house, [lot(STRAIGHT)])[0] is None


@pytest.mark.parametrize("see_through, holds", [(0.0, (0.0, 4.0)), (0.5, (0.0, 2.0)),
                                               (1.0, None)])
def test_a_wall_ends_where_its_railing_begins(see_through, holds):
    """Owner 2026-12-29: a picket fence on the wall at the Sky Train box is no second wall."""
    alpha = np.ones((64, 64))
    alpha[:int(64 * see_through)] = 0.0             # (the texture's top)
    ys = np.array([[0.0, 0.0, 4.0], [0.0, 4.0, 4.0]])
    uv = np.array([[(0, 0), (1, 0), (1, 1)], [(0, 0), (1, 1), (0, 1)]], float) * 0.999
    band = solid_bands(ys, uv, alpha)
    for low, high in band:
        if holds is None:
            assert low == high
        else:
            assert (low, high) == pytest.approx(holds, abs=0.26)


@pytest.mark.parametrize("floor", [LOW + 2.0, LOW + 3.0])
def test_a_ramp_between_two_walls_of_a_yard_keeps_its_own_ground(floor):
    """KMSO: a ramp a model draws, down between its walls: each wall holds the ground behind
    it up from the ramp, on both sides, and no point is on two levels."""
    left, right = [(-30, 0), (30, 0)], [(30, 6), (-30, 6)]
    line = shapely.box(-30, 0.0, 30, 6.0)
    ramp = wb.Surface("object_floor:ag0.0", 0, line, np.array(
        [[(-99, -99, floor), (99, -99, floor), (0, 99, floor)]]), 0.0)
    tris = np.array(solid(right, 0.3, HIGH + 0.3) + upright(left, LOW, HIGH + 0.3, False)
                    + upright(offset(left, -0.3), LOW, HIGH + 0.3, True), float)
    lots = [shapely.box(-30, 6, 30, 40), shapely.box(-30, -40, 30, 0)]
    dem = Dem(line)
    walls = wb.read((tris, np.zeros(len(tris), int)), [ramp], [
        (q, "groundside_pavement") for q in lots], dem, {}, LAW)
    faces = [(line, region("object_pad", ramp.ref, line)),
             *((q, region("groundside_pavement", "lot", q)) for q in lots)]
    out, report = wb.cut(faces, walls, [ramp], dem, region)
    assert report.shared == [] and wb.faults(report) == []
    assert np.median(walls.low) == pytest.approx(floor)
    body = shapely.union_all([p for p, r in out if r.ref == WALL_BODY_REF])
    assert body.intersection(shapely.box(-28, -1, 28, 1)).area > 15.0
    assert body.intersection(shapely.box(-28, 5, 28, 7)).area > 15.0


@pytest.mark.xfail(strict=True, reason="RULINGS 2026-12-29a/30a 5, not in the code: it lost a sure "
                   "wall (KMRY 36.586734,-121.850309) and 4 m of KPHX 33.434656,-112.006062")
def test_rule_5_two_faces_of_two_heights_with_open_ground_between_are_two_walls():
    """Owner 2026-12-29T23:28Z: one wall "only if they're the same height"."""
    line = STRAIGHT
    tris = solid(line, 0.0, HIGH - 1.0) + solid(offset(line, 0.8), 0.0, HIGH + 1.0)
    walls, _faces, _report = case(line, tris, [lot(line, 1.0)])
    assert len(walls.lengths()) == 2


def test_two_faces_under_a_metre_apart_are_one_wall():
    line = STRAIGHT
    tris = solid(line, 0.0, HIGH - 1.0) + solid(offset(line, 0.8), 0.0, HIGH + 1.0)
    walls, _faces, report = case(line, tris, [lot(line, 1.0)])
    assert not wb.faults(report)
    assert len(walls.lengths()) == 1
    assert np.allclose(walls.thick, 0.8) and np.allclose(walls.top, HIGH + 1.0)


def test_a_parapet_within_a_thick_wall_is_no_second_wall():
    """KPHX 33.434670,-112.003379: a lower face 1.7 m behind the front of a wall 2.2 m thick;
    a strip of the apron 1.2 m wide was left inside it, 3.6 m down."""
    walls, out, report = case(STRAIGHT, solid(STRAIGHT, 2.2, HIGH + 1.0) + upright(
        offset(STRAIGHT, 1.7), LOW - 1.0, HIGH - 1.0, True), [lot(STRAIGHT)])
    assert not wb.faults(report)
    assert np.allclose(walls.thick, 2.2, atol=1e-6) and len(set(walls.wall)) == 1
    assert shapely.union_all([p for p, r in out if r.role == "groundside_pavement"]
                             ).bounds[1] == pytest.approx(2.2, abs=0.01)


def test_two_walls_over_a_metre_apart_have_a_shelf_between():
    """3B: the shelf stands at the front wall's top."""
    line = STRAIGHT
    tris = solid(line, 0.2, LOW + 2.5) + solid(offset(line, 2.2), 0.2, HIGH + 1.0)
    walls, faces, report = case(line, tris, [lot(line, 2.6)])
    assert not wb.faults(report)
    front = np.abs(walls.front[:, 1]) < 0.01
    assert front.any() and (~front).any()
    assert np.allclose(walls.high[front], LOW + 2.5)
    assert any(r.ref.startswith(WALL_GROUND_REF) for _p, r in faces)


def test_nothing_drawn_behind_is_open_ground_to_twice_the_height():
    """1B: the ground there is the survey read past its smear, never over the top."""
    line = STRAIGHT
    walls, faces, report = case(line, solid(line, 0.2, HIGH - 1.0))
    assert not wb.faults(report)
    assert np.allclose(walls.high, HIGH - 1.0)
    behind = shapely.union_all([p for p, r in faces if r.ref.startswith(WALL_GROUND_REF)])
    assert behind.bounds[3] == pytest.approx(0.2 + 2.0 * (HIGH - 1.0 - LOW), abs=0.05)


@pytest.mark.parametrize("role", ["service_road", "apron", "groundside_pavement"])
def test_no_point_of_a_wall_is_on_both_sides_where_pavement_passes_its_end(role):
    """The wall stops in the middle of the pit's edge: the two sides meet past its end."""
    line = STRAIGHT
    half = [(-30, 0), (0.3, 0)]
    _w, faces, report = case(line, solid(half, 0.2, HIGH + 1.0), [lot(line, role=role)])
    assert not cut_faults(report)
    assert report.ends


@pytest.mark.parametrize("role, to, metres, stops", [
    ("apron", 30, 0.0, False), ("apron", 0.3, 30.0, True), ("service_road", 0.3, 30.0, False)])
def test_low_ground_meets_nothing_high_but_at_a_wall(role, to, metres, stops):
    """KPHX 33.434732,-111.992609: an apron 6.6 m up on the author's low ground past a wall's
    end, found by the height it was solved at.  The map says so; of aircraft pavement it stops the
    build, of the rest it is counted."""
    _w, _f, report = case(STRAIGHT, solid([(-30, 0), (to, 0)], 0.2, HIGH + 1.0),
                          [lot(STRAIGHT, role=role)])
    assert sum(t.long for t in report.touch) == pytest.approx(metres, abs=2.0)
    assert any("aircraft pavement on low ground" in f for f in wb.faults(report)) == stops


def test_a_wall_across_x_and_y_is_as_long_as_it_is():
    """KMSO 46.919926,-114.084995: a station per half metre of y made 36 m of a wall 30."""
    for line in (STRAIGHT, [(-20, -20), (20, 20)], [(-18, -24), (18, 24)]):
        walls, _f, _r = case(line, solid(line, 0.2, HIGH + 1.0), [lot(line)])
        assert sum(walls.lengths().values()) == pytest.approx(
            shapely.LineString(line).length, abs=1.5)


@pytest.mark.parametrize("deep", [0.05, 0.3, 1.5])
def test_a_needle_of_low_ground_at_a_wall_s_end_is_the_wall_s(deep):
    """KPHX 33.434764,-112.002427: a pad that ends in a needle where a wall stops: cut off
    at its tip it closed again, and stood on both sides of the wall in every round."""
    line = [(-30, 0), (0, 0)]
    pad = shapely.Polygon([(0, 0), (30, -deep), (30, -8), (0, -40), (-30, -40), (-30, 0)])
    lot_ = shapely.Polygon([*offset(line, 0.0), (30, 0), (30, 40), (-30, 40)])
    _w, faces, report = case(line, solid(line, 0.6, HIGH + 0.2), [
        ("object_pad", "object_floor:ag0.0#1", pad), ("groundside_pavement", "lot", lot_)])
    assert report.shared == [] and wb.faults(report) == []


def test_no_sliver_is_left_between_a_bent_wall_and_what_parts_its_end():
    """KPHX, five places: a wall drawn in chords of a few mm: its edge in the map has few
    points and must not stand off it before the last round."""
    a = np.linspace(0.0, np.pi / 2, 60)
    line = np.c_[-20.0 * np.cos(a), 20.0 * np.sin(a) - 20.0]
    _w, faces, report = case(line, solid(line, 0.6, HIGH + 0.2), [
        ("groundside_pavement", "lot", shapely.box(-40, -40, 40, 40))], pit_to=-40.0)
    assert wb.faults(report) == []
    wall = [p for p, r in faces if r.ref == WALL_BODY_REF]
    assert sum(len(p.exterior.coords) for p in wall) < 110


def test_low_ground_runs_on_to_the_wall_over_open_ground():
    """9 m of ground nobody drew before the wall are the low ground's (KPHX, a ramp that
    ends short of the terminal's wall, the road behind it higher)."""
    line = STRAIGHT
    short = [tuple(p) for p in offset(line, -9.0)]
    _w, faces, report = case(line, solid(line, 0.3, HIGH + 1.0), [lot(line, 0.6)], edge=short)
    assert not wb.faults(report)
    assert reaches(faces, "object_floor", line) > 0.99


def test_a_taxiway_in_place_of_its_bridge_never_meets_the_road_under_it():
    """KPHX 33.434721,-112.005047: on stage 1's map the author's road, 5.4 m down, was carried to
    a wall along the edge of the taxiway that stands in for the bridge over it."""
    short = [tuple(p) for p in offset(STRAIGHT, -9.0)]
    way = ("cross_connector", "deck", shapely.box(20, -8, 30, 40))
    tris = solid(STRAIGHT, 0.3, HIGH + 1.0)
    assert len(case(STRAIGHT, tris, [lot(STRAIGHT, 0.6), way], edge=short)[2].met) > 0
    with stage_one():
        _w, faces, report = case(STRAIGHT, tris, [lot(STRAIGHT, 0.6), way], edge=short)
    assert wb.faults(report) == [] and report.given == 0.0
    road, deck = (shapely.union_all([p for p, r in faces if r.ref.startswith(ref)])
                  for ref in ("object_floor", "deck"))
    assert road.distance(deck) > 0.5


def test_pavement_that_keeps_all_of_it_loses_nothing():
    line = STRAIGHT
    stub = lot(line, 0.1, role="stub")
    _w, faces, report = case(line, solid(line, 0.2, HIGH + 1.0), [stub])
    assert not wb.faults(report)
    assert sum(p.area for p, r in faces if r.role == "stub") == pytest.approx(
        stub[2].area, abs=0.01)


@pytest.mark.parametrize("step", [0.8, 1.3])
@pytest.mark.parametrize("over, wall", [(0.0, True), (9.0, False)])
def test_a_low_step_beside_a_pad_is_a_wall_s_and_no_building_front_s(monkeypatch, step, over, wall):
    """KBIL 45.803757943,-108.535071097: retaining walls of 0.8 to 1.3 m, their top at the ground
    they hold; KMSO 46.925078,-114.091757: a hangar's foundation 1.1 m under the survey is no
    low ground."""
    monkeypatch.setitem(globals(), "HIGH", LOW + step)
    line = STRAIGHT
    walls, faces, report = case(line, solid(line, 0.3, LOW + step + over), [lot(line, 0.6)],
                                pad_=not wall)
    assert not wb.faults(report)
    assert (walls is not None) == wall
    if wall:
        assert len(walls.lengths()) == 1
        assert reaches(faces, "object_floor", line) > 0.99
        assert reaches(faces, "lot", offset(line, 0.3)) > 0.99


def test_a_building_front_is_as_high_as_its_highest_face(monkeypatch):
    """KBIL 45.803955,-108.542803: a face as low as the ground stands before the front of a
    building, 0.6 m over a pad that met the apron there."""
    monkeypatch.setitem(globals(), "HIGH", LOW + 0.8)
    tris = solid(STRAIGHT, 0.1, LOW + 0.8) + solid(offset(STRAIGHT, 0.2), 0.3, LOW + 5.0)
    walls, _faces, _rep = case(STRAIGHT, tris, [lot(STRAIGHT, 0.6)], pad_=True)
    assert walls is None


def test_an_apron_never_comes_past_a_wall_to_the_low_ground():
    """KMRY 36.591119,-121.857347: between the two faces of a hollow wall the yard's floor runs
    on; the apron behind the second one, carried through a gap in that, touched it and
    took its height, 4.1 m down, with the taxiways."""
    second = [t for a, b in ((-30, 0), (0.6, 30)) for t in solid([(a, 5), (b, 5)], 0.4, HIGH + 1.0)]
    floor = [(-30, 0), (-30, 3.5), (0, 3.5), (0, 0), (30, 0)]
    apron = ("apron", "stand", shapely.box(-30, 5.6, 30, 40))
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.4, HIGH + 1.0) + second, [apron],
                             edge=floor)
    assert wb.faults(report) == []
    stand = shapely.union_all([p for p, r in faces if r.role == "apron"])
    assert stand.bounds[1] > 4.5
    assert stand.distance(shapely.union_all([p for p, r in faces if r.role == "object_pad"])) > 0.25


def test_the_build_stops_on_a_point_on_both_sides():
    report = wb.CutReport(shared=[(1.0, 2.0)], folded=1, lost={"stub": 3.0},
                           met=[("stand", "yard", (1.0, 2.0))])
    assert len(wb.faults(report)) == 4


def test_a_wall_beside_a_ramp_is_one_where_the_two_levels_cross():
    """KPHX 33.434832,-112.007430: pavement behind a wall met the ramp in front of it where
    the ramp comes to the pavement's level, and was pulled down to it."""
    tris = np.array(solid(STRAIGHT, 0.4, HIGH + 1.0, foot=LOW - 4.0), float)
    ramp = shapely.box(-30, -10, 30, 0)
    z = [LOW - 1.0, HIGH + 0.8, HIGH + 0.8, LOW - 1.0]        # (crosses 698 at x = -1.0)
    shape = Shape("pad", 0, 0, ((-30, -10), (30, -10), (30, 0), (-30, 0)), tuple(z), cls="plan")
    lot_z = Shape("pad", 0, 0, ((-30, 0), (30, 0), (30, 40), (-30, 40)), (698.0,) * 4, cls="plan")
    yard = shapely.box(-30, 0, 30, 40)
    walls = wb.read((tris, np.zeros(len(tris), int)), [
        wb.Surface("ramp", 0, ramp, shape.triangles(), 0.0),
        wb.Surface("yard", 0, yard, lot_z.triangles(), 0.0)], [], Dem(ramp), {}, LAW)
    x = np.sort(walls.front[:, 0])
    # (within half a metre of each other they are one level: 8.8 m of the ramp)
    assert np.diff(x).max() < 10.0 and x[0] < -28 and x[-1] > 28
    assert np.sum(np.diff(x) > 1.0) == 1


def test_an_apron_is_as_drawn_and_ends_at_the_wall_it_comes_to():
    """No wall work takes aircraft pavement (master 2026-12-30): of two walls the one at its
    edge is the step, none stands in the midst of it."""
    second = solid([(-30, -4), (30, -4)], 0.4, HIGH + 1.0)
    apron = ("apron", "stand", shapely.box(-30, -3.4, 30, 40))
    walls, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.4, HIGH + 1.0) + second, [apron],
                                edge=[(-30, -4), (30, -4)])
    assert wb.faults(report) == [] and walls.front[:, 1].max() < -3.5
    stand = shapely.union_all([p for p, r in faces if r.role == "apron"])
    assert stand.bounds[1] == pytest.approx(-3.6, abs=0.05) and stand.area > 2590.0


def test_a_taxiway_s_edge_beside_a_wall_keeps_its_own_corners_and_no_other_points():
    """KBIL 45.801681,-108.522210: points the ground beside it left on its straight edge."""
    ring = [(0, 0), (6, 0), (9.8, 0), (10, 0), (20, -1), (20, 10), (0, 10)]
    own = shapely.Polygon([ring[0], *ring[3:]])
    body = shapely.box(5, -1.6, 15, -1.2)
    ground = shapely.box(-5, -5, 25, 12).difference(shapely.Polygon(ring)).difference(body)
    got = wb._noded({0: shapely.Polygon(ring), 1: ground}, body, set(), own.boundary, True)
    assert [set(p.exterior.coords) for k, p in got if k == 0] == [set(own.exterior.coords)]


@pytest.mark.parametrize("gap, want", [(0.0, 2.16), (0.3, 2.0)])
def test_a_coping_is_the_top_of_its_wall(gap, want):
    """KBIL 45.803677,-108.540953: slabs 0.16 m thick on the walls, 5 cm over each side."""
    from auto_patch_v2.airport.authored_ground import _coped
    body, slab = (_sides(w, a, h) for w, a, h in ((0.17, 0.0, 2.0), (0.22, 2.0 + gap, 2.16 + gap)))
    assert _coped(body, slab)[..., 1].max() == pytest.approx(want)


def _sides(w, low, high):
    """The two long sides of a slab 20 m long, height as the second axis."""
    out = []
    for z in (-w, w):
        a, b, c, d = (-10, low, z), (10, low, z), (10, high, z), (-10, high, z)
        out += [(a, b, c), (a, c, d)]
    return np.array(out, float)


@pytest.mark.parametrize("point", [
    pytest.param((20.0, 0.004), id="4 mm off the wall's edge"),
    pytest.param((20.0, 0.00001), id="no distance off it")])
def test_no_triangle_of_the_ground_at_a_wall_is_thinner_than_a_centimetre(point):
    """KPHX 33.434877,-111.994222: 0.01 mm between a point and a wall's edge, and the ground
    solve ran 300 m down."""
    body = shapely.box(0, -1, 40, 0)
    ground = {0: shapely.Polygon([(0, 0), (40, 0), (40, 10), point, (0, 10)]),
              1: shapely.Polygon([(40, 10), point, (0, 10)])}
    assert wb._needles(ground.values())
    got = wb._noded(ground, body, set(), shapely.LineString(), True)
    assert not wb._needles([p for _k, p in got])
    assert sum(p.area for _k, p in got) == pytest.approx(400.0 + 40.0, abs=0.2)


def test_a_wall_s_corner_a_few_centimetres_long_is_one_point():
    """KPHX 33.434742,-112.006595: its short side seen edge on from across a road."""
    body = shapely.Polygon([(0, 0), (0.06, 0.0), (0.06, -1), (0, -1)]).union(
        shapely.box(-1, -1, 0, 0))
    ground = {0: shapely.Polygon([(0, 0), (0.06, 0), (9, 0.03), (9, 0.4), (4, 0.3)])}
    assert wb._needles(ground.values())
    got = wb._noded(ground, body, set(), shapely.LineString(), True)
    assert not wb._needles([p for k, p in got if k == 0])
    report = wb.CutReport()
    assert wb.faults(report) == []
    report.needles = wb._needles(ground.values())
    assert "under 10 mm wide at a wall" in wb.faults(report)[0]


def test_ground_between_two_tips_a_hair_apart_is_none():
    """CYYZ 43.69088,-79.62384: the ground ran on 2 cm wide between the tips of two holes, and
    each turn moved the needle beside them to the next."""
    holes = ([(-0.99, 1.0), (-1.051, 1.0), (-0.004, 0.014)],
             [(1.51, 0.0), (0.011, 0.0), (4.51, -4.239), (4.51, -3.0)])
    ground = {0: shapely.Polygon([(-19, 11.5), (-19, 20.5), (-17, 21.5), (14, -12.4)], holes),
              1: shapely.Polygon(holes[0]), 2: shapely.Polygon(holes[1])}
    got = wb._noded(ground, shapely.box(-20, -40, 20, -39), set(), shapely.LineString(), True)
    assert not wb._needles([p for k, p in got if k >= 0])
    assert sum(p.area for k, p in got if k >= 0) == pytest.approx(
        sum(p.area for p in ground.values()), abs=0.05)


@pytest.mark.parametrize("before", [0.012, 0.02, 0.05, 0.2])
def test_low_ground_stands_back_from_pavement_that_comes_through_a_wall(before):
    """KBNA 36.12235,-86.66631: a taxiway's corner stands in a wall, 1 cm from its front; the
    wall was no wall there and the yard touched the taxiway.  No hole is left between."""
    taxiway = ("secondary_parallel", "taxi", shapely.Polygon([
        (-30, 40), (-30, 0.6), (-6, 0.6), (0, before), (6, 0.6), (30, 0.6), (30, 40)]))
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH + 1.0), [taxiway])
    assert wb.faults(report) == []
    of = {role: shapely.union_all([p for p, r in faces if r.role == role])
          for role in ("object_pad", "secondary_parallel", "retaining_wall")}
    assert of["object_pad"].distance(of["secondary_parallel"]) > min(before, 0.04) - 1e-3
    assert shapely.union_all(list(of.values())).area == pytest.approx(60.0 * 80.0, abs=1e-3)


def test_two_corners_of_a_front_do_not_chase_each_other():
    """LPPT -9.12994,38.78602: two corners half a metre apart, each 8 mm off the line past the
    other: moved to it in turn they were never done.  Away from it is nearer, and enough."""
    wall = [(-0.64, -3.998), (-0.236, 0.502), (0.147, 1.002), (0.225, 1.502), (3.292, 21.002),
            (-1.359, -3.42)]
    yard = shapely.Polygon([(-20.162, 25.002), (3.838, 22.002), (-4.162, -30.998),
                            (-60.0, -22.698)], [wall])
    got = [p for k, p in wb._noded({0: yard}, shapely.Polygon(wall), set(),
                                   shapely.LineString(), True) if k == 0]
    assert not wb._needles(got)
    at = shapely.points(shapely.get_coordinates(got))
    assert all(shapely.distance(at, shapely.Point(p)).min() < 0.005 for p in wall)


@pytest.mark.parametrize("corner", [-6.0, -3.96, 5.0])
@pytest.mark.parametrize("left", [0.0, 0.002, 0.004, 0.008])
def test_the_sides_stay_apart_where_pavement_leaves_a_hair_of_a_wall(corner, left):
    """KMEM -89.97013,35.05224: of a wall 0.5 m thick a taxiway left 1 cm, less and less: where
    it ended the yard before it and the taxiway behind it had one point."""
    edge = [(x, left + 0.0043 * (x - corner)) for x in (-30.0, corner, 30.0)]
    taxiway = ("stub", "taxi", shapely.Polygon([(-30, 50), *edge, (30, 50)]))
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH + 1.0), [taxiway], pit_to=-60.0)
    assert cut_faults(report) == [] and report.ends == 0
    before = shapely.box(6, -60, 28, 50)    # (further west the taxiway covers all of the wall)
    of = {role: shapely.union_all([p for p, r in faces if r.role == role]).intersection(before)
          for role in ("object_pad", "stub")}
    assert of["object_pad"].distance(of["stub"]) > 0.15
    assert taxiway[2].intersection(before).difference(of["stub"]).area < 1e-3


def test_a_corner_of_pavement_that_stays_is_no_other_point_beside_it():
    """KTUL -95.88481,36.21423: ground carried to a junction had a point 2.1 cm from the
    junction's own corner; the corner went to it, and with it 2 cm of an edge of 41 m."""
    way = shapely.Polygon([(0, 0), (37.5, -17), (37.5, -40), (-2.2222, -40)])
    carried = shapely.Polygon([(-0.955, 0.0), (-0.01447, -0.02104), (-0.00119, -0.02133),
                               (-2.2222, -40), (-3.177, -40)])
    apron = shapely.Polygon([(-0.955, 0.0), (-0.01447, -0.02104), (-0.00119, -0.02133), (0, 0),
                             (37.5, -17), (37.5, 10), (-0.955, 10)])
    wall = shapely.Polygon([(-0.955, 10), (-0.955, 0), (-3.177, -40), (-3.777, -40),
                            (-1.555, 0), (-1.555, 10)])
    got = wb._noded({0: way.union(carried), 1: apron}, wall, set(), way.boundary)
    assert way.difference(shapely.union_all([p for k, p in got if k == 0])).area < 0.01


def test_a_wall_goes_on_along_a_hollow_behind_it():
    """KPHX 33.436165,-111.997593: our yard's level drawn on behind the terminal's back wall for
    14 m, low on both sides, and the wall was left out there."""
    edge = [(-30, 0), (-7, 0), (-7, 7), (7, 7), (7, 0), (30, 0)]
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH + 1.0),
                             [("service_road", "pav", shapely.box(-30, 0, 30, 40))], edge=edge,
                             ours=True)
    assert wb.faults(report) == []
    body = shapely.union_all([p for p, r in faces if r.role == "retaining_wall"])
    assert body.intersection(shapely.LineString([(-29, 0.3), (29, 0.3)])).length > 57.9
    low = shapely.union_all([p for p, r in faces if r.role == "object_pad"])
    assert low.intersection(shapely.box(-30, 0.7, 30, 40)).area < 1.5


def _walls_of(faces):
    """The walls of ``faces`` with a yard at ``LOW`` before y = 0."""
    return wb.read(faces, [wb.Surface(
        "a", 0, shapely.box(-30, -40, 30, 0), Shape("pad", 0, 0, (
            (-30.0, -40.0), (30.0, -40.0), (30.0, 0.0), (-30.0, 0.0)), (LOW,) * 4,
            cls="level pad").triangles(), 0.0)], [],
        Dem(shapely.box(-30, -40, 30, 0)), {}, LAW)


def test_piers_on_the_higher_ground_are_no_wall_of_it():
    """KPHX 33.436182,-112.000180: 1.5 m of pier on the road behind the terminal's back wall."""
    pier = solid([(-1, 3), (1, 3)], 1.3, HIGH + 5.0, foot=HIGH - 0.6)
    w, _f, _r = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH + 1.0) + pier, [lot(STRAIGHT)])
    assert w.back[:, 1].max() < 1.0


@pytest.mark.parametrize("across, boxes, wall", [
    (2.4, False, False), (20.0, False, True), (2.4, True, True)])
def test_a_post_that_stands_alone_is_no_wall(across, boxes, wall):
    """KPHX 33.434367,-111.989082: a road and a pad were carried 9 m out to the round posts
    of an elevated track, and a taxiway 300 m off came down with them."""
    way = np.linspace(0.0, 2.0 * np.pi, 17)
    ring = np.c_[across / 2.0 * np.cos(way), 0.2 + 1.2 * np.sin(way)]
    post = upright(ring, LOW - 5.0, HIGH + 9.0, True)
    if boxes:                       # (KMRY 36.582480,-121.838645: each its own height)
        post = [t for k in range(-10, 11) for t in solid(
            [(2.4 * k, 0), (2.4 * k + 2.4, 0)], 1.6, HIGH + 2.0 + 0.3 * (k % 3))]
    assert (_walls_of((np.array(post), np.zeros(len(post), int))) is not None) == wall


def level(polygon, z, road=False):
    """The author's ground, a plan at one height."""
    ring = tuple(polygon.exterior.coords)[:-1]
    return wb.Surface(f"object_floor:ag0.{z}", 0, polygon, Shape(
        "pad", 0, 0, ring, (z,) * len(ring), cls="level pad").triangles(), 0.0, road=road)


def stand(tris, his=(), ours=(), dem=None):
    """How many metres of wall there are among the faces ``tris``, ``his`` ground and ``ours``
    beside them."""
    t = np.array(tris, float).reshape(-1, 3, 3)
    b = wb.read((t, np.zeros(len(t), int)), list(his), list(ours),
                dem or Dem(shapely.box(900, 900, 901, 901)), {}, LAW)
    return 0.0 if b is None else sum(b.lengths().values())


class Slope:
    """The survey: ``low`` before y = 0, ``high`` behind, ``wide`` metres of smear either side."""

    def __init__(self, low, high, wide=4.0):
        self.low, self.high, self.wide = low, high, wide

    def z_many(self, _x, y):
        return self.low + (self.high - self.low) * np.clip(
            (np.asarray(y, float) / self.wide + 1) / 2, 0, 1)


YARD, BACK = shapely.box(-30, -40, 30, 0), shapely.box(-30, 0.2, 30, 40)


def test_a_sloping_face_far_overhead_is_no_wall_at_the_ground():
    """One triangle 200 m long that climbs 12 m, its low edge 5 m over flat ground: read as
    one it had its foot in the ground at its high end."""
    face = [[(-100, 0, LOW + 5), (100, 0, LOW + 17), (100, 0, LOW + 20)],
            [(-100, 0, LOW + 5), (100, 0, LOW + 20), (-100, 0, LOW + 8)]]
    c = wb._columns(np.array(face, float), np.zeros(2, int))
    at = (c.at[:, 0] + 100) / 200
    assert np.allclose(c.foot, LOW + 5 + 12 * at, atol=0.1)
    assert np.allclose(c.top, LOW + 8 + 12 * at, atol=0.1)
    assert stand(face, [level(shapely.box(-100, -20, 100, 20), LOW)]) == 0.0


@pytest.mark.parametrize("model", [True, False])
def test_a_road_in_a_trench_has_a_wall_where_a_model_shows_one(model):
    """5 m under an apron; with no model there is no wall and no step."""
    got = stand(solid(STRAIGHT, 0.2, HIGH) if model else [], ours=[
        (YARD, "service_road"), (BACK, "apron")], dem=Slope(LOW, HIGH))
    assert got == pytest.approx(60.0, abs=2.0) if model else got == 0.0


@pytest.mark.parametrize("role, ref, to", [
    ("graded_strip", "deck_carve:author2.1.0:floor#4", 0.9), ("service_road", "road", 0.45)])
def test_what_lies_low_is_no_ground_behind_the_wall(role, ref, to):
    """KPHX 33.434684,-112.005438: a strip of the street under a bridge between a wall and the
    taxiway it holds, 5 m up; 33.435596,-112.026505: 8 cm of the road before a wall left behind
    it shared the points of the author's ground there, and the road rose 3 m to it."""
    strip = (role, ref, shapely.box(-30, -0.01, 30, to))
    walls, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.3, HIGH + 1.0), [
        strip, ("junction", "way", shapely.box(-30, to, 30, 40))],
        edge=[(-30, -0.01), (30, -0.01)])
    assert walls is not None and not wb.faults(report)
    assert reaches(faces, "way", offset(STRAIGHT, 0.3)) > 0.99
    assert not [p for p, r in faces if r.ref == ref and p.representative_point().y > 0.0]


def test_a_step_between_two_plans_of_his_stands_at_their_edge():
    """KMRY 36.582181,-121.832338: his level ground beside his pit, 29 m, no model there: one
    shared point sloped the ground into the pit; so did a step of two structures' heights."""
    def plan(n, structure, box, z):
        ring = tuple(box.exterior.coords)[:-1]
        return Shape("pad", structure, n, ring, (z,) * len(ring), cls="level pad")
    high, pit = plan(0, 0, shapely.box(-30, 0, 30, 40), HIGH), plan(
        1, 1, shapely.box(-10, -20, 10, 0), LOW - 1.0)
    ground = types.SimpleNamespace(ground=lambda: [high, pit], added=(), bridge_ends=(),
                                   of=lambda *_k: [], walls=None)
    lies = {0: 0.0, 1: 1.0}
    surfaces = [wb.Surface(f"object_floor:ag{s.structure}.{s.n}", s.structure, s.polygon,
                           s.triangles(), lies[s.structure]) for s in (high, pit)]
    dem = Dem(shapely.box(-10, -20, 10, 0))
    walls = wb.read(_wall_faces(ground, lies, LAW), surfaces, [], dem, lies, LAW)
    faces, report = wb.cut([(s.polygon, region("object_pad", s.ref, s.polygon))
                            for s in surfaces], walls, surfaces, dem, region)
    assert not wb.faults(report) and report.steps == 0.0
    up, down = (next(p for p, r in faces if r.ref.startswith(s.ref)) for s in surfaces)
    assert not {*up.exterior.coords} & {*down.exterior.coords}
    # (his pit keeps all of its ground, and the step is as wide as a sheet)
    assert down.area == pytest.approx(400.0, abs=3.0) and 0.1 < up.distance(down) < 0.6


def test_a_bridge_on_piers_over_a_road_has_no_wall():
    beams = [t for y in (0, 3, 6, 9) for t in solid(
        [(-30, y), (30, y)], 0.8, LOW + 7.5, foot=LOW + 6.0)]
    piers = [t for x in (-15, 0, 15) for t in solid([(x, 0), (x + 1, 0)], 9.8, LOW + 6.0)]
    assert stand(beams + piers, [level(shapely.box(-30, -20, 30, 30), LOW, road=True)]) == 0.0


@pytest.mark.parametrize("rise, wall", [(3.0, True), (0.8, False)])
def test_with_open_ground_behind_the_survey_says_if_a_wall_holds_any(rise, wall):
    got = stand(solid(STRAIGHT, 0.3, LOW + 4.0), ours=[(YARD, "service_road")],
                dem=Slope(LOW, LOW + rise))
    assert (got > 50.0) == wall


def test_a_wall_in_open_ground_is_none_of_ours():
    """Nothing drawn within 5 m of it (a road's level was carried 17 m to 3 m of a terrace's
    wall that stood alone, KMRY 36.584206,-121.831980)."""
    dem = Slope(LOW, HIGH)
    assert stand(solid(STRAIGHT, 0.3, HIGH), dem=dem) == 0.0
    assert stand(solid([(-1.5, 0), (1.5, 0)], 0.3, HIGH), [
        level(shapely.box(-30, -40, 30, -17), LOW, road=True)], dem=dem) == 0.0


def test_a_wall_inside_a_garage_parts_nothing():
    walls = solid(STRAIGHT, 0.3, LOW + 3.0) + solid(offset(STRAIGHT, 8.0), 0.3, LOW + 3.0)
    assert stand(walls, [level(shapely.box(-30, -20, 30, 30), LOW)]) == 0.0


def test_a_picket_fence_on_a_wall_is_the_same_wall():
    """The wall's two faces, its parapet's and a fence half a metre behind: one wall."""
    tris = solid(STRAIGHT, 0.5, HIGH) + solid(STRAIGHT, 0.5, HIGH + 1.0, foot=HIGH) + solid(
        offset(STRAIGHT, 0.9), 0.0, HIGH + 2.0, foot=HIGH)
    w = wb.read((np.array(tris, float), np.zeros(len(tris), int)), [
        level(YARD, LOW), level(shapely.box(-30, 1.0, 30, 40), HIGH)], [],
                Slope(LOW, HIGH), {}, LAW)
    assert len(w.lengths()) == 1 and np.allclose(w.front[:, 1], 0.0)


def test_a_wall_in_panels_has_no_gaps():
    """KMSO 46.919956,-114.084857: every other panel's foot was 0.9 m over our ground, half a
    metre under his floor, and the ramp's floor stood 3.3 m up in the gaps between."""
    tris = [t for k in range(-10, 10) for t in solid(
        [(3 * k, 0), (3 * k + 3, 0)], 0.3, HIGH, foot=LOW + (0.5 if k % 2 else 0.95))]
    assert stand(tris, [level(YARD, LOW), level(BACK, HIGH)]) == pytest.approx(60.0, abs=1.0)


def test_the_outer_wall_of_a_ramp_is_its_own_and_not_the_next_ones():
    """KMRY 36.591607,-121.857273: a road 11 m wide with open ground 4 m under it on one side
    and a floor 2 m over it on the other; the step on the far side was taken for the outer
    wall's, 124 m of it."""
    tris = solid([(-30, 0), (30, 0)], 0.6, HIGH + 1.0) + solid(
        [(-30, 11.5), (30, 11.5)], 0.6, HIGH + 7.0)
    got = stand(tris, [level(shapely.box(-30, 0.6, 30, 11.5), HIGH, road=True),
                       level(shapely.box(-30, 11.5, 30, 14), HIGH + 2.0),
                       level(shapely.box(-30, 16, 30, 40), HIGH + 4.0)], dem=Slope(LOW, HIGH))
    assert got > 110.0


@pytest.mark.parametrize("role, tilt, wall", [
    ("apron", 0.0, False), ("service_road", 0.0, False), ("apron", 2.5, True)])
def test_pavement_comes_to_a_level_pad_of_ours_whatever_stands_there(role, tilt, wall):
    """KPHX 33.436312,-111.993698 and KMRY 36.587302,-121.849923: a screen, and a terminal's
    front, on our floor beside a model, the apron's survey 1.9 m over it; the floor is what
    the apron is held to.  A ramp's floor (``tilt``) is not at grade: its walls hold."""
    floor = level(shapely.box(-30, -40, 30, 0), LOW + 1.9)._replace(pad=True, ours=True)
    faces = floor.faces.copy()
    faces[..., 2] += tilt * (faces[..., 0] < 0)
    got = stand(solid([(0, 0), (30, 0)], 0.2, HIGH - 1.0, foot=LOW + 1.5),
                [floor._replace(faces=faces)], [(shapely.box(-30, 0, 30, 40), role)],
                dem=Slope(LOW + 1.9, LOW + 3.8))
    assert (got > 20.0) == wall


def test_the_open_ground_beside_a_wall_is_no_pavement():
    """KMRY 36.582183,-121.833109: read as pavement it was one with the road beside it, which
    came 3.4 m down to the foot of the wall."""
    _walls, faces, _report = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH + 1.0))
    roles = {r.role for _p, r in faces if r.ref.startswith(WALL_GROUND_REF)}
    assert roles and not roles & {*pavement_roles(LAW), *road_family_roles(LAW)}


@pytest.mark.parametrize("gap, wall", [(0.0, False), (0.5, True)])
def test_a_wall_between_two_aprons_stands_where_the_map_parts_them(gap, wall):
    """KBIL 45.803846,-108.542063: without it the lower apron rose 0.3 m to the other, and the
    ramp beside it with it.  Through one apron there is none."""
    two = [(shapely.box(-30, -40, 30, 0), "apron"), (shapely.box(-30, gap, 30, 40), "apron")]
    assert (stand(solid(STRAIGHT, 0.3, HIGH), [], two, dem=Slope(LOW + 3.4, HIGH)) > 50.0) == wall


def slab(line, at, to, z):
    """Two flat faces ``at`` to ``to`` behind ``line``: what a model draws there."""
    a, b = offset(line, at), offset(line, to)
    q = [(*a[0], z), (*a[-1], z), (*b[-1], z), (*b[0], z)]
    return [(q[0], q[1], q[2]), (q[0], q[2], q[3])]


def bodies(flats, over=0.0, thick=0.5, top=HIGH, more=()):
    tris = solid(STRAIGHT, thick, top) + list(more)
    pit = shapely.Polygon([*STRAIGHT, (30, -40), (-30, -40)])

    class Survey(Dem):
        def z_many(self, x, y):
            z = super().z_many(x, y)
            return z + over * (z > LOW + 0.1)

    ring = tuple(pit.exterior.coords)[:-1]
    low = Shape("pad", 0, 0, ring, (LOW,) * len(ring), cls="level pad")
    p = _treads(np.array(tris, float), np.array(flats, float))
    return wb.read((np.array(tris, float), np.zeros(len(tris), int)),
                   [wb.Surface("object_floor:ag0.0", 0, pit, low.triangles(), 0.0)],
                   [], Survey(pit), {}, LAW, (p, np.zeros(len(p), int)))


def test_where_the_model_draws_the_ground_behind_its_wall_ours_has_no_wall():
    """KMRY 36.582611,-121.831465: the terraces of a model; the ground under them is natural."""
    walls = bodies(slab(STRAIGHT, 0.5, 16.0, HIGH - 0.3), over=2.0)
    assert walls.drawn.all() and walls.cut_ours() is None


@pytest.mark.parametrize("uphill", [0.75, 0.0])
def test_each_row_of_a_terrace_stands_on_the_top_of_the_row_below(uphill):
    """KMRY 36.582274,-121.832910: four rows 4 m apart, the author's ground deep under them; on
    flat ground they are the storeys of a building."""
    rows = [offset(STRAIGHT, 4.0 * k) if k else STRAIGHT for k in range(4)]
    tris = [t for k, r in enumerate(rows) for t in solid(
        r, 0.5, LOW + 3.0 * k + 3.0, foot=LOW + 3.0 * k - 0.4)]
    flats = [t for k, r in enumerate(rows) for t in slab(r, 0.5, 4.0, LOW + 3.0 * k + 2.8)]
    p = _treads(np.array(tris, float), np.array(flats, float))
    dem = types.SimpleNamespace(z_many=lambda _x, y: LOW + uphill * np.clip(y, 0.0, 20.0))
    walls = wb.read((np.array(tris, float), np.zeros(len(tris), int)), [
        level(shapely.box(-30, 3.0, 30, 30), LOW - 1.0)], [
        (YARD, "service_road")], dem, {}, LAW, (p, np.zeros(len(p), int)))
    if not uphill:
        assert walls is None
        return
    row = np.round(walls.front[:, 1] / 4.0).astype(int)
    assert set(row) == {0, 1, 2, 3} and (walls.toward[:, 1] > 0.9).all()
    assert np.allclose(walls.low, np.where(row > 0, LOW + 3.0 * row - 0.2, LOW), atol=0.1)
    assert np.allclose(walls.high, LOW + 3.0 * row + 2.9, atol=0.15)


@pytest.mark.parametrize("flats", [
    slab(STRAIGHT, -0.2, 0.8, HIGH),            # a coping that laps over the wall
    slab(STRAIGHT, 0.5, 4.0, HIGH),             # a walk along its top, open ground past it
    slab(STRAIGHT, 0.5, 16.0, HIGH) + slab(STRAIGHT, 0.5, 16.0, HIGH + 3.0),    # a storey
    slab(STRAIGHT, 0.5, 16.0, HIGH + 3.0)])      # a roof over it
def test_a_coping_a_floor_below_and_a_roof_take_no_wall_away(flats):
    assert len(bodies(flats)) > 100


def test_a_roof_and_a_walls_own_top_are_no_ground_behind_it():
    """KPHX 33.436139,-112.000379: the terminal's roof 12 m over the ground took 100 m of its
    wall away; 33.434772,-112.002148: a wall 2.2 m thick, its top 2 m over the ground."""
    roof = solid(STRAIGHT, 0.5, HIGH + 12.0, foot=HIGH + 8.0)
    assert len(bodies(slab(STRAIGHT, 0.5, 16.0, HIGH + 12.0), more=roof)) > 100
    assert len(bodies(slab(STRAIGHT, 0.0, 2.2, HIGH + 2.0), thick=2.2, top=HIGH + 2.0)) > 100


def test_a_floor_behind_less_than_half_of_a_wall_takes_none_of_it_away():
    walls = bodies([[(0.4 * x, y, z) for x, y, z in t] for t in slab(STRAIGHT, 0.5, 16.0, HIGH)])
    assert len(walls) > 100


def test_the_floor_of_a_yard_before_a_wall_is_no_ground_behind_it():
    """KMSO 46.919811,-114.084779: the model draws the yard at the wall's foot."""
    assert len(bodies(slab(STRAIGHT, -8.0, 0.0, LOW))) > 100


def test_a_hair_of_low_ground_down_the_back_of_a_wall_goes_at_once():
    """KMRY 36.591339,-121.857266: it went by 1.3 m a turn, and the turns ran out."""
    wall = shapely.box(0, 0, 20, 0.5)
    hair = shapely.Polygon([(0, 0.5), (20, 0.5), (0, 0.55)])
    pad = shapely.Polygon([(20, 0.5), (30, 0.5), (30, 9), (0, 9), (0, 0.55)])
    faces = [(wall, region("retaining_wall", WALL_BODY_REF, wall)),
             (hair, region("service_road", "road", hair)), (pad, region("object_pad", "pad", pad))]
    sides = types.SimpleNamespace(low=lambda i, _xy: i == 1)
    lose, _wedges = wb._parted_ends(faces, sides, [0, 1, 2], wall)
    assert hair.difference(lose[1]).area < 1e-6


def test_a_wall_runs_out_to_the_head_of_its_ramp():
    """KMSO 46.920146,-114.085069: 0.6 m of it at the head, and as low a kerb alone is none."""
    his = [level(shapely.box(-10, -40, 50, 0.1), LOW),
           *(level(shapely.box(10 * k, 0.1, 10 * k + 10, 30), HIGH - k) for k in range(5))]
    head = solid([(40, 0), (50, 0)], 0.2, LOW + 1.05, foot=LOW + 0.45)
    ramp = [t for k in range(4) for t in solid([(10 * k, 0), (10 * k + 10, 0)], 0.2, HIGH - k)]
    assert stand(ramp + head, his) == pytest.approx(50.0, abs=1.5)
    assert stand(head, his) == 0.0


def test_high_ground_that_ends_in_the_wall_is_held_by_it():
    """KPHX 33.434839,-111.998042: of the pad behind the wall along a street there is a strip 1.2 m
    wide, in the wall's own 2.2 m, and a floor at the street's level behind that.  It is one wall,
    read from the side the survey is low on."""
    his = [level(shapely.box(-30, -40, 30, 0.5), LOW),
           level(shapely.box(-30, 0.5, 30, 1.7), HIGH)._replace(pad=True),
           level(shapely.box(-30, 1.7, 30, 60), LOW)]
    assert stand(solid([(-30, 0), (30, 0)], 2.2, HIGH + 1.0), his, dem=Slope(
        LOW + 4.0, HIGH)) == pytest.approx(60.0, abs=3.0)


def test_a_pier_of_the_storey_above_leaves_no_gap_in_a_wall():
    """KPHX 33.434602,-111.998121: 3 m open in the wall beside a ramp, the ground at two levels
    there; a building's front is one over most of its length."""
    pad = [level(shapely.box(-30, -40, 30, 0), LOW),
           level(shapely.box(-30, 0.2, 30, 40), LOW + 2.0)._replace(pad=True)]
    wall = solid([(-30, 0), (30, 0)], 0.4, LOW + 2.5)
    for at, metres in (((0.0, 3.0), 60.0), ((-30.0, 30.0), 0.0)):
        pier = solid([(at[0], 0), (at[1], 0)], 0.4, LOW + 14.0, foot=LOW + 2.5)
        assert stand(wall + pier, pad) == pytest.approx(metres, abs=1.0)


def test_the_foot_of_a_wall_is_no_low_ground_of_the_next():
    """KPHX 33.436257,-111.998056: the yard we inferred ran on 11 m behind the terminal's wall to
    a ramp's: a pit 1.3 m wide along that."""
    tris = [t for y in (0, 11) for t in solid([(-30, y), (30, y)], 0.6, HIGH + 1.0)]
    dem = types.SimpleNamespace(z_many=lambda _x, y: np.where(np.asarray(y) < 1.0, LOW, HIGH))
    for ours, metres in ((True, 60.0), (False, 120.0)):
        his = [level(shapely.box(-30, -40, 30, 10.5), LOW)._replace(ours=ours),
               level(shapely.box(-30, 10.5, 30, 60), HIGH + 0.1)._replace(pad=True)]
        got = stand(tris, his, dem=dem)
        assert got == pytest.approx(metres, abs=1.0) or not ours


def test_a_narrow_strip_beside_a_long_wall_has_no_needle():
    """KPHX 33.434671,-112.004608: 0.44 m of a floor left along 62 m of wall, points on one side
    of it alone, triangles 7 mm thin."""
    way = [(x, 0.6 + 0.4 * np.sin(x) * 0.01) for x in np.arange(30.0, -30.1, -0.5)]
    strip = shapely.Polygon([(-30, 0), (30, 0), *way])
    rest = shapely.Polygon([*way[::-1], (30, 40), (-30, 40)])
    _w, _f, report = case(STRAIGHT, solid(STRAIGHT, 0.2, HIGH), [
        ("groundside_pavement", "a", strip), ("junction", "b", rest)])
    assert not report.needles


def test_two_levels_in_a_gap_of_a_wall_stop_the_build():
    """KMSO 46.919961,-114.084870: 3 m of a ramp's floor 3.3 m up.  A step no model stands at is
    the ground's own, and counted."""
    line = [(-30, 0), (30, 0)]
    walls, _f, _r = case(line, solid([(-30, 0), (-2, 0)], 0.2, HIGH) + solid(
        [(2, 0), (30, 0)], 0.2, HIGH), [lot(line)])
    low, high = (level(shapely.box(-30, y, 30, y + 40), z) for y, z in ((-40, LOW), (0, HIGH)))
    faces = [(q.polygon, region("object_pad", q.ref, q.polygon)) for q in (low, high)]
    one = walls.take(np.flatnonzero(walls.front[:, 0] < 0))
    for around, stops in ((walls, True), (one, False)):
        around = around if stops else dataclasses.replace(
            around, pairs=np.array([(i, i + 1) for i in range(len(around) - 1)]))
        sides = wb._Sides(faces, [low, high], around, None)
        steps, gap = wb._bare_steps(faces, sides, around, *wb._edges_of(faces, sides))
        assert steps == pytest.approx(60.0)
        assert bool(gap) == stops
    assert any("two levels in a gap" in f for f in wb.faults(wb.CutReport(open=[(0.0, 0.0)])))


def test_a_step_off_the_survey_is_no_slope_and_no_fall():
    """A tall building on a bank 2 m high and 28 m long is no wall, a step the survey smears over
    8 m is (KMRY 36.584652,-121.846321).  And on a road's level 1 m under the survey
    behind it a kerb holds nothing where the survey falls that way (KPHX 33.436118,-112.008380)."""
    house = solid([(-30, 0), (30, 0)], 0.5, HIGH + 9.0)
    assert stand(house, ours=[(BACK, "apron")], dem=Slope(LOW, LOW + 2.0, 14.0)) == 0.0
    assert stand(house, ours=[(BACK, "apron")], dem=Slope(LOW, LOW + 2.0)) > 55.0
    kerb = solid([(-30, 0), (30, 0)], 0.5, HIGH + 1.0)
    road, his = [(shapely.box(-30, -40, 30, 0), "apron")], [level(BACK, LOW + 4.0)]
    assert stand(kerb, his, road, dem=Slope(LOW + 1.0, LOW + 2.0)) > 55.0
    assert stand(kerb, his, road, dem=Slope(LOW + 3.0, LOW + 2.0)) == 0.0
    # (unless the author states the low ground: the survey may have a train box in it)
    assert stand(kerb, [level(shapely.box(-30, -40, 30, 0), LOW)],
                 dem=Slope(LOW + 3.0, LOW + 2.0)) > 55.0


def test_a_wall_runs_on_where_the_survey_draws_the_step_as_a_slope():
    """Over most of it the survey has the step, over the last 20 m only a bank of 28 m (KPHX
    33.437311,-112.010912, one wall in Google 3D)."""
    class Bank(Slope):
        def z_many(self, x, y):
            self.wide = np.where(np.asarray(x, float) > at, 14.0, 4.0)
            return super().z_many(x, y)

    house = solid([(-30, 0), (30, 0)], 0.5, HIGH + 9.0)
    at = 10.0
    assert stand(house, ours=[(BACK, "apron")], dem=Bank(LOW, LOW + 2.0)) > 55.0
    at = -10.0
    assert stand(house, ours=[(BACK, "apron")], dem=Bank(LOW, LOW + 2.0)) == 0.0


def test_two_faces_of_one_height_a_wall_apart_are_one_wall():
    """An abutment under a deck: a block 2.2 m thick, 1.6 m of floor behind it and a sheet as high
    (KPHX 33.434710,-112.004731).  A second wall 1.6 m behind a lower one is a terrace."""
    def front(top):
        tris = [*solid([(-30, 0), (30, 0)], 2.2, top), *solid([(-30, 3.8), (30, 3.8)], 0.5, HIGH)]
        t = np.array(tris, float).reshape(-1, 3, 3)
        b = wb.read((t, np.zeros(len(t), int)), [level(shapely.box(-30, -40, 30, 3.8), LOW),
                    level(shapely.box(-30, 4.3, 30, 40), HIGH)], [], Dem(YARD), {}, LAW)
        return np.median(b.front[:, 1])
    assert abs(front(HIGH)) < 0.1 and front(HIGH - 1.5) > 3.0


def bank(y0, y1, low, high):
    """The author's ground: ``low`` up to ``y0``, a slope to ``high`` at ``y1``, and on."""
    ys = [(-40, low), (y0, low), (y1, high), (40, high)]
    f = [[(x, y, z) for x, (y, z) in q] for a, b in itertools.pairwise(ys)
         for q in ([(-30, a), (30, a), (30, b)], [(-30, a), (30, b), (-30, b)])]
    return level(shapely.box(-30, -40, 30, 40), LOW)._replace(faces=np.array(f, float))


def test_a_step_of_the_authors_mesh_is_drawn_as_a_slope():
    """KMRY 36.586981,-121.849165: his ground rises 4.5 m in 2.5 m behind the wall.  A slope one
    can walk on is none."""
    side = solid([(-30, 0), (30, 0)], 0.5, HIGH - 0.5)
    assert stand(side, [bank(1.0, 3.5, LOW, HIGH)]) > 55.0
    assert stand(side, [bank(1.0, 20.0, LOW, HIGH)]) == 0.0


def test_the_high_ground_may_be_drawn_a_little_way_past_the_face():
    """KMRY 36.586931,-121.849149: his step ends 0.6 m before the wall that holds it."""
    side = solid([(-30, 0), (30, 0)], 0.5, HIGH)
    assert stand(side, [bank(-3.0, -0.6, LOW, HIGH)]) > 55.0
    assert stand(side, [bank(-6.0, -3.6, LOW, HIGH)]) == 0.0


def test_a_wall_at_the_toe_of_a_bank_holds_its_own_part():
    """KMRY 36.586715,-121.850045: a brick wall 2 m high, the hillside behind it."""
    side = solid([(-30, 0), (30, 0)], 0.5, LOW + 1.7)
    assert stand(side, [bank(1.8, 5.0, LOW, HIGH)]) > 55.0


def test_a_step_under_a_metre_off_the_survey_needs_a_wall_that_ends_at_it():
    """A fence on a gentle bank (KPHX 33.435528,-112.030683) and the 1 m wall at KBIL's apron,
    45.803677,-108.541376.  One that grows past a metre is a wall over its whole length."""
    class Grows(Slope):
        def z_many(self, x, y):
            self.high = LOW + 0.7 + 0.02 * (np.asarray(x, float) + 30.0)
            return super().z_many(x, y)

    fence, wall = (solid([(-30, 0), (30, 0)], 0.3, LOW + top) for top in (2.8, 0.9))
    his, lot = [level(shapely.box(-30, -40, 30, 0), LOW)], [(BACK, "apron")]
    assert stand(fence, his, lot, dem=Slope(LOW, LOW + 0.8)) == 0.0
    assert stand(wall, his, lot, dem=Slope(LOW, LOW + 0.8)) > 55.0
    assert stand(fence, his, lot, dem=Grows(LOW, LOW)) > 55.0


def test_low_ground_off_the_survey_needs_a_rise_of_the_survey_at_the_wall():
    """KPHX 33.440986,-112.037722: his ground 5 m behind a pier, the bank 6 m before it.  Right
    behind the wall his ground is enough (33.436458,-111.987890: 5 m, the survey rises 1 m)."""
    class Before(Slope):
        def z_many(self, x, y):
            return super().z_many(x, np.asarray(y, float) + 8.0)

    pier = solid([(-30, 0), (30, 0)], 0.5, HIGH)
    far, near = ([level(shapely.box(-30, y, 30, 40), LOW + 3.0)] for y in (5.0, 0.5))
    assert stand(pier, far, dem=Before(LOW, LOW + 2.2)) == 0.0
    assert stand(pier, far, dem=Slope(LOW, LOW + 2.2)) > 55.0
    assert stand(pier, near, dem=Slope(LOW, LOW + 1.2)) > 55.0


def test_low_ground_past_another_body_is_not_at_the_face():
    """An inner parapet: the road at the foot of the wall 6 m before it (KPHX
    33.436554,-112.010377)."""
    wall, inner = (solid([(-30, y), (30, y)], 0.5, HIGH + 2.0) for y in (0, 6.0))
    his = [level(shapely.box(-30, -40, 30, -0.3), LOW), level(shapely.box(-30, 7.0, 30, 40), HIGH)]
    t = np.array([*wall, *inner], float).reshape(-1, 3, 3)
    b = wb.read((t, np.zeros(len(t), int)), his, [], Slope(LOW, HIGH), {}, LAW)
    assert abs(b.front[:, 1]).max() < 0.1
    assert stand(inner, his, dem=Slope(LOW, HIGH)) > 55.0


def test_a_box_the_low_ground_runs_under_is_no_wall():
    """KPHX 33.434835,-112.006283: 10 m of train on the author's floor.  Where he states the high
    ground at its back it holds that (33.436109,-111.990932: a road on a block 8 m thick)."""
    box = solid([(-30, 0), (30, 0)], 8.0, HIGH)
    under = level(shapely.box(-30, -40, 30, 9.0), LOW)
    assert stand(box, [under], [(shapely.box(-30, 9.0, 30, 40), "apron")], Slope(LOW, HIGH)) == 0.0
    assert stand(box, [under, level(shapely.box(-30, 9.0, 30, 40), HIGH)],
                 dem=Slope(LOW, HIGH)) > 55.0


def test_a_strip_between_two_low_grounds_of_the_author_is_no_high_ground():
    """A track box in his low floor, our road drawn on it at the survey (KPHX
    33.434877,-111.994314)."""
    side = solid([(-30, 0), (30, 0)], 0.5, HIGH)
    his = [level(shapely.box(-30, -40, 30, 0), LOW), level(shapely.box(-30, 6, 30, 40), LOW)]
    road = [(shapely.box(-30, 0.5, 30, 6), "service_road")]
    assert stand(side, his[:1], road, Slope(LOW + 3.0, LOW + 3.0)) > 55.0
    assert stand(side, his, road, Slope(LOW + 3.0, LOW + 3.0)) == 0.0
    assert stand(side, his, road, Slope(LOW, LOW + 3.0)) > 55.0


def test_his_ground_a_little_under_a_level_survey_is_no_step():
    """KPHX 33.434631,-111.993427: his strip 1.9 m under a survey that is level across it, no wall
    in Google 3D.  3 m under it is a cut the survey does not know."""
    side, his = solid([(-30, 0), (30, 0)], 0.5, HIGH), [level(YARD, LOW)]
    apron = [(BACK, "apron")]
    assert stand(side, his, apron, Slope(LOW + 1.9, LOW + 1.9)) == 0.0
    assert stand(side, his, apron, Slope(LOW + 3.0, LOW + 3.0)) > 55.0
    assert stand(side, his, apron, Slope(LOW, LOW + 1.9)) > 55.0


def test_inferred_low_ground_running_on_behind_needs_half_of_the_step_there():
    """KPHX 33.434837,-111.996475: we drew the low road on to 12 m behind the terminal's block; the
    survey, its rise smeared, stands between half and three quarters up over that."""
    block = solid([(-30, 0), (30, 0)], 2.2, HIGH)
    under = level(shapely.box(-30, -40, 30, 12.0), LOW)._replace(ours=True)
    assert stand(block, [under], dem=Slope(LOW, HIGH, 30.0)) > 55.0
    assert stand(block, [under], dem=Slope(LOW, LOW + 2.0, 30.0)) == 0.0


def test_a_hump_of_the_survey_as_wide_as_a_track_is_no_high_ground():
    """The survey has the elevated track itself in it, 8 m wide and gone behind it (KPHX
    33.438207,-111.986224)."""
    class Hump(Slope):
        def z_many(self, x, y):
            return np.where(np.asarray(y, float) > 10.0, self.low, super().z_many(x, y))

    side, his = solid([(-30, 0), (30, 0)], 0.5, LOW + 1.5), [
        level(shapely.box(-30, -40, 30, 0), LOW)]
    assert stand(side, his, dem=Slope(LOW, LOW + 1.5)) > 55.0
    assert stand(side, his, dem=Hump(LOW, LOW + 1.5)) == 0.0


def test_the_side_of_a_track_slab_at_the_foot_of_a_wall_is_not_its_front():
    """The slab is 1.2 m high, 6 m wide and ends at the wall (KPHX 33.434842,-112.002315: the front
    was read 8 m before the wall)."""
    tris = [*solid([(-30, -6.2), (30, -6.2)], 6.0, LOW + 1.2),
            *solid([(-30, 0), (30, 0)], 2.2, HIGH + 1.0)]
    t = np.array(tris, float).reshape(-1, 3, 3)
    b = wb.read((t, np.zeros(len(t), int)), [level(YARD, LOW)], [], Slope(LOW, HIGH), {}, LAW)
    assert np.allclose(b.front[:, 1], 0.0, atol=0.05) and sum(b.lengths().values()) > 55.0


# ── the owner's wall rules, RULINGS 2026-12-29a/30a, by number ─────────

EVERYWHERE = shapely.box(-30, -40, 30, 40)


@pytest.mark.parametrize("role", ["apron", "junction"])
@pytest.mark.parametrize("short", [0.05, 0.22, 0.9])
def test_rule_1_low_ground_comes_to_the_front_whoever_drew_between(short, role):
    """His floor ends short of the wall with pavement under all: the level the wall's foot stands
    on is in front of it up to its front face (KPHX 33.434682,-112.003145, 0.22 m of apron)."""
    edge = [(-30, -short), (30, -short)]
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.5, HIGH), [(role, "pav", EVERYWHERE)],
                             edge=edge)
    assert not cut_faults(report)
    assert reaches(faces, "object_floor", STRAIGHT) > 0.99
    front = shapely.box(-28, -39, 28, 0)
    assert shapely.union_all([p for p, r in faces if r.role == role]).intersection(
        front).area == pytest.approx(0.0, abs=1e-6)


def test_rule_1_a_wall_that_stands_on_an_apron_takes_none_of_it():
    """The foot is the apron itself, lower than the ground behind: nothing is carried over it."""
    pit = shapely.box(-30, -40, 30, 0)
    t = np.array(solid(STRAIGHT, 0.5, HIGH), float)
    walls = wb.read((t, np.zeros(len(t), int)), [], [(pit, "apron")], Dem(pit), {}, LAW)
    assert walls is not None and set(walls.foot_on) == {""}
    faces, report = wb.cut([(pit, region("apron", "pav", pit))], walls, [], Dem(pit), region)
    apron = shapely.union_all([p for p, r in faces if r.role == "apron"])
    assert apron.area == pytest.approx(pit.area, abs=0.01) and not wb.faults(report)


def test_rule_1_the_gap_is_the_wall_s_under_a_junction_too():
    """A junction drawn over the wall's front half loses that and no more, and none of it is on
    the low ground (KPHX 33.434649,-112.006232); what is of a runway's family keeps all of it."""
    for role, lost in (("junction", 0.3 * 40.0), ("stub", 0.0)):
        way = shapely.box(-20, 0.0, 20, 0.3).union(shapely.box(-20, 0.5, 20, 40))
        _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.5, HIGH), [(role, "way", way)])
        left = shapely.union_all([p for p, r in faces if r.role == role]).area
        assert way.area - left == pytest.approx(lost, abs=0.05)
        assert report.under[role] == pytest.approx(12.0, abs=0.05)
        assert not wb.faults(report)


def test_a_wall_that_stands_across_a_junction_stops_the_build():
    """Contract: a wall never stands across a place where aircraft cross."""
    whole = shapely.box(-30, -3, 30, 40)
    for way, stops in ((whole, False), (whole.difference(shapely.box(-3, 0.5, 3, 40)), True)):
        _w, _f, report = case(STRAIGHT, solid(STRAIGHT, 0.5, HIGH), [("junction", "way", way)],
                              edge=[(-30, -3), (30, -3)])
        assert any("stands across way" in f for f in wb.faults(report)) == stops


def test_rule_1_low_ground_ends_at_the_front_of_the_wall_whoever_drew_it():
    """His level runs 10 m on behind the wall it is the foot of: it ends at the wall (KPHX
    33.435701,-112.024634, and what we inferred there, 33.436195,-111.999002).  Ground as high
    as what the wall holds stays, and so does a bank from its foot up to that."""
    walls, _out, _report = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH), [lot(STRAIGHT, 10.0)])
    n, m = (int(q) for q in walls.foot_on[0].split("ag")[1].split("."))
    level = shapely.box(-30, -40, 30, 10)
    his, none = (types.SimpleNamespace(added=frozenset(q), roads=frozenset(q)) for q in (
        (), (m + 1,)))

    def shape(number, z=LOW):
        return types.SimpleNamespace(n=number, structure=n, at=lambda p: np.full(len(p), z))
    (s, k, kept), = _to_the_walls([(shape(m), 3, level)], walls, his, {})
    assert k == 0 and kept.bounds == pytest.approx((-30, -40, 30, 0.0), abs=0.01)
    # (not what is as high as the ground the wall holds)
    (_s, _k, kept), = _to_the_walls([(shape(m, HIGH), 0, level)], walls, his, {})
    assert kept.equals(level)
    # (a level we inferred: behind any wall)
    (_s, _k, kept), = _to_the_walls([(shape(m + 1), 0, level)], walls, none, {})
    assert kept.bounds[3] == pytest.approx(0.0, abs=0.01)
    # (a bank of his in two shapes, from the foot of the wall to the ground it holds)
    toe, bank = shape(m), shape(m + 1, HIGH)
    parts = _to_the_walls([(toe, 0, shapely.box(-30, -40, 30, 2)),
                           (bank, 0, shapely.box(-30, 2, 30, 10))], walls, his, {})
    assert [(s, k) for s, k, _q in parts] == [(toe, 0), (bank, 0)]


def test_rule_1_a_wall_s_buried_foot_states_no_ground():
    """KPHX 33.436049,-112.007500: a ramp he drew ends 2.5 m short of the wall behind it, whose
    foot is a level of ours 4 m down.  The ramp is the low side; no trench is dug between."""
    def of(ref, y0, y1, z, ours):
        q = shapely.box(-30, y0, 30, y1)
        c = np.c_[shapely.get_coordinates(q.exterior)[:4], np.full(4, z)]
        return wb.Surface(ref, 0, q, np.array([c[[0, 1, 2]], c[[0, 2, 3]]]), 0.0, False, False,
                          ours=ours)
    foot, ramp = of("object_floor:ag0.2", -2.5, 0, LOW, True), of(
        "object_floor:ag0.1", -20, -2.5, LOW + 2.0, False)
    t = np.array(solid(STRAIGHT, 0.5, HIGH), float)
    faces = t, np.zeros(len(t), int)
    (n, gone), = wb.buried_feet(faces, [ramp, foot], {}).items()
    assert n == 1 and foot.polygon.difference(gone).area == pytest.approx(0.0, abs=1e-6)
    assert not wb.buried_feet(faces, [ramp, foot._replace(ours=False)], {})
    wide = of("object_floor:ag0.2", -2.5, 6.0, LOW, True)
    assert not wb.buried_feet(faces, [ramp, wide], {})
    # (the ramp's own side wall between them: the low ground is the street's)
    t = np.concatenate([t, np.array(upright([(-30, -2.5), (30, -2.5)], LOW - 0.5, LOW + 2.0,
                                            True), float)])
    assert not wb.buried_feet((t, np.zeros(len(t), int)), [ramp, foot], {})


def test_rule_4_a_wall_is_as_long_as_its_model():
    """Stations stand every half metre; the wall's ends are its model's (1 cm), at any angle."""
    for line in ([(-10.3, 0.0), (17.8, 0.0)], [(-10.3, -4.1), (12.7, 9.35)]):
        walls, _f, report = case(line, solid(line, 0.6, HIGH), [lot(line)])
        a, d = np.array(line[0]), np.subtract(line[1], line[0])
        along = (shapely.get_coordinates(walls.plan) - a) @ d / np.hypot(*d)
        assert (along.min(), along.max()) == pytest.approx((0.0, np.hypot(*d)), abs=0.01)
        assert not cut_faults(report)


def test_the_check_reads_pavement_at_its_own_edge():
    """KPHX 33.434682,-112.003145: a strip 0.22 m wide at the low level in front of a wall was
    read across it, 3 m up.  KMRY 36.587277,-121.849819: an apron 1.4 m over his floor that
    rises 2 % was read 8 m in, with no wall within 28 m.  A real step at either is still one."""
    walls = case(STRAIGHT, solid(STRAIGHT, 0.5, HIGH), [lot(STRAIGHT)])[0]
    floor = Shape("pad", 0, 0, ((-90, -40), (90, -40), (90, 90), (-90, 90)), (LOW,) * 4,
                  cls="level pad")

    def metres(low, high, dem):
        s = wb.Surface("object_floor:ag0.0", 0, low, floor.triangles(), 0.0)
        faces = [(low, region("object_pad", s.ref, low)), (high, region("apron", "a", high))]
        sides = wb._Sides(faces, [s], walls, dem)
        return sum(t.long for t in wb._touching(faces, sides, walls, *wb._edges_of(faces, sides)))
    before = shapely.box(-20, -40, 20, -0.22), shapely.box(-20, -0.22, 20, 0)
    step = types.SimpleNamespace(z_many=lambda x, y: np.where(np.asarray(y) < 0.0, LOW, HIGH))
    assert metres(*before, step) == 0.0
    assert metres(shapely.box(-20, -40, 20, 0.6), shapely.box(-20, 0.6, 20, 30), step) == 40.0
    far = shapely.box(-30, -40, 60, 0), shapely.box(60, -40, 80, 0)
    for up, found in ((1.4, 0.0), (1.6, 40.0)):
        slope = types.SimpleNamespace(z_many=lambda x, y, up=up: LOW + up + 0.02 * (
            np.asarray(x) - 60.0))
        assert metres(*far, slope) == found


def test_rule_4_a_pier_before_a_wall_is_a_part_of_it():
    """KPHX 33.434670,-112.003454: a pier 1 m proud of a wall and 3 m long was too short for a
    wall of its own, and the wall had a gap there."""
    tris = [t for a, b, y in ((-30, -1.1, 0.0), (-1.1, 1.7, -1.0), (1.7, 30, 0.0)) for t in (
        *upright([(a, y), (b, y)], LOW - 1.0, HIGH + 1.0, True),
        *upright([(a, 0.6), (b, 0.6)], LOW - 1.0, HIGH + 1.0, False))]
    walls, faces, report = case(STRAIGHT, tris, [lot(STRAIGHT, role="apron")])
    assert len(np.unique(walls.wall)) == 1 and not wb.faults(report)
    pier = walls.plan.intersection(shapely.box(-10, -5, 10, -0.02))
    assert pier.bounds == pytest.approx((-1.1, -1.0, 1.7, -0.02), abs=0.01)
    assert pier.area == pytest.approx(2.8 * 0.98, abs=0.03)


@pytest.mark.parametrize("folded", [0, 1])
def test_a_fault_of_the_cut_stops_the_harness_and_warns_in_the_app(monkeypatch, capsys, folded):
    """Coordinator 2026-12-30: one bad spot does not cost a user the airport's whole grading."""
    build = importlib.import_module("auto_patch_v2.planar.build")
    level = shapely.box(-30, -40, 30, 0)
    walls, faces, report = case(STRAIGHT, solid([(-30, 0), (0.3, 0)], 0.2, HIGH + 1.0),
                                [lot(STRAIGHT, role="apron")])
    report.folded = folded
    monkeypatch.setattr(wb, "cut", lambda *a: (faces, report))
    airport = types.SimpleNamespace(icao="XXXX", authored_ground=None, dem=Dem(level), frame=types
                                    .SimpleNamespace(transformers=lambda: (None, lambda x, y: (y, x))))
    standing = types.SimpleNamespace(bodies=walls, surfaces=[])
    before = dataclasses.make_dataclass("Arr", ["faces"])([])
    monkeypatch.setenv("O4_AUTO_PATCH_STRICT", "1")
    with pytest.raises(wb.WallCutError, match="of aircraft pavement on low ground"):
        build._cut_at_walls(before, standing, airport, LAW)
    assert "WARNING" not in capsys.readouterr().out
    monkeypatch.delenv("O4_AUTO_PATCH_STRICT")
    arr, left = build._cut_at_walls(before, standing, airport, LAW)
    said = capsys.readouterr().out
    assert f"WARNING wall_cut_faults: {1 + folded}, graded all the same" in said
    assert f"{report.touching(True)[1][0].at[0]:.6f}" in said
    # (a folded map is not taken: the airport is graded without its walls)
    assert (arr.faces, left) == (([], None) if folded else (faces, standing))


@pytest.mark.parametrize("ours", [False, True])
def test_the_ramp_under_a_bridge_stays_open_to_the_ground_its_deck_ends_on(ours):
    """KPHX 33.434641,-112.006165: his ramp runs in under a small bridge, where no model stands
    at the edge of the ground its deck ends on; the two shared that edge and the ramp was filled
    1.6 m.  A level we inferred there makes no such edge."""
    ramp, landing = shapely.box(-10, -40, 10, -2), shapely.box(-10, -2, 10, 0)
    shapes = [Shape("floor", 0, n, tuple(p.exterior.coords)[:-1], (z,) * 4)
              for n, (p, z) in enumerate(((ramp, LOW), (landing, HIGH)))]
    end = Shape("bridge end", 0, 2, ((-10.0, 0.0), (10.0, 0.0)), (HIGH, HIGH), low="right")
    g = types.SimpleNamespace(ground=lambda: shapes, added={1, 0} if ours else {1}, walls=None,
                              bridge_ends=(end,), of=lambda *_kinds: ())
    faces = _wall_faces(g, {}, LAW)
    ground = [wb.Surface(f"object_floor:ag0.{s.n}", 0, s.polygon, s.triangles(), 0.0)
              for s in shapes]
    walls = wb.read(faces, ground, [], Dem(ramp), {}, LAW)
    assert (walls is None) == ours
    if ours:
        return
    out, _report = wb.cut([(s.polygon, region("object_pad", g_.ref, s.polygon))
                           for s, g_ in zip(shapes, ground, strict=True)], walls, ground, Dem(ramp),
                          region)
    low, high = (shapely.union_all([p for p, r in out if r.ref.startswith(g_.ref)])
                 for g_ in ground)
    assert low.area == pytest.approx(ramp.area, abs=0.5) and low.distance(high) > 0.4


@pytest.mark.parametrize("gap, metres", [(1.8, 0.0), (6.0, 5.0)])
def test_two_walls_ends_with_no_room_between_never_let_the_ground_touch(gap, metres):
    """KPHX 33.434650,-112.006226: a taxiway met the ramp under its bridge for 0.5 m, a metre from
    either end.  (In a gap with room it does, and the build stops on it.)"""
    _w, _f, report = case(STRAIGHT, [t for a, b in ((-30, -gap / 2), (gap / 2, 30)) for t in solid(
        [(a, 0), (b, 0)], 0.5, HIGH)], [lot(STRAIGHT, role="junction")],
        edge=[(-30, 0.4), (-gap / 2, 0.4), (gap / 2, 0), (30, 0)])
    assert report.touching(True)[0] == pytest.approx(metres, abs=0.3)
    assert bool(wb.faults(report)) == (metres > 0.0)


def test_a_hair_wide_quad_that_crosses_itself_never_refuses_the_plan():
    """KDFW: ten pairs of stations half a millimetre deep, their backs crossed."""
    ring = np.array([[[0, 0], [0.4, 0], [0, 6e-4], [0.4, 6e-4]], [[0, 0], [1, 0], [1, 1], [0, 1]]])
    assert not shapely.polygons(ring)[0].is_valid and shapely.is_valid(wb._whole(ring)).all()
