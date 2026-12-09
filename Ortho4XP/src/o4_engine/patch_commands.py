"""The patch editor's engine commands (spec patch-editor-20261015 §2,
protocol 1.12): ``patch_list``, ``patch_load``, ``patch_save``,
``patch_revert``; and the custom-patch commands of #1229 / #2179 (owner
RULINGS 2026-10-26c, 2026-11-23d/f): ``custom_patches`` (the map band, the
tile info rows) and ``custom_patch_use`` (how one airport uses its custom
patch: as made or our auto patch; nothing is renamed).

Plain synchronous functions registered in ``o4_engine.jsonl``, like
``failure_report`` (the reads ``patch_list`` / ``patch_load`` /
``patch_staleness`` are answered on its view lane, #2061): they read and write files in
one airport's ``Patches`` folders and nothing else — no build, no download.
The edited patch is ONE per airport (owner RULINGS 2026-12-08h, #2409):
saved in its home tile's folder (``airport_home``) whichever tile is open,
read by every tile of the airport (``O4_Custom_Patch_Use.edited_patches``);
a save or a revert sets the airport's other edited patches aside (renamed,
never deleted).  A
refusal raises ``ValueError`` whose text is the user's sentence (the
transport replies ``ok: false`` with it).

What is reused, never re-spelled: patch file names and manual-patch
detection (``O4_File_Names``, the names the build's ``include_patches`` and
the driver read), the reuse gate's staleness computation
(``auto_patch.driver.auto_patch_stale_inputs``, §1.4), the law's identity
frame (the law table's ``emit.identity``) and the emitter's writing conventions
(``patch_file``).
"""
from __future__ import annotations

import logging
import os
import typing as _t

import O4_Custom_Patch_Use as CUSTOM_USE
import O4_Custom_Patches as CUSTOM
import O4_File_Names as FNAMES

from . import airport_home
from . import patch_file as PF


__all__ = ["patch_list", "patch_load", "patch_staleness", "patch_save",
           "patch_revert",
           "custom_patches", "custom_patch_use", "custom_patch_notice_seen",
           "law_identity"]


def law_identity() -> tuple[float, int]:
    """``(min_distinct_spacing_m, coordinate_dp)`` from the checked-in law
    table — served by ``patch_load`` (the UI's snap radius, §3.3) and the
    precision ``patch_save`` writes lat/lon at; never spelled here."""
    from auto_patch_v2.law.tables import load_default
    identity = load_default().tables.emit.identity
    return float(identity.min_distinct_spacing_m), int(identity.coordinate_dp)


def _tile(tile: str) -> tuple[int, int]:
    parsed = FNAMES.parse_tile_key(tile)
    if parsed is None:
        raise ValueError(f"tile {tile!r} is not a tile name; send it as "
                         f"'+45-123' (latitude then longitude)")
    return parsed


def _patch_dir(tile: str) -> str:
    return FNAMES.patch_dir(*_tile(tile))


def _effective_patch(directory: str, icao: str) -> tuple[str, str] | None:
    """``(source, path)`` of the patch the build applies for *icao*: a
    manual patch (the airport's edited patch first, wherever its home
    keeps it, else the first hand-made one) over the auto patch."""
    from auto_patch import selection as SELECTION
    manual = SELECTION.manual_patch_files_for(directory, icao)
    if manual:
        edited = CUSTOM_USE.edited_patches(directory).get(icao)
        return "manual", edited or os.path.join(directory, manual[0])
    auto = os.path.join(directory, FNAMES.auto_patch_name(icao))
    return ("auto", auto) if os.path.isfile(auto) else None


def patch_list(tile: str) -> dict:
    """ENGINE COMMAND ``patch_list``: the airports with a patch in *tile*'s
    Patches folder, or an edited patch its home keeps for this tile, each
    with the patch the build applies.  A patch with no
    nodes (an airport whose emit came out empty) has no box and is skipped,
    so one empty file never breaks the listing."""
    directory = _patch_dir(tile)
    icaos = sorted({FNAMES.patch_file_icao(f) for f in
                    (os.listdir(directory) if os.path.isdir(directory) else ())
                    if FNAMES.patch_file_icao(f)} | set(CUSTOM_USE.edited_patches(directory)))
    airports = []
    for icao in icaos:
        found = _effective_patch(directory, icao)
        if found is None:
            continue
        source, path = found
        doc = PF.read_patch(path)
        bbox = doc.bbox() if doc.nodes else None
        if bbox is None:
            continue
        airports.append({"icao": icao, "source": source, "path": path,
                         "bbox": bbox, "nodes": len(doc.nodes),
                         "ways": len(doc.ways)})
    return {"airports": airports}


def _staleness(tile: str, icao: str, doc: PF.PatchFile, source: str
               ) -> tuple[bool, list[str]]:
    """(§1.4) Whether today's inputs would build a different patch than the
    one the edit started from, and the stamp names that moved.  A patch
    that recorded no stamps (a hand-made file) is never stale."""
    from auto_patch.build_support import parse_patch_source, read_patch_source
    if source == "auto":
        meta = read_patch_source(doc.path)
    else:
        line = PF.recorded_stamps_line(doc.root_raw)
        meta = parse_patch_source(line) if line else None
    if not meta:
        return False, []
    import O4_Config_Utils as CFG
    import O4_Vector_Map as VMAP
    from auto_patch import driver
    from auto_patch_v2.airport.cifp import (discover_cifp_airports,
                                            xplane_root_from_cifp_path)
    lat, lon = _tile(tile)
    t = CFG.Tile(lat, lon, "")
    t.read_from_config()
    cifp_dir = VMAP.resolve_cifp_dir_for_tile(t)
    xp_root = xplane_root_from_cifp_path(cifp_dir) if cifp_dir else None
    if xp_root is None:
        return True, ["unverifiable: no X-Plane CIFP folder is set, so the "
                      "build inputs cannot be compared"]
    import O4_Imagery_Prefetch as PREFETCH
    stale = driver.auto_patch_stale_inputs(
        meta, doc.path, xp_root, icao, tile=t,
        cifp_file=discover_cifp_airports(cifp_dir).get(icao),
        # #1359: the airport's photos the build stamped, as cached today
        imagery_paths=PREFETCH.cached_airport_imagery(t, icao))
    # #2312: this tile has loaded no elevation, so its elevation stamp can
    # only read "nodem": never what a build stamped.  Not comparable here;
    # the next build's own check, with the elevation loaded, decides it.
    stale = [row for row in stale if row[0] != "o4_dem"]
    return bool(stale), [key for key, _was, _now in stale]


def _effective_doc(tile: str, icao: str) -> tuple[str, PF.PatchFile]:
    found = _effective_patch(_patch_dir(tile), icao)
    if found is None:
        raise ValueError(f"{icao} has no patch in tile {tile}: build this "
                         f"tile first")
    return found[0], PF.read_patch(found[1])


def patch_load(tile: str, icao: str, staleness: bool = True) -> dict:
    """ENGINE COMMAND ``patch_load``: the patch the build applies for
    *icao*, as the §2 document.

    ``staleness=False`` (capability ``patch_view_lane``, #2061) leaves the
    §1.4 check out — ``stale`` reads False and ``stale_pending`` True — so
    the map draws the patch at once: the check reads the airport photos'
    cover, which finds every nearby airport's apt.dat across the install
    (MEASURED on the owner's 1,474 packs: 11-24 s in a fresh engine, the
    whole wait for the first patch).  :func:`patch_staleness` answers it
    on its own."""
    icao = str(icao).upper()
    source, doc = _effective_doc(tile, icao)
    path = doc.path
    if staleness:
        stale, stale_inputs = _staleness(tile, icao, doc, source)
    else:
        stale, stale_inputs = False, []
    spacing, dp = law_identity()
    return {"icao": icao, "source": source, "path": path, "stale": stale,
            "stale_inputs": stale_inputs, "min_distinct_spacing_m": spacing,
            "identity_dp": dp, "header": doc.header, "nodes": doc.nodes,
            "ways": doc.ways, "stale_pending": not staleness}


def patch_staleness(tile: str, icao: str) -> dict:
    """ENGINE COMMAND ``patch_staleness`` (#2061): the §1.4 check
    :func:`patch_load` leaves out under ``staleness=False`` —
    ``{"path", "stale", "stale_inputs"}`` for the patch the build applies
    now (``path`` lets the app drop an answer about another file)."""
    icao = str(icao).upper()
    source, doc = _effective_doc(tile, icao)
    stale, stale_inputs = _staleness(tile, icao, doc, source)
    return {"path": doc.path, "stale": stale, "stale_inputs": stale_inputs}


def _save_target(directory: str, icao: str, base_path: str, home: str) -> str:
    """Where ``patch_save`` writes: back into a hand-made manual patch the
    edit started from, else the airport's ``<ICAO>_edited.patch.osm`` in
    its *home* folder (§1.2; RULINGS 2026-12-08h)."""
    name = os.path.basename(base_path)
    folders = {os.path.realpath(d) for d in CUSTOM_USE.airport_dirs(directory)}
    if os.path.realpath(os.path.dirname(base_path)) not in folders \
            or FNAMES.patch_file_icao(name) != icao:
        raise ValueError(f"{base_path} is not a patch of {icao} in this tile's "
                         f"Patches folder; reload the airport and save again")
    if FNAMES.is_manual_patch_name(name) and name != FNAMES.edited_patch_name(icao):
        return base_path
    return os.path.join(home, FNAMES.edited_patch_name(icao))


def _other_edits(directory: str, icao: str, keep: str | None = None) -> list[str]:
    """The airport's ``<ICAO>_edited.patch.osm`` files in the folders of
    *directory*'s tile and its neighbours, but *keep*."""
    name = FNAMES.edited_patch_name(icao)
    found = [os.path.join(d, name) for d in CUSTOM_USE.airport_dirs(directory)]
    return [p for p in found if os.path.isfile(p) and (
        keep is None or os.path.realpath(p) != os.path.realpath(keep))]


def _set_aside_edits(paths: _t.Iterable[str], why: str) -> list[str]:
    """Set each edited patch (and its ``.axes.json``) aside, named in the
    log; returns the new paths of the patches."""
    out = []
    for path in paths:
        out.append(CUSTOM.set_aside(path))
        if os.path.isfile(path + ".axes.json"):
            CUSTOM.set_aside(path + ".axes.json")
        logging.getLogger(__name__).warning("%s: %s set aside as %s", why, path, out[-1])
    return out


def patch_save(tile: str, icao: str, base_path: str,
               nodes: _t.Sequence[_t.Sequence], ways: _t.Sequence[_t.Mapping]) -> dict:
    """ENGINE COMMAND ``patch_save``: write the edited document as a MANUAL
    patch (atomically), its header re-keyed from *base_path*'s (§1.2).
    Nodes and ways are written in the order given, tags unchanged; nothing
    is merged or moved here."""
    icao = str(icao).upper()
    lat, lon = _tile(tile)
    directory = _patch_dir(tile)
    tiles = airport_home.airport_tiles(icao, lat, lon)
    target = _save_target(directory, icao, base_path, FNAMES.patch_dir(*tiles[0]))
    edited = os.path.basename(target) == FNAMES.edited_patch_name(icao)
    base = PF.read_patch(base_path)
    from auto_patch_v2.emit.graded import z_decimals
    from auto_patch_v2.law.tables import load_default
    _spacing, dp = law_identity()
    header = PF.edited_header(base.root_raw, tiles if edited else None)
    text = PF.render(header, nodes, ways, base.node_tags,
                     base.extras, identity_dp=dp, z_dp=z_decimals(load_default()))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    PF.write_atomic(target, text)
    # one edited patch per airport: an older one on another tile is kept aside
    aside = _set_aside_edits(_other_edits(directory, icao, target),
                             f"{icao}: saved as {target}") if edited else []
    return {"path": target, "nodes": len(nodes), "ways": len(ways),
            **({"set_aside": aside} if aside else {})}


def patch_revert(tile: str, icao: str) -> dict:
    """ENGINE COMMAND ``patch_revert``: rename the airport's
    ``<ICAO>_edited.patch.osm`` — on every tile of it — to ``….disabled``
    (never deleted; a name already taken gets ``.2``, ``.3`` …) so the
    next build of each tile applies the auto patch again."""
    icao = str(icao).upper()
    directory = _patch_dir(tile)
    applied = CUSTOM_USE.edited_patches(directory).get(icao)
    if applied is None:
        raise ValueError(f"{icao} has no edited patch in tile {tile} to "
                         f"revert; a hand-made patch is renamed by hand")
    rest = _other_edits(directory, icao, applied)
    aside = _set_aside_edits([applied, *rest], f"{icao}: reverted to its auto patch")
    return {"disabled_path": aside[0], **({"set_aside": aside[1:]} if aside[1:] else {})}


def custom_patches() -> dict:
    """ENGINE COMMAND ``custom_patches``: every tile of the data root with a
    custom patch, ``{"tiles": [{"lat", "lon", "files", "notices",
    "airports"}]}`` — the map's band, the tile info's "Custom patch" rows
    (#1229; ``airports``: one picker row per airport, capability
    ``custom_patch_use``, ``O4_Custom_Patches.airport_uses``) and the
    once-per-patch elevation notice (#2179, capability
    ``custom_patch_notice``)."""
    return {"tiles": CUSTOM.custom_patch_tiles()}


def custom_patch_use(tile: str, icao: str, use: str) -> dict:
    """ENGINE COMMAND ``custom_patch_use`` (#2179, RULINGS 2026-11-23d/f,
    capability ``custom_patch_use``): *icao* in *tile* uses its custom
    patch *use* — ``"as_made"``, ``"auto_patch"`` or ``"default"`` (as
    made) — from the next build on.  Replies the airport's picker row
    (``O4_Custom_Patches.airport_uses``).  An airport with no custom patch
    in the tile, or an unknown mode, is refused with the user's
    sentence."""
    lat, lon = _tile(tile)
    return CUSTOM.set_use(lat, lon, str(icao), str(use))


def custom_patch_notice_seen(tile: str, file: str) -> dict:
    """ENGINE COMMAND ``custom_patch_notice_seen`` (#2179): the user
    answered *file*'s elevation notice; it is not shown again until the
    file changes."""
    lat, lon = _tile(tile)
    CUSTOM.notice_seen(lat, lon, file)
    return {"tile": FNAMES.short_latlon(lat, lon), "file": file}
