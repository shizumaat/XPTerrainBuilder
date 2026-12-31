"""A failed download is never a finished white photo (#2503): a real HTTP
server on this machine that answers, is down, times out, has nothing there,
or comes back; and the photo source Automatic takes meanwhile."""
import http.server
import io
import os
import sys
import threading
import time
import types

import pytest
import requests
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import O4_File_Names as FNAMES  # noqa: E402
import O4_Http_Pushback as PUSHBACK  # noqa: E402
import O4_Imagery_Auto as AUTO  # noqa: E402
import O4_Imagery_Utils as IMG  # noqa: E402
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
            body = _jpeg(state.colour) if status == 200 else b"no"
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
        "url_template": "http://127.0.0.1:%d/{zoom}/{x}/{y}"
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
    monkeypatch.setitem(IMG.providers_dict, "BI", {"code": "BI"})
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
