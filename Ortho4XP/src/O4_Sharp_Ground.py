"""Which spots of a tile are sharp enough to be worth 1 m elevation data.

Spec ``docs/specs/selected-ground-spec.md`` (owner 2026-12-24: "identify
which areas are most likely to benefit from lidar from the rough data and
only download what we need and enhance those areas").

The base elevation (90 m) says which 0.1 degree cells hold steep ground at
all; those are read at 10 m, and the blocks of about 250 m whose 10 m ground
is steep become the areas to fetch at 1 m, at most :data:`MOST_BLOCKS` a
tile: first near an airport, where it is seen from low down, and there first
where the steep ground starts at gentle ground (a mesa's rim, a gully) or
stands alone (a rock on a hill), then plain steep mountainsides; and
:data:`MOST_TALLEST` more, the most cliff of what is left (a waterfall's wall).
The 10 m data goes into the working raster around EVERY such block, 1 m or
not: the base heights beside a cliff are out by as much as it is high.
Knife-edge
ridges do not count: finer data makes them look worse, not better (owner 2026-12-24, Na Pali).

This module only PICKS.  The cells are the coastline band's and the approach
rings' own (:mod:`O4_Elevation_Level`): same files, same fetch, same record
of what a source does not hold.  ``O4_Selected_Ground`` fits the areas.
"""

from __future__ import annotations

import datetime
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy
import O4_DEM_Utils as DEM
import O4_Elevation_Level as LEVEL
import O4_File_Names as FNAMES
import O4_Geo_Utils as GEO
import O4_UI_Utils as UI
from elevation_access.downloads import _write_refused_by_armed_guard

__all__ = ["bake", "bake_under_band", "cliff_reader", "ensure",
           "index_path", "look_cells", "looked_layer", "ridges", "score_blocks", "sharp_layer",
           "unanswered"]

#: A cell of the base elevation is read at 10 m when this much of it (m2)
#: is steeper than this (degrees).  Low on purpose: 90 m data flattens a
#: cliff (the rims at Billings read 10 ha over 20 degrees, none over 25).
ROUGH_DEG = 20.0
ROUGH_M2 = 50_000.0
#: Steep ground in the 10 m data, and how much of it (m2) a block needs.
STEEP_DEG = 50.0
STEEP_M2 = 1000.0
#: Steep ground this near (m) gentle ground (degrees) is an edge that shows,
#: and comes first: 1,066 steep blocks of the Medford tile, mountainsides
#: nearly all, left out Upper Table Rock (2026-12-25).
GENTLE_DEG = 15.0
EDGE_M = 30.0
#: Steep ground stands alone when this share of all of it within ``[1]``
#: blocks lies within ``[0]``: Pilot Rock, no gentle ground at its foot, came
#: after 255 pieces of long mountainsides (2026-12-25).
ALONE_WITHIN = (1, 4)
ALONE_SHARE = 0.9
#: Blocks of one 0.1 degree cell a side; the most a tile takes (at 250
#: Pilot Rock's rule took half of Big Sur's sea cliffs off the Monterey tile).
BLOCKS = 40
MOST_BLOCKS = 400
#: And so many more, the most steep ground first wherever they are: the wall of
#: Multnomah Falls, 16th of 3,511 by its cliff, came 1,188th (2026-12-29).
MOST_TALLEST = 100
#: The fetched area reaches this far past its blocks.
MARGIN_M = 100.0
#: The classes asked for: 10 m to look, 1 m to build, never coarser than
#: this for it.
LOOK = LEVEL.ApproachRung(float("inf"), round(LEVEL.grid_posting_metres(3), 2),
                          "look")
FINE = LEVEL.ApproachRung(float("inf"), 1.0, "sharp")
COARSEST_FINE_M = 2.0
#: The 10 m data reaches this far past every steep block and hands back to the
#: base heights over it (ring 1's own).
LOOK_FEATHER_M = LEVEL.approach_ring_feathers_m()["ring1_m"]
#: A knife-edge ridge: the ground falls away on both sides, at each of these
#: distances, by an angle (degrees) in this ramp.
RIDGE_REACH_M = (30.0, 60.0)
RIDGE_FALL = (20.0, 32.0)
#: The access strategies that read only the needed part of a cell.
READS_A_PART = frozenset((
    "arcgis_export_image", "direct_cog", "geojson_tile_index", "stac",
    "static_stac", "tnm_cog", "wcs_kvp"))
_WORKERS = 4


def index_path(tile):
    return os.path.join(FNAMES.coastline_band_directory(tile.lat, tile.lon),
                        "sharp_ground.json")


def _near_airports(tile, dico_airports):
    """The 0.1 degree cells the approach rings read at their finest class:
    within 10 km of an airport."""
    plan = LEVEL.resolve_approach_ring_plan(tile, dico_airports)
    finest = LEVEL.approach_rung_ladder()[0].label
    return sorted({(cell["column"], cell["row"]) for cell in plan["cells"]
                   if cell["reach_ring"] == finest}) if plan else []


def _rule(tile, near):
    """What the pick depends on: another rule picks again."""
    return repr((ROUGH_DEG, ROUGH_M2, STEEP_DEG, STEEP_M2, GENTLE_DEG, EDGE_M,
                 ALONE_WITHIN, ALONE_SHARE,
                 BLOCKS, MOST_BLOCKS, MOST_TALLEST, MARGIN_M, COARSEST_FINE_M,
                 LOOK_FEATHER_M, near,
                 getattr(tile, "airport_elevation_providers", "auto")))


def _enabled(tile):
    """The setting is on, no elevation of the user's own and no finer level
    for the whole tile."""
    return (getattr(tile, "steep_elevation", True)
            and not getattr(tile, "custom_dem", "")
            and LEVEL.parse_elevation_level(
                getattr(tile, "elevation_level", "auto")) is None
            and LEVEL.has_gdal)


def _steep_area(z, step, degrees):
    """The ground (m2) of every cell of ``z`` steeper than ``degrees``."""
    (south, east) = numpy.gradient(z, *step)
    rise = numpy.hypot(south, east)
    return numpy.where(rise >= numpy.tan(numpy.radians(degrees)),
                       step[0] * step[1] * numpy.sqrt(1.0 + rise ** 2), 0.0)


def _falls_both_sides(z, reach):
    """Degrees the ground falls away by, ``reach`` cells off on the side it
    falls least, in the direction where that is most (negative: it rises)."""
    worst = numpy.full(z.shape, -numpy.inf)
    padded = numpy.pad(z, reach, mode="edge")
    (rows, cols) = z.shape

    def at(down, right):
        return padded[reach + down:reach + down + rows,
                      reach + right:reach + right + cols]

    for angle in numpy.arange(6) * numpy.pi / 6:
        down = int(round(reach * numpy.sin(angle)))
        right = int(round(reach * numpy.cos(angle)))
        numpy.maximum(worst, z - numpy.maximum(at(down, right),
                                               at(-down, -right)), out=worst)
    return worst


def ridges(z, lattice):
    """How much of a knife edge (0 to 1) every point of ``z`` stands on, its
    posting ``lattice`` metres."""
    from scipy.ndimage import gaussian_filter

    smooth = gaussian_filter(z, 8.0 / lattice)
    ridge = numpy.zeros(z.shape)
    for reach_m in RIDGE_REACH_M:
        reach = max(1, int(round(reach_m / lattice)))
        fall = numpy.degrees(numpy.arctan(
            _falls_both_sides(smooth, reach) / (reach * lattice)))
        numpy.maximum(ridge, numpy.interp(fall, RIDGE_FALL, (0.0, 1.0)),
                      out=ridge)
    return ridge


def _per_block(values, blocks):
    (rows, cols) = (values.shape[0] // blocks, values.shape[1] // blocks)
    return values.reshape(blocks, rows, blocks, cols).sum(axis=(1, 3))


def score_blocks(z, step, blocks=BLOCKS):
    """``(edges, steep)``: steep ground (m2) of each of ``blocks`` by
    ``blocks`` parts of ``z`` (posting ``step``: north-south, east-west
    metres), less its knife edges: within :data:`EDGE_M` of gentle ground,
    and all of it."""
    from scipy.ndimage import distance_transform_edt, gaussian_filter

    steep = _steep_area(z, step, STEEP_DEG) * (ridges(z, step[0]) <= 0)
    # a patch of gentle ground, not a single flat posting
    gentle = gaussian_filter(
        (_steep_area(z, step, GENTLE_DEG) == 0).astype(float),
        0.5 * EDGE_M / step[0]) > 0.5
    near = (distance_transform_edt(~gentle, sampling=step) <= EDGE_M
            if gentle.any() else gentle)
    return _per_block(steep * near, blocks), _per_block(steep, blocks)


def _in_order(looks, near):
    """Every block with enough steep ground, the most worth 1 m data first,
    as ``(column, row, block row, block column)``.  ``looks``: each looked-at
    cell's :func:`score_blocks`; ``near``: the cells by an airport."""
    from scipy.ndimage import uniform_filter

    (edges, steep) = numpy.zeros((2, 10 * BLOCKS, 10 * BLOCKS))
    first = numpy.zeros(steep.shape, bool)
    for (column, row), look in looks.items():
        place = numpy.s_[(9 - row) * BLOCKS:(10 - row) * BLOCKS,
                         column * BLOCKS:(column + 1) * BLOCKS]
        (edges[place], steep[place]) = look
        first[place] = (column, row) in near
    (around, wide) = (
        uniform_filter(steep, 2 * reach + 1, mode="constant")
        * (2 * reach + 1) ** 2 for reach in ALONE_WITHIN)
    shows = numpy.where(around >= ALONE_SHARE * wide, steep, edges)
    at = numpy.nonzero(steep >= STEEP_M2)
    order = numpy.lexsort((-steep[at], -shows[at], ~first[at]))
    rest = order[MOST_BLOCKS:]
    tallest = rest[numpy.argsort(-steep[at][rest], kind="stable")][:MOST_TALLEST]
    order = numpy.concatenate((
        order[:MOST_BLOCKS], tallest, rest[~numpy.isin(rest, tallest)]))
    return [(int(x // BLOCKS), int(9 - y // BLOCKS), int(y % BLOCKS),
             int(x % BLOCKS))
            for (y, x) in numpy.transpose(at)[order]]


def _rough_cells(dem, scale):
    """``[(column, row)]`` of the 0.1 degree cells whose base heights ``dem``
    are rough, the steepest first."""
    (across, down) = (round((n - 1) / (high - low)) for (n, low, high) in (
        (dem.nxdem, dem.x0, dem.x1), (dem.nydem, dem.y0, dem.y1)))
    # the raster reaches past the tile
    base = dem.alt_dem[round((dem.y1 - 1.0) * down):, round(-dem.x0 * across):]
    side = min(across, down) // 10 * 10
    step = (scale[1] / side, scale[0] / side)
    area = _per_block(_steep_area(base[:side, :side], step, ROUGH_DEG), 10)
    order = numpy.argsort(-area, axis=None)
    order = order[area.ravel()[order] >= ROUGH_M2]
    return [(int(k % 10), int(9 - k // 10)) for k in order]


def _walk(tile, column, row, rung, level_m, cell_path, outcomes, failed,
          area=None, asked=None):
    """The rasters of one cell, the uppermost last: of the first source of
    the ladder that holds it (:func:`O4_Elevation_Level._band_cell_answered`)
    and, of an ``area``, of the later ones for what that one lacks of it
    (Pilot Rock: a survey holding other cliffs of its cell, not the rock);
    ``asked`` holds what those said no to.  A source that failed without an
    answer is named in ``failed``."""
    import O4_Airport_Elevation_Insets as INSETS
    import shapely

    def discard(path, stem):
        if os.path.isfile(path):
            os.remove(path)
        outcomes[stem] = INSETS.NO_COVERAGE

    cell = {"column": column, "row": row, "needed_area": area}
    sources = [
        source for source in LEVEL._band_cell_sources(
            tile.lat, tile.lon, column, row, rung, level_m,
            getattr(tile, "airport_elevation_providers", "auto"),
            cell_path=cell_path, needed_area=area)
        if not LEVEL._stands_in(source["code"]) and (area is None or (
            source["resolution_m"] <= COARSEST_FINE_M
            and source["source_rung"].definition.get("access_strategy")
            in READS_A_PART))]
    for source in sources:
        if UI.red_flag:
            return []
        if LEVEL._band_cell_answered(source, cell, tile.lat, tile.lon,
                                     outcomes, discard, label="Sharp ground"):
            if area is not None:
                cell.update(source, sources=sources)
                LEVEL._fill_band_cells(tile, [cell], outcomes, asked,
                                       shapely.Polygon(), "Sharp ground")
                failed.extend(cell.get("unheard", ()))
            return [fill["cut"] for fill in reversed(cell.get("fills", ()))
                    ] + [source["path"]]
        if source["stem"] not in outcomes:
            failed.append(source["stem"])
    return []


def _look(tile, column, row, scale, outcomes, failed):
    """``(scores, paths)``: the blocks' scores of one rough cell and the 10 m
    rasters they were read from."""
    import O4_Rock_Mesh as ROCK_MESH

    paths = _walk(tile, column, row, LOOK, None, FNAMES.approach_ring_cell_dem,
                  outcomes, failed)
    if not paths:
        return None
    shape = tuple(BLOCKS * max(1, round(
        length / 10.0 / BLOCKS / LOOK.resolution_m)) for length in scale[::-1])
    (west, _south, _east, north) = LEVEL.approach_ring_cell_box(
        tile.lat, tile.lon, column, row)
    degrees = (0.1 / shape[1], 0.1 / shape[0])
    z = ROCK_MESH._lidar_heights(
        paths, west + 0.5 * degrees[0], north - 0.5 * degrees[1], degrees,
        shape)
    if not numpy.isfinite(z).any():
        return None
    z = numpy.where(numpy.isfinite(z), z, numpy.nanmin(z))
    return (score_blocks(z, (scale[1] / 10.0 / shape[0],
                             scale[0] / 10.0 / shape[1])), paths)


def _areas(tile, blocks, scale, margin_m=MARGIN_M):
    """The blocks (``(column, row, block row, block column)``) with
    ``margin_m`` around them as one EPSG:4326 geometry, off the airports' own lidar."""
    import O4_Airport_Elevation_Insets as INSETS
    import shapely

    side = 0.1 / BLOCKS
    boxes = []
    for (column, row, down, right) in blocks:
        west = tile.lon + column * 0.1 + right * side
        north = tile.lat + (row + 1) * 0.1 - down * side
        (east_m, north_m) = (margin_m / scale[0], margin_m / scale[1])
        boxes.append(shapely.box(west - east_m, north - side - north_m,
                                 west + side + east_m, north + north_m))
    held = [shapely.box(*box) for (box, resolution_m, _path)
            in INSETS.baked_inset_boxes(tile)
            if resolution_m <= COARSEST_FINE_M]
    inside = shapely.box(tile.lon + 1e-3, tile.lat + 1e-3,
                         tile.lon + 1 - 1e-3, tile.lat + 1 - 1e-3)
    return shapely.union_all(boxes).intersection(inside).difference(
        shapely.union_all(held))


def _read_index(tile):
    try:
        with open(index_path(tile), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def look_cells(tile):
    """The file names of the 10 m rasters :func:`looked_layer` lays, in the
    tile's approach ring folder: a package of one airport carries them too."""
    return set(_read_index(tile).get("look_cells", ()))


def cliff_reader(tile):
    """``(key, area, faces)`` for the photos of the sharp ground, or None:
    its area, and ``faces(box, posting)``, the m2 of face over
    :data:`STEEP_DEG` in a box or within :data:`MARGIN_M` of it, read every
    ``posting`` metres.  An equal ``key`` is the same ground."""
    import O4_Rock_Mesh as ROCK_MESH

    layer = sharp_layer(tile)
    if layer is None:
        return None
    (raster, area) = layer
    scale = (GEO.lon_to_m(tile.lat + 0.5), GEO.lat_to_m)

    def faces(box, posting):
        (west, south, east, north) = box
        (east_m, north_m) = (MARGIN_M / scale[0], MARGIN_M / scale[1])
        step = (posting / scale[0], posting / scale[1])
        z = ROCK_MESH._lidar_heights(
            [raster], west - east_m, north + north_m, step,
            (round((north - south + 2 * north_m) / step[1]),
             round((east - west + 2 * east_m) / step[0])))
        # beside a hole the slope is NaN: no cliff
        return _steep_area(z, (posting, posting), STEEP_DEG).sum()

    return (raster, area.wkt, *_read_index(tile)["cells"]), area, faces


def unanswered(tile):
    """A source of the tile's sharp ground did not answer the last build:
    the vector step runs again and :func:`ensure` asks again."""
    index = _read_index(tile)
    return bool(index) and index.get("rule") is None and _enabled(tile)


def ensure(tile, dico_airports):
    """Pick the tile's sharp ground and fetch what is not held of it, once
    per rule; returns the number of 1 m rasters held.  After a source's failure
    the next build asks again."""
    import shapely

    if UI.red_flag or not _enabled(tile):
        return 0
    index = _read_index(tile)
    folder = FNAMES.coastline_band_directory(tile.lat, tile.lon)
    near = _near_airports(tile, dico_airports)
    if index.get("rule") == _rule(tile, near) and all(
            os.path.isfile(os.path.join(held, name))
            for (held, names) in (
                (folder, index["cells"]),
                (FNAMES.approach_ring_directory(tile.lat, tile.lon),
                 index.get("look_cells", ())))
            for name in names):
        return len(index["cells"])
    if _write_refused_by_armed_guard(index_path(tile)):
        UI.vprint(1, "   Sharp ground: not picked yet, and this harness build"
                     " may not fetch it (--refresh-data dem,rings).")
        return 0
    scale = (GEO.lon_to_m(tile.lat + 0.5), GEO.lat_to_m)
    base = DEM.DEM(tile.lat, tile.lon, "", "to zero", info_only=False,
                   elevation_level=getattr(tile, "elevation_level", "auto"))
    rough = _rough_cells(base, scale)
    os.makedirs(folder, exist_ok=True)
    stamp_path = FNAMES.coastline_band_index(tile.lat, tile.lon)
    stamp = LEVEL._read_coastline_band_stamp(stamp_path)
    (outcomes, asked) = (dict(stamp.get(key, {}))
                         for key in ("cells", "fills_asked"))
    failed = []
    with ThreadPoolExecutor(_WORKERS) as pool:
        looks = {cell: look for (cell, look) in zip(rough, pool.map(
            lambda cell: _look(tile, *cell, scale, outcomes, failed), rough),
            strict=True) if look is not None}
        found = _in_order({cell: look[0] for (cell, look) in looks.items()},
                          near)
        picked = found[:MOST_BLOCKS + MOST_TALLEST]
        area = _areas(tile, picked, scale)
        wanted = [(column, row, part) for column in range(10)
                  for row in range(10)
                  if not (part := area.intersection(shapely.box(
                      *LEVEL.approach_ring_cell_box(
                          tile.lat, tile.lon, column, row)))).is_empty]
        paths = list(pool.map(
            lambda cell: _walk(tile, cell[0], cell[1], FINE, 1.0, None,
                               outcomes, failed, area=cell[2], asked=asked),
            wanted))
    held = [cell for cell in paths if cell]
    UI.vprint(
        1, "   Sharp ground: %d rough cell(s) looked at, %d of"
        " %d sharp block(s) taken, 1 m data in %d of %d cell(s)." % (
            len(rough), len(picked), len(found), len(held),
            len(wanted)))
    if UI.red_flag:
        return sum(map(len, held))
    LEVEL._write_coastline_band_stamp(stamp_path,
                                      dict(stamp, cells=outcomes,
                                           fills_asked=asked))
    if failed:
        UI.vprint(1, "   WARNING: %d elevation source(s) of the sharp ground"
                     " did not answer; the next build asks again."
                  % len(failed))
    with open(index_path(tile), "w", encoding="utf-8", newline="\n") as out:
        json.dump({
            "rule": None if failed else _rule(tile, near), "area": area.wkt,
            "cells": [os.path.basename(path) for cell in held
                      for path in cell],
            "looked": _areas(tile, found, scale, LOOK_FEATHER_M).wkt,
            "look_cells": [os.path.basename(path)
                           for look in looks.values() for path in look[1]],
            "blocks": len(picked), "blocks_left_out": len(found) - len(picked),
            "checked": datetime.date.today().isoformat()}, out, indent=2)
    return sum(map(len, held))


def _layer(tile, rung, folder, cells, area):
    """``(raster, area)`` of one class of the index: a mosaic of its cells on
    disk and the EPSG:4326 geometry they hold, off the airports standing on
    the base raster their custom patch was made for; ``None`` when there is
    none."""
    import O4_Custom_Patch_Ground as CUSTOM_GROUND
    import shapely

    if not _enabled(tile):
        return None
    index = _read_index(tile)
    paths = [path for name in index.get(cells, ())
             if os.path.isfile(path := os.path.join(
                 folder(tile.lat, tile.lon), name))]
    if not paths:
        return None
    raster = LEVEL._approach_ring_layer_vrt(
        tile, {"ring": rung.label, "class_m": rung.resolution_m}, paths)
    return raster and (raster, shapely.from_wkt(index[area]).difference(
        shapely.union_all(list(CUSTOM_GROUND.left_out(tile).values()))))


def sharp_layer(tile):
    """The tile's sharp ground, 1 m (:func:`_layer`)."""
    return _layer(tile, FINE, FNAMES.coastline_band_directory,
                  "cells", "area")


def _looked(tile):
    """``(layer, finer)``: the 10 m data around every steep block, taken or
    not (:func:`_layer`), and the area of a finer coastline band, or None."""
    layer = _layer(tile, LOOK, FNAMES.approach_ring_directory,
                   "look_cells", "looked")
    return layer, layer and LEVEL.is_coastline_mode(
        getattr(tile, "elevation_level", "auto")
    ) and LEVEL._coastline_band_finer_footprint(tile, LOOK.resolution_m)


def looked_layer(tile):
    """The 10 m data around the steep blocks, off a finer coastline band; the
    airports' own elevation is laid later."""
    (layer, finer) = _looked(tile)
    return (layer[0], layer[1].difference(finer)) if finer else layer


def bake_under_band(tile):
    """Lay the 10 m data where a finer coastline band comes to lie over it:
    the band's holes take its shape, not the base raster's."""
    (layer, finer) = _looked(tile)
    if not finer or tile.dem is None or tile.dem.alt_dem is None:
        return False
    area = layer[1].intersection(finer)
    return not area.is_empty and LEVEL.bake_overlay_layer_into_alt_dem(
        tile, layer[0], region=area,
        label="steep ground under the coastline band",
        feather_m=LOOK_FEATHER_M)["blended"]


def bake(tile):
    """Lay the 10 m data of the steep blocks into the working raster, over the rings,
    and the 1 m sharp ground over that."""
    if tile.dem is None or tile.dem.alt_dem is None:
        return False
    feather_m = float(getattr(tile, "airport_elevation_inset_feather_m", 60.0))
    done = False
    # steep faces are where a 1 m lidar has its holes
    for (layer, label, hand_back_m, holes) in (
            (looked_layer(tile), "steep ground", LOOK_FEATHER_M, False),
            (sharp_layer(tile), "sharp ground", feather_m, True)):
        if layer is not None:
            done |= LEVEL.bake_overlay_layer_into_alt_dem(
                tile, layer[0], region=layer[1], label=label,
                feather_m=hand_back_m, shore=holes)["blended"]
    return done
