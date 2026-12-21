"""THE LERC DECODER — one implementation, three callers.

LERC-compressed elevation assets (New Zealand's 1 m lidar COGs, the
ArcGIS elevation tile pyramids) must be decoded OUT OF PROCESS: the
``imagecodecs`` LERC decoder and the ``osgeo`` shared libraries abort the
process when both are loaded (a native symbol clash, reproduced on macOS
with the Homebrew GDAL and the imagecodecs wheels).  So the decode never
shares a process with GDAL — but it does share ITS CODE with every
caller, which is what this module is.

It imports ``numpy``, ``tifffile`` and ``imagecodecs`` AT MODULE LEVEL
and imports NO GDAL, deliberately on both counts:

* module level, so PyInstaller's static scan SEES the codecs and the
  frozen bundle carries them (the ``highspy`` precedent: a
  function-level third-party import is invisible to the freeze AND to
  the suite, and the engine shipped without it);
* no GDAL, so importing this module in the child is safe.

Three callers, one code path:

* from source — ``O4_Airport_Elevation_Insets`` spawns
  ``sys.executable <this file> IN OUT``;
* frozen — the same module spawns ``sys.executable --lerc-decode IN
  OUT``, which ``Ortho4XP.py`` dispatches (early, before the heavy
  imports) into :func:`main` here.  Before this the packaged engine had
  NO decoder at all and silently degraded NZ's 1 m DEM to the base tier
  (owner RULINGS 2026-09-12as (3));
* the suite — :func:`decode_tiff` / :func:`decode_blobs` called
  directly.

``IN`` a FILE is the GeoTIFF decode (``OUT`` is a ``.npy``; the
georeferencing tags go to stdout as JSON); a third argument, metres per
pixel, decodes the overview that resolution needs.  ``IN`` a DIRECTORY is the
blob decode: every ``*.lerc`` in it becomes ``OUT/<name>.npy``.
"""
from __future__ import annotations

import json
import os
import sys

import numpy
import imagecodecs
import tifffile

#: The ArcGIS elevation tile grid: 256x256 samples, the service serving a
#: 257x257 array whose last row/column is the neighbour's shared edge.
_TILE = 256

#: What an ArcGIS LERC tile's masked (no-data) samples become.
_TILE_NODATA = -32768.0


def decode_tiff(tiff_path: str, npy_path: str,
                resolution: float | None = None) -> dict:
    """Decode a LERC-compressed GeoTIFF to ``npy_path``.

    ``resolution`` (metres) decodes the coarsest overview that is not
    coarser than it, GDAL's own choice for a warp.  The file may then be
    only the START of a Cloud-Optimized GeoTIFF (its directories, then its
    overviews coarsest first): one too short for that overview writes no
    array and answers ``{"needed_bytes": N}``.

    :returns: ``{"scale": [...], "tiepoint": [...]}`` — the
        ModelPixelScale / ModelTiepoint tags the caller georeferences
        the array with, the scale being the decoded overview's.
    """
    with tifffile.TiffFile(tiff_path) as tif:
        full = tif.pages[0]
        scale = list(full.tags["ModelPixelScaleTag"].value)
        tiepoint = list(full.tags["ModelTiepointTag"].value)
        page = full
        if resolution is not None:
            page = min((candidate for candidate in tif.pages
                        if candidate is full
                        or (candidate.subfiletype == 1        # an overview
                            and scale[0] * full.imagewidth
                            <= resolution * 1.001 * candidate.imagewidth)),
                       key=lambda candidate: candidate.imagewidth)
            needed = max(offset + count for (offset, count) in zip(
                page.dataoffsets, page.databytecounts, strict=True))
            if needed > os.path.getsize(tiff_path):
                return {"needed_bytes": needed}
        numpy.save(npy_path, page.asarray())
        scale[0] *= full.imagewidth / page.imagewidth
        scale[1] *= full.imagelength / page.imagelength
        return {"scale": scale, "tiepoint": tiepoint}


def decode_blob(blob: bytes, tile: bool = True) -> numpy.ndarray:
    """One raw LERC blob as a ``(256, 256)`` float32 array -- or, with
    ``tile=False`` (an ArcGIS ``exportImage`` chunk, ``*.lercimg``), the
    whole decoded array, uncropped."""
    mask = None
    try:
        decoded = imagecodecs.lerc_decode(blob, masks=True)
        if isinstance(decoded, tuple):
            (values, mask) = decoded
        else:
            values = decoded
    except TypeError:
        values = imagecodecs.lerc_decode(blob)
    values = numpy.asarray(values, dtype=numpy.float32)
    values = values.reshape(values.shape[-2], values.shape[-1])
    if mask is not None:
        mask = numpy.asarray(mask, dtype=bool).reshape(values.shape)
        values[~mask] = _TILE_NODATA
    if not tile:
        return values
    # ArcGIS elevation tiles carry a one-sample shared edge (257x257 for
    # a 256 grid): crop to the tile proper.
    return values[:_TILE, :_TILE]


def decode_blobs(blob_directory: str, npy_directory: str) -> int:
    """Decode every ``*.lerc`` in ``blob_directory`` into ``.npy`` files.

    :returns: how many blobs were decoded.
    """
    decoded = 0
    for name in sorted(os.listdir(blob_directory)):
        if name.endswith(".lerc"):
            (stem, tile) = (name[:-5], True)
        elif name.endswith(".lercimg"):
            # An exportImage chunk: any size, never cropped to a tile.
            (stem, tile) = (name[:-8], False)
        else:
            continue
        with open(os.path.join(blob_directory, name), "rb") as handle:
            blob = handle.read()
        numpy.save(os.path.join(npy_directory, stem + ".npy"),
                   decode_blob(blob, tile=tile))
        decoded += 1
    return decoded


def main(argv) -> int:
    """``[--lerc-decode] IN OUT [METRES]`` — the file / directory kind of ``IN``
    picks the decode; the GeoTIFF decode reports its tags as JSON, on
    stdout AND beside the array as ``OUT.tags.json``.

    Two channels because the frozen WINDOWED binary (the Qt app on
    Windows and Linux is console-less, and on those platforms it is also
    the engine — owner RULINGS 2026-09-13a (1)) can be started with
    ``sys.stdout`` set to ``None``, where ``print`` writes nowhere at
    all.  A lost tag line is not an error, it is an empty stdout the
    caller cannot parse — and the caller's handler for that is to SKIP
    the source, which is the silent 1 m-lidar degradation all over
    again.  The sidecar is the channel that cannot go missing; the
    caller deletes it with the array.
    ``[--lerc-decode] --selftest`` answers only "are the codecs here?".
    """
    args = [a for a in argv if a != "--lerc-decode"]
    if args == ["--selftest"]:
        # THE CAPABILITY PROBE (owner RULINGS 2026-09-13b): reaching here
        # means this module imported, which means ``tifffile`` and
        # ``imagecodecs`` imported -- the whole of what "can decode LERC"
        # means for the caller.  A build that cannot exits non-zero on
        # the import and the caller records ``unavailable:`` instead of
        # minting a durable no-coverage negative out of its own
        # inability.  No file, no fixture, no network.
        return 0
    if len(args) not in (2, 3):
        print("usage: --lerc-decode IN OUT [METRES]", file=sys.stderr)
        return 2
    source, destination = args[:2]
    resolution = float(args[2]) if len(args) == 3 else None
    if os.path.isdir(source):
        decode_blobs(source, destination)
    else:
        payload = json.dumps(decode_tiff(source, destination, resolution))
        with open(destination + ".tags.json", "w", newline="\n") as handle:
            handle.write(payload)
        if sys.stdout is not None:
            print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
