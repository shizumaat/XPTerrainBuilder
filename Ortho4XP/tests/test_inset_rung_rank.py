"""#2427 (RULINGS 2026-12-09b): the bake and the composite rank an airport's
cached insets by the LADDER POSITION OF THE RUNG EACH DELIVERED, never by
provider code alone -- KMSO's USGS3DEP inset (priority 100) delivered only its
1/3 arc-second rung (10 m) and baked over the MTMSL1M 1 m lidar (90)."""
import json
import os
import types

import O4_File_Names as FNAMES
import O4_Airport_Elevation_Insets as INSETS
import O4_Unpatched_Airports as UNPATCHED
from tests.inset_code import patch_inset_code

LAT, LON = 46, -115


def _tile():
    return types.SimpleNamespace(
        lat=LAT, lon=LON, dem=None, custom_dem="",
        airport_elevation_insets=True, airport_elevation_providers="auto",
        airport_elevation_level="auto", airport_elevation_inset_margin_m=1000.0,
        airport_elevation_inset_feather_m=60.0, working_grid_arc_seconds="auto")


def _cache(monkeypatch, tmp_path, usgs_delivered_rung):
    """Two synthetic cached insets of one airport: USGS3DEP delivered at
    ``usgs_delivered_rung`` of its ladder (0 = 1 m, 6 = 1/3 arc-second) and
    MTMSL1M at its own 1 m."""
    monkeypatch.setattr(FNAMES, "Elevation_dir", str(tmp_path))
    patch_inset_code(monkeypatch, "has_gdal", True)
    INSETS.initialize_elevation_providers_dict()
    os.makedirs(FNAMES.airport_inset_directory(LAT, LON), exist_ok=True)
    rungs = [{"rung": 0, "label": "1 meter", "native_resolution_m": 1.0},
             {"rung": 6, "label": "1/3 arc-second", "native_resolution_m": 10.0}]
    native = {0: 1.0, 6: 10.0}[usgs_delivered_rung]
    sidecars = {
        "USGS3DEP": {"provider": "USGS3DEP", "native_resolution_m": native,
                     "ladder": {"delivered_rung": usgs_delivered_rung,
                                "rungs_tried": rungs}},
        "MTMSL1M": {"provider": "MTMSL1M", "native_resolution_m": 1.0},
    }
    paths = {}
    for (code, meta) in sidecars.items():
        path = FNAMES.airport_inset_dem(LAT, LON, "KMSO", code)
        with open(path, "wb") as handle:
            handle.write(b"synthetic-raster")
        with open(path[:-4] + ".json", "w", encoding="utf-8",
                  newline="\n") as handle:
            json.dump(meta, handle)
        paths[code] = path
    return paths


def test_a_coarse_delivered_rung_bakes_under_the_finer_lidar(tmp_path, monkeypatch):
    paths = _cache(monkeypatch, tmp_path, usgs_delivered_rung=6)
    order = INSETS.bake_candidate_inset_paths(_tile(), keep_declined=True)
    # the composite's last token wins and a later bake overwrites
    assert order == [paths["USGS3DEP"], paths["MTMSL1M"]]
    assert INSETS.baked_inset_paths_for_icao(LAT, LON, "KMSO")[0] == paths["MTMSL1M"]
    # the fetch loop's ranking is unchanged: USGS3DEP is still asked first
    assert INSETS.cached_inset_paths_for_icao(LAT, LON, "KMSO")[0] == paths["USGS3DEP"]


def test_at_one_resolution_the_provider_priority_still_decides(tmp_path, monkeypatch):
    paths = _cache(monkeypatch, tmp_path, usgs_delivered_rung=0)
    order = INSETS.bake_candidate_inset_paths(_tile(), keep_declined=True)
    assert order == [paths["MTMSL1M"], paths["USGS3DEP"]]


def test_the_delivered_rung_names_the_resolution(tmp_path, monkeypatch):
    paths = _cache(monkeypatch, tmp_path, usgs_delivered_rung=6)
    assert INSETS._inset_delivered_resolution_m(paths["USGS3DEP"]) == 10.0
    assert INSETS._inset_delivered_resolution_m(paths["MTMSL1M"]) == 1.0
    os.remove(paths["MTMSL1M"][:-4] + ".json")
    # no sidecar: the provider definition's own resolution
    assert INSETS._inset_delivered_resolution_m(
        paths["MTMSL1M"], {"native_resolution_m": "1"}) == 1.0


def test_the_recorded_winner_is_the_raster_baked_last(tmp_path, monkeypatch):
    """The sidecar's ``airport_inset_sources`` names the last entry of the
    bake order: with the rung rank that is the 1 m lidar, as v2's
    ``_finest_inset`` (the build log's class) reads it."""
    paths = _cache(monkeypatch, tmp_path, usgs_delivered_rung=6)
    order = INSETS.bake_candidate_inset_paths(_tile(), keep_declined=True)
    entries = [INSETS._inset_bake_provenance_entry(p) for p in order]
    rows = UNPATCHED.record_inset_sources(types.SimpleNamespace(), entries)
    assert rows == [{"icao": "KMSO", "provider": "MTMSL1M", "resolution_m": 1.0}]
    assert paths["MTMSL1M"] == order[-1]
