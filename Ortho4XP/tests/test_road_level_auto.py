"""Auto road-smoothing mode (owner ruling 2026-07-27).

``road_level="auto"`` = level 1 tile-wide + full level-5 roads and the
airport rail classes fetched ONLY inside the airport elevation-inset
bounding boxes.  These tests cover the setting resolver, the inset-bbox
harvesting and the merged per-tile cache — headless, no network (the
Overpass call is monkeypatched).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import O4_Vector_Map as VMAP  # noqa: E402


def _write_stamped(path, header_attributes):
    """A cache file carrying the header a real layer writes: what the
    download manager validates before it installs the file."""
    import bz2

    stamp = "".join(' %s="%s"' % item
                    for item in (header_attributes or {}).items())
    with bz2.open(path, "wt", encoding="utf-8", newline="\n") as handle:
        handle.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                     '<osm version="0.6" generator="Ortho4XP"%s>\n</osm>'
                     % stamp)


class _Tile:
    lat = 35
    lon = -81

    def __init__(self, road_level):
        self.road_level = road_level


# ── resolver ─────────────────────────────────────────────────────────


def test_auto_resolves_to_level_one_plus_auto():
    assert VMAP.resolved_road_level(_Tile("auto")) == (1, True)
    assert VMAP.resolved_road_level(_Tile("AUTO ")) == (1, True)


def test_numeric_strings_and_ints_keep_tile_wide_levels():
    assert VMAP.resolved_road_level(_Tile("0")) == (0, False)
    assert VMAP.resolved_road_level(_Tile("5")) == (5, False)
    assert VMAP.resolved_road_level(_Tile(2)) == (2, False)


def test_garbage_reads_as_auto_not_crash():
    assert VMAP.resolved_road_level(_Tile("banana")) == (1, True)
    assert VMAP.resolved_road_level(_Tile(None)) == (1, True)


def test_missing_attribute_reads_as_auto():
    class _Bare:
        lat = 0
        lon = 0
    assert VMAP.resolved_road_level(_Bare()) == (1, True)


# ── inset-bbox layer ─────────────────────────────────────────────────


def _write_inset(dir_path: Path, stem: str, bbox_lonlat, sidecar=True):
    """A raster over ``bbox_lonlat``, with or without its json sidecar."""
    gdal = pytest.importorskip("osgeo.gdal")
    west, south, east, north = bbox_lonlat
    raster = gdal.GetDriverByName("GTiff").Create(
        str(dir_path / f"{stem}.tif"), 10, 10, 1, gdal.GDT_Float32)
    raster.SetGeoTransform(
        (west, (east - west) / 10, 0, north, 0, (south - north) / 10))
    raster = None
    if sidecar:
        (dir_path / f"{stem}.json").write_text(json.dumps(
            {"bounding_box_wgs84": bbox_lonlat}), encoding="utf-8", newline="")


def _boxes(*boxes):
    return [tuple(pytest.approx(v) for v in box) for box in boxes]


def test_auto_layer_queries_each_inset_bbox_and_caches(
        tmp_path, monkeypatch):
    inset_dir = tmp_path / "insets"
    inset_dir.mkdir()
    _write_inset(inset_dir, "A_usgs3dep", [-80.9, 35.1, -80.8, 35.2])
    _write_inset(inset_dir, "B_usgs3dep", [-80.5, 35.4, -80.4, 35.5])
    # A raster that cannot be read must be skipped, not crash.
    (inset_dir / "C_usgs3dep.tif").write_bytes(b"")
    (inset_dir / "C_usgs3dep.json").write_text("{}", encoding="utf-8", newline="")

    import O4_Airport_Elevation_Insets as INSETS
    import O4_File_Names as FNAMES
    monkeypatch.setattr(
        INSETS, "list_cached_inset_dems",
        lambda lat, lon, provider_codes=None: [
            str(inset_dir / "A_usgs3dep.tif"),
            str(inset_dir / "B_usgs3dep.tif"),
            str(inset_dir / "C_usgs3dep.tif"),
        ])
    cache_path = tmp_path / "+35-081_airport_small_roads.osm.bz2"
    monkeypatch.setattr(
        FNAMES, "osm_cached",
        lambda lat, lon, suffix: str(cache_path))

    # Pin the regional-extract backend off: this test asserts the
    # historic per-bbox Overpass loop, and without the pin the batched
    # extract attempt can serve the boxes from a real local store
    # (breaking the no-network/headless charter of this file).
    import O4_OSM_Extracts as EXTRACTS
    monkeypatch.setattr(
        EXTRACTS, "osm_xml_from_local_extracts", lambda *a, **k: None)

    seen_bboxes = []

    def _fake_query(queries, bbox, layer, tags_of_interest=None,
                    cached_file_name="", request_description=""):
        seen_bboxes.append(bbox)
        # level-5 road classes and the airport rail classes must all be
        # in the query set
        joined = ";".join(queries)
        assert '"highway"="track"' in joined
        assert '"highway"="service"' in joined
        assert '"railway"="siding"' in joined
        return 1

    written = []
    monkeypatch.setattr(VMAP.OSM, "OSM_query_to_OSM_layer", _fake_query)

    class _FakeLayer:
        def update_dicosm(self, *a, **k):
            raise AssertionError("no cache exists yet — must query")

        def write_to_file(self, path, header_attributes=None,
                          compressed=None):
            # The writer STAMPS the tag schema since RULINGS
            # 2026-09-17ad — auto_patch_v2 refuses an unstamped feed.
            written.append((path, dict(header_attributes or {})))
            _write_stamped(path, header_attributes)

    monkeypatch.setattr(VMAP.OSM, "OSM_layer", _FakeLayer)

    layer = VMAP._airport_auto_roads_layer(_Tile("auto"))
    assert layer is not None
    # bbox order is (lat_min, lon_min, lat_max, lon_max) — the Overpass
    # convention get_overpass_data expects.
    assert seen_bboxes == _boxes((35.1, -80.9, 35.2, -80.8),
                                 (35.4, -80.5, 35.5, -80.4))
    # written once, to a private temporary the download manager installs
    # at the cache path with one rename (#2258)
    assert len(written) == 1
    assert written[0][0].startswith(str(cache_path) + ".tmp-")
    assert cache_path.is_file()
    # stamped with the current tag schema, or the v2 reader refuses it
    assert written[0][1] == {
        "o4_tag_schema": VMAP.ROAD_CACHE_TAG_SCHEMA,
        "o4_airport_boxes": ("35.10000,-80.90000,35.20000,-80.80000;"
                             "35.40000,-80.50000,35.50000,-80.40000")}


def test_auto_layer_serves_all_boxes_from_extracts_in_one_pass(
        tmp_path, monkeypatch):
    """Regional extracts first: ONE batched filtering call covering every
    inset bbox, no Overpass query, merged cache still written."""
    inset_dir = tmp_path / "insets"
    inset_dir.mkdir()
    _write_inset(inset_dir, "A_usgs3dep", [-80.9, 35.1, -80.8, 35.2])
    _write_inset(inset_dir, "B_usgs3dep", [-80.5, 35.4, -80.4, 35.5])

    import O4_Airport_Elevation_Insets as INSETS
    import O4_File_Names as FNAMES
    import O4_OSM_Extracts as EXTRACTS
    monkeypatch.setattr(
        INSETS, "list_cached_inset_dems",
        lambda lat, lon, provider_codes=None: [
            str(inset_dir / "A_usgs3dep.tif"),
            str(inset_dir / "B_usgs3dep.tif"),
        ])
    cache_path = tmp_path / "+35-081_airport_small_roads.osm.bz2"
    monkeypatch.setattr(
        FNAMES, "osm_cached",
        lambda lat, lon, suffix: str(cache_path))

    extract_calls = []

    def _fake_extracts(statements, boxes, request_description=""):
        extract_calls.append((list(statements), list(boxes),
                              request_description))
        joined = ";".join(statements)
        assert '"highway"="track"' in joined
        assert '"railway"="siding"' in joined
        return b"<osm version='0.6'/>"

    monkeypatch.setattr(
        EXTRACTS, "osm_xml_from_local_extracts", _fake_extracts)
    monkeypatch.setattr(
        VMAP.OSM, "OSM_query_to_OSM_layer",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("extract-served run must not hit Overpass")))

    fed = []
    written = []

    class _FakeLayer:
        def update_dicosm(self, data, input_tags, target_tags):
            fed.append(data)

        def write_to_file(self, path, header_attributes=None,
                          compressed=None):
            # The writer STAMPS the tag schema since RULINGS
            # 2026-09-17ad — auto_patch_v2 refuses an unstamped feed.
            written.append((path, dict(header_attributes or {})))
            _write_stamped(path, header_attributes)

    monkeypatch.setattr(VMAP.OSM, "OSM_layer", _FakeLayer)

    layer = VMAP._airport_auto_roads_layer(_Tile("auto"))
    assert layer is not None
    # One call, both boxes batched (one filtering pass reads the extract
    # once instead of once per bbox).
    assert len(extract_calls) == 1
    assert extract_calls[0][1] == _boxes((35.1, -80.9, 35.2, -80.8),
                                         (35.4, -80.5, 35.5, -80.4))
    assert extract_calls[0][2] == "airport_small_roads"
    assert fed == [b"<osm version='0.6'/>"]
    # written once, to a private temporary the download manager installs
    # at the cache path with one rename (#2258)
    assert len(written) == 1
    assert written[0][0].startswith(str(cache_path) + ".tmp-")
    assert cache_path.is_file()
    # stamped with the current tag schema, or the v2 reader refuses it
    assert written[0][1] == {
        "o4_tag_schema": VMAP.ROAD_CACHE_TAG_SCHEMA,
        "o4_airport_boxes": ("35.10000,-80.90000,35.20000,-80.80000;"
                             "35.40000,-80.50000,35.50000,-80.40000")}


@pytest.mark.parametrize("boxes, sidecar", [
    (' o4_airport_boxes="35.10000,-80.90000,35.20000,-80.80000"', False),
    ("", True),
    (' o4_airport_boxes="35.40000,-80.50000,35.50000,-80.40000"', False),
    ("", False)])
def test_auto_layer_recycles_merged_cache(
        tmp_path, monkeypatch, boxes, sidecar):
    """A cache is recycled when it was fetched for the insets the tile has:
    it says so, or each has the json sidecar the boxes were once read from.
    One without the roads round a raster with no sidecar is fetched again
    (EFHK 60.326045, 24.951115: no service road, no tunnel)."""
    inset_dir = tmp_path / "insets"
    inset_dir.mkdir()
    _write_inset(inset_dir, "A_usgs3dep", [-80.9, 35.1, -80.8, 35.2], sidecar)

    import O4_Airport_Elevation_Insets as INSETS
    import O4_File_Names as FNAMES
    monkeypatch.setattr(
        INSETS, "list_cached_inset_dems",
        lambda lat, lon, provider_codes=None: [
            str(inset_dir / "A_usgs3dep.tif")])
    cache_path = tmp_path / "+35-081_airport_small_roads.osm.bz2"
    # STAMPED with the current tag schema: since RULINGS 2026-09-17ad the
    # cache is recycled ONLY when schema-current (auto_patch_v2 refuses a
    # stale or unstamped feed), so an unstamped fixture re-derives.
    import bz2 as _bz2
    with _bz2.open(str(cache_path), "wt", encoding="utf-8") as _fh:
        _fh.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                  '<osm version="0.6" o4_tag_schema="%s"%s>\n</osm>\n'
                  % (VMAP.ROAD_CACHE_TAG_SCHEMA, boxes))
    monkeypatch.setattr(
        FNAMES, "osm_cached",
        lambda lat, lon, suffix: str(cache_path))

    recycled = []

    class _FakeLayer:
        def update_dicosm(self, path, input_tags, target_tags):
            recycled.append(path)

        def write_to_file(self, path, header_attributes=None,
                          compressed=None):
            _write_stamped(path, header_attributes)

    import O4_OSM_Extracts as EXTRACTS
    monkeypatch.setattr(
        EXTRACTS, "osm_xml_from_local_extracts", lambda *a, **k: None)
    monkeypatch.setattr(VMAP.OSM, "OSM_layer", _FakeLayer)
    queried = []
    monkeypatch.setattr(
        VMAP.OSM, "OSM_query_to_OSM_layer",
        lambda queries, bbox, *a, **k: queried.append(bbox) or 1)

    assert VMAP._airport_auto_roads_layer(_Tile("auto")) is not None
    fetched = [] if sidecar or "35.10000" in boxes else _boxes((35.1, -80.9, 35.2, -80.8))
    assert queried == fetched
    assert recycled == ([] if fetched else [str(cache_path)])
    # and what was fetched is current now
    assert VMAP._airport_auto_roads_layer(_Tile("auto")) is not None
    assert queried == fetched


def test_auto_layer_none_without_insets(monkeypatch):
    import O4_Airport_Elevation_Insets as INSETS
    monkeypatch.setattr(
        INSETS, "list_cached_inset_dems",
        lambda lat, lon, provider_codes=None: [])
    assert VMAP._airport_auto_roads_layer(_Tile("auto")) is None
