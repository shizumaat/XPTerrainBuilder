"""Survey of the packages installed in X-Plane's Custom Scenery folder.

What OTHER scenery already covers a tile is a question every front end
asks — the map draws it, the tile inspector names it — so the answer
lives engine-side, toolkit-free, and is consumed in-process by the Qt UI
exactly as the macOS application consumes its own scanner
(``Sources/SceneryKit/InstallationScanner.swift``).  This is that
scanner reduced to what a map and a tile inspector actually draw:
coverage, kind, status, and the pack's own airports.

Cheap by construction — one directory listing per pack plus one walk of
its ``Earth nav data`` tree; nothing is opened except a pack's own
``apt.dat``, which airport packs keep to a handful of rows.  Ortho4XP's
own installed tiles are NOT packs here: they are the front end's built
squares already, and drawing them twice is what the exclusions below
prevent.

``Global Airports`` is skipped outright: it is Laminar's, it covers the
whole globe, and its 35 000 airports are what
:mod:`O4_Airport_Index` already serves.
"""

import contextlib
import os
import re
from dataclasses import dataclass, field
from typing import Iterator, Optional, Sequence, Set, Tuple

import O4_Disk_Memo
import O4_File_Names as FNAMES
import O4_Overlay_Pack as _overlay_pack

# The ONE derivation site for pack enablement (RULINGS 2026-09-17b).
import O4_Scenery_Packs as _scenery_packs
import O4_World_Pack as _world_pack

__all__ = [
    "PackAirport",
    "SceneryPack",
    "PACK_KINDS",
    "disabled_pack_names",
    "airport_points_by_tile",
    "folder_state",
    "tile_pack_names",
    "held",
    "iter_packs",
    "pack_tiles",
    "pack_kind",
    "scan_packs",
    "pack_imagery",
    "parse_texture_stem",
    "texture_stem_attributes",
    "imagery_from_file_names",
    "TEXTURE_STEM_RE",
]

# Pack kinds, mirroring the macOS app's PackKind (Sources/SceneryKit/
# Models.swift) so the two front ends classify the same install the same
# way.  Classification is CONTENT-first; the name only breaks ties.
PACK_KINDS = ("airport", "ortho", "mesh", "landmark", "library", "other")

# Laminar's own packs, which never draw as third-party scenery.
_SKIPPED_PACKS = frozenset({"Global Airports"})

# Our own entries in Custom Scenery: per-tile links (zOrtho4XP_±XX±YYY),
# grouped-build links (zOrtho4XP_<dir>), the shared overlay link, the
# app's overlay pack (#2021) and the World pack.  Mac mirror:
# ``O4WorldPack.isOurs`` (Sources/SceneryKit/WorldWire.swift); the shared
# cases are ``tests/fixtures/world_pane_cases.json``.
_OURS_RE = re.compile(r"^(zOrtho4XP_|yOrtho4XP_Overlays$|%s$|%s$)"
                      % (re.escape(_overlay_pack.PACK_NAME),
                         re.escape(_world_pack.PACK_NAME)))


def _is_our_pack(name: str) -> bool:
    """Is the Custom Scenery entry ``name`` one of this app's own packs
    (never "Other scenery", never a third-party pack)?"""
    return bool(_OURS_RE.match(name or ""))

_DSF_RE = re.compile(r"^([+-]\d{2})([+-]\d{3})\.dsf$", re.IGNORECASE)
#: A per-tile subfolder of ``terrain/`` or ``textures/`` (the World pack).
_TILE_DIR_RE = re.compile(r"^[+-]\d{2}[+-]\d{3}$")


@dataclass(frozen=True)
class PackAirport:
    """One airport a pack ships, as its ``apt.dat`` declares it."""

    icao: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class SceneryPack:
    """One entry of Custom Scenery, as far as a map needs it.

    ``path`` is the Custom Scenery entry itself (the identity X-Plane and
    the user see); ``content_root`` is where its files actually are — the
    two differ whenever the entry is a symlink, and READS must use the
    latter.
    """

    name: str
    path: str
    content_root: str
    #: "enabled" | "disabled" (SCENERY_PACK_DISABLED in scenery_packs.ini)
    status: str = "enabled"
    kind: str = "other"
    tiles: frozenset = field(default_factory=frozenset)
    airports: tuple = ()
    #: ``(provider, zl)`` an ortho pack's imagery reads as (:func:`pack_imagery`),
    #: ``zl`` may be None; None when nothing names it.
    imagery: Optional[Tuple[str, Optional[int]]] = None

    def covers(self, lat: int, lon: int) -> bool:
        return (int(lat), int(lon)) in self.tiles

    def dsf_path(self, lat: int, lon: int) -> str:
        """Where this pack's DSF for the tile would live."""
        return os.path.join(
            self.content_root,
            "Earth nav data",
            FNAMES.long_latlon(int(lat), int(lon)) + ".dsf",
        )

    def dsf_modified(self, lat: int, lon: int) -> Optional[float]:
        """mtime of this pack's DSF for the tile, or None if absent."""
        try:
            return os.path.getmtime(self.dsf_path(lat, lon))
        except OSError:
            return None


def disabled_pack_names(scenery_dir: str) -> Set[str]:
    """Pack folder names marked ``SCENERY_PACK_DISABLED``.

    A disabled pack sits in Custom Scenery but X-Plane never loads it, so
    it is reported — dimmed — rather than hidden.  The parse itself is
    :mod:`O4_Scenery_Packs`, the ONE derivation site (owner RULINGS
    2026-09-17b); this module keeps LISTING disabled packs, which is how a
    user re-enables one.
    """
    return _scenery_packs.disabled_pack_names(scenery_dir)


#: An Ortho4XP texture or terrain file stem, ``{y}_{x}_{provider}{zl}``
#: with an optional ``_suffix`` (the Mac app's ``TileTextureAudit``).  The
#: two-digit ZL anchor lets a provider code that itself ends in digits
#: ("USA_2" -> "…_USA_216") parse.
TEXTURE_STEM_RE = re.compile(r"(\d+)_(\d+)_(.+?)(\d{2})(_[A-Za-z_]+)?$")


def parse_texture_stem(stem: str) -> Optional[Tuple[str, int]]:
    """``(provider, zl)`` of an Ortho4XP texture/terrain file stem, or None."""
    match = TEXTURE_STEM_RE.fullmatch(stem)
    return (match.group(3), int(match.group(4))) if match else None


def texture_stem_attributes(stem: str) -> Optional[Tuple[int, int, str, int, str]]:
    """``(til_y_top, til_x_left, provider, zl, suffix)`` of a texture stem
    (``suffix`` "" or e.g. "_airport_fade"), or None — the same parse as
    :func:`parse_texture_stem`, with the grid position kept (#1666)."""
    match = TEXTURE_STEM_RE.fullmatch(stem)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), match.group(3),
            int(match.group(4)), match.group(5) or "")


def imagery_from_file_names(names) -> Optional[Tuple[str, int]]:
    """The dominant provider among Ortho4XP-named ``.dds``/``.ter`` files,
    and that provider's most common ZL (the tile's base level: airport
    covers are fewer files); ties go to the lower name and ZL so the label
    is stable.  None when no name parses.  ``PackImagery.fromFileNames``."""
    counts: dict = {}
    for name in names:
        if not name.lower().endswith((".dds", ".ter")):
            continue
        parsed = parse_texture_stem(name[:-4])
        if parsed is not None:
            zls = counts.setdefault(parsed[0], {})
            zls[parsed[1]] = zls.get(parsed[1], 0) + 1
    if not counts:
        return None
    provider = min(counts, key=lambda p: (-sum(counts[p].values()), p))
    zls = counts[provider]
    return (provider, min(zls, key=lambda z: (-zls[z], z)))


def pack_imagery(content_root: str) -> Optional[Tuple[str, Optional[int]]]:
    """``(provider, zl)`` an installed ortho pack carries (#1227, #1257):
    from its ``terrain``/``textures`` file names, else the
    ``XPTerrainBuilder*.cfg`` (else Ortho4XP's ``Ortho4XP*.cfg``, read for the
    pack's imagery only) in the pack root.  Capped
    listings, as :func:`_terrain_probe`; ``PackImagery`` in the Mac app."""
    names = []
    for folder in ("terrain", "textures"):
        try:
            names.extend(os.listdir(os.path.join(content_root, folder))[:500])
        except OSError:
            continue
    found = imagery_from_file_names(names)
    if found is not None:
        return found
    try:
        cfgs = sorted((n for n in os.listdir(content_root)
                       if n.startswith(("XPTerrainBuilder", "Ortho4XP"))
                       and n.lower().endswith(".cfg")),
                      key=lambda n: (not n.startswith("XPTerrainBuilder"), n))
    except OSError:
        return None
    import O4_Tile_Info as TINFO

    for name in cfgs:
        provider, zl = TINFO._parse_cfg(os.path.join(content_root, name))[:2]
        if provider:
            return (provider, zl)
    return None


def pack_tiles(content_root: str) -> frozenset:
    """(lat, lon) of every ``Earth nav data`` DSF the pack ships, except
    the World pack's placeholders (flight manager / World spec §18: a
    placeholder is not a tile, ``O4_World_Pack.is_placeholder``).

    The tree is two levels deep by X-Plane's own convention
    (``±X0±Y00/±XX±YYY.dsf``), so this is a listing of the nav-data folder
    plus one listing per decade folder — never a full-pack walk; only a
    DSF small enough to be a placeholder has its head read.
    """
    import O4_World_Pack as WP

    nav = os.path.join(content_root, "Earth nav data")
    tiles = set()
    try:
        groups = os.listdir(nav)
    except OSError:
        return frozenset()
    for group in groups:
        try:
            entries = list(os.scandir(os.path.join(nav, group)))
        except OSError:
            continue
        for entry in entries:
            match = _DSF_RE.match(entry.name)
            if match is None:
                continue
            try:
                size = entry.stat().st_size
            except OSError:
                continue
            if not WP.is_placeholder(entry.path, size):
                tiles.add((int(match.group(1)), int(match.group(2))))
    return frozenset(tiles)


def _pack_airports(content_root: str) -> tuple:
    """The pack's own airports, via THE apt.dat parser.

    A custom airport pack's ``apt.dat`` holds one airport or a few, so it
    is streamed straight through :func:`O4_Airport_Index.iter_airports`
    with no cache — the index cache exists for the 35 000-row Global
    Airports file, not for these.
    """
    apt_dat = os.path.join(content_root, "Earth nav data", "apt.dat")
    try:
        st = os.stat(apt_dat)
    except OSError:
        return ()
    identity = (st.st_mtime_ns, st.st_size)
    cached = _PACK_AIRPORTS.get(apt_dat)
    if cached is not None and cached[0] == identity:
        return cached[1]
    # Inside a ``listing_snapshot`` block (the Airports card) kept on disk
    # across engine runs: the first card after a launch parsed every pack.
    memo = (O4_Disk_Memo.at(os.path.join(FNAMES.current_data_root(), "Library",
                                         "pack_airports.json"), 20000)
            if _scenery_packs.in_snapshot() else None)
    hit = memo.get(apt_dat) if memo is not None else None
    if isinstance(hit, list) and len(hit) == 3 and tuple(hit[:2]) == identity:
        airports = tuple(PackAirport(*row) for row in hit[2])
        _PACK_AIRPORTS[apt_dat] = (identity, airports)
        return airports
    try:
        import O4_Airport_Index as APT

        airports = tuple(
            PackAirport(entry.code, entry.name, entry.lat, entry.lon)
            for entry in APT.iter_airports(apt_dat)
        )
    except Exception:
        return ()
    _PACK_AIRPORTS[apt_dat] = (identity, airports)
    if memo is not None:
        memo.put(apt_dat, [*identity, [[a.icao, a.name, a.lat, a.lon]
                                       for a in airports]])
    return airports


#: ``{apt.dat path: ((mtime_ns, size), airports)}`` -- the Airports card
#: reads every pack's apt.dat on each selection change (#1414); a file is
#: re-read when its stat identity moves.
_PACK_AIRPORTS: dict = {}


def iter_airport_packs(scenery_dir: str) -> Iterator[tuple]:
    """``(name, path, content_root, enabled, airports)`` for every Custom
    Scenery entry :func:`iter_packs` would list that carries airports --
    its apt.dat only, without the DSF listings and the kind probe."""
    if not scenery_dir or not os.path.isdir(scenery_dir):
        return
    disabled = disabled_pack_names(scenery_dir)
    for entry in sorted(os.listdir(scenery_dir)):
        path = os.path.join(scenery_dir, entry)
        if (entry in _SKIPPED_PACKS or _is_our_pack(entry)
                or not os.path.isdir(path)):
            continue
        content_root = os.path.realpath(path)
        airports = _pack_airports(content_root)
        if airports:
            yield (entry, path, content_root, entry not in disabled, airports)


_POINTS: dict = {}


def folder_state(scenery_dir: str) -> tuple:
    """THE KEY every folder-wide reading here is held under (#2200): the
    third-party entries' names and ``scenery_packs.ini``'s stat identity
    -- one listing of the folder, no pack opened.  This app's own entries
    are left out, so a build installing a tile link keeps every reading;
    installing, removing, renaming, enabling or disabling a pack moves it.
    ``None`` when the folder is not there."""
    try:
        names = os.listdir(scenery_dir) if scenery_dir else None
    except OSError:
        names = None
    if names is None:
        return None
    try:
        st = os.stat(os.path.join(scenery_dir, _scenery_packs.INI_FILENAME))
        ini = (st.st_mtime_ns, st.st_size)
    except OSError:
        ini = None
    return (tuple(sorted(n for n in names if not _is_our_pack(n))), ini)


def held(memo: dict, scenery_dir: str, compute) -> object:
    """``compute()`` held in ``memo`` while the folder's
    :func:`folder_state` stays."""
    state = folder_state(scenery_dir)
    key = os.path.realpath(scenery_dir or "")
    hit = memo.get(key)
    if hit is not None and hit[0] == state:
        return hit[1]
    value = compute()
    memo[key] = (state, value)
    return value


#: ``{folder: (folder_state, {(lat, lon): names})}``
_TILE_PACKS: dict = {}


def tile_pack_names(scenery_dir: str, lat: int, lon: int) -> tuple:
    """The enabled packs of ``scenery_dir`` (names, sorted) with a DSF on
    the tile -- read once per tile and :func:`folder_state` (#2200: the
    pack questions read the selected tile's packs, never the whole folder
    on every ask)."""
    tiles = held(_TILE_PACKS, scenery_dir, dict)
    tile = (int(lat), int(lon))
    if tile not in tiles:
        tiles[tile] = _read_tile_packs(scenery_dir, *tile)
    return tiles[tile]


def _read_tile_packs(scenery_dir: str, lat: int, lon: int) -> tuple:
    from auto_patch_v2.airport import dsf as _dsf2
    try:
        names = sorted(_scenery_packs.enabled_pack_names(scenery_dir))
    except OSError:
        return ()
    return tuple(n for n in names if os.path.isfile(
        _dsf2.dsf_path_in_pack(os.path.join(scenery_dir, n), lat, lon)))


def airport_points_by_tile(scenery_dir: str) -> dict:
    """``{(lat, lon): [(icao, lat, lon), ...]}``: the airports of every
    ENABLED custom airport pack of ``scenery_dir``
    (:func:`iter_airport_packs`), by the one-degree tile holding each.
    Read once per :func:`folder_state`."""
    if not scenery_dir or not os.path.isdir(scenery_dir):
        return {}
    return held(_POINTS, scenery_dir, lambda: _airport_points(scenery_dir))


def _airport_points(scenery_dir: str) -> dict:
    out: dict = {}
    for _name, _path, _root, enabled, airports in iter_airport_packs(scenery_dir):
        if not enabled:
            continue
        for apt in airports:
            if apt.lat is None or apt.lon is None:
                continue
            tile = (int(apt.lat // 1), int(apt.lon // 1))
            point = ((apt.icao or "").upper(), float(apt.lat), float(apt.lon))
            if point not in out.setdefault(tile, []):
                out[tile].append(point)
    return out


def _probe_names(content_root: str, folder: str) -> list:
    """Up to 500 names of ``folder``; a pack laid out per tile (the World
    pack: ``terrain/<tile>/``, ``textures/<tile>/``) is read through its
    first tile subfolders instead."""
    try:
        names = os.listdir(os.path.join(content_root, folder))
    except OSError:
        return []
    out = []
    for name in names[:500]:
        if _TILE_DIR_RE.match(name):
            with contextlib.suppress(OSError):
                out.extend(os.listdir(os.path.join(content_root, folder,
                                                   name))[:500 - len(out)])
        else:
            out.append(name)
        if len(out) >= 500:
            break
    return out


def _terrain_probe(content_root: str) -> Tuple[bool, bool]:
    """(has .ter scenery, holds photo-tile quantities of images).

    Ortho packs ship roughly one image per ``.ter`` — Ortho4XP in
    ``textures/``, others beside the ``.ter`` in ``terrain/`` — while an
    elevation mesh ships hundreds of ``.ter`` over a handful of textures.
    Capped listings: the answer is a ratio, not a census.
    """
    ter_count = 0
    image_count = 0
    for folder in ("terrain", "textures"):
        for name in _probe_names(content_root, folder):
            lower = name.lower()
            if lower.endswith(".ter"):
                ter_count += 1
            elif lower.endswith((".dds", ".png", ".jpg", ".jpeg")):
                image_count += 1
    photo = image_count >= 20 or (image_count >= 5 and image_count >= ter_count)
    return (ter_count > 0, photo)


def _classify(name: str, content_root: str, tiles: frozenset,
              airports: tuple) -> str:
    """Pack kind, CONTENT first — the name only breaks ties.

    Mirrors ``SceneryPack.kind`` in the macOS app: name guessing alone
    misfiles orthos that carry no "ortho" in their name.
    """
    if os.path.isfile(os.path.join(content_root, "library.txt")) and not tiles:
        return "library"
    if airports:
        return "airport"
    if not tiles:
        return "other"
    lower = name.lower()
    (has_terrain, photo_textured) = _terrain_probe(content_root)
    if has_terrain:
        if photo_textured:
            return "ortho"
        return "ortho" if ("ortho" in lower or "photo" in lower) else "mesh"
    # No .ter content: an overlay pack (landmarks, roads) unless the name
    # says mesh.  The macOS scanner reads the sample DSF's overlay flag
    # here; a DSF is 7-zipped and decoding one per pack is not a price a
    # map redraw can pay, so the name is the tie-breaker on its own.
    return "mesh" if "mesh" in lower else "landmark"


def pack_kind(name: str, content_root: str) -> str:
    """One pack's kind (:data:`PACK_KINDS`), read the way a scan reads it."""
    return _classify(name, content_root, pack_tiles(content_root),
                     _pack_airports(content_root))


def iter_packs(scenery_dir: str,
               exclude_roots: Sequence[str] = ()) -> Iterator[tuple]:
    """Yield ``(done, total, pack_or_None)`` for every Custom Scenery entry.

    Incremental so a live UI can show progress over the whole listing —
    the shape :func:`O4_Scenery_Links.iter_installed_tiles` established.
    ``pack`` is None for entries that are not third-party scenery: our own
    tile and overlay links, Laminar's packs, and anything whose resolved
    root is under ``exclude_roots`` (the caller's built-tile folders — a
    built tile is already ITS own square on the map).
    """
    if not scenery_dir or not os.path.isdir(scenery_dir):
        return
    disabled = disabled_pack_names(scenery_dir)
    excluded = {
        os.path.realpath(root) for root in exclude_roots if root
    }
    entries = sorted(os.listdir(scenery_dir))
    total = len(entries)
    for done, entry in enumerate(entries, start=1):
        pack = None
        path = os.path.join(scenery_dir, entry)
        if (entry not in _SKIPPED_PACKS
                and not _is_our_pack(entry)
                and os.path.isdir(path)):
            content_root = os.path.realpath(path)
            if content_root not in excluded:
                tiles = pack_tiles(content_root)
                airports = _pack_airports(content_root)
                if tiles or airports:
                    kind = _classify(entry, content_root, tiles, airports)
                    pack = SceneryPack(
                        name=entry,
                        path=path,
                        content_root=content_root,
                        status=("disabled" if entry in disabled
                                else "enabled"),
                        kind=kind,
                        tiles=tiles,
                        airports=airports,
                        imagery=(pack_imagery(content_root)
                                 if kind == "ortho" else None),
                    )
        yield done, total, pack


def scan_packs(scenery_dir: str, exclude_roots: Sequence[str] = ()) -> list:
    """:func:`iter_packs` drained — the third-party packs, in name order."""
    return [
        pack
        for _done, _total, pack in iter_packs(scenery_dir, exclude_roots)
        if pack is not None
    ]


