"""An area united with thousands of shapes, one after another, on the parts by
each (``geom/parts.GrowingArea``), against the union of the whole each time: the
same to the bit, on made-up airports of walled pits and author's pads."""
from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from auto_patch_v2.geom import parts as parts_mod
from auto_patch_v2.geom.parts import GrowingArea, areal_part, parts_met
from auto_patch_v2.law import Law
from auto_patch_v2.planar import pit_bank
from shapely import affinity


class Whole:
    """What ``GrowingArea`` stands for: every union over the whole area."""

    def __init__(self, area):
        self.area, self.by = area, parts_met(area)

    def met(self, g):
        try:
            return self.by(g)
        except TypeError:       # (a line GEOS left, beside an area: no overlay takes both)
            self.__init__(areal_part(self.area))
            return self.by(g)

    def add(self, g):
        self.__init__(self.area.union(g))


def _airport(seed: int, n: int, spread: float):
    """``n`` floors in clusters, each cluster turned its own way: pads side by
    side and over one another, their rims broken at random."""
    rng = np.random.default_rng(seed)
    side = spread * math.sqrt(n)
    at = rng.uniform(-side / 2, side / 2, (max(1, n // 12), 2))
    floors = []
    for k in range(n):
        c = rng.integers(len(at))
        x, y = 4.0 * np.round(rng.normal(0, 30, 2) / 4.0)
        w, h = rng.choice([4, 8, 12, 20, 36], 2)
        p = shapely.box(x, y, x + w, y + h)
        if rng.random() < 0.3:
            p = p.difference(shapely.box(x + w / 2, y + h / 2, x + w, y + h))
        p = affinity.translate(affinity.rotate(p, 37.0 * c, origin=(0, 0)), *at[c])
        p = shapely.transform(p, lambda q: np.round(q, 3))
        kind = "authored" if rng.random() < 0.1 else "walled"
        rim = p if kind == "authored" else p.buffer(0.5, join_style="mitre")
        edge = shapely.get_coordinates(rim.exterior.segmentize(1.0))[:-1]
        keep = np.ones(len(edge), bool)
        for i in rng.integers(1, len(edge), 4):
            keep[i:i + 3] = False
        z = 50.0 - float(rng.uniform(0.5, 8.0))
        floors.append(SimpleNamespace(
            id=f"object_floor:{k}", kind=kind, hidden=False, footprint=p, zero_z=0.0,
            bank_m=0.0, rim_banks=True, rim_tops=tuple(
                (float(a), float(b), z) for a, b in edge[keep])))
    others = [affinity.translate(affinity.rotate(shapely.box(0, 0, *rng.uniform(8, 60, 2)),
                                                 rng.uniform(0, 180)),
                                 *rng.uniform(-side / 2, side / 2, 2)) for _ in range(n // 5)]
    dem = SimpleNamespace(z_many=lambda xs, ys: 50.0 + 2.0 * np.sin(np.asarray(xs) / 40.0))
    return floors, SimpleNamespace(runways=(), dem=dem), others


def _pieces(case) -> list:
    floors, airport, others = case
    half = len(others) // 2
    return [(r, q.wkb) for r, q in pit_bank.pit_bank_pieces(
        floors, airport, others[:half], others[half:], 1.0, 0.002, 5.0,
        Law.for_airport("TEST"))]


@pytest.mark.parametrize("seed", range(20))
def test_the_banks_are_those_of_a_union_of_the_whole_each_time(seed, monkeypatch):
    case = _airport(seed, 70, (40.0, 90.0, 200.0)[seed % 3])
    got = _pieces(case)
    monkeypatch.setattr(pit_bank, "GrowingArea", Whole)
    assert len(got) > 80 and got == _pieces(case)


def test_a_union_reads_what_lies_by_the_shape(monkeypatch):
    """... and where GEOS snaps, what may still be moved by it: never the whole
    area once more for every shape."""
    rng = np.random.default_rng(5)
    area = shapely.union_all([affinity.rotate(shapely.box(x, y, x + 9.0, y + 9.0), 7.0 * x + y)
                              for x in range(-400, 400, 20) for y in range(-400, 400, 20)])
    grown, whole = GrowingArea(area), Whole(area)
    most, read, union = [], [], shapely.union
    monkeypatch.setattr(parts_mod.shapely, "union", lambda a, b, **kw: read.append(
        shapely.get_num_coordinates(a)) or union(a, b, **kw))
    for _ in range(150):
        g = shapely.LineString(rng.uniform(-300, 300, 2) + [(0.0, 0.0), rng.uniform(-30, 30, 2)])
        g = g.buffer(6.0)
        a, b = g.difference(grown.met(g)), g.difference(whole.met(g))
        assert a.wkb == b.wkb
        whole.add(b)
        read.clear()
        grown.add(a)
        most.append(max(read))
    assert np.mean(np.array(most) > 0.5 * shapely.get_num_coordinates(area)) < 0.05
    assert np.median(most) < 0.05 * shapely.get_num_coordinates(area)
    assert grown.met(area).wkb == whole.met(area).wkb


def test_a_line_left_of_a_sliver_does_not_stop_the_next_bank():
    """GEOS may leave a line of a sliver that collapsed; beside an area it was a
    ``TypeError`` that ended the airport's grading."""
    area = shapely.geometrycollections([shapely.box(0, 0, 10, 10),
                                        shapely.LineString([(10, 0), (14, 0)])])
    grown = GrowingArea(area)
    assert grown.met(shapely.box(8, -1, 12, 5)).equals(shapely.box(0, 0, 10, 10))
    grown.add(shapely.box(10, 0, 12, 10))
    assert grown.met(shapely.box(8, -1, 12, 5)).area == pytest.approx(120.0)
