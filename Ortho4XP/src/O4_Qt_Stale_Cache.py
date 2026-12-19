"""Last session's stale-tile verdicts for the Qt map (#2301).

The stale check (``o4_engine.library.tile_staleness``, #1958) takes
minutes on a large install in a fresh process (measured 2026-12-07: 517 s
cold, 15 s warm, 262 tiles against ~1,560 packs), so its pills filled in
long after the map opened.  The verdicts are kept beside the tile-scan
cache and keyed by the same folder pair; a launch draws them with the
cached tiles and the next check replaces them.  The Mac app's twin:
``Sources/XPTerrainBuilder/TileBadgeCache.swift``.
"""
from __future__ import annotations

import json
import os

__all__ = ["load", "save"]

VERSION = 1


def load(path, working_dir, custom_scenery_dir) -> dict:
    """``{(lat, lon): verdict}`` kept for this folder pair, else ``{}``."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return {}
    if (not isinstance(payload, dict) or payload.get("version") != VERSION
            or payload.get("working_dir") != str(working_dir or "")
            or payload.get("custom_scenery_dir") != str(custom_scenery_dir or "")):
        return {}
    out = {}
    for row in payload.get("stale") or []:
        try:
            out[(int(row["lat"]), int(row["lon"]))] = row
        except (TypeError, ValueError, KeyError):
            continue
    return out


def save(path, stale, working_dir, custom_scenery_dir) -> None:
    """Keep *stale* (``{(lat, lon): verdict}``).  Best effort: a cache
    that cannot be written costs the next launch its head start only."""
    payload = {"version": VERSION, "working_dir": str(working_dir or ""),
               "custom_scenery_dir": str(custom_scenery_dir or ""),
               "stale": list(stale.values())}
    try:
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle)
        os.replace(temporary, path)
    except Exception:
        pass
