"""HOW FAR A RETAINING WALL READS ITS GROUND — the numbers the adjacent
ground (``constraints/wall_zone``) and the band set-back (``planar/zones``,
``airport/wall_sides``; #1633 round 3) share, in one place because neither
layer may read the other's."""
from __future__ import annotations

__all__ = ["BEHIND_SHARE", "wall_reach_m", "wall_smear_m", "FILL_SLOT_M",
           "wall_slot", "ON_GROUND"]

#: how deep a strip along a face of a thick retaining wall stands for the
#: wall (``airport/wall_class``, #1600)
FILL_SLOT_M = 1.5

#: how far behind a pavement edge a wall still stands "at" that edge: the
#: share of the wall's own reach (``max(4 h, 20 m)``) — 5 m for a short wall
BEHIND_SHARE = 0.25
#: ``low_side`` of a wall read by ``airport/wall_sides.sides_on_ground``: the ground on either
#: side goes on to its face (``constraints/wall_zone.carried``)
ON_GROUND = "ground"


def wall_reach_m(height_m: float) -> float:
    """How far a wall of ``height_m`` reads ground and pavement."""
    return max(4.0 * float(height_m), 20.0)


def wall_smear_m(height_m: float) -> float:
    """How far a lidar DEM smears its step on either side: the witness's
    ring (``airport/wall_class._retains_its_height``), at least 3 m, the
    wall's height out."""
    return max(3.0, float(height_m))


def wall_slot(walls, grid_m: float):
    """THE WALL'S SLOT (#1934 R3; RULINGS 2026-11-16d, 2026-11-13x (1)):
    the retaining walls' footprints (``Airport.wall_shade``) grown one
    identity-grid step -- where the step between a wall's two levels is
    drawn.  Nothing on one level is welded, dissolved or banded across it
    (``planar/ribbons``, ``planar/overlay.dissolve_sliver_zones``).
    MEASURED KLAX ``Fence_Terminal_1.obj`` (0.5 m
    thick, the apron rim on its upper face, ``big_roads:-1143`` 1 m off):
    the road was welded and dissolved across it to the apron rim, 34.8-35.1 m
    beside 33.6 m.
    ``None`` without walls."""
    if walls is None or walls.is_empty:
        return None
    return walls.buffer(float(grid_m), join_style="mitre", mitre_limit=2.0)
