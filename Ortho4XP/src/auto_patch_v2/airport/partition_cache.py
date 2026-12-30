"""THE RECORDS KEPT BESIDE A PACK READING, in the pack's Ortho4XP mod-cache folder:
the companions (:func:`companion`, :func:`hold_companion`), the pack walk at its
pristine state (:func:`pristine_stamps`), and the payload reader and writer
(:func:`read`, :func:`write`), which refuse a payload read on other ground
(``dem_witness``), by other code (:func:`code_digest`) or of other files.

Nothing files a partition here any more (2026-12-30): an airport's own pack is read
into ``authored_ground``, a companion pack's partition is made per run.  :func:`filed`
therefore answers None and the companions keyed on it stay OFF."""
from __future__ import annotations

import hashlib
import os
import pickle
import typing as _t
import zlib
from . import dem_witness as _ground
from . import partition_code as _code
from .file_hash import sha256_file_or_none

__all__ = ["CACHE_VERSION", "read", "write",
           "pristine_stamps", "code_digest",
           "companion", "hold_companion", "filed", "revive",
           "put_back", "companion_note",
           "companion_notes", "reading_digest"]

#: Bump when the SHAPE of the cached payload changes (the code digest
#: already covers a change in what the reading produces).
CACHE_VERSION = 12

#: The payload is DEFLATED at level 1 (owner RULINGS 2026-09-14v: the
#: file has a size bar).  Measured on the OTHH payload: 72.6 -> 31.3 MB,
#: 0.5 s to compress and 0.1 s to read back — lossless, so the pickle
#: bytes and therefore the revived reading are untouched.  A file written
#: before this (plain pickle) still reads: the deflate is tried first.
_ZLIB_LEVEL = 1

#: The modules the cached reading runs through (``partition_code`` owns
#: the list and the digest; the freeze runs the same function).
_CODE_MODULES: tuple[str, ...] = _code.CODE_MODULES

_CODE_DIGEST: str | None = None


def code_digest() -> str:
    """The source bytes of :data:`_CODE_MODULES`, hashed once per
    process.  In a frozen build (no sources) the digest the FREEZE took
    of those same sources (``partition_code.frozen_digest``); the
    engine's version only when that file is missing too."""
    global _CODE_DIGEST
    if _CODE_DIGEST is not None:
        return _CODE_DIGEST
    import importlib

    def _sources():
        for name in _CODE_MODULES:
            try:
                yield name, getattr(importlib.import_module(name), "__file__", None)
            except Exception:
                yield name, None
    d = _code.digest_of(_sources()) or _code.frozen_digest()
    if d is None:
        # frozen by a spec that wrote no digest: the engine version is the code
        h = hashlib.sha256()
        try:
            import O4_Version                      # type: ignore
            h.update(str(getattr(O4_Version, "version", "?")).encode())
        except Exception:
            h.update(b"unknown-engine")
        h.update(b"|frozen|")
        d = h.hexdigest()
    _CODE_DIGEST = d
    return _CODE_DIGEST


#: ``fingerprint -> pristine stamps`` of the fingerprints this process
#: took: :func:`write` stores them in the payload header and :func:`read`
#: checks them (§12a: size in the key, mtime + content hash in the header).
_STAMPS: dict[str, list[tuple[str, int, float, str]]] = {}

#: ``fingerprint -> resolved digest`` (:func:`resolved_digest`) of the
#: fingerprints this process took — stored in the payload so a later
#: miss can say whether the resolved set is what moved (issue #88).
_RESOLVED: dict[str, tuple[int, str]] = {}


#: ``fingerprint -> the DEM`` of the airport each fingerprint was taken for
#: (``None`` for an airport with none), and ``fingerprint -> the ground the
#: reading under it took``: the :func:`ground_witness` a MISS reads through,
#: or the record a HIT was served under (issue #382).
_DEMS: dict[str, _t.Any] = {}
_GROUND: dict[str, _t.Any] = {}


def _ground_record(fp: str) -> _t.Any:
    got = _GROUND.get(fp)
    return got.record() if isinstance(got, _ground.DemWitness) else got


def reading_digest(airport) -> str | None:
    """sha256 of WHAT the partition this process holds for the airport is
    a function of: its fingerprint and the ground it was read on (the DEM
    answers its witness recorded, or the record a HIT was served under) —
    the stage cache's name for the reading (issue #843), so a reading
    re-taken on new ground under the same fingerprint is a new input.
    ``None`` when this run took no fingerprint for the airport."""
    root = _pack_root(airport)
    fp = _TAKEN.get((os.path.abspath(root) if root else "",
                     str(getattr(airport, "icao", "") or "")))
    if not fp:
        return None
    import numpy as np
    h = hashlib.sha256(f"partition|{fp}|".encode())
    rec = _ground_record(fp)
    if isinstance(rec, dict):
        for name in ("xy", "z"):
            a = np.ascontiguousarray(np.asarray(rec.get(name, ()), dtype=np.float64))
            h.update(f"{name}{a.shape}".encode())
            h.update(a.tobytes())
    else:
        h.update(b"no-ground")
    return h.hexdigest()


#: ``(pack root, ICAO) -> fingerprint`` of the fingerprints this process
#: took, and ``fingerprint -> cache file`` of the ones it READ a payload
#: under or WROTE one under — what :func:`companion` hangs a second file
#: on.  A fingerprint with no file behind it has no companion.
_TAKEN: dict[tuple[str, str], str] = {}
_FILED: dict[str, str] = {}


def companion(pack_root: str, icao: str, suffix: str,
              digest: str) -> "tuple[str, str] | None":
    """``(path, fingerprint)`` of a COMPANION cache of this airport's
    partition (issue #362: the rebake plan's extension) — the partition's
    own cache file with ``suffix`` appended, keyed on the partition's
    fingerprint AND ``digest`` (what the companion reads beyond it).

    ``None`` unless this process fingerprinted the airport's partition and
    a cache file stands under that fingerprint (read as a HIT, or written)
    — a companion is only ever kept BESIDE the reading it extends, so a
    run that caches no partition caches no companion either.  Read and
    written through :func:`read` / :func:`write` like the partition."""
    fp = _TAKEN.get((os.path.abspath(pack_root) if pack_root else "", str(icao or "")))
    path = _FILED.get(fp) if fp else None
    if not fp or not path:
        return None
    return path + suffix, _companion_key(fp, suffix, digest)


def filed(pack_root: str, icao: str) -> "tuple[str, str] | None":
    """``(cache file, fingerprint)`` of the partition this process
    fingerprinted for the airport, when a file STANDS under it (read as a
    HIT, or written) — the key a later process can :func:`revive` the same
    reading by (owner RULINGS 2026-10-04x (1): the object step builds the
    rebake plan from it).  ``None`` when this run kept no partition."""
    fp = _TAKEN.get((os.path.abspath(pack_root) if pack_root else "", str(icao or "")))
    path = _FILED.get(fp) if fp else None
    return (path, fp) if fp and path else None


def revive(path: str | None, fp: str | None, pack_root: str,
           icao: str) -> _t.Any | None:
    """:func:`read` for a caller that holds the KEY a build recorded
    (:func:`filed`) and not the loaded airport it was taken from: the
    payload under exactly ``fp``, or ``None`` — never another
    fingerprint's.  A revived reading is this process's reading of the
    airport from then on, so its companions (the extension cache) resolve
    as they do in the build that wrote it."""
    got = read(path, fp)
    if got is not None:
        _TAKEN[(os.path.abspath(pack_root) if pack_root else "", str(icao or ""))] = fp
    return got


def _companion_key(fp: str, suffix: str, digest: str) -> str:
    return hashlib.sha256(f"{fp}|{suffix}|{digest}".encode()).hexdigest()


#: What the companion caches did, as log lines, until whoever holds the
#: build's console takes them (:func:`companion_notes`) — the companions
#: are read deep under passes that carry no console (issue #395).
_NOTES: list[str] = []


def companion_note(label: str, state: str, where: str) -> None:
    """Leave ``[label] cache STATE where`` — a companion's HIT / MISS /
    WROTE / OFF in the partition line's own style — for the build's log.
    Log text only; nothing reads it back."""
    _NOTES.append(f"[{label}] cache {state} {where}")
    del _NOTES[:-32]            # a process with no console keeps the last few


def companion_notes() -> tuple[str, ...]:
    """The lines left since the last call, oldest first; they are TAKEN."""
    got = tuple(_NOTES)
    del _NOTES[:]
    return got


#: ``fingerprint -> {suffix: (digest, record, label)}``: companions HELD
#: until the partition under that fingerprint is written
#: (:func:`hold_companion`).
_HELD: dict[str, dict[str, tuple[str, _t.Any, str]]] = {}


def hold_companion(pack_root: str, icao: str, suffix: str, digest: str,
                   record: _t.Any, label: str = "") -> bool:
    """Keep ``record`` in memory as this airport's ``suffix`` companion,
    to be WRITTEN BY :func:`write` when — and only when — it writes the
    partition this process fingerprinted for the airport.

    For a companion derived BEFORE the partition is written and by a
    caller that cannot know whether the stage may write at all (issue
    #362: the connector topology).  A process that never writes the
    partition cache never writes the companion.  ``False`` when no
    fingerprint was taken for the airport (nothing is held)."""
    fp = _TAKEN.get((os.path.abspath(pack_root) if pack_root else "", str(icao or "")))
    if not fp:
        return False
    _HELD.setdefault(fp, {})[suffix] = (digest, record, label or suffix)
    return True


def pristine_stamps(pack_root: str) -> list[tuple[str, int, float, str]] | None:
    """``(relpath, size, mtime, read path)`` per pack ``.obj``, read at its
    PRISTINE state (module doc) — sorted by path, so the digest is
    order-stable.  ``None`` when the pack cannot be walked (nothing is
    then cached).  A plain picklable list: the tile build's parent takes
    it ONCE per pack root and hands it to every child (spec §B.4)."""
    from .pack import authored_source
    out: list[tuple[str, int, float, str]] = []
    try:
        for root, _dirs, files in os.walk(pack_root):
            for nm in files:
                if not nm.lower().endswith(".obj"):
                    continue
                live = os.path.join(root, nm)
                read, _restored = authored_source(live, pack_root)
                src = read or live
                st = os.stat(src)
                rel = os.path.relpath(live, pack_root)
                out.append((rel, int(st.st_size), float(st.st_mtime), src))
    except OSError:
        return None
    if not out:
        return None
    out.sort()
    return out


def _header(fp: str) -> dict[str, tuple[float, str | None]]:
    """``relpath -> (mtime, sha256)`` of the pristine files under ``fp`` —
    what :func:`read` checks an mtime-only change against."""
    return {rel: (mt, sha256_file_or_none(src)) for rel, _sz, mt, src in _STAMPS.get(fp, ())}


def _stamps_hold(fp: str, header: _t.Any) -> bool:
    """Every pristine file's mtime equals the header's, or — where only the
    mtime moved (the size is in the key) — its content hash does."""
    if not isinstance(header, dict):
        return False
    for rel, _sz, mt, src in _STAMPS.get(fp, ()):
        got = header.get(rel)
        if got is None:
            return False
        if got[0] == mt:
            continue
        if got[1] is None or sha256_file_or_none(src) != got[1]:
            return False
    return True


def _pack_root(airport) -> str:
    pack = getattr(airport, "pack", None)
    root = getattr(pack, "pack_root", None)        # a SceneryPack (#1630)
    if root is None:            # a bare record: the folder above its apt.dat
        apt = getattr(pack, "apt_dat_path", None)
        root = os.path.dirname(os.path.dirname(apt)) if apt else ""
    return root


def put_back(cache: _t.Any, payload: tuple) -> int:
    """A cached payload's reading put back on this run's ``ResourceCache``
    — ONE spelling for the patch build's HIT (``pipeline.build.pack_stage``)
    and the object step's revival (``rebake_screen.revived``).

    THE ONE ``ResourceCache`` IS PUT BACK WHERE THE PARTITION LEFT IT
    (owner RULINGS 2026-09-14v item 2): a hit that skips the pack reading
    leaves the cache EMPTY, and classify then re-runs ``read_objects`` (its
    ``placed["objects"]`` memo) and re-derives every skirt reading — 68 s
    that simply moved stage.  The placements and the small per-resource
    readings are restored; the parsed geometry is not cached and is
    re-parsed on demand.  The revived partition's members are RECIPES: they
    are bound to this run's cache.  Returns how many resource readings were
    restored."""
    objects, report, part, _clusters, derived = payload
    cache.placed["objects"] = (objects, report)
    n = cache.restore_derived(derived)
    geom = getattr(part, "geom", None)
    if geom is not None and hasattr(geom.members, "bind"):
        geom.members.bind(cache)
    return n


def read(path: str | None, fp: str | None) -> _t.Any | None:
    """The cached payload when ``path`` holds one under ``fp``, else
    ``None``.  Never raises: a corrupt or foreign cache is a miss."""
    if not path or not fp or not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass                        # a pre-deflate file, read as it is
        blob = pickle.loads(raw)
    except Exception:
        return None
    if not isinstance(blob, dict) or blob.get("fingerprint") != fp:
        return None
    if fp in _STAMPS and not _stamps_hold(fp, blob.get("pristine")):
        return None
    if fp in _DEMS:                     # a partition's own key (issue #382)
        if not _ground.holds(_DEMS[fp], blob.get("ground")):
            return None
        _GROUND[fp] = blob.get("ground")
    if blob.get("result") is not None:
        _FILED[fp] = path
    return blob.get("result")


def write(path: str | None, fp: str | None, result: _t.Any) -> bool:
    """Store ``result`` under ``fp``.  ``False`` (never an exception) when
    the write is refused or fails — a build never depends on it."""
    if not path or not fp:
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp%d" % os.getpid()
        with open(tmp, "wb") as fh:
            fh.write(zlib.compress(
                pickle.dumps({"fingerprint": fp, "pristine": _header(fp),
                              "resolved": _RESOLVED.get(fp),
                              "ground": _ground_record(fp),
                              "result": result},
                             protocol=pickle.HIGHEST_PROTOCOL), _ZLIB_LEVEL))
        os.replace(tmp, path)
        _FILED[fp] = path
        for suffix, (digest, record, label) in sorted(_HELD.pop(fp, {}).items()):
            if write(path + suffix, _companion_key(fp, suffix, digest), record):
                companion_note(label, "WROTE", path + suffix)
        return True
    except Exception:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False
