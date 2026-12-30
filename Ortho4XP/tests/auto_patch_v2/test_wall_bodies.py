"""The walls of the models and the map cut along them (``planar/wall_bodies``): Noah's rules
of 2026-12-29/30, each on a pit with one wall, in seconds."""
import dataclasses
import types

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport.line_solidity import solid_bands
from auto_patch_v2.geom.authored_ground import Shape
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import storey_m
from auto_patch_v2.model.structures import WALL_BODY_REF, WALL_GROUND_REF
from auto_patch_v2.planar import wall_bodies as wb

LAW = Law.for_airport("ZZZZ")
LOW, HIGH = 695.0, 700.0
SIGHT = 24.0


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
         ours=False, road=NOTHING):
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
    paved = shapely.union_all([q for *_r, q in behind])
    models = t, np.zeros(len(t), int)
    for _level, past in wb.run_past(models, [ground], dem, {}, NOTHING, road, storey_m(LAW)):
        low = low.difference(past)
        ground = ground._replace(polygon=low)
    walls = wb.read(models, [ground], paved, shapely.Polygon(),
                    shapely.Polygon(), dem, {}, LAW, SIGHT)
    if walls is None:
        return None, [], wb.CutReport()
    faces = [(low, region("object_pad", "object_floor:ag0.0", low))]
    taken = low
    for role, ref, q in behind:
        q = q.difference(taken)
        faces.append((q, region(role, ref, q)))
        taken = taken.union(q)
    out, report = wb.cut(faces, walls, [ground], dem, region, SIGHT)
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
    assert np.allclose(walls.low, LOW) and np.allclose(walls.high, HIGH, atol=0.05)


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
                             edge=edge, ours=ours, road=shapely.box(-15, -40, 15, 40))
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
    walls = wb.read((t, np.zeros(len(t), int)), [ground, high], shapely.Polygon(),
                    shapely.Polygon(), shapely.Polygon(), dem, {}, LAW, SIGHT)
    lot_ = shapely.box(-30, gap + out_to, 30, 40)
    faces = [(pit, region("object_pad", ref, pit)),
             (strip, region("object_pad", ref + "#1", strip)),
             (ramp, region("service_road", "object_floor:ag0.1", ramp)),
             (lot_, region("groundside_pavement", "lot", lot_))]
    out, report = wb.cut(faces, walls, [ground, high], dem, region, SIGHT)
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
    walls, out, report = case(STRAIGHT, house, [lot(STRAIGHT)])
    assert not walls.drawn.any()
    low = shapely.union_all([p for p, r in out if r.role == "object_pad"])
    assert low.contains(shapely.box(-15, -6, 15, -1))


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
    walls = wb.read((tris, np.zeros(len(tris), int)), [ramp], shapely.union_all(lots),
                    shapely.Polygon(), shapely.Polygon(), dem, {}, LAW, SIGHT)
    faces = [(line, region("object_pad", ramp.ref, line)),
             *((q, region("groundside_pavement", "lot", q)) for q in lots)]
    out, report = wb.cut(faces, walls, [ramp], dem, region, SIGHT)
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
    """12 m of ground nobody drew before the wall are the low ground's (KPHX, a ramp that
    ends short of the terminal's wall, the road behind it higher)."""
    line = STRAIGHT
    short = [tuple(p) for p in offset(line, -12.0)]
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


def test_a_step_no_model_stands_at_is_a_sheet_and_is_counted():
    line = STRAIGHT
    far = upright([(-30, 300), (30, 300)], LOW, HIGH, True)
    walls, faces, report = case(line, far, [lot(line, role="apron")])
    assert not walls.drawn.any()
    assert not wb.faults(report)
    assert any(r.ref == WALL_BODY_REF for _p, r in faces)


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


@pytest.mark.parametrize("step, cut", [(1.2, False), (5.0, True)])
def test_a_plan_beside_aircraft_pavement_keeps_its_contact_to_a_storey(monkeypatch, step, cut):
    """KMRY 36.588797,-121.840810: a wall 3 m inside a pad along a taxiway cut a notch in it."""
    monkeypatch.setitem(globals(), "HIGH", LOW + step)
    t = np.array(solid(STRAIGHT, 0.4, LOW + step), float)
    floor = shapely.box(-30, -40, 30, 3)
    shape = Shape("pad", 0, 0, tuple(floor.exterior.coords)[:-1], (LOW,) * 4, cls="level pad")
    got = wb.run_past((t, np.zeros(len(t), int)),
                      [wb.Surface("a", 0, floor, shape.triangles(), 0.0)],
                      Dem(shapely.box(-30, -40, 30, 0)), {}, NOTHING, NOTHING, storey_m(LAW),
                      shapely.box(-30, 3, 30, 40))
    assert (sum(q.area for _z, q in got) > 100.0) == cut


@pytest.mark.parametrize("over, cut", [(0.0, True), (1.0, True), (4.0, False)])
def test_a_houses_front_holds_no_step_under_a_storey(monkeypatch, over, cut):
    """KMRY 36.582693,-121.838779, KBIL 45.803733,-108.536065: the lower rooms of a house were
    filled to the ground at its door.  A parapet of a metre is a wall's."""
    monkeypatch.setitem(globals(), "HIGH", LOW + 1.2)
    t = np.array(solid(STRAIGHT, 0.4, LOW + 1.2 + over), float)
    floor = shapely.box(-30, -40, 30, 3)
    shape = Shape("pad", 0, 0, tuple(floor.exterior.coords)[:-1], (LOW,) * 4, cls="level pad")
    got = wb.run_past((t, np.zeros(len(t), int)),
                      [wb.Surface("a", 0, floor, shape.triangles(), 0.0)],
                      Dem(shapely.box(-30, -40, 30, 0)), {}, NOTHING, NOTHING, storey_m(LAW))
    assert (sum(q.area for _z, q in got) > 100.0) == cut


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
        wb.Surface("yard", 0, yard, lot_z.triangles(), 0.0)], shapely.Polygon(), shapely.Polygon(),
        shapely.Polygon(), Dem(ramp), {}, LAW, SIGHT)
    x = np.sort(walls.front[:, 0])
    assert walls.drawn.all() and np.diff(x).max() < 1.0 and x[0] < -28 and x[-1] > 28


def test_low_apron_between_two_walls_is_no_apron():
    """KMRY 36.591884,-121.856893: an apron drawn past two walls kept its kind 3.7 m down."""
    second = solid([(-30, -4), (30, -4)], 0.4, HIGH + 1.0)
    apron = ("apron", "stand", shapely.box(-30, -3.4, 30, 40))
    _w, faces, report = case(STRAIGHT, solid(STRAIGHT, 0.4, HIGH + 1.0) + second, [apron],
                             edge=[(-30, -4), (30, -4)])
    assert wb.faults(report) == []
    stand = shapely.union_all([p for p, r in faces if r.role == "apron"])
    assert stand.bounds[1] > -0.01 and stand.area > 2300.0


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


def test_a_tread_between_two_steps_is_the_high_side_of_the_lower_one():
    """OTHH -1438.4,-584.9: stands of seats, each tread 3 m.  Read at the wall next to where
    it was looked at, the tread behind a step was low ground, the plan before the step
    kept 8 cm behind it, and where those ended both sides had one point."""
    mid, second = (LOW + HIGH) / 2.0, [tuple(p) for p in offset(STRAIGHT, 3.0)]
    drawn = {"a": (shapely.box(-30, -40, 30, 0.58), LOW), "b": (shapely.box(-30, 0.58, 30, 3.5), mid),
             "c": (shapely.box(-30, 3.5, 30, 40), HIGH)}
    plans = [wb.Surface(f"object_floor:{n}", 0, q, np.array(
        [[(-99, -99, z), (99, -99, z), (0, 99, z)]]), 0.0) for n, (q, z) in drawn.items()]
    t = np.array(solid(STRAIGHT, 0.5, mid) + solid(second, 0.5, HIGH), float)
    dem = Dem(shapely.box(-30, -40, 30, 0))
    walls = wb.read((t, np.zeros(len(t), int)), plans, NOTHING, NOTHING, NOTHING, dem, {}, LAW,
                    SIGHT)
    walls = dataclasses.replace(walls, low=np.where(walls.front[:, 1] > 1.0, mid, LOW))
    faces = [(s.polygon, region("object_pad", s.ref, s.polygon)) for s in plans]
    out, report = wb.cut(faces, walls, plans, dem, region, SIGHT)
    assert wb.faults(report) == []
    of = {r.ref[-1]: p.intersection(shapely.box(-20, -40, 20, 40)).bounds for p, r in out
          if r.role == "object_pad"}
    assert of["a"][3] == pytest.approx(0.0, abs=0.01)
    assert (of["b"][1], of["b"][3]) == pytest.approx((0.5, 3.0), abs=0.01)


def test_the_needles_along_a_row_of_walls_all_go():
    """OTHH 531.3,-1294.3: the ends of a stand's walls in one line, and each needle taken out
    left one beside the next: three turns did not reach the last."""
    free = [shapely.Polygon(q) for q in (
        [(-5.3801, -1.7497), (-5.2878, -1.7128), (-4.1827, -4.7497)],
        [(-3.0744, -0.7865), (-2.9821, -0.7497), (-1.8918, -3.7497)])]
    ground = shapely.Polygon([
        (-17.0, -5.4179), (12.75, 6.717), (12.75, -1.263), (8.6344, -1.4601), (-0.5073, -0.2132),
        (-0.5987, -0.2497), (0.4878, -2.9719), (-5.9088, -5.5), (-6.4663, -5.5),
        (-7.5787, -2.7128), (-7.671, -2.7497), (-6.5733, -5.5), (-9.1564, -5.5),
        (-9.2634, -5.5), (-11.8468, -5.5), (-11.9535, -5.5)]).difference(shapely.union_all(free))
    body = shapely.union_all([*free, shapely.box(-20, -10, 20, 10).difference(
        shapely.Polygon(ground.exterior))])
    assert wb._needles([ground])
    net = wb._unpinched(shapely.union_all([ground.boundary, body.boundary], grid_size=1e-5), body,
                        set(), shapely.LineString())
    cells = shapely.get_parts(shapely.polygonize(shapely.get_parts(net)))
    assert not wb._needles(cells[~shapely.intersects(body, shapely.point_on_surface(cells))])


def test_an_apron_s_edge_beside_a_floor_carried_to_it_is_no_part_of_it():
    """OTHH -193.3,-558.9: the two met in one point and parted slowly; beyond the gap made at it
    their corners were 4 cm apart, and became one."""
    apron = shapely.Polygon([(-20, 9.2), (-0.57, 0.314), (20, -8.93), (20, 20), (-20, 20)])
    carried = shapely.Polygon([(-20, 10.4), (-0.571, 0.314), (20, -10.4), (-20, -20)])
    carried = carried.difference(apron)
    faces = [(apron, region("apron", "pav", apron)),
             (shapely.box(-20, -20, 0, -15), region("object_pad", "object_floor:a", None))]
    new, sides = {0: apron, 1: carried}, types.SimpleNamespace(surfaces={"object_floor:a": None})
    body = shapely.union_all(wb._kept_apart(new, faces, sides, {}))
    of = {k: p for k, p in wb._noded(new, body, set(), shapely.LineString())}
    assert of[0].distance(of[1]) > 0.1


def test_ground_geos_joins_in_no_other_way_is_joined_on_the_grid():
    """CYYZ -446.8,-410.5: valid pieces of ground round the walls, an edge of one along another's
    by the last digits: "found non-noded intersection", and the airport stopped."""
    pieces = [shapely.Polygon(q, h) for q, h in (
        ([(-462.82948810661645, -398.779718244526), (-430.1706077539491, -421.8114046603921),
          (-430.6025071274548, -422.393753551897)], ()),
        ([(-434.86202488929786, -419.59585965440334), (-434.86202488929786, -419.2726295817189),
          (-434.3620230357188, -419.6390015181)], ()),
        ([(-430.0, -418.0), (-430.0, -419.0), (-430.03, -418.0)], ()),
        ([(-436.0, -412.0), (-436.0, -413.0), (-435.6, -412.0)], ()),
        ([(-435.0, -411.0), (-435.0, -411.1), (-435.2, -411.0)], ()),
        ([(-435.0, -419.0), (-431.0, -422.0), (-435.0, -422.0)],
         [[(-434.8620236535785, -419.27263048718135), (-434.6269194413723, -419.44490101948895),
           (-434.86202488929786, -419.2726295817189)]]))]
    assert all(p.is_valid for p in pieces)
    got = wb._union(pieces)
    assert got.is_valid
    assert all(p.buffer(-1e-4).difference(got).area < 1e-9 for p in pieces)
    assert got.area < sum(p.area for p in pieces)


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
            cls="level pad").triangles(), 0.0)], shapely.Polygon(), shapely.Polygon(),
        shapely.Polygon(), Dem(shapely.box(-30, -40, 30, 0)), {}, LAW, SIGHT)


def test_a_wall_goes_on_along_its_own_faces_alone():
    """KPHX 33.436270,-111.996080: a fence went on across a yard to the one 2.5 m beside it."""
    near, far = solid([(-30, 0), (0, 0)], 0.1, HIGH), solid([(4, 0.4), (30, 0.4)], 0.1, HIGH)
    beside = solid([(-3, 1.3), (7, 1.3)], 0.1, HIGH)
    for tris, on in ((near + far + beside, False),
                     (solid([(-30, 0), (30, 0)], 0.1, HIGH), True)):
        faces = (np.array(tris), np.zeros(len(tris), int))
        b = _walls_of(faces)
        x = (b.front[:, 0] + b.back[:, 0]) / 2.0
        ends = b.take(np.flatnonzero((x < 0.1) | (x > 3.9)))
        more = wb._goes_on(ends, wb._lifted(faces, {}))
        assert (more is not None) == on


def test_a_stretch_whose_levels_cross_is_one_wall_not_two():
    """KMRY 36.586845,-121.850490: both ends of a wall went on along it, each its own way
    round, and the ground behind came in between the two at the level of the yard."""
    tris = solid(STRAIGHT, 0.4, HIGH + 1.0)
    got = _walls_of((np.array(tris), np.zeros(len(tris), int)))
    x = got.front[:, 0]
    ends = got.take(np.flatnonzero((x < -5) | (x > 5)))
    turned = np.where(ends.front[:, 0] > 5)[0]
    toward = ends.toward.copy()
    toward[turned] *= -1.0
    front, back = ends.front.copy(), ends.back.copy()
    front[turned], back[turned] = ends.back[turned], ends.front[turned]
    ends = dataclasses.replace(ends, toward=toward, front=front, back=back)
    more = wb._goes_on(ends, wb._lifted((np.array(tris), np.zeros(len(tris), int)), {}))
    between = more.front[np.abs(more.front[:, 0]) < 4.5]
    assert len(between) and len(np.unique(np.round(between[:, 0], 2))) == len(between)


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
