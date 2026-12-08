"""#2411: the stereo surface-model members of a base-terrain layer (band,
tile overlay, approach ring) are judged by the #2280 rule before the bake
(:mod:`elevation_access.stereo_layer_refusal`)."""
import os
import types

import numpy
import pytest

gdal = pytest.importorskip("osgeo.gdal")

from elevation_access.stereo_layer_refusal import judged_layer_path  # noqa: E402

ND = -32768.0
STEP = 0.001                       # degrees per pixel, the cells and surface
METRES = (100000.0, 100000.0)      # 100 m a pixel: the envelope reaches 1


def _cell(path, values, west, north):
    driver = gdal.GetDriverByName("GTiff")
    rows, columns = values.shape
    dataset = driver.Create(str(path), columns, rows, 1, gdal.GDT_Float32)
    dataset.SetGeoTransform((west, STEP, 0.0, north, 0.0, -STEP))
    band = dataset.GetRasterBand(1)
    band.SetNoDataValue(ND)
    band.WriteArray(values.astype(numpy.float32))
    dataset = None
    return str(path)


def _surface(values):
    """The working DEM over the tile square [0, 0.04] (tile-relative)."""
    rows, columns = values.shape
    return types.SimpleNamespace(
        alt_dem=values.astype(numpy.float32), nodata=ND, x0=0.0, y0=0.0,
        x1=(columns - 1) * STEP, y1=(rows - 1) * STEP,
        nxdem=columns, nydem=rows)


def _scene():
    """A sea (0 m) west of a 120 m cliff; the stereo cell carries the
    cliff sharper than the surface does and a 900 m cloud sheet at sea."""
    surface = numpy.zeros((41, 41))
    surface[:, 21:] = 120.0
    cell = numpy.zeros((40, 40))
    cell[:, 20:] = 125.0               # the cliff, one post sharper: kept
    cell[5:12, 3:10] = 900.0           # the cloud blunder
    return _surface(surface), cell


def _judge(tmp_path, layer, surface, is_stereo=lambda path: True):
    return judged_layer_path(layer, surface, (0, 0), None, METRES,
                             is_stereo, str(tmp_path / "judged"))


def _read(path):
    dataset = gdal.Open(path)
    return dataset.GetRasterBand(1).ReadAsArray()


def test_the_blunder_goes_and_the_cliff_stays(tmp_path):
    surface, values = _scene()
    layer = _cell(tmp_path / "cell_00_00_arcticdem2m_10m.tif", values,
                  0.0005, 0.0395)
    (path, records) = _judge(tmp_path, layer, surface)
    assert path != layer and os.path.dirname(path) == str(tmp_path / "judged")
    judged = _read(path)
    assert (judged[5:12, 3:10] == ND).all()
    assert (judged[:, 20:] == 125.0).all()
    assert records["cell_00_00_arcticdem2m_10m.tif"]["blunder"] == 49
    assert (_read(layer)[5:12, 3:10] == 900.0).all()   # the cache untouched


def test_a_vrt_reads_the_judged_member_and_keeps_the_others(tmp_path):
    surface, values = _scene()
    stereo = _cell(tmp_path / "cell_00_00_arcticdem2m_10m.tif", values,
                   0.0005, 0.0395)
    lidar = _cell(tmp_path / "cell_01_00_lidar_10m.tif",
                  numpy.full((40, 40), 900.0), 0.0405, 0.0395)
    vrt = str(tmp_path / "layer.vrt")
    gdal.BuildVRT(vrt, [stereo, lidar], srcNodata=ND, VRTNodata=ND)
    (path, records) = _judge(tmp_path, vrt, surface,
                             lambda member: "arcticdem2m" in member)
    assert list(records) == ["cell_00_00_arcticdem2m_10m.tif"]
    mosaic = _read(path)
    assert (mosaic[5:12, 3:10] == ND).all()
    assert (mosaic[:, 41:] == 900.0).all()      # the lidar member as it was


def test_no_stereo_member_or_nothing_refused_bakes_the_layer_itself(tmp_path):
    surface, values = _scene()
    layer = _cell(tmp_path / "cell_00_00_lidar_10m.tif", values,
                  0.0005, 0.0395)
    assert _judge(tmp_path, layer, surface, lambda p: False) == (layer, {})
    clean = values.copy()
    clean[5:12, 3:10] = 0.0
    quiet = _cell(tmp_path / "cell_00_00_arcticdem2m_q_10m.tif", clean,
                  0.0005, 0.0395)
    assert _judge(tmp_path, quiet, surface) == (quiet, {})
