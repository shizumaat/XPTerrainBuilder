"""EXPORT LIBRARY BUNDLE (#1699 phase 1): a built tile → one bundle file.

The tile must be exactly what its last build left (every step-reuse
record current, ``O4_Step_Reuse.stale_reason``) and built with the
default mesh settings (owner Q301).  The bundle is a ``tar.xz`` holding
``manifest.json`` (the match key and its parts, the step records, every
file's sha256, the sources and each one's terms), ``ATTRIBUTION.txt`` and
the files :mod:`.contents` names, every local path tokenised
(:mod:`.paths`).  Each source carries its terms from the patch library's
licence gate (``patch_library.terms``, owner Q319, the one
implementation): a non-commercial source marks the whole bundle
non-commercial, and a held source (terms that do not allow sharing)
marks it PERSONAL — written, with a warning for personal,
non-commercial use (owner 2026-11-12, :func:`licence_marks`).  The members are
written with fixed owners, modes and times, so two exports of the same
tile are the same bytes.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import time

from . import FORMAT, LEGACY_SUFFIX, BundleRefused, contents
from . import key as _key
from . import landing as _landing
from . import paths as _paths

__all__ = ["BUNDLE_SUFFIX", "XZ_PRESET", "export_tile", "sources", "gate",
           "licence_marks", "load_tile"]

#: A tile bundle's file name ends so.
BUNDLE_SUFFIX = LEGACY_SUFFIX

#: xz preset: 6 (the default) is a fifth smaller than 1 on a mesh.
XZ_PRESET = 6

_STEP_NOUNS = {"vector": "vector data", "mesh": "mesh", "masks": "water masks"}


def _bundle_name(lat: int, lon: int) -> str:
    import O4_File_Names as FNAMES
    return "XPTerrainBuilder_%s%s" % (FNAMES.short_latlon(lat, lon),
                                     BUNDLE_SUFFIX)


def load_tile(lat: int, lon: int, custom_build_dir: str = ""):
    """The tile as a build reads it: its config over the global one."""
    import O4_Config_Utils as CFG
    tile = CFG.Tile(int(lat), int(lon), custom_build_dir or "")
    tile.read_from_config()
    return tile


def _require_current(tile) -> None:
    import O4_Step_Reuse as REUSE
    for step in REUSE.REUSABLE_STEPS:
        why = REUSE.stale_reason(tile, step)
        if why is not None:
            raise BundleRefused(
                "The tile's %s is not what its last build left (%s). Build "
                "the tile again, then export it." % (_STEP_NOUNS[step], why))


def _inset_providers(path: str) -> list:
    """The elevation providers one cached inset holds: the provider that
    DELIVERED it, from its sidecar (``<stem>.json``), and the surround or
    fill layers assembled into it.  The file name carries the ladder's
    ROOT code (``_usgs3dep.tif``), not the rung that delivered: KPDX's
    inset is Oregon DOGAMI lidar under a ``_usgs3dep`` name.  Only a
    raster with no readable sidecar is named by its file name."""
    try:
        with open(os.path.splitext(path)[0] + ".json",
                  encoding="utf-8") as handle:
            meta = json.load(handle)
    except (OSError, ValueError):
        meta = None
    if not isinstance(meta, dict) or not meta.get("provider"):
        stem = os.path.splitext(os.path.basename(path))[0]
        return [stem.rsplit("_", 1)[1].upper()] if "_" in stem else []
    layers = [meta.get("surround") or {}] + list(
        (meta.get("fills") or {}).get("layers") or ())
    codes = [meta["provider"]] + [layer.get("provider") for layer in layers
                                  if isinstance(layer, dict)]
    return [str(code).upper() for code in codes if code]


def _provider_sources(inset_paths) -> list:
    """The elevation providers of the cached insets, with their licences
    (``Providers/Elevation/<CODE>.elv``)."""
    import O4_Airport_Elevation_Insets as INSETS
    definitions = {code.upper(): definition for code, definition
                   in INSETS.initialize_elevation_providers_dict().items()}
    found = {}
    for path in inset_paths:
        for code in _inset_providers(path):
            definition = definitions.get(code) or {}
            found[code] = {"kind": "elevation", "provider": code,
                           "licence": definition.get("license", ""),
                           "credit": definition.get("attribution", "")}
    return [found[c] for c in sorted(found)]


def sources(tile, icao: str = "") -> list:
    """The OpenStreetMap, base elevation and inset providers a build of
    ``tile`` read, each with its licence and credit — with ``icao``, only
    that airport's insets (an airport entry, ``patch_library.entry``)."""
    import O4_Airport_Elevation_Insets as INSETS
    base = str(getattr(tile, "base_elevation_source", "") or "auto")
    insets = INSETS.list_cached_inset_dems(tile.lat, tile.lon)
    if icao:
        insets = [p for p in insets
                  if os.path.basename(p).upper().startswith(icao.upper() + "_")]
    return ([{"kind": "osm", "provider": "OpenStreetMap",
              "licence": "ODbL-1.0",
              "credit": "© OpenStreetMap contributors"},
             {"kind": "elevation", "provider": "base:" + base,
              "licence": "see the base elevation source", "credit": ""}]
            + _provider_sources(insets) + _geology_source(tile))


def _geology_source(tile) -> list:
    """The geologic map, when the tile's cliffs asked it."""
    import O4_Cliff_Geology as GEOLOGY
    if not os.path.isfile(GEOLOGY.names_path(tile)):
        return []
    return [{"kind": "geology", "provider": "Macrostrat",
             "licence": "CC-BY-4.0", "credit": GEOLOGY.CREDIT}]


def _month(paths) -> str:
    times = [os.path.getmtime(p) for p in paths if os.path.isfile(p)]
    return time.strftime("%Y-%m", time.gmtime(max(times))) if times else ""


def _snapshot(tile) -> dict:
    import O4_Airport_Elevation_Insets as INSETS
    import O4_File_Names as FNAMES
    folder = FNAMES.osm_dir(tile.lat, tile.lon)
    osm = [os.path.join(folder, n) for n in os.listdir(folder)] \
        if os.path.isdir(folder) else []
    return {"osm": _month(osm),
            "elevation": _month(INSETS.list_cached_inset_dems(tile.lat,
                                                               tile.lon))}


def _attribution(manifest: dict) -> bytes:
    from patch_library import terms as _terms
    lines = ["Tile %s — XPTerrainBuilder tile bundle %s" % (
        manifest["tile"], manifest["key"]), "",
        "This bundle holds a terrain mesh and airport surfaces derived from:"]
    lines += [_terms.source_line(s) for s in manifest["sources"]]
    lines += ["", manifest.get("warning")
              or _terms.statement(manifest["licence"], "bundle"), ""]
    return "\n".join(lines).encode("utf-8")


def gate(found: list) -> tuple:
    """``(sources, licence)``: ``found`` each with its terms
    (``patch_library.terms``) and the licence they make — the licence
    gate a bundle and a package both pass.  A source the library holds
    (its terms do not allow sharing it) is written ``personal`` and
    non-commercial, never refused (owner 2026-11-12: a package of the
    user's own tiles is theirs; exporting it warns, :func:`licence_marks`).
    """
    from patch_library import client as _client
    from patch_library import terms as _terms
    licences = _client.licences()
    found = _terms.annotate(found, licences)
    held = dict(_terms.held(found, licences))
    found = [dict(s, personal=True, noncommercial=True, why=held[s["provider"]])
             if s.get("provider") in held else s for s in found]
    return found, _terms.entry_licence(found)


def licence_marks(found: list) -> dict:
    """``{"noncommercial", "personal", "warning"}`` of a manifest with
    these (gated) sources — the manifest and the export's reply carry
    them; ``warning`` is ``patch_library.terms.personal_warning``."""
    from patch_library import terms as _terms
    return {"noncommercial": any(s.get("noncommercial") for s in found),
            "personal": any(s.get("personal") for s in found),
            "warning": _terms.personal_warning(found)}


def _sources_with_terms(tile) -> tuple:
    """:func:`gate` over the tile's :func:`sources`."""
    return gate(sources(tile))


def _info(name: str, size: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = size, 0, 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def _sha_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _records(tile, change) -> dict:
    import O4_Step_Reuse as REUSE
    return {step: _paths._walk_strings(REUSE.committed_entry(tile, step), change)
            for step in REUSE.REUSABLE_STEPS}


def _write_tar(temporary: str, manifest_bytes: bytes, attribution: bytes,
               members: list, files: dict) -> None:
    with tarfile.open(temporary, "w:xz", preset=XZ_PRESET) as tar:
        for name, data in (("manifest.json", manifest_bytes),
                           ("ATTRIBUTION.txt", attribution)):
            tar.addfile(_info(name, len(data)), io.BytesIO(data))
        for name, data, path in members:
            if data is not None:
                tar.addfile(_info(name, len(data)), io.BytesIO(data))
            else:
                with open(path, "rb") as handle:
                    tar.addfile(_info(name, files[name]["bytes"]), handle)


def export_tile(lat: int, lon: int, out_dir: str,
                custom_build_dir: str = "") -> dict:
    """ENGINE COMMAND ``library_export_bundle``: write the tile's bundle
    into ``out_dir``.

    :returns: ``{"path", "bytes", "key", "files", "seconds", "personal",
        "warning"}``
    :raises BundleRefused: the tile is not current, not built with the
        default mesh settings, or a file would carry a local path.
    """
    import O4_Config_Utils as CFG
    t0 = time.time()
    tile = load_tile(lat, lon, custom_build_dir)
    _require_current(tile)
    found, licence = _sources_with_terms(tile)
    deviations = _key.profile_deviations(_key.mesh_profile(tile))
    if deviations:
        raise BundleRefused(
            "Tile bundles are made only for the default mesh settings; this "
            "tile was built with other values for: " + ", ".join(deviations))
    parts = _key.key_parts(tile)
    pairs = _paths.roots(tile, CFG.custom_scenery_dir, _key.xplane_root(tile))

    def change(text: str) -> str:
        return _paths.tokenise_text(text, pairs)

    members, files = [], {}
    import O4_DSF_Data_Inputs as DSFDATA
    data = DSFDATA.to_bytes(DSFDATA.compute(tile), _key.bundle_key(parts))
    name = "build/" + os.path.basename(DSFDATA.path(tile))
    members.append((name, data, None))
    files[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    for name, path in contents.files(tile):
        if contents.forbidden(name):
            raise BundleRefused("%s may not go into a bundle" % name)
        if name.endswith((".json", ".osm")):
            with open(path, "rb") as handle:
                data = _paths.transform_file_bytes(name, handle.read(), change)
            members.append((name, data, None))
            files[name] = {"bytes": len(data),
                           "sha256": hashlib.sha256(data).hexdigest()}
        else:
            members.append((name, None, path))
            files[name] = {"bytes": os.path.getsize(path),
                           "sha256": _sha_file(path)}
    import O4_Version
    manifest = {"format": FORMAT, "tile": parts["tile"],
                "key": _key.bundle_key(parts), "key_parts": parts,
                "airports": _key.airport_signatures(tile),
                "data_snapshot": _snapshot(tile), "sources": found,
                "licence": licence, **licence_marks(found),
                "engine_version": getattr(O4_Version, "version", ""),
                "records": _records(tile, change), "files": files}
    manifest_bytes = (json.dumps(manifest, indent=1, sort_keys=True)
                      + "\n").encode("utf-8")
    home = os.path.expanduser("~")
    for name, data in [("manifest.json", manifest_bytes)] + [
            (n, d) for n, d, _p in members if d is not None]:
        left = _paths.leftovers(data, pairs, (home,))
        if left:
            raise BundleRefused("%s would carry a local path (%s); not "
                                "exported" % (name, left[0]))
    out_path = os.path.join(out_dir, _bundle_name(lat, lon))
    temporary = _landing.scratch_path(out_path)
    try:
        _write_tar(temporary, manifest_bytes, _attribution(manifest), members, files)
    except BaseException:
        _landing.discard(temporary)
        raise
    _landing.land(temporary, out_path)
    return {"path": out_path, "bytes": os.path.getsize(out_path),
            "key": manifest["key"], "files": len(members),
            "personal": manifest["personal"], "warning": manifest["warning"],
            "seconds": round(time.time() - t0, 1)}
