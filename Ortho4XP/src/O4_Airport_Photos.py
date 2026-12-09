"""THE AIRPORT'S OWN PHOTOS: one set per airport, whichever tile builds it
(#1359, #2384; owner RULINGS 2026-10-26y, 2026-12-08g).

The terrain witness reads the orthophotos under an airport's footprint
(its boundary plus :data:`AIRPORT_MARGIN_M`), and the patch is stamped
with their digest (``o4_imagery``).  An airport straddling a tile edge is
built by every tile holding one of its runway thresholds, and each build
must read the SAME photos (12-08g: "everything under its footprint, from
both tiles"), or the second tile's patch, classify and planar keys miss.

So the set is a function of the airport alone:

* the WINDOW is the footprint in degrees, its margin taken at the
  airport's own latitude (never the building tile's);
* every 1-degree tile the window touches contributes the textures ITS
  assignment (``O4_DSF_Utils.zone_list_to_ortho_dico``, the tile's own
  settings) gives the window's blocks on it — the building tile read
  in memory, a neighbour from its config;
* that assignment's airport zoom (the sharper-imagery cover and the
  boundary zoom) is read off THIS airport only, so no other airport the
  building tile happens to hold moves the set;
* each photo has ONE path: the imagery folder of the tile holding its
  texture's centre (:func:`photo_path`).
"""

from __future__ import annotations

import copy
import math
import os

import O4_Airport_Modes as MODES
import O4_File_Names as FNAMES
import O4_Geo_Utils as GEO
import O4_UI_Utils as UI

__all__ = ["AIRPORT_MARGIN_M", "airport_textures", "is_plain_source", "photo_path"]

#: The witness reads the imagery this far beyond an airport's boundary (a
#: runway's safety area and its graded band run past the boundary).
AIRPORT_MARGIN_M = 500.0

# The window is rounded to this many decimal degrees, so two tiles'
# float sums of one boundary name the same blocks.
_WINDOW_DP = 9


def footprint_window(tile, boundary):
    """``(south, west, north, east)`` in degrees: ``boundary`` (``tile``-
    relative, as ``dico_airports`` holds it) plus :data:`AIRPORT_MARGIN_M`,
    the longitude margin at the footprint's own mid-latitude."""
    (xmin, ymin, xmax, ymax) = boundary.bounds
    south, north = tile.lat + ymin, tile.lat + ymax
    west, east = tile.lon + xmin, tile.lon + xmax
    dlat = AIRPORT_MARGIN_M * GEO.m_to_lat
    dlon = AIRPORT_MARGIN_M * GEO.m_to_lon((south + north) / 2)
    return tuple(round(v, _WINDOW_DP) for v in
                 (south - dlat, west - dlon, north + dlat, east + dlon))


def _window_tiles(window):
    (south, west, north, east) = window
    return [(lat, lon)
            for lat in range(math.floor(south), math.floor(north) + 1)
            for lon in range(math.floor(west), math.floor(east) + 1)]


def is_plain_source(code, imagery):
    """A provider fetched as itself: not a combined (or local combined)
    source.  Shared with ``O4_Imagery_Prefetch``."""
    return (code in imagery.providers_dict
            and code not in imagery.combined_providers_dict
            and code not in imagery.local_combined_providers_dict)


def _config_tile(lat, lon):
    """Tile ``(lat, lon)`` as its config sets it (a neighbour's settings)."""
    import O4_Config_Utils as CFG
    other = CFG.Tile(lat, lon, "")
    other.read_from_config()
    return other


def _owner_tile(tile, lat, lon, tile_of):
    if (lat, lon) == (int(tile.lat), int(tile.lon)):
        return copy.copy(tile)        # the assignment memoises on its tile
    return (tile_of or _config_tile)(lat, lon)


def _airport_alone(tile, name, entry, owner):
    """``{name: entry}`` with the boundary moved into ``owner``'s frame;
    a heliport the building tile grades stays admitted (12-08d)."""
    from shapely import affinity
    moved = dict(entry)
    moved["boundary"] = affinity.translate(
        entry["boundary"], tile.lon - owner.lon, tile.lat - owner.lat)
    if str(name).strip().upper() in MODES.patched_heliports(tile):
        moved[MODES.GRADED_HELIPORT] = True
    return {name: moved}


def _assignment(owner, alone):
    import O4_DSF_Utils as DSF
    return DSF.zone_list_to_ortho_dico(owner, alone)


def _window_blocks(window, owner):
    """The ``owner.mesh_zl`` block origins of ``window`` on ``owner``."""
    (south, west, north, east) = window
    south, north = max(south, owner.lat), min(north, owner.lat + 1)
    west, east = max(west, owner.lon), min(east, owner.lon + 1)
    if south > north or west > east:
        return []
    zl = int(owner.mesh_zl)
    (x0, y0) = GEO.wgs84_to_orthogrid(north, west, zl)
    (x1, y1) = GEO.wgs84_to_orthogrid(south, east, zl)
    return [(x, y) for x in range(x0, x1 + 1, 16) for y in range(y0, y1 + 1, 16)]


def _textures_on(owner, window, dico, imagery):
    if getattr(owner, "texture_mode", "full_ortho") == "default_xplane":
        return set()
    found = set()
    for block in _window_blocks(window, owner):
        texture = dico.get(block)
        if texture is not None and is_plain_source(texture[3], imagery):
            found.add(tuple(texture))
    return found


def airport_textures(tile, dico_airports, imagery=None, ortho_dico=None,
                     tile_of=None):
    """``{airport: [texture]}``: the plain-source textures under each
    airport's window, from every tile the window touches (the module's
    rule), highest zoom first; ``{}`` in the building tile's
    ``default_xplane`` texture mode.  A combined source's texture is left
    out (its mask layer is not one photo: the witness abstains there).
    Twins pass ``ortho_dico`` (one ``{(til_x, til_y): texture}`` for every
    tile) and ``tile_of(lat, lon)`` (a neighbour's settings)."""
    if getattr(tile, "texture_mode", "full_ortho") == "default_xplane":
        return {}
    if imagery is None:
        import O4_Imagery_Utils as imagery
    owners = {}
    out = {}
    for name, entry in (dico_airports or {}).items():
        boundary = entry.get("boundary") if isinstance(entry, dict) else None
        if boundary is None or boundary.is_empty:
            continue
        window = footprint_window(tile, boundary)
        found = set()
        for (lat, lon) in _window_tiles(window):
            if (lat, lon) not in owners:
                try:
                    owners[(lat, lon)] = _owner_tile(tile, lat, lon, tile_of)
                except Exception as error:
                    UI.vprint(1, "    Airport imagery: tile", lat, lon,
                              "not read:", error)
                    owners[(lat, lon)] = None
            owner = owners[(lat, lon)]
            if owner is None:
                continue
            dico = (ortho_dico if ortho_dico is not None else
                    _assignment(owner, _airport_alone(tile, name, entry, owner)))
            found |= _textures_on(owner, window, dico, imagery)
        if found:
            out[name] = sorted(found, key=lambda t: (-t[2], t[1], t[0], t[3]))
    return out


def photo_path(texture, imagery):
    """The orthophoto of ``texture`` in the imagery folder of the tile
    holding its centre: one path whichever tile asks."""
    (til_x, til_y, zoom, provider_code) = texture
    (lat, lon) = GEO.gtile_to_wgs84(til_x + 8, til_y + 8, zoom)
    return os.path.join(
        FNAMES.jpeg_file_dir_from_attributes(
            math.floor(lat), math.floor(lon), zoom,
            imagery.providers_dict[provider_code]),
        FNAMES.jpeg_file_name_from_attributes(til_x, til_y, zoom, provider_code))
