"""Stereo surface-model blunders in the BASE-TERRAIN layers (#2411).

The #2280 rule (:mod:`elevation_access.surface_model_refusal`) judged a
stereo surface model only where it bakes as an AIRPORT inset.  The same
provider also reaches the tile through the base-terrain layers -- the
coastline band, the tile-wide overlay and the approach rings, all baked by
:func:`O4_Elevation_Level.bake_overlay_layer_into_alt_dem` -- and there it
was never judged.  On +59-002 (Shetland) ArcticDEM's quality-masked 2 m
strips carry cloud blunders its bitmask does not flag: sheets of 900 to
1,400 m over the sea west of the mainland, a 400 m cap on a 245 m hill and
an 80 m block on 40 m ground; the bake laid them into the mesh as the
spires and coastline spikes of the owner's read.

THE RULE.  Before a layer bakes, every member raster served by a provider
that declares ``stereo_surface_model=True`` is judged by THE SAME rule as
an inset (inland water, and blunders against the current surface's local
envelope -- a real cliff is inside its own envelope); the refused pixels
become nodata in a judged copy, so the layer beneath (base, band, coarser
ring) models them.  The copy and the layer's VRT are DERIVED files in the
tile's tmp directory; the shared cache is never rewritten.  A layer with no
stereo member, or one the rule refuses nothing of, bakes from its own path
byte for byte.
"""
from __future__ import annotations

import os
import types
import xml.etree.ElementTree as ElementTree

import numpy

from elevation_access.gdal_support import gdal
from elevation_access.surface_model_refusal import refuse_surface_model_cells

__all__ = ["judged_layer_path"]


def _member_paths(layer_path):
    """The source rasters of ``layer_path`` (a VRT's members, or itself)."""
    dataset = gdal.Open(layer_path)
    if dataset is None:
        return []
    files = [name for name in (dataset.GetFileList() or [])
             if not name.lower().endswith(".vrt")]
    dataset = None
    return files or [layer_path]


def _posts(dataset, tile_lat, tile_lon):
    """The member's pixel-centre extent, tile-relative, as the inset rule
    reads it (``x0``..``x1`` west to east, ``y0``..``y1`` south to north)."""
    (west, dx, _r1, north, _r2, dy) = dataset.GetGeoTransform()
    (columns, rows) = (dataset.RasterXSize, dataset.RasterYSize)
    x0 = west + 0.5 * dx - tile_lon
    y1 = north + 0.5 * dy - tile_lat
    return (x0, x0 + (columns - 1) * dx, y1 + (rows - 1) * dy, y1)


def _judge_member(path, out_path, surface, tile_origin, water,
                  metres_per_degree):
    """Write ``path`` judged to ``out_path``; its record, or ``None`` when
    the rule refuses nothing (no copy is written then)."""
    dataset = gdal.Open(path)
    if dataset is None:
        return None
    band = dataset.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    nodata = -32768.0 if nodata is None else float(nodata)
    values = band.ReadAsArray().astype(numpy.float32)
    (x0, x1, y0, y1) = _posts(dataset, *tile_origin)
    member = types.SimpleNamespace(alt_dem=values, nodata=nodata,
                                   x0=x0, x1=x1, y0=y0, y1=y1)
    record = refuse_surface_model_cells(member, surface, water,
                                        metres_per_degree)
    if record is None:
        return None
    memory = gdal.GetDriverByName("MEM").CreateCopy("", dataset)
    out_band = memory.GetRasterBand(1)
    out_band.SetNoDataValue(nodata)
    out_band.WriteArray(values)
    written = gdal.GetDriverByName("GTiff").CreateCopy(
        out_path, memory, options=["COMPRESS=DEFLATE", "PREDICTOR=3"])
    del written                      # closed before the VRT reads it
    memory = None
    return record


def _rewritten_vrt(layer_path, judged, out_path):
    """A copy of the VRT ``layer_path`` whose members named in ``judged``
    (absolute source path -> judged copy) read the judged copies; the
    others keep their own files."""
    tree = ElementTree.parse(layer_path)
    folder = os.path.dirname(os.path.abspath(layer_path))
    for element in tree.iter("SourceFilename"):
        name = element.text or ""
        if element.get("relativeToVRT") == "1":
            name = os.path.join(folder, name)
        name = os.path.normpath(os.path.abspath(name))
        # every member by its absolute path: the copy lives elsewhere
        element.text = judged.get(name, name)
        element.set("relativeToVRT", "0")
    tree.write(out_path)
    return out_path


def judged_layer_path(layer_path, surface, tile_origin, water,
                      metres_per_degree, is_stereo, out_dir):
    """The path to bake for ``layer_path`` under THE RULE, and the records.

    ``surface`` is the working DEM the layer bakes over (the envelope's
    reference); ``tile_origin`` is ``(lat, lon)``; ``water`` the tile's
    inland water (tile-relative, or None); ``metres_per_degree`` is
    ``(east, north)``; ``is_stereo(member_path)`` says whether a member
    comes from a stereo surface model; judged copies go to ``out_dir``.
    Returns ``(path, {member basename: record})`` -- ``layer_path`` itself
    and ``{}`` when nothing was refused."""
    members = [path for path in _member_paths(layer_path) if is_stereo(path)]
    if not members:
        return layer_path, {}
    os.makedirs(out_dir, exist_ok=True)
    judged = {}
    records = {}
    for path in members:
        out_path = os.path.join(out_dir, os.path.basename(path))
        record = _judge_member(path, out_path, surface, tile_origin, water,
                               metres_per_degree)
        if record is not None:
            judged[os.path.normpath(os.path.abspath(path))] = out_path
            records[os.path.basename(path)] = record
    if not judged:
        return layer_path, {}
    if not layer_path.lower().endswith(".vrt"):
        return next(iter(judged.values())), records
    out_path = os.path.join(out_dir, os.path.basename(layer_path))
    return _rewritten_vrt(layer_path, judged, out_path), records
