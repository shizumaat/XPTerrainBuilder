"""A failed download is never a finished white photo (#2503): a real HTTP
server on this machine that answers, is down, times out, has nothing there,
or comes back; the photo source Automatic takes meanwhile; and the
stand-ins a tile the user builds is finished with."""
import http.server
import io
import os
import queue
import sys
import threading
import time
import types

import pytest
import requests
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import O4_DDS_Cache as DDSCACHE  # noqa: E402
import O4_File_Names as FNAMES  # noqa: E402
import O4_Http_Pushback as PUSHBACK  # noqa: E402
import O4_Imagery_Auto as AUTO  # noqa: E402
import O4_Imagery_OnDemand_Convert as CONVERT  # noqa: E402
import O4_Imagery_Placeholder as PLACEHOLDER  # noqa: E402
import O4_Imagery_Utils as IMG  # noqa: E402
import O4_Tile_Failures as FAILURES  # noqa: E402
import O4_Tile_Utils as TILE  # noqa: E402
import O4_UI_Utils as UI  # noqa: E402

ATTRS = (32, 48, 15, "FAKE")            # with drop 3: a 2 x 2-part photo


def _jpeg(colour):
    out = io.BytesIO()
    Image.new("RGB", (256, 256), colour).save(out, format="JPEG")
    return out.getvalue()


@pytest.fixture
def server(monkeypatch, tmp_path):
    """``server.answer(path) -> status`` (200 sends a green tile)."""
    state = types.SimpleNamespace(answer=lambda path: 200, asked=[],
                                  colour="green")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            state.asked.append(self.path)
            status = state.answer(self.path)
            colour = "blue" if self.path.startswith("/BI/") else state.colour
            body = _jpeg(colour) if status == 200 else b"no"
            self.send_response(status)
            self.send_header("Content-Type",
                             "image/jpeg" if status == 200 else "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *_a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("O4_IMAGERY_FETCHER", "threads")
    monkeypatch.setattr(PUSHBACK, "BACKOFF_BASE", 0.001)
    monkeypatch.setattr(FNAMES, "Imagery_dir", str(tmp_path / "Orthophotos"))
    monkeypatch.setattr(IMG, "blank_imgs", {})
    monkeypatch.setattr(UI, "red_flag", 0)
    monkeypatch.setitem(IMG.providers_dict, "FAKE", {
        "code": "FAKE", "request_type": "tms", "grid_type": "webmercator",
        "epsg_code": "3857", "tile_size": 256, "imagery_dir": "normal",
        "timeout": 0.5, "max_threads": 4,
        "resolutions": [156543.03 / 2 ** z for z in range(20)],
        "top_left_corner": [(-20037508.34, 20037508.34)] * 20,
        "color_filters": "none",
        "url_template": "http://127.0.0.1:%d/{zoom}/{x}/{y}"
                        % httpd.server_port})
    monkeypatch.setitem(IMG.providers_dict, "BI", {
        **IMG.providers_dict["FAKE"], "code": "BI",
        "url_template": "http://127.0.0.1:%d/BI/{zoom}/{x}/{y}"
                        % httpd.server_port})
    AUTO._ANSWERS.clear()
    yield state
    AUTO._ANSWERS.clear()
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def tile(tmp_path):
    return types.SimpleNamespace(lat=45, lon=9, build_dir=str(tmp_path),
                                 imagery_on_demand=False)


def _path(tile):
    return os.path.join(*IMG._source_jpeg_location(tile, *ATTRS, drop=3))


def _slow(path):
    time.sleep(1.0)
    return 200


@pytest.mark.parametrize("answer", [
    lambda path: 503,
    lambda path: 500,
    _slow,
    lambda path: 503 if path.endswith("/6") else 200,      # half of it
], ids=["503", "500", "time-out", "partial"])
def test_a_photo_that_did_not_arrive_is_not_saved_and_asked_again(
        server, tile, answer):
    server.answer = answer
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 0
    assert os.listdir(os.path.dirname(_path(tile))) == []
    server.answer = lambda path: 200                       # back again
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 1
    asked = len(server.asked)
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 1
    assert len(server.asked) == asked, "a good photo is not fetched again"


def test_a_blank_area_is_saved_once(server, tile):
    server.answer = lambda path: 404
    IMG.providers_dict["FAKE"]["grid_type"] = "none"       # no coarser zoom
    path = _path(tile)
    os.makedirs(os.path.dirname(path))
    # the bbox route's answer, part by part
    assert IMG.get_wmts_image(12, 4, 6, IMG.providers_dict["FAKE"],
                              requests.Session())[0] == IMG.BLANK
    IMG.providers_dict["FAKE"]["grid_type"] = "webmercator"
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 1
    assert IMG.photo_state(path) == "present"
    assert IMG.blank_imgs == {"+45+009": {os.path.basename(path): "FAKE"}}
    asked = len(server.asked)
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 1
    assert len(server.asked) == asked


def test_a_white_answer_is_kept_too(server, tile):
    """A map service sends a white image outside its country."""
    server.colour = "white"
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 1
    assert IMG.photo_state(_path(tile)) == "present"


@pytest.mark.parametrize("size", [512, 1024, 4096])
def test_a_white_photo_of_an_old_failure_is_replaced(server, tile, size):
    path = _path(tile)
    os.makedirs(os.path.dirname(path))
    Image.new("RGB", (size, size), "white").save(path)     # as it was saved
    assert IMG.photo_state(path) == "absent"
    server.answer = lambda _path: 503
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 0
    assert os.path.isfile(path), "nothing is deleted while it is down"
    server.answer = lambda _path: 200
    assert IMG.build_jpeg_ortho(tile, *ATTRS, drop=3) == 1
    assert Image.open(path).getpixel((9, 9))[0] < 50


def test_a_flat_photo_is_not_white(tmp_path):
    path = str(tmp_path / "sea.jpg")
    Image.new("RGB", (512, 512), (10, 30, 60)).save(path)
    assert IMG.photo_state(path) == "present"


@pytest.mark.parametrize("drape, words", [
    (False, " for tile +45+009"), (True, " for background scenery +45+009")])
def test_the_messages_name_the_tile(server, tile, capsys, drape, words):
    tile.background_scenery = drape
    server.answer = lambda path: 500
    IMG.build_jpeg_ortho(tile, *ATTRS, drop=3)
    lines = [line for line in capsys.readouterr().out.splitlines()
             if "orthophoto" in line or "Part of image" in line]
    assert len(lines) == 2 and all(words in line for line in lines)
    assert "FAKE" in lines[1]


# --- the source Automatic takes ---------------------------------------------
@pytest.fixture
def automatic(server, monkeypatch):
    monkeypatch.setattr(AUTO, "provider_for", lambda lat, lon: "FAKE")
    monkeypatch.setattr(AUTO, "candidates", lambda: [("FAKE", "Fakeland")])
    monkeypatch.setattr(AUTO, "covered_fraction",
                        lambda extent, lat, lon: float(lon < 20))
    monkeypatch.setattr(AUTO.time, "sleep", lambda s: None)
    monkeypatch.setattr(AUTO.SOURCES, "STATUS_TIMEOUT_S", 0.5)
    return server


@pytest.mark.parametrize("answer", [lambda path: 503, lambda path: 404],
                         ids=["503", "nothing there"])
def test_automatic_takes_bing_while_the_server_is_down(automatic, answer):
    automatic.answer = answer
    assert AUTO.choose(45, 9, 16) == ("BI", 16)
    assert AUTO.choose(44, 10, 16) == ("BI", 16)
    assert len(automatic.asked) == 2, "one check, shared by the tiles"
    automatic.answer = lambda path: 200
    AUTO._ANSWERS["FAKE"] = (False, time.monotonic() - AUTO.ANSWER_S - 1)
    assert AUTO.choose(45, 9, 16) == ("FAKE", 16)          # back again


def test_a_flight_past_the_country_keeps_a_server_that_answers(automatic):
    """#2048: the departure's source is used beyond its own extent."""
    automatic.answer = lambda path: 404
    assert AUTO.answering("FAKE", 45, 30) == "FAKE"
    AUTO._ANSWERS.clear()
    automatic.answer = lambda path: 503
    assert AUTO.answering("FAKE", 45, 30) == "BI"


def test_a_server_that_falls_silent_is_left_for_bing(automatic):
    assert AUTO.choose(45, 9, 16) == ("FAKE", 16)
    assert AUTO.answers() == {"FAKE": True}
    assert AUTO.note_failed("FAKE") and not AUTO.note_failed("FAKE")
    assert AUTO.choose(45, 9, 16) == ("BI", 16)
    known = AUTO.answers()
    AUTO._ANSWERS.clear()
    AUTO.take_answers(known)                               # in the worker
    assert AUTO.choose(44, 10, 16) == ("BI", 16)
    assert len(automatic.asked) == 1


@pytest.mark.parametrize("picked", ["auto", "FAKE"])
def test_a_drape_with_missing_photos_is_not_drawn(
        automatic, monkeypatch, tmp_path, picked):
    from o4_engine import world_job_run as RUN
    warned = []
    folder = tmp_path / "drape"
    folder.mkdir()
    monkeypatch.setattr(RUN, "_settings", lambda: {"fly_photo_source": picked})
    monkeypatch.setattr(RUN, "_recalled", lambda *a: False)
    monkeypatch.setattr(RUN.WORLD, "staging_root", lambda: str(tmp_path))
    monkeypatch.setattr(RUN.UI, "loud_warning", warned.append)
    monkeypatch.setattr(RUN.DRAPE_PROCESS, "run", lambda **k: {
        "tile": str(folder), "failed": 3, "squares": 204})
    source = RUN.photo_source((45, 9))
    assert source == ("FAKE", 16)
    with pytest.raises(RuntimeError, match="3 of the 204 .*[+]45[+]009"):
        RUN.drape_tile((45, 9), *source)
    assert not folder.exists()
    if picked == "auto":                    # the second try takes Bing
        assert RUN.photo_source((45, 9))[0] == "BI" and not warned
    else:
        assert RUN.photo_source((45, 9))[0] == "FAKE"
        assert len(warned) == 1 and "FAKE" in warned[0]


# --- a tile the user builds: stand-ins ---------------------------------------


SQUARES = [(32, 48), (48, 48), (64, 48)]


@pytest.fixture
def build(server, monkeypatch, tmp_path):
    """``build(code, **tile values)``: the imagery step's downloads and
    conversions of :data:`SQUARES` (1024 px, from zoom 13); the tile and the
    step's stats."""
    monkeypatch.setattr(FNAMES, "data_path",
                        lambda relative: str(tmp_path / "data" / relative))
    monkeypatch.setattr(TILE, "SILENT_AFTER_S", 0.0)
    monkeypatch.setattr(PLACEHOLDER.REGIONS, "tile_on_demand", lambda t: True)
    monkeypatch.setattr(TILE.UNPATCHED, "record_degraded",
                        lambda tile, step, rows: setattr(tile, "rows", rows))
    (tmp_path / "textures").mkdir()

    def run(code="FAKE", **values):
        tile = types.SimpleNamespace(**{**dict(
            lat=45, lon=9, build_dir=str(tmp_path), imagery_on_demand=True,
            placeholder_zl_drop=2, mask_zl=14, default_zl=15, default_website=code,
            texture_mode="full_ortho", imprint_masks_to_dds=False,
            sea_nodata_fill=False, color_harmonization=False), **values})
        (downloads, converts, stats) = (queue.Queue(), queue.Queue(), {})
        for square in SQUARES:
            if PLACEHOLDER.needs_build(tile, _dds(tile, square, code)):
                downloads.put((*square, 15, code))
        TILE.download_textures(tile, downloads, converts, workers=1,
                               stats=stats)
        while not converts.empty():
            IMG.convert_texture(*converts.get())
        TILE.warn_if_imagery_incomplete(tile)
        return tile, stats
    return run


def _dds(tile, square, code="FAKE"):
    return os.path.join(tile.build_dir, "textures",
                        FNAMES.dds_file_name_from_attributes(*square, 15, code))


def _shows(tile, square, code="FAKE"):
    with Image.open(_dds(tile, square, code)) as image:
        (red, green, blue) = image.convert("RGB").getpixel((9, 9))
        return image.width, ("white" if min(red, green, blue) > 200 else
                             "blue" if blue > green else "green")


def _down(*what):
    """503 for paths that start with ``what``."""
    return lambda path: 503 if path.startswith(what) else 200


def test_one_missing_photo_is_shown_from_bing(server, build, monkeypatch):
    stored = []
    monkeypatch.setattr(DDSCACHE, "store",
                        lambda key, path: stored.append(os.path.basename(path)))
    server.answer = _down("/15/50/")                # in the second square only
    tile, stats = build(imagery_on_demand=False)            # full size
    assert (stats["done"], stats["failed"]) == (2, 1)
    assert [_shows(tile, s) for s in SQUARES] == [
        (4096, "green"), (4096, "blue"), (4096, "green")]
    assert IMG.photo_state(os.path.join(*IMG._source_jpeg_location(
        tile, *SQUARES[1], 15, "FAKE"))) == "absent"
    assert stored == [os.path.basename(_dds(tile, s))
                      for s in SQUARES if s != SQUARES[1]]
    assert [PLACEHOLDER.needs_build(tile, _dds(tile, s)) for s in SQUARES] == [
        False, True, False]
    # the next build, the source back: only that photo is asked for
    server.answer, server.asked[:] = (lambda path: 200), []
    tile, stats = build(imagery_on_demand=False)
    assert (stats["done"], stats["failed"], tile.rows) == (1, 0, [])
    assert len(server.asked) == 256
    assert _shows(tile, SQUARES[1]) == (4096, "green")
    assert not PLACEHOLDER.needs_build(tile, _dds(tile, SQUARES[1]))


def test_a_source_that_goes_down_halfway(server, build):
    server.answer = lambda path: 503 if (
        not path.startswith("/BI/") and int(path.split("/")[2]) >= 12) else 200
    tile, stats = build()
    assert (stats["done"], stats["failed"]) == (1, 2)
    assert [_shows(tile, s)[1] for s in SQUARES] == ["green", "blue", "blue"]
    (warning,) = FAILURES.fold(FAILURES.from_degraded(tile.rows), "+45+009",
                               built=True)
    places = "; ".join("%.3f, %.3f" % TILE.GEO.gtile_to_wgs84(x + 8, y + 8, 15)
                       for (x, y) in SQUARES[1:])
    assert FAILURES.render(warning) == (
        "Tile +45+009 was built, but some of its aerial images are "
        "stand-ins.\n"
        "2 of its aerial images did not arrive from FAKE (shown instead: 2 "
        "from Bing (BI)). First places: " + places + ".\n"
        "Build the tile again later to fetch the real ones.")


@pytest.mark.parametrize("code", ["FAKE", "BI"])
def test_bing_down_too_takes_a_coarser_photo_of_the_source(
        server, build, code):
    server.answer = _down("/BI/" if code == "FAKE" else "/BI/13/", "/13/")
    tile, stats = build(code)
    assert stats["failed"] == 3 and len(tile.stand_ins) == 3
    assert {s.provider for s in tile.stand_ins.values()} == {code}
    assert all(s.coarser for s in tile.stand_ins.values())
    assert {_shows(tile, s, code)[0] for s in SQUARES} == {1024}
    assert "white" not in {_shows(tile, s, code)[1] for s in SQUARES}
    assert tile.rows[0]["shown"] == "3 from %s at a lower zoom level" % (
        "Bing (BI)" if code == "BI" else code)


def test_all_down_takes_a_coarser_photo_from_the_cache_or_nothing(
        server, build, tile):
    assert IMG.build_jpeg_ortho(tile, *SQUARES[0], 15, "BI", drop=3) == 1
    server.answer = lambda path: 503
    built, stats = build()
    assert stats["failed"] == 3
    assert list(built.stand_ins) == [(*SQUARES[0], 15, "FAKE")]
    assert _shows(built, SQUARES[0]) == (1024, "blue")
    assert not os.path.exists(_dds(built, SQUARES[1]))      # today's failure


@pytest.mark.parametrize("code, floor, down, shown_zoom", [
    ("FAKE", None, "/12/", 13), ("BI", None, "/BI/12/", 13),
    ("FAKE", 13, "/13/", 14)], ids=["source", "bing", "coarsest zoom 13"])
def test_an_on_demand_tile_takes_the_next_sharper_photo_of_the_source(
        server, build, code, floor, down, shown_zoom):
    """No tier is coarser than an on-demand tile's own (512 px): with Bing
    down and nothing in the cache its source is asked one zoom sharper."""
    if floor:                       # drops 3 and 2 are the same photo then
        IMG.providers_dict[code]["min_source_zl"] = floor
    server.answer = _down("/BI/" if code == "FAKE" else down, down)
    tile, stats = build(code, placeholder_zl_drop=3)
    assert (stats["done"], stats["failed"]) == (0, 3)
    assert {_shows(tile, s, code) for s in SQUARES} == {
        (512, "blue" if code == "BI" else "green")}
    zooms = {int(path.replace("/BI", "").split("/")[1])
             for path in server.asked if path.startswith("/BI/") == (code == "BI")}
    assert zooms == {int(down.split("/")[-2]), shown_zoom}, "one zoom more"
    assert all(PLACEHOLDER.needs_build(tile, _dds(tile, s, code))
               for s in SQUARES)
    assert not any(os.path.exists(PLACEHOLDER.kept_path(
        tile, os.path.basename(_dds(tile, s, code)))) for s in SQUARES)
    (row,) = tile.rows
    assert (row["code"], row["count"], row["shown"]) == (
        "imagery_stand_in", 3, "3 from %s at a higher zoom level" % (
            "Bing (BI)" if code == "BI" else code))
    # the source back: the next build has the real photos and no warning
    server.answer = lambda path: 200
    tile, stats = build(code, placeholder_zl_drop=3)
    assert (stats["done"], stats["failed"], tile.rows) == (3, 0, [])
    assert not any(PLACEHOLDER.needs_build(tile, _dds(tile, s, code))
                   for s in SQUARES)


def test_a_stand_in_cut_to_on_demand_size_is_still_asked_for_again(
        server, build, tmp_path):
    server.answer = _down("/15/50/")                # the second square only
    tile, _stats = build(imagery_on_demand=False)
    copy = tmp_path / "copy"
    assert not CONVERT.convert_tile(CONVERT.plan_tile(tile.build_dir),
                                    str(copy), "+45+009")["problems"]
    lean = types.SimpleNamespace(**{**vars(tile), "build_dir": str(copy),
                                    "imagery_on_demand": True,
                                    "placeholder_zl_drop": 3})
    for square in SQUARES:                          # as a conversion does
        PLACEHOLDER.keep(lean, _dds(lean, square))
    assert [_shows(lean, s) for s in SQUARES] == [
        (512, "green"), (512, "blue"), (512, "green")]
    assert [PLACEHOLDER.needs_build(lean, _dds(lean, s)) for s in SQUARES] == [
        False, True, False]


def test_background_scenery_gets_no_stand_in(server, build):
    server.answer = _down("/13/")
    tile, stats = build(background_scenery=True)
    assert stats["failed"] == 3 and not tile.stand_ins
    assert not any(path.startswith("/BI/") for path in server.asked)
