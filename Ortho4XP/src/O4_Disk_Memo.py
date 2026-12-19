"""A JSON memo on disk that outlives the engine process (#2408).

The stale-tile check asks the pack selector, the pack signature and the
object-pack reader about every built airport.  Their answers are keyed on
the size and date of every file they read, so they stay true across
engine runs; held only in memory, every app launch paid them again (517 s
on a 262-tile library).  A memo (:func:`at`) is one such file:

* read once per process and again only when another process rewrote it
  (its size and date moved);
* written atomically (a temporary file per process, then a rename); a
  failed write is silent — it is a cache, the next run computes again;
* inside :func:`deferred` a run of answers is written ONCE when the
  outermost block exits, merged into what is on disk then, so two
  processes writing it lose nothing but a race's last few answers.
"""
from __future__ import annotations

import contextlib
import json
import os
import threading

__all__ = ["at", "deferred", "read_json_dict"]

_LOCK = threading.Lock()
_MEMOS: dict = {}
_DEFER = threading.local()


def _identity(path: str):
    """The file's inode, size and date (a rename over it moves the inode)."""
    try:
        st = os.stat(path)
        return (st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def read_json_dict(path: str) -> dict:
    """The JSON object in ``path``, else ``{}`` (missing, unreadable or not
    an object).  Shared with ``o4_engine.storage_installed``."""
    try:
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


class _DiskMemo:
    """``{key: JSON value}`` kept in the file ``path`` (module doc).
    ``max_entries`` bounds it: the oldest answers go first."""

    def __init__(self, path: str, max_entries: int = 0):
        self.path = path
        self.max_entries = max_entries
        self._doc: dict = {}
        self._seen = ("never",)
        self._pending: dict = {}

    def _current(self) -> dict:
        identity = _identity(self.path)
        if identity != self._seen:
            self._doc = read_json_dict(self.path)
            self._doc.update(self._pending)
            self._seen = identity
        return self._doc

    def get(self, key: str, default=None):
        with _LOCK:
            return self._current().get(key, default)

    def put(self, key: str, value) -> None:
        with _LOCK:
            self._current()[key] = value
            self._pending[key] = value
        if getattr(_DEFER, "depth", 0):
            _DEFER.dirty.add(self)
        else:
            self.flush()

    def flush(self) -> None:
        """Merge the answers put since the last flush into the file."""
        with _LOCK:
            if not self._pending:
                return
            doc = read_json_dict(self.path)
            doc.update(self._pending)
            if self.max_entries and len(doc) > self.max_entries:
                for key in list(doc)[:len(doc) - self.max_entries]:
                    del doc[key]
            tmp = "%s.%d.tmp" % (self.path, os.getpid())
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
                    json.dump(doc, handle, separators=(",", ":"))
                os.replace(tmp, self.path)
            except OSError:
                return                  # a cache: the next run computes again
            self._doc, self._pending = doc, {}
            self._seen = _identity(self.path)


def at(path: str, max_entries: int = 0) -> _DiskMemo:
    """The process's one memo for ``path`` (module doc)."""
    with _LOCK:
        memo = _MEMOS.get(path)
        if memo is None:
            memo = _MEMOS[path] = _DiskMemo(path, max_entries)
        return memo


@contextlib.contextmanager
def deferred():
    """Write each memo put to on this thread once, when the outermost
    block exits (a check of hundreds of airports, not a write each)."""
    depth = getattr(_DEFER, "depth", 0)
    if not depth:
        _DEFER.dirty = set()
    _DEFER.depth = depth + 1
    try:
        yield
    finally:
        _DEFER.depth = depth
        if not depth:
            dirty, _DEFER.dirty = _DEFER.dirty, set()
            for memo in dirty:
                memo.flush()
