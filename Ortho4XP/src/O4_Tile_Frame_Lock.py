"""ONE WRITER OF A TILE'S ELEVATION FRAME AT A TIME, AND NO READER WHILE IT
WRITES (spec §D.2; #2384).

A tile's FRAME is what its DEM is composed from besides the base raster:
the airport insets, the tile-wide overlay, the lidar shoreline and the
approach rings, fetched into ``Elevation_data`` by the tile's own step 1
(``O4_Vector_Map.load_airports_and_prepare_dem``) or, for a neighbour, by
``O4_Vector_Map.ensure_tile_frame``.  Both hold this lock while they
fetch, so whoever arrives first fetches and the other finds the pass
settled.

The auto-patch build of an airport that straddles two tiles composes the
OTHER tile's DEM from disk in its pool worker
(``auto_patch_v2.airport.dem_production.ProductionDem._compose``).  When
both tiles build in one press, that tile's own step 1 may still be
fetching its frame (LFPG, 2026-12-03: tile +48+002's approach rings were
written 06:04-06:12:56 while tile +49+002's LFPG build composed +48+002
from 06:10:35).  That build then solved on a frame the other tile never
meshes, and the other tile's build of the same airport refused every
stage record keyed on it (``planar``: ``dem:tile (48, 2)``) and re-ran
25 minutes of work.  :func:`await_settled` makes the compose wait for a
fetch in progress, so both builds read one frame.

The lock file is ``Elevation_data/<block>/.<tile>.frame.lock`` (the
``.lock`` family the shared-repo guard records as churn, never
contamination), beside the tile's base raster: the block folder is never
created here, and a tile's insets folder is never created for its lock
(an empty one would read as a fetched frame).  A dead holder releases it
(``O4_Download_Manager.hold_flight``).  A region that holds it must not
wait on another tile's lock: two tiles can need each other's frame, so
that wait could cycle.
"""

from __future__ import annotations

import contextlib
import os

import O4_File_Names as FNAMES

__all__ = ["holding", "await_settled"]


def lock_path(lat: int, lon: int) -> str:
    """The frame lock of tile ``(lat, lon)``."""
    return os.path.join(FNAMES.Elevation_dir, FNAMES.round_latlon(lat, lon),
                        ".%s.frame.lock" % FNAMES.hem_latlon(lat, lon))


@contextlib.contextmanager
def holding(lat: int, lon: int, should_stop=None, on_join=None):
    """Run the block as the one writer of the tile's frame; yields False
    when Stop came first (the block must then do nothing).  A tile with
    no elevation folder yet runs the block unlocked (nothing of its frame
    is on disk for a reader to read)."""
    import O4_Download_Manager as DOWNLOADS
    path = lock_path(lat, lon)
    if not os.path.isdir(os.path.dirname(path)):
        yield True
        return
    with DOWNLOADS.hold_flight(path, should_stop, on_join=on_join) as held:
        yield held


def await_settled(lat: int, lon: int, should_stop=None, on_join=None) -> None:
    """Return once no fetch of the tile's frame is in progress (at once,
    writing nothing, when none is).  Never raises: a lock that cannot be
    had is no wait.  ``on_join()`` is called once when there is one."""
    if not os.path.exists(lock_path(lat, lon)):
        return
    try:
        with holding(lat, lon, should_stop, on_join):
            pass
    except Exception:
        pass
