"""The lidar shoreline (#2328, docs/specs/lidar-shoreline-spec.md):
inside a 1 m band the lidar's own water edge replaces OSM's, at one
derivation site both coastline readers apply.  Synthetic grids at a 2 m
posting; OSM sea is every column >= 50 (the OSM line at column 50).
"""

from __future__ import annotations

import json
import os
import sys
import types

import numpy
import pytest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src")
)

import O4_Lidar_Shoreline as LS  # noqa: E402

N = 100
P = 2.0
COLS = numpy.tile(numpy.arange(N), (N, 1))
OSM_SEA = COLS >= 50
NEAR = numpy.abs(COLS - 50) * P <= LS.REACH_M
NONE = numpy.zeros((N, N), dtype=bool)


def _lidar(last_land_col, height=1.2):
    """Valid land up to ``last_land_col``, nodata (the sea) beyond."""
    valid = COLS <= last_land_col
    values = numpy.where(valid, height, -32768.0)
    return values, valid


def test_cliff_lidar_land_seaward_of_osm_turns_land():
    values, valid = _lidar(57)          # the cliff foot 16 m past OSM
    to_sea, to_land = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert not to_sea.any()
    assert to_land.sum() == N * 8 and to_land[:, 50:58].all()


def test_beach_lidar_sea_landward_of_osm_turns_sea():
    values, valid = _lidar(44)          # nodata starts 10 m inland of OSM
    to_sea, to_land = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert not to_land.any()
    assert to_sea[:, 45:50].all() and to_sea.sum() == N * 5


def test_zero_metre_valid_cells_are_sea():
    values, valid = _lidar(60)
    values[:, 45:61] = -0.3             # topobathy returns below 0 m
    to_sea, to_land = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert to_sea[:, 45:50].all() and not to_land.any()


def test_seam_beyond_reach_keeps_osm():
    values, valid = _lidar(10)          # lidar ends 80 m inland: beyond S
    to_sea, _ = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert not to_sea.any()             # a survey edge, not a shore
    values, valid = _lidar(30)          # lidar sea 40 m inland: inside S
    to_sea, _ = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert to_sea[:, 31:50].all() and to_sea.sum() == N * 19


def test_an_airport_on_a_lidar_coast_takes_the_lidar_line():
    """Owner 2026-11-29: no aerodrome box keeps OSM any more: a seawall
    shore 16 m seaward of OSM (a reclaimed apron edge) is land."""
    values, valid = _lidar(57)
    _, to_land = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert to_land[:, 50:58].all()


def test_land_hole_and_pier_noise_do_not_move_the_shore():
    values, valid = _lidar(49)
    valid[40:45, 20:25] = False         # a nodata hole on land, closed
    values[~valid] = -32768.0
    valid[10:15, 70:75] = True          # a 100 m2 pier deck return
    values[10:15, 70:75] = 2.0
    to_sea, to_land = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert not to_sea.any() and not to_land.any()


def _cliff():
    """A cliff whose face the lidar lacks (columns 30-49, 40 m) above OSM's
    water line, behind it 60 m of ground."""
    values = numpy.where(COLS < 30, 60.0, -32768.0)
    return values, COLS < 30


def test_a_cliff_face_the_lidar_lacks_is_no_sea():
    values, valid = _cliff()
    assert not any(grid.any() for grid in LS._classify(
        values, valid, OSM_SEA, NEAR, P))


def test_a_beach_at_its_foot_does_not_make_the_face_sea():
    """The void between a cliff and its beach lies nearer the low lidar."""
    values, valid = _cliff()
    beach = (COLS >= 46) & (COLS < 50) & (numpy.arange(N)[:, None] > 20)
    values[beach], valid = 1.0, valid | beach       # open to the sea above
    to_sea, _ = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert not to_sea.any()


def test_the_lidars_own_water_surface_is_no_land():
    """A survey holds its water flat at its own level, above 0 or not: what
    runs on past the reach is water, a shore that ends inside it is land."""
    values, valid = _lidar(99)
    values[:, 50:] = 0.83
    to_sea, to_land = LS._classify(values, valid, OSM_SEA, NEAR, P)
    assert not to_sea.any() and not to_land.any()


def test_ground_a_survey_left_out_or_filled_with_zero_is_no_sea():
    values, valid = _lidar(99)
    values[40:60, :50] = 0.0            # a strip of OSM's land, to the frame
    for known in (valid, valid & (values > 0.0)):
        to_sea, _ = LS._classify(values, known, OSM_SEA, NEAR, P)
        assert not to_sea.any()


def _sea_square():
    from shapely import geometry

    sea = geometry.box(0.5, 0.0, 1.0, 1.0)                # frame-touching
    island = geometry.box(0.7, 0.4, 0.8, 0.5)
    lagoon = geometry.box(0.1, 0.1, 0.2, 0.2)              # interior sea
    return sea.difference(island).union(lagoon)


def test_coastline_round_trip_rebuilds_the_sea():
    import O4_Vector_Map as VMAP

    sea = _sea_square()
    line = LS._sea_to_coastline(sea)
    rebuilt = VMAP.sea_area_from_coastline(line, 22, -160, False)
    assert rebuilt.symmetric_difference(sea).area < 1e-9


def test_apply_reads_the_product_and_rewrites_the_line(tmp_path, monkeypatch):
    import O4_Vector_Map as VMAP
    from shapely import geometry

    sea = geometry.box(0.5, 0.0, 1.0, 1.0)
    osm_line = LS._sea_to_coastline(sea)
    to_sea = geometry.box(0.49, 0.2, 0.5, 0.3)
    to_land = geometry.box(0.5, 0.6, 0.51, 0.7)
    product = {"key": "k", "to_sea": to_sea.wkb_hex,
               "to_land": to_land.wkb_hex}
    (tmp_path / LS.PRODUCT_NAME).write_text(json.dumps(product), encoding="utf-8",
                                         newline="\n")
    monkeypatch.setattr(LS, "_sources", lambda tile: ("band.vrt", [], "k"))
    tile = types.SimpleNamespace(lat=22, lon=-160, build_dir=str(tmp_path))
    line = LS.apply_lidar_shoreline(osm_line, tile)
    rebuilt = VMAP.sea_area_from_coastline(line, 22, -160, False)
    expected = sea.union(to_sea).difference(to_land)
    assert rebuilt.symmetric_difference(expected).area < 1e-9
    stale = types.SimpleNamespace(lat=22, lon=-160, build_dir=str(tmp_path))
    monkeypatch.setattr(LS, "_sources", lambda tile: ("band.vrt", [], "other"))
    assert LS.apply_lidar_shoreline(osm_line, stale) is osm_line


def test_polygons_are_the_true_cells_simplified():
    pytest.importorskip("osgeo")
    grid = numpy.zeros((50, 50), dtype=bool)
    grid[10:20, 5:45] = True            # a 20 x 80 m strip
    grid[30, 30] = True                 # one 4 m2 speck: below 4 P^2, dropped
    grid[15, 20] = False                # a hole as small: filled
    step = P / LS.GEO.lat_to_m
    polygons = LS._polygons(grid, (0.0, step, 0.0, 0.0, 0.0, -step),
                            LS.GEO.lat_to_m ** 2, P)
    areas = sorted(p.area * LS.GEO.lat_to_m ** 2 for p in polygons.geoms)
    # corners rounded off by the stair smoothing: a few % of a small strip
    assert len(areas) == 1 and abs(areas[0] - 1600.0) < 100.0
    assert not polygons.geoms[0].interiors


def test_a_diagonal_shore_is_a_line_not_stairs():
    """Owner 2026-11-29 (LESO, 5 m band): the cells' staircase is
    smoothed into a straight edge."""
    pytest.importorskip("osgeo")
    n = 60
    grid = numpy.tri(n, n, dtype=bool)          # a 45-degree staircase
    step = P / LS.GEO.lat_to_m
    polygons = LS._polygons(grid, (0.0, step, 0.0, 0.0, 0.0, -step),
                            LS.GEO.lat_to_m ** 2, P)
    (polygon,) = polygons.geoms
    # the raw staircase has ~2n vertices; smoothed, a handful remain
    assert len(polygon.exterior.coords) < 20


def _product_tile(tmp_path, monkeypatch, to_sea, key="k"):
    from shapely import geometry

    product = {"key": key, "to_sea": to_sea.wkb_hex,
               "to_land": geometry.MultiPolygon().wkb_hex}
    (tmp_path / LS.PRODUCT_NAME).write_text(json.dumps(product), encoding="utf-8",
                                         newline="\n")
    monkeypatch.setattr(LS, "_sources", lambda tile: ("band.vrt", [], "k"))
    return types.SimpleNamespace(lat=22, lon=-160, build_dir=str(tmp_path))


def test_the_product_keys_the_patch_dem_fingerprint(tmp_path, monkeypatch):
    """A moved shore rebuilds the patch; the same shore re-derived (new
    key, same geometry) keeps it; no product adds no row."""
    from auto_patch import provenance as PROV
    from shapely import geometry

    bare = types.SimpleNamespace(lat=22, lon=-160, build_dir=None)
    assert LS.product_identity(bare) == ""
    one = _product_tile(tmp_path, monkeypatch, geometry.box(0.49, 0.2, 0.5, 0.3))
    first = PROV.dem_fingerprint(one)
    assert first != PROV.dem_fingerprint(bare)
    again = _product_tile(tmp_path, monkeypatch,
                          geometry.box(0.49, 0.2, 0.5, 0.3), key="k")
    assert PROV.dem_fingerprint(again) == first
    moved = _product_tile(tmp_path, monkeypatch,
                          geometry.box(0.48, 0.2, 0.5, 0.3))
    assert PROV.dem_fingerprint(moved) != first


def test_the_product_exists_before_any_coastline_consumer():
    """First build: DEM prep derives the product before it returns, the
    patches run only after DEM prep, and the patch selection (the one
    step before it) reads no coastline."""
    import inspect

    import O4_Vector_Map as VMAP
    from auto_patch import selection

    # the frame's fetches run under the tile's frame lock (#2384,
    # ``_fetch_tile_frame``); the product is derived there
    prep = inspect.getsource(VMAP.load_airports_and_prepare_dem)
    frame = inspect.getsource(VMAP._fetch_tile_frame)
    assert "ensure_lidar_shoreline(" in frame
    assert prep.index("_fetch_tile_frame(") < prep.index(
        "compose_tile_dem_from_disk(")
    assert prep.index("derive_auto_patch_selection(") < prep.index(
        "_fetch_tile_frame(")
    for reader in ("coastline_multilinestring", "include_sea",
                   "cached_tile_water", "constrained_shore"):
        assert reader not in inspect.getsource(selection)
        assert reader not in inspect.getsource(
            VMAP.derive_auto_patch_selection)
    assert "generate_auto_patches(" in inspect.getsource(
        VMAP.run_auto_patch_generation)
    build = inspect.getsource(VMAP.include_airports)
    assert build.index("= load_airports_and_prepare_dem(tile)") < \
        build.index("run_auto_patch_generation(")
    assert "_constrained_shore" in LS._MEMOS


# --- RULINGS 2026-11-30a: a surface model never sets the shoreline -------

PROVIDERS = {
    "GROUND": {"code": "GROUND"},
    "GROUND_DSM": {"code": "GROUND_DSM", "stereo_surface_model": True},
    "RADAR": {"code": "RADAR", "surface_model_building_masking": True},
}


@pytest.mark.parametrize("name, sets", [
    ("cell_03_07_ground_1m_1.00m.tif", True),
    ("cell_03_07_ground_dsm_2m_2.00m.tif", False),   # the longest code
    ("cell_03_07_radar_2.00m.tif", False),
    ("cell_03_07_unknown_1m_1.00m.tif", False),      # nobody's: OSM stands
])
def test_only_a_ground_model_cell_sets_the_shore(name, sets):
    assert LS._sets_the_shore(os.path.join("band", name), PROVIDERS) is sets


def test_the_shipped_surface_models_are_excluded():
    import O4_Airport_Elevation_Insets as INSETS

    INSETS.initialize_elevation_providers_dict(os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "Providers", "Elevation"))
    out = {code for code in INSETS.elevation_providers_dict
           if not LS._sets_the_shore("cell_00_00_%s_x.tif" % code.lower(),
                                     INSETS.elevation_providers_dict)}
    assert out == {"ARCTICDEM2M", "COPERNICUSGLO30"}


@pytest.mark.parametrize("seaward", (-6, 6))
def test_no_strip_of_the_old_ground_stays_along_the_old_line(
        tmp_path, seaward):
    """PHPA: OSM's line crosses the cells at a slant; the lidar's shore lies
    6 cells inland of it, or seaward.  Between the two nothing stays."""
    pytest.importorskip("osgeo")
    from osgeo import gdal
    from shapely import affinity, geometry

    n, step = 200, P / LS.GEO.lat_to_m
    rows, cols = numpy.mgrid[0:n, 0:n] + 0.5
    line = lambda x: 60.0 + 0.37 * x + 4.0 * numpy.sin(x / 9.0)  # noqa: E731
    valid = rows > line(cols) - seaward
    path = str(tmp_path / "inset.tif")
    raster = gdal.GetDriverByName("GTiff").Create(path, n, n, 1,
                                                  gdal.GDT_Float32)
    raster.SetGeoTransform((0.0, step, 0.0, 0.0, 0.0, -step))
    band = raster.GetRasterBand(1)
    band.SetNoDataValue(-32768.0)
    band.WriteArray(numpy.where(valid, 1.2, -32768.0))
    band = raster = None
    shore = [(x * step, -y * step)
             for x in numpy.arange(-2.0, n + 3.0) for y in [line(x)]]
    frame = geometry.box(*(step * numpy.array(
        (10, 10 - n, n - 10, -10))))           # clear of the raster's corners
    sea = geometry.Polygon(shore + [(shore[-1][0], 0.0), (shore[0][0], 0.0)])
    near = geometry.LineString(shore).buffer(LS.REACH_M / LS.GEO.lat_to_m)
    to_sea, to_land = LS._cell(path, sea.wkt, near.wkt)
    new = LS._merged_sea(sea, to_sea, to_land)
    for part in (new.intersection(frame), frame.difference(new)):
        metres = affinity.scale(part, *[LS.GEO.lat_to_m] * 2, origin=(0, 0))
        assert metres.geom_type == "Polygon" and not metres.interiors
        strips = metres.difference(metres.buffer(-1.0).buffer(1.1))
        assert strips.area < 2.0
    assert abs((to_sea if seaward < 0 else to_land).area
               / (abs(seaward) * n * step * step) - 1.0) < 0.5


def _band_of(tmp_path, monkeypatch, names, insets=()):
    """``_derive`` over a band of two cells side by side (edge at lon
    0.10): 5 m land reaching 16 m past an OSM shore along lat 0.975.  The
    ``names`` at the places in ``insets`` are airport insets, no cells."""
    import O4_Airport_Elevation_Insets as INSETS
    import O4_Vector_Map as VMAP
    pytest.importorskip("osgeo")
    from osgeo import gdal, osr
    from shapely import geometry

    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    step = P / LS.GEO.lat_to_m
    files = []
    for k, name in enumerate(names):
        path = str(tmp_path / name)
        raster = gdal.GetDriverByName("GTiff").Create(
            path, 200, 100, 1, gdal.GDT_Float32)
        raster.SetGeoTransform((20.1 + (k - 1) * 200 * step, step, 0.0,
                                10.975 + 50 * step, 0.0, -step))
        raster.SetProjection(srs.ExportToWkt())
        band = raster.GetRasterBand(1)
        band.SetNoDataValue(-32768.0)
        values = numpy.full((100, 200), 5.0)
        values[:42, :] = -32768.0              # the sea, north of the shore
        band.WriteArray(values)
        band = raster = None
        files.append(path)
    cells = [f for k, f in enumerate(files) if k not in insets]
    vrt = str(tmp_path / "band.vrt") if cells else None
    if cells:
        gdal.BuildVRT(vrt, cells).FlushCache()
    line = geometry.MultiLineString([[(0.0, 0.975), (1.0, 0.975)]])
    monkeypatch.setattr(VMAP, "cached_coastline_multilinestring",
                        lambda tile: (line, False))
    monkeypatch.setattr(VMAP, "sea_area_from_coastline",
                        lambda *a: geometry.box(0.0, 0.975, 1.0, 1.0))
    monkeypatch.setattr(INSETS, "elevation_providers_dict", PROVIDERS)
    product = LS._derive(types.SimpleNamespace(lat=10, lon=20), vrt,
                         [files[k] for k in insets])
    return None if product is None else product[:2]


def test_a_surface_model_band_derives_no_product(tmp_path, monkeypatch):
    assert _band_of(tmp_path, monkeypatch, [
        "cell_00_00_ground_dsm_2.00m.tif", "cell_01_00_radar_2.00m.tif",
    ]) is None


def test_a_surface_model_band_leaves_the_osm_coast(tmp_path, monkeypatch):
    """The whole step: a product of an earlier rule is removed, none is
    written, the coastline is returned untouched."""
    from shapely import geometry

    (tmp_path / LS.PRODUCT_NAME).write_text(
        "{}", encoding="utf-8", newline="\n")
    monkeypatch.setattr(LS, "_sources", lambda tile: ("band.vrt", [], "k"))
    monkeypatch.setattr(LS, "_derive", lambda tile, vrt, insets: None)
    tile = types.SimpleNamespace(lat=10, lon=20, build_dir=str(tmp_path))
    assert LS.ensure_lidar_shoreline(tile) is None
    assert not (tmp_path / LS.PRODUCT_NAME).exists()
    line = geometry.MultiLineString([[(0.0, 0.5), (1.0, 0.5)]])
    assert LS.apply_lidar_shoreline(line, tile) is line
    assert LS.product_identity(tile) == ""


def test_a_ground_neighbour_sets_the_shore_up_to_the_cell_edge(
        tmp_path, monkeypatch):
    both = _band_of(tmp_path, monkeypatch, [
        "cell_00_00_ground_2.00m.tif", "cell_01_00_ground_2.00m.tif"])
    _, land = _band_of(tmp_path, monkeypatch, [
        "cell_00_00_ground_2.00m.tif", "cell_01_00_radar_2.00m.tif"])
    assert not land.is_empty
    edge = P / LS.GEO.lat_to_m
    assert land.bounds[2] <= 0.1 + edge < both[1].bounds[2]
    assert land.area == pytest.approx(both[1].area / 2, rel=0.05)
    west = both[1].intersection(land.envelope)
    assert land.symmetric_difference(west).area < 0.02 * land.area


# --- an airport's own lidar inset sets the shore without a band ---------


def test_an_airports_inset_gives_the_shore_a_band_cell_gives(
        tmp_path, monkeypatch):
    cells = ["cell_00_00_ground_2.00m.tif", "cell_01_00_ground_2.00m.tif"]
    band = _band_of(tmp_path, monkeypatch, cells)
    alone = _band_of(tmp_path, monkeypatch, cells, insets=(0, 1))
    beside = _band_of(tmp_path, monkeypatch, cells, insets=(1,))
    for other in (alone, beside):
        for (one, two) in zip(band, other, strict=True):
            assert one.symmetric_difference(two).area <= 0.02 * one.area


@pytest.fixture
def one_inset(tmp_path, monkeypatch):
    """A tile whose only baked inset is ``ZZZZ_<code>.tif``; the returned
    call states its sidecar."""
    import O4_Airport_Elevation_Insets as INSETS

    def of(code, **meta):
        path = tmp_path / ("ZZZZ_%s.tif" % code.lower())
        path.write_bytes(b"x")
        path.with_suffix(".json").write_text(
            json.dumps(meta), encoding="utf-8", newline="\n")
        monkeypatch.setattr(INSETS, "elevation_providers_dict", PROVIDERS)
        monkeypatch.setattr(INSETS, "bake_candidate_inset_paths",
                            lambda tile: [str(path)])
        return types.SimpleNamespace(lat=10, lon=20), str(path)
    return of


@pytest.mark.parametrize("code, meta, sets", [
    ("GROUND", {"native_resolution_m": 1.0}, True),
    ("GROUND", {"native_resolution_m": 30.0}, False),
    ("RADAR", {"native_resolution_m": 2.0}, False),
    ("GROUND", {"native_resolution_m": 5.0,
                "provider_fill": {"valid_fraction": 0.3}}, False),   # #2271
])
def test_which_insets_set_the_shore(one_inset, code, meta, sets):
    tile, path = one_inset(code, **meta)
    assert LS._shore_insets(tile) == ([path] if sets else [])


def test_a_new_inset_file_makes_the_product_stale(one_inset):
    tile, path = one_inset("GROUND", native_resolution_m=1.0)
    first = LS._sources(tile)
    assert first[:2] == (None, [path]) and first == LS._sources(tile)
    os.utime(path, (1, 1))
    assert LS._sources(tile)[2] != first[2]
