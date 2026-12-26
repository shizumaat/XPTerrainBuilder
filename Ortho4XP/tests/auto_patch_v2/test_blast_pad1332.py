"""#1332 (owner 2026-11-04): pavement past a runway end with no declared
overrun is a blast pad that follows the DEM (``classify/blast_pad``).

The fixture is a 1200 m runway 09/27 with a 60 m x 80 m page past the 27
end (the GCLA 36 shape: wider than the runway, touching the end edge)."""
from __future__ import annotations

import dataclasses as _dc

import pytest
from auto_patch_v2.classify.blast_pad import blast_pad_end, page_pieces, pads_of
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import Runway, RunwayEnd
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

LAW = Law.for_airport("ZZZZ")
TOL = 1.0


def _runway(overrun: float = 0.0) -> Runway:
    ends = (RunwayEnd("09", (-600.0, 0.0), (60.5, -135.5), 0.0, 0.0, 700.0, "fixture"),
            RunwayEnd("27", (600.0, 0.0), (60.5, -135.5), 0.0, overrun, 700.0, "fixture"))
    return Runway("09/27", 45.0, 1, ends, 4, "E")


def test_a_page_past_the_end_is_a_blast_pad():
    assert blast_pad_end(box(600.0, -30.0, 680.0, 30.0), [_runway()], LAW, TOL) == ("09/27", "27")


def test_a_declared_overrun_keeps_the_runway_s_own_slab():
    assert blast_pad_end(box(600.0, -30.0, 680.0, 30.0), [_runway(80.0)], LAW, TOL) is None


def test_a_page_beside_the_runway_or_off_the_end_edge_is_not():
    rw = [_runway()]
    assert blast_pad_end(box(300.0, 30.0, 380.0, 90.0), rw, LAW, TOL) is None   # beside it
    assert blast_pad_end(box(640.0, -30.0, 700.0, 30.0), rw, LAW, TOL) is None   # 40 m out
    # an apron mostly outside the end's box
    assert blast_pad_end(box(600.0, -30.0, 680.0, 400.0), rw, LAW, TOL) is None


def test_the_fixture_end_has_no_overrun():
    assert _dc.asdict(_runway().ends[1])["overrun_m"] == 0.0


def test_the_pad_on_a_page_that_runs_on_as_shoulder_strips_is_a_blast_pad():
    """KDFW ``pav1246``: one page, 8 m of shoulder round the whole runway and
    the pad past its end -- road-narrow on the mean, so no part was a pad."""
    pad = box(600.0, -30.0, 680.0, 30.0)
    page = unary_union([pad, box(-600.0, 22.5, 600.0, 30.0), box(-600.0, -30.0, 600.0, -22.5)])
    rw = [_runway()]
    assert blast_pad_end(page, rw, LAW, TOL) is None
    (got, end), = pads_of(page, rw, LAW, TOL, 12.0, Polygon())
    assert end == ("09/27", "27") and got.symmetric_difference(pad).area < 50.0
    # a strip alone holds none
    assert pads_of(page.difference(pad), rw, LAW, TOL, 12.0, Polygon()) == []


def test_a_pad_only_the_taxiway_across_the_end_parts_from_it_is_one():
    """KDFW 32.9165, -97.0548: the taxiway runs across the runway's end."""
    way = box(600.0, -300.0, 625.0, 300.0)
    pad = box(625.0, -30.0, 690.0, 30.0)
    page = unary_union([pad, box(625.0, 30.0, 632.0, 300.0)])
    rw = [_runway()]
    assert [e for _q, e in pads_of(page, rw, LAW, TOL, 12.0, way)] == [("09/27", "27")]
    assert pads_of(page, rw, LAW, TOL, 12.0, Polygon()) == []      # (open ground between)


def test_a_page_with_a_shoulder_a_pad_and_the_road_along_it_is_three_pieces():
    """KPHX ``pav213`` (42,068 m2, 16 m wide on the mean): the paved shoulder
    inside a taxiway's curve was a service road for the road on its page."""
    pad, road = box(0.0, 0.0, 200.0, 100.0), box(0.0, 0.0, 900.0, 8.0)
    def named(roads=None):
        return {k: p.area for p, k in page_pieces(pad.union(road), 12.0, 1.0, roads)}
    assert named(road) == pytest.approx({False: 200 * 92, True: 900 * 8}, rel=0.01)
    # with no road mapped on it the pad keeps its edge
    assert named() == pytest.approx({False: 200 * 100, True: 700 * 8}, rel=0.01)
