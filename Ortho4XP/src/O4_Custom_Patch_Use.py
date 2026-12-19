"""How each airport uses its custom patch: "As made" or "Our auto patch"
(#2179; owner RULINGS 2026-11-23d, 2026-11-23f).

A CUSTOM patch is a manual ``*.patch.osm`` in a tile's
``Patches/<10°>/<1°>/`` folder other than the patch editor's own
``<ICAO>_edited.patch.osm`` (RULINGS 2026-11-18k).  For 1.0 each airport
that has one uses it one of two ways:

* :data:`AS_MADE` (the default, 23f): the patch is meshed unchanged, on the
  elevation it was made for (``O4_Custom_Patch_Ground`` leaves the
  airport's own insets out when that is the base raster), and the
  airport's pack is used unmodified (18k);
* :data:`AUTO_PATCH`: the custom file stays where it is but is NOT a patch
  of this build -- the airport is auto-patched on our high-resolution
  elevation like any other.

The choice is per airport, stored in ``Patches/<10°>/<1°>/
custom_patch_use.json`` = ``{ICAO: mode}`` (an airport not listed takes
:data:`DEFAULT`) of the airport's HOME tile (owner RULINGS 2026-12-08h,
#2409: one per airport, so both tiles of a straddler decide alike); a
reader handed a tile's patch folder reads the records of the folder and
its eight neighbours' (:func:`airport_dirs`; one airport in two records:
the newer record's mode).

THE EDITED PATCH (``<ICAO>_edited.patch.osm``) is one per airport too, in
its home tile's folder: a tile applies its own folder's, and a
neighbour folder's whose airport tiles (:func:`patch_tiles`, stamped by
the editor) name the tile; two of one airport: the newest file is
applied, the other named (:func:`edited_patch_conflicts`) and kept.
:func:`applied_manual_files` lists such a file by its absolute path.  THIS module is the one place
that says which manual patch files a build applies
(:func:`applied_manual_files`): the mesh's ``include_patches``, the
selector's manual set, the admission test, the object stage and the
elevation choice all ask it, so they cannot disagree.  The file is never
renamed (the old "Use auto patch" rename is retired).

Imported by build steps (in the patch code key): standard library only,
no wording beyond the mode names.
"""

from __future__ import annotations

import json
import os
import re

import O4_File_Names as FNAMES

__all__ = ["AS_MADE", "AUTO_PATCH", "MODES", "DEFAULT", "RECORD",
           "read", "set_use", "use_of", "custom_files", "as_made_files", "uses",
           "applied_manual_files", "airport_dirs",
           "edited_patches", "edited_patch_conflicts", "AIRPORT_TILES_ATTR",
           "folder_record"]

#: The patch unchanged, on the elevation it was made for.
AS_MADE = "as_made"
#: Our auto patch on the high-resolution elevation; the file is kept.
AUTO_PATCH = "auto_patch"
MODES = (AS_MADE, AUTO_PATCH)
#: An installed custom patch is used as made (owner RULINGS 2026-11-23f).
DEFAULT = AS_MADE
#: The per-airport record, in the tile's Patches folder.
RECORD = "custom_patch_use.json"


def airport_dirs(patch_dir: str) -> list[str]:
    """*patch_dir* first, then the other folders an airport built on its
    tile may keep its one-per-airport files in
    (``FNAMES.airport_patch_dirs``); *patch_dir* alone when it is no
    tile's own folder."""
    tile = FNAMES.patch_dir_tile(patch_dir)
    if tile is None:
        return [patch_dir]
    own = os.path.normpath(patch_dir)
    return [patch_dir] + [d for d in FNAMES.airport_patch_dirs(*tile)
                          if os.path.normpath(d) != own]


def folder_record(patch_dir: str) -> dict:
    """``{ICAO: mode}`` of *patch_dir*'s own record alone."""
    return _read_one(os.path.join(patch_dir, RECORD))


def _read_one(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k).upper(): v for (k, v) in data.items() if v in MODES}


def _when(path: str) -> tuple:
    try:
        return (os.stat(path).st_mtime_ns, path)
    except OSError:
        return (0, path)


def read(patch_dir: str) -> dict:
    """``{ICAO: mode}`` of the airports with a choice of their own, in the
    records of :func:`airport_dirs` (an airport two records name
    differently: the newer record's; an unreadable record or an unknown
    mode counts as no choice)."""
    chosen: dict = {}
    for directory in airport_dirs(patch_dir):
        path = os.path.join(directory, RECORD)
        record = _read_one(path)
        when = _when(path) if record else None
        for icao, mode in record.items():
            if icao not in chosen or when > chosen[icao][0]:
                chosen[icao] = (when, mode)
    return {icao: mode for icao, (_when_, mode) in sorted(chosen.items())}


def _write(patch_dir: str, record: dict) -> None:
    """Write *record* atomically (none left: the file is removed)."""
    path = os.path.join(patch_dir, RECORD)
    if not record:
        if os.path.isfile(path):
            os.remove(path)
        return
    os.makedirs(patch_dir, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="") as handle:
        json.dump(record, handle, sort_keys=True)
    os.replace(temporary, path)


def set_use(patch_dir: str, icao: str, mode: str, others=()) -> dict:
    """Give *icao* the mode *mode* (``"default"`` removes its own choice)
    in the record of its home folder *patch_dir*; returns the record
    written.  Its entry in the records of *others* (its other tiles'
    folders, an older engine's) is removed: one choice per airport.

    :raises ValueError: for a mode that is not one of :data:`MODES` (the
        user's sentence)."""
    icao = str(icao).strip().upper()
    if mode not in MODES + ("default",) or not icao:
        raise ValueError("a custom patch is used %s, not %r"
                         % (" or ".join(repr(m) for m in MODES), mode))
    record = folder_record(patch_dir)
    if mode == "default":
        record.pop(icao, None)
    else:
        record[icao] = mode
    os.makedirs(patch_dir, exist_ok=True)
    _write(patch_dir, record)
    home = os.path.normpath(patch_dir)
    for directory in dict.fromkeys(others):
        other = folder_record(directory)
        if os.path.normpath(directory) != home and icao in other:
            other.pop(icao)
            _write(directory, other)
    return record


def use_of(patch_dir: str, icao: str) -> tuple[str, bool]:
    """``(mode, chosen)`` for *icao*: its own choice (``chosen`` True), else
    :data:`DEFAULT`."""
    own = read(patch_dir).get(str(icao).upper())
    return (own, True) if own else (DEFAULT, False)


def _manual_names(patch_dir: str) -> list[str]:
    try:
        names = os.listdir(patch_dir)
    except OSError:
        return []
    return sorted(n for n in names if FNAMES.is_manual_patch_name(n)
                  and os.path.isfile(os.path.join(patch_dir, n)))


def _is_custom(name: str) -> bool:
    icao = FNAMES.patch_file_icao(name)
    return bool(icao) and os.path.basename(name) != FNAMES.edited_patch_name(icao)


#: The editor's stamp of the airport's tiles on the edited patch
#: (``lat,lon;lat,lon``, the home first); then the stamps the patch the
#: edit started from carried (``o4_dsf_tiles``: every tile the airport's
#: solve read).
AIRPORT_TILES_ATTR = "o4_airport_tiles"
_TILES_ATTRS = (AIRPORT_TILES_ATTR, "o4_edited_from_dsf_tiles", "o4_dsf_tiles")
_ROOT_RE = re.compile(r"<osm\b([^>]*)>", re.S)
_ATTR_RE = re.compile(r"([\w:.-]+)\s*=\s*(['\"])(.*?)\2", re.S)
#: ``{path: ((mtime_ns, size), tiles)}``
_TILES_MEMO: dict = {}


def _parse_tiles(text: str) -> set:
    out = set()
    for item in text.split(";"):
        try:
            lat, lon = item.split(",")
            out.add((int(lat), int(lon)))
        except ValueError:
            continue
    return out


def patch_tiles(path: str) -> set:
    """The tiles of the airport a patch file stamps (:data:`_TILES_ATTRS`,
    the first present), as ``{(lat, lon)}``; empty for none (a hand-made
    file) or a file that cannot be read."""
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
        held = _TILES_MEMO.get(path)
        if held is not None and held[0] == stamp:
            return held[1]
        with open(path, encoding="utf-8", errors="replace") as handle:
            head = handle.read(65536)
    except OSError:
        return set()
    root = _ROOT_RE.search(head)
    attrs = dict((m.group(1), m.group(3)) for m in _ATTR_RE.finditer(
        root.group(1))) if root else {}
    tiles = next((_parse_tiles(attrs[a]) for a in _TILES_ATTRS if attrs.get(a)), set())
    _TILES_MEMO[path] = (stamp, tiles)
    return tiles


def _edited_candidates(patch_dir: str) -> dict:
    """``{ICAO: [path]}``: the edited patches the tile of *patch_dir*
    sees — its own folder's, and a neighbour folder's whose airport tiles
    name the tile."""
    tile = FNAMES.patch_dir_tile(patch_dir)
    out: dict = {}
    for directory in airport_dirs(patch_dir):
        own = directory == patch_dir
        for name in _manual_names(directory):
            icao = FNAMES.patch_file_icao(name)
            if name != FNAMES.edited_patch_name(icao):
                continue
            path = os.path.join(directory, name)
            if own or (tile is not None and tile in patch_tiles(path)):
                out.setdefault(icao, []).append(path)
    return out


def _newest_first(paths: list) -> list:
    return sorted(paths, key=_when, reverse=True)


def edited_patches(patch_dir: str) -> dict:
    """``{ICAO: path}`` of the edited patch the tile of *patch_dir*
    applies for each airport: the newest it sees (module doc)."""
    return {icao: _newest_first(paths)[0]
            for icao, paths in sorted(_edited_candidates(patch_dir).items())}


def edited_patch_conflicts(patch_dir: str) -> list[str]:
    """One sentence per edited patch the tile sees but does not apply: a
    newer edited patch of the same airport is used (both are kept)."""
    out = []
    for icao, paths in sorted(_edited_candidates(patch_dir).items()):
        kept, *dropped = _newest_first(paths)
        out += ["%s: two edited patches; the newer %s is used, %s is kept "
                "but not applied" % (icao, kept, path) for path in dropped]
    return out


def custom_files(patch_dir: str) -> dict:
    """``{ICAO: [file names]}`` of every custom patch in *patch_dir*,
    whichever way it is used."""
    out: dict = {}
    for name in _manual_names(patch_dir):
        if _is_custom(name):
            out.setdefault(FNAMES.patch_file_icao(name), []).append(name)
    return out


def as_made_files(patch_dir: str) -> dict:
    """``{ICAO: [file names]}`` of the custom patches used :data:`AS_MADE`
    -- the airports whose pack is used unmodified (RULINGS 2026-11-18k)
    and whose ground is the elevation the patch was made for."""
    record = read(patch_dir)
    return {icao: files for (icao, files) in custom_files(patch_dir).items()
            if record.get(icao, DEFAULT) == AS_MADE}


def uses(patch_dir: str) -> dict:
    """``{ICAO: (mode, chosen)}`` for every airport with a custom patch in
    *patch_dir*."""
    record = read(patch_dir)
    return {icao: ((record[icao], True) if icao in record
                   else (DEFAULT, False))
            for icao in custom_files(patch_dir)}


def applied_manual_files(patch_dir: str) -> list[str]:
    """The manual patch files the build APPLIES, sorted by file name:
    every custom patch in *patch_dir* but one whose airport uses
    :data:`AUTO_PATCH`, and each airport's edited patch
    (:func:`edited_patches`) — by name when it lies in *patch_dir*, else
    by its absolute path (its home tile's folder)."""
    record = read(patch_dir)
    names = [name for name in _manual_names(patch_dir)
             if _is_custom(name) and record.get(
                 FNAMES.patch_file_icao(name)) != AUTO_PATCH]
    own = os.path.normpath(patch_dir)
    names += [os.path.basename(path) if os.path.normpath(os.path.dirname(path)) == own
              else os.path.abspath(path) for path in edited_patches(patch_dir).values()]
    return sorted(names, key=lambda n: (os.path.basename(n), n))
