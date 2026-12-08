"""THE MODE PREDICATES of the two airport-selection settings — the core's
ONE spelling of the ``None`` / ``ICAO`` / ``All`` vocabulary.

Spec: ``docs/specs/insets-follow-patch-set-spec.md`` §A (rev 2), RULINGS
2026-09-18b as amended by 18c and 18e.  MOVED out of
``auto_patch/selection.py`` (#59): core modules, the v1 selector AND the v2
engine (``auto_patch_v2/airport/dem_production.py``) all read these, and v2
may import nothing of ``auto_patch``.  ``auto_patch.selection`` re-exports
every name, so its readers are unchanged.

PURITY: stdlib only (``O4_UI_Utils`` is read lazily, for a warning).
"""
from __future__ import annotations

__all__ = ["MODES", "MODE_RANK", "LEGACY_TRUE", "LEGACY_FALSE", "DEFAULT_MODE",
           "normalize_mode", "mode_admits", "resolved_auto_patch_mode",
           "resolved_inset_mode", "inset_keys", "INSET_EXCLUDED",
           "tile_inset_keys", "inset_admits", "patched_heliports",
           "tile_icao_keys", "GRADED_HELIPORT", "grades_heliport",
           "DETAIL_AIRPORTS", "detail_codes", "detail_airports",
           "tile_admits", "detail_restrict"]

#: Ordered weakest → strongest.  ``None`` < ``ICAO`` < ``All``.
MODES = ("None", "ICAO", "All")

#: Rank used by the ordered comparisons (§B.2 completion stamp).
MODE_RANK = {mode: index for (index, mode) in enumerate(MODES)}

#: Legacy scalar values a config file, a JSONL front end or an in-process
#: tile object may still carry, per key.  ``auto_patch`` was a bool long
#: before it became an enum (True ⇒ every airport); ``airport_elevation_insets``
#: became an enum on 2026-09-18 and the owner RULED its map (RULINGS 18e):
#: CHECKED/True ⇒ ``"ICAO"``, UNCHECKED/False ⇒ ``"None"`` (Off).
LEGACY_TRUE = {"auto_patch": "All", "airport_elevation_insets": "ICAO"}
LEGACY_FALSE = {"auto_patch": "None", "airport_elevation_insets": "None"}

#: Textual spellings of the legacy booleans a str-typed read produces.
_TRUE_TOKENS = ("True", "true", "1")
_FALSE_TOKENS = ("False", "false", "0")

#: What an unreadable value falls back to, per key.
DEFAULT_MODE = {"auto_patch": "ICAO", "airport_elevation_insets": "ICAO"}


def normalize_mode(value, key: str, *, warn=None) -> str:
    """*value* as one of :data:`MODES`, for the setting *key*.

    Accepts, from any source: a real bool; the three mode strings (any
    surrounding whitespace); the legacy string tokens ``"True"``/``"true"``/
    ``"1"`` and ``"False"``/``"false"``/``"0"``; ``None``/absent.  Anything
    else yields one warning through *warn* (a ``callable(str)``) and the
    key's default.

    :raises KeyError: if *key* is not a mode-valued setting.
    """
    default = DEFAULT_MODE[key]
    if value is None:
        return default
    if value is True:
        return LEGACY_TRUE[key]
    if value is False:
        return LEGACY_FALSE[key]
    text = str(value).strip()
    if text in MODES:
        return text
    if text in _TRUE_TOKENS:
        return LEGACY_TRUE[key]
    if text in _FALSE_TOKENS:
        return LEGACY_FALSE[key]
    if not text:
        return default
    if warn is not None:
        warn("   WARNING: %s=%r is not one of %s — using %r."
             % (key, value, "/".join(MODES), default))
    return default


def _ui_warn(message: str) -> None:
    try:
        import O4_UI_Utils as UI

        UI.vprint(1, message)
    except Exception:                                   # pragma: no cover
        print(message)


def mode_admits(code: str, mode: str) -> bool:
    """Does selection *mode* admit the airport identified by *code*?

    THE one spelling.  ``"None"`` admits nothing, ``"All"`` admits every
    (non-empty) identifier, ``"ICAO"`` admits a 4-letter alphabetic code.

    *code* is a CIFP identifier for the patch set and a ``dico_airports``
    KEY (ICAO / IATA / local_ref / NAME) for the inset set — deliberately
    different strings, the same predicate.  Under ``"ICAO"`` a 3-letter
    IATA key, an ``LP63``-class local ref and a ``"Pista de Lavre"`` name
    key all fail, which is exactly the 17-strip class of RULINGS 18b.
    """
    if mode not in MODES:
        mode = normalize_mode(mode, "auto_patch", warn=_ui_warn)
    if mode == "None":
        return False
    code = (code or "").strip()
    if not code:
        return False
    if mode == "All":
        return True
    return len(code) == 4 and code.isalpha()


def resolved_auto_patch_mode(tile) -> str:
    """``tile.auto_patch`` normalised (moved from ``O4_Vector_Map``)."""
    return normalize_mode(getattr(tile, "auto_patch", None), "auto_patch",
                          warn=_ui_warn)


def resolved_inset_mode(tile) -> str:
    """``tile.airport_elevation_insets`` normalised.

    ``"None"`` keeps the FULL old ``False`` meaning — master gate off,
    nothing fetched and nothing on disk used (owner OQ2, RULINGS 18e).
    """
    return normalize_mode(getattr(tile, "airport_elevation_insets", None),
                          "airport_elevation_insets", warn=_ui_warn)


#: A ``dico_airports`` record carrying this key (its value names why) is
#: never inset-selected, whatever the mode: a CLOSED apt.dat field with no
#: Custom Scenery pack for it (owner 2026-10-19; set by
#: ``O4_Airport_Apt_Identity``).
INSET_EXCLUDED = "inset_excluded"


def inset_keys(dico_airports, mode: str, heliports=(), only=None) -> list:
    """The ``dico_airports`` keys the inset selection *mode* admits.

    Tuple-keyed unnamed strips are skipped before the predicate, as the
    box builder already does; so is a record marked
    :data:`INSET_EXCLUDED`.  *heliports* (codes, see
    :func:`patched_heliports`) are admitted whatever their code unless
    *mode* is ``"None"`` (RULINGS 2026-12-08a).  *only* (codes, see
    :func:`detail_airports`) replaces the mode's code filter: exactly
    those codes, unless *mode* is ``"None"`` (#2397).
    """
    if mode not in MODES:
        mode = normalize_mode(mode, "airport_elevation_insets",
                              warn=_ui_warn)
    extra = ({str(code).strip().upper() for code in heliports}
             if mode != "None" else set())
    out = []
    for key in dico_airports:
        if not isinstance(key, str):
            continue
        record = dico_airports[key]
        if isinstance(record, dict) and record.get(INSET_EXCLUDED):
            continue
        code = str(key).strip().upper()
        if code in extra or _admits(code, mode, only):
            out.append(key)
    return out


# ── THE AIRPORTS TO BUILD IN DETAIL (#2397, stage 1) ─────────────────
#: The tile setting naming the airports to build in detail ("Only these"
#: of the Detail choice): comma-separated airport codes, or empty (the
#: default: no list, each setting's own mode decides).  When it names any,
#: EVERY airport-population reader admits exactly those codes wherever its
#: own setting is on -- the patch, the elevation inset and the approach
#: rings that follow it, the coastline band's tiers, the bathymetry
#: anchors, the sharper-imagery cover and flat-site prep -- and nothing
#: else on the tile: the rest builds at base detail with no airport fetch.
#: A setting that is off stays off.
DETAIL_AIRPORTS = "detail_airports"


def detail_codes(value) -> frozenset:
    """The upper-cased codes a ``detail_airports`` value names (commas or
    whitespace between them); empty for an empty or absent value."""
    text = str(value or "").replace(",", " ")
    return frozenset(token.strip().upper() for token in text.split()
                     if token.strip())


def detail_airports(tile):
    """The tile's airports to build in detail (:data:`DETAIL_AIRPORTS`),
    or ``None`` when it names none (each mode decides alone)."""
    return detail_codes(getattr(tile, DETAIL_AIRPORTS, "")) or None


def _admits(code, mode: str, only) -> bool:
    """*mode*'s code filter, or membership of *only* when it is a list."""
    if only is None:
        return mode_admits(code, mode)
    return mode != "None" and str(code or "").strip().upper() in only


def tile_admits(tile, code, mode: str) -> bool:
    """THE per-tile admit of one airport *code* under a setting's *mode*:
    ``"None"`` admits nothing; with the tile's :func:`detail_airports`,
    exactly those codes; else :func:`mode_admits`."""
    if mode not in MODES:
        mode = normalize_mode(mode, "auto_patch", warn=_ui_warn)
    return _admits(code, mode, detail_airports(tile))


def detail_restrict(tile, keys) -> list:
    """*keys* (airport codes or ``dico_airports`` keys) the tile's
    :func:`detail_airports` keeps: all of them when it names none, else
    the string keys it lists."""
    only = detail_airports(tile)
    if only is None:
        return list(keys)
    return [key for key in keys
            if isinstance(key, str) and key.strip().upper() in only]


def grades_heliport(candidate) -> bool:
    """Is the patch-selection *candidate* a CIFP-less heliport the tile
    grades?  THE one admit rule (RULINGS 2026-12-08f): any patch grades
    it -- the picker's auto patch (disposition ``"patch"``) or an applied
    user-edited / custom patch (``"manual"``, whatever the picker says)."""
    return (not getattr(candidate, "cifp_file", "")
            and getattr(candidate, "disposition", "") in ("patch", "manual"))


def patched_heliports(tile) -> frozenset:
    """The codes of the CIFP-less heliports this tile's derived patch
    selection (``tile.auto_patch_selection``) grades
    (:func:`grades_heliport`: the ``auto_patch_heliports`` picker of
    RULINGS 2026-12-07f, or an applied edited/custom patch, 12-08f).  A
    graded heliport is a graded airport to every ICAO-airport setting
    (RULINGS 2026-12-08a, 12-08d): elevation inset, sharper imagery,
    bathymetry anchor, flat-site prep.  Empty when no selection was
    derived (a neighbour tile read for its boundaries, a step run on its
    own)."""
    return frozenset(
        str(candidate.icao).upper()
        for candidate in (getattr(tile, "auto_patch_selection", None) or ())
        if grades_heliport(candidate))


def tile_inset_keys(tile, dico_airports) -> list:
    """THE tile's inset selection: :func:`inset_keys` under the tile's
    inset mode, plus the heliports its patch selection grades."""
    return inset_keys(dico_airports or {}, resolved_inset_mode(tile),
                      patched_heliports(tile), detail_airports(tile))


def inset_admits(tile, code) -> bool:
    """Does the tile's inset selection admit the airport *code*?"""
    mode = resolved_inset_mode(tile)
    code = str(code or "").strip().upper()
    return mode != "None" and (tile_admits(tile, code, mode)
                               or code in patched_heliports(tile))


#: A ``dico_airports`` record carrying this key is a heliport the tile's
#: patch selection grades, stamped by the vector step into the persisted
#: ``Data*.apt`` so a step run after a REUSED vector step (no derived
#: selection) still admits it (RULINGS 2026-12-08d).
GRADED_HELIPORT = "graded_heliport"


def tile_icao_keys(tile, dico_airports) -> list:
    """THE aerodromes an ``"ICAO"``-mode ``dico_airports`` consumer admits
    (the sharper-imagery cover, RULINGS 2026-12-08d): the keys whose
    ``key_type`` is ``"icao"``, plus the heliports the tile grades
    (:func:`patched_heliports`, or a record stamped
    :data:`GRADED_HELIPORT`); with :func:`detail_airports`, the listed
    keys instead."""
    if detail_airports(tile) is not None:
        # "Only these" (#2397): the listed airports, whatever their code.
        return detail_restrict(tile, dico_airports or {})
    heliports = patched_heliports(tile)
    return [key for (key, record) in (dico_airports or {}).items()
            if (isinstance(record, dict)
                and (record.get("key_type") == "icao"
                     or record.get(GRADED_HELIPORT)))
            or (isinstance(key, str) and key.strip().upper() in heliports)]
