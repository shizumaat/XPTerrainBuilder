"""The rock a cliff is made of (``O4_Cliff_Geology``)."""
import os
import sys

import numpy
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import O4_Cliff_Geology as GEOLOGY  # noqa: E402
import O4_File_Names as FNAMES  # noqa: E402


class _Tile:
    (lat, lon) = (42, -123)


@pytest.fixture
def tile(tmp_path, monkeypatch):
    monkeypatch.setattr(FNAMES, "Elevation_dir", str(tmp_path))
    return _Tile()


@pytest.mark.parametrize("name, lith, descrip, kind", [
    ("Western Volcanics", "Major: {andesite intrusives, pale olive}", "",
     GEOLOGY.COLUMNS),
    ("Trachytic intrusive rocks", "", "", GEOLOGY.COLUMNS),
    ("Tuff of a Rock", "Major: {lapilli tuff}; Major: {sandstone}", "",
     GEOLOGY.BROKEN),
    ("Canyon Basalt", "Lava flows; basalt", "Pahoehoe and aa",
     GEOLOGY.OTHER),
    ("Navajo Sandstone", "", "", GEOLOGY.BEDS),
    ("Marine beds", "Major:{siltstone},Incidental:{basalt}", "",
     GEOLOGY.OTHER),
    ("Granodiorite", "", "", GEOLOGY.OTHER),
    ("Limestone, Cretaceous", "limestone", "", GEOLOGY.OTHER),
    ("Older alluvium", "gravel, minor basalt", "", GEOLOGY.OTHER)])
def test_the_units_own_words_name_the_kind(name, lith, descrip, kind):
    assert GEOLOGY.kind_of(name, lith, descrip) == kind


def test_the_map_tiles_cover_the_tile():
    tiles = GEOLOGY._map_tiles(42, -123)
    assert len(tiles) == len(set(tiles)) <= 25
    assert (10, 163, 380) in tiles


def _answer(zxy):
    """A map tile of water in its west half and basalt in its east half."""
    from elevation_access.gdal_support import memory_vector_driver
    from osgeo import gdal, ogr, osr
    web = osr.SpatialReference()
    web.ImportFromEPSG(3857)
    side = 2 * 20037508.342789244 / 2 ** zxy[0]
    (west, north) = (zxy[1] * side - 20037508.342789244,
                     20037508.342789244 - zxy[2] * side)
    source = gdal.GetDriverByName(memory_vector_driver().GetName()).Create(
        "", 0, 0, 0, gdal.GDT_Unknown)
    layer = source.CreateLayer("units", web, ogr.wkbPolygon)
    for field in ("name", "lith", "descrip"):
        layer.CreateField(ogr.FieldDefn(field))
    for (name, a, b) in (("Water", 0, 0.5), ("Some Basalt", 0.5, 1)):
        feature = ogr.Feature(layer.GetLayerDefn())
        feature["name"] = name
        (x0, x1) = (west + a * side, west + b * side)
        feature.SetGeometry(ogr.CreateGeometryFromWkt(
            "POLYGON((%f %f,%f %f,%f %f,%f %f,%f %f))" % (
                x0, north, x1, north, x1, north - side, x0, north - side,
                x0, north)))
        layer.CreateFeature(feature)
    folder = "/vsimem/answer_%d_%d_%d" % zxy
    gdal.VectorTranslate(folder, source, format="MVT", datasetCreationOptions=[
        "MINZOOM=%d" % zxy[0], "MAXZOOM=%d" % zxy[0], "COMPRESS=NO"])
    name = "%s/%d/%d/%d.pbf" % ((folder,) + zxy)
    size = gdal.VSIStatL(name).size
    handle = gdal.VSIFOpenL(name, "rb")
    data = bytes(gdal.VSIFReadL(1, size, handle))
    gdal.VSIFCloseL(handle)
    return data


def test_the_map_is_asked_once_and_kept(tile, monkeypatch):
    pytest.importorskip("osgeo")
    asked = []
    monkeypatch.setattr(GEOLOGY, "_map_tiles", lambda lat, lon: [
        (10, 163, 380)])
    monkeypatch.setattr(GEOLOGY, "_get", lambda url: asked.append(url)
                        or _answer((10, 163, 380)))
    west = 163 / 1024 * 360 - 180
    lonlat = numpy.array([(west + 0.30, 42.0), (west + 0.17, 42.0),
                          (west + 0.05, 42.0)]) + (0, 0.015)
    expected = [GEOLOGY.COLUMNS, GEOLOGY.COLUMNS, GEOLOGY.OTHER]
    for _again in range(2):      # inland, a rock off the shore, open sea
        assert GEOLOGY.rock_kinds(tile, lonlat).tolist() == expected
    assert len(asked) == 1
    assert os.listdir(os.path.dirname(GEOLOGY.names_path(tile))) == [
        "rock_types.npz"]


def test_no_answer_leaves_x_planes_rock(tile, monkeypatch, capsys):
    def fails(url):
        raise OSError("no network")
    monkeypatch.setattr(GEOLOGY, "_get", fails)
    kinds = GEOLOGY.rock_kinds(tile, numpy.array([(-122.5, 42.5)]))
    assert kinds.tolist() == [GEOLOGY.OTHER]
    assert capsys.readouterr().out.count("geologic map") == 1
    assert not os.path.exists(GEOLOGY.names_path(tile))


@pytest.mark.parametrize("kind", [GEOLOGY.COLUMNS, GEOLOGY.BEDS])
def test_the_wall_wraps_and_is_the_same_every_time(kind):
    wall = GEOLOGY.relief(kind, 256)
    assert (wall == GEOLOGY.relief(kind, 256)).all()
    for axis in (0, 1):
        step = numpy.abs(numpy.diff(wall, axis=axis)).mean()
        seam = numpy.abs(wall.take(0, axis) - wall.take(-1, axis)).mean()
        assert seam < 2.5 * step
    (along, down) = (numpy.abs(numpy.diff(wall, axis=a)).mean()
                     for a in (1, 0))
    assert (along > 1.25 * down) == (kind == GEOLOGY.COLUMNS)
