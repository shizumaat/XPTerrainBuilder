"""Twins for ``auto_patch.geom_safe.safe_difference`` — the certified
overlay the pavement overlap-clip pass writes back into the layout.

Root cause it exists for (KDFW, 2026-08-25, GEOS 3.13.1 / shapely
2.1.2): ``elevation._drop_overlap_against_fixed_shapes`` clipped a
41-vertex junction against a 60-vertex neighbour.  Both polygons are
VALID and their interiors are DISJOINT — they share an edge (two exact
common vertices) and nothing else.  ``p.difference(c)`` nevertheless
returned a polygon whose shell is ``p``'s own exterior plus a spurious
2 952 m² hole lying entirely OUTSIDE that shell.  The pass wrote it
into ``layout.shapes`` unchecked; ~200 passes later
``pavement_scoring._reach_zone``'s ``unary_union`` raised
``TopologyException: side location conflict`` at the shared vertex and
the whole KDFW build died before the elevation solve.

The fixture is the measured pair, not a synthetic stand-in — the
failure is a data-specific GEOS robustness break and cannot be
conjured from a toy square.
"""
from pathlib import Path

import pytest
from shapely import wkt
from shapely.validation import explain_validity


FIXTURE = Path(__file__).parent / "fixtures" / "kdfw_overlay_clip_pair.wkt"


def _kdfw_pair():
    lines = [ln.strip() for ln in FIXTURE.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("#")]
    assert len(lines) == 2, FIXTURE
    return wkt.loads(lines[0]), wkt.loads(lines[1])


def test_fixture_is_the_documented_class():
    """Both inputs valid, interiors disjoint (they only share an edge)."""
    p, c = _kdfw_pair()
    assert p.is_valid and c.is_valid
    assert len(p.interiors) == 0
    assert p.touches(c), "the pair shares an edge and nothing else"
    assert p.distance(c) == 0.0
    assert p.area == pytest.approx(8087.9, abs=0.1)
    assert c.area == pytest.approx(85700.4, abs=0.1)


def test_bare_geos_difference_is_the_defect():
    """The defect this module wraps, pinned so the twin stays honest.

    If a future GEOS fixes the overlay this assertion flips — and that
    is a signal to re-read ``geom_safe``, not a silent behaviour drift.
    """
    p, c = _kdfw_pair()
    d = p.difference(c)
    if d.is_valid:                       # pragma: no cover - GEOS fixed
        pytest.skip("GEOS no longer mis-computes this overlay")
    assert "Hole lies outside shell" in explain_validity(d)


