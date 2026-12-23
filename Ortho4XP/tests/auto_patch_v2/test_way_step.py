"""SEATING-CONTRACT C9: no step along a mapped road or rail (``verify/way_step``),
the census family's rows of the same records, and rail read as one track."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

from auto_patch_v2.law import Law
from auto_patch_v2.pipeline.publication import way_profiles
from auto_patch_v2.verify import way_step as WS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from check_grade_lib.families.way_step import check_way_step  # noqa: E402


def _way(wid, tags, y):
    return NS(id=wid, tags=tags, points=((0.0, y), (100.0, y)))


def _run(monkeypatch, ways, surface):
    """The records and the rail read of ``ways`` over ``surface(x, y)``."""
    import auto_patch_v2.geom.triangulate as T
    monkeypatch.setattr(T, "surface_at", lambda pm, z, xs, ys: (surface(xs, ys), None))
    ap = NS(osm_ways=ways, frame=NS(transformers=lambda: (None, lambda x, y: (y / 1e5, x / 1e5))))
    law = Law.for_airport("ZZZZ")
    return WS.read_ways(way_profiles(None, None, ap, law), law, ap.frame.transformers()[1])


def test_a_step_is_one_record_and_a_steep_road_is_none(monkeypatch):
    # 15 % is a lawful road; a 1 m step at x = 50 on top of it is not
    got, _r = _run(monkeypatch, [_way(1, {"highway": "service"}, 0.0)],
                   lambda x, y: 0.15 * x + (x > 50.2))
    assert len(got) == 1 and got[0]["kind"] == "road"
    assert abs(got[0]["x"] - 50.5) < 1e-6 and abs(got[0]["over_m"] - 0.90) < 1e-6
    row, = check_way_step(got)
    assert abs(row.de_m - 0.90) < 1e-6 and row.lon == got[0]["lon"]


def test_rail_has_its_own_grade_and_what_is_no_ground_way_is_left_out(monkeypatch):
    ways = [_way(1, {"railway": "tram"}, 0.0), _way(2, {"railway": "abandoned"}, 1.0),
            _way(3, {"railway": "rail", "bridge": "yes"}, 2.0),
            _way(4, {"highway": "service", "covered": "yes"}, 3.0),
            _way(5, {"highway": "service", "tunnel": "yes"}, 4.0)]
    got, rail = _run(monkeypatch, ways, lambda x, y: np.where(x > 50.0, 0.1 * (x - 50.0), 0.0))
    # 10 % is under a road's 20 % and over rail's 3.5 % + 5 cm by 1.5 cm a metre
    assert {r["way"] for r in got} == {"1"} and len(got) == 1
    assert abs(got[0]["rise_m"] - 5.0) < 1e-6
    assert rail["metres"] == 101 and rail["worst"] == 0.1 and rail["over_cap_m"] > 0


def test_off_the_patch_is_no_step(monkeypatch):
    got, _r = _run(monkeypatch, [_way(1, {"highway": "service"}, 0.0)],
                   lambda x, y: np.where(x > 50.0, np.nan, 7.0))
    assert got == []


def test_an_airside_touch_point_off_its_height_is_a_row():
    """SEATING-CONTRACT C8, of the sidecar's ``authored_ground`` record; a
    contact on a tile's edge keeps the edge's height and is none."""
    from check_grade_lib.families.author_pad_level import check_airside_touch_point
    rec = {"unmet": [["3.17", 1.0, 2.0, -0.4]], "tile_seam": [["3.18", 1.0, 2.0, 0.6]]}
    row, = check_airside_touch_point(rec)
    assert (row.de_m, row.lat, row.lon) == (0.4, 1.0, 2.0)
    assert check_airside_touch_point(None) == []
