"""The automatic photo source of a tile (#2018, spec
``docs/specs/auto-imagery-provider-spec-20261113.md`` §1; owner
2026-11-13T02:00Z).

A World or flight drape, and a flight's full build, under the Fly pane's
"Automatic" photo source takes the national orthophoto service whose
extent covers the whole 1° tile, else Bing:

* :func:`candidates` -- the national layers of the combined sources
  (``Providers/*.comb``), in file order (the order the combined build
  paints them, top first), each with its extent; global layers are not
  candidates (the fallback is :data:`FALLBACK`).
* :func:`covered_fraction` -- how much of the tile an extent's mask sets
  (``O4_Imagery_Utils.has_data``).  A layer covers a tile at
  :data:`COVER_FRACTION`: a border or open-sea tile is drawn by Bing,
  since a national service is blank outside its country.
* :func:`choose` -- ``(provider, zoom level)``: the first covering
  candidate, else :data:`FALLBACK`, at the user's zoom raised to the
  provider's ``min_source_zl`` (#2017).
* :func:`answering` -- the provider while its server answers, else
  :data:`FALLBACK` (#2503): one short request, its answer shared by every
  tile for :data:`ANSWER_S` and handed to a drape's worker
  (:func:`answers`, :func:`take_answers`), so a tile and the blend of its
  neighbours read the same source.

Which provider covers a tile (:func:`provider_for`) is a pure function of
the shipped provider and extent files.
The registries must be loaded (the engine loads them at start,
``o4_engine.jsonl``).  No tile, airport or country is named here.
"""
from __future__ import annotations

import functools
import threading
import time
from typing import Dict, List, Tuple

import numpy
import O4_Imagery_Placeholder as PLACEHOLDER
import O4_Imagery_Sources as SOURCES
import O4_Imagery_Utils as IMG
import O4_UI_Utils as UI

__all__ = ["ANSWER_S", "AUTO", "FALLBACK", "COVER_FRACTION", "answering",
           "answers", "ask_again", "choose", "at_zoom", "note_failed",
           "take_answers"]

#: The ``fly_photo_source`` value meaning "choose per tile".
AUTO = "auto"
#: The provider of a tile no national layer covers (owner: "else Bing").
FALLBACK = "BI"
#: The share of the tile an extent's mask must set (the rest is the
#: mask's anti-aliased edge).
COVER_FRACTION = 0.99
#: Mask pixels per tile edge read for the fraction.
_MASK_PX = 64
_GLOBAL = ("global", "default")
#: Seconds a server's answer (or its silence) holds for the tiles after.
ANSWER_S = 900.0
_ASKING = threading.Lock()
#: ``{provider: (it answers, when that was learned)}``.
_ANSWERS: Dict[str, Tuple[bool, float]] = {}


def candidates() -> List[Tuple[str, str]]:
    """``[(layer code, extent code)]`` of every national layer of the
    combined sources, top first, each once."""
    out, seen = [], set()
    for comb in sorted(IMG.combined_providers_dict, key=str.lower):
        for layer in IMG.combined_providers_dict[comb]:
            code, extent = layer.get("layer_code"), str(layer.get("extent_code") or "")
            if (not extent or extent in _GLOBAL or extent.startswith("!")
                    or code not in IMG.providers_dict or code in seen
                    or extent not in IMG.extents_dict):
                continue
            seen.add(code)
            out.append((code, extent))
    return out


def covered_fraction(extent_code: str, lat: int, lon: int) -> float:
    """The fraction of tile (``lat``, ``lon``) the extent's mask sets."""
    try:
        mask = IMG.has_data((lon, lat + 1, lon + 1, lat), extent_code,
                            return_mask=True, mask_size=(_MASK_PX, _MASK_PX))
    except Exception:                   # a missing or unreadable mask
        return 0.0
    if mask is True:
        return 1.0
    if mask is False or mask is None:
        return 0.0
    return float((numpy.asarray(mask) >= 128).mean())


@functools.lru_cache(maxsize=4096)
def provider_for(lat: int, lon: int) -> str:
    """The provider code that draws tile (``lat``, ``lon``) under
    Automatic: the first candidate covering it, else :data:`FALLBACK`."""
    for code, extent in candidates():
        if covered_fraction(extent, int(lat), int(lon)) >= COVER_FRACTION:
            return code
    return FALLBACK


def choose(lat: int, lon: int, zoomlevel: int) -> Tuple[str, int]:
    """``(provider, zoom level)`` of tile (``lat``, ``lon``) under
    Automatic: :func:`provider_for` while it answers
    (:func:`answering`), at ``zoomlevel`` raised to the provider's
    ``min_source_zl`` (#2017)."""
    return at_zoom(answering(provider_for(int(lat), int(lon)), lat, lon),
                   zoomlevel)


def answering(code: str, lat: int, lon: int) -> str:
    """``code`` while its server answers, else :data:`FALLBACK`: asked for
    one small image, twice before it counts as silent, at most once per
    :data:`ANSWER_S`."""
    if code == FALLBACK or code not in IMG.providers_dict:
        return code
    with _ASKING:                   # the tiles beside wait for one answer
        ok = _known(code)
        if ok is None:
            ok, why = _ask(code, int(lat), int(lon))
            if not ok:
                time.sleep(1.0)
                ok, why = _ask(code, int(lat), int(lon))
            _ANSWERS[code] = (ok, time.monotonic())
            if not ok:
                UI.lvprint(1, "-> Background scenery: the photo source %s is "
                           "not available (%s) Automatic uses %s instead."
                           % (code, why, FALLBACK))
    return code if ok else FALLBACK


def _ask(code: str, lat: int, lon: int) -> Tuple[bool, str]:
    """``(it answers, else why not)``, from the middle of the tile when the
    source covers it: "nothing there" then counts against it.  A flight
    takes a source past its country (#2048): asked at the source's own
    middle, which may lie outside it too, so "nothing there" is an answer."""
    extent = dict(candidates()).get(code)
    covered = bool(extent) and covered_fraction(extent, lat, lon) >= COVER_FRACTION
    status, why = SOURCES.check_one(
        code, extent, point=(lat + 0.5, lon + 0.5) if covered else None)
    return status != "offline" or (not covered and "HTTP 404" in why), why


def _known(code: str):
    ok, at = _ANSWERS.get(code, (None, 0.0))
    return ok if time.monotonic() - at < ANSWER_S else None


def note_failed(code: str) -> bool:
    """Photos of ``code`` did not arrive: Automatic leaves it for
    :data:`ANSWER_S`.  True when that was not known already."""
    news = _known(code) is not False
    _ANSWERS[code] = (False, time.monotonic())
    return news


def ask_again() -> None:
    """A build failed: a server that answered before it is asked again."""
    for code in [c for c, (ok, _at) in list(_ANSWERS.items()) if ok]:
        _ANSWERS.pop(code, None)


def answers() -> Dict[str, bool]:
    """What is known now, for a worker process (:func:`take_answers`)."""
    return {code: _known(code) for code in list(_ANSWERS)
            if _known(code) is not None}


def take_answers(known: Dict[str, bool]) -> None:
    """In a worker: the engine's :func:`answers`."""
    now = time.monotonic()
    _ANSWERS.update({code: (bool(ok), now) for code, ok in known.items()})


def at_zoom(code: str, zoomlevel: int) -> Tuple[str, int]:
    """``(code, zoom level)``: ``zoomlevel`` raised to provider ``code``'s
    ``min_source_zl`` (#2017)."""
    floor = PLACEHOLDER.min_source_zl(IMG.providers_dict.get(code))
    return code, max(int(zoomlevel), floor or 0)


def forget() -> None:
    """Drop the cached answers (the registries were reloaded)."""
    provider_for.cache_clear()
    _ANSWERS.clear()
