"""THE TERRAIN EDGE NEVER PUNCHES A PIT (#2282, EKVG).

``planar/terrain_edge`` ends an adjacent-ground region's EXTENT where the
ground falls away from its pavement side (owner RULINGS 2026-09-10b/10c).
A hollow INSIDE the region also reads as crest on its near rim; cut out,
it left a hole in the graded ground with the raw DEM in it — at EKVG a
525 m2 pit 23 m past the runway 30 end and 40 m off its axis (and an
850 m2 one at the 12 end), the graded surface diving 9 m to its rim: the
"steep valley right after the runway end" the owner asked to be a smooth
fill.  The region now fills a crest it encloses (``_fill_pits``); a crest
it does not enclose is still its edge, and the region's own holes stay.
"""
from __future__ import annotations

import math

import numpy as np
import pytest
from auto_patch_v2.law import Law
from auto_patch_v2.planar.terrain_edge import EdgeReport, clip_to_terrain_edge
from shapely.geometry import Polygon, box

#: the pavement side the region is graded from
SEED = box(-40.0, -100.0, 0.0, 100.0)
#: the region beside it: 55 m out (a code-4 zone 2 from the centreline)
REGION = box(0.0, -100.0, 55.0, 100.0)
#: the strip's own surface: graded from ``SEED``, level (no lawful fall)
OWN = dict(pavement=SEED, fall_m=lambda d: 0.0 * d)
#: the pit, well inside the region
PIT_XY, PIT_R, PIT_DEPTH = (30.0, 0.0), 12.0, 10.0


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


class _PitDem:
    """Level at 700 m with a conical pit ``PIT_DEPTH`` deep (steeper than
    any bank) of radius ``PIT_R`` round ``PIT_XY``; ``lip``: ground falls
    20 m past it as well (a plateau edge), when given."""

    def __init__(self, lip: float | None = None):
        self.lip = lip

    def z_many(self, xs, ys):
        xs, ys = np.asarray(xs, float), np.asarray(ys, float)
        r = np.hypot(xs - PIT_XY[0], ys - PIT_XY[1])
        z = 700.0 - PIT_DEPTH * np.clip(1.0 - r / PIT_R, 0.0, 1.0)
        if self.lip is not None:
            z = z - 20.0 * np.clip((xs - self.lip) / 15.0, 0.0, 1.0)
        return z

    def z(self, x, y):
        return float(self.z_many([x], [y])[0])

    def bounds(self):
        return (-9000.0, -9000.0, 9000.0, 9000.0)


def _holes(g) -> int:
    return sum(len(p.interiors) for p in getattr(g, "geoms", [g]))


def test_an_enclosed_pit_is_filled(law):
    """The pit's near rim is crest; the region round it reaches the seed on
    both sides, so the crest encloses nothing the region gives up: the
    region stays whole, no hole and no edge line at the pit."""
    rep = EdgeReport()
    clip = clip_to_terrain_edge(REGION, SEED, _PitDem(), (), law, rep, **OWN)
    assert _holes(clip.kept) == 0
    assert clip.kept.area == pytest.approx(REGION.area, rel=1e-6)
    assert rep.pits_filled >= 1 and rep.pit_fill_m2 > 0.0
    assert all(ln.distance(Polygon(box(*PIT_XY, *PIT_XY).buffer(PIT_R + 5.0)))
               > 0.0 for ln in clip.lines)


def test_the_regions_own_holes_stay(law):
    """A cell the region never claimed (a building in it) is the region's
    own hole: it stays a hole beside the filled pit."""
    house = box(5.0, 40.0, 15.0, 50.0)
    region = REGION.difference(house)
    clip = clip_to_terrain_edge(region, SEED, _PitDem(), (), law, EdgeReport(), **OWN)
    assert _holes(clip.kept) == 1
    assert clip.kept.intersection(house).area == pytest.approx(0.0, abs=1e-6)
    assert clip.kept.area == pytest.approx(region.area, rel=1e-6)


def test_a_plateau_edge_is_still_the_edge(law):
    """The same pit in a wider region with a plateau lip at x = 80 beyond
    it: the region still ends at the lip's crest (rule 3), and the pit
    inside stays filled."""
    d = law.tables.emit.design
    rep = EdgeReport()
    wide = box(0.0, -100.0, 100.0, 100.0)
    clip = clip_to_terrain_edge(wide, SEED, _PitDem(lip=80.0), (), law, rep, **OWN)
    assert clip.kind == "crest" and rep.trimmed_crest == 1
    assert clip.kept.bounds[2] <= 80.0 + d.edge_grid_m
    assert clip.kept.bounds[2] >= 80.0 - d.edge_probe_m - d.edge_grid_m
    assert _holes(clip.kept) == 0
    assert clip.kept.covers(box(*PIT_XY, *PIT_XY).buffer(PIT_R * math.cos(math.pi / 8)))
