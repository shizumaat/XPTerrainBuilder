"""Provider NATIVE tiles KEPT in the elevation data folder (#2394).

The Environment Agency's 1 m lidar composite is rate limited over WCS
(a client over its quota hears HTTP 429 on every GetCoverage for
hours), while the same data is published as 5 km bulk tiles: one zip,
~40 MB, per Ordnance Survey square.  A provider whose ``fetch_mode`` is
``keep`` downloads each tile ONCE into
``Elevation_data/_native_tiles/<CODE>/`` and every later inset, ring
cell or band cell that touches it reads it from there -- no request.

The download is :func:`elevation_access.downloads.download_whole` (the
one whole-file downloader: streaming, progress, one re-GET, one flight
per URL on the computer), one tile at a time per provider for the whole
session (a fetch slot of :func:`tiles_slot_key`).  A tile is used only
when ``validate`` accepts it; a 429 RESTS the provider's tile route for
the run (``rate_limit.rest_route``).
"""

import os

import O4_File_Names as FNAMES

from elevation_access import rate_limit as RATE_LIMIT
from elevation_access.base import TransientFetchError
from elevation_access.downloads import download_whole
from elevation_access.fetch_slots import _held_provider_fetch_slot

__all__ = [
    "KEPT_TILES_DIR",
    "TILES_ROUTE",
    "kept_tile_if_held",
    "obtain_kept_tile",
]

#: The folder under ``Elevation_data`` (the harness ``dem`` scope).
KEPT_TILES_DIR = "_native_tiles"
#: The route name a 429 on a tile download rests.
TILES_ROUTE = "bulk tiles"


def _kept_tile_path(code, file_name):
    """``Elevation_data/_native_tiles/<CODE>/<file_name>``."""
    return os.path.join(FNAMES.Elevation_dir, KEPT_TILES_DIR, str(code),
                        file_name)


def tiles_slot_key(code):
    """The fetch-slot key of a provider's tile downloads: ONE slot."""
    return "%s:tiles" % code


def _usable(path, validate):
    return os.path.isfile(path) and (
        validate is None or validate(path) is None)


def kept_tile_if_held(definition, file_name, validate=None):
    """The kept tile's path when it is on disk and usable, else ``None``
    (asks nothing: what a strategy reads before pricing a download)."""
    path = _kept_tile_path(definition.get("code"), file_name)
    return path if _usable(path, validate) else None


def obtain_kept_tile(definition, url, file_name, validate=None, label="",
                     source_extra=None):
    """The kept tile of ``url`` on disk: its path, downloaded first when
    it is not kept yet; ``None`` when the server answers 404 (no tile
    there).  Raises :class:`TransientFetchError` (a died or rejected
    transfer) and ``rate_limit.ProviderRateLimited`` (a 429, or a route
    resting from one).  ``source_extra`` joins the download's source
    (``byte_range`` / ``inflate``: one member of a remote zip, #2229)."""
    code = definition.get("code")
    path = _kept_tile_path(code, file_name)
    if _usable(path, validate):
        return path
    RATE_LIMIT.raise_if_resting(code, TILES_ROUTE)
    with _held_provider_fetch_slot(tiles_slot_key(code), 1):
        if _usable(path, validate):        # kept while this one queued
            return path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            present = download_whole(
                definition, dict(source_extra or {}, download_url=url,
                                 source_id=file_name),
                path, ("%s %s tile %s" % (label, code, file_name)).strip(),
                validate=validate)
        except TransientFetchError as error:
            if getattr(error, "rate_limited", False):
                raise RATE_LIMIT.rest_route(
                    code, TILES_ROUTE, str(error)) from error
            raise
    return path if present else None
