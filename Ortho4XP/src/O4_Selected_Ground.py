"""Which points of the open ground become mesh vertices.

Spec ``docs/specs/selected-ground-spec.md`` (owner 2026-12-23: "add highly
detailed cliff edges, and the gullies, but then use less detail where it's
not visible anyway").

Triangle4XP refines the working raster (10 m at an airport), which has
already blurred a rock wall over two postings: more triangles never sharpen
it.  Inside a fine inset's box the open ground is therefore FITTED to the
inset itself: starting from large triangles, the point the surface misses by
most is added until none misses by more than :data:`TOLERANCE_M`.  Gentle
ground stays coarse, the points gather on rims and in gullies.

* :func:`plan` lowers the boxes' curvature weight, so the mesher adds little
  of its own there;
* :func:`fit` reads the first run's faces, picks the points, runs the mesher
  with them, and once more with what its own triangles still miss;
* :func:`apply_heights` gives every open-ground vertex in a box the fitted
  height before the mesh step levels anything, so patches, water, road banks,
  pins and held cuts all speak after it.  A vertex of a pavement, road or
  water triangle is never touched (a pond's level is its shore's average).

No point is placed in or against pavement, a road, water or a wall line.
Beside them the ground starts at THEIR height and eases to the lidar over
:data:`EASE_M`, never steeper than :data:`EASE_GRADE`: past that a wall or
a cut's bank stands there, and the lidar runs up to it.  At the box's edge
and wherever the raster was edited on purpose (terrain cuts) it is the
raster.  Triangle4XP works in DEGREES, so the fit triangulates in degrees too.

THE REST OF THE TILE (owner 2026-12-24: "implement this in the app so it
works everywhere") is fitted the same way, to the working raster itself
(:func:`plan_tile`): triangles go to cliffs, canyons and gullies and leave
gentle ground alone.  The ground may be missed by :data:`NEAR_MISS_M` beside
an airport and by :data:`TILE_MISS_M` far from one.  Inside an airport's
boundary and an inset's box nothing of this applies.  Where the data is fine
enough to draw a knife edge, a ridge that falls away steeply on BOTH sides is
rounded as weather does it (:func:`_rounded`): a cliff's edge falls away on
one side only and stays sharp.  The SHARP GROUND (:mod:`O4_Sharp_Ground`) is
fitted to its own 1 m data on a finer lattice, inside its area only; its boxes
share one budget, so the points go to the roughest rock, and only the holes in
that data are rounded: what the lidar measured is worn already.
"""

from __future__ import annotations

import os
import pickle
from concurrent.futures import ThreadPoolExecutor

import numpy
import O4_File_Names as FNAMES
import O4_Geo_Utils as GEO
import O4_Layer_Shore_Fill as SHORE_FILL
import O4_Parallel_Utils as PARALLEL
import O4_Rock_Mesh as ROCK_MESH
import O4_Sharp_Ground as SHARP
import O4_Triangle_Binary as TRI_BIN
import O4_Triangle_IO as TRI_IO
import O4_UI_Utils as UI

__all__ = ["apply_heights", "fit", "plan", "plan_tile"]

#: The fit's lattice, and the most the open ground may miss it by.
LATTICE_M = 3.0
TOLERANCE_M = 0.75
#: The lattice of the sharp ground: 1 m data averaged over 3 m lost the
#: notches of a crest and half of the ribs on a face (Smith Rock).
SHARP_LATTICE_M = 1.5
#: The most points a box may take; its tolerance grows until they fit.  The
#: density X-Plane was timed at (KBIL, 8 s preload against 93 s), over
#: at least the box it was timed on.
POINTS_PER_KM2 = 4500.0
MIN_BOX_KM2 = 17.0
#: ... and of the sharp ground, all its boxes together: a budget for each left
#: the roughest cliff the loosest fit, up to 9 m off its lidar.
SHARP_POINTS_PER_KM2 = 6750.0
#: ... of which one range (sharp ground with no wider gap than this) takes this
#: many, or :data:`POINTS_PER_KM2` when that is more: the rim of Crater Lake
#: took half of its tile's.  Smith Rock and the walls round it take 120,000.
RANGE_POINTS = 140_000
RANGE_GAP_M = 500.0
#: Ground beside a held edge eases from its height to the lidar over this.
EASE_M = 15.0
#: ... at this grade at most (1:4).
EASE_GRADE = 0.25
#: ... and from the raster at the box's edge over this.
EDGE_EASE_M = 60.0
#: The slopes the ground is SHADED by are smoothed over this, or over one step
#: of a finer lattice; its heights are not.
SHADE_M = 3.0
#: The sharp ground is cut into boxes of this many degrees, which overlap by
#: this much: one box over a whole range would not fit in memory.
SHARP_BOX = 0.05
SHARP_PAD_M = 100.0
#: One cell of the curvature weight map, in degrees.
CELL = 0.001
#: The curvature weight inside a fitted box.
BOX_WEIGHT = 0.02
#: Lattice cells of one block of the fit, its overlap, its start spacing.
BLOCK = 512
OVERLAP = 24
START = 22

#: The rest of the tile: the most its ground may miss the raster by at the
#: default ``curvature_tol`` (it scales with the setting) ...
TILE_MISS_M = 3.4
DEFAULT_CURVATURE_TOL = 2.0
#: ... and beside an airport, rising from one to the other over these
#: distances from its boundary.
NEAR_MISS_M = 0.75
NEAR_M = (1000.0, 5000.0)
#: Its finest lattice (coarser where the data is), its most lattice points,
#: how many boxes a side it is cut into and how far they overlap.
TILE_LATTICE_M = 6.3
TILE_CELLS = 6.0e7
TILE_BOXES = 6
TILE_PAD_M = 200.0
#: The most points it may take, as a share of the vertices the mesher spreads
#: over it evenly: the tile must not come out heavier than it was.
TILE_SHARE = 0.9
#: Every so many-th block tells the tolerance that affords.
SAMPLE = 7
#: A knife-edge ridge is weathered (:func:`_weathered`) on a lattice at least
#: this fine, one step of it round: more takes real pinnacles.
ROUND_LATTICE_M = 12.0
#: Beside a road, a pin or the tile's edge the rounding fades out over this.
ROUND_EASE_M = 45.0
_WATER = 1 | 2 | 4
_INTERP_ALT = 8


class _Box:
    """One inset's lattice: ``x`` / ``y`` tile-relative degrees of the
    columns / rows (north first), ``lidar``, and after :func:`choose` the
    surface to fit (``target``), where a point may stand (``open``) and
    the points chosen so far (``chosen``).  A box of the rest of the tile
    has no ``lidar``: it is fitted to the raster, in its ``core`` (row and
    column slices) and off the ``closed`` ground, within ``allow`` metres
    times its ``tolerance``.  A box of the sharp ground has all of these but
    ``allow``, and its ``area`` in tile-relative degrees."""

    def __init__(self, x, y, lidar, scale, dem, lattice=None):
        (self.x, self.y, self.lidar, self.scale) = (x, y, lidar, scale)
        self.lattice = lattice or LATTICE_M
        self.allow = self.core = self.closed = self.area = None
        self.raster = (dem.x0, dem.x1, dem.y0, dem.y1, dem.nxdem, dem.nydem)
        self.step = (x[1] - x[0], y[0] - y[1])
        self.target = self.open = self.chosen = None
        self.tolerance = TOLERANCE_M
        self.start = max(1, round(START * LATTICE_M / self.lattice))
        self.most = POINTS_PER_KM2 * max(self.area_km2, MIN_BOX_KM2)

    @property
    def area_km2(self):
        return len(self.x) * len(self.y) * (self.lattice / 1000.0) ** 2

    @property
    def shape(self):
        return (len(self.y), len(self.x))

    def miss(self, z, where=(slice(None), slice(None))):
        """How far ``z`` is off the target, in tolerances of this box."""
        miss = numpy.abs(z - self.target[where])
        return miss if self.allow is None else miss / self.allow[where]

    def cells(self, xy):
        """Fractional ``(columns, rows)`` of tile-relative points."""
        return ((xy[:, 0] - self.x[0]) / self.step[0],
                (self.y[0] - xy[:, 1]) / self.step[1])

    def points(self):
        (row, col) = numpy.nonzero(self.chosen)
        return numpy.column_stack((self.x[col], self.y[row],
                                   self.target[row, col]))


def _workers():
    return max(1, min(8, PARALLEL.machine_core_count() - 2))


def _bilinear(values, col, row):
    from scipy.ndimage import map_coordinates

    return map_coordinates(values, [row, col], order=1, mode="nearest",
                           output=numpy.float64)


def _read_box(tile, box, path, lattice=LATTICE_M):
    """The inset's :class:`_Box` on a ``lattice``, or ``None`` when too little
    of it lies in the tile."""
    margin = 1.0e-4
    step = ROCK_MESH._step_degrees(tile, lattice)
    west = max(box[0] - tile.lon, 0.0) + margin
    east = min(box[2] - tile.lon, 1.0) - margin
    south = max(box[1] - tile.lat, 0.0) + margin
    north = min(box[3] - tile.lat, 1.0) - margin
    (cols, rows) = (int((east - west) / step[0]), int((north - south) / step[1]))
    if min(cols, rows) < 4 * EDGE_EASE_M / lattice:
        return None
    # read at about a metre and averaged: one return is not ground
    parts = max(2, round(lattice))
    fine = (step[0] / parts, step[1] / parts)
    lidar = ROCK_MESH._lidar_heights(
        [path], west + tile.lon + 0.5 * fine[0],
        north + tile.lat - 0.5 * fine[1], fine,
        (parts * rows, parts * cols))
    lidar = lidar.reshape(rows, parts, cols, parts).mean(axis=(1, 3))
    if not numpy.isfinite(lidar).any():
        return None
    return _Box(west + step[0] * (numpy.arange(cols) + 0.5),
                north - step[1] * (numpy.arange(rows) + 0.5), lidar,
                (GEO.lon_to_m(tile.lat + 0.5), GEO.lat_to_m), tile.dem,
                lattice)


def plan(tile, weight_array):
    """The boxes to fit, their weight in ``weight_array`` lowered; empty when
    no inset is finer than half the working raster.  Call it before the held
    plans raise theirs."""
    import O4_Airport_Elevation_Insets as INSETS
    import O4_Curv_Data_Posting as DATA_POSTING

    dem = tile.dem
    posting = (dem.y1 - dem.y0) / (dem.nydem - 1) * GEO.lat_to_m
    found = []
    for (box, resolution_m, path) in sorted(
            INSETS.baked_inset_boxes(tile), key=lambda entry: entry[1]):
        if resolution_m > posting / 2:
            continue
        read = _read_box(tile, box, path)
        if read is None:
            continue
        found.append(read)
        # only cells the points fill: a coarse cell past them is a hole
        inner = (tile.lon + read.x[0] + CELL, tile.lat + read.y[-1] + CELL,
                 tile.lon + read.x[-1] - CELL, tile.lat + read.y[0] - CELL)
        weight_array[DATA_POSTING.box_cell_slices(tile, inner)] = BOX_WEIGHT
    sharp = SHARP.sharp_layer(tile)
    return found if sharp is None else found + _sharp_boxes(tile, *sharp)


def _sharp_boxes(tile, path, area):
    """The boxes over the sharp ground ``area`` (EPSG:4326) of ``path``."""
    import shapely

    (east_m, north_m) = (GEO.lon_to_m(tile.lat + 0.5), GEO.lat_to_m)
    pad = numpy.array((SHARP_PAD_M / east_m, SHARP_PAD_M / north_m))
    count = round(1.0 / SHARP_BOX)
    found = []
    for k in range(count * count):
        (west, south) = (tile.lon + k % count * SHARP_BOX,
                         tile.lat + k // count * SHARP_BOX)
        part = area.intersection(
            shapely.box(west, south, west + SHARP_BOX, south + SHARP_BOX))
        if part.is_empty or not part.area:
            continue
        (low, high) = numpy.reshape(part.bounds, (2, 2))
        box = _read_box(tile, (*(low - pad), *(high + pad)), path,
                        SHARP_LATTICE_M)
        if box is None:
            continue
        inside = shapely.contains_xy(area, *numpy.meshgrid(
            box.x + tile.lon, box.y + tile.lat))
        box.lidar[~inside] = numpy.nan
        box.closed = ~inside
        box.area = shapely.transform(
            part, lambda xy: xy - (tile.lon, tile.lat))
        ((x0, y0), (x1, y1)) = (low - (tile.lon, tile.lat),
                                high - (tile.lon, tile.lat))
        box.core = (slice(*(-box.y).searchsorted((-y1, -y0))),
                    slice(*box.x.searchsorted((x0, x1))))
        box.most = SHARP_POINTS_PER_KM2 * (~box.closed[box.core]).sum() * (
            box.lattice / 1000.0) ** 2
        if box.most:
            found.append(box)
    return found


def _airports(tile):
    """The tile's airport boundaries, tile-relative degrees; none when step
    1's file is gone (the mesh step says so)."""
    try:
        with open(FNAMES.apt_file(tile), "rb") as handle:
            return [airport["boundary"]
                    for airport in pickle.load(handle).values()]
    except OSError:
        return []


def _tile_axis(k, step, pad, descending=False):
    """``(coordinates, core)`` of the ``k``-th of :data:`TILE_BOXES` pieces
    of the tile's side, on one lattice for all of them."""
    count = int((1.0 - 2.0e-4) / step)
    first = k * count // TILE_BOXES
    last = (k + 1) * count // TILE_BOXES
    (low, high) = (max(first - pad, 0), min(last + pad, count))
    at = 1.0e-4 + step * (numpy.arange(low, high) + 0.5)
    return (1.0 - at if descending else at), slice(first - low, last - low)


def plan_tile(tile, weight_array, insets):
    """The boxes of the rest of the tile, their weight in ``weight_array``
    lowered; ``insets`` the airport boxes :func:`plan` gave.  Call it before
    the held plans raise theirs."""
    import O4_Curv_Data_Posting as DATA_POSTING
    import shapely

    airports = _airports(tile)
    scale = (GEO.lon_to_m(tile.lat + 0.5), GEO.lat_to_m)
    metres = shapely.transform(shapely.GeometryCollection(airports),
                               lambda xy: xy * scale)
    closed = shapely.union_all(airports + [
        b.area or shapely.box(b.x[0], b.y[-1], b.x[-1], b.y[0])
        for b in insets])
    shapely.prepare(closed)
    # a weight cell an airport reaches into keeps its weight
    cells = numpy.arange(len(weight_array)) * CELL
    kept = shapely.contains_xy(
        shapely.union_all(airports).buffer(CELL, join_style="mitre"),
        *numpy.meshgrid(cells, 1.0 - cells))
    posting = DATA_POSTING.finest_posting_m(tile)
    weight_array[~kept] = BOX_WEIGHT
    # an inset's own posting says nothing of the ground past it
    posting[kept] = posting.max()
    for inset in insets:
        posting[DATA_POSTING.box_cell_slices(tile, (
            tile.lon + inset.x[0], tile.lat + inset.y[-1],
            tile.lon + inset.x[-1], tile.lat + inset.y[0]))] = posting.max()
    span = int(numpy.ceil(1.0 / CELL / TILE_BOXES))
    lattices = {}
    for i in range(TILE_BOXES):
        for k in range(TILE_BOXES):
            finest = posting[i * span:(i + 1) * span + 1,
                             k * span:(k + 1) * span + 1].min()
            lattices[i, k] = max(float(finest), TILE_LATTICE_M)
    side = scale[0] * scale[1] / TILE_BOXES ** 2
    total = sum(side / lattice ** 2 for lattice in lattices.values())
    coarser = max(1.0, (total / TILE_CELLS) ** 0.5)
    far = TILE_MISS_M * tile.curvature_tol / DEFAULT_CURVATURE_TOL
    boxes = []
    for ((i, k), lattice) in lattices.items():
        lattice *= coarser
        pad = max(int(numpy.ceil(TILE_PAD_M / lattice)), OVERLAP)
        (x, columns) = _tile_axis(k, lattice / scale[0], pad)
        (y, rows) = _tile_axis(i, lattice / scale[1], pad, descending=True)
        box = _Box(x, y, None, scale, tile.dem, lattice)
        (box.core, box.tolerance) = ((rows, columns), 1.0)
        (mx, my) = numpy.meshgrid(x, y)
        box.closed = shapely.contains_xy(closed, mx, my)
        coarse = [axis[::16] for axis in (x, y)]
        away = shapely.distance(metres, shapely.points(*numpy.meshgrid(
            coarse[0] * scale[0], coarse[1] * scale[1])))
        near = numpy.interp(numpy.nan_to_num(away, nan=numpy.inf), NEAR_M,
                            (min(NEAR_MISS_M, far), far))
        box.allow = near.repeat(16, 0).repeat(16, 1)[
            :len(y), :len(x)].astype(numpy.float32)
        boxes.append(box)
    return boxes


def _weathered(z, lattice, radius_m, share):
    """``z`` after weather has worn it, ``share`` (0 to 1) of it at a point:
    rock is lost where it stands out into the air, the faster the more, so
    the surface draws back along its normal at its own curvature.  Walls
    stay steep, gullies are not filled, and an edge ends about ``radius_m``
    round."""
    lasts = radius_m ** 2 / 2.0
    steps = int(numpy.ceil(lasts / (0.2 * lattice ** 2)))
    z = z.astype(numpy.float64)
    for _step in range(steps):
        p = numpy.pad(z, 1, mode="edge")
        (north, south) = (p[:-2, 1:-1], p[2:, 1:-1])
        (west, east) = (p[1:-1, :-2], p[1:-1, 2:])
        (x, y) = ((east - west) / (2 * lattice), (south - north) / (2 * lattice))
        xx = (east - 2 * z + west) / lattice ** 2
        yy = (south - 2 * z + north) / lattice ** 2
        xy = (p[2:, 2:] - p[2:, :-2] - p[:-2, 2:] + p[:-2, :-2]) / (
            4 * lattice ** 2)
        area = 1.0 + x * x + y * y
        lost = -((1 + y * y) * xx - 2 * x * y * xy + (1 + x * x) * yy) / area
        # a point thinner than the lattice is as sharp as the lattice shows
        z -= lasts / steps * share * numpy.clip(
            lost, 0.0, 2.0 / lattice * numpy.sqrt(area))
    return z


def _rounded(box, raster, kept, radius_m, ease_m=ROUND_EASE_M):
    """``raster`` with its knife-edge ridges weathered ``radius_m`` round
    (module doc); as it is on ``kept`` ground and along the tile's edge, and
    less within ``ease_m`` of them."""
    from scipy.ndimage import distance_transform_edt, gaussian_filter

    lattice = box.lattice
    fixed = kept.copy()
    (x, y) = (box.x, box.y)
    fixed[:, (x < 5.0e-4) | (x > 1 - 5.0e-4)] = True
    fixed[(y < 5.0e-4) | (y > 1 - 5.0e-4)] = True
    share = numpy.ones(raster.shape)
    if fixed.any():
        share = numpy.clip(distance_transform_edt(~fixed) * lattice
                           / ease_m, 0.0, 1.0)
    out = raster.copy()

    def one(block):
        (core, padded) = block
        z = raster[padded]
        if numpy.ptp(z) < SHARP.RIDGE_REACH_M[0] * numpy.tan(
                numpy.radians(SHARP.RIDGE_FALL[0])):
            return
        ridge = SHARP.ridges(z, lattice)
        if not (ridge * share[padded]).any():
            return
        ridge = numpy.minimum(1.3 * gaussian_filter(ridge, 10.0 / lattice),
                              1.0) * share[padded]
        done = _weathered(z, lattice, radius_m, ridge)
        out[core] = done[tuple(
            slice(s.start - p.start, s.stop - p.start)
            for (s, p) in zip(core, padded, strict=True))]

    with ThreadPoolExecutor(_workers()) as pool:
        list(pool.map(one, _blocks(box, int(numpy.ceil(120.0 / lattice)))))
    return out


def _raster_window(alt_file, box):
    """``(raster, lidar, edited)``: the working raster on the lattice, the
    surface to fit, and where the raster is NOT the lidar's: a node no lidar
    within one posting explains was edited on purpose."""
    from scipy.ndimage import binary_dilation, maximum_filter, minimum_filter

    (x0, x1, y0, y1, across, down) = box.raster
    alt = numpy.memmap(alt_file, dtype=numpy.float32, mode="r",
                       shape=(down, across))
    px = (x1 - x0) / (across - 1)
    py = (y1 - y0) / (down - 1)
    col = (box.x - x0) / px
    row = (y1 - box.y) / py
    (c0, c1) = (int(col[0]), int(col[-1]) + 2)
    (r0, r1) = (int(row[0]), int(row[-1]) + 2)
    window = numpy.array(alt[r0:r1, c0:c1], dtype=numpy.float64)
    (cc, rr) = numpy.meshgrid(col - c0, row - r0)
    raster = _bilinear(window, cc, rr)
    if box.lidar is None:
        return raster, raster, numpy.zeros(box.shape, dtype=bool)
    size = tuple(2 * int(numpy.ceil(p / s)) + 1
                 for (p, s) in ((py, box.step[1]), (px, box.step[0])))
    void = ~numpy.isfinite(box.lidar)
    lidar = numpy.where(void, raster, box.lidar)
    if box.area is not None:
        # steep faces are where a lidar has its holes: the raster's shape
        # fills them, moved to meet it
        (lidar, _covered) = SHORE_FILL.reconcile(
            lidar, ~void, ~box.closed, None,
            int(EDGE_EASE_M / box.lattice), raster)
        void = box.closed
    (nx, ny) = numpy.meshgrid(numpy.arange(c0, c1), numpy.arange(r0, r1))
    nodes = numpy.column_stack(((x0 + nx * px).ravel(),
                                (y1 - ny * py).ravel()))
    (nc, nr) = (axis.round().astype(int) for axis in box.cells(nodes))
    inside = ((nc >= 0) & (nr >= 0) & (nc < len(box.x)) & (nr < len(box.y)))
    (nc, nr, z) = (nc[inside], nr[inside], window.ravel()[inside])
    slack = 0.15
    odd = ((z > maximum_filter(lidar, size)[nr, nc] + slack)
           | (z < minimum_filter(lidar, size)[nr, nc] - slack))
    edited = numpy.zeros(lidar.shape, dtype=bool)
    edited[nr[odd], nc[odd]] = True
    edited = binary_dilation(edited | void, iterations=max(size) // 2 + 1)
    return raster, lidar, edited


def _blocks(box, overlap=0):
    """``(core, padded)`` slices over the lattice."""
    (rows, cols) = box.shape
    for r in range(0, rows, BLOCK):
        for c in range(0, cols, BLOCK):
            core = (slice(r, min(r + BLOCK, rows)), slice(c, min(c + BLOCK, cols)))
            yield core, tuple(
                slice(max(s.start - overlap, 0), min(s.stop + overlap, n))
                for (s, n) in zip(core, (rows, cols), strict=True))


def _drape(box, corners, stride=1):
    """``(height, face)`` of the triangles ``corners`` ((n, 3, 3): column,
    row, height) at every ``stride``-th lattice point; NaN and -1 elsewhere
    and where none covers it."""
    import shapely

    height = numpy.full(box.shape, numpy.nan)
    face = numpy.full(box.shape, -1, dtype=numpy.int64)
    (low, high) = (corners[:, :, :2].min(axis=1), corners[:, :, :2].max(axis=1))

    def one(block):
        (rows, cols) = block[0]
        near = numpy.flatnonzero(
            (high[:, 0] >= cols.start) & (low[:, 0] <= cols.stop)
            & (high[:, 1] >= rows.start) & (low[:, 1] <= rows.stop))
        if not len(near):
            return
        (c, r) = (axis.ravel() for axis in numpy.meshgrid(
            numpy.arange(cols.start, cols.stop, stride),
            numpy.arange(rows.start, rows.stop, stride)))
        (point, which) = shapely.STRtree(
            shapely.polygons(corners[near][:, :, :2])).query(
                shapely.points(c, r), predicate="intersects")
        tri = corners[near[which]]
        (e1, e2) = (tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        (dx, dy) = (c[point] - tri[:, 0, 0], r[point] - tri[:, 0, 1])
        det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        flat = numpy.abs(det) < 1e-9
        det[flat] = 1.0
        z = (tri[:, 0, 2] + (dx * e2[:, 1] - dy * e2[:, 0]) / det * e1[:, 2]
             + (e1[:, 0] * dy - e1[:, 1] * dx) / det * e2[:, 2])
        keep = ~flat
        height[r[point[keep]], c[point[keep]]] = z[keep]
        face[r[point[keep]], c[point[keep]]] = near[which[keep]]

    with ThreadPoolExecutor(_workers()) as pool:
        list(pool.map(one, _blocks(box)))
    return height, face


def _faces_near(box, xy, height, triangles):
    """The triangles over ``box`` as ``(corners in lattice cells, which)``."""
    (col, row) = box.cells(xy)
    # a face is off the box when all its corners are past the same side
    past = ((col < 0) + 2 * (row < 0) + 4 * (col > len(box.x) - 1)
            + 8 * (row > len(box.y) - 1)).astype(numpy.uint8)
    near = numpy.flatnonzero((past[triangles[:, 0]] & past[triangles[:, 1]]
                              & past[triangles[:, 2]]) == 0)
    corners = triangles[near]
    return numpy.stack((col[corners], row[corners], height[corners]),
                       axis=2), near


def _held_lines(box, xy, carried, segments, markers):
    """``(column, row, height)`` every lattice step along the constrained
    lines whose height is somebody's (the INTERP_ALT bit)."""
    held = segments[(markers & _INTERP_ALT) != 0] - 1
    (col, row) = box.cells(xy)
    (a, b) = (held[:, 0], held[:, 1])
    near = ((numpy.maximum(col[a], col[b]) >= 0)
            & (numpy.maximum(row[a], row[b]) >= 0)
            & (numpy.minimum(col[a], col[b]) <= len(box.x) - 1)
            & (numpy.minimum(row[a], row[b]) <= len(box.y) - 1))
    (a, b) = (a[near], b[near])
    count = numpy.ceil(numpy.hypot(col[a] - col[b], row[a] - row[b])
                       * 2).astype(int) + 1
    which = numpy.repeat(numpy.arange(len(a)), count)
    first = numpy.repeat(numpy.cumsum(count) - count, count)
    t = (numpy.arange(len(which)) - first) / numpy.maximum(count[which] - 1, 1)
    line = numpy.column_stack([
        v[a][which] * (1 - t) + v[b][which] * t for v in (col, row, carried)])
    return line[(line[:, 0] >= 0) & (line[:, 1] >= 0)
                & (line[:, 0] <= len(box.x) - 1)
                & (line[:, 1] <= len(box.y) - 1)]


def _between_edges(held, values, lattice):
    """Each of ``values`` carried from the rim of ``held`` over the ground
    beside it, every edge within reach weighed by nearness: a bank between
    two edges runs from one to the other.  The nearer edge's value alone
    would jump halfway, and the lattice draws that jump as teeth."""
    from scipy.ndimage import binary_erosion
    from scipy.signal import oaconvolve

    reach = int(numpy.ceil(EASE_M / lattice)) + 2
    (dx, dy) = numpy.meshgrid(*2 * (numpy.arange(-reach, reach + 1.0),))
    # along a straight edge these add up to one over its distance squared
    kernel = numpy.maximum(numpy.hypot(dx, dy), 1.0) ** -3
    rim = held & ~binary_erosion(held, iterations=1, border_value=1)
    weight = oaconvolve(rim.astype(float), kernel, mode="same")
    near = weight > 0.5 * kernel.min()
    carried = []
    for value in values:
        level = value[rim].mean() if rim.any() else 0.0
        total = oaconvolve(numpy.where(rim, value - level, 0.0), kernel,
                           mode="same")
        carried.append(level + numpy.divide(
            total, weight, out=numpy.zeros_like(total), where=near))
    return carried


def _set_target(box, raster, lidar, edited, held, held_z):
    """The surface to fit and where a point may stand (module doc)."""
    from scipy.ndimage import binary_dilation, distance_transform_edt

    rim = numpy.zeros(lidar.shape, dtype=bool)
    rim[[0, -1]] = rim[:, [0, -1]] = True
    to_rim = distance_transform_edt(~rim) * box.lattice
    ground = lidar
    clear = numpy.ones(lidar.shape, dtype=bool)
    # a lattice coarser than the ease carries none
    if held.any() and box.lattice > EASE_M:
        clear = ~binary_dilation(held)
    elif held.any():
        away = distance_transform_edt(~held) * box.lattice
        offset = numpy.where(held, held_z - lidar, 0.0)
        # all of a difference the ease can carry, none of one twice that
        most = EASE_M * EASE_GRADE
        offset *= numpy.clip(2.0 - numpy.abs(offset) / most, 0.0, 1.0)
        (offset, edge) = _between_edges(held, (offset, held_z), box.lattice)
        offset *= numpy.clip(1.0 - (away - box.lattice) / EASE_M, 0.0, 1.0)
        # ... and only ever towards the edges' height, never past it
        gap = numpy.where(away <= EASE_M + box.lattice, edge - lidar, 0.0)
        ground = lidar + numpy.clip(offset, numpy.minimum(gap, 0.0),
                                    numpy.maximum(gap, 0.0))
        clear = away >= 1.4 * max(box.lattice, LATTICE_M)
    share = numpy.clip(to_rim / EDGE_EASE_M, 0.0, 1.0)
    if edited.any():
        share = numpy.minimum(share, numpy.clip(
            distance_transform_edt(~edited) * box.lattice / EASE_M, 0.0, 1.0))
    box.target = numpy.where(held, held_z, raster + share * (ground - raster))
    box.open = clear & ~held & (to_rim >= 3 * box.lattice)
    if box.core is not None:
        core = numpy.zeros(box.shape, dtype=bool)
        core[box.core] = True
        box.open &= core & ~box.closed
    if box.lidar is None or box.area is not None:
        box.target = box.target.astype(numpy.float32)


def _worst_per_face(miss, face, tolerance):
    """Flat indices of the worst point over ``tolerance`` in every face."""
    over = numpy.flatnonzero(miss > tolerance)
    if not len(over):
        return over
    order = over[numpy.lexsort((-miss[over], face[over]))]
    (_, first) = numpy.unique(face[order], return_index=True)
    return order[first]


def _fit_block(box, padded, lines, tolerance):
    """The points one block needs, as a mask over ``padded``."""
    from scipy.spatial import Delaunay

    (rows, cols) = (padded[0].stop - padded[0].start,
                    padded[1].stop - padded[1].start)
    chosen = numpy.zeros((rows, cols), dtype=bool)
    is_open = box.open[padded].ravel()
    if not is_open.any():
        return chosen
    target = box.target[padded].ravel().astype(numpy.float64)
    chosen[-padded[0].start % box.start::box.start,
           -padded[1].start % box.start::box.start] = True
    chosen = chosen.ravel() & is_open
    stretch = box.step[0] / box.step[1]        # Triangle4XP's own frame
    (c, r) = (axis.ravel().astype(float) for axis in numpy.meshgrid(
        numpy.arange(cols), numpy.arange(rows)))
    lattice = numpy.column_stack((c * stretch, r))
    here = ((lines[:, 0] >= padded[1].start) & (lines[:, 0] < padded[1].stop - 1)
            & (lines[:, 1] >= padded[0].start)
            & (lines[:, 1] < padded[0].stop - 1))
    fixed = lines[here] - (padded[1].start, padded[0].start, 0.0)
    corner = numpy.array([(0, 0), (cols - 1, 0), (0, rows - 1),
                          (cols - 1, rows - 1)])
    fixed = numpy.vstack((fixed, numpy.column_stack(
        (corner, target[corner[:, 1] * cols + corner[:, 0]]))))
    (_, once) = numpy.unique(fixed[:, :2].round(1), axis=0, return_index=True)
    fixed = fixed[once]
    fixed_at = fixed[:, :2] * (stretch, 1.0)
    # the rest of the tile is large: its big faces are read on every fourth
    # lattice point first, and _refine adds what the last round leaves
    (strides, enough) = ((1,), 0.0) if box.allow is None else ((4, 2, 1), 0.05)
    for (level, stride) in enumerate(strides, 1):
        read = (slice(None, None, stride),) * 2
        at = numpy.arange(rows * cols).reshape(rows, cols)[read].ravel()
        where = tuple(slice(p.start, p.stop, stride) for p in padded)
        for _round in range(25):
            index = numpy.flatnonzero(chosen)
            mesh = Delaunay(numpy.vstack((lattice[index], fixed_at)))
            z = numpy.concatenate((target[index], fixed[:, 2]))
            face = mesh.find_simplex(lattice[at])
            frame = mesh.transform[face]
            part = numpy.einsum("nij,nj->ni", frame[:, :2],
                                lattice[at] - frame[:, 2])
            part = numpy.column_stack((part, 1.0 - part.sum(axis=1)))
            miss = box.miss((z[mesh.simplices[face]] * part).sum(
                axis=1).reshape(chosen.reshape(rows, cols)[read].shape),
                where).ravel()
            miss[~is_open[at] | (face < 0) | ~numpy.isfinite(miss)] = 0.0
            more = _worst_per_face(miss, face, tolerance)
            chosen[at[more]] = True
            last = level == len(strides)
            if len(more) < max(4, (enough if last else 0.25) * len(index)):
                break
    return chosen.reshape(rows, cols)


def _fit_blocks(boxes, step=1):
    """The points of every ``step``-th block of ``boxes`` (``[(box, its held
    lines)]``) at each box's tolerance: ``[(box, core, mask)]``."""
    work = [(box, lines, block) for (box, lines) in boxes
            for block in _blocks(box, max(
                OVERLAP, int(OVERLAP * LATTICE_M / box.lattice)))][::step]

    def one(item):
        (box, lines, (core, padded)) = item
        part = _fit_block(box, padded, lines, box.tolerance)
        return box, core, part[tuple(
            slice(s.start - p.start, s.stop - p.start)
            for (s, p) in zip(core, padded, strict=True))]

    with ThreadPoolExecutor(_workers()) as pool:
        return list(pool.map(one, work))


def _fit_boxes(boxes, most):
    """Choose the points of ``boxes`` (``[(box, its held lines)]``), at the
    first tolerance at which they are at most ``most`` together, or the one
    past which none is saved: on flat ground only the start points are left."""
    last = None
    while True:
        for (box, _lines) in boxes:
            box.chosen = numpy.zeros(box.shape, dtype=bool)
        for (box, core, part) in _fit_blocks(boxes):
            box.chosen[core] = part
        count = sum(int(box.chosen.sum()) for (box, _lines) in boxes)
        if count <= most or count == last:
            return
        last = count
        for (box, _lines) in boxes:
            box.tolerance *= max(1.05, count / most)


def _tolerance_for(boxes, most):
    """Raise the tolerance of ``boxes`` until every :data:`SAMPLE`-th of
    their blocks takes its share of ``most`` points, so that the whole tile
    is fitted once."""
    blocks = sum(len(list(_blocks(box))) for (box, _lines) in boxes)
    share = len(range(0, blocks, SAMPLE)) / max(blocks, 1)
    for _round in range(4):
        count = sum(int(part.sum())
                    for (_b, _c, part) in _fit_blocks(boxes, SAMPLE))
        if count <= share * most:
            return
        for (box, _lines) in boxes:
            box.tolerance *= max(1.03, count / (share * most))


def _ranges(sharp):
    """``sharp`` (``[(box, its held lines)]``) by range."""
    import shapely
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    areas = [shapely.transform(box.area, lambda xy, scale=box.scale: xy * scale)
             for (box, _lines) in sharp]
    (a, b) = shapely.STRtree(areas).query(areas, "dwithin", RANGE_GAP_M)
    (count, of) = connected_components(coo_matrix(
        (numpy.ones(len(a)), (a, b)), shape=(len(sharp), len(sharp))))
    return [[sharp[i] for i in numpy.flatnonzero(of == k)]
            for k in range(count)]


def _fit_sharp(sharp):
    """Fit the sharp ground to its shared budget, then again each range that
    takes more of it than its own."""
    most = sum(box.most for (box, _lines) in sharp)
    _tolerance_for(sharp, most)
    _fit_boxes(sharp, 1.1 * most)
    for boxes in _ranges(sharp):
        most = max(RANGE_POINTS, POINTS_PER_KM2 / SHARP_POINTS_PER_KM2
                   * sum(box.most for (box, _lines) in boxes))
        if sum(int(box.chosen.sum()) for (box, _lines) in boxes) > 1.1 * most:
            _tolerance_for(boxes, most)
            _fit_boxes(boxes, 1.1 * most)


def _choose(boxes, alt_file, poly_file, node_path, ele_path, given):
    """Pick every box's points from the first run's ``.node`` / ``.ele``;
    the rest of the tile takes at most its share of the vertices that run
    added to the ``given`` ones."""
    nodes = TRI_BIN.read_node(node_path).values
    elements = TRI_BIN.read_ele(ele_path)
    (triangles, attribute) = (elements.triangles - 1, elements.attributes[:, 0])
    (segments, markers) = TRI_IO.read_poly_segments(poly_file)
    # a levelled face stands on what its corners carry, any other on the raster
    levelled = numpy.zeros(len(nodes), dtype=bool)
    levelled[triangles[attribute >= _INTERP_ALT]] = True
    height = numpy.where(levelled, nodes[:, 5], nodes[:, 2])
    (rest, sharp) = ([], [])
    for box in boxes:
        (raster, lidar, edited) = _raster_window(alt_file, box)
        # the rest of the tile is all mesh: what is not under a taken face
        # is open, and the free faces need not be read
        read = numpy.flatnonzero((attribute != 0) | (box.lidar is not None))
        (corners, near) = _faces_near(box, nodes[:, :2], height,
                                      triangles[read])
        (held_z, face) = _drape(box, corners)
        bits = numpy.zeros(box.shape, dtype=int)
        bits[face >= 0] = attribute[read[near]][face[face >= 0]]
        held = (bits != 0) | ((face < 0) & (box.lidar is not None))
        held_z = numpy.where(numpy.isfinite(held_z), held_z, raster)
        lines = _held_lines(box, nodes[:, :2], nodes[:, 5], segments, markers)
        (c, r) = (lines[:, 0].round().astype(int),
                  lines[:, 1].round().astype(int))
        fresh = ~held[r, c]
        held_z[r[fresh], c[fresh]] = lines[fresh, 2]
        held[r, c] = True
        kept = held & ((bits & _WATER) == 0)
        if box.lidar is None:
            if box.lattice <= ROUND_LATTICE_M:
                raster = lidar = _rounded(box, raster, kept | box.closed,
                                          box.lattice)
            rest.append((box, lines))
        elif box.area is not None:
            # measured rock is worn as it stands; the lidar's holes have
            # their shape from the data under it, as coarse as that
            coarse = SHARP.LOOK.resolution_m
            lidar = _rounded(box, lidar, kept | box.closed
                             | numpy.isfinite(box.lidar), coarse, coarse)
            sharp.append((box, lines))
        _set_target(box, raster, lidar, edited, held, held_z)
        if box.lidar is not None and box.area is None:
            _fit_boxes([(box, lines)], box.most)
    if sharp:
        _fit_sharp(sharp)
    if rest:
        # the start points are at most half of it, on a flat tile too
        most = max(TILE_SHARE * (len(nodes) - given), 100.0 * len(rest))
        ground = sum(int(box.open.sum()) for (box, _lines) in rest)
        for (box, _lines) in rest:
            box.start = max(START, int(numpy.ceil((2.0 * ground / most) ** 0.5)))
        _tolerance_for(rest, most)
        # the sample is not the tile: a tenth over is not fitted again
        _fit_boxes(rest, 1.1 * most)


def _refine(boxes, node_path, ele_path):
    """Add the worst point of every triangle of the last run that still
    misses its box's surface; returns how many."""
    nodes = TRI_BIN.read_node(node_path).values
    elements = TRI_BIN.read_ele(ele_path)
    (triangles, attribute) = (elements.triangles - 1, elements.attributes[:, 0])
    added = 0
    for box in boxes:
        height = nodes[:, 2].copy()
        _to_target(box, nodes[:, :2], height, triangles[attribute != 0])
        (corners, near) = _faces_near(box, nodes[:, :2], height, triangles)
        (z, face) = _drape(box, corners, 1 if box.lidar is not None else 2)
        miss = box.miss(z)
        miss[~box.open | box.chosen | (face < 0) | ~numpy.isfinite(miss)
             | (attribute[near][face] != 0)] = 0.0
        more = _worst_per_face(miss.ravel(), face.ravel(), box.tolerance)
        box.chosen.flat[more] = True
        added += len(more)
    return added


def _with_points(table, boxes):
    """The step-1 vertices with the chosen points after them.  The step-1
    ``.node`` stays as it is, so to every later pass they are points the
    mesher inserted: free ground."""
    points = numpy.vstack([box.points() for box in boxes])
    (_, once) = numpy.unique(points[:, :2].round(7), axis=0, return_index=True)
    points = points[numpy.sort(once)]
    rows = numpy.zeros((len(points), table.shape[1]))
    rows[:, :3] = points
    return numpy.vstack((table, rows))


def fit(boxes, alt_file, poly_file, binary_poly, run):
    """Fit ``boxes`` after the mesher's first run on ``binary_poly``:
    ``run(points)`` runs it again with that many vertices more and says
    whether it finished.  Returns whether the last run did."""
    base = os.path.splitext(binary_poly)[0]
    (node_path, ele_path) = (base + ".1.node", base + ".1.ele")
    given = TRI_BIN.read_node(base + ".node")
    _choose(boxes, alt_file, poly_file, node_path, ele_path,
            given.n_vertices)
    missed = 0
    for last in (False, True):
        table = _with_points(given.values, boxes)
        points = len(table) - given.n_vertices
        TRI_BIN.write_node_binary(base + ".node", table,
                                  first_number=int(given.ids[0]))
        if not run(points):
            return False
        if not last:
            missed = _refine(boxes, node_path, ele_path)
    lidar = [box for box in boxes if box.lidar is not None]
    sharp = [box for box in lidar if box.area is not None]
    lidar = [box for box in lidar if box.area is None]
    rest = [box for box in boxes if box.lidar is None]
    UI.vprint(
        1, "   Selected ground: %d point(s) (%d of them where the mesh's own"
        " triangles missed the ground)." % (points, missed))
    for (name, some) in (("airport", lidar), ("sharp ground", sharp)):
        if some:
            UI.vprint(1, "     %d %s box(es): %d, within %s m of the lidar."
                      % (len(some), name, sum(int(b.chosen.sum()) for b in some),
                         " / ".join(sorted({"%.2f" % b.tolerance
                                            for b in some}))))
    if rest:
        UI.vprint(1, "     the rest of the tile: %d, within %.1f m of the"
                  " ground far from an airport, on %s m lattices." % (
                      sum(int(b.chosen.sum()) for b in rest),
                      max(float(b.allow.max()) * b.tolerance for b in rest),
                      " / ".join(sorted({"%.0f" % b.lattice for b in rest}))))
    return True


def _to_target(box, xy, height, taken):
    """Put every vertex inside ``box`` but the corners of the ``taken``
    triangles on its surface; returns which."""
    (col, row) = box.cells(xy)
    free = ((col >= 0) & (row >= 0) & (col <= len(box.x) - 1)
            & (row <= len(box.y) - 1))
    if box.core is not None:
        (rows, cols) = box.core
        free &= ((col >= cols.start) & (col < cols.stop)
                 & (row >= rows.start) & (row < rows.stop))
    free[taken.ravel()] = False
    inside = numpy.flatnonzero(free)
    if box.closed is not None:
        inside = inside[~box.closed[row[inside].round().astype(int),
                                    col[inside].round().astype(int)]]
    height[inside] = _bilinear(box.target, col[inside], row[inside])
    return inside


def apply_heights(boxes, vertices, taken):
    """Give the mesh step's flat six-per-vertex array the fitted heights and
    slopes, the corners of the ``taken`` triangles (pavement, roads, water)
    excepted; returns how many vertices.

    A slope read between neighbouring lattice points is finer than the
    triangles that carry it, and every one of them shows as a crease."""
    from scipy.ndimage import gaussian_filter

    table = vertices.reshape(-1, 6)
    given = 0
    for box in boxes:
        if box.lattice > EASE_M:
            continue                # its points stand on the raster already
        inside = _to_target(box, table[:, :2], table[:, 2], taken)
        (col, row) = box.cells(table[inside, :2])
        shade = gaussian_filter(
            box.target, min(1.0, SHADE_M / box.lattice))
        east = (_bilinear(shade, col + 1, row)
                - _bilinear(shade, col - 1, row)) / (
                    2 * box.step[0] * box.scale[0])
        north = (_bilinear(shade, col, row - 1)
                 - _bilinear(shade, col, row + 1)) / (
                     2 * box.step[1] * box.scale[1])
        size = numpy.sqrt(1.0 + east ** 2 + north ** 2)
        table[inside, 3] = -east / size
        table[inside, 4] = -north / size
        given += len(inside)
    return given

