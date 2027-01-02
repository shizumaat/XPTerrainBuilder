"""The object worklist of a tile, and who owns a point of it.

The driver's main process writes one sidecar per tile,
``Patches/<lon lat>/o4_object_anchor_worklist.json``: one entry per
(airport, pack) that places objects near the airport, with the airport's
claim geometry (:func:`worklist_claim_assigner`).  The object stage
(``object_stage.py``) reads it after the mesh.  The seating that used to
live here was retired with v1 and is deleted (2027-01-02).
"""

from __future__ import annotations

import math
import os

# One file per tile, next to the tile's auto-patches.  The driver writes
# it (main process only); this module and tools/reanchor_dsf_objects.py
# read it.
OBJECT_ANCHOR_WORKLIST_FILENAME = "o4_object_anchor_worklist.json"
# 2: one entry per (airport, pack) — object discovery independent of
#    the apt.dat geometry contest (amendment A22, field case LSGL
#    2026-07-23); entries carry a "source" tag.  Readers are
#    version-agnostic (a v1 file is the apt.dat-only subset).
# 3: entries are per (airport, pack) BY CONTAINMENT (round-4 spec R2).
#    A DSF cell carrying two airports' objects now appears once per
#    airport, each entry carrying that airport's "claim" geometry
#    (thresholds hull dilated by object_pads._CLAIM_MARGIN_M) so Phase 2
#    can partition the cell's placements between them.  Under version 2
#    the cell went whole to whichever airport sorted first: on +25+051
#    OTBD owned the entire OTHH Aeroscape pack.  Readers stay
#    version-agnostic — an entry with no "claim" simply claims every
#    placement of its DSF, which IS the version-2 behaviour.
OBJECT_ANCHOR_WORKLIST_VERSION = 3


def object_anchor_worklist_path(tile) -> str:
    """The tile's worklist sidecar path, derived the same way the driver
    derives its auto-patch paths (``FNAMES.patch_dir``)."""
    import O4_File_Names as FNAMES

    return os.path.join(
        FNAMES.patch_dir(
            int(math.floor(tile.lat)), int(math.floor(tile.lon))
        ),
        OBJECT_ANCHOR_WORKLIST_FILENAME,
    )


#: How a point reached its owner (R11-1).  ``assign(..., with_mode=True)``
#: returns one of these beside the icao.  Only ``CLAIM_CONTAINMENT`` says
#: the airport's own claim geometry holds the point; the other two are the
#: never-drop FALLBACKS, correct for object ANCHORING and no licence to
#: rewrite terrain (docs/specs/round11-kmci-flat-claim-spec.md R11-1).
CLAIM_CONTAINMENT = "containment"
CLAIM_SOLE_ENTRY = "sole_entry"
CLAIM_NEAREST = "nearest"


def worklist_claim_assigner(entries):
    """``assign(dsf_path, latitude, longitude) -> icao | None`` — WHICH
    AIRPORT OWNS A POINT (round-4 spec R2).

    An object belongs to the airport whose claim geometry — the
    thresholds hull dilated by ``object_pads._CLAIM_MARGIN_M``, recorded
    per worklist entry by the driver — CONTAINS it.  An object no
    airport claims goes to the nearest airport's entry, so nothing is
    ever dropped for want of an owner.

    The candidate set is scoped PER DSF: only airports that actually
    hold an entry for that DSF can win it, which is what guarantees
    every placement lands in some entry that will be processed.  A DSF
    with a single entry answers that entry for every point (the
    version-2 behaviour, kept exactly), and so does an entry whose
    claim geometry is missing or unusable — a claim nobody can test is
    never a reason to lose objects.

    ``assign(..., with_mode=True)`` returns ``(icao, mode)`` instead —
    the SAME icao, plus HOW it was reached (``CLAIM_CONTAINMENT`` /
    ``CLAIM_SOLE_ENTRY`` / ``CLAIM_NEAREST``, and ``None`` mode with a
    ``None`` icao).  R11-1: a caller that would move TERRAIN on the
    strength of a claim has to know whether the claim was tested or
    merely defaulted to, and only the containment answer is a test.  The
    default call is unchanged in answer AND in cost — the sole-entry
    short-circuit still returns before any geometry is touched, and the
    containment test a mode-asking caller needs is paid only by that
    caller.
    """
    import math as _math

    by_dsf: dict[str, list[tuple]] = {}
    for entry in entries or ():
        dsf_path = entry.get("dsf_path")
        if not dsf_path:
            continue
        claim = entry.get("claim") or {}
        centre = claim.get("centre_lonlat")
        hull = claim.get("hull_lonlat") or ()
        polygon = None
        if len(hull) >= 4:
            try:
                from shapely.geometry import Polygon as _Polygon

                candidate = _Polygon([(float(x), float(y)) for x, y in hull])
                polygon = candidate if candidate.is_valid else None
            except Exception:
                polygon = None
        by_dsf.setdefault(os.path.realpath(dsf_path), []).append(
            (entry.get("icao"), polygon, centre, claim.get("radius_m"))
        )

    def assign(dsf_path: str, latitude: float, longitude: float,
               with_mode: bool = False):
        candidates = by_dsf.get(os.path.realpath(dsf_path or "")) or ()
        if not candidates:
            return (None, None) if with_mode else None
        if len(candidates) == 1 and not with_mode:
            return candidates[0][0]
        containing = []
        for icao, polygon, centre, radius in candidates:
            if polygon is None:
                if centre and radius:
                    scale = max(0.1, _math.cos(_math.radians(latitude)))
                    if _math.hypot(
                        (longitude - centre[0]) * 111320.0 * scale,
                        (latitude - centre[1]) * 111320.0,
                    ) <= float(radius):
                        containing.append((0.0, icao))
                continue
            try:
                from shapely.geometry import Point as _Point

                if polygon.covers(_Point(longitude, latitude)):
                    containing.append((polygon.area, icao))
            except Exception:
                continue
        if containing:
            # Smallest claiming hull wins a genuine overlap: the tighter
            # claim is the more specific one.
            winner = min(containing)[1]
            return (winner, CLAIM_CONTAINMENT) if with_mode else winner
        if with_mode and len(candidates) == 1:
            # The version-2 answer — this DSF's only entry takes the
            # point — reported for what it is: NOT a containment test.
            return (candidates[0][0], CLAIM_SOLE_ENTRY)
        nearest = None
        for icao, _polygon, centre, _radius in candidates:
            if not centre:
                continue
            scale = max(0.1, _math.cos(_math.radians(latitude)))
            distance = _math.hypot(
                (longitude - centre[0]) * 111320.0 * scale,
                (latitude - centre[1]) * 111320.0,
            )
            if nearest is None or (distance, icao) < nearest:
                nearest = (distance, icao)
        winner = nearest[1] if nearest else candidates[0][0]
        return (winner, CLAIM_NEAREST) if with_mode else winner

    return assign


def _mesh_is_newer_than_alt(tile, mesh_path: str) -> bool:
    """O3 ordering guard: is the built mesh at least as new as the tile's
    ``.alt`` elevation raster?

    The mesh is derived from the ``.alt`` written in step 1 (with airport
    elevation insets baked in).  Returns ``True`` when the mesh is newer
    than (or equal to) the newest ``.alt`` for this tile, so the object
    y-bake is sampling the current elevation state.  Returns ``False`` only
    when an ``.alt`` exists and is STRICTLY newer than the mesh (stale mesh
    -- the caller must not sample it).  When no ``.alt`` is found on disk
    (already cleaned up, or a standalone probe), returns ``True`` -- there
    is nothing to be stale against and the mesh is authoritative.
    """
    import glob

    import O4_File_Names as FNAMES

    try:
        mesh_mtime = os.path.getmtime(mesh_path)
    except OSError:
        return True
    # All .alt variants for this tile (plain ``Data<tile>.alt`` plus any
    # ``Data<tile>.<iterate>.alt`` from the densify path).
    # In the tile's rebuild cache, or where a build before RULINGS
    # 2026-11-10d left them.
    stem = "Data" + FNAMES.short_latlon(tile.lat, tile.lon)
    alt_candidates = []
    for folder in {tile.build_dir, FNAMES.rebuild_dir(
            tile.build_dir, tile.lat, tile.lon) or tile.build_dir}:
        tile_stub = os.path.join(folder, stem)
        alt_candidates += [tile_stub + ".alt"] + glob.glob(
            tile_stub + ".*.alt")
    newest_alt_mtime = None
    for alt_path in alt_candidates:
        try:
            alt_mtime = os.path.getmtime(alt_path)
        except OSError:
            continue
        if newest_alt_mtime is None or alt_mtime > newest_alt_mtime:
            newest_alt_mtime = alt_mtime
    if newest_alt_mtime is None:
        return True
    # A one-second slack absorbs filesystem mtime granularity (some FSes
    # store whole seconds); only a genuinely older mesh trips the guard.
    return mesh_mtime >= newest_alt_mtime - 1.0


def _is_protected_scenery_root(pack_root: str) -> bool:
    """True when ``pack_root`` lies inside the base simulator — any path
    with a ``Global Scenery`` or ``Resources`` component (amendment A15).
    Only Custom Scenery packs are ever rebake candidates."""
    components = os.path.normpath(pack_root).split(os.sep)
    return "Global Scenery" in components or "Resources" in components
