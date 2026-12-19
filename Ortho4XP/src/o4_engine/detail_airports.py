"""``detail_airports`` — the airports of the selected tiles, for the
Detail choice "Only these" (#2397 stage 1, capability ``detail_airports``).

The tile setting ``detail_airports`` names the airports to build in
detail (``O4_Airport_Modes.detail_airports``: every airport setting then
applies to exactly those).  Both Settings windows show it as a checklist
of the selected tiles' airports, largest first, and write the value
:func:`detail_value` composes.  Choosing "Only these" checks
``preselect``: the airports a map search picked the tiles by, else each
tile's largest airport.

Synchronous and offline: the rows come from the Global Airports index
cache (``O4_Airport_Index``), membership by extent
(``O4_Airport_Batch.airport_tiles``) and order by size
(``O4_Airport_Rank.rank_key``) — never the network.
"""
from __future__ import annotations

from typing import Iterable, List, Optional, Sequence

__all__ = ["detail_airports", "detail_value", "ROW_LIMIT"]

#: The longest checklist: a tile's largest airports (a checked one is
#: listed whatever its rank).
ROW_LIMIT = 80


def _tile_entries(tiles) -> dict:
    """code -> (index entry, its tiles among ``tiles``) for every index
    airport touching one of ``tiles``."""
    import O4_Airport_Batch as APTBATCH
    import O4_Airport_Index as AIRPORT_INDEX
    import O4_File_Names as FNAMES

    wanted = set(tiles)
    found: dict = {}
    for entry in AIRPORT_INDEX.load_index_cached(FNAMES.airport_index_cache()):
        touched = wanted.intersection(
            APTBATCH.airport_tiles(entry.lat, entry.lon, entry.extent))
        if touched:
            found.setdefault(str(entry.code).upper(), (entry, touched))
    return found


def _row(code: str, entry, checked: bool) -> dict:
    import O4_Airport_Rank as RANK

    size = int(entry.size_class)
    return {
        "code": code,
        "name": str(entry.name or ""),
        "size": (RANK.SIZE_CLASSES[size]
                 if 0 <= size < len(RANK.SIZE_CLASSES) else ""),
        "category": str(entry.category),
        "checked": checked,
    }


def detail_airports(tiles: Optional[Iterable[Sequence[int]]] = None,
                    value: Optional[str] = "",
                    searched: Optional[Iterable[str]] = None) -> dict:
    """The checklist for ``tiles`` (``[[lat, lon], ...]``) under the
    setting's current ``value``: ``{"airports": [{"code", "name", "size",
    "category", "checked"}], "preselect": [codes]}``, largest first
    (at most :data:`ROW_LIMIT` unchecked rows).  ``searched``: the codes
    a map search picked the tiles by."""
    import O4_Airport_Modes as MODES
    import O4_Airport_Rank as RANK

    tile_list = [(int(t[0]), int(t[1])) for t in (tiles or [])]
    chosen = MODES.detail_codes(value)
    found = _tile_entries(tile_list) if tile_list else {}
    ranked = sorted(found, key=lambda code: RANK.rank_key(
        code, found[code][0].size_class, found[code][0].runway_m))
    rows: List[dict] = []
    for rank, code in enumerate(ranked):
        if rank < ROW_LIMIT or code in chosen:
            rows.append(_row(code, found[code][0], code in chosen))
    # A listed code the index does not hold (another tile's, or a code
    # typed by hand) stays visible, so it can be unchecked.
    rows.extend({"code": code, "name": "", "size": "", "category": "",
                 "checked": True}
                for code in sorted(chosen.difference(found)))
    return {"airports": rows, "preselect": _preselect(
        tile_list, found, ranked, searched)}


def _preselect(tiles, found, ranked, searched) -> list:
    """The searched codes among the tiles' airports, else each tile's
    largest airport."""
    picked = [str(code).upper() for code in (searched or ())
              if str(code).upper() in found]
    if picked:
        return list(dict.fromkeys(picked))
    largest = []
    for tile in tiles:
        code = next((c for c in ranked if tile in found[c][1]), None)
        if code is not None and code not in largest:
            largest.append(code)
    return largest


def detail_value(checked: Iterable[str]) -> str:
    """The value a checklist writes: the checked codes, upper-cased,
    sorted and comma-separated (``""``: none checked)."""
    return ",".join(sorted({str(code).strip().upper()
                            for code in checked if str(code).strip()}))
