"""Twin for #2120 R2 Part P (spec ``sim-review/2120-R2.md`` §3): a PORTAL IN
A CUT -- a pack frame whose walls stand from a mapped road's floor up to
the cover over its bore, nothing under its zero -- is read by one witness
(``airport/cut_portal``) and its readers: the entrance shade (no pad), the
covered ground's walled mouths (the cut's depth, capped by the solid) and
its seat (its top on the cover beside the cut, ``airport/cut_portal_seat``).

Synthetic: a plane at 300 m with a 20 m-deep cut 80 m wide along the y
axis (a bare-earth DEM of a covered motorway), a bore mapped
``tunnel=yes`` along it, and a frame of walls y 0..20 with a roof at y 20
standing across the cut.  Law values read from the tables."""
from __future__ import annotations

import types

import numpy as np
import pytest
from auto_patch_v2.airport.anchor_rule import datum_of
from auto_patch_v2.airport.cut_portal import CutPortal
from auto_patch_v2.airport.cut_portal_seat import PORTAL_PLATE, portal_seats
from auto_patch_v2.classify.roles import Cell, Classification
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.planar.covered_ground import covered_ground
from shapely.geometry import box

_BORE = {"highway": "motorway", "tunnel": "yes", "lanes": "5", "layer": "-1", "covered": "yes"}


class _CutDem:
    """A plane at 300 m with a cut ``depth`` deep and 80 m wide along y."""

    provenance = {"synthetic": "a cut along the y axis"}

    def __init__(self, depth: float = 20.0):
        self.depth = depth

    def z_many(self, xs, ys):
        xs = np.asarray(xs, dtype=float)
        return np.where(np.abs(xs) < 40.0, 300.0 - self.depth, 300.0)

    def z(self, x, y):
        return float(self.z_many([x], [y])[0])

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def _portal(top=20.0, bottom=0.0):
    return CutPortal("dsf:obj1", "objects/portal.obj", box(-60.0, 25.0, 60.0, 45.0), top,
                     bottom, top + 0.5, (-1,), 280.0, 300.0)


def _mouths(portals, rep_out=None):
    ring = ((-500.0, -25.0), (500.0, -25.0), (500.0, 25.0), (-500.0, 25.0))
    cls = Classification((Cell(1, "runway", "10/28", ring, (), 4, "E", "airside", "runway",
                               {}),), (), {}, ())
    bore = OsmWay(-1, "big_roads", ((0.0, -100.0), (0.0, 100.0)), False, _BORE)
    ap = types.SimpleNamespace(dem=_CutDem(), osm_ways=(bore,))
    xs = np.array([0.0])
    _z, rep = covered_ground(ap, cls, Law.for_airport("ZZZZ"), xs, xs, np.array([280.0]),
                             portals=portals)
    if rep_out is not None:
        rep_out.append(rep)
    return rep.mouth_walls


def test_a_portal_walls_its_mouth_with_the_cuts_depth_capped_by_its_solid():
    assert _mouths(()) == []                       # the control: no wall object, no wall
    walls = _mouths((_portal(),))
    assert len(walls) == 1                          # the mouth it stands at (y = +25)
    ring, depth, path = walls[0]
    assert depth == pytest.approx(20.0) and path == "objects/portal.obj"
    assert max(y for _x, y in ring) > 25.0          # the open cut beyond the mouth
    _r, depth, _p = _mouths((_portal(top=12.0),))[0]
    assert depth == pytest.approx(12.0)             # capped by the portal's own solid


def test_a_walled_mouth_is_published_as_the_portals_claimed_mouth():
    """#2120 R2 item 1: the mouth a portal walls is CLAIMED -- the bore's
    ways and the point its axis meets the walled edge (y = +25)."""
    reps: list = []
    _mouths((_portal(),), reps)
    (ways, (x, y), portal), = reps[0].portal_mouths
    assert ways == (-1,) and portal == "dsf:obj1"
    assert x == pytest.approx(0.0, abs=0.01) and y == pytest.approx(25.0, abs=1.0)
    reps.clear()
    _mouths((), reps)
    assert reps[0].portal_mouths == []


def test_the_seat_stands_the_top_on_the_cover_beside_the_cut():
    p = _portal()
    ap = types.SimpleNamespace(dem=_CutDem(), cut_portals=(p,))
    got = portal_seats(ap, 0.5, 5.0)
    assert len(got) == 1 and got[0].top_y == 20.0
    st = got[0].stations
    assert st and all(abs(x) >= 40.0 for x, _y in st)   # never in the cut
    assert portal_seats(ap, 0.5, 5.0, taken={"dsf:obj1"}) == ()
    m = types.SimpleNamespace(plate_y=20.0, plate_kind=PORTAL_PLATE,
                              plate_stations=((1.0, 2.0),))
    d = datum_of(m)
    assert d is not None and d.y == 20.0 and d.stations == ((1.0, 2.0),)
