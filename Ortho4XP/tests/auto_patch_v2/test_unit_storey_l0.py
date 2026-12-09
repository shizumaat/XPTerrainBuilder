"""Rung L0 (``airport/unit_storey._contact_level``): the contacts along a
face read off a unit's underside map (spec
``docs/specs/underside-height-map-20261125.md``)."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from auto_patch_v2.airport import unit_storey as ust
from auto_patch_v2.geom import underside_map as um
from shapely.geometry import LineString


def _map(t, base, *, composite=True, t_from="airside", unit="unit:0#0",
         key=("dsf:obj1",), h=None):
    """A 20 x 10 m slab's map: stations along its edge, the west half airside."""
    g = um.Layers(0.0, 0.0, 1.0, *(np.zeros((10, 20)) for _ in range(5)))
    plan = np.ones((10, 20), dtype=bool)
    e = np.array([0.5, 5.5, 10.5, 15.5, 19.5, 19.5])
    n = np.array([0.5, 0.5, 0.5, 0.5, 5.0, 9.5])
    hh = np.full(len(e), float(t)) if h is None else np.asarray(h, float)
    air = e < 10.0
    return um.UndersideMap(tuple(key), unit, g, plan, e, n, hh, hh, hh,
                           np.zeros(len(e), int), np.ones(len(e), int), air, (), float(t),
                           t_from, (float(t),), 0.0, True, base=float(base),
                           composite=composite)


def _ll(x, y):
    return (y * 1e-5, x * 1e-5)           # (lat, lon): a metre is 1e-5 deg here


def _airport(maps):
    dem = SimpleNamespace(z_many=lambda x, y: np.full(len(x), 100.0))
    frame = SimpleNamespace(transformers=lambda: (None, _ll))
    rows = sorted({r for m in maps for r in m.key} | {"dsf:obj3"})
    part = SimpleNamespace(units=(SimpleNamespace(
        id="unit:0", members=tuple(SimpleNamespace(id=r, parts=()) for r in rows)),))
    return SimpleNamespace(undersides={m.key: m for m in maps}, frame=frame, dem=dem,
                           partition=part, clusters=())


def test_rung_l0_reads_the_contacts_along_the_face():
    m = _map(0.0, 0.0, h=[0.0, 0.0, 0.0, 0.0, 4.1, 4.1])
    ap = _airport([m])
    face = LineString([(19.5, 0.0), (19.5, 10.0)])
    assert ust._contact_level(ap, 0, face, 0.0, 3.0, 3.0) == 4.1
    assert ust._contact_level(ap, 0, LineString([(0, 20), (5, 20)]), 0.0, 3.0, 3.0) is None
    assert ust._contact_level(ap, 0, face, 4.0, 3.0, 3.0) is None    # all within a storey
