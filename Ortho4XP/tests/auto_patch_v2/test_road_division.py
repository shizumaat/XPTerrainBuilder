"""A MAPPED ROAD DIVIDES A PAGE (RULINGS 2026-09-12c / 2026-10-06d, lane
lhecayard; HECA ``pav63``).  Twin of ``classify/road_division`` and the
``ROAD_BEYOND_KEY`` reading of ``open_default.apron_witness``."""
from __future__ import annotations

from types import SimpleNamespace

from auto_patch_v2.classify.open_default import A3, ROAD_BEYOND_KEY, apron_witness
from auto_patch_v2.classify.road_division import divide_at_roads
from auto_patch_v2.classify.rules import load_rules
from shapely.geometry import LineString, box

RULES = load_rules()
#: the page: an apron strip (OSM apron over it) south of y=40, and north of
#: the road at y=40 a yard of its own (no stand, no taxi line, no cover)
PAGE = box(0, 0, 200, 100)
APRON = box(0, 0, 200, 40)


def _src(**kw):
    base = dict(description="lib/asphalt.pol", taxi_name="", helipads=0, startups=0,
                taxi_m=0.0, apron_cover=APRON.area / PAGE.area)
    return SimpleNamespace(**{**base, **kw})


def _witness(face, src, evid):
    cover = face.intersection(APRON).area / face.area
    return apron_witness(face, src, evid, None, cover, RULES)


def _run(face, src, roads):
    scored = [(face, "apron", "pav1", None, {}, False)]
    stats = divide_at_roads(scored, {"pav1": PAGE}, {"pav1": src}, roads, _witness,
                            lambda f: False, RULES)
    return scored, stats


def test_the_part_beyond_a_road_loses_its_pages_witness():
    yard = box(0, 40, 200, 100)
    assert _witness(yard, _src(), {})[0] == A3          # the page's cover, read for it
    scored, stats = _run(yard, _src(), [LineString([(-5, 40), (205, 40)])])
    assert stats["road_beyond_faces"] == 1 and len(scored) == 1
    assert scored[0][4][ROAD_BEYOND_KEY] == "pav1"
    assert _witness(yard, _src(), scored[0][4]) == (None, None)


def test_a_face_straddling_the_road_is_never_cut():
    # the whole page as one face: its own cover is its witness, and the cut
    # that would part it at the road is the slice's or §43's, never this rule's
    scored, stats = _run(PAGE, _src(), [LineString([(-5, 40), (205, 40)])])
    assert stats["road_beyond_faces"] == 0 and len(scored) == 1 and not scored[0][4]


def test_no_division_without_a_dividing_road_or_with_an_authors_name():
    yard = box(0, 40, 200, 100)
    # a road ending inside the page divides nothing
    scored, stats = _run(yard, _src(), [LineString([(-5, 40), (100, 40)])])
    assert stats["road_beyond_faces"] == 0 and not scored[0][4]
    # the author's apron name covers the whole page
    scored, stats = _run(yard, _src(description="Cargo apron"), [LineString([(-5, 40), (205, 40)])])
    assert stats["road_beyond_faces"] == 0
    # a face with a witness of its own is never read
    scored, stats = _run(box(0, 0, 200, 40), _src(), [LineString([(-5, 40), (205, 40)])])
    assert stats["road_beyond_faces"] == 0
