"""Which lidar points the open ground around an airport gets as mesh vertices.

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
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import numpy
import O4_Geo_Utils as GEO
import O4_Parallel_Utils as PARALLEL
import O4_Rock_Mesh as ROCK_MESH
import O4_Triangle_Binary as TRI_BIN
import O4_Triangle_IO as TRI_IO
import O4_UI_Utils as UI

__all__ = ["apply_heights", "fit", "plan"]

#: The fit's lattice, and the most the open ground may miss it by.
LATTICE_M = 3.0
TOLERANCE_M = 0.75
#: The most points a box may take; its tolerance grows until they fit.  The
#: density X-Plane was timed at (KBIL, 8 s preload against 93 s), over
#: at least the box it was timed on.
POINTS_PER_KM2 = 4500.0
MIN_BOX_KM2 = 17.0
#: Ground beside a held edge eases from its height to the lidar over this.
EASE_M = 15.0
#: ... at this grade at most (1:4).
EASE_GRADE = 0.25
#: ... and from the raster at the box's edge over this.
EDGE_EASE_M = 60.0
#: The slopes the ground is SHADED by are smoothed over this; its heights
#: are not.
SHADE_M = 3.0
#: One cell of the curvature weight map, in degrees.
CELL = 0.001
#: The curvature weight inside a fitted box.
BOX_WEIGHT = 0.02
#: Lattice cells of one block of the fit, its overlap, its start spacing.
BLOCK = 512
OVERLAP = 24
START = 22
_INTERP_ALT = 8


class _Box:
    """One inset's lattice: ``x`` / ``y`` tile-relative degrees of the
    columns / rows (north first), ``lidar``, and after :func:`choose` the
    surface to fit (``target``), where a point may stand (``open``) and
    the points chosen so far (``chosen``)."""

    def __init__(self, x, y, lidar, scale, dem):
        (self.x, self.y, self.lidar, self.scale) = (x, y, lidar, scale)
        self.raster = (dem.x0, dem.x1, dem.y0, dem.y1, dem.nxdem, dem.nydem)
        self.step = (x[1] - x[0], y[0] - y[1])
        self.target = self.open = self.chosen = None
        self.tolerance = TOLERANCE_M

    @property
    def area_km2(self):
        return self.lidar.size * (LATTICE_M / 1000.0) ** 2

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


def _read_box(tile, box, path):
    """The inset's :class:`_Box`, or ``None`` when too little of it lies in
    the tile."""
    margin = 1.0e-4
    step = ROCK_MESH._step_degrees(tile, LATTICE_M)
    west = max(box[0] - tile.lon, 0.0) + margin
    east = min(box[2] - tile.lon, 1.0) - margin
    south = max(box[1] - tile.lat, 0.0) + margin
    north = min(box[3] - tile.lat, 1.0) - margin
    (cols, rows) = (int((east - west) / step[0]), int((north - south) / step[1]))
    if min(cols, rows) < 4 * EDGE_EASE_M / LATTICE_M:
        return None
    # read at a third of the lattice and averaged: one return is not ground
    fine = (step[0] / 3, step[1] / 3)
    lidar = ROCK_MESH._lidar_heights(
        [path], west + tile.lon + 0.5 * fine[0],
        north + tile.lat - 0.5 * fine[1], fine, (3 * rows, 3 * cols))
    lidar = lidar.reshape(rows, 3, cols, 3).mean(axis=(1, 3))
    if not numpy.isfinite(lidar).any():
        return None
    return _Box(west + step[0] * (numpy.arange(cols) + 0.5),
                north - step[1] * (numpy.arange(rows) + 0.5), lidar,
                (GEO.lon_to_m(tile.lat + 0.5), GEO.lat_to_m), tile.dem)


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
    return found


def _raster_window(alt_file, box):
    """The working raster on the lattice, and where it is NOT the lidar's:
    a node no lidar within one posting explains was edited on purpose."""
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
    size = tuple(2 * int(numpy.ceil(p / s)) + 1
                 for (p, s) in ((py, box.step[1]), (px, box.step[0])))
    lidar = numpy.where(numpy.isfinite(box.lidar), box.lidar, raster)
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
    edited = binary_dilation(edited | ~numpy.isfinite(box.lidar),
                             iterations=max(size) // 2 + 1)
    return raster, lidar, edited


def _blocks(box, overlap=0):
    """``(core, padded)`` slices over the lattice."""
    (rows, cols) = box.lidar.shape
    for r in range(0, rows, BLOCK):
        for c in range(0, cols, BLOCK):
            core = (slice(r, min(r + BLOCK, rows)), slice(c, min(c + BLOCK, cols)))
            yield core, tuple(
                slice(max(s.start - overlap, 0), min(s.stop + overlap, n))
                for (s, n) in zip(core, (rows, cols), strict=True))


def _drape(box, corners):
    """``(height, face)`` of the triangles ``corners`` ((n, 3, 3): column,
    row, height) at every lattice point; NaN and -1 where none covers it."""
    import shapely

    height = numpy.full(box.lidar.shape, numpy.nan)
    face = numpy.full(box.lidar.shape, -1, dtype=numpy.int64)
    (low, high) = (corners[:, :, :2].min(axis=1), corners[:, :, :2].max(axis=1))

    def one(block):
        (rows, cols) = block[0]
        near = numpy.flatnonzero(
            (high[:, 0] >= cols.start) & (low[:, 0] <= cols.stop)
            & (high[:, 1] >= rows.start) & (low[:, 1] <= rows.stop))
        if not len(near):
            return
        (c, r) = (axis.ravel() for axis in numpy.meshgrid(
            numpy.arange(cols.start, cols.stop),
            numpy.arange(rows.start, rows.stop)))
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
    (c, r) = (col[triangles], row[triangles])
    near = numpy.flatnonzero(
        (c.max(axis=1) >= 0) & (r.max(axis=1) >= 0)
        & (c.min(axis=1) <= len(box.x) - 1) & (r.min(axis=1) <= len(box.y) - 1))
    return numpy.stack((c[near], r[near], height[triangles[near]]),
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


def _between_edges(held, values):
    """Each of ``values`` carried from the rim of ``held`` over the ground
    beside it, every edge within reach weighed by nearness: a bank between
    two edges runs from one to the other.  The nearer edge's value alone
    would jump halfway, and the lattice draws that jump as teeth."""
    from scipy.ndimage import binary_erosion
    from scipy.signal import oaconvolve

    reach = int(numpy.ceil(EASE_M / LATTICE_M)) + 2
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
    from scipy.ndimage import distance_transform_edt

    rim = numpy.zeros(lidar.shape, dtype=bool)
    rim[[0, -1]] = rim[:, [0, -1]] = True
    to_rim = distance_transform_edt(~rim) * LATTICE_M
    ground = lidar
    clear = numpy.ones(lidar.shape, dtype=bool)
    if held.any():
        away = distance_transform_edt(~held) * LATTICE_M
        offset = numpy.where(held, held_z - lidar, 0.0)
        # all of a difference the ease can carry, none of one twice that
        most = EASE_M * EASE_GRADE
        offset *= numpy.clip(2.0 - numpy.abs(offset) / most, 0.0, 1.0)
        (offset, edge) = _between_edges(held, (offset, held_z))
        offset *= numpy.clip(1.0 - (away - LATTICE_M) / EASE_M, 0.0, 1.0)
        # ... and only ever towards the edges' height, never past it
        gap = numpy.where(away <= EASE_M + LATTICE_M, edge - lidar, 0.0)
        ground = lidar + numpy.clip(offset, numpy.minimum(gap, 0.0),
                                    numpy.maximum(gap, 0.0))
        clear = away >= 1.4 * LATTICE_M
    share = numpy.clip(to_rim / EDGE_EASE_M, 0.0, 1.0)
    if edited.any():
        share = numpy.minimum(share, numpy.clip(
            distance_transform_edt(~edited) * LATTICE_M / EASE_M, 0.0, 1.0))
    box.target = numpy.where(held, held_z, raster + share * (ground - raster))
    box.open = clear & ~held & (to_rim >= 3 * LATTICE_M)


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

    target = box.target[padded].ravel()
    is_open = box.open[padded].ravel()
    (rows, cols) = (padded[0].stop - padded[0].start,
                    padded[1].stop - padded[1].start)
    chosen = numpy.zeros((rows, cols), dtype=bool)
    chosen[-padded[0].start % START::START,
           -padded[1].start % START::START] = True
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
    for _round in range(25):
        index = numpy.flatnonzero(chosen)
        mesh = Delaunay(numpy.vstack((lattice[index], fixed_at)))
        z = numpy.concatenate((target[index], fixed[:, 2]))
        face = mesh.find_simplex(lattice)
        frame = mesh.transform[face]
        part = numpy.einsum("nij,nj->ni", frame[:, :2], lattice - frame[:, 2])
        part = numpy.column_stack((part, 1.0 - part.sum(axis=1)))
        miss = numpy.abs((z[mesh.simplices[face]] * part).sum(axis=1) - target)
        miss[~is_open | (face < 0) | ~numpy.isfinite(miss)] = 0.0
        more = _worst_per_face(miss, face, tolerance)
        chosen[more] = True
        if len(more) < 4:
            break
    return chosen.reshape(rows, cols)


def _fit_box(box, lines):
    """Choose the box's points, at the first tolerance that affords them."""
    blocks = list(_blocks(box, OVERLAP))
    most = POINTS_PER_KM2 * max(box.area_km2, MIN_BOX_KM2)
    while True:
        chosen = numpy.zeros(box.lidar.shape, dtype=bool)
        with ThreadPoolExecutor(_workers()) as pool:
            parts = list(pool.map(
                lambda block: _fit_block(box, block[1], lines, box.tolerance),
                blocks))
        for ((core, padded), part) in zip(blocks, parts, strict=True):
            chosen[core] = part[tuple(
                slice(s.start - p.start, s.stop - p.start)
                for (s, p) in zip(core, padded, strict=True))]
        if chosen.sum() <= most:
            box.chosen = chosen
            return
        box.tolerance *= max(1.05, chosen.sum() / most)


def _choose(boxes, alt_file, poly_file, node_path, ele_path):
    """Pick every box's points from the first run's ``.node`` / ``.ele``."""
    nodes = TRI_BIN.read_node(node_path).values
    elements = TRI_BIN.read_ele(ele_path)
    (triangles, attribute) = (elements.triangles - 1, elements.attributes[:, 0])
    (segments, markers) = TRI_IO.read_poly_segments(poly_file)
    # a levelled face stands on what its corners carry, any other on the raster
    levelled = numpy.zeros(len(nodes), dtype=bool)
    levelled[triangles[attribute >= _INTERP_ALT]] = True
    height = numpy.where(levelled, nodes[:, 5], nodes[:, 2])
    for box in boxes:
        (raster, lidar, edited) = _raster_window(alt_file, box)
        (corners, near) = _faces_near(box, nodes[:, :2], height, triangles)
        (held_z, face) = _drape(box, corners)
        held = (face < 0) | (attribute[near][face] != 0)
        held_z = numpy.where(numpy.isfinite(held_z), held_z, raster)
        lines = _held_lines(box, nodes[:, :2], nodes[:, 5], segments, markers)
        (c, r) = (lines[:, 0].round().astype(int),
                  lines[:, 1].round().astype(int))
        fresh = ~held[r, c]
        held_z[r[fresh], c[fresh]] = lines[fresh, 2]
        held[r, c] = True
        _set_target(box, raster, lidar, edited, held, held_z)
        _fit_box(box, lines)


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
        (z, face) = _drape(box, corners)
        miss = numpy.abs(z - box.target)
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
    _choose(boxes, alt_file, poly_file, node_path, ele_path)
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
    UI.vprint(
        1, "   Selected ground: %d lidar point(s) in %d airport box(es), the"
        " open ground within %s m of the lidar (%d of them where the mesh's"
        " own triangles missed it)." % (
            points, len(boxes), " / ".join(sorted(
                {"%.2f" % box.tolerance for box in boxes})), missed))
    return True


def _to_target(box, xy, height, taken):
    """Put every vertex inside ``box`` but the corners of the ``taken``
    triangles on its surface; returns which."""
    (col, row) = box.cells(xy)
    free = ((col >= 0) & (row >= 0) & (col <= len(box.x) - 1)
            & (row <= len(box.y) - 1))
    free[taken.ravel()] = False
    inside = numpy.flatnonzero(free)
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
        inside = _to_target(box, table[:, :2], table[:, 2], taken)
        (col, row) = box.cells(table[inside, :2])
        shade = gaussian_filter(box.target, SHADE_M / LATTICE_M)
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

