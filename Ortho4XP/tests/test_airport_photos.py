"""Twins of the airport's own photo set (#1359, #2384; owner RULINGS
2026-10-26y, 2026-12-08g): a straddling airport reads ONE set on every tile
that builds it — every photo under its footprint, from both tiles, each at
one path.  Headless and offline: the real ortho assignment
(``O4_DSF_Utils.zone_list_to_ortho_dico``) on stand-in tiles."""
import os
import types

import O4_Airport_Photos as PHOTOS
import O4_File_Names as FNAMES
import O4_Geo_Utils as GEO
import O4_Imagery_Utils as IMG
import pytest
from auto_patch import provenance
from shapely import affinity
from shapely.geometry import box

SOUTH, NORTH = (45, 7), (46, 7)
#: an airport across the 46-degree line, in degrees
AIRPORT = box(7.48, 45.98, 7.52, 46.02)


def _tile(lat, lon, tmp_path, **kw):
    base = dict(lat=lat, lon=lon, mesh_zl=18, cover_zl=18, default_zl=16,
                default_website="NEW", zone_list=[], cover_extent=0.0,
                cover_approach_ft=0, cover_airports_with_highres="False",
                texture_mode="full_ortho",
                build_dir=str(tmp_path / ("%+03d%+04d" % (lat, lon))))
    base.update(kw)
    return types.SimpleNamespace(**base)


def _dico(tile):
    """The airport as ``tile``'s airports file holds it (tile-relative)."""
    return {"ZZZZ": {"key_type": "icao", "boundary": affinity.translate(
        AIRPORT, -tile.lon, -tile.lat)}}


@pytest.fixture
def tiles(tmp_path, monkeypatch):
    # a plain source no boundary-zoom probe can ask (offline)
    monkeypatch.setattr(IMG, "providers_dict", {
        "NEW": {"code": "NEW", "imagery_dir": "normal"}})
    monkeypatch.setattr(IMG, "combined_providers_dict", {})
    monkeypatch.setattr(IMG, "local_combined_providers_dict", {})
    monkeypatch.setattr(FNAMES, "Imagery_dir", str(tmp_path / "imagery"))
    # the two tiles' own settings differ: each half reads its own tile's
    south = _tile(*SOUTH, tmp_path)
    north = _tile(*NORTH, tmp_path, default_zl=17)
    by_key = {SOUTH: south, NORTH: north}
    return south, north, lambda lat, lon: by_key[(lat, lon)]


def test_both_tiles_read_one_photo_set(tiles):
    """12-08g: the set, its paths and its ``o4_imagery`` digest are the
    same on the two tiles that build the airport."""
    south, north, tile_of = tiles
    got_s = PHOTOS.airport_textures(south, _dico(south), tile_of=tile_of)["ZZZZ"]
    got_n = PHOTOS.airport_textures(north, _dico(north), tile_of=tile_of)["ZZZZ"]
    assert got_s == got_n
    paths_s = [PHOTOS.photo_path(t, IMG) for t in got_s]
    paths_n = [PHOTOS.photo_path(t, IMG) for t in got_n]
    assert paths_s == paths_n
    for path in paths_s[:3]:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(b"jpeg")
    assert provenance.imagery_identity(paths_s) == provenance.imagery_identity(paths_n)
    # everything under the footprint, from both tiles: each at its own
    # tile's zoom
    assert {t[2] for t in got_s} == {16, 17}


def test_the_set_is_both_halves(tiles):
    """Each tile alone would name only its own half; the set is their
    union, read off each tile's own assignment."""
    south, north, tile_of = tiles
    both = set(PHOTOS.airport_textures(south, _dico(south), tile_of=tile_of)["ZZZZ"])
    halves = set()
    for tile in (south, north):
        halves |= set(PHOTOS.airport_textures(
            tile, _dico(tile), tile_of=lambda lat, lon, t=tile: (
                t if (lat, lon) == (t.lat, t.lon) else None))["ZZZZ"])
    assert both == halves
    assert both - set(PHOTOS.airport_textures(
        south, _dico(south), tile_of=lambda lat, lon: None)["ZZZZ"])


def test_the_margin_is_taken_at_the_airport_latitude(tiles):
    south, north, _tile_of = tiles
    win_s = PHOTOS.footprint_window(south, _dico(south)["ZZZZ"]["boundary"])
    win_n = PHOTOS.footprint_window(north, _dico(north)["ZZZZ"]["boundary"])
    assert win_s == win_n
    mid = (AIRPORT.bounds[1] + AIRPORT.bounds[3]) / 2
    assert win_s[1] == pytest.approx(
        AIRPORT.bounds[0] - PHOTOS.AIRPORT_MARGIN_M * GEO.m_to_lon(mid))


def test_a_photo_has_one_path_in_the_tile_of_its_centre(tiles):
    (x, y) = GEO.wgs84_to_orthogrid(46.0005, 7.5, 18)
    path = PHOTOS.photo_path((x, y, 18, "NEW"), IMG)
    (lat, lon) = GEO.gtile_to_wgs84(x + 8, y + 8, 18)
    assert os.sep + FNAMES.short_latlon(int(lat // 1), int(lon // 1)) + os.sep in path
