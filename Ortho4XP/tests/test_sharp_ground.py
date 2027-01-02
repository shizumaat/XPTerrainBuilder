"""``O4_Sharp_Ground``: which blocks are worth 1 m data, and that the pick is
fetched once.  Synthetic ground; no network, no X-Plane."""

import os
import types

import numpy
import O4_Airport_Approach_Cover as COVER
import O4_Elevation_Level as LEVEL
import O4_File_Names as FNAMES
import O4_Sharp_Ground as SHARP
import pytest
import shapely

POSTING = 10.0


def _ground(profile, blocks=4, cells=24):
    """``profile`` of the metres east of the middle, the same north to south."""
    side = blocks * cells
    east = (numpy.arange(side) - side / 2) * POSTING
    return numpy.broadcast_to(profile(east), (side, side)).astype(float)


def test_a_cliff_scores_and_a_knife_edge_or_a_hill_does_not():
    def score(profile):
        return SHARP.score_blocks(_ground(profile), (POSTING, POSTING), 4)[1]

    cliff = score(lambda x: 100.0 * (x > 0))
    assert (cliff[:, 1:3].sum(axis=1) > SHARP.STEEP_M2).all()
    assert cliff[:, [0, 3]].max() == 0.0
    assert score(lambda x: 0.6 * x).max() == 0.0
    # 63 degrees on both sides of the crest, over a base 60 m wide
    ridge = score(lambda x: 2.0 * numpy.maximum(30.0 - abs(x), 0.0))
    assert ridge.max() < cliff.max() / 2


def test_a_mesas_rim_comes_before_a_mountainside():
    """Both as steep and as high; the rim starts at gentle ground."""
    def edges(profile):
        (near, steep) = SHARP.score_blocks(
            _ground(profile), (POSTING, POSTING), 4)
        assert steep.max() > SHARP.STEEP_M2
        return near.max()

    assert edges(lambda x: numpy.clip(1.5 * x, 0.0, 60.0)) > SHARP.STEEP_M2
    assert edges(lambda x: 1.5 * x) == 0.0


def test_a_rock_that_stands_alone_comes_before_a_mountainside():
    """Pilot Rock (+42-123): a small rock with no gentle ground at its foot
    against a mountainside of steeper blocks, one of them over the border
    of its cell."""
    (rock, side, beyond) = numpy.zeros((3, SHARP.BLOCKS, SHARP.BLOCKS))
    rock[20, 20] = SHARP.STEEP_M2 + 1
    side[10, 30:] = 9000.0
    beyond[10, 0] = 9000.0
    none = numpy.zeros(rock.shape)
    found = SHARP._in_order(
        {(1, 1): (none, rock), (5, 5): (none, side), (6, 5): (none, beyond)},
        [])
    assert found[0] == (1, 1, 20, 20)
    assert len(found) == 12
    assert (6, 5, 10, 0) in found


def test_a_rocks_blunt_top_does_not_cost_it_its_walls():
    """The top falls away on every side but is not itself steep: only steep
    ground is taken off a block's steep ground."""
    side = 4 * 24
    east = (numpy.arange(side) - side / 2) * POSTING
    away = numpy.hypot(*numpy.meshgrid(east, east))
    rock = numpy.interp(away, [0.0, 60.0, 80.0, 400.0],
                        [300.0, 255.0, 222.0, 60.0])
    (_edges, steep) = SHARP.score_blocks(rock, (POSTING, POSTING), 4)
    assert steep[1:3, 1:3].min() > SHARP.STEEP_M2


def test_a_rough_cell_is_named_by_its_place_in_the_tile():
    """The base raster reaches past the tile on every side."""
    heights = numpy.zeros((1021, 1021))
    # the cell third from the west, second from the south
    heights[1021 - 10 - 200 + 20:1021 - 10 - 120, 10 + 240:10 + 260] = 300.0
    dem = types.SimpleNamespace(x0=-0.01, x1=1.01, y0=-0.01, y1=1.01,
                                nxdem=1021, nydem=1021, alt_dem=heights)
    assert SHARP._rough_cells(dem, (80000.0, 111000.0)) == [(2, 1)]


@pytest.fixture
def tile(monkeypatch, tmp_path):
    """A tile with one rough cell, a cliff in it, and a fake fetch."""
    import O4_Airport_Elevation_Insets as INSETS

    monkeypatch.setattr(FNAMES, "Elevation_dir", str(tmp_path))
    monkeypatch.setattr(SHARP, "_enabled", lambda tile: True)
    monkeypatch.setattr(SHARP.DEM, "DEM", lambda *a, **k: None)
    monkeypatch.setattr(SHARP, "_rough_cells", lambda dem, scale: [(3, 4)])
    monkeypatch.setattr(INSETS, "baked_inset_boxes", lambda tile: [])
    monkeypatch.setattr(LEVEL, "resolve_approach_ring_plan", lambda *_: None)
    score = numpy.zeros((SHARP.BLOCKS, SHARP.BLOCKS))
    score[0, 0] = 5000.0            # the north-west corner of the cell
    score[20, 20:23] = (3000.0, 2000.0, 10.0)

    def look(tile, *_):
        folder = FNAMES.approach_ring_directory(tile.lat, tile.lon)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "cell_03_04_x_10.31m.tif")
        open(path, "w", encoding="utf-8", newline="\n").close()
        return ((score, score), [path])

    monkeypatch.setattr(SHARP, "_look", look)
    walked = []

    def walk(tile, column, row, _rung, _level, _path, outcomes, failed,
             area=None, asked=None):
        walked.append((column, row, area))
        path = LEVEL.FNAMES.coastline_band_cell_dem(
            tile.lat, tile.lon, column, row, "X", 1.0)
        open(path, "w", encoding="utf-8", newline="\n").close()
        failed.extend(tile.fails)
        return [path]

    monkeypatch.setattr(SHARP, "_walk", walk)
    return types.SimpleNamespace(lat=40, lon=-110, asked=walked, fails=[])


def test_only_the_sharp_blocks_are_fetched_and_only_once(tile):
    # the corner block's margin reaches into three more cells
    assert SHARP.ensure(tile, {}) == 4
    assert {cell[:2] for cell in tile.asked} == {
        (3, 4), (2, 4), (3, 5), (2, 5)}
    (area,) = [cell[2] for cell in tile.asked if cell[:2] == (3, 4)]
    assert area.contains(shapely.Point(-109.6988, 40.4988))
    assert area.contains(shapely.Point(-109.6488, 40.4488))
    assert area.area < 0.0001
    assert SHARP.ensure(tile, {}) == 4 and len(tile.asked) == 4
    # a lost 10 m file is looked for again, like a lost 1 m one
    (name,) = SHARP.look_cells(tile)
    path = os.path.join(FNAMES.approach_ring_directory(40, -110), name)
    os.remove(path)
    SHARP.ensure(tile, {})
    assert os.path.isfile(path)


def test_the_sharpest_blocks_come_first(tile, monkeypatch):
    monkeypatch.setattr(SHARP, "MOST_BLOCKS", 1)
    monkeypatch.setattr(SHARP, "MOST_TALLEST", 0)
    SHARP.ensure(tile, {})
    area = shapely.union_all([cell[2] for cell in tile.asked])
    assert area.contains(shapely.Point(-109.6988, 40.4988))
    assert not area.intersects(shapely.Point(-109.6488, 40.4488))


def test_a_gentler_cliff_by_an_airport_comes_before_a_far_canyon(
        tile, monkeypatch):
    # Billings, 2026-12-25: a canyon 80 km off took all 250 places and the
    # rims beside the airport got none
    canyon, rims = numpy.zeros((2, SHARP.BLOCKS, SHARP.BLOCKS))
    canyon[20, 20], rims[20, 20] = 9000.0, 2000.0
    looks = {(3, 4): (canyon, canyon), (6, 7): (rims, rims)}
    monkeypatch.setattr(SHARP, "_rough_cells", lambda dem, scale: list(looks))
    monkeypatch.setattr(SHARP, "_look",
                        lambda tile, column, row, *_: (looks[column, row], []))
    monkeypatch.setattr(SHARP, "MOST_BLOCKS", 1)
    monkeypatch.setattr(SHARP, "MOST_TALLEST", 0)
    SHARP.ensure(tile, {})
    assert {cell[:2] for cell in tile.asked} == {(3, 4)}
    tile.asked.clear()
    # an airport's elevation arrived since: the tile picks again
    monkeypatch.setattr(LEVEL, "resolve_approach_ring_plan", lambda *_: {
        "cells": [{"column": 6, "row": 7, "reach_ring": "ring1"},
                  {"column": 3, "row": 4, "reach_ring": "ring2"}]})
    SHARP.ensure(tile, {})
    assert {cell[:2] for cell in tile.asked} == {(6, 7)}


def test_the_tallest_cliff_gets_a_place_wherever_it_is(monkeypatch):
    """Multnomah Falls 45.5765, -122.1158: the 16th by its cliff, no gentle
    ground by it and no airport, came 1,188th."""
    monkeypatch.setattr(SHARP, "MOST_BLOCKS", 2)
    monkeypatch.setattr(SHARP, "MOST_TALLEST", 1)
    (rims, wall) = numpy.zeros((2, SHARP.BLOCKS, SHARP.BLOCKS))
    rims[20, 20:24] = (5000.0, 4000.0, 3000.0, 2000.0)
    wall[:, 10:30] = 8000.0         # a long mountainside
    wall[20, 20] = 46000.0
    found = SHARP._in_order({(3, 4): (rims, rims),
                             (8, 5): (numpy.zeros(wall.shape), wall)}, [(3, 4)])
    assert found[:3] == [(3, 4, 20, 20), (3, 4, 20, 21), (8, 5, 20, 20)]
    assert found[3] == (3, 4, 20, 22)       # the rest in its own order
    assert len(found) == len(set(found)) == 804


def test_every_steep_block_gets_its_10_m_data_under_the_sharp_ground(
        tile, monkeypatch):
    """Below the falls the base ground stood 94 m over the 10 m data."""
    monkeypatch.setattr(SHARP, "MOST_BLOCKS", 1)
    monkeypatch.setattr(SHARP, "MOST_TALLEST", 0)
    SHARP.ensure(tile, {})
    monkeypatch.setattr(LEVEL, "_approach_ring_layer_vrt",
                        lambda tile, layer, paths: layer["ring"])
    laid = []
    monkeypatch.setattr(
        LEVEL, "bake_overlay_layer_into_alt_dem",
        lambda tile, raster, *, region, label, feather_m, shore:
        laid.append((raster, region, feather_m)) or {"blended": True})
    tile.dem = types.SimpleNamespace(alt_dem=numpy.zeros((2, 2)))
    assert SHARP.bake(tile)
    assert [entry[0] for entry in laid] == ["look", "sharp"]
    (looked, sharp) = (entry[1] for entry in laid)
    left_out = shapely.Point(-109.6488, 40.4488)
    assert looked.contains(left_out) and not sharp.intersects(left_out)
    assert looked.contains(sharp)
    assert not looked.intersects(shapely.Point(-109.62, 40.42))
    assert laid[0][2] == SHARP.LOOK_FEATHER_M == 300.0


def test_the_10_m_data_never_covers_finer_or_the_users_own_ground(
        tile, monkeypatch):
    import O4_Custom_Patch_Ground as CUSTOM_GROUND

    SHARP.ensure(tile, {})
    monkeypatch.setattr(LEVEL, "_approach_ring_layer_vrt",
                        lambda tile, layer, paths: layer["ring"])
    (corner, middle) = (shapely.Point(at) for at in (
        (-109.6988, 40.4988), (-109.6488, 40.4488)))
    band = corner.buffer(0.001)
    monkeypatch.setattr(LEVEL, "_coastline_band_finer_footprint",
                        lambda tile, class_m: band)
    # no band is laid unless the tile asks for one
    assert SHARP.looked_layer(tile)[1].contains(corner)
    tile.elevation_level = "coastline"
    area = SHARP.looked_layer(tile)[1]
    assert area.contains(middle) and not area.intersects(corner)
    # ... it lies under the band, whose holes take its shape
    under = []
    monkeypatch.setattr(
        LEVEL, "bake_overlay_layer_into_alt_dem",
        lambda tile, raster, **how: under.append(how["region"])
        or {"blended": True})
    tile.dem = types.SimpleNamespace(alt_dem=numpy.zeros((2, 2)))
    assert SHARP.bake_under_band(tile)
    assert under[0].contains(corner) and not under[0].intersects(middle)
    assert SHARP.sharp_layer(tile)[1].contains(corner)
    monkeypatch.setattr(CUSTOM_GROUND, "left_out",
                        lambda tile: {"XXXX": middle.buffer(0.001)})
    for layer in (SHARP.looked_layer, SHARP.sharp_layer):
        assert not layer(tile)[1].intersects(middle)


def test_steep_blocks_move_the_meshs_points_and_add_none(tile, monkeypatch):
    """Portland: counted in the weights, 10 m data round the steep blocks took
    the tile from 3.8 M to 5.5 M triangles."""
    import O4_Curv_Data_Posting as POSTING_MAP

    area = shapely.box(-109.7, 40.4, -109.6, 40.5)
    monkeypatch.setattr(SHARP, "looked_layer", lambda tile: ("x.vrt", area))
    monkeypatch.setattr(POSTING_MAP, "_finer_data_boxes", lambda tile: [])
    monkeypatch.setattr(POSTING_MAP, "_ring_regions", lambda tile: [])
    tile.working_grid_factor = 9
    tile.dem = types.SimpleNamespace(y0=0.0, y1=1.0, nydem=10801)
    posting = POSTING_MAP.finest_posting_m(tile)
    assert posting[550, 350] < 11.0 < 90.0 < posting[100, 100]
    weights = numpy.ones((POSTING_MAP.WEIGHT_CELLS,) * 2)
    POSTING_MAP.apply_data_posting_weights(tile, weights)
    assert weights[550, 350] == weights[100, 100] < 0.12


def test_an_airports_own_lidar_is_left_out(tile, monkeypatch):
    import O4_Airport_Elevation_Insets as INSETS

    monkeypatch.setattr(INSETS, "baked_inset_boxes", lambda tile: [
        ((-109.72, 40.48, -109.68, 40.52), 1.0, "a.tif"),
        ((-109.7, 40.4, -109.6, 40.5), 10.0, "b.tif")])
    assert SHARP.ensure(tile, {}) == 1
    assert not tile.asked[0][2].intersects(shapely.Point(-109.6988, 40.4988))


def test_a_source_that_failed_is_asked_again(tile):
    tile.fails.append("cell")
    SHARP.ensure(tile, {})
    tile.fails.clear()
    before = len(tile.asked)
    SHARP.ensure(tile, {})
    assert len(tile.asked) == 2 * before


@pytest.mark.parametrize("setting", [
    {"steep_elevation": False}, {"custom_dem": "mine.tif"},
    {"elevation_level": "10"}])
def test_the_users_own_choice_of_elevation_stands(setting):
    assert not SHARP._enabled(types.SimpleNamespace(**setting))
    assert SHARP.sharp_layer(types.SimpleNamespace(**setting)) is None


def test_only_a_square_with_a_cliff_gets_sharper_photos(tmp_path, monkeypatch):
    """Not every square the sharp ground touches; none with the photos off."""
    gdal = pytest.importorskip("osgeo.gdal")
    from osgeo import osr

    (north, west, step) = (40.24, -109.56, 1e-4)        # about 10 m
    z = numpy.zeros((400, 1200), "f4")
    z[:, 600:] = 150.0                                  # one wall, north-south
    path = str(tmp_path / "a.tif")
    out = gdal.GetDriverByName("GTiff").Create(path, 1200, 400, 1,
                                               gdal.GDT_Float32)
    out.SetGeoTransform((west, step, 0, north, 0, -step))
    crs = osr.SpatialReference()
    crs.ImportFromEPSG(4326)
    out.SetProjection(crs.ExportToWkt())
    out.GetRasterBand(1).WriteArray(z)
    out = None
    tile = types.SimpleNamespace(lat=40, lon=-110, steep_imagery=True)
    area = shapely.box(west, north - 400 * step, west + 1200 * step, north)
    monkeypatch.setattr(SHARP, "_read_index", lambda tile: {"cells": ["a.tif"]})
    monkeypatch.setattr(SHARP, "sharp_layer", lambda tile: (path, area))
    taken = COVER.cliff_squares(tile, 18)
    touched = COVER.region_squares(
        shapely.box(0.44, 0.2, 0.56, 0.24), 40, -110, 18)
    assert taken and taken < touched
    wall = west + 600 * step + 110
    for square in touched:
        (x0, _y0, x1, _y1) = COVER.square_bounds(*square, 18, 40, -110)
        if x1 < wall - 0.0013 or x0 > wall + 0.0013:    # over 100 m off
            assert square not in taken
    tile.steep_imagery = False
    assert not COVER.cliff_squares(tile, 18)
    tile.steep_imagery = True
    monkeypatch.setattr(SHARP, "sharp_layer", lambda tile: None)
    assert not COVER.cliff_squares(tile, 18)


def test_the_cliffs_do_not_need_the_airports_own_elevation(monkeypatch):
    monkeypatch.setattr(SHARP.LEVEL, "has_gdal", True)
    assert SHARP._enabled(types.SimpleNamespace(
        approach_rings="off", airport_elevation_insets="None",
        elevation_level="90"))
