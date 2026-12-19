"""An airport's HOME tile (owner RULINGS 2026-12-08h, #2409): the tile of
its reference point, ``load.tiles_of``'s first.  The airport's
one-per-airport user files — hand-set roles, the edited patch, the
custom-patch use choice — are written in the home tile's patch folder,
whichever tile the editor has open; every tile that builds the airport
reads them there (``FNAMES.airport_patch_dirs``).
"""
from __future__ import annotations

import O4_File_Names as FNAMES

__all__ = ["airport_tiles", "home_patch_dir"]


def airport_tiles(icao: str, lat: int, lon: int) -> list[tuple[int, int]]:
    """The tiles of *icao*, the home first, as its build reads them from
    the install tile (lat, lon) reads; ``[(lat, lon)]`` when the pack's
    apt.dat cannot be read (the build cannot build the airport either) or
    the home is no neighbour of (lat, lon) (its readers would not find it)."""
    from .xplane_root import xplane_root_for
    try:
        from auto_patch_v2.airport.load import tiles_of
        xroot = xplane_root_for(lat, lon)
        tiles = [tuple(t) for t in tiles_of(str(icao), xroot)] if xroot else []
    except Exception:                       # noqa: BLE001 — the open tile, as said
        tiles = []
    near = {FNAMES.patch_dir(*t) for t in tiles[:1]} & set(FNAMES.airport_patch_dirs(lat, lon))
    return tiles if near else [(int(lat), int(lon))]


def home_patch_dir(icao: str, lat: int, lon: int) -> str:
    """The patch folder of *icao*'s home tile (:func:`airport_tiles`)."""
    return FNAMES.patch_dir(*airport_tiles(icao, lat, lon)[0])
