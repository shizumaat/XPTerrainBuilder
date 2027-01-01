"""M1 loader twins: the CYXY fixtures (the custom pack's apt.dat block,
its CIFP RWY records, cropped OSM feeds, the cropped DSFTool dump, a
synthetic DEM + inset) round-trip through ``airport.load``; the record
grammars, the bezier flattening, the DEM composite and the pack
selection are checked in isolation."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from authored_world import old_path

from auto_patch_v2.airport import apt_dat as A
from auto_patch_v2.airport import cifp as C
from auto_patch_v2.airport import dem as D
from auto_patch_v2.airport import dsf as S
from auto_patch_v2.airport import osm as O
from auto_patch_v2.airport import pack as P
from auto_patch_v2.airport.load import (Inputs, load_with_report,
                                        normalise_surface)
from auto_patch_v2.law.reference_code import runway_code_letter, runway_code_number
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import Surface
from auto_patch_v2.model.frame import Frame

FIX = Path(__file__).resolve().parent / "fixtures" / "CYXY"


def fixture_inputs() -> Inputs:
    return Inputs(xplane_root=str(FIX), cifp_dir=str(FIX / "CIFP"),
                  osm_root=str(FIX / "OSM_data"),
                  elevation_root=str(FIX / "Elevation_data"), dem_frame="authored",
                  mod_cache_root=str(FIX / "Airport_mod_cache"))


@pytest.fixture(scope="module")
def cyxy():
    return load_with_report("CYXY", fixture_inputs(), old_path(Law.for_airport("CYXY")))


def test_a_missing_footprint_file_is_said_and_the_capture_tells_lost_from_none(cyxy, tmp_path):
    """Same pack, its dump in hand, the sidecar gone: the load says so with the
    count.  The capture refuses only where its own refresh has the rings."""
    import dataclasses as dc
    import importlib.util
    import shutil
    from auto_patch_v2.airport.load import footprint_warning
    a, rep = cyxy
    assert rep.footprints_missing == () and footprint_warning(rep) is None
    root = tmp_path / "cache"
    shutil.copytree(FIX / "Airport_mod_cache", root)
    gone = [p for p in root.rglob("o4_object_footprints_*")]
    assert gone
    for p in gone:
        p.unlink()
    b, bare = load_with_report("CYXY", dc.replace(fixture_inputs(), mod_cache_root=str(root)),
                               old_path(Law.for_airport("CYXY")))
    assert len(a.buildings) - len(b.buildings) == rep.buildings_by_source["dsf:object"]
    assert len(bare.footprints_missing) == 1
    assert "no building-footprint file for 1 scenery pack tile(s)" in footprint_warning(bare)
    spec = importlib.util.spec_from_file_location(
        "v2_solve_replay", Path(__file__).resolve().parents[2] / "tools" / "v2_solve_replay.py")
    VR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(VR)
    lost = lambda r: VR.lost_footprints(bare.footprints_missing, a.pack.name, str(r))  # noqa: E731
    assert lost(FIX / "Airport_mod_cache") == list(bare.footprints_missing)
    assert lost(root) == []                  # the refresh made none: no object building


# ── fixtures stay small ──────────────────────────────────────────────────

def test_fixture_budget_200kb():
    total = sum(p.stat().st_size for p in FIX.rglob("*") if p.is_file())
    assert total <= 200 * 1024, total


# ── apt.dat ──────────────────────────────────────────────────────────────

def test_pack_selection_prefers_custom_pack_with_pavement():
    sel = P.select_pack(str(FIX), "CYXY")
    assert sel is not None and sel.name == "CYXY Fixture" and sel.custom
    assert A.find_apt_dat(str(FIX), "ZZZZ") is None


def test_block_grammar(cyxy):
    a, rep = cyxy
    assert a.icao == "CYXY" and a.name.startswith("Whitehorse")
    assert [r.id for r in a.runways] == ["14R/32L", "14L/32R", "02/20"]
    r = a.runways[0]
    assert r.width_m == pytest.approx(45.72) and r.surface == Surface.ASPHALT
    # 45.72 m reads E by width; no precision-marked end caps it at B, the
    # wide-runway floor and the fixture's 1301 class C lift it to C (11-07a)
    assert 2890 < r.length_m < 2905 and r.code_number == 4 and r.code_letter == "C"
    assert a.runways[2].code_number == 1               # 428 m: code 1
    assert a.runways[2].ends[1].overrun_m == pytest.approx(120.0)
    assert rep.helipads == ("H1", "H2", "H3", "H4", "H5", "H6")   # reported, not graded
    assert len([p for p in a.pavements if p.id.startswith("pav")]) == 31
    assert sum(len(p.holes) for p in a.pavements) >= 3
    assert len(a.linear_features) == 72 and len(a.boundaries) == 1
    assert len(a.taxi_nodes) == 188 and len(a.taxi_edges) == 105
    assert len(a.ground_routes) == 86 and len(a.startups) == 20
    assert {e.width_class for e in a.taxi_edges if not e.is_runway} == \
        {"A", "B", "C", "D", "E"}
    assert sum(1 for e in a.taxi_edges if e.is_runway) == 18
    assert a.frame.origin == pytest.approx((60.710278, -135.067778))
    assert a.frame.identity_dp == 11
    assert a.elevation_m == pytest.approx(2314 * 0.3048)


def test_surface_normalisation():
    assert normalise_surface(23) == Surface.ASPHALT
    assert normalise_surface(53) == Surface.CONCRETE
    assert normalise_surface(2) == Surface.CONCRETE
    assert normalise_surface(13) == Surface.WATER
    law = Law.load()
    assert runway_code_number(law, 799) == 1 and runway_code_number(law, 1800) == 4
    assert runway_code_letter(law, 30.48) == "C" and runway_code_letter(law, 45.72) == "E"


def test_bezier_flattening_bounds():
    """A 40 m quadratic bezier span tessellates to a few vertices, each
    within the sagitta bound of the exact curve (and the straight-chord
    rule leaves a 1 m corner-softening bezier alone)."""
    lat = 60.71
    m = 1.0 / 111320.0
    lonm = m / math.cos(math.radians(lat))

    def node(rt, x, y, cx=None, cy=None):
        r = [rt, f"{lat + y * m:.10f}", f"{-135.0 + x * lonm:.10f}"]
        if cx is not None:
            r += [f"{lat + cy * m:.10f}", f"{-135.0 + cx * lonm:.10f}"]
        return r

    rows = [["110", "1", "0.00", "0.0"], node("112", 0, 40, 30, 40),
            node("111", 40, 0), node("113", 0, 0)]
    pv = A._pavement(rows[0], rows[1:], 0)
    assert pv is not None
    ring = pv.rings[0]
    assert 5 <= len(ring) <= 30
    exact = [((1 - t) ** 2 * 0 + 2 * (1 - t) * t * 30 + t * t * 40,
              (1 - t) ** 2 * 40 + 2 * (1 - t) * t * 40 + t * t * 0)
             for t in [i / 400 for i in range(401)]]
    for lon, la in ring:
        x, y = (lon + 135.0) / lonm, (la - lat) / m
        if 0.5 < x < 39.5:
            assert min(math.hypot(x - ex, y - ey) for ex, ey in exact) < 0.5, (x, y)
    soft = [["110", "1", "0.00", "0.0"], node("112", 0, 40, 0.3, 40.3),
            node("111", 40, 0), node("113", 0, 0)]
    assert len(A._pavement(soft[0], soft[1:], 0).rings[0]) == 3


def test_dsf_facade_control_point_is_the_last_two_columns():
    """A facade winding at cpp 5 is ``lon lat wall ctrl_lon ctrl_lat``:
    the control point is the LAST two columns, never columns 2-3
    (measured SPJC M3b: one Cargo_Terminal.fac winding read ``wall``
    as ``ctrl_lon`` and flattened 2,000 km wide; its union swallowed
    128 of 135 pads)."""
    pts5 = [["-77.1203", "-12.0046", "4.0", "-77.1203", "-12.0046"],
            ["-77.1203", "-12.0047", "4.0", "-77.1203", "-12.0047"],
            ["-77.1202", "-12.0047", "4.0", "-77.1202", "-12.0047"],
            ["-77.1202", "-12.0046", "4.0", "-77.1202", "-12.0046"]]
    ring5 = S._flatten(pts5, 5)
    assert len(ring5) == 4
    assert all(-77.2 < lon < -77.0 and -12.1 < lat < -11.9 for lon, lat in ring5)
    # cpp 3 (lon lat wall) has no control point at all
    ring3 = S._flatten([p[:3] for p in pts5], 3)
    assert ring3 == ring5
    # a real cpp-5 bezier (control off the node) still tessellates
    bez = [list(p) for p in pts5]
    bez[0][3], bez[0][4] = "-77.12035", "-12.00465"
    assert len(S._flatten(bez, 5)) > 4


def test_block_sha_is_stable():
    block = A.read_airport_block(str(FIX / "Custom Scenery" / "CYXY Fixture"
                                     / "Earth nav data" / "apt.dat"), "CYXY")
    assert block and A.block_sha256(block) == A.block_sha256(list(block))


# ── CIFP ─────────────────────────────────────────────────────────────────

def test_cifp_join(cyxy):
    a, rep = cyxy
    assert C.parse_lat("N60431814") == pytest.approx(60.7217, abs=1e-4)
    assert C.parse_lon("W135043590") == pytest.approx(-135.0766, abs=1e-4)
    recs = C.read_cifp_runways(str(FIX / "CIFP" / "CYXY.dat"))
    assert set(recs) == {"02", "14L", "14R", "20", "32L", "32R"}
    assert rep.cifp_missing_ends == ()
    ends = {e.name: e.threshold_elev_m for r in a.runways for e in r.ends}
    assert ends["14R"] == pytest.approx(2277 * 0.3048)
    assert ends["32L"] == pytest.approx(2317 * 0.3048)
    assert C.match_designator("2", recs) is recs["02"]
    assert C.match_designator("99", recs) is None


# ── OSM ──────────────────────────────────────────────────────────────────

def test_osm_feeds(cyxy):
    a, rep = cyxy
    assert len(rep.osm_sources) == 3
    kinds = {w.kind for w in a.osm_ways}
    assert kinds == {"airports", "airport_small_roads", "big_roads"}
    assert any(w.tags.get("aeroway") == "taxiway" for w in a.osm_ways)
    assert any(w.tags.get("bridge") for w in a.osm_ways)
    assert set(O.TAGS_OF_INTEREST) >= {"highway", "bridge", "tunnel", "layer"}
    assert _fwd(O.feed_path(str(FIX / "OSM_data"), 60, -136, "airports")).endswith(
        "+60-140/+60-136/+60-136_airports.osm.bz2")
    assert rep.buildings_by_source["osm"] == 4


def test_the_osm_witness_names_the_feeds_the_load_could_read(cyxy, tmp_path):
    """#880: the load records ``osm.feed_witness`` (the patch gate's
    ``o4_osm``); it moves when a feed in the 3x3 neighbourhood appears,
    and not for one outside it."""
    import shutil
    a, rep = cyxy
    tile, digest = rep.osm_witness.split("|")
    assert tile == "60,-136" and len(digest) == 16
    root = tmp_path / "OSM_data"
    shutil.copytree(FIX / "OSM_data", root)
    before = O.feed_witness(str(root), 60, -136)
    assert before.startswith("60,-136|")
    far = Path(O.feed_path(str(root), 62, -136, "big_roads"))
    far.parent.mkdir(parents=True, exist_ok=True)
    far.write_bytes(b"<osm/>")
    assert O.feed_witness(str(root), 60, -136) == before
    near = Path(O.feed_path(str(root), 61, -135, "big_roads"))
    near.parent.mkdir(parents=True, exist_ok=True)
    near.write_bytes(b"<osm/>")
    assert O.feed_witness(str(root), 60, -136) != before



def test_the_osm_content_stamp_is_what_the_gate_recomputes(cyxy):
    """#2050: the load's ``o4_osm_content`` is exactly the gate's
    ``osm_content.content_stamp`` over the box it names — the two sides
    of the content key can never disagree on an unchanged corpus."""
    from auto_patch_v2.airport import osm_content as OC
    a, rep = cyxy
    lat, lon, radius, feeds = OC.parse_stamp(rep.osm_content)
    assert set(feeds) == set(O.FEEDS) and radius == 0.05
    assert OC.content_stamp(str(FIX / "OSM_data"), lat, lon, radius) == \
        rep.osm_content


# ── DSF ──────────────────────────────────────────────────────────────────

def test_dsf_dump(cyxy):
    a, rep = cyxy
    assert rep.dsf_dump_path and rep.dsf_dump_path.endswith("+60-136.dsf.fixture.text")
    assert rep.buildings_by_source["dsf:fac"] >= 60
    assert rep.buildings_by_source["dsf:object"] == 2       # the cached OBJ8 footprints
    assert rep.dsf_pavements >= 40                          # stock .pol pages
    assert any(p.id.startswith("dsf:pol") and p.surface == Surface.CONCRETE
               for p in a.pavements)
    assert len(a.dsf_objects) == 30 and rep.unresolved_objects == 30
    assert S.building_role_for_def("lib/airport/Modern_Airports/Terminal_kit/term_building_Ground_01.fac") == "terminal"
    assert S.building_role_for_def("lib/g10/global_objects/wall_res_stucco.fac") is None
    assert S.is_pavement_def("lib/airport/pavement/asphalt_5L.pol")
    assert not S.is_pavement_def("lib/airport/lines/20_road_edge.lin")
    assert not S.is_pavement_def("lib/airport/markings/DrapedDirSigns.pol")


# ── DEM ──────────────────────────────────────────────────────────────────

def test_dem_composite_and_feather(cyxy):
    a, rep = cyxy
    assert "inset" in rep.dem_provenance and rep.dem_provenance["inset_provider"] == "FIXTURE"
    dem = a.dem
    base = D.HgtRaster.read(str(FIX / "Elevation_data" / "+60-140" / "N60W136.hgt"), 60, -136)
    ins = dem.inset
    assert ins is not None
    # inside the inset core (> feather from its edge) the composite IS the inset
    lat, lon = 60.7103, -135.0678
    x, y = _xy(dem, lat, lon)
    zi = float(ins.sample(np.array([lat]), np.array([lon]))[0])
    assert dem.z(x, y) == pytest.approx(zi, abs=1e-6)
    assert zi > float(base.sample(np.array([lat]), np.array([lon]))[0])
    # far outside the inset the composite is the base
    lat2, lon2 = 60.60, -135.20
    zb2 = float(base.sample(np.array([lat2]), np.array([lon2]))[0])
    assert dem.z(*_xy(dem, lat2, lon2)) == pytest.approx(zb2, abs=1e-6)
    # across the feather the weight ramps 0 -> 1 from the inset edge: an
    # in-memory 1 m inset (base + 10 m) beside the fixture base
    lat_n, lon_w = 60.72, -135.10
    dlat = 1.0 / 111320.0
    dlon = dlat / math.cos(math.radians(60.71))
    rr = np.arange(400)[:, None]
    cc = np.arange(400)[None, :]
    lat_c = lat_n - (rr + 0.5) * dlat
    lon_c = lon_w + (cc + 0.5) * dlon
    data = base.sample(np.broadcast_to(lat_c, (400, 400)).copy(),
                       np.broadcast_to(lon_c, (400, 400)).copy()).astype(np.float32) + 10.0
    hi_ins = D.GeoTiffRaster("mem", lon_w, lat_n, dlon, dlat, data, None)
    dem2 = D.DemSampler(a.frame, str(FIX / "Elevation_data"), hi_ins, 60.0, {})
    mid = lat_n - 200 * dlat
    for d, lo, hi in ((1.0, 0.0, 0.05), (30.0, 0.45, 0.55), (90.0, 0.98, 1.02)):
        lon_d = lon_w + d * dlon
        zb = float(base.sample(np.array([mid]), np.array([lon_d]))[0])
        z = dem2.z(*_xy(dem2, mid, lon_d))
        frac = (z - zb) / 10.0
        assert lo - 0.02 <= frac <= hi + 0.02, (d, frac)
    assert not math.isnan(dem.z(0.0, 0.0))
    xmin, ymin, xmax, ymax = dem.bounds()
    assert xmin < 0 < xmax and ymin < 0 < ymax


def _xy(dem, lat, lon):
    from pyproj import Transformer
    fwd = Transformer.from_crs("EPSG:4326", dem.frame.crs, always_xy=True)
    x, y = fwd.transform(lon, lat)
    return float(x), float(y)


def test_hgt_conventions(tmp_path):
    n = 5
    data = np.arange(n * n, dtype=">i2").reshape(n, n)
    p = tmp_path / "N10E020.hgt"
    data.tofile(p)
    r = D.HgtRaster.read(str(p), 10, 20)
    assert r.n == 5
    assert r.sample(np.array([11.0]), np.array([20.0]))[0] == 0.0     # NW corner = row 0
    assert r.sample(np.array([10.0]), np.array([21.0]))[0] == 24.0    # SE corner
    assert math.isnan(r.sample(np.array([12.0]), np.array([20.0]))[0])
    assert D.hgt_name(-13, -78) == "S13W078"
    hgt, tif, js = D.resolve_dem_files(str(FIX / "Elevation_data"), 60.71, -135.07, "CYXY")
    assert hgt.endswith("N60W136.hgt") and tif and tif.endswith("CYXY_fixture.tif") and js


# ── pack signature ───────────────────────────────────────────────────────

def test_pack_signature(cyxy):
    a, rep = cyxy
    assert a.pack.name == "CYXY Fixture"
    assert len(a.pack.apt_dat_sha256) == 64
    assert a.pack.dsf_paths == () and a.pack.dsf_sha256 == ()   # fixture pack has no DSF
    assert a.ruleset_key == "icao"


def test_no_dem_root_is_reported():
    inp = Inputs(xplane_root=str(FIX), cifp_dir="", osm_root="", elevation_root="",
                 mod_cache_root="")
    a, rep = load_with_report("CYXY", inp)
    assert rep.notes and math.isnan(a.dem.z(0.0, 0.0))
    assert rep.cifp_missing_ends == ("14R", "32L", "14L", "32R", "02", "20")
    assert a.osm_ways == () and a.dsf_objects == ()


def test_frame_key_is_identity_precision():
    fr = Frame("X", (60.0, -135.0), 11)
    assert fr.key(60.123456789012, -135.0) == (60.12345678901, -135.0)
    assert os.path.basename(A.__file__) == "apt_dat.py"


def test_dem_fixture_is_the_generator_output():
    """The committed synthetic rasters ARE what
    ``fixtures/make_dem_fixture.py`` writes (M3a fixture repair: the M1
    rasters were never committed — ``.gitignore`` ate the corpus-named
    directories — so the generator, not a lost file, is the record)."""
    sys.path.insert(0, str(FIX.parent))
    import make_dem_fixture as G
    assert G.check() == []


# ── the DSF text dump is chosen by the DSF's identity, never by name order
# (OTHH 2026-09-04: the legacy ``+25+051.dsf.text`` of 07-30 out-sorted the
# fresh ``+25+051.dsf.e9df4ffc.text`` and no v2 build saw the pack's new
# tunnel wall objects) ────────────────────────────────────────────────────

def test_text_dump_tag_is_the_engine_cache_tag(tmp_path):
    from auto_patch import dsf_reader as v1
    dsf = tmp_path / "pack" / "Earth nav data" / "+20+050" / "+25+051.dsf"
    dsf.parent.mkdir(parents=True)
    dsf.write_bytes(b"XPLNEDSF")
    v1_name = os.path.basename(v1._default_pack_text_cache_path(str(tmp_path), str(dsf)))
    assert v1_name == f"+25+051.dsf.{S.text_dump_tag(str(dsf))}.text"
    assert S.dsf_path_in_pack(str(tmp_path / "pack"), 25, 51) == str(dsf)
    assert _fwd(S.dsf_path_in_pack("/p", -13, -78)).endswith("/Earth nav data/-20-080/-13-078.dsf")


def test_find_text_dump_prefers_the_keyed_fresh_dump_and_refuses_stale(tmp_path):
    import time
    pack = tmp_path / "xp" / "Custom Scenery" / "OTHH Pack"
    dsf = pack / "Earth nav data" / "+20+050" / "+25+051.dsf"
    dsf.parent.mkdir(parents=True)
    root = tmp_path / "mod_cache"
    d = root / "OTHH Pack"
    d.mkdir(parents=True)
    legacy = d / "+25+051.dsf.text"
    legacy.write_text("OBJECT_DEF old\n", encoding="utf-8", newline="")
    t0 = time.time() - 3600
    os.utime(legacy, (t0, t0))                       # 07-30
    dsf.write_bytes(b"XPLNEDSF")
    os.utime(dsf, (t0 + 600, t0 + 600))              # the pack changed later
    # every dump older than the DSF: refused, not the legacy one by name
    assert S.find_text_dump(str(root), "OTHH Pack", 25, 51, dsf_path=str(dsf)) is None
    keyed = d / f"+25+051.dsf.{S.text_dump_tag(str(dsf))}.text"
    keyed.write_text("OBJECT_DEF Objects/tunnels/tunnel1.obj\n", encoding="utf-8", newline="")
    os.utime(keyed, (t0 + 1200, t0 + 1200))
    assert S.find_text_dump(str(root), "OTHH Pack", 25, 51, dsf_path=str(dsf)) == str(keyed)
    # a fixture dir with no DSF path: the newest by mtime, never by name
    assert S.find_text_dump(str(root), "OTHH Pack", 25, 51) == str(keyed)


def test_uv_mapped_pol_columns_are_texture_coordinates(tmp_path):
    """``BEGIN_POLYGON idx 65535 4``: lon lat u v — a 4-point junction
    marking stays a 4-point quad (RULINGS 2026-09-06a: read as beziers it
    spanned 23° and LEGT sampled a cold tile 1,300 km away)."""
    text = "\n".join([
        "POLYGON_DEF lib/airport/ground/roads/asphalt/junctions.pol",
        "BEGIN_POLYGON 0 65535 4", "BEGIN_WINDING",
        "POLYGON_POINT -3.883824960 40.521518082 0.015594720 0.406286717",
        "POLYGON_POINT -3.883962768 40.521478504 0.578088045 0.406286717",
        "POLYGON_POINT -3.883932250 40.521416037 0.578088045 0.609399557",
        "POLYGON_POINT -3.883794442 40.521455615 0.015594720 0.609399557",
        "END_WINDING", "END_POLYGON",
        "BEGIN_POLYGON 0 0 4", "BEGIN_WINDING",       # a heading-param polygon: columns 2-3 ARE a control point
        "POLYGON_POINT -3.8838 40.5215 -3.8839 40.5216",
        "POLYGON_POINT -3.8840 40.5215 -3.8840 40.5215",
        "POLYGON_POINT -3.8840 40.5213 -3.8840 40.5213",
        "END_WINDING", "END_POLYGON", ""])
    p = tmp_path / "t.dsf.text"
    p.write_text(text, encoding="utf-8", newline="")
    d = S.read_dump(str(p))
    uv, bez = d.polygons[0], d.polygons[1]
    lons = [pt[0] for pt in uv.windings[0]]; lats = [pt[1] for pt in uv.windings[0]]
    assert len(uv.windings[0]) == 4
    assert max(lons) - min(lons) < 0.001 and max(lats) - min(lats) < 0.001
    assert len(bez.windings[0]) > 3                    # the bezier polygon still flattens
    blons = [pt[0] for pt in bez.windings[0]]
    assert max(blons) - min(blons) < 0.01


def test_find_text_dump_never_crosses_the_live_and_pristine_names(tmp_path):
    """RULINGS 2026-09-11m: ``+40-004.dsf`` and ``+40-004.dsf.anchor_bak``
    BOTH start ``+40-004.dsf.`` in the cache, and the write makes the live
    file's dump the NEWEST — so the old tile-wide freshness fallback could
    serve the WRITTEN dump for a plan read of the PRISTINE file (LEMD:
    3,934 placements against a 3,021-row frame).  The candidate set is the
    dumps named for the file asked about."""
    import time
    pack = tmp_path / "xp" / "Custom Scenery" / "LEMD Pack"
    dsf = pack / "Earth nav data" / "+40-010" / "+40-004.dsf"
    dsf.parent.mkdir(parents=True)
    bak = dsf.parent / "+40-004.dsf.anchor_bak"
    root = tmp_path / "mod_cache"
    d = root / "LEMD Pack"
    d.mkdir(parents=True)

    t0 = time.time() - 3600
    bak.write_bytes(b"XPLNEDSF pristine")
    os.utime(bak, (t0, t0))
    pristine_dump = d / f"+40-004.dsf.anchor_bak.{S.text_dump_tag(str(bak))}.text"
    pristine_dump.write_text("OBJECT_DEF objects/a.obj\n", encoding="utf-8", newline="")
    os.utime(pristine_dump, (t0 + 60, t0 + 60))

    dsf.write_bytes(b"XPLNEDSF written with 913 body placements")
    os.utime(dsf, (t0 + 600, t0 + 600))
    written_dump = d / f"+40-004.dsf.{S.text_dump_tag(str(dsf))}.text"
    written_dump.write_text("OBJECT_DEF objects/a__b0.obj\n", encoding="utf-8", newline="")   # the NEWEST
    os.utime(written_dump, (t0 + 700, t0 + 700))

    # the pristine frame gets the pristine dump, never the newer one
    assert S.find_text_dump(str(root), "LEMD Pack", 40, -4,
                            dsf_path=str(bak)) == str(pristine_dump)
    # and a live-file lookup never gets the backup's dump
    assert S.find_text_dump(str(root), "LEMD Pack", 40, -4,
                            dsf_path=str(dsf)) == str(written_dump)
    written_dump.unlink()
    assert S.find_text_dump(str(root), "LEMD Pack", 40, -4,
                            dsf_path=str(dsf)) is None


def _renamed_pack(tmp_path):
    """A pack whose pristine DSF was dumped as ``<tile>.dsf.<tag>.text``
    and then RENAMED to ``.anchor_bak`` by the object stage (#370)."""
    import time
    dsf = tmp_path / "xp" / "Custom Scenery" / "OTHH Pack" / "Earth nav data" / "+20+050" / "+25+051.dsf"
    dsf.parent.mkdir(parents=True)
    d = tmp_path / "mod_cache" / "OTHH Pack"
    d.mkdir(parents=True)
    t0 = time.time() - 3600
    dsf.write_bytes(b"XPLNEDSF pristine")
    os.utime(dsf, (t0, t0))
    dump = d / f"+25+051.dsf.{S.text_dump_tag(str(dsf))}.text"
    dump.write_text("OBJECT_DEF objects/a.obj\n", encoding="utf-8", newline="")
    os.utime(dump, (t0 + 60, t0 + 60))
    bak = dsf.parent / "+25+051.dsf.anchor_bak"
    os.replace(dsf, bak)                              # a rename keeps the mtime
    dsf.write_bytes(b"XPLNEDSF written with body placements")
    return dsf, bak, d, dump


def test_a_renamed_dsf_finds_the_dump_of_its_own_bytes(tmp_path):
    """#370 (OTHH 2026-10-04): ``+25+051.dsf.anchor_bak`` has the bytes
    ``+25+051.dsf.4229c95f.text`` was dumped from — the dump is located by
    the content tag, not refused for the file's new name."""
    dsf, bak, d, dump = _renamed_pack(tmp_path)
    root = str(d.parent)
    assert S.find_text_dump(root, "OTHH Pack", 25, 51, dsf_path=str(bak)) == str(dump)
    # the WRITTEN live file has other bytes: that dump is never its own
    assert S.find_text_dump(root, "OTHH Pack", 25, 51, dsf_path=str(dsf)) is None
    # a dump under the DSF's OWN name wins, so a warm lookup never moves
    own = d / f"+25+051.dsf.anchor_bak.{S.text_dump_tag(str(bak))}.text"
    own.write_text("OBJECT_DEF objects/a.obj\n", encoding="utf-8", newline="")
    assert S.find_text_dump(root, "OTHH Pack", 25, 51, dsf_path=str(bak)) == str(own)
    # another TILE's DSF with the same bytes is not this tile's dump, a
    # 0-byte or stale dump is still refused
    own.unlink()
    other = dsf.parent / "+25+052.dsf"
    other.write_bytes(bak.read_bytes())
    os.utime(other, (os.path.getmtime(bak),) * 2)
    assert S.content_keyed_dump(str(d), str(other)) is None
    dump.write_bytes(b"")
    assert S.content_keyed_dump(str(d), str(bak)) is None
    dump.write_text("OBJECT_DEF objects/a.obj\n", encoding="utf-8", newline="")
    os.utime(dump, (os.path.getmtime(bak) - 60,) * 2)
    assert S.content_keyed_dump(str(d), str(bak)) is None


def test_a_renamed_dsf_matches_its_dump_whatever_the_case_of_the_name(tmp_path):
    """Windows (#370): the pack ships ``+25+051.DSF`` and its dump was
    written under that spelling, or under the ``.dsf`` this engine
    spells — the file system calls them one file, so the locator must."""
    dsf, bak, d, dump = _renamed_pack(tmp_path)
    upper = d / dump.name.replace(".dsf.", ".DSF.")
    os.replace(dump, upper)
    assert S.content_keyed_dump(str(d), str(bak)) is not None
    assert os.path.samefile(S.content_keyed_dump(str(d), str(bak)), upper)
    shouting = bak.with_name("+25+051.DSF.anchor_bak")
    os.replace(bak, shouting)
    assert os.path.samefile(S.content_keyed_dump(str(d), str(shouting)), upper)
    # the tag is still the identity: other bytes, same name, no dump
    assert S.content_keyed_dump(str(d), str(dsf)) is None


def test_the_dsftool_wrapper_adopts_the_renamed_dsfs_dump(tmp_path, monkeypatch):
    """The v1 wrapper asks the SAME locator before it spawns DSFTool: the
    app's driver (``fresh_pack_dump``) must not re-dump a DSF whose dump
    is already cached under its old name."""
    from auto_patch import dsf_reader as v1
    dsf, bak, d, dump = _renamed_pack(tmp_path)
    monkeypatch.setattr(v1, "_dsftool_path", lambda: "/nonexistent/DSFTool")
    def _no_spawn(*a, **kw):
        raise AssertionError("DSFTool must not be spawned")
    monkeypatch.setattr(v1.subprocess, "run", _no_spawn)
    assert v1.ensure_dsf_text_path(str(bak), str(d)) == str(dump)
    assert v1.ensure_dsf_text_path(str(bak), str(d)) == S.find_text_dump(
        str(d.parent), "OTHH Pack", 25, 51, dsf_path=str(bak))


# ── §44 THE PAVEMENT BORROW (owner RULINGS 2026-09-15f) ──────────────────
#
# A custom pack whose apt.dat row-110 union covers less than
# ``structures.load.pavement_borrow_coverage_max`` of the Global Airports
# block's borrows Global's pavement, and its row-130 boundary when the pack
# authored none — FlyTampa LGAV: two runway strips, 1.3 % of Global's 63,
# graded with ZERO taxiways and ZERO aprons before §44.

import dataclasses as _dcx

from auto_patch_v2.airport import borrow as B


def _fwd(p):
    """A native path in '/' spelling, so suffix checks hold on Windows (#92)."""
    return str(p).replace("\\", "/")


_BORROW_ICAO = "ZZQQ"
#: the fixture's frame origin, and the corner every square is placed from
_LA, _LO = 37.90, 23.90


def _sq(la: float, lo: float, d: float) -> str:
    """One row-110 square of side ``d`` degrees with its corner at
    ``(la, lo)`` — four node rows, the last closing the contour."""
    return ("110 1 0.25 0 pav\n"
            f"111 {la:.6f} {lo:.6f}\n"
            f"111 {la:.6f} {lo + d:.6f}\n"
            f"111 {la + d:.6f} {lo + d:.6f}\n"
            f"113 {la + d:.6f} {lo:.6f}\n")


def _bnd(la: float, lo: float, d: float) -> str:
    return ("130 boundary\n"
            f"111 {la:.6f} {lo:.6f}\n"
            f"111 {la:.6f} {lo + d:.6f}\n"
            f"111 {la + d:.6f} {lo + d:.6f}\n"
            f"113 {la + d:.6f} {lo:.6f}\n")


def _apt_file(path: Path, body: str) -> None:
    """One airport block for ``_BORROW_ICAO`` with a single runway (the
    frame's reference point) and ``body``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rw = (f"100 45.00 1 0 0.25 0 0 0 09 {_LA:.6f} {_LO:.6f} 0 0 3 0 0 0 "
          f"27 {_LA + 0.01:.6f} {_LO + 0.01:.6f} 0 0 3 0 0 0\n")
    path.write_text("I\n1100 Generated\n"
                    f"1 100 0 0 {_BORROW_ICAO} Borrow Fixture\n"
                    + rw + body + "99\n", encoding="utf-8", newline="")


def _borrow_root(tmp_path: Path, custom_body: str,
                 global_body: str | None) -> Path:
    root = tmp_path / "XP"
    _apt_file(root / "Custom Scenery" / "AAA Pack" / "Earth nav data" / "apt.dat",
              custom_body)
    if global_body is not None:
        _apt_file(root / "Global Scenery" / "Global Airports" / "Earth nav data"
                  / "apt.dat", global_body)
    return root


def _borrow_law(coverage_max: float | None = None):
    law = Law.for_airport(_BORROW_ICAO)
    if coverage_max is None:
        return law
    t = law.tables
    st = _dcx.replace(t.structures, load=_dcx.replace(
        t.structures.load, pavement_borrow_coverage_max=coverage_max))
    return _dcx.replace(law, tables=_dcx.replace(t, structures=st))


def _borrow_inputs(root: Path) -> Inputs:
    return Inputs(xplane_root=str(root), cifp_dir="", osm_root="",
                  elevation_root="", mod_cache_root="")


#: TWO runway strips, 1.3 % of Global's — the LGAV shape
_CUSTOM_THIN = _sq(_LA, _LO, 0.0005) + _sq(_LA + 0.002, _LO, 0.0005)
#: FOUR Global squares, an order of magnitude bigger
_GLOBAL_FOUR = "".join(_sq(_LA + 0.004 * k, _LO, 0.004) for k in range(4)) \
    + _bnd(_LA - 0.001, _LO - 0.001, 0.02)


def test_borrow_fires_under_the_coverage_key(tmp_path):
    """(a) coverage < 25 %: pavement + boundary borrowed, the pack kept."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN, _GLOBAL_FOUR)
    law = _borrow_law()
    sel = P.select_pack(str(root), _BORROW_ICAO, law)
    assert sel is not None and sel.name == "AAA Pack" and sel.custom
    assert sel.borrow_reason == "coverage"
    assert _fwd(sel.borrowed_apt_dat_path).endswith("Global Airports/Earth nav data/apt.dat")
    assert 0.0 <= sel.borrow.coverage < 0.25

    a, rep = load_with_report(_BORROW_ICAO, _borrow_inputs(root), law)
    ps = rep.pavement_source
    assert ps["pack"] == "AAA Pack"
    assert ps["borrowed_from"] == sel.borrowed_apt_dat_path
    assert (ps["custom_pavements"], ps["borrowed_pavements"]) == (2, 4)
    assert ps["borrowed_boundary"] is True and ps["coverage"] < 0.25
    # borrowing ADDS, never removes: the pack's own two strips stand
    apt_pav = [p for p in a.pavements if p.id.startswith("pav")]
    assert len(apt_pav) == 6
    assert [p.source for p in apt_pav] == [""] * 2 + ["global_airports"] * 4
    assert [p.id for p in apt_pav] == [f"pav{i}" for i in range(6)]
    assert len(a.boundaries) == 1 and a.boundaries[0].source == "global_airports"
    # the taxi network, runways and the pack root stay the CUSTOM pack's
    assert len(a.runways) == 1 and sel.root.endswith("AAA Pack")
    # §44 (4): the signature and the partition key carry the borrowed sha
    assert a.pack.borrowed_apt_dat_path == sel.borrowed_apt_dat_path
    assert len(a.pack.borrowed_block_sha256) == 64
    assert rep.pavement_borrow_line.startswith(
        f"{_BORROW_ICAO}: the pack's apt.dat carries 2 pavement(s) covering ")
    assert "pavement + boundary BORROWED from" in rep.pavement_borrow_line


def test_transparent_pavement_covers_nothing(tmp_path):
    """#1687 (KIND): a row-110 polygon of surface 15 (transparent) paints
    and grades nothing, so it counts toward no coverage — a pack whose
    apt.dat pavement is all transparent borrows Global's."""
    body = "".join(_sq(_LA + 0.004 * k, _LO, 0.004) for k in range(4))
    root = _borrow_root(tmp_path, body.replace("110 1 ", "110 15 "),
                        _GLOBAL_FOUR)
    sel = P.select_pack(str(root), _BORROW_ICAO, _borrow_law())
    assert sel is not None and sel.borrow_reason == "coverage"
    assert sel.borrow.coverage == 0.0
    assert B.counts_as_pavement(1) and not B.counts_as_pavement(15)


def test_pages_of_one_area_in_two_textures_are_loaded_as_one(tmp_path):
    """Asphalt 31 beside asphalt 35 is one page; concrete beside them is its own."""
    row = "".join(_sq(_LA, _LO + 0.004 * k, 0.004).replace("110 1 ", f"110 {code} ")
                  for k, code in enumerate((31, 35, 52)))
    a, _rep = load_with_report(_BORROW_ICAO, _borrow_inputs(_borrow_root(
        tmp_path, row, None)), _borrow_law())
    pav = [p for p in a.pavements if p.id.startswith("pav")]
    assert [(p.surface, len(p.outer)) for p in pav] == [
        (Surface.ASPHALT, 6), (Surface.CONCRETE, 4)]


def test_borrow_sha_is_in_the_partition_key(tmp_path):
    """§44 (4) C5: a Global Airports update invalidates the cache."""
    from auto_patch_v2.airport import partition_cache as PC
    root = _borrow_root(tmp_path, _CUSTOM_THIN, _GLOBAL_FOUR)
    a, _ = load_with_report(_BORROW_ICAO, _borrow_inputs(root), _borrow_law())
    dump = tmp_path / "dump.text"
    dump.write_text("OBJECT_DEF objects/a.obj\n", encoding="utf-8", newline="")
    (Path(a.pack.apt_dat_path).parent.parent / "x.obj").write_text("A\n800\nOBJ\n", encoding="utf-8", newline="")
    law = _borrow_law()
    fp = PC.fingerprint(a, law, dump_path=str(dump), radius_deg=0.05)
    other = _dcx.replace(a.pack, borrowed_block_sha256="0" * 64)
    fp2 = PC.fingerprint(_dcx.replace(a, pack=other), law,
                         dump_path=str(dump), radius_deg=0.05)
    assert fp and fp2 and fp != fp2


def test_borrow_holds_at_or_above_the_coverage_key(tmp_path):
    """(b) coverage >= 25 %: nothing borrowed, the pack's pavement stands."""
    body = "".join(_sq(_LA + 0.004 * k, _LO, 0.004) for k in range(2))
    root = _borrow_root(tmp_path, body, _GLOBAL_FOUR)
    law = _borrow_law()
    sel = P.select_pack(str(root), _BORROW_ICAO, law)
    assert sel is not None and sel.borrowed_apt_dat_path == ""
    assert sel.borrow.coverage >= 0.25
    a, rep = load_with_report(_BORROW_ICAO, _borrow_inputs(root), law)
    assert len([p for p in a.pavements if p.id.startswith("pav")]) == 2
    assert rep.pavement_source["borrowed_from"] is None
    assert rep.pavement_source["borrowed_pavements"] == 0
    assert rep.pavement_borrow_line == ""
    assert a.boundaries == () and a.pack.borrowed_block_sha256 == ""


def test_borrow_without_a_global_block(tmp_path):
    """(c) no Global Airports file: nothing borrowed, no exception."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN, None)
    law = _borrow_law()
    sel = P.select_pack(str(root), _BORROW_ICAO, law)
    assert sel is not None and sel.borrowed_apt_dat_path == ""
    assert sel.borrow_reason == "no Global Airports block"
    a, rep = load_with_report(_BORROW_ICAO, _borrow_inputs(root), law)
    assert len(a.pavements) == 2 and rep.pavement_source["borrowed_from"] is None


def test_borrow_keeps_the_packs_own_boundary(tmp_path):
    """(d) the pack authored a row-130: the boundary is NOT borrowed."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN + _bnd(_LA, _LO, 0.001),
                        _GLOBAL_FOUR)
    law = _borrow_law()
    a, rep = load_with_report(_BORROW_ICAO, _borrow_inputs(root), law)
    assert rep.pavement_source["borrowed_pavements"] == 4
    assert rep.pavement_source["borrowed_boundary"] is False
    assert len(a.boundaries) == 1 and a.boundaries[0].source == ""
    assert "pavement BORROWED from" in rep.pavement_borrow_line


def test_borrow_key_at_zero_never_borrows(tmp_path):
    """(e) the key at 0 is the borrow switched OFF."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN, _GLOBAL_FOUR)
    law = _borrow_law(0.0)
    sel = P.select_pack(str(root), _BORROW_ICAO, law)
    assert sel is not None and sel.borrowed_apt_dat_path == ""
    a, _ = load_with_report(_BORROW_ICAO, _borrow_inputs(root), law)
    assert len(a.pavements) == 2


def test_borrow_key_is_a_coverage_fraction():
    """The key is law, validated 0 <= x <= 1 (§44 (2))."""
    from auto_patch_v2.law import model as LM
    law = _borrow_law()
    assert law.tables.structures.load.pavement_borrow_coverage_max == 0.25
    with pytest.raises(LM.LawError):
        LM._check_cross_refs(_borrow_law(1.5).tables)


def test_pavement_less_custom_pack_is_still_the_pack(tmp_path):
    """§44 (1): the 'last resort' tail is DELETED — a custom pack with NO
    row-110 wins the selection (and borrows everything)."""
    root = _borrow_root(tmp_path, "", _GLOBAL_FOUR)
    law = _borrow_law()
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == str(
        root / "Custom Scenery" / "AAA Pack" / "Earth nav data" / "apt.dat")
    a, rep = load_with_report(_BORROW_ICAO, _borrow_inputs(root), law)
    assert rep.pack_name == "AAA Pack"
    assert rep.pavement_source["coverage"] == 0.0
    assert rep.pavement_source["custom_pavements"] == 0
    assert len([p for p in a.pavements if p.id.startswith("pav")]) == 4


# ── a DISABLED pack is ignored (owner RULINGS 2026-09-17b) ───────────────
def _ini(root, lines):
    (root / "Custom Scenery" / "scenery_packs.ini").write_text(
        "I\n1000 Version\nSCENERY\n\n" + "\n".join(lines) + "\n", encoding="utf-8", newline="")


def _two_pack_root(tmp_path):
    """``AAA Pack`` and ``BBB Pack``, both carrying the ICAO with
    pavement; sorted order makes AAA the winner while both are enabled."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN, _GLOBAL_FOUR)
    _apt_file(root / "Custom Scenery" / "BBB Pack" / "Earth nav data"
              / "apt.dat", _CUSTOM_THIN)
    return root


def _apt(root, pack):
    return str(root / "Custom Scenery" / pack / "Earth nav data" / "apt.dat")


def test_disabled_pack_never_wins_the_selection(tmp_path):
    root = _two_pack_root(tmp_path)
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == _apt(root, "AAA Pack")
    _ini(root, ["SCENERY_PACK_DISABLED Custom Scenery/AAA Pack/",
                "SCENERY_PACK Custom Scenery/BBB Pack/"])
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == _apt(root, "BBB Pack")


def test_ini_priority_beats_the_alphabet(tmp_path):
    """#1887 (SBSP): X-Plane draws the airport of the pack HIGHEST in
    scenery_packs.ini, not the alphabetically first one — and that pack's
    ``earth nav data`` folder is lower case."""
    root = _two_pack_root(tmp_path)
    low = root / "Custom Scenery" / "zzz Pack" / "earth nav data" / "apt.dat"
    _apt_file(low, _CUSTOM_THIN)
    _ini(root, ["SCENERY_PACK Custom Scenery/zzz Pack/",
                "SCENERY_PACK Custom Scenery/BBB Pack/",
                "SCENERY_PACK Custom Scenery/AAA Pack/"])
    got = A.find_apt_dat(str(root), _BORROW_ICAO)
    assert os.path.samefile(got, low)
    assert P.select_pack(str(root), _BORROW_ICAO).name == "zzz Pack"


def test_top_pack_without_pavement_beats_a_paved_lower_pack(tmp_path):
    """Owner RULINGS 2026-11-05 (#1887): the TOP enabled pack serves the
    airport even when its block has no row-110 pavement (v1's "first with
    pavement" tie-break is gone); §44's borrow supplies the pavement."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN, _GLOBAL_FOUR)   # AAA: paved
    _apt_file(root / "Custom Scenery" / "ZZZ Bare" / "Earth nav data"
              / "apt.dat", "")                                  # no row 110
    _ini(root, ["SCENERY_PACK Custom Scenery/ZZZ Bare/",
                "SCENERY_PACK Custom Scenery/AAA Pack/"])
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == _apt(root, "ZZZ Bare")
    sel = P.select_pack(str(root), _BORROW_ICAO, _borrow_law())
    assert sel.name == "ZZZ Bare" and sel.borrowed_apt_dat_path


def test_sole_source_disabled_pack_falls_back_to_global(tmp_path):
    """The airport is still BUILT — from what the sim actually draws."""
    root = _borrow_root(tmp_path, _CUSTOM_THIN, _GLOBAL_FOUR)
    _ini(root, ["SCENERY_PACK_DISABLED Custom Scenery/AAA Pack/"])
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == str(
        root / "Global Scenery" / "Global Airports" / "Earth nav data"
        / "apt.dat")
    sel = P.select_pack(str(root), _BORROW_ICAO, _borrow_law())
    assert sel is not None and not sel.custom


def test_disabled_token_is_not_an_enabled_token_in_the_selector(tmp_path):
    """``startswith('SCENERY_PACK')`` would have read the DISABLED row as
    an enabled one (the agp_reader E1 defect, pinned here too)."""
    root = _two_pack_root(tmp_path)
    _ini(root, ["SCENERY_PACK_DISABLED Custom Scenery/AAA Pack/"])
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == _apt(root, "BBB Pack")


def test_unlisted_pack_still_wins(tmp_path):
    """X-Plane adds a new pack ENABLED; an ini that never mentions it must
    not make it vanish from the build."""
    root = _two_pack_root(tmp_path)
    _ini(root, ["SCENERY_PACK Custom Scenery/BBB Pack/"])
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == _apt(root, "AAA Pack")


def test_absent_ini_leaves_every_pack_enabled(tmp_path):
    root = _two_pack_root(tmp_path)
    assert not (root / "Custom Scenery" / "scenery_packs.ini").exists()
    assert A.find_apt_dat(str(root), _BORROW_ICAO) == _apt(root, "AAA Pack")


# ── spec §60: a ``.pol`` admitted by its own SURFACE is a GAP SHEET ──────
# (owner RULINGS 2026-10-04e (1) met through the gap stage, 2026-10-09a)

_SHEET_DEFS = ("g/concrete_a.pol", "Ground/Poly/ASPH1.pol", "z/conc_3.pol",
               "x/hangar_a.fac")


def _dump_poly(def_idx: int, la: float, lo: float, d: float = 0.0004) -> list[str]:
    pts = [(lo, la), (lo + d, la), (lo + d, la + d), (lo, la + d)]
    return ([f"BEGIN_POLYGON {def_idx} 65535 4", "BEGIN_WINDING"]
            + [f"POLYGON_POINT {x:.9f} {y:.9f} 0 0" for x, y in pts]
            + ["END_WINDING", "END_POLYGON"])


def _sheet_fixture(tmp_path: Path, order: tuple[int, ...]):
    """A pack whose DSF dump places one polygon per def index in ``order``
    (indices into ``_SHEET_DEFS``); ``ASPH1.pol`` declares ``SURFACE
    asphalt`` on a pavement layer — a name the name gate refuses."""
    root = _borrow_root(tmp_path, _sq(_LA, _LO, 0.004), None)
    pack = root / "Custom Scenery" / "AAA Pack"
    pol = pack / "Ground" / "Poly" / "ASPH1.pol"
    pol.parent.mkdir(parents=True, exist_ok=True)
    pol.write_text("A\n850\nDRAPED_POLYGON\nLAYER_GROUP runways +1\n"
                   "TEXTURE a.png\nSURFACE asphalt\n", encoding="utf-8", newline="")
    rows = [f"POLYGON_DEF {d}" for d in _SHEET_DEFS]
    for n, k in enumerate(order):
        rows += _dump_poly(k, _LA + 0.0006 * n, _LO + 0.005)
    dump = tmp_path / "t.dsf.text"
    dump.write_text("\n".join(rows + [""]), encoding="utf-8", newline="")
    inputs = _dcx.replace(_borrow_inputs(root), dsf_dump_path=str(dump))
    return load_with_report(_BORROW_ICAO, inputs, _borrow_law())


def test_surface_admitted_pol_is_a_gap_sheet_never_a_source(tmp_path):
    """Twin (a): the material page and the ``conc`` page are sources
    ``dsf:pol0`` / ``dsf:pol1``; the SURFACE-only page is ``dsf:gapsheet0``
    with its def path and its file's surface, and is in no ``pavements``."""
    ap, rep = _sheet_fixture(tmp_path, (0, 1, 2))
    dsf = {p.id: p.description for p in ap.pavements if p.id.startswith("dsf:")}
    assert dsf == {"dsf:pol0": "g/concrete_a.pol", "dsf:pol1": "z/conc_3.pol"}
    assert [(g.id, g.description, g.surface) for g in ap.gap_sheets] == [
        ("dsf:gapsheet0", "Ground/Poly/ASPH1.pol", Surface.ASPHALT)]
    assert rep.dsf_pavements == 2 and rep.dsf_gap_sheets == 1
    assert 1000.0 < rep.dsf_gap_sheet_m2 < 2000.0       # a 0.0004° square


def test_a_sheet_page_takes_no_polygon_index(tmp_path):
    """Twin (b): every ``dsf:pol<i>`` / ``dsf:fac<i>`` id is the same with
    the SURFACE page present and absent — the sheet is consumed before
    the index advances."""
    def ids(ap):
        return ([p.id for p in ap.pavements if p.id.startswith("dsf:")],
                [b.id for b in ap.buildings if b.id.startswith("dsf:")])
    with_sheet, _ = _sheet_fixture(tmp_path / "a", (0, 1, 3, 1, 2))
    without, _ = _sheet_fixture(tmp_path / "b", (0, 3, 2))
    assert ids(with_sheet) == ids(without) == (
        ["dsf:pol0", "dsf:pol2"], ["dsf:fac1"])
    assert [g.id for g in with_sheet.gap_sheets] == ["dsf:gapsheet0", "dsf:gapsheet1"]
    assert without.gap_sheets == ()


def test_object_sheets_number_before_page_sheets(tmp_path, monkeypatch):
    """Twin (c): an OBJ8 ``gap_only`` body keeps ``dsf:gapsheet0``; the
    ``.pol`` page numbers on from it."""
    from shapely.geometry import box
    from auto_patch_v2.airport import object_pavement as OP

    body = OP.DrapedBody("dsf:obj0", "objects/sheet.obj", "",
                         box(500.0, 0.0, 540.0, 40.0), gap_only=True)
    monkeypatch.setattr(OP, "read_object_pavements",
                        lambda *a, **k: ([body], OP.ObjectPavementReport()))
    ap, rep = _sheet_fixture(tmp_path, (1,))
    assert [(g.id, g.description) for g in ap.gap_sheets] == [
        ("dsf:gapsheet0", "objects/sheet.obj"),
        ("dsf:gapsheet1", "Ground/Poly/ASPH1.pol")]
    assert rep.dsf_gap_sheets == 1                       # the pages only


# ── #1160: the pack's own draped pavement counts before the borrow ───────
# (owner RULINGS 2026-10-20al (1), 20bb; spec docs/findings/1160-lpackpave.md)
def _scenery_fixture(tmp_path: Path, def_idx: int, n_pages: int,
                     side: float = 0.004):
    """A pack with NO row-110 (the KATL shape) whose DSF dump draws
    ``n_pages`` of the Global block's four squares as ``_SHEET_DEFS
    [def_idx]`` pages; ``ASPH1.pol`` is the SURFACE-only gap sheet."""
    root = _borrow_root(tmp_path, "", _GLOBAL_FOUR)
    pol = root / "Custom Scenery" / "AAA Pack" / "Ground" / "Poly" / "ASPH1.pol"
    pol.parent.mkdir(parents=True, exist_ok=True)
    pol.write_text("A\n850\nDRAPED_POLYGON\nLAYER_GROUP runways +1\n"
                   "TEXTURE a.png\nSURFACE asphalt\n", encoding="utf-8", newline="")
    rows = [f"POLYGON_DEF {d}" for d in _SHEET_DEFS]
    for k in range(n_pages):
        rows += _dump_poly(def_idx, _LA + 0.004 * k, _LO, side)
    dump = tmp_path / "t.dsf.text"
    dump.write_text("\n".join(rows + [""]), encoding="utf-8", newline="")
    inputs = _dcx.replace(_borrow_inputs(root), dsf_dump_path=str(dump))
    return load_with_report(_BORROW_ICAO, inputs, _borrow_law())


def test_packs_own_pages_withdraw_the_borrow(tmp_path):
    """Two of Global's four squares drawn as ``.pol`` pages (50 % >= 25 %):
    no Global PAVEMENT is borrowed and the pack's pages are its pavement.
    The pack authors no row-130 boundary, so the Global boundary §44 (3)
    took STAYS (#1671: 20al rules on pavement; KBNA's field shrank to its
    pavement without it, the roads by its taxiway bridges left the patch
    and a pad by a tunnel portal rose 9.4 m), and so does the path it came
    from in the signature, the header and the freshness gate."""
    a, rep = _scenery_fixture(tmp_path, 0, 2)
    assert [p.id for p in a.pavements] == ["dsf:pol0", "dsf:pol1"]
    assert [b.source for b in a.boundaries] == ["global_airports"]
    assert a.pack.borrowed_apt_dat_path and a.pack.borrowed_block_sha256
    ps = rep.pavement_source
    assert ps["borrowed_from"] and ps["borrowed_pavements"] == 0
    assert ps["borrowed_boundary"] is True and ps["coverage"] == 0.0
    assert ps["scenery_pavements"] == 2 and 0.45 < ps["scenery_coverage"] < 0.55
    assert "only the row-130 BOUNDARY is BORROWED" in rep.pavement_borrow_line


def test_a_withdrawn_borrow_keeps_only_a_boundary_it_took():
    """The scenery stage withdraws PAVEMENT only (#1671): a Global boundary
    §44 (3) took (the pack has none) stays with the path it came from; a
    pack's own boundary is the pack's, and nothing of Global stays named
    (#1160 as before)."""
    from auto_patch_v2.airport import apt_dat as _apt

    def sq(h):
        return [(((0.0, 0.0), (10.0, 0.0), (10.0, h), (0.0, h)), ())]
    d = B.BorrowDecision(apt_dat_path="/g/apt.dat", block_sha256="s",
                         reason="coverage", coverage_max=0.25)
    for took in (True, False):
        apt = _apt.AptAirport("ZZQQ", "", 0.0, {}, (), (), ("global pav",), (),
                              ("a boundary",), {}, (), (), ())
        got = B.yield_to_scenery(B.BorrowResult(apt, 0, 1, took, d),
                                 sq(10.0), sq(20.0), 1)
        assert got.withdrawn and got.borrowed_pavements == 0
        assert got.airport.pavements == () and got.airport.boundaries == ("a boundary",)
        assert got.borrowed is took and got.borrowed_boundary is took
        assert (got.decision.apt_dat_path == "/g/apt.dat") is took
        assert ("only the row-130 BOUNDARY" in got.line("ZZQQ")) is took


def test_visible_pol_sheets_count_toward_coverage(tmp_path):
    """#883 (20al (1)): the same squares as SURFACE-only ``.pol`` gap
    sheets -- visible pages the pack draws with a hard surface -- are the
    pack's own pavement: 50 % >= 25 %, no Global pavement is borrowed,
    and the sheets stay sheets (never pavement sources, §60)."""
    a, rep = _scenery_fixture(tmp_path, 1, 2)
    assert len(a.gap_sheets) == 2
    ps = rep.pavement_source
    assert ps["borrowed_pavements"] == 0
    assert ps["scenery_pavements"] == 2 and 0.45 < ps["scenery_coverage"] < 0.55
    assert not [p for p in a.pavements if p.source == "global_airports"]
    assert not [p for p in a.pavements if p.id.startswith("dsf:pol")]


def test_scenery_under_the_key_keeps_the_borrow(tmp_path):
    """One page a quarter of one Global square (1/16 of Global, 6 %):
    the borrow stands, and the report names the coverage measured."""
    a, rep = _scenery_fixture(tmp_path, 0, 1, side=0.002)
    ps = rep.pavement_source
    assert ps["borrowed_pavements"] == 4 and ps["borrowed_from"]
    assert ps["scenery_pavements"] == 1 and 0.05 < ps["scenery_coverage"] < 0.08
    assert len([p for p in a.pavements if p.source == "global_airports"]) == 4
    assert "dsf:pol0" in {p.id for p in a.pavements}
