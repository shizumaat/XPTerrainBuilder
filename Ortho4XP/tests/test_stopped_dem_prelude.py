"""A stopped build never builds its tile DEM on a zero base (#2399).

The owner's +52-002 log: the build was STOPPED while the insets were
fetched ("stopped with the build while ENGLAND1M rested"), yet the vector
step went on -- the base read broke on the stop flag and left the zeros its
raster was initialised to ("Min altitude: 0.0 , Max altitude: 0.0"), and
every inset bake then measured itself against that zero base and printed a
~100 m "vertical datum" warning.  What each test holds:

1. the mechanism: the 3x3 base assembly under a stop returns an all-zero
   raster without reading a cell;
2. the composed tile DEM refuses a read the stop cut short
   (``ElevationReadStopped``) before any densify, ring or smoothing/inset
   bake;
3. the DEM prelude returns its stop ``(None, None)`` -- after a stop during
   the inset fetch it never composes, and a stop during the compose is a
   stop, never a raised failure; without a stop it is unchanged.
"""
from __future__ import annotations

import types

import O4_Airport_Elevation_Insets as INSETS
import O4_Airport_Utils as APT
import O4_DEM_Utils as DEM
import O4_Elevation_Level as ELEVATION_LEVEL
import O4_Lidar_Shoreline as LIDAR_SHORE
import O4_OSM_Utils as OSM
import O4_Sharp_Ground as SHARP
import O4_UI_Utils as UI
import O4_Vector_Map as VMAP
import pytest


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setattr(UI, "red_flag", False)


def _tile():
    return types.SimpleNamespace(lat=52, lon=-2, custom_dem="",
                                 fill_nodata=False, elevation_level="auto")


def test_stopped_base_assembly_is_all_zero(monkeypatch):
    """The mechanism: the assembly breaks on the flag before any cell."""
    monkeypatch.setattr(UI, "red_flag", True)
    asked = []
    monkeypatch.setattr(DEM, "_ensure_cell_elevation",
                        lambda *a, **k: asked.append(a) or True)
    raster = DEM.build_combined_raster("View", 52, -2, False)[-1]
    assert not asked
    assert raster.size and not raster.any()


def test_compose_refuses_a_stopped_read_before_any_bake(monkeypatch):
    monkeypatch.setattr(INSETS, "assemble_inset_composite_source",
                        lambda tile, base: DEM.available_sources[1])
    monkeypatch.setattr(DEM, "_ensure_cell_elevation",
                        lambda *a, **k: pytest.fail("a cell was read"))
    baked = []
    for (module, name) in ((INSETS, "densify_tile_dem_for_insets"),
                           (ELEVATION_LEVEL,
                            "bake_approach_rings_into_alt_dem"),
                           (APT, "smooth_raster_over_airports")):
        monkeypatch.setattr(module, name,
                            lambda *a, _n=name, **k: baked.append(_n))
    monkeypatch.setattr(UI, "red_flag", True)
    with pytest.raises(DEM.ElevationReadStopped):
        VMAP.compose_tile_dem_from_disk(_tile(), {}, write_alt_file=False)
    assert baked == []


def test_refuse_stopped_read_is_silent_without_a_stop():
    DEM.refuse_stopped_read(52, -2)


def _stub_prelude(monkeypatch, insets, compose):
    monkeypatch.setattr(OSM, "OSM_queries_to_OSM_layer",
                        lambda *a, **k: True)
    for name in ("start_background_osm_prefetch",
                 "derive_auto_patch_selection", "_record_coarsened_rings",
                 "boundary_cells_to_warm"):
        monkeypatch.setattr(VMAP, name, lambda *a, **k: ())
    monkeypatch.setattr(VMAP, "build_airports_dico", lambda *a: {})
    monkeypatch.setattr(APT, "list_airports_and_runways", lambda *a: None)
    monkeypatch.setattr(INSETS, "ensure_insets_for_tile", insets)
    for name in ("ensure_tile_overlay", "ensure_approach_rings"):
        monkeypatch.setattr(ELEVATION_LEVEL, name, lambda *a: None)
    monkeypatch.setattr(LIDAR_SHORE, "ensure_lidar_shoreline",
                        lambda *a: None)
    monkeypatch.setattr(SHARP, "ensure", lambda *a: 0)
    monkeypatch.setattr(VMAP, "compose_tile_dem_from_disk", compose)


def test_prelude_stops_after_a_stop_during_the_inset_fetch(monkeypatch):
    composed = []
    _stub_prelude(monkeypatch,
                  lambda *a: setattr(UI, "red_flag", True),
                  lambda *a, **k: composed.append(a))
    assert VMAP.load_airports_and_prepare_dem(_tile()) == (None, None)
    assert composed == []


def test_prelude_turns_a_stopped_compose_into_its_stop(monkeypatch):
    def compose(*a, **k):
        UI.red_flag = True
        DEM.refuse_stopped_read(52, -2)
    _stub_prelude(monkeypatch, lambda *a: None, compose)
    assert VMAP.load_airports_and_prepare_dem(_tile()) == (None, None)


def test_prelude_unchanged_without_a_stop(monkeypatch):
    composed = []
    _stub_prelude(monkeypatch, lambda *a: None,
                  lambda *a, **k: composed.append(a))
    (layer, dico) = VMAP.load_airports_and_prepare_dem(_tile())
    assert layer is not None and dico == {} and len(composed) == 1
