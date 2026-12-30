"""#2090 amendment C: the ground at an AGP follower's ground floor — its
plates (``airport/agp_plates``), their pieces (``planar/agp_ground``) and
rows (``constraints/agp_plate``), the bank's toe (``constraints/
fill_bank``), no ground datum on a plate (``solve/design_ground``), a road
on a bank is no mouth (``airport/road_ramp``) and the road under a joined
deck keeps its floor (C3c)."""
from __future__ import annotations

import types

from auto_patch_v2.law import Law

LAW = Law.for_airport("")
GID = "agp:dsf:obj1"


def test_a_road_vertex_on_a_bank_is_no_mouth():
    from auto_patch_v2.airport.road_ramp import _only_agp_ground
    pm = types.SimpleNamespace(
        vertices={1: types.SimpleNamespace(incident_faces=(20, 11)),
                  2: types.SimpleNamespace(incident_faces=(30, 11))},
        faces={20: types.SimpleNamespace(role="graded_strip",
                                         ref=f"agp_ground:{GID}:dsf:obj1:bank#0"),
               30: types.SimpleNamespace(role="graded_strip", ref="zone2:taxi:F"),
               11: types.SimpleNamespace(role="service_road", ref="small_roads:-7")})
    assert _only_agp_ground(pm, LAW, 1) and not _only_agp_ground(pm, LAW, 2)
