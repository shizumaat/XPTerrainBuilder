"""SAVE PACKAGE (#2014): one or several tiles → one ``.xptb`` file anyone
can share however they like, and whose install leaves nothing to download
but imagery.

A package is a ``tar.xz`` holding ``manifest.json``, ``ATTRIBUTION.txt``,
the tiles' downloaded data (:mod:`.inputs`) and its airports' generated
decks and road bridges, so an install places them without running the
generator (#2140, :mod:`.generated`).  The manifest names the
tiles, the airports each grades with the pack each was built against,
every source with its terms (``patch_library.terms``, owner Q319: a held
source refuses the save, a non-commercial one marks the whole package),
the engine and the COMPATIBILITY KEY, every member's sha256, size and
time, and the creator's optional title, name, notes and link (so a
commercial developer can brand it).  Paths of the creator's machine are
replaced by tokens (:mod:`.paths`) and a member that still names one is
refused.  The members are written with fixed owners, modes and times, so
two saves of the same data are the same bytes.

THE COMPATIBILITY KEY.  Data has no engine code in it, so a package does
not expire with an engine release the way a tile bundle (``xptb-1``)
does; what decides whether this engine can use the data is the SCHEMA of
each cache it carries (an OSM layer cache whose ``o4_tag_schema`` the
engine no longer reads is downloaded again; so is a superseded inset
stamp).  :func:`_schemas` lists them; the key is the format and those
schemas, and an install refuses a package whose schemas this engine does
not read.

xz preset 9 (:data:`XZ_PRESET`): on +30+031 the data is 21.1 MB at 9
against 23.3 MB at 6 in the same 7 s (it is mostly compressed already).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tarfile
import time

import O4_File_Names as FNAMES

from . import PACKAGE_FORMAT, PACKAGE_SUFFIX, BundleRefused, inputs
from . import estimate as _estimate
from . import export as _export
from . import generated as _generated
from . import key as _key
from . import kinds as _kinds
from . import pack_dev as _dev
from . import paths as _paths
from . import progress as _progress

__all__ = ["XZ_PRESET", "BRANDING", "key_parts", "package_name",
           "branding", "destination_path", "write", "save_package", "airports_of"]

#: xz preset of a package (module doc: measured).
XZ_PRESET = 9

#: The creator's optional manifest fields, and their longest length.
BRANDING = {"title": 120, "creator": 120, "notes": 2000, "url": 300}


def _schemas(tile) -> dict:
    """``{name: schema}`` of the caches this engine reads for ``tile``:
    each OSM layer's tag schema and the inset completion stamp's."""
    import O4_Airport_Elevation_Insets as INSETS
    import O4_Vector_Map as VMAP
    out = {"osm:" + spec[0]: spec[4]
           for spec in VMAP.osm_layer_warm_specifications(tile)}
    out["insets"] = INSETS.INSET_COMPLETION_SCHEMA
    out["generated"] = _generated_schema()
    return out


def _generated_schema() -> str:
    """The generated-structure record's schema (#2140, :mod:`.generated`)."""
    from auto_patch_v2.airport.generated_record import SCHEMA
    return SCHEMA


def _generated_members(loaded, chosen) -> list:
    """``[(name, bytes, mtime_ns, tile key)]``: the generated decks and road
    bridges of the package's airports (#2140, :mod:`.generated`) -- the
    chosen ones, or every airport each tile grades."""
    out = []
    for tile in loaded:
        icaos = chosen if chosen is not None else _key.graded_airports(tile)
        key = FNAMES.short_latlon(tile.lat, tile.lon)
        out += [(n, d, t, key) for n, d, t in _generated.members(tile, icaos)
                if not _paths.leftovers(d, (), (os.path.expanduser("~"),))]
    return out


def _custom_airports(lat: int, lon: int) -> list:
    """The ICAOs with the user's own files (a custom patch, hand-set roles
    or seats) in tile (lat, lon)'s patch folder."""
    return sorted({inputs.member_icao(p) for p in inputs.user_files(lat, lon)})


def _tile_airports(tile) -> set:
    """The airports an airport package of ``tile`` may be of: those its
    build grades and those with the user's own files there."""
    return set(_key.airport_signatures(tile)) | set(_custom_airports(tile.lat, tile.lon))


def airports_of(tiles, custom_build_dir: str = "") -> dict:
    """``{"tiles": {tile key: [icao, …]}, "custom": {tile key: [icao, …]},
    "default": icao}``: the airports each tile grades or holds the user's
    own files for — what the export window offers — the ones with the
    user's own files, and the one it opens on (the first with a custom
    patch, else the first offered; ``""`` for none)."""
    out, custom = {}, {}
    for lat, lon in sorted({(int(a), int(b)) for a, b in tiles or ()}):
        tile = _export.load_tile(lat, lon, custom_build_dir)
        key = FNAMES.short_latlon(lat, lon)
        custom[key] = _custom_airports(lat, lon)
        out[key] = sorted(set(_key.graded_airports(tile)) | set(custom[key]))
    first = [i for k in sorted(custom) for i in custom[k]] or [
        i for k in sorted(out) for i in out[k]]
    return {"tiles": out, "custom": custom, "default": first[0] if first else ""}


def key_parts(tiles) -> dict:
    """The compatibility key's parts for loaded ``tiles``."""
    merged: dict = {}
    for tile in tiles:
        merged.update(_schemas(tile))
    return {"format": PACKAGE_FORMAT, "schemas": dict(sorted(merged.items()))}


def package_name(keys) -> str:
    """``XPTerrainBuilder_<tile>.xptb``, or ``…_<first>_<n>tiles.xptb``."""
    keys = sorted(keys)
    tail = keys[0] if len(keys) == 1 else "%s_%dtiles" % (keys[0], len(keys))
    return "XPTerrainBuilder_" + tail + PACKAGE_SUFFIX


def destination_path(out: str, keys) -> str:
    """``out`` when it names a ``.xptb`` file, else :func:`package_name` in it."""
    if out.lower().endswith(PACKAGE_SUFFIX):
        return out
    return os.path.join(out, package_name(keys))


def branding(fields: dict) -> dict:
    """The :data:`BRANDING` fields of ``fields``, trimmed."""
    return {name: str(fields.get(name) or "").strip()[:limit]
            for name, limit in BRANDING.items()}


def _tif_sources(paths) -> list:
    """The providers of every carried elevation raster with a sidecar or
    a provider-coded name (rings, bands, overlays, insets)."""
    return _export._provider_sources(
        [p for p in paths if p.lower().endswith((".tif", ".tiff"))])


def _sources(loaded, members) -> tuple:
    """``(sources with terms, licence)`` of the package (the gate)."""
    found: dict = {}
    for tile in loaded:
        for source in _export.sources(tile):
            found.setdefault((source["kind"], source["provider"]), source)
    for source in _tif_sources(path for _n, path in members):
        found.setdefault((source["kind"], source["provider"]), source)
    return _export.gate([found[k] for k in sorted(found)])


def _member_bytes(name: str, path: str, change, airports=None) -> bytes:
    with open(path, "rb") as handle:
        data = handle.read()
    if airports is not None and name.endswith(inputs.INSET_INDEX):
        doc = json.loads(data.decode("utf-8"))
        data = (json.dumps({k: v for k, v in doc.items()
                            if str(k).upper() in airports}, indent=2,
                           sort_keys=True) + "\n").encode("utf-8")
    return _paths.transform_file_bytes(name, data, change)


def _with_objects(tile, graded: dict) -> dict:
    """Each airport row with its pack author's ``objects`` choice
    (:mod:`.pack_dev`, RULINGS 2026-11-11m (3)) when there is one: a
    recipient whose pack matches leaves those objects alone."""
    for icao, row in graded.items():
        if row.get("custom"):
            mode = _dev.objects_mode(_key.pack_root(tile, icao))
            if mode:
                graded[icao] = dict(row, objects=mode)
    return graded


def _tile_entry(tile, names, airports=None) -> dict:
    graded = _key.airport_signatures(tile)
    if airports is not None:
        graded = {icao: graded.get(icao) or {"pack": "", "custom": False, "signature": ""}
                  for icao in sorted(airports & _tile_airports(tile))}
    graded = _with_objects(tile, graded)
    return {"tile": FNAMES.short_latlon(tile.lat, tile.lon),
            "airports": graded,
            "data_snapshot": _export._snapshot(tile),
            "files": len(names)}


def _attribution(manifest: dict) -> bytes:
    from patch_library import terms as _terms
    title = manifest.get("title") or "XPTerrainBuilder package"
    lines = ["%s — tiles %s" % (title, ", ".join(
        t["tile"] for t in manifest["tiles"]))]
    if manifest.get("creator"):
        lines.append("Made by " + manifest["creator"])
    lines += ["", "This package holds map and elevation data from:"]
    lines += [_terms.source_line(s) for s in manifest["sources"]]
    lines += ["", manifest.get("warning")
              or _terms.statement(manifest["licence"], "package"), ""]
    return "\n".join(lines).encode("utf-8")


def _collect(loaded, airports=None, kind=_kinds.TILE) -> tuple:
    """``(members, per-tile names)``: ``[(name, path, tile key)]`` once
    each (neighbour rasters are shared by adjacent tiles)."""
    members, seen, per_tile = [], set(), {}
    for tile in loaded:
        key = FNAMES.short_latlon(tile.lat, tile.lon)
        names = inputs.files(tile.lat, tile.lon, airports, kind)
        if kind != _kinds.PATCH and not any(n.startswith("data/OSM_data/") for n, _p in names):
            raise BundleRefused(
                "Tile %s has no downloaded map data on this computer; build "
                "it first, then save its package." % key)
        per_tile[key] = [n for n, _p in names]
        for name, path in names:
            if name not in seen:
                seen.add(name)
                members.append((name, path, key))
    if kind == _kinds.PATCH and not members:
        raise BundleRefused("%s has no custom patch or edits to export; choose "
                            "Exact match instead." % ", ".join(sorted(airports)))
    return sorted(members), per_tile


def _airport_tiles(loaded, airports) -> list:
    """The loaded tiles that grade or hold one of ``airports`` (all
    without)."""
    if airports is None:
        return loaded
    keep = [t for t in loaded if _tile_airports(t) & airports]
    if not keep:
        raise BundleRefused("None of the chosen tiles grades %s."
                            % ", ".join(sorted(airports)))
    return keep


def _still_needs(loaded, airports, kind) -> tuple:
    """``(still_needs, estimate)`` the manifest records (:mod:`.estimate`)."""
    rows = [_estimate.kind_figures(t.lat, t.lon, airports, kind) for t in loaded]
    total = _estimate.sum_rows(rows)
    return total["still_needs"], {k: total[k] for k in (
        "build_seconds", "build_low", "build_high", "download_bytes", "download_seconds")}


def write(out_path: str, manifest: dict, blobs: dict) -> str:
    """Write the package file: the manifest, the attribution and the
    members ``blobs`` (``{name: bytes}``), fixed metadata, atomically —
    reporting each written byte to this thread's reporter
    (:mod:`.progress`, #2407).  A failed or cancelled write leaves no
    ``.tmp`` behind.

    :raises BundleRefused: the manifest would name the home folder, the
        user cancelled, or the finished file could not be given its name."""
    manifest_bytes = (json.dumps(manifest, indent=1, sort_keys=True)
                      + "\n").encode("utf-8")
    if _paths.leftovers(manifest_bytes, (), (os.path.expanduser("~"),)):
        raise BundleRefused("the manifest would name your home folder; the "
                            "package was not saved")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    temporary = out_path + ".tmp"
    try:
        _write_tar(temporary, manifest_bytes, _attribution(manifest), blobs)
        _rename(temporary, out_path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temporary)
        raise
    return out_path


def _write_tar(temporary: str, manifest_bytes: bytes, attribution: bytes,
               blobs: dict) -> None:
    report = _progress.current()
    members = [("manifest.json", manifest_bytes), ("ATTRIBUTION.txt", attribution)]
    members += [(name, blobs[name]) for name in sorted(blobs)]
    total, done = sum(len(data) for _n, data in members), 0

    def wrote(count: int, index: int) -> None:
        nonlocal done
        done += count
        report.report(_progress.WRITING, done, total, index, len(members))

    report.report(_progress.WRITING, 0, total, 0, len(members), force=True)
    with tarfile.open(temporary, "w:xz", preset=XZ_PRESET) as tar:
        for index, (name, data) in enumerate(members, 1):
            tar.addfile(_export._info(name, len(data)), _progress.Counted(
                data, lambda count, i=index: wrote(count, i)))


#: A finished package's rename is tried this many times, this far apart:
#: a cloud-synced folder's file provider (Dropbox, iCloud) may refuse it
#: for a moment while it uploads the file (#2407).
RENAME_TRIES = 5
RENAME_WAIT_S = 1.0


def _rename(temporary: str, out_path: str) -> None:
    """``os.replace`` with :data:`RENAME_TRIES`; the last refusal is the
    user's sentence with the cause and what to do."""
    for attempt in range(RENAME_TRIES):
        try:
            os.replace(temporary, out_path)
            return
        except OSError as error:
            if attempt + 1 == RENAME_TRIES:
                raise BundleRefused(
                    "The package was written but could not be named %s in %s "
                    "(%s). Nothing was saved. Try again, or save it to a "
                    "folder that is not synced by Dropbox or iCloud."
                    % (os.path.basename(out_path), os.path.dirname(out_path),
                       error.strerror or error)) from error
            time.sleep(RENAME_WAIT_S)


def _into_pack_path(tiles, airports, custom_build_dir: str = "") -> str:
    """Export's "Save into this airport's pack folder" (RULINGS
    2026-11-11m (3)): ``<pack>/XPTerrainBuilder/<ICAO>.xptb`` of the one
    airport chosen.

    :raises BundleRefused: not one airport, or its pack is not a Custom
        Scenery pack of the user's."""
    chosen = sorted({str(a).upper() for a in airports or ()})
    if len(chosen) != 1:
        raise BundleRefused("Choose the one airport whose pack the package "
                            "is saved into.")
    for lat, lon in sorted({(int(a), int(b)) for a, b in tiles or ()}):
        root = _key.pack_root(_export.load_tile(lat, lon, custom_build_dir), chosen[0])
        if root:
            return _dev.package_path(root, chosen[0])
    raise BundleRefused("%s is not served by a Custom Scenery pack of yours; "
                        "save the package elsewhere." % chosen[0])


def save_package(tiles, out: str, custom_build_dir: str = "",
                 airports=None, kind=None, into_pack: bool = False,
                 **fields) -> dict:
    """ENGINE COMMAND ``package_save``: write the package of ``tiles``
    (``[(lat, lon)]``) to ``out`` (a ``.xptb`` path, or a folder it is
    written into under :func:`package_name`).  ``airports`` (ICAOs)
    makes an AIRPORT package (:mod:`.inputs`): only those airports'
    data and own files, and only the tiles that grade or hold them;
    ``kind`` (:mod:`.kinds`: ``"exact"``, the default with ``airports``,
    ``"patch"``, or ``"tile"``, the default without) what it holds.
    ``into_pack``: ``out`` is ignored and the package is saved into the
    airport's own pack folder (:func:`_into_pack_path`), where every
    installation that has the pack applies it as its tiles build
    (``pack_shipped``); a personal package is saved there too, with the
    same ``warning``, which its manifest carries and every installation's
    "Using …" notice repeats (owner 2026-11-12).  ``fields``: the
    optional :data:`BRANDING` fields.

    :returns: ``{"path", "bytes", "data_bytes", "key", "files", "tiles",
        "noncommercial", "personal", "warning", "seconds"}`` — ``personal``
        when a source's terms do not allow sharing it: the package is
        written all the same (the user's own store, a backup) and
        ``warning`` says it is for personal, non-commercial use (owner
        2026-11-12; both apps show it on export).
    :raises BundleRefused: no tile, a tile with no downloaded data, or a
        member that would carry a local path.
    """
    import O4_Config_Utils as CFG
    import O4_Version
    t0 = time.time()
    pairs_in = sorted({(int(a), int(b)) for a, b in tiles or ()})
    if not pairs_in:
        raise BundleRefused("Choose at least one tile to save in a package.")
    chosen = ({str(a).upper() for a in airports} if airports else None)
    try:
        kind = _kinds.resolve(kind, chosen)
    except ValueError as error:
        raise BundleRefused(str(error)) from error
    if into_pack:
        if kind == _kinds.TILE:
            raise BundleRefused("A package saved into a pack is one airport's: "
                                "choose Exact match or Airport patch only.")
        out = _into_pack_path(pairs_in, chosen, custom_build_dir)
    if kind == _kinds.TILE:
        chosen = None
    loaded = _airport_tiles([_export.load_tile(lat, lon, custom_build_dir)
                             for lat, lon in pairs_in], chosen)
    members, per_tile = _collect(loaded, chosen, kind)
    by_key = dict(zip(sorted(per_tile, key=FNAMES.parse_tile_key), loaded, strict=True))
    found, licence = _sources(loaded, [(n, p) for n, p, _k in members])
    home = os.path.expanduser("~")
    files, blobs = {}, {}
    report, read = _progress.current(), 0
    total = sum(os.path.getsize(path) for _n, path, _k in members)
    for index, (name, path, tile_key) in enumerate(members, 1):
        read += os.path.getsize(path)
        report.report(_progress.READING, read, total, index, len(members))
        tile = by_key[tile_key]
        pairs = _paths.roots(tile, CFG.custom_scenery_dir, _key.xplane_root(tile))
        data = _member_bytes(name, path,
                             lambda t, p=pairs: _paths.tokenise_text(t, p), chosen)
        if name.endswith((".json", ".osm")):
            left = _paths.leftovers(data, pairs, (home,))
            if left:
                raise BundleRefused("%s would carry a local path (%s); the "
                                    "package was not saved" % (name, left[0]))
        blobs[name] = data
        files[name] = {"bytes": len(data), "tile": tile_key,
                       "sha256": hashlib.sha256(data).hexdigest(),
                       "mtime_ns": os.stat(path).st_mtime_ns}
    for name, data, mtime_ns, tile_key in _generated_members(loaded, chosen):
        blobs[name] = data
        files[name] = {"bytes": len(data), "tile": tile_key,
                       "sha256": hashlib.sha256(data).hexdigest(), "mtime_ns": mtime_ns}
    parts = key_parts(loaded)
    needs, estimate = _still_needs(loaded, chosen, kind)
    manifest = {"format": PACKAGE_FORMAT, **branding(fields),
                "kind": kind, "still_needs": needs, "estimate": estimate,
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "engine_version": getattr(O4_Version, "version", ""),
                "key": _key.bundle_key(parts), "key_parts": parts,
                "airports_only": sorted(chosen) if chosen else None,
                "tiles": [_tile_entry(by_key[k], per_tile[k], chosen)
                          for k in sorted(per_tile)],
                "sources": found, "licence": licence,
                **_export.licence_marks(found),
                "imagery": "not included", "files": files,
                "data_bytes": sum(f["bytes"] for f in files.values())}
    out_path = write(destination_path(out, per_tile), manifest, blobs)
    return {"path": out_path, "bytes": os.path.getsize(out_path),
            "data_bytes": manifest["data_bytes"], "key": manifest["key"],
            "kind": kind, "files": len(files), "tiles": sorted(per_tile),
            "noncommercial": manifest["noncommercial"],
            "personal": manifest["personal"], "warning": manifest["warning"],
            "seconds": round(time.time() - t0, 1)}
