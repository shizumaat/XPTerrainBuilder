"""Why a reusable build step runs again, in the words the log gives
(``O4_Step_Reuse.stale_reason``; #2404).

A rebuild after the user edits ONE airport's patch said "an airport's
apt.dat, CIFP or pack changed" — the words of the vector step's whole
``patches`` input, whatever part of it moved.  The reason now names the
airport and what changed: its patch edited, a custom patch added or
removed, its apt.dat/CIFP or its scenery pack.  The same naming covers a
patch file whose CONTENT changed under the step (an edit of a patch that
was already there), which reads as a changed output of the vector step.

Wording only: nothing here decides whether a step runs.
"""

from __future__ import annotations

import os

import O4_File_Names as FNAMES

__all__ = ["changed_words", "patch_set_words", "patch_output_words"]

#: at most this many changes are named; the rest are counted
_NAMED = 3

_KEY_WORDS = {
    "previous": "the step before it changed its files or inputs",
    "engine": "the engine version changed",
    "code": "the engine code changed",
    "auto_patch_cfg": "the auto-patch configuration changed",
    "osm": "the OpenStreetMap data changed",
    "scenery_packs": "scenery_packs.ini changed",
    "patch_sidecars": "a patch's road levels changed",
    "patches": "an airport's apt.dat, CIFP or pack changed",
    "insets": "the airport elevation insets changed",
    "inset_cifp": "an inset airport's CIFP changed",
}


def changed_words(key, live, recorded) -> str:
    """The step input ``key`` is ``live`` now and was ``recorded``: why
    the step runs, in a few words."""
    if key == "settings" and isinstance(live, dict):
        names = sorted(n for n in set(live) | set(recorded or {})
                       if live.get(n) != (recorded or {}).get(n))
        return "setting changed: " + ", ".join(names[:4])
    if key == "patches" and isinstance(live, dict) \
            and isinstance(recorded, dict):
        words = patch_set_words(live, recorded)
        if words:
            return words
    return _KEY_WORDS.get(key, key + " changed")


def _kind(name: str) -> tuple:
    """``(ICAO, kind)`` of a patch file name: ``edited`` (the patch
    editor's own), ``custom`` (any other manual patch) or ``auto``."""
    icao = FNAMES.patch_file_icao(name) or name
    if name == FNAMES.edited_patch_name(icao):
        return icao, "edited"
    if FNAMES.is_manual_patch_name(name):
        return icao, "custom"
    return icao, "auto"


def _added(name: str) -> str:
    icao, kind = _kind(name)
    if kind == "edited":
        return "%s's patch was edited (%s)" % (icao, name)
    if kind == "custom":
        return "a custom patch for %s was added (%s)" % (icao, name)
    return "%s's auto patch was added" % (icao,)


def _removed(name: str) -> str:
    icao, kind = _kind(name)
    if kind == "edited":
        return "%s's edited patch was removed (%s)" % (icao, name)
    if kind == "custom":
        return "the custom patch for %s was removed (%s)" % (icao, name)
    return "%s's auto patch was removed" % (icao,)


def _edited(name: str) -> str:
    icao, kind = _kind(name)
    if kind == "auto":
        return "%s's auto patch changed (%s)" % (icao, name)
    return "%s's patch was edited (%s)" % (icao, name)


def _sources(name: str, live: dict, recorded: dict) -> str:
    """What changed among the inputs a patch's stamp names."""
    icao = _kind(name)[0]
    if (live or {}).get("pack_dsfs") != (recorded or {}).get("pack_dsfs"):
        return "%s's scenery pack changed" % (icao,)
    return "%s's apt.dat or CIFP changed" % (icao,)


def _joined(parts: list) -> str:
    if len(parts) <= _NAMED:
        return "; ".join(parts)
    return "; ".join(parts[:_NAMED]) + "; and %d more" % (
        len(parts) - _NAMED)


def patch_set_words(live: dict, recorded: dict) -> str | None:
    """The vector step's ``patches`` input (``{patch file name: inputs}``)
    is ``live`` and was ``recorded``: which airport's patch changed and
    how, or ``None`` when no entry differs."""
    parts = [_added(n) for n in sorted(set(live) - set(recorded))]
    parts += [_removed(n) for n in sorted(set(recorded) - set(live))]
    parts += [_sources(n, live[n], recorded[n])
              for n in sorted(set(live) & set(recorded))
              if live[n] != recorded[n]]
    return _joined(parts) if parts else None


def patch_output_words(changed_paths, patch_paths) -> str | None:
    """The output files in ``changed_paths`` changed (content, added or
    removed): the words when every one of them is a patch file
    (``patch_paths``, the tile's patch folder as it is now or was
    recorded), else ``None`` (the caller's general words stand)."""
    changed = sorted(set(changed_paths))
    if not changed or any(p not in patch_paths for p in changed):
        return None
    return _joined([_edited(os.path.basename(p)) for p in changed])
