"""The curv_tol weight a densified grid owes to its data's own posting.

Spec ``docs/specs/coastline-band-mesh-detail-spec.md`` (#2326, #2317).

Triangle4XP reads curvature off the working raster by finite differences
at the grid posting (``Utils/src/Triangle4XP.c``, ``hme``).  Where the
raster holds only base data upsampled bilinearly onto a finer grid, the
surface is piecewise bilinear and its second difference at a knot line is
``slope jump / posting``: refining the grid alone multiplies the curvature
the mesher sees.  MEASURED on +22-160 (90 m base, 1/9 arc-second grid
raised by a 1 m coastline band): the 60 m-block curvature maximum over
base-only mountains reads 0.082 at 3.43 m, 0.024 at 10.29 m and 0.0056 at
30.87 m -- the stop edge at curvature_tol 2 falls from 83 m to 24 m with
no new data.  On a triangle-bound tile that budget is taken from the
places the fine data is.

THE RULE: whatever raised the working grid past the base raster's own
posting (an airport inset, the coastline band, a tile-wide level), each
0.001 degree weight cell is multiplied by
``grid posting / max(grid posting, min(base posting, finest data))``
-- the curvature it would have read at the posting its data honestly
carries.  Cells under data at least as fine as the grid keep their weight
(1); a tile whose grid was never raised is untouched, byte for byte.  An
approach ring counts at its own class over its whole reach, whatever
source answered its cells: the detail an approach shows is the ring's.

Until 2026-12-23 a grid raised by airport insets ALONE was exempt, so one
airport made its whole tile read base ground three times as sharp:
+45-109 (KBIL) laid 2.1 M of its 4.1 M triangles more than 20 km from any
airport, at 445 per km2 against 264 to 296 inside the approach rings.
"""

from __future__ import annotations

import pickle

import numpy
import shapely

import O4_Geo_Utils as GEO
import O4_UI_Utils as UI

#: The weight map Triangle4XP reads is 1001 x 1001 cells per tile.
WEIGHT_CELLS = 1001


def box_cell_slices(tile, box):
    """``(rows, columns)`` slices of the weight map under ``box``
    (``(west, south, east, north)``, EPSG:4326), or ``None`` when the box
    misses the tile.  The airport rectangle's cell arithmetic."""
    (west, south, east, north) = box
    colmin = max(round((west - tile.lon) * 1000), 0)
    colmax = min(round((east - tile.lon) * 1000), 1000)
    rowmin = max(round((tile.lat + 1 - north) * 1000), 0)
    rowmax = min(round((tile.lat + 1 - south) * 1000), 1000)
    if colmin > colmax or rowmin > rowmax:
        return None
    return (slice(rowmin, rowmax + 1), slice(colmin, colmax + 1))


def _finer_data_boxes(tile):
    """``[(box, posting_m)]`` of the box-shaped layers the working raster
    carries above the base: the tile-wide overlay or coastline band (each
    member raster) and the airport insets.  Disk-state driven, like the
    bake."""
    import O4_Airport_Elevation_Insets as INSETS
    import O4_Elevation_Level as ELEVATION_LEVEL
    import O4_Layer_Shore_Fill as SHORE_FILL

    boxes = []
    plan = ELEVATION_LEVEL.resolve_tile_overlay_plan(tile)
    if plan and plan.get("path"):
        boxes.extend(SHORE_FILL.raster_members(plan["path"]))
    boxes.extend((box, resolution_m) for (box, resolution_m, _path)
                 in INSETS.baked_inset_boxes(tile))
    return boxes


def _ring_regions(tile):
    """``[(region, posting_m)]`` of the approach rings: each ring's reach
    around the airports with an inset, at the ring's own class."""
    import O4_Elevation_Level as ELEVATION_LEVEL
    import O4_File_Names as FNAMES
    from shapely import wkt

    with open(FNAMES.apt_file(tile), "rb") as handle:
        dico_airports = pickle.load(handle)
    plan = ELEVATION_LEVEL.resolve_approach_ring_plan(tile, dico_airports)
    if plan is None:
        return []
    return [(wkt.loads(plan["regions"]["R%d" % index]), rung.resolution_m)
            for (index, rung)
            in enumerate(ELEVATION_LEVEL.approach_rung_ladder(), start=1)]


def _posting_cells(tile, base_m, boxes, regions=()):
    """The finest data's posting (m) in every weight cell."""
    posting = numpy.full((WEIGHT_CELLS, WEIGHT_CELLS), base_m,
                         dtype=numpy.float32)
    for (box, posting_m) in boxes:
        cells = box_cell_slices(tile, box)
        if posting_m and cells is not None:
            numpy.minimum(posting[cells], numpy.float32(posting_m),
                          out=posting[cells])
    for (region, posting_m) in regions:
        if posting_m >= base_m or region.is_empty:
            continue
        (lon, lat) = numpy.meshgrid(
            tile.lon + numpy.arange(WEIGHT_CELLS) / 1000,
            tile.lat + 1 - numpy.arange(WEIGHT_CELLS) / 1000)
        inside = shapely.contains_xy(region, lon, lat)
        posting[inside] = numpy.minimum(posting[inside],
                                        numpy.float32(posting_m))
    return posting


def _grid_m(tile):
    return (tile.dem.y1 - tile.dem.y0) / (tile.dem.nydem - 1) * GEO.lat_to_m


def finest_posting_m(tile):
    """The posting (m) the ground's data carries in every weight cell, never
    finer than the working grid's.  The 10 m data round the steep blocks
    counts here and not in :func:`apply_data_posting_weights`: those weights
    say how many points the tile has, this where they may go."""
    import O4_Sharp_Ground as SHARP

    factor = int(getattr(tile, "working_grid_factor", 1) or 1)
    grid_m = _grid_m(tile)
    if factor <= 1:
        return numpy.full((WEIGHT_CELLS, WEIGHT_CELLS), grid_m,
                          dtype=numpy.float32)
    looked = SHARP.looked_layer(tile)
    steep = [] if looked is None else [(looked[1], SHARP.LOOK.resolution_m)]
    return numpy.maximum(_posting_cells(
        tile, grid_m * factor, _finer_data_boxes(tile),
        _ring_regions(tile) + steep), numpy.float32(grid_m))


def _posting_multiplier(tile, grid_m, base_m, boxes, regions=()):
    """The ``WEIGHT_CELLS``-square multiplier of the module rule."""
    return numpy.float32(grid_m) / numpy.maximum(
        _posting_cells(tile, base_m, boxes, regions), numpy.float32(grid_m))


def apply_data_posting_weights(tile, weight_array):
    """Multiply ``weight_array`` by :func:`_posting_multiplier` for the
    tile's working grid (``tile.working_grid_factor``, set by the
    densification).  Returns the number of cells lowered; never raises."""
    factor = int(getattr(tile, "working_grid_factor", 1) or 1)
    if factor <= 1:
        return 0
    try:
        grid_m = _grid_m(tile)
        multiplier = _posting_multiplier(
            tile, grid_m, grid_m * factor, _finer_data_boxes(tile),
            _ring_regions(tile))
    except Exception as error:
        UI.vprint(1, "   WARNING: data posting weights skipped:", str(error))
        return 0
    lowered = int((multiplier < 1).sum())
    weight_array *= multiplier
    UI.vprint(
        1, "-> Modifying curv_tol weight map by data posting: the %.1f m grid"
        " reads ground whose data is coarser at that data's own posting"
        " (%d cells, down to x%.2f)." % (
            grid_m, lowered, float(multiplier.min())))
    return lowered
