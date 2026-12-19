"""``inset_providers`` — the Settings picker of the airport inset
providers covering the selected tiles (#2395, capability
``inset_providers``).

``airport_elevation_providers`` is ``auto`` (every enabled inset provider
by priority) or an explicit comma-separated list of provider codes
(:func:`O4_Airport_Elevation_Insets.select_provider_definitions`).  Both
Settings windows show it as "Auto (best available)" plus one checkbox per
provider covering the tiles, in the ladder's order
(:func:`O4_Elevation_Ladder.providers_for_box`), and write the value
:func:`providers_value` composes: every provider checked is ``auto``,
otherwise the checked codes in that order.

Synchronous and cache-only: the coverage test reads the declared boxes
and the cached footprints, never the network.
"""
from __future__ import annotations

from typing import Iterable, List, Optional, Sequence

__all__ = ["inset_providers", "providers_value"]

AUTO = "auto"


def _label(definition) -> str:
    """``FABDEM (bare-earth GLO-30) · 30 m``: the display name, else the
    code, and the native resolution when the definition declares one."""
    name = str(definition.get("display_name") or definition["code"])
    try:
        metres = float(definition.get("native_resolution_m") or 0)
    except (TypeError, ValueError):
        metres = 0.0
    if metres <= 0:
        return name
    return "%s · %s m" % (name, ("%g" % metres))


def _covering(tiles: Sequence[Sequence[int]]) -> list:
    """The ranked providers reaching any of ``tiles`` (every enabled one
    when no tile is given: the global default's picker)."""
    import O4_Elevation_Ladder as LADDER

    if not tiles:
        return list(LADDER.ranked_providers(AUTO))
    covering = {
        definition["code"]
        for lat, lon in tiles
        for definition in LADDER.providers_for_box(
            (lon, lat, lon + 1, lat + 1), AUTO)
    }
    return [definition for definition in LADDER.ranked_providers(AUTO)
            if definition["code"] in covering]


def _chosen(value: Optional[str]) -> Optional[set]:
    """The codes an explicit value names, or ``None`` for ``auto``."""
    text = (value or AUTO).strip()
    if not text or text.lower() == AUTO:
        return None
    return {token.strip().upper() for token in text.split(",") if token.strip()}


def inset_providers(tiles: Optional[Iterable[Sequence[int]]] = None,
                    value: Optional[str] = AUTO) -> dict:
    """The picker's rows: ``{"providers": [{"code", "label",
    "resolution_m", "checked"}], "auto": bool}`` for ``tiles`` (``[[lat,
    lon], ...]``) and the setting's current ``value``."""
    tile_list = [(int(t[0]), int(t[1])) for t in (tiles or [])]
    chosen = _chosen(value)
    rows = []
    for definition in _covering(tile_list):
        code = definition["code"]
        resolution = definition.get("native_resolution_m")
        rows.append({
            "code": code,
            "label": _label(definition),
            "resolution_m": float(resolution) if resolution else None,
            "checked": chosen is None or code.upper() in chosen,
        })
    return {"providers": rows, "auto": chosen is None}


def providers_value(checked: Iterable[str], listed: Sequence[str]) -> str:
    """The value a picker writes: ``auto`` when every listed provider is
    checked (or none is: the picker never writes an empty list), else
    the checked codes in the listed order."""
    picked = set(checked)
    codes = [code for code in listed if code in picked]
    if not codes or len(codes) == len(listed):
        return AUTO
    return ",".join(codes)
