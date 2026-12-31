"""WATER IS A DATUM — the v2 twins (owner RULINGS 2026-09-09m (1)(3);
mechanism 09o (1); spec ``docs/specs/auto-patch-v2/water-datum-spec.md``).

A synthetic frame with a CANAL cut across the graded strip:

* every ground vertex over the canal is PINNED at the water level and is
  no longer an unknown of the sheet;
* every other row that would govern such a vertex is withdrawn;
* the flat-site datum region excludes the canal;
* a sampler with no water witness changes nothing (the pre-change arm).

The LEVEL rule is read directly off :class:`TileWater`: sea 0.0, an
inland body its own DEM median.
"""
from __future__ import annotations

import numpy as np
import pytest
from shapely.geometry import box

from auto_patch_v2.classify.roles import Cell, Classification
from auto_patch_v2.constraints import generate, water, water_exempt
from auto_patch_v2.constraints.precedence import view
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import standing_levels
from auto_patch_v2.model.constraints import Diff, Linear, Pin, Source
from auto_patch_v2.planar.build import build
from tests.auto_patch_v2.test_crown import HALF_WIDTH, _rect
from tests.auto_patch_v2.test_v2smooth import RUN_LEN, _ValleyDem, _airport

#: The canal, in frame metres: a band across the strip's far side.
CANAL = box(-700.0, -100.0, 700.0, -60.0)
CANAL_LEVEL = 0.0


class _CanalDem(_ValleyDem):
    """The valley DEM plus a WATER WITNESS — the production frame's
    interface (``dem_production.ProductionDem.water_many`` /
    ``water_geometry``), nothing more."""

    provenance = {"synthetic": "V valley with a canal"}

    def water_many(self, xs, ys):
        xs = np.asarray(xs, float)
        ys = np.asarray(ys, float)
        wet = (xs >= -700.0) & (xs <= 700.0) & (ys >= -100.0) & (ys <= -60.0)
        level = np.where(wet, CANAL_LEVEL, np.nan)
        return wet, level

    def water_geometry(self, bounds=None):
        return CANAL if bounds is None else CANAL.intersection(box(*bounds))


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _map(law, dem):
    airport, r = _airport(law, dem, ())
    cells = (
        Cell(0, "runway", "09/27",
             _rect(r, -RUN_LEN / 2, -HALF_WIDTH, RUN_LEN / 2, HALF_WIDTH),
             (), 3, "D", "airside", "runway", {}),
        Cell(1, "primary_parallel", "taxiA", _rect(r, -400.0, 60.0, 400.0, 83.0),
             (), None, "D", "airside", "taxi", {}),
    )
    pm, _st = build(airport, Classification(tuple(cells), (), {}, ()), law)
    return pm, airport


@pytest.fixture(scope="module")
def canal(law):
    return _map(law, _CanalDem())


@pytest.fixture(scope="module")
def dry(law):
    return _map(law, _ValleyDem())


# ── (1) THE PIN ─────────────────────────────────────────────────────────

def test_ground_vertices_over_the_canal_are_pinned_at_the_water_level(canal, law):
    pm, airport = canal
    rows = water.water_pins(pm, law, airport)
    assert rows, "the canal crosses the graded strip: some ground stands on water"
    vw = view(pm, law)
    for r in rows:
        assert isinstance(r, Pin)
        assert r.z == pytest.approx(CANAL_LEVEL)
        x, y = vw.xy[r.v]
        assert CANAL.covers(box(x, y, x, y)), "a pin off the canal"
    # every candidate the canal covers is pinned, none of the dry ones
    wet = {r.v for r in rows}
    for v in vw.pavement_vertices:
        assert v not in wet, "pavement keeps its own law"


def test_no_water_witness_mints_nothing(dry, law):
    pm, airport = dry
    assert water.water_pins(pm, law, airport) == []


# ── (2) THE PIN IS THE VERTEX'S OWN LAW ─────────────────────────────────

def test_every_row_governing_a_pinned_vertex_is_withdrawn(canal, law):
    pm, airport = canal
    pins = water.water_pins(pm, law, airport)
    v = pins[0].v
    src = Source("fixture", "twin", ())
    band = Linear(((v, 1.0), (v + 1, -1.0)), -2.0, 0.0, src, None, None, v)
    both = Diff(v, pins[1].v, 0.05, 10.0, src)
    keep = Diff(v, 10 ** 6, 0.05, 10.0, src)       # one free end: the SHORE
    other_pin = Pin(v, 42.0, src)
    out, n = water_exempt(list(pins) + [band, both, keep, other_pin])
    assert n == 2
    assert keep in out and band not in out and both not in out
    at = standing_levels(law, [r for r in out if isinstance(r, Pin)])
    assert at[v][1] == pins[0].z, "water is the level, whatever the order"
    assert all(p in out for p in pins), "the water pins themselves survive"


def test_the_generator_is_registered_and_runs_before_the_seam(law, canal):
    from auto_patch_v2.constraints import GENERATORS
    names = [n for n, _fn in GENERATORS]
    assert "water_pins" in names
    assert names.index("water_pins") < names.index("seam_pins")
    pm, airport = canal
    cs, counts, _w = generate(pm, law, airport)
    assert counts["water_pins"] > 0
    assert counts["water_pin_row_withdrawn"] >= 0
    pinned = {p.v for p in cs.pins if p.source.generator == water.GEN}
    assert pinned, "the water pins reach the constraint set as PINS"
    for row in cs.linears:
        if getattr(row, "follows", None) in pinned:
            pytest.fail("a one-way row still governs a water-pinned vertex")


# ── (3) THE FLAT-SITE DATUM REGION ──────────────────────────────────────

def test_the_datum_region_excludes_the_canal():
    from auto_patch_v2.airport.flat_site import _cut_water
    region = box(-800.0, -400.0, 800.0, 400.0)
    cut, removed = _cut_water(_CanalDem(), region)
    assert removed == pytest.approx(CANAL.area, rel=1e-6)
    assert not cut.intersects(CANAL.buffer(-1.0))
    assert cut.covers(box(-100.0, 100.0, 100.0, 200.0))


def test_a_sampler_without_the_witness_leaves_the_region_alone():
    from auto_patch_v2.airport.flat_site import _cut_water
    region = box(-800.0, -400.0, 800.0, 400.0)
    cut, removed = _cut_water(_ValleyDem(), region)
    assert cut is region and removed is None


# ── the LEVEL rule ──────────────────────────────────────────────────────

def test_tile_water_levels_sea_zero_and_an_inland_body_its_dem_median():
    from auto_patch_v2.airport.dem_production import TileWater
    from shapely.geometry import MultiPolygon
    sea = MultiPolygon([box(0.0, 0.0, 0.1, 0.1)])
    lake = MultiPolygon([box(0.5, 0.5, 0.6, 0.6)])
    w = TileWater(25, 51, sea, lake)
    assert w.has_data and w.n_sea == 1 and w.n_inland == 1

    def sampler(lat, lon):
        return np.full(np.shape(lat), 12.5)

    lat = np.array([25.05, 25.55, 25.9])
    lon = np.array([51.05, 51.55, 51.9])
    idx = w.index_of(lat, lon)
    assert idx[0] >= 0 and idx[1] >= 0 and idx[2] == -1
    assert w.level_of(int(idx[0]), sampler) == 0.0          # SEA
    assert w.level_of(int(idx[1]), sampler) == pytest.approx(12.5)  # inland
    assert TileWater(25, 51, None, None).state()["has_data"] is False


def test_a_creek_that_falls_to_a_lake_takes_the_survey_along_its_course():
    """A narrow creek falling 100 m to 0 across the tile, mapped as one body
    with one level (its own mouth's, 72 m under the ground beside it): each
    point reads the survey there.  A pond on the same slope keeps its level."""
    from auto_patch_v2.airport.dem_production import ProductionDem, TileWater, _BakedTile
    from pyproj import Transformer
    from shapely.geometry import LineString, MultiPolygon

    creek = LineString([(0.1, 0.1), (0.9, 0.6)]).buffer(0.0005)
    pond = box(0.30, 0.70, 0.31, 0.71)
    dem = ProductionDem.__new__(ProductionDem)
    dem._inv = Transformer.from_crs("EPSG:4326", "EPSG:4326", always_xy=True)
    alt = np.repeat(np.linspace(100.0, 0.0, 101)[None, :], 101, axis=0)
    dem._tiles = {(43, -80): _BakedTile(43, -80, alt, 0.0, 1.0, 0.0, 1.0)}
    dem._water = {(43, -80): TileWater(43, -80, None, MultiPolygon([creek, pond]))}
    lon = np.array([-79.7, -79.5, -79.2, -79.699, -79.691, -79.95])
    lat = np.array([43.225, 43.35, 43.5375, 43.705, 43.705, 43.5])
    for _again in range(2):                     # the kept answer is the same
        wet, level = dem.water_many(lon, lat)
        assert wet.tolist() == [True] * 5 + [False]
        assert level[:3] == pytest.approx([70.0, 50.0, 20.0], abs=0.1)
        assert level[3] == level[4] == pytest.approx(69.5, abs=0.1)
        assert np.isnan(level[5])


# ── §46 (9) CENSUS ROW 16: the water mask ENTERS the frame ──────────────

def test_the_water_mask_takes_the_entry_projection():
    """§46 (5) / (9) row 16: the tile's water-mask polygons are lat/lon we
    did not compute — OSM/tile linework — so they ENTER the airport's
    metric frame and are quantised at ``Frame.entry``, like every other
    input.  Until this round they went through ``ProductionDem._fwd``, a
    SECOND spelling of the frame's forward projection, exactly as
    ``airport/load._vector_to_xy`` used to (RULINGS 2026-09-17d).

    ``bounds()`` keeps the exact one: the four INTEGER corners of the 1
    degree tile are a derived constant, not a coordinate in the layout
    (census row 15).
    """
    from shapely.geometry import MultiPolygon
    from auto_patch_v2.airport.dem_production import (ProductionDem, TileWater,
                                                      _entered)
    from auto_patch_v2.model.frame import Frame

    frame = Frame("ZZZZ", (25.25, 51.61), 11, input_quantum_m=0.001)
    dem = ProductionDem.__new__(ProductionDem)
    dem.frame = frame
    dem._enter = frame.entry()
    dem._tiles = {(25, 51): object()}
    # the mask stores rings as offsets from the tile's own SW corner
    ring = MultiPolygon([box(0.20, 0.20, 0.30, 0.30)])
    dem._water = {(25, 51): TileWater(25, 51, ring, None)}
    dem.water = lambda lat, lon: dem._water[(int(lat), int(lon))]

    got = ProductionDem.water_geometry(dem)
    assert got is not None and not got.is_empty
    xs, ys = got.exterior.coords.xy
    for v in list(xs) + list(ys):
        assert abs(v * 1000 - round(v * 1000)) < 1e-6, v       # ON the 1 mm grid

    # and the helper is the frame's own callable, one point at a time —
    # never a numpy re-spelling of the snap beside it
    import inspect
    code = "\n".join(line for line in inspect.getsource(_entered).splitlines()
                     if not line.lstrip().startswith("#"))
    assert "enter(" in code and "rint" not in code and "/ q" not in code
    src = inspect.getsource(ProductionDem.water_geometry)
    assert "self._fwd" not in src, "the water mask is back on the exact projection"
    assert "self._fwd" in inspect.getsource(ProductionDem.bounds), \
        "the integer tile corners must stay EXACT (census row 15)"

    # an UNQUANTISED frame (a fixture, a pre-46 capture) still projects
    plain = Frame("ZZZZ", (25.25, 51.61), 11)
    dem._enter = plain.entry()
    assert not ProductionDem.water_geometry(dem).is_empty
