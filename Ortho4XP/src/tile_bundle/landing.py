"""Where a package or a tile bundle is WRITTEN before it gets its name.

#2407 follow-up (1.0.616): the save wrote ``<out>.tmp`` beside ``<out>``
and renamed it.  In a Dropbox folder (macOS File Provider) the rename
succeeded and, 8-17 s later, the provider put the old name back (an item
renamed while it uploads): the folder held only the ``.tmp`` and the app
said "Saved".  Measured on a 285 MB file: renamed in the synced folder it
reverted; written in a local folder and moved in under its final name it
stayed (60 s watched).

So the file is written HERE, in a private folder of the engine's own
temporary directory (never the user's folder), and :func:`land` moves it
into place under its final name in one step — a rename on one volume, or
a copy to the final name (synced to disk) across volumes — then checks,
after :data:`SETTLE_S`, that the file is there with its size.  No
``.tmp`` ever appears in the user's folder.
"""
from __future__ import annotations

import errno
import os
import shutil
import tempfile
import time
import uuid

import O4_File_Names as FNAMES

from . import BundleRefused

__all__ = ["SCRATCH_ENV", "SETTLE_ENV", "SETTLE_S", "RENAME_TRIES",
           "RENAME_WAIT_S", "scratch_path", "discard", "land"]

#: Overrides the folder the scratch folders are made in.
SCRATCH_ENV = "O4_EXPORT_SCRATCH_DIR"

#: Overrides :data:`SETTLE_S` (the test suite sets 0).
SETTLE_ENV = "O4_EXPORT_SETTLE_S"

#: Seconds between placing the file and checking it is still there.
SETTLE_S = 2.0

#: A refused rename (a file provider busy with the folder) is tried this
#: many times, this far apart.
RENAME_TRIES = 5
RENAME_WAIT_S = 1.0

#: A scratch folder this old belongs to no running save (a killed engine).
STALE_S = 24 * 3600.0


def _roots() -> list:
    override = os.environ.get(SCRATCH_ENV)
    if override:
        return [override]
    roots = [os.path.join(FNAMES.Tmp_dir, "package_export")] if FNAMES.Tmp_dir else []
    return roots + [os.path.join(tempfile.gettempdir(), "xptb_package_export")]


def _device(path: str):
    while path and not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent
    try:
        return os.stat(path or ".").st_dev
    except OSError:
        return None


def _root_for(out_path: str) -> str:
    """The first scratch root on ``out_path``'s volume (a rename lands
    it), else the first one (a copy lands it)."""
    roots, device = _roots(), _device(os.path.dirname(os.path.abspath(out_path)))
    return next((r for r in roots if _device(r) == device), roots[0])


def _sweep(root: str) -> None:
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        path = os.path.join(root, name)
        try:
            if time.time() - os.path.getmtime(path) > STALE_S:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def scratch_path(out_path: str) -> str:
    """A path to write ``out_path``'s file at: its name, in a new private
    folder outside the destination (stale folders of killed saves are
    removed on the way)."""
    root = _root_for(out_path)
    _sweep(root)
    folder = os.path.join(root, "%d.%s" % (os.getpid(), uuid.uuid4().hex[:8]))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, os.path.basename(out_path))


def discard(temporary: str) -> None:
    """Remove the private folder :func:`scratch_path` made."""
    shutil.rmtree(os.path.dirname(temporary), ignore_errors=True)


def _refused(out_path: str, cause: str) -> BundleRefused:
    return BundleRefused(
        "The package was written but could not be saved as %s in %s (%s). "
        "Nothing was saved. Try again, or save it to a folder that is not "
        "synced by Dropbox or iCloud and copy it there."
        % (os.path.basename(out_path), os.path.dirname(out_path), cause))


def _copy(temporary: str, out_path: str) -> None:
    """Across volumes: the bytes to the final name, synced to disk; a
    failure removes the partial file."""
    try:
        with open(temporary, "rb") as source, open(out_path, "wb") as target:
            shutil.copyfileobj(source, target, 8 << 20)
            target.flush()
            os.fsync(target.fileno())
    except BaseException:
        try:
            os.remove(out_path)
        except OSError:
            pass
        raise


def _move(temporary: str, out_path: str) -> None:
    for attempt in range(RENAME_TRIES):
        try:
            os.replace(temporary, out_path)
            return
        except OSError as error:
            if error.errno == errno.EXDEV:
                _copy(temporary, out_path)
                return
            if attempt + 1 == RENAME_TRIES:
                raise _refused(out_path, error.strerror or str(error)) from error
            time.sleep(RENAME_WAIT_S)


def _settle_s() -> float:
    try:
        return float(os.environ.get(SETTLE_ENV, SETTLE_S))
    except ValueError:
        return SETTLE_S


def land(temporary: str, out_path: str) -> None:
    """Move the finished ``temporary`` to ``out_path`` and check, after
    :data:`SETTLE_S`, that it is there with its size; the scratch folder
    is removed either way.

    :raises BundleRefused: the move was refused, or the file is gone or
        another size a moment later (a sync app moved it)."""
    try:
        expected = os.path.getsize(temporary)
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        _move(temporary, out_path)
        time.sleep(_settle_s())
        try:
            found = os.path.getsize(out_path)
        except OSError:
            raise _refused(out_path, "it was gone a moment later; a sync app "
                           "may have moved or renamed it") from None
        if found != expected:
            raise _refused(out_path, "a moment later it held %d of its %d bytes"
                           % (found, expected))
    finally:
        discard(temporary)
