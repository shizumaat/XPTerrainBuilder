"""#2420 (KDEN): (1) rows standing on an ``.agp``'s floors are written
``OBJECT_MSL`` at the host's datum plus their authored height
(``airport/agp_riders``, RULINGS 2026-12-08l / 12-08p (C)); (3) a part of
one anchor family drawn wholly under its zero, more than
``touch_graph.VETO_M`` under another, is no part of its group however they
overlap in plan (``airport/footprint_view``,
12-08l: a vertical gap is a gap).  Synthetic: a concourse with a floor 20 m
up; a building over a 2 m cube 49 m under its floor."""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERE / "src"))
sys.path.insert(0, str(HERE / "tests" / "auto_patch_v2"))

from auto_patch_v2.airport import agp_riders as AR  # noqa: E402
from auto_patch_v2.airport import footprint_view as FV  # noqa: E402
from auto_patch_v2.airport.agp_floors import _forget  # noqa: E402
from auto_patch_v2.law import Law as LawTables  # noqa: E402
from test_agp_ground2090 import AGP, LAT, LON, _floor, _obj  # noqa: E402
from test_footprint_view import _groups, _rect, _units  # noqa: E402

M_LAT = 111_000.0


def _row(n_m, agl, kind="OBJECT_AGL", path="lib/person.obj"):
    """A library row ``n_m`` metres north of the host's anchor."""
    return types.SimpleNamespace(def_path=path, lon=LON, lat=LAT + n_m / M_LAT,
                                 heading_deg=0.0, kind=kind, elevation=agl)


def _host(tmp_path: Path, rows):
    d = tmp_path / "Objects"
    d.mkdir(exist_ok=True)
    # a concourse: a floor 20 m up from north 0 to 30, its ground slab south
    _obj(d / "c.obj", [_floor(20.0, 0, 30), _floor(0.0, -30, 0)])
    (d / "c.agp").write_text(AGP.format(obj="c.obj"), encoding="utf-8", newline="\n")
    host = types.SimpleNamespace(def_path="Objects/c.agp", lon=LON, lat=LAT,
                                 heading_deg=0.0, kind="OBJECT", elevation=None)
    return str(tmp_path), types.SimpleNamespace(placements=(host, *rows))


def _surface(lat, lon):
    """The host's datum (its GROUND_PT) at 100; our ground climbs north, so
    a row 10 m in stands on 106.8."""
    return 100.0 + max(0.0, (lat - LAT) * M_LAT) * 0.68


@pytest.fixture(autouse=True)
def _fresh():
    _forget()
    yield
    _forget()


def test_a_row_on_the_floor_moves_with_the_host_rows_off_it_stay(tmp_path):
    rows = (_row(10, 19.98),                 # on the floor: carried
            _row(12, 0.0),                   # drawn at ground level: ours
            _row(10, 5.0),                   # 15 m under the floor: no floor
            _row(45, 19.98),                 # off the host in plan
            _row(20, 20.6))                  # 0.6 m over the floor: touching
    root, dump = _host(tmp_path, rows)
    seats, counts = AR.host_seats(dump, root, _surface, (), frozenset(), AR.Law())
    assert [s.index for s in seats] == [1, 5]
    assert [s.elevation for s in seats] == pytest.approx([119.98, 120.6])
    assert {s.why for s in seats} == {AR.WHY}
    assert counts["agp_host_riders"] == 2 and counts["agp_host_rider_hosts"] == 1
    assert counts["agp_host_rider_floor_off_max_m"] == pytest.approx(0.6)


def test_a_taken_row_a_lifted_host_and_a_disarmed_law(tmp_path):
    root, dump = _host(tmp_path, (_row(10, 19.98), _row(11, 19.98)))
    seats, _c = AR.host_seats(dump, root, _surface, (), frozenset({2}), AR.Law())
    assert [s.index for s in seats] == [1]
    lifted = (types.SimpleNamespace(index=0, ground_z=101.0, lift_m=2.5),)
    seats, _c = AR.host_seats(dump, root, _surface, lifted, frozenset(), AR.Law())
    assert [s.elevation for s in seats] == pytest.approx([123.48, 123.48])
    assert AR.host_seats(dump, root, _surface, (), frozenset(), None) == ((), {})


def test_the_law_reads_the_level_bar_and_the_touch_margin():
    law = AR.law_of(LawTables.load().tables.structures.placement)
    assert law.bar_m == pytest.approx(0.5) and law.contact_m == pytest.approx(1.0)


def test_a_part_buried_under_its_building_is_no_part_of_its_group():
    LAW = LawTables.load()
    hall = _rect(0, 0, 40, 30, h=14.0)
    cube = _rect(18, 13, 20.5, 15.5, h=2.0, base=-51.0)   # buried, in plan inside
    sill = _rect(18, 13, 20.5, 15.5, h=0.5, base=-1.2)    # 0.7 m under: touching
    v = FV.view(_units(hall, cube, sill), LAW)
    gh, gc, gs = _groups(v, hall, cube, sill)
    assert gh == gs != gc
    # above the ground a plan overlap still joins (12-08p's open canopy)
    canopy = _rect(18, 13, 20.5, 15.5, h=0.5, base=20.0)
    assert len(set(_groups(FV.view(_units(hall, canopy), LAW), hall, canopy))) == 1
    # two anchor families meet only at the seat: plan alone joins them
    a0, a1 = (22.0, 50.0), (22.0, 50.0001)
    v = FV.view(_units(hall, anchor=a0) + _units(cube, anchor=a1), LAW)
    assert len(set(_groups(v, hall, cube))) == 1

