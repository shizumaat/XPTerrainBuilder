"""THE PACK FILES A BUILD REWRITES, kept as they were until it completes.

Owner decision 2026-10-12 (#598): "A build stopped should restore any
modifications made to scenery packs."  The object stage re-seats a pack's
objects at the END of the mesh step; the masks and imagery steps follow,
and a build stopped anywhere in them leaves the tile's PREVIOUS scenery
active (RULINGS 2026-10-12h (3)) — over packs already seated for the
ground of the build that never finished.

The state to put back is the one from BEFORE THIS BUILD, which is not the
pristine pack: the previous completed build's seating is what matches the
scenery X-Plane still loads.  It cannot be recomposed — the stopped build
replaced the airport's recorded edits with its own and deleted the split
bodies the previous DSF names — so the stage copies each file aside
before its first write (:func:`snapshot`, called by the three writers:
``placement_write.apply_plan``, ``unpatched_pack.restore_airport``, the
engine's art-only write).  A stopped build, or the next build of a tile
whose last one was killed, puts the copies back (:func:`replay`); a
completed build throws them away (:func:`discard`).

Nothing here composes or encodes a DSF.  A file is overwritten only when
it is the bytes saved, or ``backup_state`` proves it is this app's own
write (the UI restore's rule); anything else is left and NAMED.

The journal lives under the tile's build directory:
``pack_journal_<tile>/journal.json`` plus the copies.  A body file is
named in it as the record names it — relative to the pack, with ``/`` —
so the two lists compare as text on every platform; the platform's
separator appears only where a file is opened.
"""
from __future__ import annotations

import contextlib
import dataclasses as _dc
import json
import os
import shutil
import tempfile
import threading
import typing as _t

from . import backup_state as _bs
from . import dsf_write as _dw
from .file_hash import sha256_file

__all__ = ["RESTORED", "UNPROVEN", "Replayed", "path_for", "begin", "end",
           "snapshot", "transaction", "pending", "journalled_dsfs", "replay", "discard"]

#: the pack's files are as they were before the build
RESTORED = "restored"
#: nothing was written over the DSF; ``Replayed.reason`` says why
UNPROVEN = "unproven"

_INDEX = "journal.json"
#: the journal directory of the object stage running in this process
_active: str | None = None
#: the :func:`transaction` folders open in this thread, outermost first:
#: a :func:`snapshot` inside one enlists its DSF (#1884 round 2 B2: one
#: write over this tile's DSF, the neighbours' and the home DSF a stale
#: guest row takes back)
_open = threading.local()


def _transactions() -> list:
    got = getattr(_open, "dirs", None)
    if got is None:
        got = _open.dirs = []
    return got


@_dc.dataclass(frozen=True)
class Replayed:
    """What :func:`replay` did about one pack DSF."""

    state: str
    pack_root: str
    dsf_path: str
    #: :data:`UNPROVEN` only — one sentence for the user
    reason: str = ""


def path_for(build_dir: str, tile_name: str) -> str:
    """The journal directory of one tile's build."""
    return os.path.join(build_dir, "pack_journal_" + tile_name)


def begin(build_dir: str, tile_name: str) -> str:
    """Open the journal for the object stage about to run.  Nothing is
    created until the first :func:`snapshot`."""
    global _active
    _active = path_for(build_dir, tile_name)
    return _active


def end() -> None:
    """The object stage is over: later writes (a user command) are not a
    build's and are not journalled."""
    global _active
    _active = None


def _read(journal: str) -> list:
    try:
        with open(os.path.join(journal, _INDEX), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return []
    entries = doc.get("entries") if isinstance(doc, dict) else None
    return [e for e in entries or [] if isinstance(e, dict)]


def _write(journal: str, entries: list) -> None:
    tmp = os.path.join(journal, _INDEX + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"entries": entries}, fh, indent=1, sort_keys=True)
    os.replace(tmp, os.path.join(journal, _INDEX))


def _rel(pack_root: str, path: str, _path=os.path) -> str:
    """A file of the pack as the record spells it: pack-relative, ``/``."""
    rel = _path.relpath(_path.abspath(path), _path.abspath(pack_root))
    return rel.replace(_path.sep, "/")


def _abs(pack_root: str, rel: str, _path=os.path) -> str:
    """The file a pack-relative name is, for a filesystem call."""
    return _path.join(pack_root, *rel.replace("\\", "/").split("/"))


def _stale_bodies(pack_root: str, recorded: _t.Iterable[str],
                  minted: _t.Iterable[str], before: _t.Iterable[str],
                  _path=os.path) -> list:
    """The body files to REMOVE when a stopped build is undone: the ones
    its record names (``recorded``, absolute paths) or it was about to
    write (``minted``, pack-relative) that were not there before the
    build (``before``, pack-relative).  Compared as pack-relative ``/``
    names; returned as paths for the platform."""
    names = {_rel(pack_root, p, _path) for p in recorded} | {
        str(m).replace("\\", "/") for m in minted}
    kept = {str(b).replace("\\", "/") for b in before}
    return [_abs(pack_root, name, _path) for name in sorted(names - kept)]


def snapshot(pack_root: str, dsf_path: str,
             new_bodies: _t.Iterable[str] = ()) -> None:
    """Keep this pack DSF, its record and its split bodies as they are
    NOW — once per DSF per build, before the caller's first write.  The
    index names the copies only after they are whole.  A no-op outside a
    build's object stage.

    ``new_bodies`` are the body files the caller is about to write (every
    call adds its own): the record names them only once the DSF write has
    got that far, and a build killed before it must still remove them.

    Inside an open :func:`transaction` the DSF is kept there too, so a
    raise anywhere in it puts this DSF back with the others."""
    new_bodies = list(new_bodies)
    if _active:
        _snapshot_into(_active, pack_root, dsf_path, new_bodies)
    for txn in _transactions():
        _snapshot_into(txn, pack_root, dsf_path, new_bodies)


def _snapshot_into(journal: str, pack_root: str, dsf_path: str,
                   new_bodies: _t.Iterable[str]) -> None:
    if not os.path.isfile(dsf_path):
        return
    dsf_path = os.path.abspath(dsf_path)
    entries = _read(journal)
    new_bodies = [_rel(pack_root, p) for p in new_bodies]
    for known in entries:
        if known.get("dsf") == dsf_path:
            if new_bodies:
                known["minted"] = sorted(set(known.get("minted") or [])
                                         | set(new_bodies))
                _write(journal, entries)
            return
    os.makedirs(journal, exist_ok=True)
    n = len(entries)
    entry = {"pack_root": os.path.abspath(pack_root), "dsf": dsf_path,
             "dsf_copy": f"{n}.dsf", "record_copy": None, "bodies": [],
             "minted": sorted(new_bodies)}
    shutil.copy2(dsf_path, os.path.join(journal, entry["dsf_copy"]))
    record = _bs.record_path_for(dsf_path)
    if os.path.isfile(record):
        entry["record_copy"] = f"{n}.record.json"
        shutil.copy2(record, os.path.join(journal, entry["record_copy"]))
    for k, body in enumerate(_dw.written_body_files(pack_root, dsf_path)):
        if os.path.isfile(body):
            shutil.copy2(body, os.path.join(journal, f"{n}.b{k}.obj"))
            entry["bodies"].append([_rel(pack_root, body), f"{n}.b{k}.obj"])
    _write(journal, entries + [entry])


@contextlib.contextmanager
def transaction(pack_root: str, dsf_path: str,
                new_bodies: _t.Iterable[str] = ()) -> _t.Iterator[None]:
    """ONE pack write, all or nothing.  The DSF, its record and the bodies
    it names are kept aside (as :func:`snapshot` keeps them for a build);
    a raise inside the block puts them back — the previous bodies first,
    then the DSF, then the ``new_bodies`` the write minted are removed —
    and re-raises.  Outside a build too: a failed encode must never leave
    a DSF naming the bodies the restore step removed.

    Every other DSF :func:`snapshot` is called for inside the block (in
    this thread) joins it: ONE transaction over a tile's DSF and the
    neighbour DSFs its write touches (#1884 round 2 B2)."""
    tmp = tempfile.mkdtemp(prefix="o4_pack_txn_")
    try:
        _snapshot_into(tmp, pack_root, dsf_path, new_bodies)
        _transactions().append(tmp)
        try:
            yield
        except Exception:
            # a stop (KeyboardInterrupt, a kill) is the build journal's
            # (:func:`replay`, #598): only a failed write is undone here
            _put_back_all(tmp)
            raise
        finally:
            _transactions().remove(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _put_back_all(journal: str) -> list:
    """Every DSF of ``journal`` put back (:func:`_put_back`); ``[(entry,
    reason)]``.  A body ANY of them named before is kept: two DSFs of one
    pack share ``objects/``, and a body one of them named before may be
    what the other minted (a body that changed tile, #1884)."""
    entries = _read(journal)
    before = {str(name) for e in entries for name, _copy in e.get("bodies") or []}
    out = []
    for entry in entries:
        try:
            reason = _put_back(journal, entry, before)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            reason = f"{exc}."
        out.append((entry, reason))
    _bs.invalidate_memo()
    return out


def pending(build_dir: str, tile_name: str) -> bool:
    """Whether a build of this tile rewrote a pack and did not complete."""
    return bool(_read(path_for(build_dir, tile_name)))


def journalled_dsfs(build_dir: str, tile_name: str) -> list:
    """The pack DSFs this tile's build in progress has rewritten (the
    step-reuse record stamps them, ``O4_Step_Reuse``)."""
    return sorted(str(e["dsf"]) for e in _read(path_for(build_dir, tile_name))
                  if e.get("dsf"))


def discard(build_dir: str, tile_name: str) -> None:
    """The build completed: its pack writes stand."""
    shutil.rmtree(path_for(build_dir, tile_name), ignore_errors=True)


def _put_back(journal: str, entry: dict,
              kept: _t.Collection[str] = ()) -> str:
    """One DSF's files as saved; ``""`` or why the DSF was left.
    ``kept``: the pack-relative bodies another DSF of the same journal
    named before (:func:`_put_back_all`), never removed."""
    dsf_path, pack_root = entry["dsf"], entry["pack_root"]
    saved = os.path.join(journal, str(entry.get("dsf_copy")))
    if not os.path.isfile(dsf_path):
        return ""                 # the pack's file is gone: nothing of ours
    if not os.path.isfile(saved):
        return "the copy kept before the build is missing."
    same = sha256_file(dsf_path) == sha256_file(saved)
    if not same:
        verdict = _bs.classify_dsf(dsf_path)
        if verdict.state not in (_bs.State.OURS, _bs.State.PRISTINE):
            return (f"{os.path.basename(dsf_path)} is no longer the file "
                    f"this build wrote.")
    recorded = _dw.written_body_files(pack_root, dsf_path)
    before = []
    # the bodies the previous DSF names FIRST, then the DSF, then the
    # bodies only the stopped build's DSF named: no moment at which the
    # DSF in place names a missing file
    for name, copy in entry.get("bodies") or []:
        body = _abs(pack_root, name)
        os.makedirs(os.path.dirname(body), exist_ok=True)
        shutil.copyfile(os.path.join(journal, copy), body)
        before.append(name)
    if not same:
        # a NEW mtime on purpose: the readers' text dump of this DSF is
        # keyed on it and was refreshed for the stopped build's file
        shutil.copyfile(saved, dsf_path + ".o4tmp")
        os.replace(dsf_path + ".o4tmp", dsf_path)
    _dw.remove_cut_files(_stale_bodies(
        pack_root, recorded, entry.get("minted") or [], [*before, *kept]),
        keep=_dw.other_dsf_files(pack_root, dsf_path))
    record = None
    if entry.get("record_copy"):
        with open(os.path.join(journal, entry["record_copy"]), "rb") as fh:
            record = fh.read()
    _bs.restore_record(dsf_path, record)
    return ""


def replay(build_dir: str, tile_name: str, *,
           allow_live_install: bool = False) -> tuple[Replayed, ...]:
    """Put every journalled pack file back and drop the journal.  Refuses
    a pack under a live X-Plane install without ``allow_live_install``,
    as every pack writer does (§3.5).  Never raises for one DSF: a file
    that cannot be put back is reported :data:`UNPROVEN`."""
    journal = path_for(build_dir, tile_name)
    for entry in _read(journal):
        dsf_path = str(entry.get("dsf") or "")
        if _dw.live_install_roots(dsf_path) and not allow_live_install:
            raise PermissionError(
                f"REFUSING to restore inside a live X-Plane installation: "
                f"{dsf_path!r} (spec §3.5 — a lane writes a COPY of the pack)")
    # one pack write lock per pack (``pack_lock``, #1884 round 2 B3)
    from . import pack_lock as _lock
    roots = sorted(r for r in {str(e.get("pack_root") or "")
                               for e in _read(journal)} if r and os.path.isdir(r))
    with contextlib.ExitStack() as stack:
        for root in roots:
            stack.enter_context(_lock.hold(
                root, allow_live_install=allow_live_install))
        done = _put_back_all(journal)
    out = [Replayed(UNPROVEN if reason else RESTORED,
                    str(e.get("pack_root") or ""), str(e.get("dsf") or ""),
                    reason) for e, reason in done]
    discard(build_dir, tile_name)
    return tuple(out)
