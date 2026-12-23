"""The Build pane's Airports card, engine side (#818, protocol 1.15).

Three promises: the airport-time estimate is a RANGE learned from the
time records (never one number), a build's per-build switches land on
its tiles without reaching their cfg files, and both the in-process and
the parallel run carry them per batch.  Synthetic records only: no
corpus, no network, no build.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402
from o4_engine import tile_time_model  # noqa: E402


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(tile_time_model, "STORE_DIRECTORY", str(tmp_path))

    def write(lat, lon, *samples):
        records = [{"features": {"airports": airports,
                                 "autopatch_seconds": seconds},
                    "step_seconds": {"vector": seconds + 30.0}}
                   for (airports, seconds) in samples]
        path = tile_time_model._tile_record_path(lat, lon)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            json.dump(records, handle)
    return write


# ── the estimate is a range ───────────────────────────────────────────
def test_no_history_gives_the_default_range(store):
    low, high = tile_time_model.airport_seconds_range(47, -123)
    assert (low, high) == tile_time_model.DEFAULT_AIRPORT_SECONDS_RANGE
    assert low < high


def test_one_build_is_widened_never_quoted_exactly(store):
    store(47, -123, (2, 240.0))            # 120 s per airport
    low, high = tile_time_model.airport_seconds_range(47, -123)
    assert low < 120.0 < high
    assert low == pytest.approx(120.0 * tile_time_model.SINGLE_SAMPLE_SPREAD[0])
    assert high == pytest.approx(120.0 * tile_time_model.SINGLE_SAMPLE_SPREAD[1])


def test_the_tiles_own_history_wins_over_other_tiles(store):
    store(10, 10, (1, 900.0), (1, 1000.0))
    store(47, -123, (1, 60.0), (1, 90.0))
    assert tile_time_model.airport_seconds_range(47, -123) == (60.0, 90.0)


def test_a_first_time_tile_uses_every_recorded_tile(store):
    store(10, 10, (1, 100.0), (1, 200.0))
    store(11, 11, (2, 600.0), (1, 400.0))
    low, high = tile_time_model.airport_seconds_range(47, -123)
    assert 100.0 <= low < high <= 400.0


def test_records_that_graded_nothing_are_not_samples(store):
    store(47, -123, (0, 0.0), (0, 50.0))
    assert (tile_time_model.airport_seconds_range(47, -123)
            == tile_time_model.DEFAULT_AIRPORT_SECONDS_RANGE)


# ── the per-build switches ─────────────────────────────────────────────
def _tile(tmp_path, monkeypatch, **values):
    import O4_Config_Utils as CFG

    tile = CFG.Tile(47, -123, str(tmp_path) + os.sep)
    for key, value in values.items():
        setattr(tile, key, value)
    return tile


def test_grading_off_lands_on_the_tile_not_its_cfg(tmp_path, monkeypatch):
    import O4_Settings_Model as SM

    tile = _tile(tmp_path, monkeypatch, auto_patch="ICAO",
                 modify_custom_airports=True)
    tile.apply_build_overrides({"auto_patch": False,
                                "modify_custom_airports": False})
    assert tile.auto_patch == "None"
    assert tile.modify_custom_airports is False
    written = {}
    monkeypatch.setattr(SM, "sparse_tile_values",
                        lambda values, **kw: written.update(values) or {})
    monkeypatch.setattr(SM, "write_tile_cfg", lambda path, out: None)
    assert tile.write_to_config(str(tmp_path / "t.cfg")) == 1
    assert written["auto_patch"] == "ICAO"
    assert written["modify_custom_airports"] is True


def test_grading_on_keeps_the_tiles_mode_or_grades_all(tmp_path,
                                                       monkeypatch):
    tile = _tile(tmp_path, monkeypatch, auto_patch="ICAO")
    tile.apply_build_overrides({"auto_patch": True})
    assert tile.auto_patch == "ICAO"
    tile = _tile(tmp_path, monkeypatch, auto_patch="None")
    tile.apply_build_overrides({"auto_patch": True})
    assert tile.auto_patch == "All"


def test_unknown_keys_and_non_bools_are_ignored(tmp_path, monkeypatch):
    tile = _tile(tmp_path, monkeypatch, auto_patch="ICAO")
    tile.apply_build_overrides({"auto_patch": "None", "max_build_slots": 9,
                                "texture_mode": False})
    assert tile.auto_patch == "ICAO"
    tile.apply_build_overrides(None)
    assert tile.auto_patch == "ICAO"


def test_the_switches_reach_a_worker_childs_tile_arguments():
    from o4_engine import parallel

    class _Bare(parallel.ParallelBuildRun):
        def __getattr__(self, name):
            if name.startswith("_"):
                value = {} if name != "_queue" else []
                object.__setattr__(self, name, value)
                return value
            raise AttributeError(name)

    run = _Bare.__new__(_Bare)
    run._children = []
    run._queue = []
    run._total = 0
    run._run_cells = set()
    parallel.ParallelBuildRun._admit_batch_locked(
        run, [(38, -10)], "BI", 16, "", (True, False, False),
        overrides={"auto_patch": False})
    parallel.ParallelBuildRun._admit_batch_locked(
        run, [(39, -10)], "BI", 16, "", (True, False, False))
    assert run._tile_arguments[(38, -10)]["overrides"] == {"auto_patch": False}
    assert "overrides" not in run._tile_arguments[(39, -10)]


def test_the_build_commands_take_the_keyword():
    import inspect

    from o4_engine.session import EngineSession

    for name in ("build", "enqueue_build"):
        parameters = inspect.signature(
            getattr(EngineSession, name)).parameters
        assert parameters["overrides"].default is None


# ── the card ──────────────────────────────────────────────────────────
def test_the_card_totals_its_airports(monkeypatch):
    from o4_engine import build_airports as CARD

    rows = {(47, -123): [{"icao": "KAAA", "estimate_s": [60.0, 120.0]}],
            (48, -123): [{"icao": "KBBB", "estimate_s": [30.0, 90.0]},
                         {"icao": "KCCC", "estimate_s": [30.0, 90.0]}]}
    monkeypatch.setattr(CARD, "tile_airports",
                        lambda lat, lon, _dir="", _choice=None:
                        [{**r, "graded": True} for r in rows.get((lat, lon), [])])
    monkeypatch.setattr(CARD, "airport_packs", lambda cells, _dir=None, **_kw: [])
    monkeypatch.setattr(CARD, "_custom_patch_fit", lambda cells, _dir="": ([], True))
    card = CARD.build_airports([(48, -123), (47, -123), (47, -123)])
    assert [a["icao"] for a in card["airports"]] == ["KAAA", "KBBB", "KCCC"]
    # KBBB and KCCC are graded side by side; the tiles add up
    assert card["total_s"] == [90.0, 210.0]


@pytest.fixture
def install(tmp_path, monkeypatch):
    """A tile with a hub, a field and a strip, each with a CIFP file and a
    Global Airports block; the hub's solves are on record."""
    import O4_Airport_Index as INDEX
    import O4_Config_Utils as CFG
    import O4_File_Names as FNAMES
    from auto_patch import selection as SELECTION
    from o4_engine import airport_time_model as ATM

    root = tmp_path / "xp"
    cifp = root / "Custom Data" / "CIFP"
    nav = root / "Global Scenery" / "Global Airports" / "Earth nav data"
    (root / "Custom Scenery").mkdir(parents=True)
    cifp.mkdir(parents=True)
    nav.mkdir(parents=True)
    blocks = []
    for (code, name, lat, length) in (("KBIG", "Hub", 20, 3), ("KMID", "Field", 40, 2),
                                      ("9XX9", "Strip", 50, 1)):
        ends = ["%d.%02d" % (33, lat), "%d.%02d" % (33, lat + length)]
        blocks.append(
            "1 1000 0 0 %s %s\n100 45 1 0 0.25 0 2 0 18 %s -84.50 0 0 1 0 0 0 "
            "36 %s -84.50 0 0 1 0 0 0\n" % (code, name, *ends))
        (cifp / (code + ".dat")).write_text("".join(
            "RWY:RW%s,     ,      ,01000, ,    , ,   ;N33%s0000,W084300000,0000;\n"
            % (end, "%02d" % round(float(at[2:]) * 60)) for (end, at)
            in zip(("18", "36"), ends, strict=True)), encoding="utf-8", newline="\n")
    apt = nav / "apt.dat"
    apt.write_text("I\n1100 Version\n\n" + "\n".join(blocks) + "99\n",
                   encoding="utf-8", newline="\n")
    index = str(tmp_path / "index.tsv")
    INDEX.build_index([str(apt)], index)
    monkeypatch.setattr(FNAMES, "airport_index_cache", lambda: index)
    monkeypatch.setattr(FNAMES, "current_data_root", lambda: str(tmp_path / "data"))
    monkeypatch.setattr("O4_Settings_Model.resolve_cifp_dir", lambda *_a: str(cifp))
    monkeypatch.setattr("O4_Vector_Map.manual_patch_icaos", lambda _tile: set())
    monkeypatch.setattr(SELECTION, "_heliport_candidates", lambda *_a, **_kw: [])
    monkeypatch.setattr(CFG, "custom_scenery_dir", str(root / "Custom Scenery"))
    # the module's globals, set per test, are the tile's settings
    monkeypatch.setattr(CFG.Tile, "read_from_config", lambda _self, *_a, **_kw: 1)
    monkeypatch.setattr(CFG, "auto_patch", "ICAO")
    monkeypatch.setattr(CFG, "detail_airports", "")
    monkeypatch.setattr(ATM, "STORE_DIRECTORY", str(tmp_path / "solves"))
    for (at, seconds) in enumerate((1641.0, 2009.5, 2608.0)):
        ATM.record("KBIG", seconds, now=float(at + 1))
    ATM.record("KMID", 134.0, now=1.0)
    return tmp_path


def test_every_airport_is_listed_and_the_mode_says_which_are_graded(install):
    from o4_engine import build_airports as CARD

    card = CARD.build_airports([(33, -85)])
    rows = {a["icao"]: a for a in card["airports"]}
    assert [a["icao"] for a in card["airports"]] == ["KBIG", "KMID", "9XX9"]
    assert rows["KBIG"]["name"] == "Hub"
    assert [a["graded"] for a in card["airports"]] == [True, True, False]
    # each airport's own recorded solves, never the tile's average
    assert rows["KBIG"]["estimate_s"][0] <= 1641.0
    assert rows["KBIG"]["estimate_s"][1] >= 2608.0
    assert rows["KMID"]["estimate_s"][1] < 200.0
    # graded side by side: the hub is what the build waits for
    assert card["total_s"] == rows["KBIG"]["estimate_s"]


def test_a_proposed_choice_grades_exactly_those(install):
    from o4_engine import build_airports as CARD

    card = CARD.build_airports([(33, -85)], choices={"+33-085": "KMID,9XX9"})
    assert {a["icao"] for a in card["airports"] if a["graded"]} == {"KMID", "9XX9"}
    assert {a["icao"] for a in card["airports"] if a["default"]} == {"KBIG", "KMID"}
    assert card["total_s"][1] < 1641.0


def test_the_card_agrees_with_what_the_build_selects(install, monkeypatch):
    import O4_Config_Utils as CFG
    from auto_patch import selection as SELECTION
    from o4_engine import build_airports as CARD

    cifp = str(install / "xp" / "Custom Data" / "CIFP")
    for (mode, listed) in (("ICAO", ""), ("All", ""), ("ICAO", "9XX9"),
                           ("All", "KBIG,9XX9")):
        monkeypatch.setattr(CFG, "auto_patch", mode)
        monkeypatch.setattr(CFG, "detail_airports", listed)
        tile = CFG.Tile(33, -85, "")
        built = SELECTION.patch_set(
            SELECTION.select_patch_airports(tile, cifp, mode))
        assert {a["icao"] for a in CARD.build_airports([(33, -85)])["airports"]
                if a["graded"]} == built, (mode, listed)


def test_what_the_card_read_is_kept_for_the_next_launch(install, monkeypatch):
    """The second launch reads no CIFP file, and gets the same card; a
    build never reads or writes the kept answers; a changed file is read."""
    from auto_patch_v2.airport import cifp as CIFP
    from o4_engine import build_airports as CARD

    folder = install / "xp" / "Custom Data" / "CIFP"
    kept = install / "data" / "Library" / "cifp_thresholds.json"
    plain = {p.name: CIFP.read_threshold_dicts(str(p)) for p in folder.iterdir()}
    assert not kept.exists()                       # outside the card: memory only
    CIFP._THRESHOLDS.clear()
    first = CARD.build_airports([(33, -85)])
    assert kept.exists()
    read = []
    real = CIFP.read_cifp_runways
    monkeypatch.setattr(CIFP, "read_cifp_runways",
                        lambda path: read.append(path) or real(path))
    CIFP._THRESHOLDS.clear()                       # a new launch
    assert CARD.build_airports([(33, -85)]) == first and read == []
    assert {p.name: CIFP.read_threshold_dicts(str(p))
            for p in folder.iterdir()} == plain
    CIFP._THRESHOLDS.clear()                       # a build in a new launch
    CIFP.read_threshold_dicts(str(folder / "KBIG.dat"))
    assert len(read) == 1
    CIFP._THRESHOLDS.clear()
    (folder / "KBIG.dat").write_text("", encoding="utf-8", newline="\n")
    card = CARD.build_airports([(33, -85)])
    assert "KBIG" not in {a["icao"] for a in card["airports"]}


def test_the_card_has_a_fit_switch_per_airport(tmp_path, monkeypatch):
    """#2182: one row per airport whose pack may be fitted, its own value
    (the tile's when it has none; off while its custom patch is new), and
    the card's switch is on while any airport fits."""
    import types

    import O4_Airport_Fit as FIT
    import O4_Config_Utils as CFG
    import O4_File_Names as FNAMES
    from o4_engine import build_airports as CARD

    patches = tmp_path / "Patches"
    patches.mkdir()
    (patches / "KASE_custom.patch.osm").write_text("<osm/>", encoding="utf-8",
                                                   newline="")
    monkeypatch.setattr(FNAMES, "patch_dir", lambda lat, lon: str(patches))
    folder = tmp_path / "tile"

    def tile(lat, lon, _dir=""):
        t = types.SimpleNamespace(lat=lat, lon=lon, build_dir=str(folder),
                                  modify_custom_airports=True)
        t.read_from_config = lambda: None
        return t

    monkeypatch.setattr(CFG, "Tile", tile)
    monkeypatch.setattr(CARD, "tile_airports",
                        lambda lat, lon, _dir="", _choice=None: [])

    def packs(cells, _dir=None, homes=None):
        homes.update({"KASE": (39, -107), "KEGE": (39, -107)})
        return [{"name": "P", "path": "/P", "airports": ["KASE", "KEGE"],
                 "objects": 9}]

    monkeypatch.setattr(CARD, "airport_packs", packs)
    card = CARD.build_airports([(39, -107)])
    rows = {r["icao"]: r for r in card["fit_airports"]}
    assert rows["KASE"]["fit"] is False and rows["KASE"]["custom_patch"]
    assert rows["KASE"]["confirm"].startswith(
        "Custom patches are installed for KASE.")
    assert rows["KEGE"] == {"icao": "KEGE", "tile": [39, -107], "fit": True,
                            "custom_patch": False, "confirm": ""}
    assert card["fit_buildings"] is True
    assert CARD.set_airport_fit("+39-107", "kege", False, str(folder)) == {
        "tile": "+39-107", "icao": "KEGE", "fit": False}
    assert FIT.read(str(folder)) == {"KEGE": False}
    card = CARD.build_airports([(39, -107)])
    assert card["fit_buildings"] is False
    with pytest.raises(ValueError):
        CARD.set_airport_fit("39,-107", "KEGE", True)


def test_the_object_stage_skips_only_the_airport_switched_off(tmp_path):
    """#2182: an airport's own switch stands only its own pack down; the
    stage stands down whole only when no airport fits."""
    import types

    import O4_Airport_Fit as FIT
    from auto_patch import object_stage as STAGE

    tile = types.SimpleNamespace(lat=39, lon=-107, build_dir=str(tmp_path),
                                 modify_custom_airports=True)
    FIT.set_fit(str(tmp_path), "KASE", False)
    assert STAGE._pack_stand_down(tile, "KASE")
    assert not FIT.fits(tile, "KASE") and FIT.fits(tile, "KEGE")
    tile.modify_custom_airports = False
    assert not FIT.any_fits(tile)
    FIT.set_fit(str(tmp_path), "KEGE", True)
    assert FIT.any_fits(tile)
    assert STAGE._pack_stand_down(tile, "KASE")
    assert not STAGE._pack_stand_down(tile, "KEGE").startswith('"Modify')


def test_objects_are_counted_outside_the_dsf_folder(tmp_path):
    from o4_engine import build_airports as CARD

    (tmp_path / "objects").mkdir()
    (tmp_path / "objects" / "a.obj").write_text("", encoding="utf-8", newline="")
    (tmp_path / "objects" / "b.AGP").write_text("", encoding="utf-8", newline="")
    (tmp_path / "Earth nav data").mkdir()
    (tmp_path / "Earth nav data" / "c.obj").write_text("", encoding="utf-8", newline="")
    assert CARD.count_objects(str(tmp_path)) == 2


def test_the_event_is_on_the_wire():
    from o4_engine.events import BuildAirportsReady

    event = BuildAirportsReady(request=7, total_s=[1.0, 2.0])
    assert event.event == "BuildAirportsReady"
    swift = os.path.join(os.path.dirname(__file__), "..", "..", "Sources",
                         "SceneryKit", "OrthoEngineClient.swift")
    with open(swift, encoding="utf-8") as handle:
        assert '"BuildAirportsReady"' in handle.read()


def test_an_extent_no_airport_can_have_is_no_size(tmp_path):
    """A mistyped coordinate stretches an extent over tens of km (measured:
    a private strip read as 35 km, priced at up to 54 minutes)."""
    import O4_Airport_Index as INDEX
    from o4_engine import airport_time_model as ATM

    path = str(tmp_path / "index.tsv")
    INDEX.build_index([], path)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for code, runway, north in (("HUB", 3600, 33.05), ("STRIP", 800, 33.32),
                                    ("TYPO", 35000, 33.32)):
            handle.write("\t".join([code, code, "", "", "33.0", "-85.0",
                                    "airport", "33.0", "-85.05", str(north),
                                    "-84.65", str(runway), "3"]) + "\n")
    assert ATM.size_km("HUB", path) > 10
    assert ATM.size_km("STRIP", path) is None
    assert ATM.size_km("TYPO", path) is None
