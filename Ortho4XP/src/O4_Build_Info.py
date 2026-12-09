"""The build triple every bug report quotes: app version, engine version, commit.

A tester's "it broke in 1.0.347" does not identify a build — the app version,
the engine version and the commit are three independent numbers, and a beta
carries all three (docs/BETA-PLAN-20260916.md §1 B3).  Every release artifact
root carries ``VERSION.txt`` written by ``scripts/write_version_txt.sh``::

    app=1.0.347
    engine=1.50.1793
    sha=5883949f…

This module is the single reader of that file, and the fallback for a
development tree that has no artifact root: it never guesses a commit, it
says ``dev``.

The engine version is the one exception — ``src/O4_Version.py`` is imported
directly when it is importable, so a dev tree still reports a real engine
version rather than ``dev``.
"""

from __future__ import annotations

import os
import sys
from typing import NamedTuple

DEV = "dev"


class BuildInfo(NamedTuple):
    """app/engine/sha, each a version string or ``"dev"``."""

    app: str
    engine: str
    sha: str

    @property
    def short_sha(self) -> str:
        """The commit as an About box shows it: seven hex characters (and
        a ``-dirty`` marker); a non-sha value (``dev``) whole.  The Mac's
        ``BuildTriple.shortCommit``."""
        hex_len = 0
        while hex_len < len(self.sha) and self.sha[hex_len] in "0123456789abcdefABCDEF":
            hex_len += 1
        if hex_len < 7:
            return self.sha
        return self.sha[:7] + self.sha[hex_len:]

    def as_lines(self) -> str:
        """The three lines an About dialog shows and a bug report pastes:
        the Mac's ``BuildTriple.displayLines``, word for word."""
        return "App version: %s\nEngine version: %s\nCommit: %s" % (
            self.app, self.engine, self.short_sha)


def _artifact_roots() -> list[str]:
    """Directories that may hold the artifact's VERSION.txt, best first.

    Frozen (PyInstaller onedir): the executable sits AT the artifact root,
    beside VERSION.txt.  Source tree: the repo root two levels above this
    file, where a local ``scripts/write_version_txt.sh`` run would put one.
    """
    roots: list[str] = []
    if getattr(sys, "frozen", False):
        roots.append(os.path.dirname(os.path.realpath(sys.executable)))
    here = os.path.dirname(os.path.abspath(__file__))          # …/Ortho4XP/src
    engine_dir = os.path.dirname(here)                          # …/Ortho4XP
    roots.append(engine_dir)
    roots.append(os.path.dirname(engine_dir))                   # repo root
    return roots


def _read_version_txt() -> dict[str, str]:
    for root in _artifact_roots():
        path = os.path.join(root, "VERSION.txt")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        fields: dict[str, str] = {}
        for line in text.splitlines():
            key, sep, value = line.partition("=")
            if sep and value.strip():
                fields[key.strip().lower()] = value.strip()
        # A pre-B3 artifact carried the bare engine version on one line.
        # Honour it rather than reporting "dev" for a build that has one.
        if not fields:
            bare = text.strip()
            if bare:
                fields["engine"] = bare.splitlines()[0].strip()
        if fields:
            return fields
    return {}


def _engine_version() -> str:
    try:
        import O4_Version  # noqa: PLC0415 — optional in a frozen artifact
    except Exception:
        return ""
    return str(getattr(O4_Version, "version", "") or "")


def build_info() -> BuildInfo:
    """Read the triple. Never raises; unknown components read ``"dev"``."""
    fields = _read_version_txt()
    engine = fields.get("engine") or _engine_version() or DEV
    return BuildInfo(
        app=fields.get("app") or DEV,
        engine=engine,
        sha=fields.get("sha") or DEV,
    )


#: The Mac app's VERSION resource, read when no artifact stamped one.
_SOURCE_VERSION = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "Sources", "XPTerrainBuilder", "Resources", "VERSION")


def app_version() -> str:
    """The app version the Mac app's Settings shows (``AppVersion.current``):
    the artifact's stamp, else the source tree's VERSION file, else ``dev``."""
    stamped = build_info().app
    if stamped != DEV:
        return stamped
    try:
        with open(_SOURCE_VERSION, encoding="utf-8") as handle:
            return handle.read().strip() or DEV
    except OSError:
        return DEV
