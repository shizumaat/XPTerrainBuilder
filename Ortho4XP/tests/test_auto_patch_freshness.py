"""Auto-patch freshness — build-input stamps + rebuild-skip logic.

``driver._auto_patch_is_current`` reuses an existing ``*_auto.patch.osm``
only when every input that can change the emitted patch is unchanged.
This module proves BOTH directions for each of them: unchanged input
reuses, changed input rebuilds.

Inputs covered (owner requirement 2026-07-24):

1. the selected apt.dat (path + mtime)
2. the airport scenery pack's DSF file(s) the build read
3. any config setting / gate that affects the emitted patch
4. the DEM inputs (source spec, elevation/smoothing settings, baked
   airport-elevation insets)
5. the CIFP data
6. the pack supplying the apt.dat being DISABLED in scenery_packs.ini
7. the Ortho4XP engine version
8. the tile cfg knobs the v2 solve reads that no other stamp carried —
   ``road_grade_limit`` and ``lane_width`` (#36) — plus a twin that walks
   the driver / engine_v2 source and fails on any tile cfg var the solve
   path reads that is absent from the stamp registry

Plus the invariants around them: an old-format patch (legacy stamps
only) rebuilds exactly once and is then stable, ``to_osm`` writes
atomically so an interrupted write cannot leave a valid-looking
truncated patch, ``O4_AUTO_PATCH_REBUILD=1`` still forces, and manual
patches still suppress auto-patching entirely.

Everything is hermetic: tmp_path only, no network, no X-Plane install.
"""
import os
import re
import sys
import types
from pathlib import Path
from urllib.parse import quote as _quote

import auto_patch.build_support as build_support
import auto_patch.driver as driver
import auto_patch.provenance as provenance
import auto_patch.provenance_env as provenance_env
import numpy as np
import pytest
from auto_patch import engine_v2
from auto_patch.build_support import read_patch_source
from auto_patch.driver import _auto_patch_is_current

# ──────────────────────────────────────────────────────────────────────
# Fixtures — a fake X-Plane install and a stamped patch
# ──────────────────────────────────────────────────────────────────────
TILE_LAT, TILE_LON = 40, -100


def _make_apt_dat(tmp_path: Path, name: str = "apt.dat") -> Path:
    p = tmp_path / name
    p.write_text("I\n1000 Version\n1 100 0 0 KFAKE Fake Airport\n", encoding="utf-8", newline="")
    return p


def _touch_newer(path: Path, delta: float = 10.0) -> None:
    """Move a file's mtime forward — an in-place content update."""
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + delta))


@pytest.fixture
def fresh_env(monkeypatch):
    monkeypatch.delenv("O4_AUTO_PATCH_REBUILD", raising=False)
    # The tile driver's airports-OSM prefetch is a live Overpass POST for
    # a tile no fixture caches (+40-100): it hung Windows CI to the 600 s
    # timeout in test_generate_then_regenerate_reuses (issue #122).  Every
    # generate test here stubs the engine, so nothing reads that cache.
    monkeypatch.setattr(build_support, "ensure_airports_osm_tile_cached",
                        lambda tile_latitude, tile_longitude: False)


class FakeInstall:
    """A minimal X-Plane tree + tile object the freshness gate can read."""

    def __init__(self, root: Path):
        self.root = root
        self.custom_scenery = root / "Custom Scenery"
        self.pack = self.custom_scenery / "TestPack"
        self.earth_nav_data = self.pack / "Earth nav data"
        self.earth_nav_data.mkdir(parents=True)
        self.apt_dat = _make_apt_dat(self.earth_nav_data)
        self.ini = self.custom_scenery / "scenery_packs.ini"
        self.set_pack_enabled(True)

        # The pack's DSF for the airport's tile, at the real
        # <Earth nav data>/<10deg block>/<tile>.dsf layout.
        block = self.earth_nav_data / "+40-100"
        block.mkdir()
        self.dsf = block / "+40-100.dsf"
        self.dsf.write_bytes(b"XPLNEDSF-not-really")

        cifp_dir = root / "Custom Data" / "CIFP"
        cifp_dir.mkdir(parents=True)
        self.cifp = cifp_dir / "KFAKE.dat"
        self.cifp.write_text("SUSAP KFAKEK2G RW09 ...\n", encoding="utf-8", newline="")

        # DEM inputs: a base raster plus one cached airport-elevation
        # inset that "baked" into the tile DEM.
        self.dem_source = root / "Elevation_data" / "N40W100.hgt"
        self.dem_source.parent.mkdir(parents=True)
        self.dem_source.write_bytes(b"\0" * 64)
        self.inset = root / "Airport_mod_cache" / "KFAKE_3DEP.tif"
        self.inset.parent.mkdir(parents=True)
        self.inset.write_bytes(b"\0" * 64)
        self.tile = self.make_tile()

    # -- scenery_packs.ini -------------------------------------------
    def set_pack_enabled(self, enabled: bool) -> None:
        keyword = "SCENERY_PACK" if enabled else "SCENERY_PACK_DISABLED"
        self.ini.write_text(
            "I\n1000 Version\nSCENERY_PACK_INI\n\n"
            f"{keyword} Custom Scenery/TestPack/\n", encoding="utf-8", newline="")

    # -- tile / DEM ---------------------------------------------------
    def make_tile(self, **overrides):
        dem = types.SimpleNamespace(
            source_path=str(self.dem_source) + ";" + str(self.inset),
            airport_inset_provenance=[
                {"icao": "KFAKE", "path": str(self.inset),
                 "provider": "3DEP", "source_ids": ["x"]},
            ],
        )
        settings = dict(
            lat=TILE_LAT, lon=TILE_LON, dem=dem,
            custom_dem="", fill_nodata=True, elevation_level="auto",
            elevation_coastline_band_km=5.0, apt_smoothing_pix=8,
            apt_smoothing_auto=True, airport_elevation_insets=True,
            airport_elevation_providers="auto", airport_elevation_level=10,
            airport_elevation_inset_margin_m=1500.0,
            airport_elevation_inset_feather_m=60.0, airport_inset_water=True,
            working_grid_arc_seconds=1.0,
            # the solve knobs the driver hands the v2 build (#36)
            road_grade_limit=0.06, lane_width=4.0,
        )
        settings.update(overrides)
        self.tile = types.SimpleNamespace(**settings)
        return self.tile

    # -- patch emission ------------------------------------------------
    def emit_patch(self, path: Path, *, stamped: bool = True,
                   dsf_sources=..., dsf_tiles=...) -> Path:
        """Write a patch HEADER exactly as a driver-driven build stamps it.

        Through ``engine_v2._stamp_header`` — the ONE writer of the header
        this gate reads back, and the one the v2 build uses.  (It used to be
        ``PavementLayout.to_osm``, which went with the v1 engine — stage B
        round 2, lane ``v1cut``, 2026-10-04.)  The ``dsf_sources`` /
        ``dsf_tiles`` overrides render the two stamps the way v1 rendered a
        layout's ``dsf_sources_read`` / ``dsf_tiles_scanned``, which is the
        vocabulary the gate still reads: ``"?"`` for "never recorded".
        """
        if stamped:
            fresh = driver._freshness_stamps_now(
                self.tile, str(self.root), "KFAKE", str(self.apt_dat),
                str(self.cifp))
            header = engine_v2._stamp_header({
                "apt_dat_path": str(self.apt_dat), "freshness": fresh,
                "tile_lat": TILE_LAT, "tile_lon": TILE_LON})
            sources = [str(self.dsf)] if dsf_sources is ... else dsf_sources
            tiles = [(TILE_LAT, TILE_LON)] if dsf_tiles is ... else dsf_tiles
            header["o4_dsf"] = (provenance.pack_dsf_identity_list(sources)
                                if sources is not None else "?")
            header["o4_dsf_tiles"] = (
                ";".join(f"{la},{lo}" for la, lo in sorted(set(tiles)))
                if tiles is not None else "?")
            # v2's emitter adds the OSM feeds' witness (``patch_header``)
            from auto_patch_v2.airport import osm as _osm
            header["o4_osm"] = _osm.feed_witness(
                driver.FNAMES.OSM_dir, TILE_LAT + 0.5, TILE_LON + 0.5)
        else:
            header = _legacy_header(self.apt_dat)
        return write_stamped_patch(path, header)

    def is_current(self, path: Path) -> bool:
        return _auto_patch_is_current(str(path), str(self.root), "KFAKE",
                                      tile=self.tile, cifp_file=str(self.cifp))


@pytest.fixture
def install(tmp_path, monkeypatch, fresh_env):
    """A fake install whose apt.dat is what the selector returns."""
    fake = FakeInstall(tmp_path / "X-Plane 12")
    monkeypatch.setattr(driver.FNAMES, "OSM_dir", str(tmp_path / "OSM_data"))
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda xp_root, icao: str(fake.apt_dat))
    return fake


@pytest.fixture
def patch_file(install, tmp_path):
    """A freshly built, fully stamped patch — the reuse baseline."""
    path = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert install.is_current(path), "a just-built patch must be current"
    return path


# ──────────────────────────────────────────────────────────────────────
# Provenance stamp round-trip
# ──────────────────────────────────────────────────────────────────────
def write_stamped_patch(path, header: dict) -> Path:
    """An EMPTY patch whose ``<osm>`` root carries ``header``.

    The header is the whole subject here: ``build_support.read_patch_source``
    reads the root element and nothing else.  Writing the element directly
    keeps the twin on the READER and the STAMP, which is what the gate is;
    the geometry an emitter adds underneath is not part of it.
    """
    path = Path(path)
    attrs = "".join(f" {k}='{v}'" for k, v in header.items())
    path.write_text(
        "<?xml version='1.0' encoding='UTF-8'?>\n"
        f"<osm version='0.6' upload='false' "
        f"generator='O4_Airport_Pavement_Builder'{attrs}>\n</osm>\n",
        encoding="utf-8", newline="\n")
    return path


def _legacy_header(apt_dat) -> dict:
    """The two LEGACY stamps only (no freshness block)."""
    header = {}
    if apt_dat:
        header["o4_apt_dat"] = _quote(str(apt_dat))
        try:
            header["o4_apt_dat_mtime"] = f"{os.path.getmtime(apt_dat):.6f}"
        except OSError:
            pass
    return header


def _emit_legacy_patch(tmp_path: Path, apt_dat: Path | None) -> Path:
    """A patch with the two LEGACY stamps only (no freshness block)."""
    return write_stamped_patch(tmp_path / "KFAKE_auto.patch.osm",
                               _legacy_header(apt_dat))


def test_to_osm_stamps_apt_dat_provenance(tmp_path):
    apt = _make_apt_dat(tmp_path)
    patch = _emit_legacy_patch(tmp_path, apt)

    meta = read_patch_source(str(patch))
    assert meta is not None
    assert meta["apt_dat"] == str(apt)
    assert meta["apt_dat_mtime"] == pytest.approx(
        os.path.getmtime(apt), abs=1e-6)


def test_to_osm_stamp_survives_spaces_and_quotes_in_path(tmp_path):
    pack = tmp_path / "Pilot's Custom Scenery"
    pack.mkdir()
    apt = _make_apt_dat(pack)
    patch = _emit_legacy_patch(tmp_path, apt)

    # The attribute value must stay quote-free (percent-encoded) so
    # the single-quote-delimited OSM line parsers are unaffected.
    header = patch.read_text(encoding="utf-8").splitlines()[1]
    assert "<osm " in header
    assert header.count("'") % 2 == 0
    meta = read_patch_source(str(patch))
    assert meta["apt_dat"] == str(apt)


def test_read_patch_source_none_without_stamp(tmp_path):
    patch = _emit_legacy_patch(tmp_path, None)
    assert read_patch_source(str(patch)) is None
    assert read_patch_source(str(tmp_path / "missing.osm")) is None


def test_freshness_stamps_round_trip(install, tmp_path):
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    header = patch.read_text(encoding="utf-8").splitlines()[1]
    # Every stamp is present, and none of them can break the
    # single-quote-delimited attribute syntax the OSM readers assume.
    assert header.count("'") % 2 == 0
    stamped = read_patch_source(str(patch))["freshness"]
    assert set(stamped) == set(provenance.FRESHNESS_KEYS)
    assert stamped["o4_fresh_v"] == provenance.FRESHNESS_SCHEMA_VERSION
    for key, value in stamped.items():
        assert value and " " not in value and "'" not in value, key


# ──────────────────────────────────────────────────────────────────────
# Input 1 — the selected apt.dat (pre-existing behaviour, preserved)
# ──────────────────────────────────────────────────────────────────────
def test_current_when_same_apt_and_mtime(install, patch_file):
    assert install.is_current(patch_file)


def test_stale_when_apt_dat_touched(install, patch_file):
    _touch_newer(install.apt_dat)
    assert not install.is_current(patch_file)


def test_stale_when_different_apt_selected(install, patch_file, monkeypatch,
                                           tmp_path):
    newer_pack = tmp_path / "NewPack"
    newer_pack.mkdir()
    other = _make_apt_dat(newer_pack)
    monkeypatch.setattr(build_support, "_pick_best_apt_dat_against_osm",
                        lambda xp_root, icao: str(other))
    assert not install.is_current(patch_file)


def test_stale_when_patch_missing_or_unstamped(install, tmp_path):
    missing = tmp_path / "nothing_auto.patch.osm"
    assert not install.is_current(missing)
    # No apt.dat stamp at all (pre-provenance patch) → rebuild.
    plain = write_stamped_patch(tmp_path / "plain_auto.patch.osm", {})
    assert not install.is_current(plain)


def test_stale_when_no_apt_selectable(install, patch_file, monkeypatch):
    monkeypatch.setattr(build_support, "_pick_best_apt_dat_against_osm",
                        lambda xp_root, icao: None)
    assert not install.is_current(patch_file)


# ──────────────────────────────────────────────────────────────────────
# Input 2 — the scenery pack's DSF file(s) the build read
# ──────────────────────────────────────────────────────────────────────
def test_dsf_unchanged_reuses(install, patch_file):
    assert install.is_current(patch_file)


def test_dsf_modified_rebuilds(install, patch_file):
    _touch_newer(install.dsf)
    assert not install.is_current(patch_file)


def test_dsf_resized_rebuilds(install, patch_file):
    st = os.stat(install.dsf)
    install.dsf.write_bytes(b"XPLNEDSF-not-really-but-longer")
    os.utime(install.dsf, (st.st_atime, st.st_mtime))   # size-only change
    assert not install.is_current(patch_file)


def test_dsf_removed_rebuilds(install, patch_file):
    install.dsf.unlink()
    assert not install.is_current(patch_file)


def test_dsf_added_for_scanned_tile_rebuilds(install, tmp_path):
    """A DSF that APPEARS after the build must also rebuild.

    The gate re-resolves the recorded TILE set against the pack rather
    than merely re-stat'ing the recorded file list, so a pack that gains
    a tile DSF is seen even though nothing the build read has changed.
    """
    install.dsf.unlink()
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm",
                               dsf_sources=[])
    assert install.is_current(patch)
    install.dsf.write_bytes(b"XPLNEDSF-new-arrival")
    assert not install.is_current(patch)


def test_dsf_never_recorded_rebuilds(install, tmp_path):
    """A build that never recorded its DSF reads is unverifiable."""
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm",
                               dsf_sources=None, dsf_tiles=None)
    stamped = read_patch_source(str(patch))["freshness"]
    assert stamped["o4_dsf"] == "?" and stamped["o4_dsf_tiles"] == "?"
    assert not install.is_current(patch)


# ``test_pipeline_records_dsf_reads_even_when_gated_off`` RETIRED with its
# subject (stage B round 2, lane ``v1cut``, 2026-10-04): it read the source of
# v1's ``pipeline.build_airport_pavement`` for the ``dsf_sources_read = []``
# init.  v2's stamp is ``engine_v2._stamp_header``, which always writes
# ``o4_dsf`` / ``o4_dsf_tiles`` (the fixtures above emit through it).


# ──────────────────────────────────────────────────────────────────────
# Input 3 — configuration (gates + standards/tuning constants)
# ──────────────────────────────────────────────────────────────────────
def test_config_gate_flip_rebuilds(install, patch_file, monkeypatch):
    monkeypatch.setenv("O4_CROWN_TAXI", "1")
    assert not install.is_current(patch_file)


def test_config_constant_change_rebuilds(install, patch_file, monkeypatch):
    from auto_patch import config

    monkeypatch.setattr(config, "RUNWAY_MAX_GRADE", 0.0125)
    assert not install.is_current(patch_file)


def test_config_role_table_change_rebuilds(install, patch_file, monkeypatch):
    from auto_patch import config

    limits = dict(config.ROLE_GRADE_LIMITS)
    limits["apron"] = 0.99
    monkeypatch.setattr(config, "ROLE_GRADE_LIMITS", limits)
    assert not install.is_current(patch_file)


@pytest.mark.parametrize(
    "name,value",
    [("LOG_VERBOSITY", 3), ("BUILD_PROGRESS", False),
     ("REPORT_GRADE_AUDIT", True), ("PARALLEL_AIRPORTS", False)])
def test_output_only_config_does_not_rebuild(install, patch_file, monkeypatch,
                                             name, value):
    """Verbosity / progress / audit / scheduling must NOT invalidate.

    Each of these is declared output-only at its definition site (the
    emitted patch is byte-identical either way); invalidating on them
    would rebuild every airport in the world when a user turns up the
    log level.
    """
    from auto_patch import config

    monkeypatch.setattr(config, name, value)
    assert install.is_current(patch_file)


@pytest.mark.parametrize(
    "gate", ["O4_LOG_VERBOSITY", "O4_BUILD_PROGRESS",
             "O4_REPORT_GRADE_AUDIT", "O4_PARALLEL_AIRPORTS"])
def test_output_only_gates_do_not_rebuild(install, patch_file, monkeypatch,
                                          gate):
    monkeypatch.setenv(gate, "1")
    assert install.is_current(patch_file)


@pytest.mark.parametrize("name, built_under, gated_under", [
    ("O4_PARENT_PROCESS_ID", "111", "222"),        # the app relaunched
    ("O4_PARENT_PROCESS_ID", "111", None),         # in-process build
    ("O4_PARALLEL_BUILD_SIBLINGS", "3", "1"),      # fewer tiles at once
    ("O4_PARALLEL_BUILD_SIBLINGS", "3", None),
    ("O4_INSET_SCRATCH_DIR", "/tmp/run_one", "/tmp/run_two"),
    ("O4_AUTO_PATCH_STRICT", "1", None),
    ("O4_PACK_WRITES", "measure_only", None),
])
def test_run_identity_is_not_a_build_input(install, tmp_path, monkeypatch,
                                           name, built_under, gated_under):
    """#607: the app's pid and the number of tiles building at once were
    hashed into ``o4_cfg``, so every airport rebuilt after an app relaunch
    or a change in the tile count.  Through the GATE, not only the digest:
    a patch stamped under one value is current under another."""
    monkeypatch.setenv(name, built_under)
    path = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert install.is_current(path)
    if gated_under is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, gated_under)
    assert install.is_current(path), f"{name} moved the patch stamp"


def test_config_digest_covers_every_gate_and_constant():
    """The digest tracks config.py automatically — no hand-kept list."""
    gates = provenance.introspect_config_gates()
    assert len(gates) > 100, "gate introspection collapsed"
    # The exclusions are an argued, deliberately short list; anything added
    # here is a claim that the setting cannot change the emitted patch.
    assert provenance.CONFIG_DIGEST_EXCLUDED_CONSTANTS == frozenset({
        "LOG_VERBOSITY", "BUILD_PROGRESS", "REPORT_GRADE_AUDIT",
        "PARALLEL_AIRPORTS"})
    # ... and the env gate behind each is in the ONE table of variables the
    # digest never reads (``tests/test_patch_env_classification.py``).
    assert {"O4_" + name for name in
            provenance.CONFIG_DIGEST_EXCLUDED_CONSTANTS} <= set(
                provenance_env.RUN_ENVIRONMENT)


def test_where_the_masks_are_kept_is_not_a_build_input(install, patch_file,
                                                       monkeypatch, tmp_path):
    """#346: the harness points ``O4_MASKS_DIR`` at a fresh directory per
    run, and with it digested no harness tile build could reuse a patch.
    The exclusion is sound only while the airport build reads nothing
    under that root — held here from the source, beside the reuse."""
    monkeypatch.setenv("O4_MASKS_DIR", str(tmp_path / "run_one" / "Masks"))
    assert install.is_current(patch_file)
    monkeypatch.setenv("O4_MASKS_DIR", str(tmp_path / "run_two" / "Masks"))
    assert install.is_current(patch_file)
    src = Path(provenance.__file__).resolve().parents[1]
    readers = [str(path.relative_to(src))
               for package in ("auto_patch", "auto_patch_v2")
               for path in sorted((src / package).rglob("*.py"))
               if path.name not in ("provenance.py", "provenance_env.py")
               and ("masks_root" in path.read_text(encoding="utf-8")
                    or "O4_MASKS_DIR" in path.read_text(encoding="utf-8"))]
    assert not readers, (
        "the airport build now reads the masks root, so its location is a "
        f"build input again — take O4_MASKS_DIR out of the exclusions: {readers}")


def test_config_digest_sees_gates_without_readable_source(monkeypatch):
    """A FROZEN engine ships no config.py — a gate flip must still count.

    The packaged app has only the compiled module, so the source-scanning
    gate introspection returns nothing there.  The digest folds in the live
    ``O4_`` environment as well, which is what keeps a gate flip visible.
    """
    monkeypatch.setattr(provenance, "_config_source_path", lambda: None)
    monkeypatch.delenv("O4_CROWN_TAXI", raising=False)
    assert provenance.introspect_config_gates() == {}
    frozen_default = provenance.config_digest()
    monkeypatch.setenv("O4_CROWN_TAXI", "1")
    assert provenance.config_digest() != frozen_default


def test_config_digest_distinguishes_readable_from_unreadable_source(
        monkeypatch):
    with_source = provenance.config_digest()
    monkeypatch.setattr(provenance, "_config_source_path", lambda: None)
    assert provenance.config_digest() != with_source


def test_config_digest_ignores_the_force_rebuild_flag(install, patch_file,
                                                      monkeypatch):
    """The gate's own force flag is not a build input.

    ``O4_AUTO_PATCH_REBUILD=0`` (explicitly off) must read exactly like
    unset, or turning the flag off once would rebuild the world.
    """
    monkeypatch.setenv("O4_AUTO_PATCH_REBUILD", "0")
    assert install.is_current(patch_file)


# ──────────────────────────────────────────────────────────────────────
# Input 4 — DEM inputs
# ──────────────────────────────────────────────────────────────────────
def test_dem_inset_touched_keeps_the_patch(install, patch_file):
    """#2050 (owner RULINGS 2026-11-13o): the DEM inputs are keyed by
    CONTENT — an inset rewritten with the same bytes keeps the patch."""
    _touch_newer(install.inset)
    install.make_tile()
    assert install.is_current(patch_file)


def test_dem_inset_content_changed_rebuilds(install, patch_file):
    with open(install.inset, "ab") as fh:
        fh.write(b"\1")
    install.make_tile()
    assert not install.is_current(patch_file)


def test_dem_new_inset_baked_rebuilds(install, patch_file, tmp_path):
    second = install.root / "Airport_mod_cache" / "KFAKE_NED13.tif"
    second.write_bytes(b"\0" * 32)
    install.tile.dem.airport_inset_provenance.append(
        {"icao": "KFAKE", "path": str(second), "provider": "NED13"})
    assert not install.is_current(patch_file)


def test_dem_no_inset_differs_from_never_baked(install, tmp_path):
    """"Baked nothing" and "the bake never ran" must not compare equal.

    The silent-raw-DEM case (bake ran, found no inset) is a real,
    reproducible state; a DEM that never saw the bake step at all is a
    different one, and a patch stamped from either must not be reused
    against the other.
    """
    install.tile.dem.airport_inset_provenance = []
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    baked_none = read_patch_source(str(patch))["freshness"]["o4_dem"]
    assert baked_none.endswith(";insets:none")
    assert install.is_current(patch)

    del install.tile.dem.airport_inset_provenance
    never_baked = provenance.dem_fingerprint(install.tile, icao="KFAKE")
    assert never_baked.endswith(";insets:unbaked")
    assert never_baked != baked_none
    assert not install.is_current(patch)


def test_dem_inset_bake_record_is_filtered_to_this_airport(install):
    """The baked-inset facet names only THIS airport's insets."""
    other = install.root / "Airport_mod_cache" / "KOTHR_3DEP.tif"
    other.write_bytes(b"\0" * 16)
    install.tile.dem.airport_inset_provenance.append(
        {"icao": "KOTHR", "path": str(other), "provider": "3DEP"})
    stamp = provenance.dem_fingerprint(install.tile, icao="KFAKE")
    assert "KFAKE_3DEP" in stamp and "KOTHR_3DEP" not in stamp


def test_dem_inset_arriving_elsewhere_on_the_tile_rebuilds(install,
                                                           patch_file):
    """A new inset ANYWHERE on the tile invalidates every airport on it.

    Deliberate, not sloppy: the inset set drives the tile-wide working-grid
    densification, so an inset fetched for a neighbouring airport really can
    change this airport's sampled elevations.
    """
    other = install.root / "Airport_mod_cache" / "KOTHR_3DEP.tif"
    other.write_bytes(b"\0" * 16)
    install.tile.dem.source_path += ";" + str(other)
    assert not install.is_current(patch_file)


def _with_heights(install, n=1201):
    """``install``'s tile on a working raster, one runway in its middle."""
    install.apt_dat.write_text(
        "I\n1000 Version\n1 10 0 0 KFAKE Fake\n"
        "100 45.00 1 0 0.25 0 2 0 09 40.5000 -99.5200 0 0 2 0 0 0 "
        "27 40.5000 -99.4900 0 0 2 0 0 0\n99\n", encoding="utf-8", newline="")
    dem = install.tile.dem
    dem.alt_dem = np.add.outer(np.arange(n), np.arange(n)).astype(np.float32)
    (dem.x0, dem.x1, dem.y0, dem.y1) = (0.0, 1.0, 0.0, 1.0)
    return dem


def _add_airport(install, dem, rows, cols):
    """KOTHR joins the tile: its inset, its heights, the airports' list."""
    other = install.root / "Airport_mod_cache" / "KOTHR_3DEP.tif"
    other.write_bytes(b"\0" * 16)
    dem.source_path += ";" + str(other)
    dem.airport_inset_provenance.append(
        {"icao": "KOTHR", "path": str(other), "provider": "3DEP"})
    install.tile.detail_airports = "KFAKE,KOTHR"
    dem.alt_dem = dem.alt_dem.copy()
    dem.alt_dem[rows, cols] += 3.0


def test_an_airport_added_far_away_keeps_the_patch(install, tmp_path):
    """Owner 2026-12-22: one more airport in a tile does not regrade the
    others whose own terrain is as it was."""
    dem = _with_heights(install)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert install.is_current(patch)
    _add_airport(install, dem, slice(0, 100), slice(0, 100))
    assert install.is_current(patch)
    # a patch from before the stamp has only ``o4_dem``: rebuilt, as before
    text = patch.read_text(encoding="utf-8")
    patch.write_text(re.sub(r" o4_dem_window='[^']*'", "", text),
                     encoding="utf-8", newline="")
    assert not install.is_current(patch)


def test_an_airport_added_within_reach_rebuilds(install, tmp_path):
    """Its terrain meets this airport's (9 km north: inside twice the 5 km
    approach corridor)."""
    dem = _with_heights(install)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    _add_airport(install, dem, slice(400, 504), slice(560, 640))
    assert not install.is_current(patch)


def test_an_added_airport_that_resets_the_grid_rebuilds(install, tmp_path):
    dem = _with_heights(install)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    dem.alt_dem = np.repeat(np.repeat(dem.alt_dem, 2, axis=0), 2, axis=1)
    _add_airport(install, dem, slice(0, 10), slice(0, 10))
    assert not install.is_current(patch)


def test_same_heights_with_another_setting_or_inset_rebuild(install, tmp_path):
    """The heights stand in for the OTHER airports only: this airport's own
    inset, the base raster and the elevation settings still count."""
    _with_heights(install)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    install.tile.apt_smoothing_pix = 4
    assert not install.is_current(patch)
    install.tile.apt_smoothing_pix = 8
    assert install.is_current(patch)
    install.inset.write_bytes(b"\1" * 64)
    assert not install.is_current(patch)


def test_dem_source_spec_change_rebuilds(install, patch_file):
    install.tile.dem.source_path = str(install.dem_source)   # inset dropped
    assert not install.is_current(patch_file)


def test_dem_base_raster_touched_keeps_the_patch(install, patch_file):
    """#2050: a base raster re-downloaded with the same bytes keeps it."""
    _touch_newer(install.dem_source)
    assert install.is_current(patch_file)


def test_dem_base_raster_content_changed_rebuilds(install, patch_file):
    with open(install.dem_source, "ab") as fh:
        fh.write(b"\1")
    assert not install.is_current(patch_file)


def test_a_pre_2050_dem_stamp_keeps_the_patch_while_its_files_stand(
        install, tmp_path):
    """The stat-identity stamp every patch carried before #2050 is still
    current while its files are as they were — the change of key alone
    rebuilds nothing — and is stale once one is rewritten."""
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    text = patch.read_text(encoding="utf-8")
    new = read_patch_source(str(patch))["freshness"]["o4_dem"]
    old = provenance.dem_fingerprint(install.tile, icao="KFAKE", content=False)
    assert new != old
    patch.write_text(text.replace(new, old), encoding="utf-8", newline="")
    assert install.is_current(patch)
    _touch_newer(install.dem_source)
    assert not install.is_current(patch)


@pytest.mark.parametrize(
    "setting,value",
    [("apt_smoothing_pix", 4), ("apt_smoothing_auto", False),
     ("elevation_level", "10"), ("custom_dem", "/some/where.tif"),
     ("airport_elevation_insets", False),
     ("airport_elevation_inset_feather_m", 90.0),
     ("working_grid_arc_seconds", 0.333), ("fill_nodata", False)])
def test_dem_setting_change_rebuilds(install, patch_file, setting, value):
    setattr(install.tile, setting, value)
    assert not install.is_current(patch_file)


# ──────────────────────────────────────────────────────────────────────
# Input 8 — the solve settings the driver hands the v2 build (#36)
# ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "setting,value",
    [("road_grade_limit", 0.08), ("lane_width", 3.5)])
def test_solve_setting_change_rebuilds(install, patch_file, setting, value):
    """``road_grade_limit`` / ``lane_width`` reach ``auto_patch_v2.pipeline.
    build`` through the driver's task dict (the road-profile fit target)
    and were in NO stamp — editing either kept the old patch (#36,
    road-clamp-scope spec census row 17)."""
    setattr(install.tile, setting, value)
    assert not install.is_current(patch_file)


def test_solve_setting_unchanged_reuses(install, patch_file):
    install.tile.road_grade_limit = 0.06
    install.tile.lane_width = 4.0
    assert install.is_current(patch_file)


def test_solve_fingerprint_is_stable_across_processes():
    """The digest must not fold in anything per-process (a sentinel's
    ``repr`` carries its address): two tiles with the same knobs, and a
    tile that lacks a knob, digest deterministically."""
    a = types.SimpleNamespace(road_grade_limit=0.06, lane_width=4.0)
    b = types.SimpleNamespace(road_grade_limit=0.06, lane_width=4.0)
    assert provenance.solve_settings_fingerprint(a) == \
        provenance.solve_settings_fingerprint(b)
    bare = provenance.solve_settings_fingerprint(types.SimpleNamespace())
    assert bare == provenance.solve_settings_fingerprint(types.SimpleNamespace())
    assert bare != provenance.solve_settings_fingerprint(a)
    assert bare != provenance.solve_settings_fingerprint(
        types.SimpleNamespace(road_grade_limit=None, lane_width=None))
    assert provenance.solve_settings_fingerprint(None) == "absent"


def _cfg_var_reads_in(path: Path, tile_vars: set[str],
                      only_functions: tuple[str, ...] = ()) -> dict[str, list[str]]:
    """``{cfg_var: [f"{file}:{line}", ...]}`` for every read of a tile cfg
    var the source makes off the ``tile`` object (``getattr(tile, "x")``,
    ``tile.x``) or the driver's per-airport task dict (``task.get("x")``,
    ``task["x"]``).  ``only_functions`` restricts the walk to those
    top-level ``def``s (the solve path of a file that also hosts other
    stages)."""
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots = list(tree.body)
    if only_functions:
        roots = [n for n in tree.body
                 if isinstance(n, ast.FunctionDef) and n.name in only_functions]
        assert len(roots) == len(only_functions), (
            f"{path.name}: expected top-level defs {only_functions}, found "
            f"{[n.name for n in roots]} — re-point the twin")
    found: dict[str, list[str]] = {}

    def _hit(name, node):
        if name in tile_vars:
            found.setdefault(name, []).append(f"{path.name}:{node.lineno}")

    for root in roots:
        for node in ast.walk(root):
            if isinstance(node, ast.Call):
                fn = node.func
                # getattr(tile, "x", ...)
                if (isinstance(fn, ast.Name) and fn.id == "getattr"
                        and len(node.args) >= 2
                        and isinstance(node.args[0], ast.Name)
                        and node.args[0].id == "tile"
                        and isinstance(node.args[1], ast.Constant)):
                    _hit(node.args[1].value, node)
                # task.get("x")
                if (isinstance(fn, ast.Attribute) and fn.attr == "get"
                        and isinstance(fn.value, ast.Name)
                        and fn.value.id == "task" and node.args
                        and isinstance(node.args[0], ast.Constant)):
                    _hit(node.args[0].value, node)
            elif (isinstance(node, ast.Attribute)
                  and isinstance(node.value, ast.Name)
                  and node.value.id == "tile"):
                _hit(node.attr, node)                       # tile.x
            elif (isinstance(node, ast.Subscript)
                  and isinstance(node.value, ast.Name)
                  and node.value.id == "task"
                  and isinstance(node.slice, ast.Constant)):
                _hit(node.slice.value, node)                # task["x"]
    return found


def test_every_tile_cfg_var_the_solve_reads_is_stamped():
    """THE REGISTRY TWIN (#36).  Any ``O4_Cfg_Vars`` tile setting the
    airport solve path reads — ``driver.py`` (where the per-airport task
    dict is assembled from ``tile``) and the v2 build step in
    ``engine_v2.py`` (which reads the task dict) — must be carried by a
    freshness stamp: ``provenance.STAMPED_TILE_SETTINGS`` (``o4_dem`` for
    the DEM knobs, ``o4_solve_cfg`` for the solve knobs).  A knob added to
    either without a stamp entry is exactly #36 again; this fails on it,
    naming the read site.

    Scope: ``engine_v2.py`` is walked ONLY through the solve-step
    function — its placement stage reads ``modify_custom_airports``, which
    changes what is written to the PACK, not the emitted patch.
    """
    import O4_Cfg_Vars as CV

    src = Path(driver.__file__).parent
    tile_vars = set(CV.cfg_tile_vars)
    reads: dict[str, list[str]] = {}
    for name, sites in _cfg_var_reads_in(src / "driver.py", tile_vars).items():
        reads.setdefault(name, []).extend(sites)
    for name, sites in _cfg_var_reads_in(
            src / "engine_v2.py", tile_vars,
            only_functions=("build_write_verify_one_v2",)).items():
        reads.setdefault(name, []).extend(sites)
    # the walk sees the reads this issue was about
    assert {"road_grade_limit", "lane_width"} <= set(reads), reads
    unstamped = {n: s for n, s in reads.items()
                 if n not in provenance.STAMPED_TILE_SETTINGS}
    assert not unstamped, (
        "tile cfg vars the solve path reads with NO freshness stamp — add "
        "each to provenance.SOLVE_TILE_SETTINGS (or DEM_TILE_SETTINGS) and "
        f"bump FRESHNESS_SCHEMA_VERSION: {unstamped}")
    # and the registry itself names only real tile settings, each once
    assert set(provenance.STAMPED_TILE_SETTINGS) <= tile_vars
    assert len(set(provenance.STAMPED_TILE_SETTINGS)) == \
        len(provenance.STAMPED_TILE_SETTINGS)


def test_dem_fingerprint_ignores_derived_alt_raster(install, patch_file):
    """The gate must NOT key on the tile build's own output.

    ``Data<tile>.alt`` is rewritten by the vector/mesh steps of the very
    build that consumes these patches; keying on it would self-invalidate
    every patch on every tile build and destroy caching entirely.
    """
    derived = install.root / "Tiles" / "zOrtho4XP_+40-100" / "Data+40-100.alt"
    derived.parent.mkdir(parents=True)
    derived.write_bytes(b"\0" * 128)
    assert install.is_current(patch_file)
    _touch_newer(derived)
    derived.write_bytes(b"\0" * 256)
    assert install.is_current(patch_file), (
        "a rewritten derived .alt must never invalidate a patch")
    assert ".alt" not in provenance.dem_fingerprint(install.tile, "KFAKE")


def test_dem_missing_tile_rebuilds(install, patch_file):
    """A gate with no tile cannot verify the DEM inputs — fail safe."""
    assert not _auto_patch_is_current(
        str(patch_file), str(install.root), "KFAKE",
        cifp_file=str(install.cifp))


# ──────────────────────────────────────────────────────────────────────
# Input 5 — CIFP data
# ──────────────────────────────────────────────────────────────────────
def test_cifp_unchanged_reuses(install, patch_file):
    assert install.is_current(patch_file)


def test_cifp_updated_rebuilds(install, patch_file):
    _touch_newer(install.cifp)
    assert not install.is_current(patch_file)


def test_cifp_removed_rebuilds(install, patch_file):
    install.cifp.unlink()
    assert not install.is_current(patch_file)


def test_cifp_covers_both_readers(install):
    """Driver scan and elevation solve resolve CIFP independently."""
    files = driver._cifp_files_for(str(install.cifp), str(install.root),
                                   "KFAKE")
    # Same file by both routes → recorded once, not twice.
    assert len(files) == 1
    elsewhere = install.root / "elsewhere" / "KFAKE.dat"
    elsewhere.parent.mkdir()
    elsewhere.write_text("x\n", encoding="utf-8", newline="")
    files = driver._cifp_files_for(str(elsewhere), str(install.root), "KFAKE")
    assert len(files) == 2


# ──────────────────────────────────────────────────────────────────────
# Input 6 — scenery_packs.ini enablement
# ──────────────────────────────────────────────────────────────────────
def test_pack_disabled_rebuilds(install, patch_file):
    install.set_pack_enabled(False)
    assert not install.is_current(patch_file)


def test_pack_reenabled_rebuilds_then_settles(install, tmp_path):
    install.set_pack_enabled(False)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert install.is_current(patch)          # stable while disabled
    install.set_pack_enabled(True)
    assert not install.is_current(patch)      # coming back is a change too
    install.emit_patch(patch)
    assert install.is_current(patch)          # and then settles


def test_disabling_a_pack_moves_the_SELECTION_too(install):
    """Owner RULINGS 2026-09-17b closed the hole where only the freshness
    STAMP saw the toggle: with the selector honouring the ini, disabling
    the only pack invalidates the patch by BOTH routes — the stamp
    (``<pack>|disabled``) and the selected apt.dat PATH, which is now the
    fallback rather than the pack's."""
    from auto_patch_v2.airport import apt_dat as V2APT
    before = V2APT.find_apt_dat(str(install.root), "KFAKE")
    assert before == str(install.apt_dat)
    install.set_pack_enabled(False)
    after = V2APT.find_apt_dat(str(install.root), "KFAKE")
    assert after != str(install.apt_dat)
    assert driver._scenery_pack_state(str(install.apt_dat)) \
        == "TestPack|disabled"


def test_pack_state_reads_the_ini_keywords(install):
    state = driver._scenery_pack_state(str(install.apt_dat))
    assert state == "TestPack|enabled"
    install.set_pack_enabled(False)
    assert driver._scenery_pack_state(str(install.apt_dat)) \
        == "TestPack|disabled"


def test_pack_state_external_for_non_custom_scenery(tmp_path):
    """Global Airports / default scenery are not governed by the ini."""
    global_pack = (tmp_path / "Global Scenery" / "Global Airports"
                   / "Earth nav data")
    global_pack.mkdir(parents=True)
    apt = _make_apt_dat(global_pack)
    assert driver._scenery_pack_state(str(apt)) == "external"
    assert driver._scenery_pack_state(None) == "unknown"


def test_ini_parse_reports_order_and_disabled(tmp_path):
    ini = tmp_path / "scenery_packs.ini"
    ini.write_text(
        "I\n1000 Version\nSCENERY_PACK_INI\n\n"
        "SCENERY_PACK Custom Scenery/A/\n"
        "SCENERY_PACK_DISABLED Custom Scenery/B/\n"
        "SCENERY_PACK Custom Scenery/C/\n"
        "SCENERY_PACK Custom Scenery/A/\n", encoding="utf-8", newline="")
    ordered, disabled = driver._parse_scenery_packs_ini(str(ini))
    assert ordered == ["A", "C"]          # order kept, duplicate collapsed
    assert disabled == {"B"}
    assert driver._parse_scenery_packs_ini(str(tmp_path / "none.ini")) \
        == ([], set())


# ──────────────────────────────────────────────────────────────────────
# Input 7 — toolchain (owner Q158: the engine VERSION is not compared)
# ──────────────────────────────────────────────────────────────────────
def test_engine_version_change_alone_keeps_the_patch(install, patch_file,
                                                     monkeypatch):
    """Owner Q158 (2026-10-26): a new engine version over the same patch
    code and toolchain is not a changed input."""
    import O4_Version

    monkeypatch.setattr(O4_Version, "version", "1.50.999", raising=False)
    assert install.is_current(patch_file)


def test_toolchain_stamped_and_stable(install, patch_file, monkeypatch):
    from auto_patch import provenance_tools

    stamped = read_patch_source(str(patch_file))["freshness"]["o4_tools"]
    assert stamped == provenance_tools.toolchain_fingerprint()
    monkeypatch.setattr(provenance_tools, "_FINGERPRINT", None)  # new process
    assert install.is_current(patch_file)


def test_changed_toolchain_rebuilds_and_says_so(install, patch_file,
                                                monkeypatch):
    """Owner Q158: a new native tool or library version rebuilds every
    airport's patch, named in the one reason line."""
    from auto_patch import provenance_tools

    seen = _reason_lines(monkeypatch)
    monkeypatch.setattr(provenance_tools, "_FINGERPRINT", "0123456789abcdef")
    assert not install.is_current(patch_file)
    assert len(seen) == 1 and "o4_tools" in seen[0], seen


def test_toolchain_digest_reads_tools_by_content(tmp_path, monkeypatch):
    """A rebuilt DSFTool changes the parts; an identical reinstall (new
    mtime, same bytes) does not; a missing tool reads as absent."""
    import os

    from auto_patch import provenance_tools

    folder, suffix = provenance_tools._platform_dir()
    (tmp_path / folder).mkdir()
    tool = tmp_path / folder / ("DSFTool" + suffix)
    tool.write_bytes(b"one")
    first = provenance_tools.toolchain_parts(str(tmp_path))
    assert any(p.startswith("tool Triangle4XP absent") for p in first)
    os.utime(tool, (1, 1))
    assert provenance_tools.toolchain_parts(str(tmp_path)) == first
    tool.write_bytes(b"two")
    assert provenance_tools.toolchain_parts(str(tmp_path)) != first


def test_library_versions_are_in_the_toolchain(monkeypatch):
    from auto_patch import provenance_tools

    parts = provenance_tools.toolchain_parts("")
    assert {p.split()[1] for p in parts if p.startswith("lib ")} == \
        set(provenance_tools.PATCH_LIBRARIES)
    numpy_line = [p for p in parts if p.startswith("lib numpy ")]
    import numpy
    assert numpy_line == ["lib numpy " + numpy.__version__]


def test_the_same_engine_code_reuses_the_patch(install, patch_file,
                                               monkeypatch):
    """#346, the steady half: the digest is taken once and is stable."""
    from auto_patch import provenance_code

    stamped = read_patch_source(str(patch_file))["freshness"]["o4_code"]
    assert stamped == provenance_code.freshness_code_digest() != "absent"
    monkeypatch.setattr(provenance_code, "_PATCH_DIGEST", None)  # a new process
    assert install.is_current(patch_file)


def test_changed_engine_code_rebuilds_and_says_so(install, patch_file,
                                                  monkeypatch):
    """#346: the SAME version string over different code the patch build
    imports — an edited checkout, or two freezes that did not go through
    ``make_engine.sh`` — is a changed input, named in the one reason line."""
    import O4_Version
    from auto_patch import provenance_code

    seen = _reason_lines(monkeypatch)
    version = O4_Version.version
    monkeypatch.setattr(provenance_code, "_PATCH_DIGEST", "0123456789abcdef")
    assert not install.is_current(patch_file)
    assert O4_Version.version == version
    assert len(seen) == 1 and "KFAKE" in seen[0] and "o4_code" in seen[0], seen


def test_code_outside_the_patch_closure_keeps_the_patch(install, patch_file,
                                                        monkeypatch):
    """#880: an edit the patch build does not import (the Qt app, the app's
    commands) moves the whole-tree digest and nothing else — the patch is
    reused."""
    from auto_patch import provenance_code

    monkeypatch.setattr(provenance_code, "_CODE_DIGEST", "fedcba9876543210")
    assert provenance_code.code_digest() == "fedcba9876543210"
    assert install.is_current(patch_file)


def test_the_whole_tree_switch_keys_on_the_whole_tree(install, patch_file,
                                                      monkeypatch):
    """``O4_PATCH_FRESHNESS_WHOLE_TREE=1`` (#880's off switch) restores
    #346's key: the closure-stamped patch rebuilds once, a patch stamped
    under the switch is current, and then ANY source edit stales it."""
    from auto_patch import provenance_code

    monkeypatch.setenv(provenance_code.WHOLE_TREE_ENV, "1")
    seen = _reason_lines(monkeypatch)
    assert not install.is_current(patch_file)
    assert len(seen) == 1 and "o4_code" in seen[0], seen
    install.emit_patch(patch_file)                      # rebuilt under it
    assert read_patch_source(str(patch_file))["freshness"]["o4_code"] \
        == provenance_code.code_digest()
    assert install.is_current(patch_file)
    monkeypatch.setattr(provenance_code, "_CODE_DIGEST", "fedcba9876543210")
    assert not install.is_current(patch_file)


# ──────────────────────────────────────────────────────────────────────
# Input 1c — the OSM feeds (#880)
# ──────────────────────────────────────────────────────────────────────
def _feed(lat: int, lon: int, feed: str = "airports", text: str = "<osm/>\n"):
    from auto_patch_v2.airport import osm as _osm
    path = Path(_osm.feed_path(driver.FNAMES.OSM_dir, lat, lon, feed) + ".bz2")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def test_an_osm_feed_appearing_in_the_neighbourhood_rebuilds(install, patch_file,
                                                            monkeypatch):
    seen = _reason_lines(monkeypatch)
    _feed(TILE_LAT + 1, TILE_LON - 1, "big_roads")
    assert not install.is_current(patch_file)
    assert len(seen) == 1 and "o4_osm" in seen[0], seen


def test_an_osm_feed_changed_in_place_rebuilds(install, tmp_path):
    path = _feed(TILE_LAT, TILE_LON)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert install.is_current(patch)
    os.utime(path, ns=(1, 1))
    assert not install.is_current(patch)


def test_an_osm_feed_outside_the_neighbourhood_keeps_the_patch(install,
                                                               patch_file):
    """A change to ANOTHER airport's inputs stales only that airport."""
    _feed(TILE_LAT + 2, TILE_LON)
    _feed(TILE_LAT, TILE_LON - 2, "airport_small_roads")
    assert install.is_current(patch_file)


# ── #2050: the OSM key by CONTENT (owner RULINGS 2026-11-13o) ──────────
_BOX_LAT, _BOX_LON = TILE_LAT + 0.5, TILE_LON + 0.5


def _osm_xml(ways, first_id=-1) -> str:
    """An Ortho4XP-style cache: ``ways`` as ``(tags, [(lat, lon), ...])``,
    numbered from ``first_id`` downwards (the writer renumbers on every
    write, so the same data can carry other ids)."""
    out, nid, wid = ['<?xml version="1.0" encoding="UTF-8"?>',
                     '<osm version="0.6" generator="Ortho4XP">'], first_id, first_id
    body = []
    for tags, pts in ways:
        refs = []
        for la, lo in pts:
            out.append(f'  <node id="{nid}" lat="{la:.7f}" lon="{lo:.7f}" version="1"/>')
            refs.append(nid)
            nid -= 1
        body.append(f'  <way id="{wid}" version="1">')
        body += [f'    <nd ref="{r}"/>' for r in refs]
        body += [f'    <tag k="{k}" v="{v}"/>' for k, v in tags.items()]
        body.append("  </way>")
        wid -= 1
    return "\n".join(out + body + ["</osm>", ""])


def _bz2_feed(lat, lon, feed, text):
    import bz2

    from auto_patch_v2.airport import osm as _osm
    path = Path(_osm.tile_dir(driver.FNAMES.OSM_dir, lat, lon),
                f"{lat:+03d}{lon:+04d}_{feed}.osm.bz2")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bz2.compress(text.encode()))
    return path


_TAXIWAY = ({"aeroway": "taxiway", "name": "A"},
            [(_BOX_LAT, _BOX_LON), (_BOX_LAT + 0.001, _BOX_LON)])
_APRON = ({"aeroway": "apron"},
          [(_BOX_LAT + 0.01, _BOX_LON), (_BOX_LAT + 0.011, _BOX_LON)])
_FAR = ({"highway": "residential"},
        [(TILE_LAT + 0.9, TILE_LON + 0.9), (TILE_LAT + 0.91, TILE_LON + 0.9)])


def _content_patch(install, tmp_path):
    """A patch as v2 writes it since #2050: both OSM stamps."""
    from auto_patch_v2.airport import osm_content as _oc
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    text = patch.read_text(encoding="utf-8")
    stamp = _oc.content_stamp(driver.FNAMES.OSM_dir, _BOX_LAT, _BOX_LON, 0.05)
    patch.write_text(text.replace(" o4_osm=", f" o4_osm_content='{stamp}' o4_osm=", 1),
                     encoding="utf-8", newline="")
    assert read_patch_source(str(patch))["osm_content"] == stamp
    return patch


def test_an_osm_refresh_with_the_same_content_keeps_the_patch(
        install, tmp_path, monkeypatch):
    """THE KDEN CASE (#2050): the tile's airports layer is rewritten —
    other ids, other order, a new mtime, a way added FAR outside the
    airport's box, a neighbour tile's layer appearing — and the ways the
    load reads in the box are the same: the patch is kept, the proof is
    memoised, and the next gate is stat-only again."""
    from auto_patch_v2.airport import osm_content as _oc
    _bz2_feed(TILE_LAT, TILE_LON, "airports", _osm_xml([_TAXIWAY, _APRON]))
    patch = _content_patch(install, tmp_path)
    assert install.is_current(patch)
    _bz2_feed(TILE_LAT, TILE_LON, "airports",
              _osm_xml([_FAR, _APRON, _TAXIWAY], first_id=-500))
    _bz2_feed(TILE_LAT + 1, TILE_LON, "airports", _osm_xml([_FAR]))
    seen = _reason_lines(monkeypatch)
    assert install.is_current(patch)
    assert seen == []
    assert os.path.isfile(_oc.memo_path(str(tmp_path), "KFAKE"))
    monkeypatch.setattr(_oc, "content_stamp",
                        lambda *a: pytest.fail("the memo was not used"))
    assert install.is_current(patch)


def test_an_osm_content_change_in_the_box_rebuilds_and_names_the_feed(
        install, tmp_path, monkeypatch):
    _bz2_feed(TILE_LAT, TILE_LON, "airports", _osm_xml([_TAXIWAY, _APRON]))
    patch = _content_patch(install, tmp_path)
    moved = ({"aeroway": "taxiway", "name": "B"}, _TAXIWAY[1])
    path = _bz2_feed(TILE_LAT, TILE_LON, "airports", _osm_xml([moved, _APRON]))
    os.utime(path, ns=(1, 1))     # a rewrite in the same clock tick
    seen = _reason_lines(monkeypatch)
    assert not install.is_current(patch)
    assert len(seen) == 1 and "o4_osm changed" in seen[0], seen
    assert "content in the airport's box changed (airports)" in seen[0], seen


def test_a_pre_content_patch_rebuilds_on_a_moved_witness(install, tmp_path):
    """A patch stamped before #2050 has no content to compare: a moved
    witness rebuilds it as before (and the rebuild stamps the key)."""
    path = _bz2_feed(TILE_LAT, TILE_LON, "airports", _osm_xml([_TAXIWAY]))
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert read_patch_source(str(patch))["osm_content"] == ""
    os.utime(path, ns=(1, 1))
    assert not install.is_current(patch)


def test_a_patch_without_the_osm_stamp_rebuilds(install, patch_file):
    text = patch_file.read_text(encoding="utf-8")
    stamp = read_patch_source(str(patch_file))["osm"]
    assert stamp.startswith(f"{TILE_LAT},{TILE_LON}|")
    patch_file.write_text(text.replace(f" o4_osm='{stamp}'", ""),
                          encoding="utf-8", newline="")
    assert read_patch_source(str(patch_file))["osm"] == ""
    assert not install.is_current(patch_file)


def test_engine_version_stamped_from_o4_version(install, patch_file):
    """Still WRITTEN (it names the engine that built the patch), never
    compared (owner Q158)."""
    import O4_Version

    stamped = read_patch_source(str(patch_file))["freshness"]["o4_engine"]
    assert stamped == O4_Version.version
    assert "o4_engine" not in provenance.FRESHNESS_COMPARED_KEYS


# ──────────────────────────────────────────────────────────────────────
# Old-format patches, forced rebuilds, atomic writes
# ──────────────────────────────────────────────────────────────────────
def test_old_format_patch_rebuilds_once_then_is_stable(install, tmp_path):
    """A pre-freshness patch (legacy stamps only) rebuilds exactly once."""
    patch = tmp_path / "KFAKE_auto.patch.osm"
    _emit_legacy_patch(tmp_path, install.apt_dat)
    legacy = read_patch_source(str(patch))
    assert legacy["apt_dat"] == str(install.apt_dat)
    assert legacy["freshness"] == {}
    assert not install.is_current(patch)

    install.emit_patch(patch)             # the one rebuild
    assert install.is_current(patch)
    assert install.is_current(patch)      # and no thrash afterwards


def test_unknown_schema_version_rebuilds(install, patch_file):
    """A stamp set this engine does not recognise is not comparable."""
    text = patch_file.read_text(encoding="utf-8").replace(
        f"o4_fresh_v='{provenance.FRESHNESS_SCHEMA_VERSION}'",
        "o4_fresh_v='99'")
    patch_file.write_text(text, encoding="utf-8", newline="")
    assert not install.is_current(patch_file)


def test_force_rebuild_env_overrides(install, patch_file, monkeypatch):
    monkeypatch.setenv("O4_AUTO_PATCH_REBUILD", "1")
    assert not install.is_current(patch_file)


def test_repeated_gate_calls_do_not_thrash(install, patch_file):
    """The steady state is stable: nothing in the gate perturbs its inputs."""
    for _ in range(5):
        assert install.is_current(patch_file)


# THE ATOMIC-WRITE TWINS (``test_atomic_write_leaves_no_temp_files``,
# ``test_atomic_write_keeps_the_readable_file_mode``,
# ``test_interrupted_write_keeps_the_previous_patch``,
# ``test_interrupted_write_when_the_body_fails``) and ``_stray_temp_files``
# RETIRED with their subject (stage B round 2, lane ``v1cut``, 2026-10-04):
# they drove ``PavementLayout.to_osm``'s temp-file + rename.  v2's emitter
# writes the patch (``auto_patch_v2.emit``), with its own twins.


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows has no POSIX mode bits: os.chmod keeps only "
                           "the read-only flag, st_mode is 0o666 or 0o444")


# ──────────────────────────────────────────────────────────────────────
# Lazy tile-level inputs — taxiway/building/road extraction callables
# resolve only when an airport actually needs a rebuild
# ──────────────────────────────────────────────────────────────────────
class _CountingProvider:
    def __init__(self, value=None):
        self.calls = 0
        self.value = value

    def __call__(self):
        self.calls += 1
        return self.value


def _select(monkeypatch, path):
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda xp_root, icao: str(path) if path else None)


def _stub_the_engine(tmp_path, monkeypatch):
    """Put a STUB v2 pipeline under the real ``build_write_verify_one_v2``.

    v2 is the only engine (RULINGS 2026-09-13au), and the stamps this
    file's gate reads back are written by ``engine_v2._stamp_header``
    into the patch root — so the round-trip these tests defend only
    exists when the REAL v2 adapter runs.  The stub is the one in
    ``test_auto_patch_engine_dispatch`` (a single definition, shared,
    never a second copy): its ``build`` writes the patch + sidecar with
    ``config.header_extra`` on the ``<osm>`` root, exactly as the real
    emitter does.  Serial, and the pipeline's scratch under ``tmp_path``.
    """
    from auto_patch import config as CFG
    from auto_patch import engine_v2 as E2
    from test_auto_patch_engine_dispatch import _stub_v2

    monkeypatch.setattr(CFG, "PARALLEL_AIRPORTS", False, raising=False)
    monkeypatch.setattr(E2, "_scratch_dir",
                        lambda task: str(tmp_path / "v2scratch" / task["icao"]))
    return _stub_v2(monkeypatch)


def _drive_generate(tmp_path, monkeypatch, apt, tile=None,
                    cifp_file="dummy.dat"):
    """Run generate_auto_patches over one fake CIFP airport (KFAK).

    The CIFP/apt.dat plumbing is stubbed at the driver-module level;
    the build itself runs the real v2 adapter over a stub v2 pipeline,
    so the patch is written with the production freshness stamps.
    Returns (auto_patched, providers) so callers assert on both.
    """
    patch_dir = tmp_path / "Patches"
    patch_dir.mkdir(exist_ok=True)
    rwy = {"lat": 40.1, "lon": -100.2}
    monkeypatch.setattr(driver.FNAMES, "patch_dir",
                        lambda lat, lon: str(patch_dir))
    # The patch SELECTOR (``auto_patch.selection``, spec §A.3) reads the
    # CIFP module; the driver body still reads its own install-root name.
    from auto_patch_v2.airport import cifp as _cifp
    monkeypatch.setattr(driver, "xplane_root_from_cifp_path",
                        lambda path: "xp_root")
    monkeypatch.setattr(_cifp, "discover_cifp_airports",
                        lambda path: {"KFAK": cifp_file})
    monkeypatch.setattr(_cifp, "read_threshold_dicts",
                        lambda path: {"04": rwy, "22": rwy})
    monkeypatch.setattr(_cifp, "airport_in_tile",
                        lambda runways, lat, lon: True)
    monkeypatch.setattr(_cifp, "xplane_root_from_cifp_path",
                        lambda path: "xp_root")
    for target in (driver, build_support):
        monkeypatch.setattr(target, "pair_runways",
                            lambda runways: [("04", rwy, "22", rwy)])

    _stub_the_engine(tmp_path, monkeypatch)
    _select(monkeypatch, apt)

    if tile is None:
        tile = types.SimpleNamespace(lat=40.0, lon=-100.0, dem=None)
    providers = (_CountingProvider({}), _CountingProvider({}),
                 _CountingProvider(None))
    auto_patched = driver.generate_auto_patches(
        tile, str(tmp_path),
        taxiway_data=providers[0],
        building_data=providers[1],
        road_data=providers[2],
        mode="All",
    )
    return auto_patched, providers


def test_lazy_inputs_skipped_when_patch_current(
        tmp_path, monkeypatch, fresh_env):
    apt = _make_apt_dat(tmp_path)
    patch_dir = tmp_path / "Patches"
    patch_dir.mkdir()
    tile = types.SimpleNamespace(lat=40.0, lon=-100.0, dem=None)
    header = engine_v2._stamp_header({
        "apt_dat_path": str(apt),
        "freshness": driver._freshness_stamps_now(
            tile, "xp_root", "KFAK", str(apt), "dummy.dat"),
        "tile_lat": TILE_LAT, "tile_lon": TILE_LON})
    header["o4_dsf"] = provenance.pack_dsf_identity_list([])
    header["o4_dsf_tiles"] = ""
    from auto_patch_v2.airport import osm as _osm
    header["o4_osm"] = _osm.feed_witness(driver.FNAMES.OSM_dir, 40.1, -100.2)
    write_stamped_patch(patch_dir / "KFAK_auto.patch.osm", header)

    auto_patched, providers = _drive_generate(tmp_path, monkeypatch, apt,
                                              tile=tile)

    assert auto_patched == []  # reused, not rebuilt
    assert [p.calls for p in providers] == [0, 0, 0]


def test_generate_then_regenerate_reuses(tmp_path, monkeypatch, fresh_env):
    """End-to-end: a tile built twice in a row rebuilds nothing the
    second time.  This is the anti-thrash guarantee — the stamps a build
    WRITES must be exactly what the next gate COMPUTES."""
    apt = _make_apt_dat(tmp_path)
    tile = types.SimpleNamespace(lat=40.0, lon=-100.0, dem=None)

    first, _ = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    assert first == ["KFAK"]

    second, providers = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    assert second == []
    assert [p.calls for p in providers] == [0, 0, 0]


def test_a_relaunched_app_reuses_and_a_rebuild_names_its_key(
        tmp_path, monkeypatch, fresh_env, capsys):
    """#607 through the real tile driver: a tile built by one app process
    is reused by the next (new pid, different tile count), and when an
    input DOES move the driver's own log names the stamp key — the loop
    runs at ``config.LOG_VERBOSITY`` = 0, where the old line was silent."""
    apt = _make_apt_dat(tmp_path)
    tile = types.SimpleNamespace(lat=40.0, lon=-100.0, dem=None)
    monkeypatch.setenv("O4_PARENT_PROCESS_ID", "111")
    monkeypatch.setenv("O4_PARALLEL_BUILD_SIBLINGS", "3")
    first, _ = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    assert first == ["KFAK"]
    assert "rebuilding" not in capsys.readouterr().out   # a first build

    monkeypatch.setenv("O4_PARENT_PROCESS_ID", "222")
    monkeypatch.delenv("O4_PARALLEL_BUILD_SIBLINGS")
    second, _ = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    out = capsys.readouterr().out
    assert second == [], out
    assert "KFAK up to date" in out and "rebuilding" not in out

    _touch_newer(apt)
    third, _ = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    out = capsys.readouterr().out
    assert third == ["KFAK"]
    assert out.count("Auto-patch: KFAK rebuilding —") == 1, out
    assert "o4_apt_dat_mtime changed." in out


def test_an_unclassified_variable_is_digested_and_named(
        tmp_path, monkeypatch, fresh_env, capsys):
    """A set ``O4_`` variable in no class stays in the stamp (a setting
    that cannot be verified is a rebuild) and the tile's log names it."""
    apt = _make_apt_dat(tmp_path)
    tile = types.SimpleNamespace(lat=40.0, lon=-100.0, dem=None)
    first, _ = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    assert first == ["KFAK"]
    assert "is not classified" not in capsys.readouterr().out

    monkeypatch.setenv("O4_NOBODY_CLASSIFIED_THIS", "1")
    second, _ = _drive_generate(tmp_path, monkeypatch, apt, tile=tile)
    out = capsys.readouterr().out
    assert second == ["KFAK"]
    assert out.count("O4_NOBODY_CLASSIFIED_THIS is set and is not "
                     "classified") == 1, out
    assert "KFAK rebuilding — o4_cfg changed." in out


def test_lazy_inputs_resolved_once_on_rebuild(
        tmp_path, monkeypatch, fresh_env):
    apt = _make_apt_dat(tmp_path)
    # No existing auto-patch → KFAK needs a rebuild.
    auto_patched, providers = _drive_generate(tmp_path, monkeypatch, apt)

    assert auto_patched == ["KFAK"]
    assert [p.calls for p in providers] == [1, 1, 1]


def test_lazy_inputs_skipped_when_manual_patch_covers(
        tmp_path, monkeypatch, fresh_env):
    apt = _make_apt_dat(tmp_path)
    patch_dir = tmp_path / "Patches"
    patch_dir.mkdir()
    # A user-provided manual patch (no _auto suffix) covers KFAK: the
    # airport must be skipped before CIFP parsing and the tile-level
    # extraction must never resolve.
    (patch_dir / "KFAK.patch.osm").write_text("<osm version='0.6'></osm>\n", encoding="utf-8", newline="")

    auto_patched, providers = _drive_generate(tmp_path, monkeypatch, apt)

    assert auto_patched == []
    assert not (patch_dir / "KFAK_auto.patch.osm").exists()
    assert [p.calls for p in providers] == [0, 0, 0]


def test_manual_patch_still_wins_over_a_stale_auto_patch(
        tmp_path, monkeypatch, fresh_env):
    """Manual suppression runs BEFORE the freshness gate, so a stale
    auto-patch next to a manual one is still never rebuilt."""
    apt = _make_apt_dat(tmp_path)
    patch_dir = tmp_path / "Patches"
    patch_dir.mkdir()
    (patch_dir / "KFAK.patch.osm").write_text("<osm version='0.6'></osm>\n", encoding="utf-8", newline="")
    stale = write_stamped_patch(patch_dir / "KFAK_auto.patch.osm",
                                _legacy_header(apt))
    before = stale.read_text(encoding="utf-8")

    auto_patched, providers = _drive_generate(tmp_path, monkeypatch, apt)

    assert auto_patched == []
    assert stale.read_text(encoding="utf-8") == before
    assert [p.calls for p in providers] == [0, 0, 0]


# ──────────────────────────────────────────────────────────────────────
# Not buildable is not a failure (2026-09-03 beta regression)
# ──────────────────────────────────────────────────────────────────────
def test_no_apt_dat_airport_is_skipped_not_fatal(
        tmp_path, monkeypatch, fresh_env):
    """A CIFP airport no enabled apt.dat defines is SKIPPED, never queued.

    Pre-H1 the pipeline raised "No apt.dat found" per airport and the tile
    continued.  Under H1 (c1c5cccb) that raise became a ``build``-stage
    ``AutoPatchBuildFailure`` and aborted all three of the owner's
    2026-09-03 beta tiles (HECP / OTBT / LECU+LECV).  The gate now decides
    in the main process, before the airport is in ``tasks``: no
    exception, no ``AutoPatchFailed`` event, nothing built, nothing owed.
    """
    import O4_UI_Utils as UI
    events = []
    monkeypatch.setattr(UI, "auto_patch_failed",
                        lambda icao, stage, error, *_a, **_k: events.append(icao))
    lines = []
    monkeypatch.setattr(UI, "lvprint",
                        lambda level, *parts: lines.append(" ".join(
                            str(p) for p in parts)))

    auto_patched, providers = _drive_generate(tmp_path, monkeypatch, None)

    assert auto_patched == []
    assert events == []
    # The lazy OSM extraction is never paid for an airport that will not
    # be built.
    assert [p.calls for p in providers] == [0, 0, 0]
    assert any("KFAK" in line and "no apt.dat" in line for line in lines)
    assert not (tmp_path / "Patches" / "KFAK_auto.patch.osm").exists()


def test_no_apt_dat_neighbour_does_not_block_a_buildable_airport(
        tmp_path, monkeypatch, fresh_env):
    """The tile keeps building its other airports (HECA beside HECP)."""
    apt = _make_apt_dat(tmp_path)
    tile = types.SimpleNamespace(lat=40.0, lon=-100.0, dem=None)
    patch_dir = tmp_path / "Patches"
    patch_dir.mkdir(exist_ok=True)
    rwy = {"lat": 40.1, "lon": -100.2}
    monkeypatch.setattr(driver.FNAMES, "patch_dir",
                        lambda lat, lon: str(patch_dir))
    from auto_patch_v2.airport import cifp as _cifp
    monkeypatch.setattr(driver, "xplane_root_from_cifp_path",
                        lambda path: "xp_root")
    monkeypatch.setattr(_cifp, "discover_cifp_airports",
                        lambda path: {"KFAK": "a.dat", "KNON": "b.dat"})
    monkeypatch.setattr(_cifp, "read_threshold_dicts",
                        lambda path: {"04": rwy, "22": rwy})
    monkeypatch.setattr(_cifp, "airport_in_tile",
                        lambda runways, lat, lon: True)
    monkeypatch.setattr(_cifp, "xplane_root_from_cifp_path",
                        lambda path: "xp_root")
    for target in (driver, build_support):
        monkeypatch.setattr(target, "pair_runways",
                            lambda runways: [("04", rwy, "22", rwy)])
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda xp_root, icao: str(apt) if icao == "KFAK" else None)
    _stub_the_engine(tmp_path, monkeypatch)
    auto_patched = driver.generate_auto_patches(
        tile, str(tmp_path), taxiway_data={}, building_data={},
        road_data=None, mode="All")

    assert auto_patched == ["KFAK"]
    assert (patch_dir / "KFAK_auto.patch.osm").exists()
    assert not (patch_dir / "KNON_auto.patch.osm").exists()


# ──────────────────────────────────────────────────────────────────────
# ONE SELECTOR, ONE DATUM (lane ``aptstamp`` 2026-09-17)
#
# auto_patch used to carry TWO apt.dat policies: the gate/stamp
# re-derived v1's ``_pick_best_apt_dat_against_osm`` (custom pack with a
# 1201/1202 taxi network, ELSE Global Airports) while the BUILD read
# ``auto_patch_v2.airport.apt_dat.find_apt_dat`` (§44 (1): the first
# custom pack with row-110 pavement, never a Global fallback).  Measured
# on the owner's install 2026-09-17: 225 of 1,327 CIFP airports carried
# by a custom pack disagreed, and for each of those the freshness gate
# watched a file the build never opened.
#
# These two packs are the disagreement in miniature: the custom pack has
# pavement but no taxi network, so the OLD gate fell back to Global
# Airports.  Editing the pack v2 READS must invalidate the patch;
# editing the one it does not must not.
# ──────────────────────────────────────────────────────────────────────
_PAVEMENT_BLOCK = (
    "110 1 0.25 0.00 pavement\n"
    "111 40.001000 -100.001000\n"
    "111 40.001000 -100.000000\n"
    "111 40.000000 -100.000000\n"
    "113 40.000000 -100.001000\n"
)
_TAXI_NETWORK = (
    "1201 40.000500 -100.000500 both 1 node_a\n"
    "1201 40.000600 -100.000600 both 2 node_b\n"
    "1202 1 2 twoway taxiway\n"
)


def _write_block(path: Path, *, pavement: bool, taxi: bool) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "I\n1000 Version\n1 100 0 0 KFAKE Fake Airport\n"
    if pavement:
        text += _PAVEMENT_BLOCK
    if taxi:
        text += _TAXI_NETWORK
    text += "99\n"
    path.write_text(text, encoding="utf-8", newline="")
    return path


@pytest.fixture
def two_pack_install(tmp_path, fresh_env):
    """A FakeInstall plus the two disagreeing packs, NO selector stub."""
    fake = FakeInstall(tmp_path / "X-Plane 12")
    # v1's candidate walk reads every Custom Scenery pack: FakeInstall's
    # own bare ``TestPack`` must not be a candidate for either policy.
    fake.apt_dat.unlink()
    cs = fake.custom_scenery
    fake.pack_apt = _write_block(
        cs / "A Custom Pack" / "Earth nav data" / "apt.dat",
        pavement=True, taxi=False)
    fake.global_apt = _write_block(
        cs / "Global Airports" / "Earth nav data" / "apt.dat",
        pavement=True, taxi=True)
    return fake


def _selected(root: Path) -> str:
    """Exactly what ``driver.generate_auto_patches`` selects (:1467)."""
    return build_support._pick_best_apt_dat_against_osm(str(root), "KFAKE")


def test_gate_selector_is_the_build_selector(two_pack_install):
    """The gate's datum IS what v2 will read — one function, one answer."""
    from auto_patch_v2.airport.apt_dat import find_apt_dat
    root = str(two_pack_install.root)
    assert find_apt_dat(root, "KFAKE") == str(two_pack_install.pack_apt)
    assert _selected(two_pack_install.root) == find_apt_dat(root, "KFAKE")


def _two_pack_patch(fake, tmp_path) -> Path:
    """A patch stamped the way the driver stamps one (task apt.dat =
    what the selector answered), with the DSF half empty."""
    fake.apt_dat = Path(_selected(fake.root))
    patch = fake.emit_patch(tmp_path / "KFAKE_auto.patch.osm",
                            dsf_sources=[], dsf_tiles=[])
    assert fake.is_current(patch), "a just-built patch must be current"
    return patch


def test_editing_the_apt_dat_v2_read_invalidates_the_patch(
        two_pack_install, tmp_path):
    patch = _two_pack_patch(two_pack_install, tmp_path)
    _touch_newer(two_pack_install.pack_apt)
    assert not two_pack_install.is_current(patch)


def test_editing_the_apt_dat_v2_did_not_read_leaves_the_patch_current(
        two_pack_install, tmp_path):
    patch = _two_pack_patch(two_pack_install, tmp_path)
    _touch_newer(two_pack_install.global_apt)
    assert two_pack_install.is_current(patch)


def test_stamped_pack_is_the_pack_v2_reads(two_pack_install, tmp_path):
    """``o4_apt_dat`` / ``o4_pack`` name the CUSTOM pack, not Global."""
    patch = _two_pack_patch(two_pack_install, tmp_path)
    meta = read_patch_source(str(patch))
    assert meta["apt_dat"] == str(two_pack_install.pack_apt)
    assert meta["freshness"]["o4_pack"].startswith("A%20Custom%20Pack|")


def test_apt_dat_reads_are_utf8_not_locale(tmp_path, monkeypatch):
    """v2's apt.dat reads pin utf-8 (v1's reader always has): a frozen
    app with no LANG must not decode a pack's non-ASCII name its own
    way.

    Since the block index (issue #45) the whole-file pass is BINARY —
    which takes no locale at all — and only the block itself is decoded,
    explicitly.  So the invariant is stated on every read this module
    makes: a TEXT-mode open must carry ``encoding="utf-8"``, and a
    binary one decodes nothing.  The name round-tripping is the proof
    that the decoder actually used was utf-8 and not, say, the latin-1 a
    LANG-less frozen app could fall into.
    """
    import auto_patch_v2.airport.apt_dat as v2_apt
    p = tmp_path / "apt.dat"
    p.write_bytes(
        "I\n1000 Version\n1 100 0 0 KFAKE Aérodrome Fâké\n99\n"
        .encode("utf-8"))
    v2_apt._BLOCK_INDEX.clear()
    opens = []
    real_open = open

    def _spy(path, *a, **kw):
        mode = kw.get("mode", a[0] if a else "r")
        opens.append((mode, kw.get("encoding")))
        return real_open(path, *a, **kw)

    monkeypatch.setattr(v2_apt, "open", _spy, raising=False)
    assert v2_apt.file_has_airport(str(p), "KFAKE")
    block = v2_apt.read_airport_block(str(p), "KFAKE")
    assert "Aérodrome Fâké" in "\n".join(block)
    assert v2_apt.block_sha256(block) == v2_apt.block_sha256(
        v2_apt._scan_airport_block(str(p), "KFAKE"))

    assert opens, "the reads did not go through the spied open"
    for (mode, encoding) in opens:
        assert "b" in mode or encoding == "utf-8", (mode, encoding)
    v2_apt._BLOCK_INDEX.clear()


# ──────────────────────────────────────────────────────────────────────
# Input 1b — §44's BORROWED Global Airports apt.dat
# (lane ``borrowstamp``, the follow-up chip of RULINGS 2026-09-17a)
#
# The borrow is decided in v2's load stage, so ``pipeline/build.py``
# writes ``o4_apt_dat_borrowed`` / ``o4_apt_dat_borrowed_mtime`` into
# the ``<osm>`` header itself.  v1's ``to_osm`` (what these fixtures
# emit through) never writes them, so the header attribute is added
# here exactly as v2's emitter renders it — through the emitter's OWN
# attribute quoter, so the encoding under test is the shipped one.
# ──────────────────────────────────────────────────────────────────────
def _add_header_attrs(patch: Path, **attrs: str) -> Path:
    """Append ``<osm>`` root attributes, rendered by v2's emitter."""
    from auto_patch_v2.emit.osm_adapter import _q
    lines = patch.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, line in enumerate(lines):
        if "<osm " in line:
            head, sep, tail = line.rstrip("\n").rpartition(">")
            assert sep, line
            extra = " ".join(f"{k}={_q(v)}" for k, v in attrs.items())
            lines[i] = f"{head} {extra}>{tail}\n"
            break
    else:                                                # pragma: no cover
        raise AssertionError("no <osm> root element")
    patch.write_text("".join(lines), encoding="utf-8", newline="")
    return patch


@pytest.fixture
def global_apt(tmp_path):
    """A stand-in Global Airports apt.dat to borrow from."""
    d = tmp_path / "Global Scenery" / "Global Airports" / "Earth nav data"
    d.mkdir(parents=True)
    return _make_apt_dat(d)


def _borrowed_patch(install, tmp_path, global_apt, *, with_mtime=True) -> Path:
    """A patch that BORROWED ``global_apt``, stamped as v2 stamps one."""
    from auto_patch_v2.pipeline.build import borrowed_apt_dat_stamp
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    attrs = {"o4_apt_dat_borrowed": str(global_apt)}
    if with_mtime:
        attrs.update(borrowed_apt_dat_stamp(str(global_apt)))
    return _add_header_attrs(patch, **attrs)


def test_borrowed_stamp_renders_like_the_selected_apt_dat_mtime(global_apt):
    from auto_patch_v2.pipeline.build import borrowed_apt_dat_stamp
    stamp = borrowed_apt_dat_stamp(str(global_apt))
    assert stamp == {"o4_apt_dat_borrowed_mtime":
                     f"{os.path.getmtime(global_apt):.6f}"}
    # nothing borrowed, and a path that does not stat(): no key at all
    assert borrowed_apt_dat_stamp("") == {}
    assert borrowed_apt_dat_stamp(None) == {}
    assert borrowed_apt_dat_stamp(str(global_apt) + ".gone") == {}


def test_borrowed_keys_round_trip_through_read_patch_source(
        install, tmp_path):
    """The path rides RAW (XML-escaped), not percent-encoded — and comes
    back byte-identical through spaces and an apostrophe."""
    odd = tmp_path / "Pilot's Global Scenery"
    odd.mkdir()
    borrowed = _make_apt_dat(odd, "apt.dat")
    patch = _borrowed_patch(install, tmp_path, borrowed)
    header = patch.read_text(encoding="utf-8").splitlines()[1]
    assert "o4_apt_dat_borrowed='" in header and "&apos;" in header
    assert header.count("'") % 2 == 0
    meta = read_patch_source(str(patch))
    assert meta["apt_dat_borrowed"] == str(borrowed)
    assert meta["apt_dat_borrowed_mtime"] == pytest.approx(
        os.path.getmtime(borrowed), abs=1e-6)


def test_borrowed_keys_do_not_capture_the_selected_apt_dat(
        install, tmp_path, global_apt):
    """``o4_apt_dat`` / ``o4_apt_dat_mtime`` must keep NOT matching the
    longer borrowed names (and vice versa)."""
    patch = _borrowed_patch(install, tmp_path, global_apt)
    meta = read_patch_source(str(patch))
    assert meta["apt_dat"] == str(install.apt_dat)
    assert meta["apt_dat_mtime"] == pytest.approx(
        os.path.getmtime(install.apt_dat), abs=1e-6)
    assert meta["apt_dat_borrowed"] == str(global_apt)
    assert meta["apt_dat_borrowed"] != str(install.apt_dat)


def test_current_when_borrowed_apt_dat_untouched(install, tmp_path,
                                                 global_apt):
    patch = _borrowed_patch(install, tmp_path, global_apt)
    assert install.is_current(patch)


def test_stale_when_borrowed_apt_dat_touched(install, tmp_path, global_apt):
    """THE DEFECT: a Global Airports update in place left a borrowed
    patch reading current."""
    patch = _borrowed_patch(install, tmp_path, global_apt)
    assert install.is_current(patch)
    _touch_newer(global_apt)
    assert not install.is_current(patch)


def test_stale_when_borrowed_apt_dat_missing(install, tmp_path, global_apt):
    patch = _borrowed_patch(install, tmp_path, global_apt)
    global_apt.unlink()
    assert not install.is_current(patch)


def test_stale_when_borrowed_without_the_mtime_key(install, tmp_path,
                                                   global_apt):
    """A patch that borrowed but carries no mtime key rebuilds ONCE
    (fail-safe) — that is how the key is acquired."""
    patch = _borrowed_patch(install, tmp_path, global_apt, with_mtime=False)
    meta = read_patch_source(str(patch))
    assert meta["apt_dat_borrowed"] == str(global_apt)
    assert meta["apt_dat_borrowed_mtime"] is None
    assert not install.is_current(patch)


def test_empty_borrow_stamp_is_unaffected_by_a_global_update(
        install, tmp_path, global_apt):
    """NO MASS INVALIDATION (1): a patch that borrowed NOTHING carries
    ``o4_apt_dat_borrowed=''`` and never stats Global."""
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    _add_header_attrs(patch, o4_apt_dat_borrowed="")
    assert read_patch_source(str(patch))["apt_dat_borrowed"] == ""
    assert install.is_current(patch)
    _touch_newer(global_apt)
    assert install.is_current(patch)
    global_apt.unlink()
    assert install.is_current(patch)


def test_patch_without_either_borrow_key_stays_current(install, patch_file,
                                                       global_apt):
    """NO MASS INVALIDATION (2): a patch written before §44 carries
    neither key and reads exactly as before."""
    header = patch_file.read_text(encoding="utf-8").splitlines()[1]
    assert "o4_apt_dat_borrowed" not in header
    meta = read_patch_source(str(patch_file))
    assert meta["apt_dat_borrowed"] == ""
    assert meta["apt_dat_borrowed_mtime"] is None
    assert install.is_current(patch_file)
    _touch_newer(global_apt)
    assert install.is_current(patch_file)


def test_borrow_gate_parses_no_apt_dat(install, tmp_path, global_apt,
                                       monkeypatch):
    """STAT ONLY: the gate must not read the borrowed file's CONTENT (no
    Global-block parse, no coverage union)."""
    patch = _borrowed_patch(install, tmp_path, global_apt)
    real_open = open
    target = os.path.realpath(global_apt)

    def _spy(path, *a, **kw):
        assert os.path.realpath(str(path)) != target, \
            "the freshness gate opened the borrowed apt.dat"
        return real_open(path, *a, **kw)

    monkeypatch.setattr("builtins.open", _spy)
    assert install.is_current(patch)


# ──────────────────────────────────────────────────────────────────────
# The object stage's OWN rewrite of the pack DSF (2026-09-18)
#
# The v2 placement step rewrites the pack's DSF on every build, keeping
# the pack as installed beside it as ``<dsf>.anchor_bak`` (one
# ``shutil.copy2``, size + mtime preserved) and dumping THAT backup ever
# after.  Keying ``o4_dsf`` on the live file therefore stamped a derived
# artifact: TFFJ (tile +17-063, app 1.0.351) rebuilt its auto-patch on
# every single tile build while TKPK/TKPN, whose packs are not rebaked,
# reused theirs.  The identity is the BUILD'S INPUT — the pristine file,
# under the live path as key.
# ──────────────────────────────────────────────────────────────────────
def _rebake(install, payload: bytes = b"XPLNEDSF-rewritten-by-the-object-stage",
            mtime_delta: float = 120.0) -> Path:
    """Do to the pack DSF exactly what ``dsf_write.write_pack`` does.

    Backup made ONCE with ``copy2`` (never refreshed — ``write_pack``'s
    ``if not os.path.isfile(backup)``), then the live file replaced by
    the encoded edit, which lands with a NEW mtime and may differ in
    size.
    """
    import hashlib
    import json as _json
    import shutil
    backup = Path(str(install.dsf) + ".anchor_bak")
    if not backup.is_file():
        shutil.copy2(install.dsf, backup)
    install.dsf.write_bytes(payload)
    st = os.stat(install.dsf)
    os.utime(install.dsf, (st.st_atime, st.st_mtime + mtime_delta))
    # ...AND the record, which since spec §12a is what says the live file
    # is OUR OWN output.  Without it the pack is row D6 (ownership
    # unproven), and the whole point of the rule is that a build's own
    # rewrite is provable.
    from auto_patch_v2.airport import backup_state as _bs
    st = os.stat(install.dsf)
    bst = os.stat(backup)
    _bs.invalidate_memo()
    _bs.update_dsf_entry(str(install.dsf), {
        "backup": backup.name,
        "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "backup_size": bst.st_size, "backup_mtime_ns": bst.st_mtime_ns,
        "written_sha256": hashlib.sha256(install.dsf.read_bytes()).hexdigest(),
        "written_size": st.st_size, "written_mtime_ns": st.st_mtime_ns,
    })
    _bs.invalidate_memo()
    assert _json  # the record is JSON on disk beside the DSF
    return backup


def test_rebaked_pack_dsf_still_reuses_the_patch(install, patch_file):
    """THE DEFECT: first build stamps (no backup yet) → the object stage
    rewrites the DSF and leaves the backup → the gate must read CURRENT."""
    backup = _rebake(install)
    assert backup.is_file()
    assert install.dsf.read_bytes() != backup.read_bytes()
    assert install.is_current(patch_file), \
        "a rebaked pack DSF must not invalidate the patch it produced"


def test_rebake_stays_current_over_repeated_builds(install, patch_file):
    """Stable, not merely current once: three more rebakes, each with a
    fresh mtime and a different size, change nothing."""
    for n in range(3):
        _rebake(install, payload=b"rewrite" * (n + 3),
                mtime_delta=60.0 * (n + 1))
        assert install.is_current(patch_file), f"rebake {n} invalidated"


def test_patch_emitted_after_a_rebake_is_current_too(install, tmp_path):
    """The emit side uses the same function: a patch stamped while the
    live DSF already carries a rewrite is current immediately (and stays
    current through the NEXT rewrite)."""
    _rebake(install)
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    assert install.is_current(patch)
    _rebake(install, payload=b"another-rewrite", mtime_delta=900.0)
    assert install.is_current(patch)


def test_backup_absent_keys_on_the_live_dsf(install, patch_file):
    """No backup ⇒ the live file IS the input: the pre-existing
    behaviour, unchanged (an external pack edit still rebuilds)."""
    assert not Path(str(install.dsf) + ".anchor_bak").exists()
    install.dsf.write_bytes(b"externally-edited")
    assert not install.is_current(patch_file)


def test_backup_edited_rebuilds(install, patch_file):
    """The pristine file IS the watched input: touching the BACKUP (a
    genuinely different pack input) invalidates."""
    backup = _rebake(install)
    assert install.is_current(patch_file)
    backup.write_bytes(b"a-different-pack-as-installed")
    assert not install.is_current(patch_file)


def test_pack_dsf_input_identity_is_keyed_by_the_live_path(install):
    """The value: LIVE path, PRISTINE size + mtime."""
    live = str(install.dsf)
    before = provenance.pack_dsf_input_identity(live)
    backup = _rebake(install)
    after = provenance.pack_dsf_input_identity(live)
    assert before == after, "copy2 preserves size+mtime, so the value holds"
    st = os.stat(backup)
    assert after.endswith(f"|{st.st_size}|{st.st_mtime:.6f}")
    assert provenance._quote(live) in after
    assert ".anchor_bak" not in after
    # and it is NOT the live file's identity any more
    assert after != provenance._identity(live)


def test_pack_dsf_input_identity_missing_file(install, tmp_path):
    assert provenance.pack_dsf_input_identity(None) == "none"
    gone = str(tmp_path / "nope.dsf")
    assert provenance.pack_dsf_input_identity(gone).endswith("|missing")


def test_replaced_pack_rebuilds_through_the_apt_dat_stamp(install,
                                                          patch_file):
    """A genuinely UPDATED pack: the user drops in a new version, so its
    apt.dat moves too — input 1 catches it (exact mtime)."""
    _rebake(install)
    assert install.is_current(patch_file)
    install.dsf.write_bytes(b"a-brand-new-pack-version")
    _touch_newer(install.apt_dat)
    assert not install.is_current(patch_file)


def test_a_replaced_dsf_rebuilds_once(install, patch_file):
    """THE FLIPPED TWIN (spec §12a (3) row 9; it was
    ``test_a_replaced_dsf_alone_is_invisible_upstream_defect``).

    ``dsf_write.write_pack`` used to create ``<dsf>.anchor_bak`` once and
    never re-check it against the pack, so a pack DSF replaced IN PLACE
    under a stale backup was not read by the BUILD either — it dumped the
    old backup and wrote it back over the user's new file.  Now
    ``backup_state.classify_dsf`` is the one rule and
    ``pristine_dsf_path`` returns its ``read_path``: the replaced file IS
    the input, so the gate says REBUILD — exactly once, because the build
    that rebuilds adopts the user's file (``copy2`` onto the backup keeps
    its size+mtime, so the next gate reads current).
    """
    import shutil

    from auto_patch_v2.airport import backup_state as _bs
    _rebake(install)
    assert install.is_current(patch_file)

    install.dsf.write_bytes(b"a-new-pack-DSF-under-a-stale-backup")
    _bs.invalidate_memo()
    v = _bs.classify_dsf(str(install.dsf))
    assert v.state is _bs.State.REPLACED
    assert not install.is_current(patch_file), \
        "the user's new DSF is the build's input, and the patch predates it"

    # the rebuilding build adopts it, and the gate is current again
    superseded = _bs.adopt(v)
    assert os.path.isfile(superseded)
    patch2 = install.emit_patch(Path(str(patch_file)))
    _bs.invalidate_memo()
    assert install.is_current(patch2)
    assert shutil  # the adoption is a rename plus a copy2, nothing deleted


# ──────────────────────────────────────────────────────────────────────
# WHY a patch rebuilt — one line, at verbosity 1
# ──────────────────────────────────────────────────────────────────────
def _reason_lines(monkeypatch) -> list:
    """The lines the gate prints at level 0 or 1, by either print."""
    seen: list[str] = []

    def _print(level, *args):
        if level <= 1:
            seen.append(" ".join(str(a) for a in args))

    monkeypatch.setattr(driver.UI, "vprint", _print)
    monkeypatch.setattr(driver.UI, "lvprint", _print)
    return seen


def test_rebuild_reason_prints_when_the_driver_has_silenced_the_tile(
        install, patch_file, monkeypatch, capsys):
    """#607: the tile driver runs its airport loop at
    ``config.LOG_VERBOSITY`` (0), so the reason — a ``vprint(1)`` — never
    reached the app's log.  It prints at the level the reuse line does."""
    monkeypatch.setattr(driver.UI, "verbosity", 0)
    monkeypatch.setattr(driver.UI, "log", False)
    _touch_newer(install.cifp)
    assert not install.is_current(patch_file)
    out = capsys.readouterr().out
    assert out.count("Auto-patch: KFAKE rebuilding — o4_cifp changed.") == 1


def test_a_forced_rebuild_says_so(install, patch_file, monkeypatch):
    seen = _reason_lines(monkeypatch)
    monkeypatch.setenv("O4_AUTO_PATCH_REBUILD", "1")
    assert not install.is_current(patch_file)
    assert len(seen) == 1 and "O4_AUTO_PATCH_REBUILD=1" in seen[0], seen


def test_a_first_build_gives_no_rebuild_reason(install, tmp_path,
                                               monkeypatch):
    seen = _reason_lines(monkeypatch)
    assert not install.is_current(tmp_path / "KNONE_auto.patch.osm")
    assert seen == []


def test_rebuild_reason_names_the_stamp_key(install, patch_file,
                                                monkeypatch):
    seen = _reason_lines(monkeypatch)
    _touch_newer(install.cifp)
    assert not install.is_current(patch_file)
    assert len(seen) == 1, seen
    assert "KFAKE" in seen[0] and "o4_cifp" in seen[0]


def test_rebuild_reason_names_the_apt_dat_input(install, patch_file,
                                                monkeypatch):
    seen = _reason_lines(monkeypatch)
    _touch_newer(install.apt_dat)
    assert not install.is_current(patch_file)
    assert len(seen) == 1, seen
    assert "o4_apt_dat_mtime" in seen[0]


def test_rebuild_reason_dumps_no_paths(install, patch_file, monkeypatch):
    """One short line per airport: stamp keys only — the old/new values
    (which carry every DSF path) stay at verbosity 2."""
    seen = _reason_lines(monkeypatch)
    _rebake(install)
    Path(str(install.dsf) + ".anchor_bak").write_bytes(b"changed-pack")
    assert not install.is_current(patch_file)
    assert len(seen) == 1, seen
    assert str(install.dsf) not in seen[0]
    assert "o4_dsf" in seen[0]


def test_a_current_patch_prints_nothing(install, patch_file, monkeypatch):
    seen = _reason_lines(monkeypatch)
    assert install.is_current(patch_file)
    assert seen == []


def test_other_recorded_shifts_rebuild_the_patch(install, tmp_path, monkeypatch):
    """Owner 2026-12-20: a patch of a pack that ships its authored ground
    carries the digest of the shifts it was built on; the airport built again
    on others (another tile's build recorded them) rebuilds it."""
    from auto_patch_v2.airport import authored_ground as _ag
    patch = install.emit_patch(tmp_path / "KFAKE_auto.patch.osm")
    folder = tmp_path / "mod" / os.path.basename(os.path.dirname(os.path.dirname(
        read_patch_source(str(patch))["apt_dat"])))
    folder.mkdir(parents=True)
    monkeypatch.setattr(driver.FNAMES, "airport_mod_cache_root", lambda: str(tmp_path / "mod"))
    record = folder / _ag.SHIFT_RECORD.format("KFAKE")
    record.write_text('{"shifts": {"1": -0.5, "2": 0.25}}', encoding="utf-8", newline="\n")
    text = patch.read_text(encoding="utf-8")
    stamp = _ag.shift_digest({2: 0.25, 1: -0.5})
    patch.write_text(text.replace(" o4_osm=", f" o4_authored_shift='{stamp}' o4_osm=", 1),
                     encoding="utf-8", newline="")
    assert read_patch_source(str(patch))["authored_shift"] == stamp
    assert install.is_current(patch)
    record.write_text('{"shifts": {"1": -0.5, "2": 0.3}}', encoding="utf-8", newline="\n")
    seen = _reason_lines(monkeypatch)
    assert not install.is_current(patch)
    assert len(seen) == 1 and "o4_authored_shift changed" in seen[0], seen
