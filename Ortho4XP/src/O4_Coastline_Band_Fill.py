"""A coastline band cell its first source covers only in part (#2351).

The walk of the ladder stops at the first source that holds data over at
least the minimum share of the cell's shore strip, so a source reaching a
tenth of the strip left nine tenths on the base elevation.  Here the later
sources of the SAME order are asked for what is still missing, and for
nothing else (the needed area of the request is the hole), until the land
of the strip has data or the ladder ends.  What is baked of such a source
is its raster cut to the hole and FITTED to the first one round it
(:func:`_cut_to_hole`), UNDER the first one in the band's mosaic: it shows
only where that one holds nothing.  Unfitted, two surveys metres apart
leave a step at the hole's edge.

A HOLE is ground the first source did not survey, a block of samples with
no data in it.  The speckle of a lidar (no return under trees, water,
steep faces) is none: :mod:`O4_Layer_Shore_Fill` smooths it, and another
source's heights in it would be the spikes #2326 ended.

The strip's margin of sea is not judged -- a lidar ends at the water -- and
a stand-in (a global or surface model, ``stands_in``) fills nothing: the
base elevation stands there, feathered, where a fill is a hard edge.

What a hole was answered is kept apart from the cell's own negatives: no
data in the hole says nothing about the rest of the strip.  Same files,
same hole, same question (:func:`question`), so a second build asks nobody.
"""

from __future__ import annotations

import hashlib
import os

import numpy

__all__ = ["complete_cell", "hole_in", "question"]

#: Samples per axis of the holes' reading, and of one block of a hole
#: (0.1 degree / 128, some 85 m: the gap a lidar leaves along a sharp ridge
#: is 110-150 m wide, and a mean of its two sides cuts the ridge off).
_SAMPLES = 512
_BLOCK = 4
#: The share of a cell's strip its holes must pass to be filled: one ridge
#: across the cell is some 1 %.
_MIN_SHARE = 0.005
#: How far the difference to the source above is carried into a hole.
_FIT_REACH_M = 700.0
#: The metadata item naming the hole and the raster a cut was made for.
_CUT_ITEM = "O4_FILLS_HOLE"
#: Sweeps relaxing the carried difference, and the value of no data in it.
_FIT_SWEEPS = 200
_NO_VALUE = -99999.0


def hole_in(paths, box, needed, land):
    """What the rasters ``paths`` (of one cell, ``box``) together lack of
    the shore strip ``needed``: an EPSG:4326 geometry, or ``None`` when
    they lack no more than :data:`_MIN_SHARE` of its ``land`` (of the strip
    itself when no land is known).  The hole reaches one block into its
    half-covered border, which no smoothing fills either."""
    import shapely
    from scipy import ndimage

    from elevation_access import warp

    judged = needed if land is None else needed.intersection(land)
    (longitudes, latitudes, valid) = warp.valid_samples(
        paths[0], _SAMPLES, _SAMPLES)
    for path in paths[1:]:
        valid = valid | warp.valid_samples(path, _SAMPLES, _SAMPLES)[2]
    grid = numpy.meshgrid(longitudes, latitudes)
    shapely.prepare(judged)
    inside = shapely.contains_xy(judged, *grid)
    count = _SAMPLES // _BLOCK

    def by_block(samples):
        return samples.reshape(count, _BLOCK, count, _BLOCK).any(axis=(1, 3))

    # a block without data wherever it lies, not on the blocks' own lattice
    empty = ndimage.binary_opening(
        ~valid, numpy.ones((_BLOCK, _BLOCK), dtype=bool))
    lacking = inside & empty
    if lacking.sum() <= _MIN_SHARE * inside.sum():
        return None
    shapely.prepare(needed)
    blocks = by_block(shapely.contains_xy(needed, *grid) & ~valid) & \
        ndimage.binary_dilation(
            by_block(empty), numpy.ones((3, 3), dtype=bool))
    (west, south, east, north) = box
    (width, height) = ((east - west) / len(blocks),
                       (north - south) / len(blocks))
    (rows, columns) = numpy.nonzero(blocks)
    return shapely.unary_union(shapely.box(
        west + columns * width, north - (rows + 1) * height,
        west + (columns + 1) * width, north - rows * height,
    )).intersection(needed)


def question(hole):
    """The identity of one hole, as the band's stamp records it."""
    return hashlib.sha256(
        ("%.6f,%.6f,%.6f,%.6f,%.9f" % (*hole.bounds, hole.area)).encode()
    ).hexdigest()[:16]


def _carried_difference(source, above):
    """What to add to ``source`` (a dataset) to meet the rasters ``above``
    it: their difference where both hold data, carried into the holes and
    fading to nothing at :data:`_FIT_REACH_M`."""
    from scipy import ndimage

    import O4_Geo_Utils as GEO
    import O4_Layer_Shore_Fill as SHORE_FILL
    from elevation_access.gdal_support import gdal

    (x0, dx, _rx, y0, _ry, dy) = source.GetGeoTransform()
    (columns, rows) = (source.RasterXSize, source.RasterYSize)
    band = source.GetRasterBand(1)
    own = band.ReadAsArray().astype(numpy.float32)
    held = numpy.isfinite(own) & (own != band.GetNoDataValue())
    # the uppermost source last: it covers the others
    upper = gdal.Warp(
        "", above[::-1], format="MEM", dstSRS=source.GetProjection(),
        outputBounds=(x0, y0 + rows * dy, x0 + columns * dx, y0),
        width=columns, height=rows, resampleAlg="average",
        dstNodata=_NO_VALUE, outputType=gdal.GDT_Float32).ReadAsArray()
    known = held & numpy.isfinite(upper) & (upper != _NO_VALUE)
    if not known.any():
        return numpy.zeros_like(own)
    step_m = abs(dy) * GEO.lat_to_m
    (carried, filled) = SHORE_FILL._normalized_fill(
        numpy.where(known, upper - own, 0.0), known,
        max(int(_FIT_REACH_M / step_m), 1))
    SHORE_FILL.relax_filled(carried, filled, known | filled, _FIT_SWEEPS)
    away = ndimage.distance_transform_edt(~known) * step_m
    return carried * numpy.clip(1.0 - away / _FIT_REACH_M, 0.0, 1.0)


def _cut_to_hole(path, hole, above):
    """``path``'s raster with data in the hole alone, fitted to the rasters
    ``above`` it (:func:`_carried_difference`): the file the band's mosaic
    reads, beside it, written when it is not there for this very hole and
    these rasters.  ``None`` where nothing may be written."""
    import O4_Elevation_Level as ELEVATION_LEVEL
    from elevation_access import fetch_scratch
    from elevation_access.downloads import _write_refused_by_armed_guard
    from elevation_access.gdal_support import gdal

    cut = os.path.splitext(path)[0] + "_fill.tif"
    state = "%s:%s" % (question(hole), ":".join(
        "%d" % os.stat(name).st_mtime_ns for name in (path, *above)))
    if os.path.isfile(cut) and gdal.Open(
            cut).GetMetadataItem(_CUT_ITEM) == state:
        return cut
    if _write_refused_by_armed_guard(cut):
        return None
    scratch = fetch_scratch.scratch_destination(cut)
    try:
        source = gdal.Open(path)
        target = gdal.GetDriverByName("GTiff").Create(
            scratch, source.RasterXSize, source.RasterYSize, 1,
            gdal.GDT_Float32,
            options=["COMPRESS=DEFLATE", "PREDICTOR=3", "TILED=YES"])
        target.SetGeoTransform(source.GetGeoTransform())
        target.SetProjection(source.GetProjection())
        target.SetMetadataItem(_CUT_ITEM, state)
        (x0, dx, _rx, y0, _ry, dy) = source.GetGeoTransform()
        (band, out) = (source.GetRasterBand(1), target.GetRasterBand(1))
        nodata = band.GetNoDataValue()
        out.SetNoDataValue(nodata)
        longitudes = x0 + (numpy.arange(source.RasterXSize) + 0.5) * dx
        latitudes = y0 + (numpy.arange(source.RasterYSize) + 0.5) * dy
        difference = _carried_difference(source, above)
        for top in range(0, source.RasterYSize, 512):
            values = band.ReadAsArray(
                0, top, source.RasterXSize,
                min(512, source.RasterYSize - top))
            keep = ELEVATION_LEVEL._region_strip_mask(
                hole.wkt, longitudes, latitudes, top, top + len(values),
                dx, -dy)
            keep &= numpy.isfinite(values) & (values != nodata)
            out.WriteArray(numpy.where(
                keep, values + difference[top:top + len(values)], nodata),
                0, top)
        source = target = band = out = None
        fetch_scratch.land(scratch, cut)
    finally:
        fetch_scratch.discard(scratch)
    return cut


def complete_cell(cell, box, land, ask, passed_over, asked):
    """Fill what the answered ``cell`` lacks of its shore strip.

    ``ask(source, hole)`` puts one source's raster on disk: True, False (a
    clean no) or ``None`` (a failure, asked again by the next build).
    ``passed_over(source)``: it fills nothing (a stand-in, or a recorded
    negative of this cell).
    ``asked`` ``{stem: question}`` holds the clean noes and is extended.
    Sets ``cell["fills"]`` (the sources, first one uppermost, each with
    its ``cut``) and
    ``cell["parts"]`` (``{stem: the strip's part it answers}``, the first
    source included); neither for a cell that lacks nothing."""
    needed = cell.get("needed_area")
    if needed is None or needed.is_empty:
        return
    paths = [cell["path"]]
    hole = hole_in(paths, box, needed, land)
    if hole is None:
        return
    sources = cell["sources"]
    stems = [source["stem"] for source in sources]
    cell["fills"] = []
    # the border the hole takes in is the first source's all the same
    border = (box[2] - box[0]) * _BLOCK / _SAMPLES
    cell["parts"] = {cell["stem"]: needed.difference(hole.buffer(-border))}
    for source in sources[stems.index(cell["stem"]) + 1:]:
        (stem, the_hole) = (source["stem"], question(hole))
        if source["path"] in paths or passed_over(source) or \
                asked.get(stem) == the_hole:
            continue
        answer = ask(source, hole)
        if answer is False:
            asked[stem] = the_hole
        if not answer or not os.path.isfile(source["path"]):
            continue
        cut = _cut_to_hole(source["path"], hole, paths)
        if cut is None:
            continue
        paths.append(cut)
        cell["fills"].append(dict(source, cut=cut))
        left = hole_in(paths, box, needed, land)
        cell["parts"][stem] = hole if left is None else hole.difference(
            left.buffer(-border))
        hole = left
        if hole is None:
            return
