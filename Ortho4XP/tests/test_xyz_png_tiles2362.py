"""#2362: GSI elevation as PNG tiles (exact to 1 cm against the text
tiles), a bounded pool per provider, and 429 / 503 waited out.  A fake
HTTP layer; no network."""
from __future__ import annotations

import io
import os
import sys
import threading
import time
import types

import numpy
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import O4_Http_Pushback as PUSHBACK  # noqa: E402
import O4_Machine_Slots as SLOTS  # noqa: E402
import O4_UI_Utils as UI  # noqa: E402
from elevation_access import fetch_slots as FETCH_SLOTS  # noqa: E402
from elevation_access import rate_limit as RATE_LIMIT  # noqa: E402
from elevation_access.strategies import xyz_text_tiles as XYZ  # noqa: E402

BOX = (139.77, 35.545, 139.79, 35.56)


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    (tmp_path / "slots").mkdir()
    monkeypatch.setenv(SLOTS.ENV_DIR, str(tmp_path / "slots"))
    monkeypatch.setenv(SLOTS.ENV_CAPACITY, "16")
    monkeypatch.setenv("O4_NATIVE_STORE_DIR", "")
    monkeypatch.setattr(PUSHBACK, "_HOST_PAUSED_UNTIL", {})
    monkeypatch.setattr(RATE_LIMIT, "_THROTTLED", {})
    monkeypatch.setattr(FETCH_SLOTS, "_provider_fetch_slots", {})
    UI.red_flag = False
    yield
    UI.red_flag = False


def _png_bytes(metres):
    """Encode a metre array (nan = nodata) the way GSI does."""
    from PIL import Image

    x = numpy.where(numpy.isnan(metres), 2 ** 23,
                    numpy.round(numpy.nan_to_num(metres) * 100)).astype(
        numpy.int64)
    x = numpy.where(x < 0, x + 2 ** 24, x)
    rgb = numpy.stack([(x >> 16) & 255, (x >> 8) & 255, x & 255],
                      axis=-1).astype(numpy.uint8)
    buffer = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _text_of(metres):
    return "\n".join(
        ",".join("e" if numpy.isnan(v) else "%.2f" % v for v in row)
        for row in metres)


def _synthetic():
    rng = numpy.random.default_rng(2362)
    cents = rng.integers(-2 ** 23 + 1, 2 ** 23, size=(256, 256))
    metres = cents / 100.0
    metres[0, :8] = [0.0, 0.01, -0.01, -5.37, 3776.24, -83886.07,
                     83886.07, 12.34]
    metres[1, :5] = numpy.nan
    return metres


def test_png_decodes_bit_identical_to_the_text_tile():
    metres = _synthetic()
    from_png = XYZ._decode_png_tile(_png_bytes(metres))
    from_text = XYZ._decode_text_tile(_text_of(metres))
    assert from_png.dtype == from_text.dtype == numpy.float32
    assert numpy.array_equal(from_png.view(numpy.uint32),
                             from_text.view(numpy.uint32))
    assert (from_png[1, :5] == -32768.0).all()
    assert from_png[0, 3] == numpy.float32(-5.37)
    assert from_png[0, 5] == numpy.float32(-83886.07)


def test_png_nodata_colour_is_128_0_0():
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (256, 256), (128, 0, 0)).save(buffer, format="PNG")
    assert (XYZ._decode_png_tile(buffer.getvalue()) == -32768.0).all()


class _Server:
    """Fake HTTP: PNG and text tiles of one value, a concurrency gauge,
    and a scripted run of 429 / 503 answers first."""

    def __init__(self, value=42.5, png=True, pushback=(), delay=0.02):
        self.png = _png_bytes(numpy.full((256, 256), value))
        self.text = _text_of(numpy.full((256, 256), value)).encode()
        self.serve_png = png
        self.pushback = list(pushback)
        self.delay = delay
        self.lock = threading.Lock()
        self.in_flight = 0
        self.peak = 0
        self.urls = []

    def get(self, url, timeout=None):
        with self.lock:
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
            self.urls.append(url)
            pushed = self.pushback.pop(0) if self.pushback else None
        try:
            time.sleep(self.delay)
            if pushed:
                return types.SimpleNamespace(
                    status_code=pushed[0], content=b"",
                    headers=pushed[1])
            if url.endswith(".png"):
                if not self.serve_png:
                    return types.SimpleNamespace(status_code=200,
                                                 content=b"\x89PNG broken")
                return types.SimpleNamespace(status_code=200,
                                             content=self.png)
            return types.SimpleNamespace(status_code=200, content=self.text)
        finally:
            with self.lock:
                self.in_flight -= 1


def _mosaic(tmp_path, server, slots, png=True):
    from elevation_access.gdal_support import has_gdal

    if not has_gdal:
        pytest.skip("GDAL missing")
    strategy = XYZ.XyzTextTileStrategy()
    return strategy._mosaic_to_geotiff(
        server, "https://gsi.test/dem5a/{zoom}/{x}/{y}.txt", 15, BOX,
        str(tmp_path / "m.tif"),
        png_template=("https://gsi.test/dem5a_png/{zoom}/{x}/{y}.png"
                      if png else None),
        code="TESTGSI", slots=slots)


def test_the_pool_is_bounded_by_fetch_slots_and_uses_png(tmp_path):
    server = _Server()
    (path, missing, nodata) = _mosaic(tmp_path, server, slots=3)
    assert path and missing == 0 and nodata == 0
    assert 1 < server.peak <= 3
    assert all(url.endswith(".png") for url in server.urls)
    from elevation_access.gdal_support import gdal

    dataset = gdal.Open(path)
    values = dataset.GetRasterBand(1).ReadAsArray()
    assert (values == numpy.float32(42.5)).all()


def test_two_mosaics_share_the_provider_bound(tmp_path):
    server = _Server(delay=0.05)
    threads = [threading.Thread(target=_mosaic,
                                args=(tmp_path / str(n), server, 2))
               for n in range(3)]
    for n in range(3):
        (tmp_path / str(n)).mkdir()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert server.peak <= 2


def test_an_unreadable_png_falls_back_to_the_text_tile(tmp_path):
    server = _Server(value=-3.21, png=False)
    (path, missing, _nodata) = _mosaic(tmp_path, server, slots=2)
    assert path and missing == 0
    assert any(url.endswith(".txt") for url in server.urls)


@pytest.mark.parametrize("status", [429, 503])
def test_429_and_503_are_waited_out_with_retry_after(tmp_path, monkeypatch,
                                                     status):
    waits = []
    monkeypatch.setattr(PUSHBACK, "interruptible_sleep",
                        lambda s: waits.append(s) or True)
    monkeypatch.setattr(PUSHBACK, "host_pause_remaining", lambda _u: 0.0)
    paused = []
    monkeypatch.setattr(PUSHBACK, "pause_host",
                        lambda url, s: paused.append((url, s)))
    server = _Server(pushback=[(status, {"Retry-After": "7"})])
    (path, missing, _nodata) = _mosaic(tmp_path, server, slots=1)
    assert path and missing == 0          # the refused tile was asked again
    assert paused and paused[0][1] == 7.0
    # after a rate limit the provider is down to one connection
    assert "TESTGSI" in RATE_LIMIT._THROTTLED


def test_spent_rate_limit_waits_leave_the_tile_missing(tmp_path,
                                                       monkeypatch):
    monkeypatch.setattr(RATE_LIMIT, "RATE_LIMIT_WAITS_S", (0.0,))
    monkeypatch.setattr(PUSHBACK, "pause_host", lambda *_a: None)
    server = _Server(pushback=[(429, {})] * 4)
    (_path, missing, _nodata) = _mosaic(tmp_path, server, slots=1)
    assert missing >= 1


def test_the_shipped_japan_definition_records_png_and_politeness():
    path = os.path.join(os.path.dirname(__file__), "..", "Providers",
                        "Elevation", "JAPAN5M.elv")
    text = open(path, encoding="utf-8").read()
    assert "dem5a_png/{zoom}/{x}/{y}.png" in text
    assert "dem_png/{zoom}/{x}/{y}.png" in text
    slots = FETCH_SLOTS.provider_fetch_slots(
        dict(line.split("=", 1) for line in text.splitlines()
             if "=" in line and not line.startswith("#")))
    assert 4 <= slots <= 8
