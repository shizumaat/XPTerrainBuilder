"""MONTANA STATE LIBRARY LIDAR AND THE LARGE-DOWNLOAD QUESTION (#2229).

The ``quad_zip_members`` strategy picks a survey from an inventory and
downloads only its DEM member of each 7.5-minute quad zip by byte range;
a download of 100 MB or more is asked about first and the answer is
remembered per source.  Headless: no network (a fake ``requests.get``
serves a zip built here), no X-Plane, no build.
"""
from __future__ import annotations

import io
import json
import sys
import threading
import time
import zipfile

import pytest

sys.path.insert(0, "src")

import O4_File_Names as FNAMES  # noqa: E402
from elevation_access import kept_tiles as KEPT  # noqa: E402
from elevation_access import large_download_ask as ASK  # noqa: E402
from elevation_access import remote_zip as RZ  # noqa: E402
from elevation_access.registry import ACCESS_STRATEGIES  # noqa: E402
from elevation_access.strategies import quad_zip_members as QZ  # noqa: E402
from o4_engine import slow_step, task_meter  # noqa: E402

ZIP_URL = "https://example.invalid/Quads/46114h1.zip"
MEMBER = "MISSOULA_2019/HFDEM/46114h1_HFDEM.tif"
PAYLOAD = bytes(range(256)) * 4000


class _Response:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self.content = status, body
        self.headers = headers or {}

    def iter_content(self, size):
        for start in range(0, len(self.content), size):
            yield self.content[start:start + size]

    def close(self):
        pass


def _archive():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("OTHER_2021/HFDEM/46114h1_HFDEM.tif", b"x" * 999)
        archive.writestr(MEMBER, PAYLOAD)
    return buffer.getvalue()


@pytest.fixture
def served(monkeypatch, tmp_path):
    """A fake server for ZIP_URL honouring Range; counts bytes sent."""
    data = _archive()
    sent = {"bytes": 0, "requests": 0}

    def get(url, headers=None, **_kw):
        assert url == ZIP_URL, url
        sent["requests"] += 1
        spec = (headers or {}).get("Range")
        if not spec:
            sent["bytes"] += len(data)
            return _Response(200, data)
        (start, end) = (int(x) for x in spec[6:].split("-"))
        body = data[start:end + 1]
        sent["bytes"] += len(body)
        return _Response(206, body, {"Content-Range": "bytes %d-%d/%d"
                                     % (start, end, len(data)),
                                     "Content-Length": str(len(body))})

    import requests

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(FNAMES, "Elevation_dir", str(tmp_path))
    monkeypatch.setenv("O4_NATIVE_STORE_DIR", "")
    RZ._reset_for_tests()
    ASK._reset_for_tests()
    yield sent
    RZ._reset_for_tests()
    ASK._reset_for_tests()


def test_a_member_is_located_and_downloaded_alone_by_byte_range(served):
    entry = RZ.member_entry(ZIP_URL, MEMBER)
    assert entry["size"] == len(PAYLOAD) and entry["inflate"] == "deflate"
    assert RZ.member_entry(ZIP_URL, "NOPE/x.tif") is None
    before = served["bytes"]
    path = KEPT.obtain_kept_tile(
        {"code": "MTTEST"}, ZIP_URL + "#" + MEMBER, "MISSOULA_2019/q.tif",
        validate=RZ.member_validator(entry),
        source_extra={"byte_range": (entry["data_offset"],
                                     entry["compressed_size"]),
                      "inflate": entry["inflate"]})
    with open(path, "rb") as handle:
        assert handle.read() == PAYLOAD
    # Only the member's compressed bytes crossed the wire.
    assert served["bytes"] - before == entry["compressed_size"]
    assert KEPT.kept_tile_if_held({"code": "MTTEST"},
                                  "MISSOULA_2019/q.tif") == path


def test_quad_codes_follow_the_usgs_grid():
    from shapely.geometry import box

    assert QZ._quad_codes(box(-114.115, 46.905, -114.07, 46.93)) == [
        "46114h1"]
    assert QZ._quad_codes(box(-114.13, 46.87, -114.0, 47.01)) == [
        "46114g1", "46114g2", "46114h1", "46114h2", "47114a1", "47114a2"]


def _feature(name, geometry, year, quality=1, ready="Available for Download"):
    from shapely.geometry import mapping

    return {"properties": {"ProjectName": name, "Year_Collected": year,
                           "QualityLevel": quality, "BeDEM": ready},
            "geometry": mapping(geometry)}


def test_the_newest_covering_survey_wins_and_a_hole_is_not_cover():
    from shapely.geometry import box

    core = box(-114.115, 46.905, -114.07, 46.93)
    holed = box(-114.5, 46.5, -113.5, 47.5).difference(core.buffer(0.01))
    payload = {"features": [
        _feature("OLD_QL1", box(-114.5, 46.5, -113.5, 47.5), 2019, 1),
        _feature("NEW_HOLED", holed, 2021, 2),
        _feature("PLANNED", box(-114.5, 46.5, -113.5, 47.5), 2026, 2,
                 ready=None)]}
    rows = QZ._survey_rows({}, payload, core)
    assert sorted(row[3] for row in rows) == ["OLD_QL1"]
    payload["features"].append(
        _feature("NEW_QL2", box(-114.5, 46.5, -113.5, 47.5), 2023, 2))
    best = QZ._best_survey({}, QZ._survey_rows({}, payload, core))
    assert best[3] == "NEW_QL2"


def test_below_the_threshold_nothing_is_asked(served):
    assert ASK.download_allowed("MTTEST", ASK.LARGE_DOWNLOAD_BYTES - 1,
                                "KMSO", "lidar", "coarser")


def test_with_nobody_to_ask_the_build_takes_coarser_and_remembers_nothing(
        served, monkeypatch):
    monkeypatch.setattr(task_meter, "questions_reach_someone", lambda: False)
    assert not ASK.download_allowed("MTTEST", 207 * 10**6, "KMSO",
                                    "lidar", "coarser")
    assert ASK._remembered_answer("MTTEST") is None


def test_a_remembered_answer_is_used_without_asking(served, tmp_path,
                                                    monkeypatch):
    (tmp_path / ASK.ANSWERS_FILE).write_text(
        json.dumps({"MTTEST": {"answer": "download"}}), encoding="utf-8",
        newline="\n")
    monkeypatch.setattr(task_meter, "questions_reach_someone",
                        lambda: pytest.fail("asked"))
    assert ASK.download_allowed("MTTEST", 207 * 10**6, "KMSO", "lidar",
                                "coarser")


def test_the_question_reaches_the_alert_and_its_answer_is_remembered(
        served, tmp_path, monkeypatch):
    task_meter._reset_for_tests()
    sent = []
    watch = slow_step.SlowStepWatch(sent.append)
    watch.begin((46, -115), "dem", "elevation", enabled=True)
    monkeypatch.setattr(ASK, "_POLL_S", 0.01)
    result = {}
    thread = threading.Thread(target=lambda: result.update(
        allowed=ASK.download_allowed("MTTEST", 207 * 10**6, "KMSO",
                                     "MISSOULA_2019, 2019 lidar, QL1, 1 m",
                                     "coarser elevation", wait_s=10)))
    thread.start()
    deadline = time.monotonic() + 5
    event = None
    while event is None and time.monotonic() < deadline:
        event = watch.poll()
        time.sleep(0.01)
    assert event.title == "KMSO: better elevation needs a 207 MB download"
    assert event.reason == "phase_asks"
    assert "estimate" not in event.message
    assert dict(zip(event.options, event.option_labels, strict=True)) == {
        "continue": "Download 207 MB",
        "coarser": "Use coarser elevation now",
        "cancel": "Cancel this tile"}
    assert watch.choose((46, -115), "continue")
    thread.join(5)
    assert result["allowed"] is True
    assert ASK._remembered_answer("MTTEST") == "download"
    stored = json.loads((tmp_path / ASK.ANSWERS_FILE).read_text(
        encoding="utf-8"))
    assert stored["MTTEST"]["answer"] == "download"
    # The answered question leaves the step open to the next one.
    assert watch.poll() is None
    watch.end()
    task_meter._reset_for_tests()


def test_declining_the_download_is_a_cap_class_refusal(served, monkeypatch):
    strategy = ACCESS_STRATEGIES["quad_zip_members"]()
    entry = RZ.member_entry(ZIP_URL, MEMBER)
    entry = dict(entry, compressed_size=300 * 10**6)
    source = {"survey": "MISSOULA_2019", "year": 2019, "quality_level": 1,
              "quad": "46114h1"}
    monkeypatch.setattr(QZ, "download_allowed", lambda *a, **k: False)
    with pytest.raises(Exception) as caught:
        strategy._allowed({"code": "MTTEST", "native_resolution_m": "1"},
                          [(source, ZIP_URL, entry, "M/q.tif")],
                          "/x/KMSO_MTTEST.tif")
    assert caught.value.declined_by_cap and caught.value.declined_by_user
