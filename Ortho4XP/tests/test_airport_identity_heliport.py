"""#1355 / #1356: a heliport block, and a CIFP code whose apt.dat block is
another facility.

CIFP ``OR01`` / ``ID31`` are runway strips; Global Airports' blocks of the
same codes are hospital heliports far away that author ONE row-102 helipad
and nothing else.  The build failed the airport with "no reference point
derivable".  Two general rules, each pinned on synthetic apt.dat here:

* :meth:`AptAirport.reference_point` reads the helipads (then the
  boundary, taxi nodes and startups) when there is no runway or pavement;
* :func:`selection.apt_dat_elsewhere` skips a candidate whose apt.dat
  geometry lies outside the tile CIFP placed it in.

Headless, ``tmp_path``, no network.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

from auto_patch import selection as SEL  # noqa: E402
from auto_patch_v2.airport.apt_dat import parse_airport_block, read_airport_block  # noqa: E402

HELIPAD = "102 H1 43.2153936 -123.3570164 0.0 12.20 12.20 2 0 0 0.25 0"


def _apt(tmp_path, header, body):
    path = tmp_path / "apt.dat"
    path.write_text("A\n1000 Version\n\n%s\n%s\n\n99\n" % (header, body),
                    encoding="utf-8", newline="")
    return str(path)


def _heliport(tmp_path):
    return _apt(tmp_path, "17    450 0 0 ZZH1 [H] Hospital",
                "1302 city Nowhere\n" + HELIPAD + "\n19 43.2155582 -123.3567906 1")


def test_a_heliport_block_takes_its_reference_point_from_the_helipad(tmp_path):
    path = _heliport(tmp_path)
    apt = parse_airport_block(read_airport_block(path, "ZZH1"))
    assert not apt.runways and not apt.pavements
    lat, lon = apt.reference_point()
    assert lat == pytest.approx(43.2153936) and lon == pytest.approx(-123.3570164)


def test_a_block_with_no_geometry_still_raises(tmp_path):
    path = _apt(tmp_path, "17    450 0 0 ZZH2 [H] Empty", "1302 city Nowhere")
    apt = parse_airport_block(read_airport_block(path, "ZZH2"))
    with pytest.raises(ValueError, match="no reference point"):
        apt.reference_point()


def test_a_heliport_far_from_the_cifp_tile_is_skipped_not_built(tmp_path):
    """The OR01 shape: CIFP places the code in +45-117, the apt.dat block
    is a heliport at 43.2 N, 123.4 W."""
    path = _heliport(tmp_path)
    why = SEL.apt_dat_elsewhere(path, "ZZH1", 45, -117)
    assert "outside tile +45-117" in why and "skipped" in why
    assert SEL.apt_dat_elsewhere(path, "ZZH1", 43, -124) == ""


def test_a_runway_just_across_the_tile_edge_is_still_this_tiles(tmp_path):
    """Within the seam ask reach of the cell, the block IS the airport:
    a runway 100 m west of lon -77 still belongs to cell (-13, -77)."""
    lon_w = -77.0 - 100.0 / 108800.0
    path = _apt(tmp_path, "1 10 0 0 ZZZZ Test",
                "100 30.00 1 0 0.25 1 1 0 09 -12.1500000 %.7f 0 0 0 0 0 0 "
                "27 -12.1500000 %.7f 0 0 0 0 0 0" % (lon_w - 0.01, lon_w))
    assert SEL.apt_dat_elsewhere(path, "ZZZZ", -13, -77) == ""
    assert SEL.apt_dat_elsewhere(path, "ZZZZ", -13, -76) != ""


def test_the_selector_never_queues_the_far_block(tmp_path, monkeypatch):
    """The candidate is ``apt_dat_elsewhere`` — not ``patch`` — so the
    driver logs the reason and the manifest never expects its patch."""
    import types
    path = _heliport(tmp_path)
    rw = {"18": {"lat": 45.53, "lon": -116.53, "elevation_ft": 0.0},
          "36": {"lat": 45.52, "lon": -116.53, "elevation_ft": 0.0}}
    monkeypatch.setattr("auto_patch_v2.airport.cifp.discover_cifp_airports",
                        lambda p: {"ZZH1": "ZZH1.dat"})
    monkeypatch.setattr("auto_patch_v2.airport.cifp.read_threshold_dicts",
                        lambda p: dict(rw))
    monkeypatch.setattr("auto_patch_v2.airport.cifp.xplane_root_from_cifp_path",
                        lambda p: "/fake/xplane")
    monkeypatch.setattr("auto_patch.build_support._pick_best_apt_dat_against_osm",
                        lambda root, icao, *a, **k: path)
    tile = types.SimpleNamespace(lat=45, lon=-117)
    (c,) = SEL.select_patch_airports(tile, str(tmp_path), "All")
    assert c.disposition == "apt_dat_elsewhere" and "skipped" in c.reason
    assert SEL.patch_set([c]) == set()


def test_a_seaplane_base_takes_its_reference_point_from_the_water_runway(tmp_path):
    """#1897: a row-16 seaplane base authors one row-101 water runway (and
    an EMPTY 1302 datum); its reference point is the runway's midpoint,
    not a refusal that stops a strict tile build."""
    path = _apt(tmp_path, "16      0 0 0 ZZS1 [S] Harbor",
                "1302 datum_lat \n1302 datum_lon \n"
                "101 97.33 0 14  55.34634703 -131.67883054 32  "
                "55.34318616 -131.66116806")
    apt = parse_airport_block(read_airport_block(path, "ZZS1"))
    assert not apt.runways and not apt.pavements and not apt.helipads
    lat, lon = apt.reference_point()
    assert lat == pytest.approx(0.5 * (55.34634703 + 55.34318616))
    assert lon == pytest.approx(0.5 * (-131.67883054 + -131.66116806))


# ── #2400: a heliport with no CIFP file is a patch candidate from apt.dat
#    alone, when OSM shows its helipad or its pack flattens its ground ──
def _index_entry(code, lat, lon, category="heliport"):
    import O4_Airport_Index as AIRPORT_INDEX
    return AIRPORT_INDEX.AirportEntry(code=code, name="Pad", city="",
                                      country="", lat=lat, lon=lon,
                                      category=category)


def _heliport_selection(tmp_path, monkeypatch, body="", *, chosen=(),
                        global_pack=True, mode="Mapped", cifp=()):
    path = _apt(tmp_path, "17    450 0 0 ZZH1 [H] Hospital",
                HELIPAD + ("\n" + body if body else ""))
    monkeypatch.setattr("O4_Airport_Apt_Identity.tile_apt_dat_airports",
                        lambda lat, lon: [_index_entry("ZZH1", 43.2154, -123.357)])
    monkeypatch.setattr("auto_patch.build_support._pick_best_apt_dat_against_osm",
                        lambda root, icao, *a, **k: path)
    monkeypatch.setattr("auto_patch_v2.airport.apt_dat.global_candidates",
                        lambda root: (path,) if global_pack else ())
    return SEL._heliport_candidates(43, -124, "/fake/xplane", mode,
                                   taken=cifp, helipad_heliports=chosen), path


def test_heliport_seeded_by_an_osm_helipad_is_a_patch_candidate(tmp_path, monkeypatch):
    (cands, path) = _heliport_selection(tmp_path, monkeypatch, chosen=["ZZH1"])
    (c,) = cands
    assert (c.icao, c.disposition, c.cifp_file, c.apt_dat) == ("ZZH1", "patch", "", path)
    assert c.runways == {"H:H1": {"lat": 43.2153936, "lon": -123.3570164,
                                  "elevation_m": None, "displaced_m": 0.0}}


def test_pack_heliport_is_admitted_only_when_its_pack_flattens_it(tmp_path, monkeypatch):
    (cands, _) = _heliport_selection(tmp_path, monkeypatch, global_pack=False)
    assert cands == []          # a pack heliport without flatten may be a roof
    (cands, _) = _heliport_selection(tmp_path, monkeypatch, "1302 flatten 1",
                                     global_pack=False)
    assert [c.disposition for c in cands] == ["patch"]
    (cands, _) = _heliport_selection(tmp_path, monkeypatch, "1302 flatten 1")
    assert cands == []          # Global Airports is no pack's claim


def test_heliport_with_cifp_is_not_added(tmp_path, monkeypatch):
    (cands, _) = _heliport_selection(tmp_path, monkeypatch, chosen=["ZZH1"],
                                     cifp={"ZZH1"})
    assert cands == []


# ── RULINGS 2026-12-07f: the "Heliports without runway data" picker ──
@pytest.mark.parametrize("mode, pack, mapped", [
    ("Off", "not_chosen", "not_chosen"),
    ("Installed", "patch", "not_chosen"),
    ("Mapped", "patch", "patch"),
])
def test_the_heliport_picker_chooses_pack_and_mapped_heliports(
        tmp_path, monkeypatch, mode, pack, mapped):
    def disposition(**kw):
        (cands, _) = _heliport_selection(tmp_path, monkeypatch, mode=mode, **kw)
        (c,) = cands
        return c.disposition.replace("heliport_", "")
    assert disposition(body="1302 flatten 1", global_pack=False) == pack
    assert disposition(chosen=["ZZH1"]) == mapped


def test_the_picker_is_read_from_the_tile_whatever_the_airport_mode(
        tmp_path, monkeypatch):
    """A CIFP-less heliport's code (here not ICAO-shaped) is never the
    airport mode's to filter; auto_patch=None still turns it all off."""
    import types
    path = _apt(tmp_path, "17    450 0 0 XZH0049 [H] Pack pad",
                HELIPAD + "\n1302 flatten 1")
    monkeypatch.setattr("O4_Airport_Apt_Identity.tile_apt_dat_airports",
                        lambda lat, lon: [_index_entry("XZH0049", 43.2154, -123.357)])
    monkeypatch.setattr("auto_patch.build_support._pick_best_apt_dat_against_osm",
                        lambda root, icao, *a, **k: path)
    monkeypatch.setattr("auto_patch_v2.airport.apt_dat.global_candidates",
                        lambda root: ())
    monkeypatch.setattr("auto_patch_v2.airport.cifp.discover_cifp_airports",
                        lambda p: {})
    monkeypatch.setattr("auto_patch_v2.airport.cifp.xplane_root_from_cifp_path",
                        lambda p: "/fake/xplane")
    tile = types.SimpleNamespace(lat=43, lon=-124)
    assert SEL.resolved_heliport_mode(tile) == "Installed"     # the default
    assert SEL.patch_set(SEL.select_patch_airports(tile, "/c", "ICAO")) == {"XZH0049"}
    assert SEL.select_patch_airports(tile, "/c", "None") == []
    tile.auto_patch_heliports = "Off"
    assert SEL.patch_set(SEL.select_patch_airports(tile, "/c", "All")) == set()


def test_the_load_filter_follows_the_selection_for_heliports():
    import types
    pick = SEL.PatchCandidate("XZH0049", "", {"H:H1": {}}, "patch")
    left = SEL.PatchCandidate("ZZH2", "", {"H:H1": {}}, "heliport_not_chosen")
    tile = types.SimpleNamespace(auto_patch="ICAO",
                                 auto_patch_selection=[pick, left])
    assert SEL.auto_patch_admitted(tile, "XZH0049")     # not ICAO-shaped
    tile.auto_patch = "All"
    assert not SEL.auto_patch_admitted(tile, "ZZH2")    # a stale file stays off
    assert SEL.auto_patch_admitted(tile, "KXYZ")        # CIFP airports: the mode
    tile.auto_patch = "None"
    assert not SEL.auto_patch_admitted(tile, "XZH0049")


# ── RULINGS 2026-12-08a: a heliport the picker grades gets an inset ──
@pytest.mark.parametrize("picker, inset_mode, expected", [
    ("Installed", "ICAO", ["KXYZ", "XZH0049"]),
    ("Mapped", "ICAO", ["KXYZ", "XZH0049"]),
    ("Off", "ICAO", ["KXYZ"]),
    ("Installed", "None", []),
    ("Off", "All", ["KXYZ", "XZH0049", "ZZ12"]),   # All: every named key
])
def test_a_graded_heliport_gets_an_elevation_inset(
        tmp_path, monkeypatch, picker, inset_mode, expected):
    """The tile's inset selection is the inset mode's code filter plus the
    heliports its patch selection grades (whatever their code); inset
    mode "None" still selects nothing."""
    import types
    path = _apt(tmp_path, "17    450 0 0 XZH0049 [H] Pack pad",
                HELIPAD + "\n1302 flatten 1")
    monkeypatch.setattr("O4_Airport_Apt_Identity.tile_apt_dat_airports",
                        lambda lat, lon: [_index_entry("XZH0049", 43.2154, -123.357)])
    monkeypatch.setattr("auto_patch.build_support._pick_best_apt_dat_against_osm",
                        lambda root, icao, *a, **k: path)
    monkeypatch.setattr("auto_patch_v2.airport.apt_dat.global_candidates",
                        lambda root: ())
    monkeypatch.setattr("auto_patch_v2.airport.cifp.discover_cifp_airports",
                        lambda p: {})
    monkeypatch.setattr("auto_patch_v2.airport.cifp.xplane_root_from_cifp_path",
                        lambda p: "/fake/xplane")
    tile = types.SimpleNamespace(lat=43, lon=-124, auto_patch_heliports=picker,
                                 airport_elevation_insets=inset_mode)
    tile.auto_patch_selection = SEL.select_patch_airports(tile, "/c", "ICAO")
    dico = {"KXYZ": {}, "XZH0049": {}, "ZZ12": {}, ("w", 1): {}}
    assert sorted(SEL.tile_inset_keys(tile, dico)) == expected
    assert SEL.inset_admits(tile, "XZH0049") == ("XZH0049" in expected)


def test_without_a_derived_selection_the_inset_mode_alone_decides():
    import types
    tile = types.SimpleNamespace(airport_elevation_insets="ICAO")
    assert SEL.tile_inset_keys(tile, {"KXYZ": {}, "XZH0049": {}}) == ["KXYZ"]
    left = SEL.PatchCandidate("XZH0049", "", {}, "heliport_not_chosen")
    tile.auto_patch_selection = [left]
    assert not SEL.inset_admits(tile, "XZH0049")


# ── RULINGS 2026-12-08d: every ICAO-airport setting admits a graded heliport ──
def test_the_icao_cover_admits_a_graded_heliport():
    """``tile_icao_keys`` (the "ICAO" sharper-imagery cover): key_type
    "icao" plus the heliports the patch selection grades; a heliport the
    picker left out, or a tile with no derived selection, stays out."""
    import types

    import O4_Airport_Modes as MODES
    dico = {"KXYZ": {"key_type": "icao"}, "XZH0049": {"key_type": "local_ref"},
            "ZZ12": {"key_type": "local_ref"}, ("w", 1): {"key_type": "repr_node"}}
    tile = types.SimpleNamespace()
    assert MODES.tile_icao_keys(tile, dico) == ["KXYZ"]
    tile.auto_patch_selection = [SEL.PatchCandidate("XZH0049", "", {}, "patch")]
    assert MODES.tile_icao_keys(tile, dico) == ["KXYZ", "XZH0049"]
    tile.auto_patch_selection = [
        SEL.PatchCandidate("XZH0049", "", {}, "heliport_not_chosen")]
    assert MODES.tile_icao_keys(tile, dico) == ["KXYZ"]


def test_flat_site_prep_considers_a_graded_heliport():
    from auto_patch.flat_site_mode import tile_icao_candidates
    dico = {"KXYZ": {}, "XZH0049": {}, ("w", 1): {}}
    assert tile_icao_candidates(dico) == ["KXYZ"]
    assert tile_icao_candidates(dico, {"XZH0049"}) == ["KXYZ", "XZH0049"]


def test_the_v2_dem_expects_the_inset_of_a_graded_heliport():
    import types

    from auto_patch_v2.airport.dem_production import ProductionDem
    dem = object.__new__(ProductionDem)
    dem.icao = "XZH0049"
    tile = types.SimpleNamespace(airport_elevation_insets="ICAO")
    assert not dem._expects_inset(tile)
    tile.auto_patch_selection = [SEL.PatchCandidate("XZH0049", "", {}, "patch")]
    assert dem._expects_inset(tile)
    tile.airport_elevation_insets = "None"
    assert not dem._expects_inset(tile)


def test_a_reused_vector_step_keeps_the_graded_heliport_in_the_cover(
        monkeypatch):
    """The vector step stamps the graded heliport into the persisted
    dictionary; a later imagery step with no derived selection (vector
    step reused) still admits it."""
    import types

    import O4_Airport_Modes as MODES
    import O4_Airport_Utils as APT
    import O4_Vector_Map as VMAP
    saved = []
    monkeypatch.setattr(APT, "save_airport_info",
                        lambda tile, dico: saved.append(dict(dico)))
    dico = {"KXYZ": {"key_type": "icao"}, "XZH0049": {"key_type": "local_ref"},
            "XZH0050": {"key_type": "local_ref"}}
    tile = types.SimpleNamespace(
        auto_patch_selection=[SEL.PatchCandidate("XZH0049", "", {}, "patch")])
    VMAP._stamp_graded_heliports(tile, dico)
    assert len(saved) == 1
    assert MODES.tile_icao_keys(types.SimpleNamespace(), saved[0]) == [
        "KXYZ", "XZH0049"]
    VMAP._stamp_graded_heliports(types.SimpleNamespace(), {"KXYZ": {}})
    assert len(saved) == 1                        # nothing graded: no write


# ── RULINGS 2026-12-08f: an edited (manual) heliport patch grades it too ──
@pytest.mark.parametrize("picker", ["Installed", "Off"])
def test_an_edited_heliport_patch_is_a_graded_airport(
        tmp_path, monkeypatch, picker):
    """A CIFP-less heliport covered by the user's ``_edited`` patch is a
    ``"manual"`` candidate; the tile grades it whatever the picker says,
    so every ICAO-airport consumer admits it (the sharper-imagery cover,
    the inset, flat-site prep, the bathymetry anchor), and the object
    stage re-places its pack against the mesh (placement not skipped)."""
    import types

    import O4_Airport_Modes as MODES
    path = _apt(tmp_path, "17    450 0 0 XZH0049 [H] Pack pad",
                HELIPAD + "\n1302 flatten 1")
    monkeypatch.setattr("O4_Airport_Apt_Identity.tile_apt_dat_airports",
                        lambda lat, lon: [_index_entry("XZH0049", 43.2154, -123.357)])
    monkeypatch.setattr("auto_patch.build_support._pick_best_apt_dat_against_osm",
                        lambda root, icao, *a, **k: path)
    monkeypatch.setattr("auto_patch_v2.airport.apt_dat.global_candidates",
                        lambda root: ())
    monkeypatch.setattr("auto_patch_v2.airport.cifp.discover_cifp_airports",
                        lambda p: {})
    monkeypatch.setattr("auto_patch_v2.airport.cifp.xplane_root_from_cifp_path",
                        lambda p: "/fake/xplane")
    tile = types.SimpleNamespace(lat=43, lon=-124, auto_patch="ICAO",
                                 auto_patch_heliports=picker,
                                 airport_elevation_insets="ICAO")
    tile.auto_patch_selection = SEL.select_patch_airports(
        tile, "/c", "ICAO", manual_icaos=["XZH0049"])
    assert [c.disposition for c in tile.auto_patch_selection] == ["manual"]
    assert SEL.patched_heliports(tile) == {"XZH0049"}
    dico = {"KXYZ": {"key_type": "icao"}, "XZH0049": {"key_type": "local_ref"}}
    assert MODES.tile_icao_keys(tile, dico) == ["KXYZ", "XZH0049"]
    assert SEL.inset_admits(tile, "XZH0049")
    assert SEL.auto_patch_admitted(tile, "XZH0049")
    patch_dir = tmp_path / "Patches"
    patch_dir.mkdir()
    for name in ("XZH0049_auto.patch.osm", "XZH0049_edited.patch.osm"):
        (patch_dir / name).write_text("<osm/>", encoding="utf-8", newline="\n")
    assert SEL.auto_patch_not_applied(tile, "XZH0049", str(patch_dir),
                                      edited_ok=True) is None
    assert "XZH0049_edited.patch.osm" in SEL.auto_patch_not_applied(
        tile, "XZH0049", str(patch_dir))
