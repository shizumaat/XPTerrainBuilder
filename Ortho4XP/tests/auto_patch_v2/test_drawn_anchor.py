"""#2405 / #2075: every written body stands on its placement's own anchor
(``airport/drawn_anchor``; owner 2026-12-07T20:08Z: a seat moves an
object vertically only).

A cut gave each body its own anchor and compensated the vertices by the
authored ``(x, z)`` offset there; X-Plane does not place a file the way
that flat-frame offset reads (KMCI: up to 2.4 m off, #2405).  The twin
asserts that a moved body is put back on its placement's point with its
file's ``x, z`` the authored ones and its drawn height kept, that a body
already there is untouched, and (#2075) that a body is then drawn exactly
when its placement is."""
from __future__ import annotations

import dataclasses as _dc
import os
import types

from auto_patch_v2.airport import anchor_rule as _ar
from auto_patch_v2.airport import drawn_anchor as D
from auto_patch_v2.airport import exclusion as X
from auto_patch_v2.airport.placement_file import authored_offset
from auto_patch_v2.airport.placement_record import Body, Split

BOX = ("upper", (-122.21, 47.49, -122.20, 47.50))


def _body(lat, lon, *, pts=(), z=10.0, y0=0.0, lift=0.0, msl=None, seat=None,
          off=None):
    a = _ar.Anchor("generic", lat, lon, y0, "own feet", surface_z=z,
                   offset=off if off is not None else (0.0, y0, 0.0))
    return Body(0, "generic", (0,), a, "o/x__b0.obj", geom_pts=tuple(pts),
                lift_m=lift, msl_z=msl, seat=seat)


def _split(lat, lon, *bodies, heading=30.0):
    return Split(7, "dsf:obj7", "o/x.obj", "/p/o/x.obj", lat, lon, heading,
                 tuple(bodies))


def test_a_body_off_its_placement_point_is_put_back_on_it():
    plat, plon = 47.495, -122.215
    b = _body(47.495, -122.205, y0=1.5, lift=0.5,
              off=authored_offset(47.495, -122.205, 1.5, plat, plon, 30.0))
    counts: dict = {}
    nb = D.at_row(_split(plat, plon, b), lambda la, lo: 12.0, counts).bodies[0]
    assert (nb.anchor.lat, nb.anchor.lon) == (plat, plon)
    # the file's x, z are the authored ones; its y bake is kept
    assert nb.anchor.offset == (0.0, 1.5, 0.0)
    # the height the plan seats its zero at: the ground it read for the old
    # anchor (surface_z 10, not the 12 under the point) + its lift
    assert nb.msl_z == 10.5 and nb.lift_m == 0.0 and nb.anchor.surface_z == 10.5
    # its zero alone seated it: the joins by zero still read it so
    assert nb.zero_row
    assert nb.anchor.reason.endswith(D.REASON)
    assert D._on_row(nb, _split(plat, plon))
    assert counts == {"row_anchor_bodies": 1}


def test_a_row_seated_body_keeps_its_row_height():
    b = _body(47.495, -122.205, msl=99.0, off=(30.0, 0.0, -4.0))
    nb = D.at_row(_split(47.495, -122.215, b), None).bodies[0]
    assert (nb.anchor.lat, nb.anchor.lon) == (47.495, -122.215)
    assert nb.msl_z == 99.0 and nb.anchor.offset == (0.0, 0.0, 0.0)
    assert not nb.zero_row                     # an MSL seat of its own


def test_a_body_the_plan_read_no_ground_for_reads_the_ground_under_it():
    b = _body(47.495, -122.205, z=None, lift=0.5, off=(30.0, 0.0, -4.0))
    nb = D.at_row(_split(47.495, -122.215, b), lambda la, lo: 12.0).bodies[0]
    assert nb.msl_z == 12.5 and nb.zero_row


def test_a_body_on_its_placement_point_is_untouched():
    r = _split(47.495, -122.215, _body(47.495, -122.215), _body(47.495, -122.215))
    assert D.at_row(r, lambda la, lo: 1.0) is r


def test_an_unseated_body_is_left_and_counted():
    r = _split(47.495, -122.215, _body(47.495, -122.2051, z=None, off=(5.0, 0.0, 1.0)))
    counts: dict = {}
    assert D.at_row(r, lambda la, lo: None, counts) is r
    assert counts == {"row_anchor_unread": 1}


def test_a_body_is_drawn_exactly_when_its_placement_is():
    # #2075: a body anchored under a higher pack's box, its placement outside
    b = _body(47.495, -122.205, off=(400.0, 0.0, 0.0))
    nb = D.at_row(_split(47.495, -122.215, b), lambda la, lo: 3.0).bodies[0]
    assert X.excluder_of([BOX], nb.anchor.lon, nb.anchor.lat) is None
    # ...and an excluded placement's body is excluded with it
    b = _body(47.495, -122.215, off=(-400.0, 0.0, 0.0))
    nb = D.at_row(_split(47.495, -122.205, b), lambda la, lo: 3.0).bodies[0]
    assert X.excluder_of([BOX], nb.anchor.lon, nb.anchor.lat) == "upper"


def test_a_tilted_body_keeps_its_drawn_geometry():
    """``R·(v − offset)`` about the anchor: every written vertex keeps its
    height exactly and its plan place to the cosine of the tilt."""
    import numpy as np

    from auto_patch_v2.airport import obj8_split as S
    from auto_patch_v2.geom.place_matrix import xplane_m_per_deg
    grad = (0.02, -0.01)
    seat = types.SimpleNamespace(applied=True, grad=grad)
    plat, plon, hdg = 47.495, -122.215, 30.0
    old_ll = (47.495, -122.205)
    new_ll = (plat, plon)
    b = _body(*old_ll, seat=seat)
    b = _dc.replace(b, anchor=_dc.replace(
        b.anchor, offset=authored_offset(*old_ll, 0.0, plat, plon, hdg)))
    nb = D.at_row(_split(plat, plon, b, heading=hdg), lambda la, lo: 10.0).bodies[0]
    R = S.tilt_matrix(grad)
    ml, mo = xplane_m_per_deg(plat)
    h = np.radians(hdg)

    def world(anchor_ll, row, off, v):
        x, y, z = R @ (np.asarray(v) - np.asarray(off))
        e = x * np.cos(h) - z * np.sin(h)
        n = -(x * np.sin(h) + z * np.cos(h))
        return np.asarray([anchor_ll[1] * mo + e, row + y, anchor_ll[0] * ml + n])
    move = np.hypot((new_ll[1] - old_ll[1]) * mo, (new_ll[0] - old_ll[0]) * ml)
    for v in ((0.0, 0.0, 0.0), (40.0, 3.0, -25.0), (-120.0, 0.5, 60.0)):
        was = world(old_ll, 10.0, b.anchor.offset, v)
        now = world((nb.anchor.lat, nb.anchor.lon), nb.msl_z, nb.anchor.offset, v)
        assert abs(was[1] - now[1]) < 1e-6             # height: exact
        # plan: the cosine of the tilt over the move (here 0.18 m in 754 m)
        assert np.hypot(*(was - now)[[0, 2]]) < 4e-4 * move


def _scenery(tmp_path):
    import O4_DSF_Binary as DSFB
    import O4_World_Pack as WP
    scenery = os.path.join(str(tmp_path), "X-Plane", "Custom Scenery")
    for name, props in (("a upper", [("sim/exclude_obj",
                                      "-122.21/47.49/-122.20/47.50")]),
                        ("b lower", [])):
        path = os.path.join(scenery, name, WP.dsf_relpath(47, -123))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = DSFB.placeholder_bytes(47, -123, "WorldEditor")
        if props:
            data = DSFB.rewrite(data, props=lambda pairs, p=props: pairs + list(p))
        with open(path, "wb") as fh:
            fh.write(data)
    with open(os.path.join(scenery, "scenery_packs.ini"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("I\n1000 Version\nSCENERY\n\nSCENERY_PACK Custom Scenery/a upper/\n"
                 "SCENERY_PACK Custom Scenery/b lower/\n")
    return scenery


def test_a_pack_x_plane_does_not_load_has_nothing_above_it(tmp_path):
    scenery = _scenery(tmp_path)
    with open(os.path.join(scenery, "scenery_packs.ini"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("I\n1000 Version\nSCENERY\n\nSCENERY_PACK Custom Scenery/a upper/\n"
                 "SCENERY_PACK_DISABLED Custom Scenery/b lower/\n")
    assert X.boxes_above(os.path.join(scenery, "b lower"), 47, -123) == []
