"""THE GROUND AT A FOLLOWER'S GROUND FLOOR: ITS PLATES (#2090 C1; spec
``2090-agp-group-groundside-spec.md`` C1 and amendment C; owner
2026-11-14T20:41Z "all the parking garages and central terminal are seated
too low burying the bottom floor of the garages").

At the pack stage, once a group's datum is predicted (``airport/agp_group``),
every FOLLOWER's up-facing static floors standing within ``[agp]
ground_band_m`` of its datum (``agp_ground._connector_floors(band=)``, read
through the pack's floor cache, ``airport/agp_floors``) are its GROUND
FLOORS.  Each connected part of their plan is a PLATE: its level is ``L =
zero_pred + y - deck_flush_m``, ``y`` the floors' plan-area median height;
a part under ``floor_min_area_m2`` or whose median ``|L - DEM|`` exceeds
``plate_max_off_m`` is listed, not built — the DEM gate reads only an inset
that is credible lidar (#2116 R2 G2, ``law/inset_class``); on a coarse DEM
the plate is built on the pack's evidence and listed ``agp_plate_unchecked``.
The gate yields to a SEATED plate (owner RULINGS 2026-11-18j): where the
member's own contact FEET (``agp_ground.member_feet``, within the ground band
of the datum the group's lawful lift set, 14m (3)) stand on the part, its
level is the seated group's, not a lidar-free guess — it is built at that
seat however far it stands off the lidar and listed ``agp_plate_seated``;
the ground meets the objects and the planar banks carry it back to the DEM;
the rest of the member's footprint is a flat pad at its seat
(``airport/agp_foot_pads``).
``AgpGroup.plates`` carries them;
the planar stage grades them (``planar/agp_ground``) and the rows hold the
ground at the floor (``constraints/agp_level``).

Nothing here names a pack, a resource or an airport.
"""
from __future__ import annotations

import math

import numpy as np

from ..geom.place_matrix import xplane_m_per_deg

__all__ = []


def _frame_tris(tris: np.ndarray, lat0: float, lon0: float, crs: str) -> np.ndarray:
    """``(k, 3, 3)`` local east / north / y triangles in the frame's x / y."""
    from pyproj import Transformer

    ml, mo = xplane_m_per_deg(lat0)
    fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    x, y = fwd.transform(lon0 + tris[:, :, 0] / mo, lat0 + tris[:, :, 1] / ml)
    return np.stack([np.asarray(x, float), np.asarray(y, float), tris[:, :, 2]], axis=2)


def _floor_plan(m, lat0: float, lon0: float, memo: dict, agp, airport):
    """A zero-argument reader of member ``m``'s whole floor plan ``(k, 3,
    2)`` in the frame (every up-facing floor at any height), read once."""
    from .agp_ground import _connector_floors
    got: list = []

    def read() -> np.ndarray:
        if not got:
            loc = _connector_floors(m, lat0, lon0, memo, agp, band=math.inf)
            got.append(_frame_tris(loc, lat0, lon0, airport.frame.crs)[:, :, :2]
                       if loc.shape[0] else np.zeros((0, 3, 2)))
        return got[0]
    return read
