"""#2397 stage 1: ONE airport selection per tile, "Only these".

The tile key ``detail_airports`` (``O4_Airport_Modes.detail_airports``)
names the airports to build in detail; every airport-population reader
admits exactly those wherever its own setting is on, and an empty key
(every existing config) leaves each reader as it was.  Also the engine's
checklist command (``o4_engine.detail_airports``), the Detail table's
fourth choice and the step key that keys the list only when set.

Hermetic: synthetic tiles and dictionaries, tmp_path, no network.
"""
from __future__ import annotations

import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import O4_Airport_Detail as DETAIL  # noqa: E402
import O4_Airport_Index as INDEX  # noqa: E402
import O4_Airport_Modes as MODES  # noqa: E402
import O4_File_Names as FNAMES  # noqa: E402
import pytest  # noqa: E402
from auto_patch import selection as SEL  # noqa: E402
from o4_engine import detail_airports as CMD  # noqa: E402

DICO = {"EGBB": {"key_type": "icao"}, "EGNX": {"key_type": "icao"},
        "EG55": {"key_type": "local_ref"}, "BHX": {"key_type": "iata"},
        ("w", 1): {"key_type": "repr_node"}}


def _tile(**kw):
    kw.setdefault("auto_patch", "ICAO")
    kw.setdefault("airport_elevation_insets", "ICAO")
    return types.SimpleNamespace(**kw)


def test_the_list_parses_commas_spaces_and_case():
    assert MODES.detail_codes(" egbb, EGNX  eg55,,") == {"EGBB", "EGNX", "EG55"}
    assert MODES.detail_codes("") == frozenset()
    assert MODES.detail_codes(None) == frozenset()
    assert MODES.detail_airports(_tile()) is None
    assert MODES.detail_airports(_tile(detail_airports="  ")) is None
    assert MODES.detail_airports(_tile(detail_airports="egbb")) == {"EGBB"}


@pytest.mark.parametrize("inset_mode", ["None", "ICAO", "All"])
def test_no_list_is_every_reader_as_before(inset_mode):
    """An existing config has no list: each reader answers its own mode."""
    tile = _tile(airport_elevation_insets=inset_mode, detail_airports="")
    assert MODES.tile_inset_keys(tile, DICO) == MODES.inset_keys(DICO, inset_mode)
    for code in ("EGBB", "EG55", "BHX"):
        assert MODES.inset_admits(tile, code) == (
            MODES.mode_admits(code, inset_mode))
        assert MODES.tile_admits(tile, code, inset_mode) == (
            MODES.mode_admits(code, inset_mode))
    assert MODES.tile_icao_keys(tile, DICO) == ["EGBB", "EGNX"]
    assert MODES.detail_restrict(tile, DICO) == list(DICO)


def test_only_these_is_exactly_the_listed_airports_wherever_on():
    """Under "ICAO" a listed local code is admitted, an unlisted ICAO code
    is not; a setting that is off ("None") stays off."""
    tile = _tile(detail_airports="EGBB,EG55")
    assert MODES.tile_inset_keys(tile, DICO) == ["EGBB", "EG55"]
    assert MODES.inset_admits(tile, "eg55") and not MODES.inset_admits(tile, "EGNX")
    assert MODES.tile_admits(tile, "EG55", "ICAO")
    assert not MODES.tile_admits(tile, "EGNX", "All")
    assert not MODES.tile_admits(tile, "EGBB", "None")
    assert MODES.tile_icao_keys(tile, DICO) == ["EGBB", "EG55"]
    assert MODES.detail_restrict(tile, DICO) == ["EGBB", "EG55"]
    tile.airport_elevation_insets = "None"
    assert MODES.tile_inset_keys(tile, DICO) == []
    assert not MODES.inset_admits(tile, "EGBB")


def test_the_patch_admission_reads_the_list():
    tile = _tile(detail_airports="EGBB")
    assert SEL.auto_patch_admitted(tile, "EGBB")
    assert not SEL.auto_patch_admitted(tile, "EGNX")
    tile.auto_patch = "None"
    assert not SEL.auto_patch_admitted(tile, "EGBB")


def test_the_patch_selection_skips_unlisted_airports(monkeypatch):
    """The CIFP loop and the heliport candidates both read the list."""
    monkeypatch.setattr("auto_patch_v2.airport.cifp.discover_cifp_airports",
                        lambda p: {"EGBB": "/c/EGBB.dat", "EGNX": "/c/EGNX.dat"})
    monkeypatch.setattr("auto_patch_v2.airport.cifp.read_threshold_dicts",
                        lambda f: {"RW15": {}, "RW33": {}})
    monkeypatch.setattr("auto_patch_v2.airport.cifp.airport_in_tile",
                        lambda runways, lat, lon: True)
    monkeypatch.setattr("auto_patch.build_support.pair_runways",
                        lambda runways: [("RW15", "RW33")])
    monkeypatch.setattr("auto_patch_v2.airport.cifp.xplane_root_from_cifp_path",
                        lambda p: None)
    tile = _tile(lat=52, lon=-2, detail_airports="EGBB")
    picked = SEL.select_patch_airports(tile, "/c", "ICAO")
    assert [c.icao for c in picked] == ["EGBB"]
    tile.detail_airports = ""
    assert [c.icao for c in SEL.select_patch_airports(tile, "/c", "ICAO")] == [
        "EGBB", "EGNX"]


def test_the_not_applied_reason_names_the_list(tmp_path):
    (tmp_path / "EGNX_auto.patch.osm").write_text("", encoding="utf-8", newline="\n")
    tile = _tile(lat=52, lon=-2, detail_airports="EGBB")
    assert SEL.auto_patch_not_applied(tile, "EGNX", str(tmp_path)) == (
        "detail_airports=EGBB")


# ── the checklist command ────────────────────────────────────────────
def _index(tmp_path, monkeypatch, rows):
    path = str(tmp_path / "index.tsv")
    INDEX.build_index([], path)                  # the header
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for (code, name, lat, lon, category, runway_m, size) in rows:
            handle.write("\t".join([code, name, "", "", str(lat), str(lon),
                                    category, "", "", "", "", str(runway_m),
                                    str(size)]) + "\n")
    monkeypatch.setattr(FNAMES, "airport_index_cache", lambda: path)


def test_the_checklist_lists_the_tiles_airports_largest_first(tmp_path, monkeypatch):
    _index(tmp_path, monkeypatch, [
        ("EG55", "Strip", 52.2, -1.5, "airport", 600, 3),
        ("EGBB", "Birmingham", 52.45, -1.75, "icao_airport", 3052, 0),
        ("EGNX", "East Midlands", 52.83, -1.33, "icao_airport", 2893, 1),
        ("LFPG", "Elsewhere", 49.0, 2.5, "icao_airport", 4200, 0),
    ])
    reply = CMD.detail_airports([[52, -2]], "egnx,ZZZZ")
    assert [r["code"] for r in reply["airports"]] == ["EGBB", "EGNX", "EG55", "ZZZZ"]
    assert [r["checked"] for r in reply["airports"]] == [False, True, False, True]
    assert reply["airports"][0]["size"] == "major"
    assert reply["preselect"] == ["EGBB"]
    assert CMD.detail_airports([[52, -2]], "", ["egnx"])["preselect"] == ["EGNX"]
    assert CMD.detail_airports([], "")["airports"] == []
    assert CMD.detail_value(["egnx", "EGBB", " ", "EGNX"]) == "EGBB,EGNX"


# ── the Detail table's fourth choice ─────────────────────────────────
def test_only_these_writes_the_list_and_shows_while_set():
    icao = ["icao", "icao", "icao", "icao"]
    # from None: every feature on (as ICAO), the zooms, and the list
    wrote = DETAIL.values("only", "none", ["none"] * 4, ["egbb"])
    assert wrote["auto_patch"] == "ICAO" and wrote["cover_zl"] == "18"
    assert wrote[DETAIL.LIST_KEY] == "EGBB"
    assert DETAIL.zoom("only", "none") == DETAIL.OUTSIDE_ZL
    # from ICAO or All: the list alone, the features keep their scope
    assert DETAIL.values("only", "all", ["all"] * 4, ["EGNX", "EGBB"]) == {
        DETAIL.LIST_KEY: "EGBB,EGNX"}
    assert DETAIL.zoom("only", "icao") is None
    # leaving it clears the list
    assert DETAIL.values("icao", "only", icao)[DETAIL.LIST_KEY] == ""
    assert DETAIL.LIST_KEY not in DETAIL.values("all", "icao", icao)
    assert DETAIL.from_states(icao, listed=True) == "only"
    assert DETAIL.from_states(["none", "all", "icao", "none"], listed=True) == "only"
    assert DETAIL.from_states(["none"] * 4, listed=True) == "none"
    assert DETAIL.from_states(icao) == "icao"
    assert DETAIL.LIST_KEY == MODES.DETAIL_AIRPORTS


def test_the_step_key_carries_the_list_only_when_set(tmp_path, monkeypatch):
    import O4_Step_Reuse as REUSE

    tile = types.SimpleNamespace(detail_airports="")
    monkeypatch.setattr(REUSE, "_step_settings", lambda step: ("detail_airports",))
    assert REUSE.live_settings(tile, "vector") == {}
    tile.detail_airports = "EGBB"
    assert REUSE.live_settings(tile, "vector") == {"detail_airports": "'EGBB'"}
