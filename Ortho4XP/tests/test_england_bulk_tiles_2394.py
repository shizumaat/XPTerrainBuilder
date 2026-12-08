"""ENGLAND1M READS KEPT BULK TILES; A 429 RESTS THE ROUTE (#2394).

The Environment Agency's WCS answers a client over its quota with HTTP
429 on every GetCoverage for hours, and the band / fetch retry ladders
kept the quota tripped.  The same 1 m composite is published as 5 km
bulk tiles: ``tile_grid_http`` with ``fetch_mode=keep`` downloads each
covering tile once into ``Elevation_data/_native_tiles/<CODE>/``, the
``{os_grid_ref}`` token names it by Ordnance Survey square, the WCS
answers only through ``fallback_access_strategy``, and a 429 on either
route RESTS that route for the run (``rate_limit.rest_route``).
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, "src")

import O4_File_Names as FNAMES
from elevation_access import fetch_retry as FETCH_RETRY
from elevation_access import kept_tiles as KEPT_TILES
from elevation_access import rate_limit as RATE_LIMIT
from elevation_access.base import TransientFetchError
from elevation_access.gdal_support import has_gdal
from elevation_access.registry import ACCESS_STRATEGIES
from elevation_access.strategies import tile_grid_http as TILE_GRID
from elevation_access.strategies import wcs as WCS

EGCC_BOX = (-2.3228, 53.3248, -2.2370, 53.3759)

# discover() projects through osr and fetch() answers None without GDAL
# (the Linux CI installs no GDAL).
needs_gdal = pytest.mark.skipif(not has_gdal, reason="needs GDAL")


def _england(**extra):
    definition = {
        "code": "ENGLANDTEST",
        "access_strategy": "tile_grid_http",
        "tile_url_template": "https://example.invalid/tiles/{os_grid_ref}",
        "source_epsg": "27700",
        "tile_size_km": "5",
        "probe_mode": "none",
        "fetch_mode": "keep",
        "download_suffix": ".zip",
        "zip_member_glob": "_dtm_1m.tif",
        "max_tiles_per_airport": "16",
        "coverage_bbox": "-6.5,49.8,1.9,55.9",
    }
    definition.update(extra)
    return definition


@needs_gdal
def test_tiles_are_named_by_ordnance_survey_square():
    urls = [entry["url"] for entry in
            TILE_GRID.TileGridHttpStrategy().discover(_england(), EGCC_BOX)]
    assert urls == ["https://example.invalid/tiles/" + name
                    for name in ("SJ7580", "SJ7585", "SJ8080", "SJ8085")]


@needs_gdal
def test_a_box_past_the_tile_cap_is_declined_not_fetched():
    with pytest.raises(Exception) as caught:
        TILE_GRID.TileGridHttpStrategy().discover(
            _england(), (-2.5, 53.0, -1.5, 54.0))
    assert getattr(caught.value, "declined_by_cap", False)


@pytest.fixture
def kept_root(tmp_path, monkeypatch):
    monkeypatch.setattr(FNAMES, "Elevation_dir", str(tmp_path))
    return tmp_path


def test_a_kept_tile_is_downloaded_once(kept_root, monkeypatch):
    calls = []

    def download(definition, source, path, label, validate=None):
        calls.append(source["download_url"])
        with open(path, "wb") as handle:
            handle.write(b"tile")
        return True

    monkeypatch.setattr(KEPT_TILES, "download_whole", download)
    for _ in range(2):
        path = KEPT_TILES.obtain_kept_tile(
            _england(), "https://example.invalid/tiles/SJ7580",
            "SJ7580.zip", validate=lambda path: None)
    assert calls == ["https://example.invalid/tiles/SJ7580"]
    assert path == os.path.join(str(kept_root), "_native_tiles",
                                "ENGLANDTEST", "SJ7580.zip")
    assert open(path, "rb").read() == b"tile"


def test_a_rejected_kept_tile_is_downloaded_again(kept_root, monkeypatch):
    calls = []

    def download(definition, source, path, label, validate=None):
        calls.append(1)
        with open(path, "wb") as handle:
            handle.write(b"good")
        return True

    monkeypatch.setattr(KEPT_TILES, "download_whole", download)
    path = KEPT_TILES._kept_tile_path("ENGLANDTEST", "SJ7580.zip")
    os.makedirs(os.path.dirname(path))
    with open(path, "wb") as handle:
        handle.write(b"torn")
    KEPT_TILES.obtain_kept_tile(
        _england(), "https://example.invalid/tiles/SJ7580", "SJ7580.zip",
        validate=lambda p: None if open(p, "rb").read() == b"good"
        else "torn")
    assert calls == [1]


def test_a_404_tile_is_absent(kept_root, monkeypatch):
    monkeypatch.setattr(KEPT_TILES, "download_whole",
                        lambda *args, **kwargs: False)
    assert KEPT_TILES.obtain_kept_tile(
        _england(), "https://example.invalid/tiles/SV0000", "SV0000.zip"
    ) is None


def test_a_429_rests_the_tile_route_for_the_run(kept_root, monkeypatch):
    calls = []

    def download(*args, **kwargs):
        calls.append(1)
        error = TransientFetchError("ENGLANDTEST: tile answered HTTP 429")
        error.rate_limited = True
        raise error

    monkeypatch.setattr(KEPT_TILES, "download_whole", download)
    for _ in range(3):
        with pytest.raises(RATE_LIMIT.ProviderRateLimited):
            KEPT_TILES.obtain_kept_tile(
                _england(), "https://example.invalid/tiles/SJ7580",
                "SJ7580.zip")
    assert calls == [1]


def test_a_resting_route_is_never_retried():
    error = RATE_LIMIT.rest_route("ENGLANDTEST", "wcs", "HTTP 429")
    assert isinstance(error, TransientFetchError)
    assert not FETCH_RETRY._is_transient_fetch_error(error)
    with pytest.raises(RATE_LIMIT.ProviderRateLimited):
        RATE_LIMIT.raise_if_resting("ENGLANDTEST", "wcs")
    RATE_LIMIT.raise_if_resting("ENGLANDTEST", "bulk tiles")   # not resting
    with pytest.raises(RATE_LIMIT.ProviderRateLimited):
        RATE_LIMIT.raise_if_resting("ENGLANDTEST", "wcs", now=(
            RATE_LIMIT._RESTING[("ENGLANDTEST", "wcs")][0]
            + RATE_LIMIT.ROUTE_REST_S - 1))
    RATE_LIMIT.raise_if_resting("ENGLANDTEST", "wcs", now=(
        RATE_LIMIT._RESTING[("ENGLANDTEST", "wcs")][0]
        + RATE_LIMIT.ROUTE_REST_S + 1))


class _FallbackRoute:
    asked = []

    def fetch(self, definition, box, resolution, destination):
        _FallbackRoute.asked.append(definition["code"])
        return {"provider": definition["code"], "route": "fallback"}


@needs_gdal
@pytest.mark.parametrize("failure", [
    RATE_LIMIT.ProviderRateLimited("ENGLANDTEST", "bulk tiles", "429"),
    TransientFetchError("tile download died twice"),
])
def test_the_tiles_fall_back_to_the_named_route(monkeypatch, failure):
    monkeypatch.setitem(ACCESS_STRATEGIES, "fallback_test", _FallbackRoute)
    _FallbackRoute.asked = []

    def tiles(*args, **kwargs):
        raise failure

    strategy = TILE_GRID.TileGridHttpStrategy()
    monkeypatch.setattr(strategy, "_fetch_tiles", tiles)
    record = strategy.fetch(_england(fallback_access_strategy="fallback_test"),
                            EGCC_BOX, 1.0, "/nonexistent/EGCC_x.tif")
    assert record["route"] == "fallback"
    assert _FallbackRoute.asked == ["ENGLANDTEST"]


@needs_gdal
def test_without_a_fallback_the_tile_failure_is_raised(monkeypatch):
    strategy = TILE_GRID.TileGridHttpStrategy()

    def tiles(*args, **kwargs):
        raise TransientFetchError("tile download died twice")

    monkeypatch.setattr(strategy, "_fetch_tiles", tiles)
    with pytest.raises(TransientFetchError):
        strategy.fetch(_england(), EGCC_BOX, 1.0, "/nonexistent/EGCC_x.tif")


@pytest.mark.skipif(WCS.gdal is None, reason="requires GDAL")
def test_a_wcs_429_rests_the_wcs_route(tmp_path, monkeypatch):
    calls = []

    def translate(*args, **kwargs):
        calls.append(1)
        raise RuntimeError(
            "Malformed Result:\n<p>You are making too many requests.</p>\n"
            "May be caused by: HTTP error code : 429")

    monkeypatch.setattr(WCS.gdal, "Translate", translate)
    strategy = WCS.WcsStrategy()
    definition = {"code": "WCSTEST"}
    for _ in range(2):
        with pytest.raises(RATE_LIMIT.ProviderRateLimited):
            strategy._read_band(definition, None, EGCC_BOX, 10, 10,
                                str(tmp_path / "band.tif"))
    assert calls == [1]
