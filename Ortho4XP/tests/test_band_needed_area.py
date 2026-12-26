"""#2335: a coastline band cell is fetched only over its shore strip.

Synthetic island in one 0.1 degree band cell (a fixture, not code): the
cell's WCS windows outside the strip are not asked, a cell with no shore
asks nothing, and the skipped windows read as nodata, never 0 m.
"""

import os
import re
import types

import numpy
import O4_Airport_Elevation_Insets as INSETS
import O4_Coastline_Band_Strip as STRIP
import pytest
from elevation_access.needed_area import box_needed, needing
from elevation_access.strategies.wcs_kvp import WcsKvpStrategy

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, Point  # noqa: E402
from shapely.geometry import box as shapely_box  # noqa: E402

_PROVIDERS = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "Providers", "Elevation")
#: The tile, one band cell in it, and a ~1 km square island at the cell's
#: south-west corner (tile-relative degrees, as OSM_to_MultiLineString).
_LAT, _LON = 16, -62
_CELL = (-61.6, 16.2, -61.5, 16.3)
_ISLAND = (0.402, 0.202, 0.411, 0.211)


@pytest.fixture(scope="module")
def dom():
    return INSETS.initialize_elevation_providers_dict(
        _PROVIDERS)["FRANCEDOM1M"]


def _strip(reach_m=1000.0, margin_m=180.0):
    (x0, y0, x1, y1) = _ISLAND
    coastline = LineString([(x0, y0), (x1, y0), (x1, y1), (x0, y1),
                            (x0, y0)])
    island = shapely_box(_LON + x0, _LAT + y0, _LON + x1, _LAT + y1)
    sea = shapely_box(_LON, _LAT, _LON + 1, _LAT + 1).difference(island)
    return STRIP.shore_strip(coastline, _LAT, _LON, reach_m, margin_m,
                             sea.wkt)


def _pixels(urls):
    return sum(int(re.search(r"WIDTH=(\d+)", url).group(1))
               * int(re.search(r"HEIGHT=(\d+)", url).group(1))
               for url in urls)


def test_island_cell_asks_only_the_shore_windows(dom):
    whole = WcsKvpStrategy()._request_urls(dom, _CELL, 1.0)
    with needing(STRIP.cell_strip(_strip(), _CELL)):
        strip = WcsKvpStrategy()._request_urls(dom, _CELL, 1.0)
    assert len(whole) == 9                       # 3 x 3 windows of 5010 px
    assert len(strip) == 1                       # the island's corner
    assert _pixels(strip) * 4 < _pixels(whole)   # 25 M of 122 M px


def test_strip_keeps_land_reach_and_drops_open_sea():
    strip = _strip()
    assert strip.contains(Point(_LON + 0.4065, _LAT + 0.2065))  # land
    assert strip.contains(Point(_LON + 0.4115, _LAT + 0.2065))  # margin
    assert not strip.contains(Point(_LON + 0.418, _LAT + 0.2065))  # sea


def test_a_cell_with_no_shore_asks_nothing(dom):
    far_cell = (-61.3, 16.2, -61.2, 16.3)
    needed = STRIP.cell_strip(_strip(), far_cell)
    assert needed.is_empty
    with needing(needed):
        assert WcsKvpStrategy()._request_urls(dom, far_cell, 1.0) == []
        assert not box_needed(far_cell)
    assert box_needed(far_cell)                  # no strip: all needed


def test_skipped_windows_read_nodata_never_zero(dom, tmp_path, monkeypatch):
    gdal = pytest.importorskip("osgeo.gdal")
    osr = pytest.importorskip("osgeo.osr")
    import requests

    definition = dict(dom, max_request_pixels="300")
    asked = []

    def _fake_get(url, timeout=None, headers=None):
        asked.append(url)
        (south, west, north, east) = [float(v) for v in re.search(
            r"BBOX=([^&]+)", url).group(1).split(",")]
        width = int(re.search(r"WIDTH=(\d+)", url).group(1))
        height = int(re.search(r"HEIGHT=(\d+)", url).group(1))
        path = str(tmp_path / ("answer%d.tif" % len(asked)))
        dataset = gdal.GetDriverByName("GTiff").Create(
            path, width, height, 1, gdal.GDT_Float32)
        dataset.SetGeoTransform((west, (east - west) / width, 0, north, 0,
                                 (south - north) / height))
        reference = osr.SpatialReference()
        reference.ImportFromEPSG(4326)
        dataset.SetProjection(reference.ExportToWkt())
        band = dataset.GetRasterBand(1)
        band.SetNoDataValue(-99999.0)
        band.WriteArray(numpy.full((height, width), 25.0, numpy.float32))
        dataset = band = None
        with open(path, "rb") as handle:
            return types.SimpleNamespace(status_code=200,
                                         content=handle.read())

    monkeypatch.setattr(requests, "get", _fake_get)
    whole = len(WcsKvpStrategy()._request_urls(definition, _CELL, 10.0))
    destination = str(tmp_path / "cell.tif")
    with needing(STRIP.cell_strip(_strip(), _CELL)):
        assert WcsKvpStrategy().fetch(definition, _CELL, 10.0, destination)
    assert 0 < len(asked) < whole
    out = gdal.Open(destination)
    data = out.GetRasterBand(1).ReadAsArray()
    nodata = out.GetRasterBand(1).GetNoDataValue()
    assert (data == nodata).any()                # the skipped open sea
    assert not (data == 0.0).any()               # never a false 0 m
    assert numpy.isclose(data[data != nodata], 25.0, atol=1e-3).all()


def test_a_remote_raster_is_read_only_where_it_is_needed(tmp_path):
    """A Cloud-Optimized GeoTIFF's warp: the same pixels as the whole
    cell's in the needed windows, nodata in the others."""
    gdal = pytest.importorskip("osgeo.gdal")
    osr = pytest.importorskip("osgeo.osr")
    from elevation_access.warp import warp_vsicurl_sources_to_geotiff
    source = str(tmp_path / "source.tif")
    raster = gdal.GetDriverByName("GTiff").Create(
        source, 900, 900, 1, gdal.GDT_Float32)
    raster.SetGeoTransform((-0.01, 2.0e-4, 0, 0.17, 0, -2.0e-4))
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    raster.SetProjection(wgs84.ExportToWkt())
    raster.WriteArray(numpy.add.outer(numpy.arange(900.0),
                                      numpy.arange(900.0)))
    raster = None
    read = {}
    for (name, area) in (("whole", None),
                         ("part", shapely_box(0.01, 0.12, 0.02, 0.13))):
        path = str(tmp_path / (name + ".tif"))
        with needing(area) as need:
            assert warp_vsicurl_sources_to_geotiff(
                [source], (0.0, 0.0, 0.15, 0.15), 10.0, path)
        assert need.limited == (area is not None)
        read[name] = gdal.Open(path).ReadAsArray()
    (whole, part) = (read["whole"], read["part"])
    assert part.shape == whole.shape
    held = part != -32768.0
    assert 0 < held.sum() == 512 * 512
    assert held[:512, :512].all()
    assert numpy.abs(part - whole)[held].max() < 1.0e-3
