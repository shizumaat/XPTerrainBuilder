"""What a cliff is made of, and the picture that fits it (owner 2026-12-30).

:func:`rock_kinds` names the kind of rock at points of a tile, read from
Macrostrat's geologic map of the world (https://macrostrat.org, CC BY 4.0;
its units are the geological surveys' own).  The map is asked for once per
tile, when the tile has a cliff, and kept with the tile's elevation as the
units' own words on a grid, so a better reading of the words asks nothing
again.  Without an answer every cliff keeps X-Plane's picture.

:func:`relief` is the wall of such a rock, in metres: columns of cooled lava,
or beds of sandstone.  Other rock keeps X-Plane's picture.
"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import numpy
import O4_Sharp_Ground as SHARP
import O4_UI_Utils as UI

__all__ = ["BEDS", "BROKEN", "COLUMNS", "CREDIT", "OTHER", "WALL_M", "names_path",
           "kind_of", "relief", "rock_kinds"]

#: The kinds of rock.  ``BROKEN`` (tuff) and ``OTHER`` take X-Plane's picture.
(OTHER, COLUMNS, BEDS, BROKEN) = range(4)
CREDIT = "Rock types: Macrostrat and the geological surveys it draws on, CC BY 4.0."
#: Metres of wall a picture of :func:`relief` covers, each way.
WALL_M = 240.0

_URL = "https://tiles.macrostrat.org/carto/%d/%d/%d.mvt"
_ZOOM = 10
_TIMEOUT_S = 10
#: No more is asked for once the map has taken this long.
_MOST_S = 40.0
_WORKERS = 4
#: Cells of the kept grid along each side of the tile (about 60 m), and how
#: far a cliff the map shows as water takes the nearest rock's kind.
_CELLS = 1800
_SHORE_CELLS = 30

_LOOSE = re.compile(r"alluvi|colluvi|landslide|talus|gravel|unconsolidated"
                    r"|\btill\b|glacial drift")
_SMOOTH_LAVA = re.compile(r"p[aā]hoehoe|shield")
_ASH = re.compile(r"\btuff|lapilli|volcaniclastic|breccia|ignimbrite")
_LAVA = re.compile(r"basalt|andesit|trachy|dacit|phonolit|dolerite|diabase")
_SAND = re.compile(r"sandstone|arenite")


def names_path(tile):
    """The tile's kept answer."""
    return os.path.join(os.path.dirname(SHARP.index_path(tile)),
                        "rock_types.npz")


def kind_of(name, lith, descrip=""):
    """The kind of rock of a map unit, from its own words."""
    what = (name + "; " + re.sub(r"(Minor|Incidental):?\s*\{[^}]*\}", "",
                                 lith)).lower()
    if _LOOSE.search(what) or _SMOOTH_LAVA.search(what + descrip.lower()):
        return OTHER
    if _ASH.search(what):
        return BROKEN
    if _LAVA.search(what):
        return COLUMNS
    return BEDS if _SAND.search(what) else OTHER


def _map_tiles(lat, lon):
    """The web map tiles that cover the tile, as (z, x, y)."""
    n = 2 ** _ZOOM

    def at(la, lo):
        down = numpy.arcsinh(numpy.tan(numpy.radians(la))) / numpy.pi
        return int((lo + 180) / 360 * n), int((1 - down) / 2 * n)
    (x0, y0) = at(lat + 1 - 1e-9, lon)
    (x1, y1) = at(lat, lon + 1 - 1e-9)
    return [(_ZOOM, x, y) for y in range(y0, y1 + 1)
            for x in range(x0, x1 + 1)]


def _get(url):
    """The bytes at ``url``; one try."""
    import requests
    answer = requests.get(url, timeout=_TIMEOUT_S,
                          headers={"User-Agent": "Mozilla/5.0"})
    answer.raise_for_status()
    return answer.content


def _burn(data, zxy, tile, grid, units):
    """Draw one map tile's units on ``grid``; ``units`` numbers their words."""
    from elevation_access.gdal_support import memory_vector_driver
    from osgeo import gdal, ogr, osr
    path = "/vsimem/rock_%d_%d_%d.mvt" % zxy
    gdal.FileFromMemBuffer(path, data)
    try:
        source = gdal.OpenEx(path, gdal.OF_VECTOR, open_options=[
            "Z=%d" % zxy[0], "X=%d" % zxy[1], "Y=%d" % zxy[2]])
        layer = source and source.GetLayerByName("units")
        if layer is None:
            return
        wgs = osr.SpatialReference()
        wgs.ImportFromEPSG(4326)
        wgs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        to_wgs = osr.CoordinateTransformation(layer.GetSpatialRef(), wgs)
        shapes = gdal.GetDriverByName(memory_vector_driver().GetName()).Create(
            "", 0, 0, 0, gdal.GDT_Unknown)
        drawn = shapes.CreateLayer("", wgs)
        drawn.CreateField(ogr.FieldDefn("unit", ogr.OFTInteger))
        for feature in layer:
            fields = feature.items()
            words = tuple(str(fields.get(k) or "")
                          for k in ("name", "lith", "descrip"))
            if words[0].lower() in ("", "water") and not words[1]:
                continue
            shape = feature.GetGeometryRef().Clone()
            shape.Transform(to_wgs)
            made = ogr.Feature(drawn.GetLayerDefn())
            made.SetField("unit", units.setdefault(words, len(units) + 1))
            made.SetGeometry(shape)
            drawn.CreateFeature(made)
        band = gdal.GetDriverByName("MEM").Create(
            "", _CELLS, _CELLS, 1, gdal.GDT_UInt16)
        band.SetGeoTransform((tile.lon, 1 / _CELLS, 0,
                              tile.lat + 1, 0, -1 / _CELLS))
        band.SetProjection(wgs.ExportToWkt())
        gdal.RasterizeLayer(band, [1], drawn, options=["ATTRIBUTE=unit"])
        got = band.ReadAsArray()
        grid[got > 0] = got[got > 0]
    finally:
        gdal.Unlink(path)


def _fetch(tile):
    """``(grid, words)`` of the whole tile from the map, kept on disk."""
    wanted = _map_tiles(tile.lat, tile.lon)
    began = time.monotonic()

    def read(zxy):
        if time.monotonic() - began > _MOST_S:
            raise OSError("the map answers too slowly")
        return _get(_URL % zxy)
    with ThreadPoolExecutor(_WORKERS) as pool:
        answers = list(pool.map(read, wanted))
    (grid, units) = (numpy.zeros((_CELLS, _CELLS), numpy.uint16), {})
    for (zxy, data) in zip(wanted, answers, strict=True):
        _burn(data, zxy, tile, grid, units)
    path = names_path(tile)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    partial = "%s.%d.partial.npz" % (path, os.getpid())
    numpy.savez_compressed(partial, grid=grid,
                           words=numpy.array(json.dumps(list(units))))
    os.replace(partial, path)
    return grid, list(units)


def _kept(tile):
    try:
        with numpy.load(names_path(tile)) as kept:
            return kept["grid"], json.loads(str(kept["words"]))
    except (OSError, ValueError, KeyError):
        return None


def rock_kinds(tile, lonlat):
    """(n,) kind of rock at the points ``lonlat``; all ``OTHER`` when the map
    cannot be read.  Never raises."""
    from scipy.ndimage import distance_transform_edt
    try:
        (grid, words) = _kept(tile) or _fetch(tile)
    except Exception as error:
        UI.vprint(1, "-> Cliff faces: the geologic map could not be read "
                     "(%s); X-Plane's rock on all of them." % (error,))
        return numpy.full(len(lonlat), OTHER)
    kinds = numpy.array([OTHER] + [kind_of(*w) for w in words])
    (away, near) = distance_transform_edt(grid == 0, return_indices=True)
    cell = numpy.clip(((numpy.asarray(lonlat) - (tile.lon, tile.lat))
                       * _CELLS).astype(int), 0, _CELLS - 1)
    (row, col) = (_CELLS - 1 - cell[:, 1], cell[:, 0])
    unit = grid[near[0][row, col], near[1][row, col]]
    return numpy.where(away[row, col] <= _SHORE_CELLS, kinds[unit], OTHER)


def _noise(random, shape, texels, metres):
    """Wrapping noise ``metres`` strong, smooth over ``texels`` (up, along)."""
    from scipy.ndimage import gaussian_filter
    field = gaussian_filter(random.standard_normal(shape), texels, mode="wrap")
    return field * (metres / field.std())


def _breaks(random, length, least, mean):
    """Rising positions 0 .. ``length``, their gaps ``least`` and more."""
    steps = [0.0]
    while steps[-1] < length:
        steps.append(steps[-1] + least + random.exponential(mean - least))
    return numpy.array(steps) * (length / steps[-1])


def _fractured(random, shape, metre):
    """Broken rock: angular blocks of two sizes, each with its own set-back
    and tilt, half as high again as they are wide."""
    from scipy.spatial import cKDTree
    (down, along) = numpy.indices(shape) / metre
    bend = _noise(random, shape, (0.7 * metre, 0.7 * metre), 0.12)
    at = numpy.stack(((down + bend) / 1.5 % (WALL_M / 1.5),
                      (along + bend) % WALL_M), -1).reshape(-1, 2)
    box = numpy.array((WALL_M / 1.5, WALL_M))
    out = numpy.zeros(len(at))
    for (width, deep) in ((3.6, 0.55), (1.3, 0.2)):
        seeds = random.uniform(0, 1, (int(box.prod() / width ** 2), 2)) * box
        block = cKDTree(seeds, boxsize=box).query(at, workers=4)[1]
        off = (at - seeds[block] + box / 2) % box - box / 2
        tilt = random.normal(0, 0.8 * deep / width, (len(seeds), 2))
        out += (random.normal(0, deep, len(seeds))[block]
                + (off * tilt[block]).sum(axis=1))
    return out.reshape(shape)


def _columns(random, size, metre):
    """Columns 1 to 4 m wide, each broken across at its own heights, that
    fade here and there into broken rock."""
    shape = (size, size)
    (down, along) = numpy.indices(shape) / metre
    along = (along + _noise(random, shape, (14 * metre, 9 * metre), 1.3)
             + _noise(random, shape, (4 * metre, 5 * metre), 0.3)
             + _noise(random, shape, (0.9 * metre, 0.6 * metre), 0.07)
             ) % WALL_M
    down = (down + _noise(random, shape, (metre, 2 * metre), 0.25)) % WALL_M
    edges = _breaks(random, WALL_M, 0.9, 2.1)
    column = numpy.clip(numpy.searchsorted(edges, along, "right") - 1,
                        0, len(edges) - 2)
    width = numpy.diff(edges)[column]
    across = 2 * (along - edges[column]) / width - 1
    out = (0.3 * width * numpy.minimum(
        1.0, 1.35 * numpy.clip(1 - across ** 2, 0, 1) ** 0.6)
        + random.normal(0, 0.5, len(edges))[column])
    order = numpy.argsort(column, axis=None, kind="stable")
    ends = numpy.searchsorted(column.ravel()[order], range(len(edges)))
    for (a, b) in zip(ends[:-1], ends[1:], strict=True):
        cells = order[a:b]
        joints = _breaks(random, WALL_M, 3.0, 22.0)
        height = down.ravel()[cells]
        piece = numpy.searchsorted(joints, height, "right") - 1
        set_back = random.normal(0, 0.22, len(joints) - 1)
        gap = numpy.minimum(height - joints[piece],
                            joints[piece + 1] - height)
        out.ravel()[cells] += (set_back[piece]
                               - 0.06 * numpy.exp(-(gap / 0.15) ** 2))
    whole = numpy.clip(0.55 + _noise(random, shape, (9 * metre, 6 * metre),
                                     0.35), 0.1, 1.0)
    return (whole * out + (1.15 - whole) * _fractured(random, shape, metre)
            + _noise(random, shape, (6 * metre, 18 * metre), 1.5))


def _beds(random, size, metre):
    """Beds of 0.4 m to several m, weathered back unevenly, with ragged edges
    and here and there an upright crack through many of them."""
    shape = (size, size)
    (down, along) = numpy.indices(shape) / metre
    ragged = (_noise(random, shape, (1.2 * metre, 2.5 * metre), 0.22)
              + _noise(random, shape, (0.35 * metre, 0.6 * metre), 0.08))
    down = (down + ragged
            + _noise(random, shape, (12 * metre, 30 * metre), 1.0)) % WALL_M
    out = numpy.zeros(shape)
    # Thick beds, and the thin ones within them.
    for (least, mean, depth) in ((1.5, 7.0, 0.8), (0.4, 1.5, 0.22)):
        edges = _breaks(random, WALL_M, least, mean)
        bed = numpy.clip(numpy.searchsorted(edges, down, "right") - 1,
                         0, len(edges) - 2)
        up = (down - edges[bed]) / numpy.diff(edges)[bed]
        worn = numpy.clip(1 + _noise(random, shape,
                                     (2 * metre, 9 * metre), 0.6), 0, 2)
        out += depth * worn * (random.normal(0, 0.6, len(edges))[bed]
                               - 0.8 * up ** 6)
    along = (along + _noise(random, shape, (7 * metre, 4 * metre), 1.2)
             + 2 * ragged) % WALL_M
    joints = _breaks(random, WALL_M, 2.0, 9.0)
    after = numpy.clip(numpy.searchsorted(joints, along), 1, len(joints) - 1)
    gap = numpy.minimum(along - joints[after - 1], joints[after] - along)
    open_ = numpy.clip(_noise(random, shape, (7 * metre, 3 * metre), 1.0), 0, 2)
    out -= 0.9 * open_ * numpy.exp(-(gap / 0.35) ** 2)
    return (out + _noise(random, shape, (16 * metre, 10 * metre), 1.3)
            + _noise(random, shape, (2 * metre, 3 * metre), 0.25))


def relief(kind, size=2048):
    """(size, size) metres the wall of ``kind`` stands out, over
    :data:`WALL_M` each way; it wraps, and is the same every time."""
    random = numpy.random.default_rng(kind)
    metre = size / WALL_M
    wall = (_columns if kind == COLUMNS else _beds)(random, size, metre)
    return (wall + _noise(random, wall.shape, (metre, metre), 0.12)
            + _noise(random, wall.shape, (0.3 * metre, 0.3 * metre), 0.05))
