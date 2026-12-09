"""Resolve X-Plane library virtual paths: the ``library.txt`` index.

``get_library_index(xplane_root)`` builds (once, memoized in-process AND
on disk) the ``library.txt`` ``EXPORT`` table mapping a virtual library
path (e.g. ``lib/airport/Common_Elements/Hangars/Lg_Maint_Gray.agp``) to
the absolute path of the physical resource on disk;
``resolve_library_path`` answers one lookup through it.  The object stage
and the DSF readers resolve every ``OBJECT_DEF`` / ``POLYGON_DEF`` through
it.

The ``.agp`` footprint half (``parse_agp`` / ``agp_footprint_lonlat`` /
``is_agp_building_def``) fed only v1's facade reader and was deleted with
it in #740 wave F (#852); the build reads ``.agp`` hangars through
``auto_patch_v2.airport.riders`` and ``auto_patch_v2.airport.dsf``.
"""
from __future__ import annotations

import os
import threading
import typing as _t

# The ONE derivation site for pack enablement (RULINGS 2026-09-17b).  It
# is stdlib-only and imports no Ortho4XP module, so importing it here at
# TOP LEVEL keeps this module's standalone unit-testability AND lets
# PyInstaller see it (a lazy import shipped a broken frozen engine on
# 2026-09-10).
import O4_Scenery_Packs as _scenery_packs

# Memoized library index, keyed by absolute xplane_root.  Built once per
# process and shared by every airport / caller — scanning the thousands
# of library.txt EXPORT entries is the one genuinely expensive disk step
# and must not repeat per-airport.  Across processes the merged index is
# served from a disk sidecar instead (see ``_library_index_sidecar``);
# this in-process memo stays keyed on the root ALONE so the millions of
# ``resolve_library_path`` lookups a build makes never pay a stat.
_LIB_INDEX_CACHE: dict[str, dict[str, str]] = {}

# One lock per absolute xplane_root: concurrent threads that miss the
# memo would otherwise each re-parse every library.txt (the object
# readers' per-DSF lock precedent, commit a4133d8).
_LIB_INDEX_LOCKS: dict[str, threading.Lock] = {}
_LIB_INDEX_LOCKS_GUARD = threading.Lock()

# ── library.txt resolution ───────────────────────────────────────────
def _scenery_pack_order(xplane_root: str) -> list[str]:
    """Custom Scenery pack directory names in LOW→HIGH library priority.

    X-Plane resolves library paths with packs listed FIRST in
    ``Custom Scenery/scenery_packs.ini`` taking priority.  We return the
    packs lowest-priority-first so a caller can overwrite into a dict and
    let the highest-priority provider win.  Packs absent from the ini (or
    when the ini is missing) are appended in sorted order at the lowest
    priority for determinism.

    A pack DISABLED in the ini contributes NOTHING (owner RULINGS
    2026-09-17b).  This was a real defect: the row test read
    ``line.startswith("SCENERY_PACK")``, which ``SCENERY_PACK_DISABLED``
    also satisfies — so a disabled pack entered the merged ``library.txt``
    priority order and could WIN a virtual library path over an enabled
    one, supplying footprint geometry for objects the simulator never
    draws.  The exact-token test now lives in :mod:`O4_Scenery_Packs`.
    """
    custom = os.path.join(xplane_root, "Custom Scenery")
    if not os.path.isdir(custom):
        return []
    enabled = _scenery_packs.enabled_pack_names(custom)
    ini_order, _disabled = _scenery_packs.parse_ini(
        os.path.join(custom, _scenery_packs.INI_FILENAME))
    ordered_high_to_low: list[str] = []
    for name in ini_order:
        if name in enabled and name not in ordered_high_to_low:
            ordered_high_to_low.append(name)
    # Append any on-disk packs the ini didn't mention (sorted, lowest).
    for name in sorted(enabled):
        if name not in ordered_high_to_low:
            ordered_high_to_low.append(name)
    # Reverse → low priority first (so dict-overwrite leaves high last).
    return list(reversed(ordered_high_to_low))


#: the directives :func:`_parse_library_txt` merges into the index.
#: ``EXPORT_EXCLUDE`` stays out (#2416 census): packs write it under
#: ``REGION_DREF`` conditions (SAM seasons, simHeaven's regional
#: ``blank.for``), which a region-blind merge would serve everywhere
_MERGED_EXPORTS = ("EXPORT", "EXPORT_EXTEND", "EXPORT_BACKUP", "EXPORT_RATIO")

#: THE ONE SEASON geometry reads (MASTER note RULINGS 2026-12-09j, #2416):
#: a seasonal variant library (``EXPORT_SEASON`` / ``EXPORT_EXCLUDE_SEASON``
#: / ``EXPORT_EXTEND_SEASON`` / ``EXPORT_RATIO_SEASON``) is resolved to the
#: row whose season list holds summer, and only where no library exports
#: the path for every season — a stated default, never a guess (the
#: census in that note lists the few names whose geometry differs).
DEFAULT_SEASON = "sum"

#: ``directive -> leading arguments before the virtual path`` of every
#: seasonal export (``EXPORT_RATIO_SEASON <seasons> <ratio> ...``)
_SEASONAL_EXPORTS = {"EXPORT_SEASON": 1, "EXPORT_EXCLUDE_SEASON": 1,
                     "EXPORT_EXTEND_SEASON": 1, "EXPORT_RATIO_SEASON": 2}


def _default_season_args(tok: list[str]) -> list[str] | None:
    """The ``<virtual> <physical...>`` tokens of a seasonal export row that
    :data:`DEFAULT_SEASON` draws, else ``None``."""
    lead = _SEASONAL_EXPORTS.get(tok[0])
    if lead is None or len(tok) < 2:
        return None
    if DEFAULT_SEASON not in tok[1].lower().split(","):
        return None
    return tok[1 + lead:]


def _parse_library_txt(lib_path: str, index: dict[str, str],
                       backups: dict[str, str] | None = None,
                       seasonal: dict[str, str] | None = None) -> None:
    """Merge the ``EXPORT*`` directives of one ``library.txt`` into
    ``index`` (virtual-path → absolute physical-path).  Later calls
    overwrite earlier ones, so callers must visit lower-priority
    libraries first — except that a path whose file is absent never
    replaces one on disk.

    ``EXPORT_BACKUP`` rows go to ``backups`` when it is given: X-Plane
    uses a backup only when NO library exports the path for real, so a
    high-priority pack's placeholder must not shadow a real library
    (issue #950: LEIB's 3,156 ``opensceneryx/placeholder.obj`` backups,
    a file that does not exist, hid OpenSceneryX's own exports).

    The :data:`DEFAULT_SEASON` row of a seasonal export goes to
    ``seasonal`` when it is given (#2416: LDSP's apron retaining wall is
    exported ONLY per season and resolved to nothing)."""
    lib_dir = os.path.dirname(lib_path)
    try:
        with open(lib_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        tok = line.split()
        directive = tok[0]
        # EXPORT / EXPORT_EXTEND / EXPORT_BACKUP: <virtual> <physical...>
        # EXPORT_RATIO: <ratio> <virtual> <physical...>  (skip the ratio)
        # *_SEASON: <seasons> [<ratio>] <virtual> <physical...>
        if directive in ("EXPORT", "EXPORT_EXTEND", "EXPORT_BACKUP"):
            args = tok[1:]
        elif directive == "EXPORT_RATIO":
            args = tok[2:]
        elif seasonal is not None and directive in _SEASONAL_EXPORTS:
            args = _default_season_args(tok)
            if args is None:
                continue
        else:
            continue
        if len(args) < 2:
            continue
        virtual = args[0]
        # The physical path is the remainder; it may contain spaces, so
        # re-split the original line off the virtual token rather than
        # trusting whitespace tokenization beyond it.
        physical = line.split(virtual, 1)[1].strip()
        if not physical:
            continue
        # ``\\`` and ``:`` are directory separators to X-Plane (Windows and
        # classic Mac OS authoring): ff_library exports ``fence:fence.fac``,
        # and reading the colon as a name character left 36 stock ``lib/``
        # paths cached pack dumps place resolving to no file (issue #442)
        phys_abs = os.path.normpath(os.path.join(
            lib_dir, physical.replace("\\", "/").replace(":", "/")))
        target = (backups if directive == "EXPORT_BACKUP"
                  and backups is not None
                  else seasonal if directive in _SEASONAL_EXPORTS
                  else index)
        old = target.get(virtual)
        if (old is not None and old != phys_abs
                and not os.path.isfile(phys_abs) and os.path.isfile(old)):
            continue                 # an absent file never shadows a present one
        target[virtual] = phys_abs
        # Case-insensitive fallback key (some packs differ only in case
        # from the DSF reference); the exact key above wins on lookup.
        target.setdefault(virtual.lower(), phys_abs)


def _merge_library_sources(sources: list[str]) -> dict[str, str]:
    """The merged index of ``sources`` (lowest priority first): every real
    export, then each :data:`DEFAULT_SEASON` seasonal export where no real
    export of that path exists (#2416), then each ``EXPORT_BACKUP`` only
    where neither does in ANY library (X-Plane's rule; issue #950)."""
    index: dict[str, str] = {}
    backups: dict[str, str] = {}
    seasonal: dict[str, str] = {}
    for source in sources:
        _parse_library_txt(source, index, backups, seasonal)
    for fill in (seasonal, backups):
        for virtual, phys in fill.items():
            if virtual not in index and virtual.lower() not in index:
                index[virtual] = phys
    return index


def _library_source_files(xplane_root: str) -> list[str]:
    """Every ``library.txt`` this install contributes, in the order
    :func:`get_library_index` merges them — LOWEST library priority
    first, so a later parse overwrites an earlier one.

    Default scenery leads (custom packs override it), then the custom
    packs in reverse ``scenery_packs.ini`` order.  Discovery is cheap
    (a listdir per root plus one ``isfile`` per candidate); PARSING the
    files is what costs, so this list doubles as the exact input set the
    disk cache fingerprints."""
    sources: list[str] = []
    default_root = os.path.join(xplane_root, "Resources", "default scenery")
    if os.path.isdir(default_root):
        for entry in sorted(os.listdir(default_root)):
            cand = os.path.join(default_root, entry, "library.txt")
            if os.path.isfile(cand):
                sources.append(cand)
    custom_root = os.path.join(xplane_root, "Custom Scenery")
    for pack in _scenery_pack_order(xplane_root):
        cand = os.path.join(custom_root, pack, "library.txt")
        if os.path.isfile(cand):
            sources.append(cand)
    return sources


# ── persistent (cross-process) merged-index cache ────────────────────
#
# Building the merged index means parsing EVERY library.txt of the
# install: 337 files / ~135 k EXPORT entries / ~0.57 s on the reference
# X-Plane 12 install (measured 2026-07-24).  The in-process memo above
# pays that once per PROCESS — but a per-airport auto_patch build is a
# fresh process, so every cold build paid it again, against a 60 s
# per-airport budget whose 1 % tripwire is 0.6 s (CLAUDE.md item 6).
# The merged dict is a pure function of the library.txt files consulted,
# so it is cached to a sidecar keyed on an EXACT fingerprint of those
# inputs and re-served in ~15 ms.
#
# Bump when the parse changes shape in a way that would make an old
# cached index wrong (e.g. a new EXPORT directive, a different key
# scheme) — invalidates every sidecar.
_LIB_INDEX_CACHE_VERSION = 4   # 4: the summer season fills (#2416)
                               # 3: ``:`` is a directory separator (#442)
                               # 2: EXPORT_BACKUP yields to real exports (#950)

# Sidecar name prefix; the full name carries a digest of the absolute
# xplane_root so two installs never collide.  Lives beside the object
# readers' per-pack sidecars under the data root's ``Airport_mod_cache/``
# (user ruling 2026-07-15: Ortho4XP caches never clutter scenery packs);
# this one is install-wide, not pack-scoped, so it sits at that root.
_LIB_INDEX_SIDECAR_PREFIX = "o4_library_index"


def _vprint(message: str) -> None:
    """Verbosity-1 progress line, best effort — this module stays
    importable (and unit-testable) without the Ortho4XP UI module on
    ``sys.path``."""
    try:
        import O4_UI_Utils as UI
    except ImportError:
        return
    UI.vprint(1, message)


def _library_index_lock(key: str) -> threading.Lock:
    """One lock per absolute ``xplane_root``."""
    with _LIB_INDEX_LOCKS_GUARD:
        lock = _LIB_INDEX_LOCKS.get(key)
        if lock is None:
            lock = _LIB_INDEX_LOCKS[key] = threading.Lock()
    return lock


def _library_index_sidecar(
    xplane_root: str,
    sources: list[str],
) -> tuple[str | None, str | None]:
    """Sidecar path + input fingerprint for the merged library index.

    The fingerprint (sha1, same style as the object readers' pack
    sidecars) covers, and therefore invalidates on ANY change to:

    * :data:`_LIB_INDEX_CACHE_VERSION` and the absolute ``xplane_root``;
    * ``Custom Scenery/scenery_packs.ini`` — its CONTENT, or an explicit
      "absent" marker.  The ini decides pack PRIORITY, and a reorder that
      changes nothing else still changes who wins a virtual path.  Its
      (size, mtime) was NOT enough: a reorder keeps the length, and ubuntu
      stamps mtimes from a coarse clock, so a rewrite inside one tick
      moved neither (#141, #104).  The ini is one small file, so it is
      digested outright;
    * the ordered list of every ``library.txt`` consulted, each as
      ``(path, size, mtime)``.  The ORDER is digested too (it is the
      merge order), so a reprioritised ini invalidates through this
      list as well as through its own bytes above.  A pack added or
      removed, or a library.txt created, deleted or edited to a
      different length, changes this list.

      This leg is STILL the collapsing stat the ini leg was fixed away
      from, and it is the only sibling of that class in this module
      (owner RULINGS 2026-10-02v (8), #192 — the ruling hashes the ini;
      this is REPORTED, not decided).  Mtimes are read in NANOSECOND
      UNITS, which is not nanosecond RESOLUTION: ``st_mtime_ns`` is
      only as fine as the filesystem's timestamp granularity, and the
      ubuntu-22.04 CI runner collapses two writes microseconds apart
      into one granule (#192).  So a ``library.txt`` rewritten to the
      SAME LENGTH inside one granule can still match, and the merged
      dict would then differ while the fingerprint holds.  The window
      is narrower than the ini's was — a reorder keeps a length by
      construction, whereas an EXPORT edit has to hit the old length by
      coincidence — and closing it is not free the way the ini was: the
      ini is one small file, these are every library.txt of the install
      (337 files on the reference X-Plane 12 install), so digesting
      their content would read on every HIT the bytes this cache exists
      to avoid touching.  Cost versus window is the owner's call.

    The order was the only signal that a reorder changed anything, and it
    is derived from the ini THROUGH :func:`O4_Scenery_Packs.parse_ini`,
    whose own cache was keyed on the same collapsing stat — so when that
    one went stale, both signals went stale together and a reordered ini
    was served from the sidecar (#141).  Digesting the ini's content costs one
    small read and makes this fingerprint hold on its own, whatever any
    other cache upstream decides.

    Returns ``(None, None)`` — no read, no write, exactly the
    pre-cache behaviour — when ``O4_LIBRARY_INDEX_CACHE=0``, when no
    Ortho4XP data root is resolvable (this module is importable without
    the rest of the app), or when a stat fails mid-fingerprint."""
    if os.environ.get("O4_LIBRARY_INDEX_CACHE", "1") != "1":
        return None, None
    try:
        import O4_File_Names as _FNAMES
    except ImportError:
        return None, None

    import hashlib
    root_abs = os.path.abspath(xplane_root)
    digest = hashlib.sha1()
    try:
        digest.update(f"{_LIB_INDEX_CACHE_VERSION}:{root_abs}".encode())
        ini = os.path.join(xplane_root, "Custom Scenery",
                           "scenery_packs.ini")
        try:
            with open(ini, "rb") as ini_handle:
                ini_bytes = ini_handle.read()
            digest.update(f"|ini:{len(ini_bytes)}:".encode())
            digest.update(hashlib.sha1(ini_bytes).hexdigest().encode())
        except OSError:
            digest.update(b"|ini:absent")
        for source in sources:
            source_stat = os.stat(source)
            digest.update(
                f"|lib:{source}:{source_stat.st_size}"
                f":{source_stat.st_mtime_ns}".encode())
    except OSError:
        return None, None

    # The cache root follows the current working directory in a source
    # checkout — resolve it at call time, never at import time.
    cache_directory = _FNAMES.airport_mod_cache_root()
    root_key = hashlib.sha1(root_abs.encode()).hexdigest()[:16]
    return (
        os.path.join(cache_directory,
                     f"{_LIB_INDEX_SIDECAR_PREFIX}_{root_key}.cache"),
        digest.hexdigest(),
    )


def _read_library_index_sidecar(
    sidecar_path: str | None,
    fingerprint: str | None,
) -> dict[str, str] | None:
    """Load the merged index from its sidecar on a fingerprint match,
    else ``None`` (missing, stale, corrupt or unreadable — the caller
    rebuilds and rewrites)."""
    import pickle
    if not (sidecar_path and fingerprint and os.path.isfile(sidecar_path)):
        return None
    try:
        with open(sidecar_path, "rb") as sidecar_file:
            payload = pickle.load(sidecar_file)
        if payload.get("fingerprint") != fingerprint:
            _vprint("   [library] index sidecar cache STALE (X-Plane "
                    "libraries changed since it was written) - rebuilding")
            return None
        index = payload["index"]
        if not isinstance(index, dict):
            return None
        _vprint("   [library] index read from the sidecar cache "
                f"(fingerprint match, {len(index)} entries)")
        return index
    except Exception:
        return None


def _write_library_index_sidecar(
    sidecar_path: str | None,
    fingerprint: str | None,
    index: dict[str, str],
) -> None:
    """Persist the merged index for the next cold build of this
    unchanged install.

    Written to a unique temp file in the cache directory and moved into
    place with ``os.replace``: concurrent auto_patch PROCESSES may build the same index
    at the same time, and an atomic rename is what makes every reader
    see either the old file or a complete new one, never a torn write.
    A write failure must never break a build (read-only volume, out of
    space) — swallow it and let the next run rebuild.  An EMPTY index is
    not persisted: it means no ``library.txt`` was found at all (a bogus
    or not-yet-installed root), and rebuilding nothing is free."""
    if not (sidecar_path and fingerprint and index):
        return
    import pickle
    import tempfile
    cache_directory = os.path.dirname(sidecar_path)
    temporary_path = None
    try:
        os.makedirs(cache_directory, exist_ok=True)
        handle_fd, temporary_path = tempfile.mkstemp(
            dir=cache_directory, prefix=".o4_library_index_", suffix=".tmp")
        with os.fdopen(handle_fd, "wb") as sidecar_file:
            pickle.dump({"fingerprint": fingerprint, "index": index},
                        sidecar_file, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporary_path, sidecar_path)
        temporary_path = None
        _vprint("   [library] index written to the sidecar cache "
                f"({os.path.basename(sidecar_path)})")
    except Exception:
        pass
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass


def get_library_index(xplane_root: str) -> dict[str, str]:
    """Return the memoized virtual→physical ``library.txt`` map for an
    X-Plane install.  Built once per ``xplane_root`` and shared across
    all callers in the process.

    On a memo miss the merged index comes from the disk sidecar when its
    fingerprint still matches the install's ``library.txt`` set (see
    :func:`_library_index_sidecar`), so a cold build re-serves it in
    milliseconds instead of re-parsing every ``library.txt``; on any
    mismatch it is rebuilt from the files and rewritten.
    ``O4_LIBRARY_INDEX_CACHE=0`` disables the sidecar entirely (no read,
    no write)."""
    key = os.path.abspath(xplane_root)
    cached = _LIB_INDEX_CACHE.get(key)
    if cached is not None:
        return cached

    # Concurrent threads that miss the memo wait for the first build
    # rather than each parsing all 337 library.txt files.
    with _library_index_lock(key):
        cached = _LIB_INDEX_CACHE.get(key)
        if cached is not None:
            return cached

        sources = _library_source_files(xplane_root)
        sidecar_path, fingerprint = _library_index_sidecar(
            xplane_root, sources)
        index = _read_library_index_sidecar(sidecar_path, fingerprint)
        if index is None:
            # Lowest priority first, so a higher-priority EXPORT of the
            # same virtual path overwrites it.
            index = _merge_library_sources(sources)
            _write_library_index_sidecar(sidecar_path, fingerprint, index)

        _LIB_INDEX_CACHE[key] = index
        return index


_OTHER_EXPORTS_CACHE: dict[str, frozenset[str]] = {}


def other_export_names(xplane_root: str) -> frozenset[str]:
    """The lower-cased names mentioned by every ``EXPORT*`` directive
    :func:`_parse_library_txt` does NOT merge (seasonal, excluding and
    any later variant) across the install's ``library.txt`` set.

    For the missing-art check alone (RULINGS 2026-10-06c): a name here is
    one X-Plane may still resolve, so the check never calls it missing.
    Deliberately OVER-inclusive — every one of a directive's leading
    arguments is kept, whatever that variant's argument order — and
    never merged into the index, whose content decides geometry.  Parses
    the files (no sidecar): asked only when a pack looks broken."""
    key = os.path.abspath(xplane_root)
    cached = _OTHER_EXPORTS_CACHE.get(key)
    if cached is not None:
        return cached
    names: set[str] = set()
    for source in _library_source_files(xplane_root):
        try:
            with open(source, "r", encoding="utf-8", errors="replace") as f:
                for raw in f:
                    tok = raw.split()
                    if (tok and tok[0].startswith("EXPORT")
                            and tok[0] not in _MERGED_EXPORTS):
                        names.update(t.lower() for t in tok[1:4])
        except OSError:
            continue
    _OTHER_EXPORTS_CACHE[key] = frozenset(names)
    return _OTHER_EXPORTS_CACHE[key]


#: ``directive -> leading arguments before the virtual path`` of every
#: export whose first argument is not the virtual path
_EXPORT_LEAD = {"EXPORT_RATIO": 1, **_SEASONAL_EXPORTS}
#: ``(directive, absolute physical, region, ratio, library folder)``: the
#: region is ``None`` (everywhere), a ``REGION_RECT`` ``(west, south,
#: east, north)`` in whole degrees, or ``"bitmap"`` (a ``REGION_BITMAP`` /
#: ``REGION_DREF`` region, which the reader cannot evaluate); the ratio is
#: an ``EXPORT_RATIO`` row's weight, 1 for any other row
ExportRow = tuple[str, str, "tuple[int, int, int, int] | str | None", float, str]
_EXPORT_FILES_CACHE: dict[str, dict[str, tuple[ExportRow, ...]]] = {}


def export_files(xplane_root: str) -> dict[str, tuple[ExportRow, ...]]:
    """EVERY export row the install's libraries hold for each virtual
    path: ``{lower-cased virtual: (ExportRow, ...)}`` across every
    ``EXPORT*`` directive (merged, backup, ratio, seasonal, excluding) of
    every ``library.txt``, in :func:`_library_source_files` order, each
    with the region it is declared under.

    The question it answers is "which files can X-Plane draw for that
    name, and how often?" (:func:`weighted_files_at`) — the library swap
    of "Optimise pack" (#1707) refuses a name a library may draw as a
    missing file, or as a blank placeholder more than a minority of the
    time.  Never merged into the index.  Parsed once per
    process."""
    key = os.path.abspath(xplane_root)
    cached = _EXPORT_FILES_CACHE.get(key)
    if cached is not None:
        return cached
    rows: dict[str, list[ExportRow]] = {}
    for source in _library_source_files(xplane_root):
        _export_rows(source, rows)
    _EXPORT_FILES_CACHE[key] = {k: tuple(v) for k, v in rows.items()}
    return _EXPORT_FILES_CACHE[key]


def _export_rows(source: str, rows: dict[str, list[ExportRow]]) -> None:
    """One ``library.txt``'s export rows, with their regions."""
    lib_dir = os.path.dirname(source)
    try:
        with open(source, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return
    regions: dict[str, "tuple[int, int, int, int] | str | None"] = {}
    defining = ""
    current: "tuple[int, int, int, int] | str | None" = None
    for raw in lines:
        tok = raw.split()
        if not tok:
            continue
        kw = tok[0]
        if kw == "REGION_DEFINE" and len(tok) > 1:
            defining = tok[1]
            regions[defining] = None
        elif kw == "REGION_RECT" and defining and len(tok) >= 5:
            try:
                regions[defining] = tuple(int(float(t)) for t in tok[1:5])
            except ValueError:
                regions[defining] = "bitmap"
        elif kw in ("REGION_BITMAP", "REGION_DREF") and defining:
            regions[defining] = "bitmap"
        elif kw == "REGION" and len(tok) > 1:
            current = regions.get(tok[1])
        elif kw.startswith("EXPORT"):
            args = tok[1 + _EXPORT_LEAD.get(kw, 0):]
            if len(args) < 2:
                continue
            physical = raw.strip().split(args[0], 1)[1].strip()
            try:
                ratio = float(tok[1]) if kw == "EXPORT_RATIO" else 1.0
            except ValueError:
                ratio = 1.0
            rows.setdefault(args[0].lower(), []).append((kw, os.path.normpath(
                os.path.join(lib_dir, physical.replace("\\", "/").replace(":", "/"))),
                current, ratio, lib_dir))


def weighted_files_at(rows: _t.Sequence[ExportRow], lat: int, lon: int
                      ) -> list[tuple[str, float, str]]:
    """``(file, ratio, library folder)`` of every file X-Plane may draw for
    one name's ``rows`` on tile ``lat``/``lon``: every row whose region can
    hold the tile, an ``EXPORT_BACKUP`` row only when no real row can
    (X-Plane's rule)."""
    here = [r for r in rows if not (isinstance(r[2], tuple) and not (
        r[2][0] <= lon <= r[2][2] and r[2][1] <= lat <= r[2][3]))]
    real = [r for r in here if r[0] != "EXPORT_BACKUP"]
    return [(r[1], r[3], r[4]) for r in (real or here)]


def resolve_library_path(virtual_path: str,
                         xplane_root: str) -> str | None:
    """Resolve a virtual library path to an absolute physical file, or
    None if no ``EXPORT`` provides it / the file is missing."""
    index = get_library_index(xplane_root)
    phys = index.get(virtual_path) or index.get(virtual_path.lower())
    if phys and os.path.isfile(phys):
        return phys
    return None
