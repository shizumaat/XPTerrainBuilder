"""EXPORT PROGRESS AND CANCEL (#2407): what a package save is doing, and
the user's Cancel.

A save runs on one worker thread (the engine's Library worker, or the Qt
window's).  That thread installs a :class:`Reporter` (:func:`reporting`);
the save reads it with :func:`current` — a reporter that reports nothing
when none is installed — and calls :meth:`Reporter.report` as it reads
the tile's files and as it writes the package.  Each call first checks
the Cancel, so a cancelled save stops within one chunk and the writer
removes its ``.tmp`` (``package.write``).
"""
from __future__ import annotations

import contextlib
import threading
import time
import typing as _t

from . import BundleRefused

__all__ = ["CANCELLED", "READING", "WRITING", "Reporter", "Counted",
           "current", "reporting"]

#: The refusal a cancelled save raises (both apps show it as is).
CANCELLED = "Export cancelled; nothing was saved."

#: The two phases a save reports.
READING = "reading"
WRITING = "writing"

_LOCAL = threading.local()


class Reporter:
    """``send(phase=, done=, total=, files_done=, files_total=)`` at most
    every ``every`` seconds (and at each phase's start and end); ``cancel``
    the Event the user's Cancel sets."""

    def __init__(self, send: _t.Callable[..., None] | None = None,
                 cancel: threading.Event | None = None, every: float = 0.25):
        self.send = send or (lambda **_kw: None)
        self.cancel = cancel or threading.Event()
        self.every = every
        self._last = 0.0

    def check(self) -> None:
        """:raises BundleRefused: the user cancelled (:data:`CANCELLED`)."""
        if self.cancel.is_set():
            raise BundleRefused(CANCELLED)

    def report(self, phase: str, done: int, total: int, files_done: int,
               files_total: int, force: bool = False) -> None:
        self.check()
        now = time.monotonic()
        if force or done >= total or now - self._last >= self.every:
            self._last = now
            self.send(phase=phase, done=int(done), total=int(total),
                      files_done=int(files_done), files_total=int(files_total))


class Counted:
    """A file object over ``data`` whose every ``read`` reports
    ``on_read(bytes read)`` — what ``tarfile.addfile`` copies from."""

    def __init__(self, data: bytes, on_read: _t.Callable[[int], None]):
        self._data, self._at, self._on_read = data, 0, on_read

    def read(self, size: int = -1) -> bytes:
        end = len(self._data) if size is None or size < 0 else self._at + size
        chunk = self._data[self._at:end]
        self._at += len(chunk)
        self._on_read(len(chunk))
        return chunk


_NULL = Reporter()


def current() -> Reporter:
    """This thread's reporter (one that sends nothing when none is set)."""
    return getattr(_LOCAL, "reporter", None) or _NULL


@contextlib.contextmanager
def reporting(reporter: Reporter):
    """Install ``reporter`` on this thread for the ``with`` block."""
    before = getattr(_LOCAL, "reporter", None)
    _LOCAL.reporter = reporter
    try:
        yield reporter
    finally:
        _LOCAL.reporter = before
