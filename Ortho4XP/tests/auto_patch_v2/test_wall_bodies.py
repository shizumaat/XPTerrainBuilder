"""The walls of the models and the map cut along them (``planar/wall_bodies``): Noah's rules
of 2026-12-29/30, each on a pit with one wall, in seconds."""
import dataclasses
import types

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport.authored_ground import _treads
from auto_patch_v2.airport.line_solidity import solid_bands
from auto_patch_v2.geom.authored_ground import Shape
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import pavement_roles, road_family_roles
from auto_patch_v2.model.structures import WALL_BODY_REF, WALL_GROUND_REF
from auto_patch_v2.planar import wall_bodies as wb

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


NOTHING = shapely.Polygon()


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
        (q.difference(low), role) for role, _ref, q in behind], NOTHING, dem, {}, LAW)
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
    assert walls.drawn.all() and len(walls.lengths()) == 1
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


def drawn_past(by, *more, behind=()):
    """The low ground drawn ``by`` past the wall: the low ground cut, the bodies, the faces."""
    tris = solid(STRAIGHT, 0.6, HIGH + 1.0) + [t for m in more for t in m]
    walls, out, report = case(STRAIGHT, tris, behind or [lot(STRAIGHT, by)],
                              edge=[tuple(p) for p in offset(STRAIGHT, by)])
    return shapely.union_all([p for p, r in out if r.role == "object_pad"]), walls, out, report


@pytest.mark.parametrize("by", [4.5, 9.0])
@pytest.mark.parametrize("more", ["none", "parapet", "building"])
def test_one_step_has_one_wall_the_one_that_spans_it(by, more):
    """Low ground drawn on behind the wall ends at the wall: a parapet or a building's front
    that stands on the higher ground where it ends holds none of the step (KPHX
    33.436113,-112.002757: the street behind the wall lay 5.9 m down)."""
    past = {"none": [], "parapet": upright(offset(STRAIGHT, by), HIGH - 0.2, HIGH + 1.1, True),
            "building": upright(offset(STRAIGHT, by), HIGH - 0.1, HIGH + 9.0, True)}[more]
    low, walls, out, report = drawn_past(by, past)
    assert not wb.faults(report)
    x0, _y, x1, top = low.bounds
    assert top == pytest.approx(0.0, abs=0.01)
    assert np.allclose(walls.front[:, 1], 0.0, atol=1e-6) and walls.drawn.all()
    street = shapely.union_all([p for p, r in out if r.role == "groundside_pavement"])
    assert street.bounds[1] == pytest.approx(0.6, abs=0.01)


@pytest.mark.parametrize("ours", [False, True])
def test_road_level_ends_at_a_closed_wall_a_road_is_mapped_through(ours):
    """KPHX 33.436148,-111.999673: a road drawn through Terminal 4's back wall, and our road
    level ran on behind it to the apron, 11 m with a slanted end.  A floor of the author's
    stays where the road runs."""
    tris = solid(STRAIGHT, 0.5, HIGH + 0.3)
    edge = [(-30, 0), (-12, 0), (-8, 5), (-4, 11), (6, 11), (10, 3), (12, 0), (30, 0)]
    _w, faces, report = case(STRAIGHT, tris, [("apron", "pav", shapely.box(-30, 0, 30, 40))],
                             edge=edge, ours=ours)
    low = shapely.union_all([p for p, r in faces if r.role == "object_pad"])
    behind = low.intersection(shapely.box(-30, 0.6, 30, 40)).area
    assert behind < 1.0 if ours else behind > 100.0
    assert not ours or wb.faults(report) == []


def two_walls(gap, out_to, ours):
    """A yard, a wall, ``gap`` m of ramp on the high side behind it, and the yard's floor
    drawn on ``out_to`` m past the ramp to a second wall."""
    a, b = STRAIGHT, [tuple(p) for p in offset(STRAIGHT, gap + out_to)]
    tris = solid(a, 0.3, HIGH) + solid(b, 0.6, HIGH + 1.0)
    pit = shapely.box(-30, -40, 30, 0)
    strip = shapely.box(-30, gap, 30, gap + out_to)
    ramp = shapely.box(-30, 0, 30, gap)
    low = shapely.union_all([pit, strip])
    ref = "object_floor:ag0.0"
    ground = wb.Surface(ref, 0, low, np.array([[(-99, -99, LOW), (99, -99, LOW), (0, 99, LOW)]]),
                        0.0, pad=ours, ours=ours)
    high = wb.Surface("object_floor:ag0.1", 0, ramp, np.array(
        [[(-99, -99, HIGH), (99, -99, HIGH), (0, 99, HIGH)]]), 0.0, road=True)
    dem = Dem(pit)
    t = np.array(tris, float)
    lot_ = shapely.box(-30, gap + out_to, 30, 40)
    walls = wb.read((t, np.zeros(len(t), int)), [ground, high], [(lot_, "groundside_pavement")],
                    NOTHING, dem, {}, LAW)
    faces = [(pit, region("object_pad", ref, pit)),
             (strip, region("object_pad", ref + "#1", strip)),
             (ramp, region("service_road", "object_floor:ag0.1", ramp)),
             (lot_, region("groundside_pavement", "lot", lot_))]
    out, report = wb.cut(faces, walls, [ground, high], dem, region)
    return shapely.union_all([p for p, r in out if r.role == "object_pad"]), out, report


@pytest.mark.parametrize("wide", [1.8, 6.0])
@pytest.mark.parametrize("stays", [False, True])
def test_low_ground_cut_off_from_its_plan_is_the_level_around_it(wide, stays):
    """KPHX 33.436031,-112.007249: our ground under the yard runs on under a ramp and comes out
    as a notch 4 m deep between ramp and wall; a floor the author drew there stays."""
    low, _out, report = two_walls(5.0, wide, not stays)
    assert not wb.faults(report)
    assert (low.intersection(shapely.box(-30, 1, 30, 40)).area > 1.0) == stays
    assert (report.cut_off > 0.0) != stays


def cut_off(strip, beside, surface, ours=True):
    """What becomes of ``strip`` of the yard's floor, cut off between a wall (y 0..1) and
    ``beside`` (from y ``top`` on)."""
    ref = "object_floor:ag0.0"
    yard = shapely.box(-50, -40, 50, 0)
    x0, _y, x1, top = strip.bounds
    wall, other = shapely.box(-50, 0, 50, 1), shapely.box(x0, top, x1, top + 10)
    flat = np.array([[(-99, -99, LOW), (99, -99, LOW), (0, 99, LOW)]])
    surfaces = [wb.Surface(ref, 0, shapely.union_all([yard, strip]), flat, 0.0, pad=True,
                           ours=ours)] + surface
    got = [(0, yard), (0, strip), (1, wall)] + ([(2, other)] if beside != "apron" else [])
    regions = [region("object_pad", ref, yard), region("void", WALL_BODY_REF, wall),
               region("object_pad" if surface else "service_road", surface[0].ref if surface
                      else "lot", other)]
    air = [(other, region("apron", "apron", other))] if beside == "apron" else []
    walls, _f, _r = case(STRAIGHT, solid(STRAIGHT, 1.0, HIGH + 1.0), [lot(STRAIGHT, 1.0)])
    sides = wb._Sides((), surfaces, walls, Dem(
        shapely.box(-50, -40, 50, 40) if beside == "street" else yard))
    return wb._cut_off(got, regions, air, sides, 9)


def test_low_ground_cut_off_beside_an_apron_never_becomes_it():
    """KPHX 33.436319,-111.994389: the apron came to the author's pad behind the wall, a contact
    that moved the whole complex 0.23 m."""
    slot = shapely.box(-10, 1, 10, 1.6)
    assert cut_off(slot, "apron", []) == {1: 9}
    assert cut_off(shapely.box(-10, 1, 10, 6), "apron", []) == {1: 9}


def test_a_model_s_floor_an_apron_leads_to_stays(monkeypatch):
    """KPHX 33.436310,-111.995744: it became the road beside it, and the apron rose 1 m."""
    monkeypatch.setattr(wb, "HOLLOW_M", HIGH - LOW + 0.1)
    assert cut_off(shapely.box(-10, 1, 10, 6), "apron", []) == {}


def test_a_yard_a_street_leads_to_stays():
    assert cut_off(shapely.box(-10, 1, 10, 6), "street", []) == {}


def test_what_the_author_drew_between_two_walls_keeps_his_height():
    """KMRY 36.582273,-121.832921: his terraces at a tunnel's mouth came 25 m up to the plateau."""
    flat = np.array([[(-99, -99, HIGH), (99, -99, HIGH), (0, 99, HIGH)]])
    plateau = wb.Surface("object_floor:ag0.2", 0, shapely.box(-10, 6, 10, 16), flat, 0.0,
                         meets=True)
    strip = shapely.box(-10, 1, 10, 6)
    assert cut_off(strip, "plateau", [plateau]) == {1: 2}
    assert cut_off(strip, "plateau", [plateau], ours=False) == {}


def test_a_slot_between_a_ramp_and_a_wall_is_no_yard():
    """KPHX Terminal 3: 2.1 m of the yard, 5 m down, between a ramp and the wall beside it."""
    ref = "object_floor:ag0.2"
    slope = np.array([[(-10, 0, LOW - 2.0), (10, 0, LOW + 3.0), (-10, 99, LOW - 2.0)]])
    ramp = wb.Surface(ref, 0, shapely.box(-10, 3.1, 10, 13.1), slope, 0.0)
    assert cut_off(shapely.box(-10, 1, 10, 3.1), "ramp", [ramp]) == {1: 2}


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
        (q, "groundside_pavement") for q in lots], NOTHING, dem, {}, LAW)
    faces = [(line, region("object_pad", ramp.ref, line)),
             *((q, region("groundside_pavement", "lot", q)) for q in lots)]
    out, report = wb.cut(faces, walls, [ramp], dem, region)
    assert report.shared == [] and wb.faults(report) == []
    assert walls.drawn.all() and np.median(walls.low) == pytest.approx(floor)
    body = shapely.union_all([p for p, r in out if r.ref == WALL_BODY_REF])
    assert body.intersection(shapely.box(-28, -1, 28, 1)).area > 15.0
    assert body.intersection(shapely.box(-28, 5, 28, 7)).area > 15.0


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
    assert not wb.faults(report)
    assert report.ends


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


def test_pavement_that_keeps_all_of_it_loses_nothing():
    line = STRAIGHT
    stub = lot(line, 0.1, role="stub")
    _w, faces, report = case(line, solid(line, 0.2, HIGH + 1.0), [stub])
    assert not wb.faults(report)
    assert sum(p.area for p, r in faces if r.role == "stub") == pytest.approx(
        stub[2].area, abs=0.01)


def test_a_step_between_two_plans_of_his_is_a_sheet_and_is_counted():
    """R7; and none under aircraft pavement (KPHX 33.436270,-111.998416: pits in an apron)."""
    far = np.array(upright([(-30, 300), (30, 300)], LOW, HIGH, True), float)
    at = [wb.Surface(str(n), 0, shapely.box(-30, y, 30, y + 40), np.array(
        [[(-99, -99, z), (99, -99, z), (0, 199, z)]]), 0.0) for n, (y, z) in enumerate(
            ((-40, LOW), (0, HIGH)))]
    apron = [(shapely.box(-60, 40, 60, 80), "apron")]
    for over, some in ((NOTHING, True), (shapely.box(-60, -60, 60, 60), False)):
        walls = wb.read((far, np.zeros(len(far), int)), at, apron, NOTHING,
                        Dem(shapely.box(-30, -40, 30, 0)), {}, LAW, over)
        assert (walls is not None) == some and (not some or not walls.drawn.any())


@pytest.mark.parametrize("step", [0.8, 1.3])
@pytest.mark.parametrize("over, wall", [(0.0, True), (9.0, False)])
def test_a_low_step_beside_a_pad_is_a_wall_s_and_no_building_front_s(monkeypatch, step, over, wall):
    """KBIL 45.803757943,-108.535071097: retaining walls of 0.8 to 1.3 m, their top at the ground
    they hold; KMSO 46.925078,-114.091757: a hangar's front 1.1 m under the survey."""
    monkeypatch.setitem(globals(), "HIGH", LOW + step)
    line = STRAIGHT
    walls, faces, report = case(line, solid(line, 0.3, LOW + step + over), [lot(line, 0.6)],
                                pad_=True)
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
        wb.Surface("yard", 0, yard, lot_z.triangles(), 0.0)], [], NOTHING, Dem(ramp), {}, LAW)
    x = np.sort(walls.front[:, 0])
    assert walls.drawn.all() and np.diff(x).max() < 1.0 and x[0] < -28 and x[-1] > 28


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


def test_road_level_left_beside_an_apron_is_plain_ground():
    """KPHX 33.436293,-111.997778: road level of ours, cut off by a pier's wall and with an
    apron beside it, stood there as a pit of 20 m2."""
    walls, faces, _report = case(
        STRAIGHT, solid(STRAIGHT, 0.4, HIGH + 1.0),
        [("apron", "stand", shapely.box(-30, 3, 30, 40))],
        edge=[(-30, 0), (-4, 0), (-4, 28), (4, 28), (4, 0), (30, 0)], ours=True)
    pit = shapely.union_all([p for p, r in faces if r.role == "object_pad"])
    assert pit.intersection(shapely.box(-30, 0.5, 30, 40)).area < 0.1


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
    taxiway = ("junction", "taxi", shapely.Polygon([(-30, 50), *edge, (30, 50)]))
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.6, HIGH + 1.0), [taxiway], pit_to=-60.0)
    assert wb.faults(report) == [] and report.ends == 0
    before = shapely.box(6, -60, 28, 50)    # (further west the taxiway covers all of the wall)
    of = {role: shapely.union_all([p for p, r in faces if r.role == role]).intersection(before)
          for role in ("object_pad", "junction")}
    assert of["object_pad"].distance(of["junction"]) > 0.15
    assert taxiway[2].intersection(before).difference(of["junction"]).area < 1e-3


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
    assert low.intersection(shapely.box(-30, 0.7, 30, 40)).area < 1.0


def _walls_of(faces):
    """The walls of ``faces`` with a yard at ``LOW`` before y = 0."""
    return wb.read(faces, [wb.Surface(
        "a", 0, shapely.box(-30, -40, 30, 0), Shape("pad", 0, 0, (
            (-30.0, -40.0), (30.0, -40.0), (30.0, 0.0), (-30.0, 0.0)), (LOW,) * 4,
            cls="level pad").triangles(), 0.0)], [], NOTHING,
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


def stand(tris, his=(), ours=(), dem=None, covered=NOTHING):
    """How many metres of wall there are among the faces ``tris``, ``his`` ground and ``ours``
    beside them."""
    t = np.array(tris, float).reshape(-1, 3, 3)
    b = wb.read((t, np.zeros(len(t), int)), list(his), list(ours), NOTHING,
                dem or Dem(shapely.box(900, 900, 901, 901)), {}, LAW, covered)
    return 0.0 if b is None else sum(b.lengths().values())


class Slope:
    """The survey: ``low`` before y = 0, ``high`` behind, 4 m of smear either side."""

    def __init__(self, low, high):
        self.low, self.high = low, high

    def z_many(self, _x, y):
        return self.low + (self.high - self.low) * np.clip((np.asarray(y, float) + 4) / 8, 0, 1)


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


def test_a_bridge_on_piers_over_a_road_has_no_wall():
    beams = [t for y in (0, 3, 6, 9) for t in solid(
        [(-30, y), (30, y)], 0.8, LOW + 7.5, foot=LOW + 6.0)]
    piers = [t for x in (-15, 0, 15) for t in solid([(x, 0), (x + 1, 0)], 9.8, LOW + 6.0)]
    assert stand(beams + piers, [level(shapely.box(-30, -20, 30, 30), LOW, road=True)]) == 0.0


def test_his_floor_under_an_apron_is_no_step():
    apron = shapely.box(-50, -50, 50, 50)
    assert stand([], [level(shapely.box(-10, -10, 10, 10), LOW)], [(apron, "apron")],
                 covered=apron) == 0.0


@pytest.mark.parametrize("rise, wall", [(3.0, True), (1.0, False)])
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
        level(YARD, LOW), level(shapely.box(-30, 1.0, 30, 40), HIGH)], [], NOTHING,
                Slope(LOW, HIGH), {}, LAW)
    assert len(w.lengths()) == 1 and np.allclose(w.front[:, 1], 0.0)


def test_a_wall_in_panels_has_no_gaps():
    """KMSO 46.919956,-114.084857: every other panel's foot was 0.9 m over our ground, half a
    metre under his floor, and the ramp's floor stood 3.3 m up in the gaps between."""
    tris = [t for k in range(-10, 10) for t in solid(
        [(3 * k, 0), (3 * k + 3, 0)], 0.3, HIGH, foot=LOW + (0.5 if k % 2 else 0.95))]
    assert stand(tris, [level(YARD, LOW), level(BACK, HIGH)]) == pytest.approx(60.0, abs=1.0)


def test_a_point_at_two_levels_in_a_gap_of_a_wall_stops_the_build():
    """The same with a gap left in it: the map may not pass."""
    tris, two = solid(STRAIGHT, 0.2, HIGH), [level(YARD, LOW), level(shapely.box(
        -30, 0, 30, 40), HIGH)]
    faces, t = [(s.polygon, region("object_pad", s.ref, s.polygon)) for s in two], np.array(tris)
    w = wb.read((t, np.zeros(len(t), int)), two, [], NOTHING, Slope(LOW, HIGH), {}, LAW)
    some = wb._joined(w.take(np.flatnonzero(np.abs(w.front[:, 0]) > 4.0)))
    some = dataclasses.replace(some, gaps=wb._gaps(wb._lifted((t, np.zeros(len(t), int)), {}), some))
    for walls, wrong in ((w, False), (some, True)):
        _out, report = wb.cut(faces, walls, two, Slope(LOW, HIGH), region)
        assert any("two levels" in f for f in wb.faults(report)) == wrong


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


def test_two_floors_of_one_model_part_where_they_meet():
    """KMSO 46.920212,-114.085131: the head of a ramp beside its hall, no face between."""
    pads = [level(YARD, LOW)._replace(pad=True, ours=True),
            level(shapely.box(-30, 0, 30, 40), LOW + 1.0)._replace(pad=True, ours=True)]
    assert stand([], pads) > 30.0


def test_ground_under_a_deck_of_his_is_no_open_ground():
    """KPHX 33.434884,-111.992254: in a cut between two bridges the survey is the bridge's."""
    face, road = np.array(solid(STRAIGHT, 0.2, HIGH), float), level(YARD, LOW, road=True)
    for deck, wall in ((NOTHING, True), (shapely.box(-30, 0, 30, 10), False)):
        got = wb.read((face, np.zeros(len(face), int)), [road], [], NOTHING, Slope(LOW, HIGH), {},
                      LAW, taken=deck)
        assert (got is not None) == wall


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


@pytest.mark.parametrize("wide,to", [(0.9, 0), (6.0, None)])
def test_the_end_of_a_road_before_a_wall_is_the_floor_there(wide, to):
    """KMRY 36.586735,-121.850245: 2.4 m of a road, 0.9 m wide between a pit's wall and its
    floor, and 5 m over it: the road's end was folded down into the pit."""
    end = shapely.box(-wide, -9, 0, 0)
    pit = shapely.box(-30, -40, 30, 0).difference(end)
    faces = [(pit, region("object_pad", "object_floor:ag0.0", pit)),
             (end, region("service_road", "road", end)),
             (shapely.box(-30, 0, 0, 0.3), region("retaining_wall", WALL_BODY_REF, None)),
             (shapely.box(0, 0, 30, 0.3), region("retaining_wall", WALL_BODY_REF, None))]
    s = level(pit, LOW)._replace(ref="object_floor:ag0.0")
    walls = types.SimpleNamespace()
    dem = types.SimpleNamespace(z_many=lambda x, _y: np.full(len(x), HIGH))
    got = wb._pockets(faces, wb._Sides(faces, [s], walls, dem))
    assert got == ({} if to is None else {1: to})
    # (at the floor's own level it is the road's to keep)
    dem = types.SimpleNamespace(z_many=lambda x, _y: np.full(len(x), LOW))
    assert not wb._pockets(faces, wb._Sides(faces, [s], walls, dem))
    report = wb.CutReport(pockets=[(0.0, 0.0)])
    assert any("end(s) of a road" in f for f in wb.faults(report))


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


def bodies(flats, paved=NOTHING):
    tris = solid(STRAIGHT, 0.5, HIGH)
    pit = shapely.Polygon([*STRAIGHT, (30, -40), (-30, -40)])
    ring = tuple(pit.exterior.coords)[:-1]
    low = Shape("pad", 0, 0, ring, (LOW,) * len(ring), cls="level pad")
    p = _treads(np.array(tris, float), np.array(flats, float))
    return wb.read((np.array(tris, float), np.zeros(len(tris), int)),
                   [wb.Surface("object_floor:ag0.0", 0, pit, low.triangles(), 0.0)],
                   [(paved, "groundside_pavement")] if paved.area else [], NOTHING, Dem(pit), {},
                   LAW, NOTHING, (p, np.zeros(len(p), int)), paved)


def test_where_the_model_draws_the_ground_behind_its_wall_ours_has_no_wall():
    """KMRY 36.582611,-121.831465: the terraces of a model; the ground under them is natural."""
    assert bodies(slab(STRAIGHT, 0.5, 16.0, HIGH - 0.3)) is None


@pytest.mark.parametrize("flats", [
    slab(STRAIGHT, -0.2, 0.8, HIGH),            # a coping that laps over the wall
    slab(STRAIGHT, 0.5, 4.0, HIGH),             # a walk along its top, open ground past it
    slab(STRAIGHT, 0.5, 16.0, HIGH) + slab(STRAIGHT, 0.5, 16.0, HIGH + 3.0),    # a storey
    slab(STRAIGHT, 0.5, 16.0, LOW),              # a floor at its foot
    slab(STRAIGHT, 0.5, 16.0, HIGH + 3.0)])      # a roof over it
def test_a_coping_a_floor_below_and_a_roof_take_no_wall_away(flats):
    assert len(bodies(flats)) > 100


@pytest.mark.parametrize("wide, all_of_it", [(5, True), (25, False)])
def test_a_hillside_is_one_whatever_lies_behind_some_of_its_walls(wide, all_of_it):
    """A road behind less than half of it: no wall stands beside others that are gone.  Behind
    most of it (KPHX 33.435489,-111.992612, a road along a wall): the wall is the ground's."""
    walls = bodies(slab(STRAIGHT, 0.5, 16.0, HIGH - 0.3), shapely.box(-20, 0.5, wide, 20))
    assert (walls is None) if all_of_it else len(walls) > 100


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
