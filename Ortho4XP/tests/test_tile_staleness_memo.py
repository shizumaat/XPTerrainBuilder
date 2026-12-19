"""#2408: the stale-tile check answers from what it kept on disk across
engine runs (``O4_Disk_Memo``) and asks the pack selector in one pass per
install — and its verdicts are exactly the per-airport selector's, before
and after a pack changes.  Temporary X-Plane folders only."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import O4_Disk_Memo as DM  # noqa: E402
import O4_File_Names as FNAMES  # noqa: E402
import O4_Scenery_Packs as SP  # noqa: E402
import O4_Tile_Build_Log as TILELOG  # noqa: E402
import O4_Tile_Staleness as STALE  # noqa: E402
import pytest  # noqa: E402
from auto_patch_v2.airport import apt_dat as A  # noqa: E402
from auto_patch_v2.airport import object_pack as OP  # noqa: E402

TILES = [(30, -82), (31, -82), (32, -82)]


def _block(icao, lat, alias=None):
    rows = "1 100 0 0 %s Test %s\n" % (icao, icao)
    if alias:
        rows += "1302 icao_code %s\n" % alias
    return rows + ("100 30.00 1 0 0.25 0 2 0 09 %.4f -81.6000 0 0 2 0 0 0 "
                   "27 %.4f -81.5800 0 0 2 0 0 0\n\n" % (lat + .5, lat + .5))


def _write_apt(path, blocks):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("I\n1200 test\n\n" + "".join(blocks) + "99\n")


def _pack_apt(xp, name):
    return os.path.join(xp, "Custom Scenery", name, "Earth nav data", "apt.dat")


def _install(xp):
    _write_apt(_pack_apt(xp, "P0 unlisted"), [_block("KEEE", 30)])
    _write_apt(_pack_apt(xp, "P1"), [_block("KAAA", 30), _block("KBBB", 31)])
    _write_apt(_pack_apt(xp, "P2"), [_block("KBBB", 31),
                                     _block("XCCC", 32, alias="KCCC")])
    _write_apt(_pack_apt(xp, "P3 off"), [_block("KDDD", 32)])
    _write_apt(os.path.join(xp, "Global Scenery", "Global Airports",
                            "Earth nav data", "apt.dat"),
               [_block("KAAA", 30), _block("KFFF", 31), _block("KGGG", 32)])
    with open(os.path.join(xp, "Custom Scenery", SP.INI_FILENAME), "w",
              encoding="utf-8", newline="\n") as h:
        h.write("I\n1000 Version\nSCENERY\n\n")
        for state, name in (("SCENERY_PACK", "P2"), ("SCENERY_PACK", "P1"),
                            ("SCENERY_PACK_DISABLED", "P3 off"),
                            ("SCENERY_PACK", "*GLOBAL_AIRPORTS*")):
            h.write("%s Custom Scenery/%s/\n" % (state, name))


def _tile(xp, lat, lon, choices):
    """A built tile whose build log chose ``choices`` ({icao: apt.dat})."""
    key = FNAMES.short_latlon(lat, lon)
    build_dir = os.path.join(xp, "Tiles", "zOrtho4XP_" + key)
    logs = os.path.join(build_dir, TILELOG.LOGS_DIR)
    os.makedirs(logs)
    with open(os.path.join(logs, "b.log"), "w", encoding="utf-8", newline="\n") as h:
        for icao, apt in choices.items():
            h.write("  [pav-builder] %s: apt.dat %s\n" % (icao, apt))
    row = {"tile": key, "start": 1.0, "end": 2.0, "outcome": "ok", "log": "b.log",
           "builder": {"tool": TILELOG.BUILDER_TOOL},
           "airports": STALE.record_airports(build_dir, "b.log", lat, lon)}
    with open(os.path.join(logs, TILELOG.RECORD_NAME), "w", encoding="utf-8",
              newline="\n") as h:
        json.dump({"schema": 1, "builds": [row]}, h)
    return [lat, lon, build_dir]


def _new_process():
    """What an engine restart forgets: every in-memory map."""
    for memo in (A._BLOCK_INDEX, A._KEYS, A._SELECTION, OP._PLACING,
                 OP._REF_TILE, DM._MEMOS):
        memo.clear()


def _per_airport(cs, tiles):
    """The verdicts airport by airport, outside the listing snapshot: the
    selector's own loop, nothing kept on disk (the pre-#2408 check)."""
    _new_process()
    disabled = SP.disabled_pack_names(cs)
    rows = [STALE._tile_staleness(b, lat, lon, cs, disabled) for lat, lon, b in tiles]
    return sorted((r for r in rows if r["checked"]), key=lambda r: (r["lat"], r["lon"]))


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    monkeypatch.setattr(FNAMES, "_data_root_override", str(tmp_path / "data"))
    monkeypatch.setattr(FNAMES, "airport_mod_cache_root", lambda: str(tmp_path / "mods"))
    xp = str(tmp_path / "X-Plane 12")
    _install(xp)
    gl = os.path.join(xp, "Global Scenery", "Global Airports", "Earth nav data", "apt.dat")
    tiles = [_tile(xp, 30, -82, {"KAAA": _pack_apt(xp, "P1"),
                                 "KEEE": _pack_apt(xp, "P0 unlisted")}),
             _tile(xp, 31, -82, {"KBBB": _pack_apt(xp, "P1"), "KFFF": gl}),
             _tile(xp, 32, -82, {"KCCC": _pack_apt(xp, "P2"), "KDDD": _pack_apt(xp, "P3 off"),
                                 "KGGG": gl})]
    yield xp, os.path.join(xp, "Custom Scenery"), tiles
    _new_process()


def test_the_one_pass_check_equals_the_per_airport_check(corpus, monkeypatch):
    xp, cs, tiles = corpus
    want = _per_airport(cs, tiles)
    reasons = {(r["lat"], a["icao"]): a["reason"] for r in want for a in r["airports"]}
    # KDDD's only pack is disabled: no installed pack draws it any more
    assert reasons == {(32, "KDDD"): "superseded"}
    _new_process()
    assert STALE.check_tiles(cs, tiles)["tiles"] == want        # first run
    keys = os.path.join(FNAMES.current_data_root(), "Library", "apt_dat_airports.json")
    assert os.path.isfile(keys)
    # the next engine run reads no pack apt.dat: the airport lists are kept
    _new_process()
    indexed = []
    real = A._build_block_index
    monkeypatch.setattr(A, "_build_block_index",
                        lambda p: indexed.append(p) or real(p))
    assert STALE.check_tiles(cs, tiles)["tiles"] == want
    assert not [p for p in indexed if os.sep + "Custom Scenery" + os.sep in p]


def test_a_pack_changed_between_runs_is_read_again(corpus):
    xp, cs, tiles = corpus
    STALE.check_tiles(cs, tiles)
    # P2 (above P1) now carries KAAA too: the tile at 30 is superseded
    path = _pack_apt(xp, "P2")
    _write_apt(path, [_block("KAAA", 30), _block("KBBB", 31),
                      _block("XCCC", 32, alias="KCCC"), _block("KZZZ", 32)])
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    want = _per_airport(cs, tiles)
    assert any(a["icao"] == "KAAA" and a["reason"] == "superseded"
               for r in want for a in r["airports"])
    _new_process()
    assert STALE.check_tiles(cs, tiles)["tiles"] == want


def test_object_pack_answers_outlive_the_process(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(OP, "_first_placing",
                        lambda icao, block, dumps: seen.append(icao) or "root")
    store = DM.at(str(tmp_path / "answers.json"))
    dumps = (("r", "d", 1.5),)
    assert OP._placing("ZQQA", ("b",), dumps, "dg", store) == "root"
    _new_process()
    store = DM.at(str(tmp_path / "answers.json"))
    assert OP._placing("ZQQA", ("b",), dumps, "dg", store) == "root"
    assert seen == ["ZQQA"]                                     # read once
    assert OP._placing("ZQQA", ("b",), (("r", "d", 2.5),), "dg", store) == "root"
    assert seen == ["ZQQA", "ZQQA"]                             # a re-dumped DSF


def test_deferred_writes_once_and_merges_other_writers(tmp_path):
    path = str(tmp_path / "m.json")
    memo = DM.at(path)
    with DM.deferred():
        memo.put("a", 1)
        memo.put("b", 2)
        assert not os.path.exists(path)
        with open(path, "w", encoding="utf-8", newline="\n") as h:  # another process
            json.dump({"c": 3}, h)
    with open(path, encoding="utf-8") as h:
        assert json.load(h) == {"a": 1, "b": 2, "c": 3}
    DM._MEMOS.clear()
