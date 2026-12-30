"""The walls of the models and the map cut along them (``planar/wall_bodies``): Noah's rules
of 2026-12-29/30, each on a pit with one wall, in seconds."""
import types

import numpy as np
import pytest
import shapely
from auto_patch_v2.geom.authored_ground import Shape
from auto_patch_v2.law import Law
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


def case(line, tris, behind=(), edge=None, pit_to=-40.0):
    """``(bodies, faces cut, report)`` of a pit dug along ``line`` (its ground drawn to
    ``edge``), ``behind``: ``(role, ref, polygon)`` of what of ours lies round it."""
    line = [tuple(map(float, p)) for p in line]
    pit = shapely.Polygon([*line, (line[-1][0], pit_to), (line[0][0], pit_to)])
    low = shapely.Polygon([*(edge or line), (line[-1][0], pit_to), (line[0][0], pit_to)])
    ring = tuple(low.exterior.coords)[:-1]
    pad = Shape("pad", 0, 0, ring, (LOW,) * len(ring), cls="level pad")
    ground = wb.Surface("object_floor:ag0.0", 0, low, pad.triangles(), 0.0)
    t = np.array(tris, float)
    dem = Dem(pit)
    ours = shapely.union_all([q for *_r, q in behind])
    walls = wb.read((t, np.zeros(len(t), int)), [ground], ours, shapely.Polygon(),
                    shapely.Polygon(), dem, {}, LAW, SIGHT)
    assert walls is not None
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


def test_two_faces_under_a_metre_apart_are_one_wall():
    line = STRAIGHT
    tris = solid(line, 0.0, HIGH - 1.0) + solid(offset(line, 0.8), 0.0, HIGH + 1.0)
    walls, _faces, report = case(line, tris, [lot(line, 1.0)])
    assert not wb.faults(report)
    assert len(walls.lengths()) == 1
    assert np.allclose(walls.thick, 0.8) and np.allclose(walls.top, HIGH + 1.0)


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


def test_the_build_stops_on_a_point_on_both_sides():
    report = wb.CutReport(shared=[(1.0, 2.0)], folded=1, lost={"stub": 3.0})
    assert len(wb.faults(report)) == 3
