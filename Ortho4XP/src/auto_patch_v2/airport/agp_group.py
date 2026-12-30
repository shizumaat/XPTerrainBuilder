"""THE AGP GROUP, DERIVED ONCE AT THE PACK STAGE (#2090; spec
``2090-agp-group-groundside-spec.md`` A1-A3; owner 2026-11-14T20:49Z: "The
terminal is connected via the skybridge to concourse A, so must stay with
concourse A as part of the object group").

``planar/free_bridge.attach_free_bridges`` calls :func:`attach_agp_groups`
FIRST, so every reader after it (the bridge stacks' deck joins, the ground
plates, the stage-2 datum, the object stage) reads the one record
``Airport.agp_groups`` (``model/agp_group``):

* MEMBERS: every on-ground (``OBJECT`` / ``OBJECT_MSL``) row whose
  definition is a pack-local ``.agp`` (``agp_ground._Member``);
* JOINS: ``agp_ground.joins`` with V2's certainty; a pair of two members
  that both read as airside (ground point within ``[agp] airside_reach_m``
  of the apt.dat pavement) is never read — the airside is king and two
  airside members never move each other (D2);
* A2 THE PROVISIONAL GOVERNOR: the member whose ground point is nearest the
  apt.dat airside pavement (``deck_stack._Airside``), when that distance is
  within ``airside_reach_m`` and every other member is at least twice as
  far.  None: the group is ``agp_group_unpredicted`` (nothing graded for
  it; the object stage seats it by the fallback rule);
* A3 ``zero_pred``: the DEM at the governor's ground point plus the chain
  step (``AgpGroup.zero_pred``).

Nothing here names a pack, a resource or an airport.
"""
from __future__ import annotations

import typing as _t

from . import agp_ground as _ag
from . import agp_pieces as _ap

__all__ = ["members_of"]


def members_of(airport) -> list:
    """``agp_ground._Member`` per on-ground pack-local ``.agp`` row of the
    airport's DSF objects (lon / lat through the frame), in row order."""
    import os
    frame = getattr(airport, "frame", None)
    pack = getattr(airport, "pack", None)
    root = os.path.realpath(getattr(pack, "pack_root", "") or "") if pack is not None else ""
    if frame is None:
        return []
    to_ll = frame.transformers()[1]
    read: dict[str, "_ap.AgpFile | None"] = {}
    out = []
    for o in getattr(airport, "dsf_objects", ()) or ():
        path = getattr(o, "resolved_path", None)
        if not path or not str(o.path).lower().endswith(".agp") \
                or o.kind not in ("OBJECT", "OBJECT_MSL"):
            continue
        if root and not os.path.realpath(path).startswith(root + os.sep):
            continue                                  # a library .agp: never moved
        if path not in read:
            read[path] = _ap.read_agp(path) if os.path.isfile(path) else None
        agp = read[path]
        if agp is None:
            continue
        lat, lon = to_ll(*o.xy)
        out.append(_ag._Member(_index(o.id), str(o.path), "", agp, float(lon), float(lat),
                               float(o.heading_deg), str(o.id)))
    return out


def _index(oid: str) -> int:
    """The DSF placement ordinal of ``dsf:obj<i>`` (``-1`` otherwise)."""
    from .dsf import TILE_MARK
    t = str(oid).split(TILE_MARK, 1)[0]
    return int(t[7:]) if t.startswith("dsf:obj") and t[7:].isdigit() else -1


def _governor(group: _t.Sequence[int], dist: _t.Sequence[float], reach: float) -> int | None:
    """A2 (module doc): the member nearest the airside, within ``reach``,
    every other member at least twice as far (and further)."""
    k = min(group, key=lambda i: (dist[i], i))
    d = dist[k]
    if not d <= reach:
        return None
    if any(i != k and not (dist[i] >= 2.0 * d and dist[i] > d) for i in group):
        return None
    return k
