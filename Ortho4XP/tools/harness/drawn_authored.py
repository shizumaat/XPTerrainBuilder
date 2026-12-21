"""The drawn gate's AUTHORED-GROUND layer (owner 2026-12-20): does the drawn
ground stand at the heights the pack's file states, moved with its
structures?

A pack that ships its authored ground (``auto_patch_v2.airport.
authored_ground``, schema 2) has every fixed object moved by its structure's
one shift, so the only thing that can float or bury one is the ground.  Each
pad with a height and each floor is read at points :data:`IN_M` inside its
edge (the edge itself is a wall or a step) and at one point in its middle:
the drawn mesh against the stated height plus the shift the build recorded
(the sidecar's ``authored_ground.shifts``).
"""
from __future__ import annotations

import json
import math
import typing as _t

import numpy as np
import shapely

__all__ = ["BAR_M", "IN_M", "authored_layer"]

#: the format's own step (``terrain_contract.STEP_M``): heights this close
#: are one height
BAR_M = 0.05
#: how far inside a shape's edge it is read (m)
IN_M = 2.0
#: at most this many points of one shape
_POINTS = 40


def _frame(lat0: float) -> _t.Callable[[float, float], tuple[float, float]]:
    """Local metres from lon/lat, good over one airport."""
    kx = 111_320.0 * math.cos(math.radians(lat0))
    return lambda lon, lat: (lon * kx, lat * 111_320.0)


def _points(shape) -> np.ndarray:
    p = shape.polygon
    inner = p.buffer(-IN_M)
    mid = p.representative_point()
    if inner.is_empty:
        return np.array([[mid.x, mid.y]])
    ring = shapely.get_coordinates(inner)
    return np.vstack([[mid.x, mid.y], ring[::max(1, len(ring) // _POINTS)]])


def authored_layer(pack_root: str, sidecar: str, mesh_z: _t.Callable[[float, float], float],
                   top: int = 25) -> dict | None:
    """The layer for the pack at ``pack_root`` (``None``: it ships no
    authored ground, no layer).  ``mesh_z(lon, lat)`` the drawn ground."""
    from auto_patch_v2.airport import authored_ground as AG
    path = AG.path_in(pack_root)
    if not path or AG.refused("", pack_root):
        return None
    with open(path, encoding="utf-8") as fh:
        first = json.load(fh)["features"][0]["geometry"]["coordinates"]
    while isinstance(first[0], list):
        first = first[0]
    to_xy = _frame(float(first[1]))
    ground = AG.read(pack_root, to_xy)
    try:
        with open(sidecar, encoding="utf-8") as fh:
            rec = json.load(fh)["authored_ground"]
    except (OSError, ValueError, KeyError):
        return {"verdict": "NOT MEASURED", "why": "the build recorded no shifts"}
    if rec["file"] != ground.sha256:
        return {"verdict": "NOT MEASURED", "why": "the build read another version of the file"}
    sites, n = [], 0
    for s in ground.of("pad", "floor"):
        if not s.z:
            continue
        xy = _points(s)
        want = s.at(xy) + float(rec["shifts"][str(s.structure)])
        ll = xy / np.array(to_xy(1.0, 1.0))
        off = np.array([mesh_z(float(x), float(y)) for x, y in ll]) - want
        n += int(np.isfinite(off).sum())
        if np.isfinite(off).any():
            k = int(np.nanargmax(np.abs(off)))
            if abs(off[k]) > BAR_M:
                sites.append({"shape": f"{s.kind} {s.structure}.{s.n}",
                              "lat": round(float(ll[k][1]), 7), "lon": round(float(ll[k][0]), 7),
                              "want_m": round(float(want[k]), 2), "off_m": round(float(off[k]), 2)})
    sites.sort(key=lambda r: -abs(r["off_m"]))
    return {"verdict": "FAIL" if sites else ("PASS" if n else "NOT MEASURED"), "bar_m": BAR_M,
            "measured": n, "failed": len(sites), "sites": sites[:top]}
