"""#1896 (PAKT, Taquan Air's float docks): A BODY A GROUP'S ZERO WOULD HANG
OVER WATER KEEPS ITS OWN SEAT.

The pack authors one frame for the whole seaplane base: floats and their
deck at y 0 (the water), the shore pad 0..2.6 m and its buildings on top.
The drawn shore stands ~6 m over the sea, so the shore unit took 5.68 and
pulled the float-dock deck (``pakt-taquan-4``, joined by box proximity), its
guide piles (``pakt-taquan-5`` b2, a unit member) and the fittings on the
deck (b3, carried) 6.0-6.5 m over the water while the floats stayed on it.
Water is no ground (R12 amendment 1): ``anchor_rule.hangs_over_water`` is
the witness, read by the unit pass (the group zero's own hold went with
the per-share zero, spec one-seat A2); the §16b census reads no water as
ground either."""
from __future__ import annotations

from auto_patch_v2.airport import placement_census as PC

_SHORE_LON = -131.7000        # east of this is the shore at 6 m


def _surface(dock_islands=True):
    """The drawn mesh: sea at 0.00 west of the shore line, land at 6.0
    east of it; under the docks the mesh keeps ground at the water's level
    (-0.43, no water bit), as PAKT's object-footprint triangles do."""
    def surface(la, lo):
        if lo >= _SHORE_LON:
            return 6.0
        if dock_islands and 55.3574 <= la <= 55.3578:
            return -0.43
        return 0.0

    surface.water = lambda la, lo: lo < _SHORE_LON and not (
        dock_islands and 55.3574 <= la <= 55.3578)
    return surface


def test_the_census_reads_no_water_as_ground():
    """A wharf deck carried at the shore's zero over the sea: its own
    ground is the water, so §16b's float bar does not read it."""
    s = _surface(dock_islands=False)
    wharf = {"new_resource": "objects/wharf__b0.obj", "merged_into": "pad",
             "surface_z": 6.0, "y_zero": 0.3,
             "geom_pts": [(55.3575, -131.7015), (55.3576, -131.7010)]}
    shore = {"new_resource": "objects/shed__b0.obj", "merged_into": "pad",
             "surface_z": 6.0, "y_zero": -2.0,
             "geom_pts": [(55.3575, -131.6990), (55.3576, -131.6985)]}
    c = PC.census_v16b([{"bodies": [wharf, shore]}], s, split_tol_m=0.3)
    assert c["over_water"] == 1 and c["bodies_read"] == 1
    assert c["carried_own_ground_gt"] == 1           # the shed: +2.0 m
    bare = lambda la, lo: s(la, lo)                   # noqa: E731
    c0 = PC.census_v16b([{"bodies": [wharf, shore]}], bare, split_tol_m=0.3)
    assert c0["over_water"] == 0 and c0["carried_own_ground_gt"] == 2
