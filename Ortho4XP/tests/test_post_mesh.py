"""Post-mesh DSF object re-anchor stage — workstream W7 of the DSF
object integration (``docs/dsf_object_integration_spec.md`` section
4-W7, as amended by A4/A5/A13).

Everything is hermetic under ``tmp_path``: a fake tile is a
``types.SimpleNamespace``, the scenery pack and its ``.dsf`` are
synthetic (harness pattern (b) from ``tests/test_dsf_buildings.py`` —
fake ``.dsf`` plus a pre-seeded, mtime-backdated ``.dsf.text`` and a
monkeypatched ``_dsftool_path``), and the mesh is a small hand-written
two-triangle plane in the exact ``O4_Mesh_Utils.write_mesh_file`` format
(see ``tests/test_mesh_sampler.py``'s fixture).  No real X-Plane packs
or meshes are ever touched.

The synthetic terrain is a plane whose elevation depends only on the
longitude, so the expected per-structure offset is computable in closed
form: ``delta = (centroid_longitude - anchor_longitude) * SLOPE``.
"""

from __future__ import annotations

import json
import os
import sys
import types

import pytest

import O4_File_Names as FNAMES
import O4_Mesh_Utils
from auto_patch import driver
from auto_patch import dsf_reader as D
from auto_patch import post_mesh

TILE_LATITUDE = 35
TILE_LONGITUDE = -81
TILE_NAME = "+35-081"

ANCHOR_LATITUDE = 35.21
ANCHOR_LONGITUDE = -80.93

# A 10 x 10 metre slab whose geometry sits 30..40 m east and south of
# its anchor (solid reach ~56.6 m, past the 25 m detector floor), at
# authored y = 0 — the offset-geometry case Phase 2 exists for.
OFFSET_SLAB_OBJECT = "\n".join([
    "A",
    "800",
    "OBJ",
    "",
    "POINT_COUNTS 4 0 0 6",
    "VT 30.000000 0.000000 30.000000 0.0 1.0 0.0 0.0 0.0",
    "VT 40.000000 0.000000 30.000000 0.0 1.0 0.0 0.0 0.0",
    "VT 40.000000 0.000000 40.000000 0.0 1.0 0.0 0.0 0.0",
    "VT 30.000000 0.000000 40.000000 0.0 1.0 0.0 0.0 0.0",
    "IDX10 0 1 2 0 2 3",
    "TRIS 0 6",
]) + "\n"

def _make_pack(base_directory, pack_name: str, dsf_body: str,
               objects_by_resource: dict) -> tuple[str, str]:
    """Harness pattern (b): fake ``.dsf`` + pre-seeded, backdated
    ``.dsf.text`` under ``<pack>/Earth nav data/<group>/``, plus the
    pack's ``.obj`` files.  Returns ``(dsf_path, pack_root)``."""
    pack_root = base_directory / pack_name
    dsf_directory = pack_root / "Earth nav data" / "+30-090"
    dsf_directory.mkdir(parents=True)
    dsf = dsf_directory / (TILE_NAME + ".dsf")
    dsf.write_text("binary-placeholder", encoding="utf-8", newline="")
    text = dsf_directory / (TILE_NAME + ".dsf.text")
    text.write_text(dsf_body, encoding="utf-8", newline="")
    now = os.path.getmtime(text)
    os.utime(dsf, (now - 10, now - 10))
    for resource_path, content in objects_by_resource.items():
        physical = pack_root.joinpath(*resource_path.split("/"))
        physical.parent.mkdir(parents=True, exist_ok=True)
        physical.write_text(content, encoding="utf-8", newline="")
    return str(dsf), str(pack_root)


SINGLE_PLACEMENT_DSF_BODY = "\n".join([
    "OBJECT_DEF objects/offset_bake.obj",
    f"OBJECT 0 {ANCHOR_LONGITUDE:.9f} {ANCHOR_LATITUDE:.9f} 0.000000",
]) + "\n"

class Harness:
    pass


@pytest.fixture(autouse=True)
def sandbox_ortho4xp_data_root(tmp_path, monkeypatch):
    """The partition sidecar cache lands under the Ortho4XP data root
    (``Airport_mod_cache/<pack>/``), which in a source checkout resolves
    to the current working directory — without this pin the tests here
    would write ``Airport_mod_cache/`` into the repository (same sandbox
    as test_dsf_object_buildings.py)."""
    monkeypatch.setenv(
        "ORTHO4XP_DATA_ROOT", str(tmp_path / "o4_data_root"))


# ── flag gating and worklist presence ────────────────────────────────


# ── the end-to-end bake ──────────────────────────────────────────────


# ── the reseat threshold, end to end ─────────────────────────────────


# ── partition sidecar cache (Airport_mod_cache/<pack>/) ─────────────


# ── multi-ground-cluster foot pads (sidecar) ─────────────────────────


# ── invariant I-4 (enforced at Phase 2 discovery, amendment A13) ─────

# ── worklist staleness (amendment A5: identification only) ───────────


# ── per-airport failure containment ──────────────────────────────────


# ── the command line (tools/reanchor_dsf_objects.py) — RETIRED ───────
# Four CLI twins stood here (dry run, apply/check/restore, worklist
# mode).  ``tools/reanchor_dsf_objects.py`` was DELETED with the seat
# (owner RULINGS 2026-09-12s, spec §8): it was the hand entry into v1's
# vertex re-bake, a refuted mechanism.  ``post_mesh``'s own library twins
# above are untouched.


# ── the driver's worklist writer (amendment A5) ──────────────────────

def test_driver_worklist_write_is_atomic_and_versioned(tmp_path):
    patch_directory = str(tmp_path / "Patches" / TILE_NAME)
    entries = [{
        "icao": "KTST",
        "dsf_path": "/somewhere/+35-081.dsf",
        "dsf_mtime": 1.0,
        "pack_root": "/somewhere",
        "xplane_root": "/xplane",
    }]
    driver._write_object_anchor_worklist(
        patch_directory, TILE_LATITUDE, TILE_LONGITUDE, entries,
        "/xplane")
    worklist_path = os.path.join(
        patch_directory, post_mesh.OBJECT_ANCHOR_WORKLIST_FILENAME)
    with open(worklist_path, encoding="utf-8") as handle:
        payload = json.load(handle)
    assert payload["version"] == post_mesh.OBJECT_ANCHOR_WORKLIST_VERSION
    assert payload["tile"] == TILE_NAME
    assert payload["xplane_root"] == "/xplane"
    assert payload["airports"] == entries
    # The atomic-write temporary never survives.
    assert not os.path.exists(worklist_path + ".tmp")


def test_driver_worklist_refreshes_to_empty_but_never_creates_empty(
        tmp_path):
    patch_directory = str(tmp_path / "Patches" / TILE_NAME)
    worklist_path = os.path.join(
        patch_directory, post_mesh.OBJECT_ANCHOR_WORKLIST_FILENAME)

    # No entries and no existing file: nothing is created.
    driver._write_object_anchor_worklist(
        patch_directory, TILE_LATITUDE, TILE_LONGITUDE, [], None)
    assert not os.path.exists(worklist_path)

    # Entries, then none: the stale file is refreshed to empty rather
    # than left lying about airports that no longer resolve.
    entries = [{
        "icao": "KTST",
        "dsf_path": "/somewhere/+35-081.dsf",
        "dsf_mtime": 1.0,
        "pack_root": "/somewhere",
        "xplane_root": "/xplane",
    }]
    driver._write_object_anchor_worklist(
        patch_directory, TILE_LATITUDE, TILE_LONGITUDE, entries,
        "/xplane")
    driver._write_object_anchor_worklist(
        patch_directory, TILE_LATITUDE, TILE_LONGITUDE, [], None)
    with open(worklist_path, encoding="utf-8") as handle:
        assert json.load(handle)["airports"] == []


def test_the_worklist_path_is_where_the_driver_wrote_it(
        tmp_path, monkeypatch):
    """``object_anchor_worklist_path`` is how ``engine_v2.
    rebake_after_mesh`` finds the tile's patch directory (its rebake
    plans live beside the worklist).  It must name the file the driver
    writes — and floor a fractional or negative tile corner the way
    ``FNAMES.patch_dir`` is keyed (RULINGS 2026-10-04j "coverage owed":
    production-reached, and every suite that named it stubbed it)."""
    monkeypatch.setattr(FNAMES, "Patch_dir", str(tmp_path / "Patches"))
    tile = types.SimpleNamespace(lat=TILE_LATITUDE, lon=TILE_LONGITUDE)
    path = post_mesh.object_anchor_worklist_path(tile)
    patch_directory = FNAMES.patch_dir(TILE_LATITUDE, TILE_LONGITUDE)
    assert path == os.path.join(
        patch_directory, post_mesh.OBJECT_ANCHOR_WORKLIST_FILENAME)
    assert not os.path.exists(path)          # pure path construction
    driver._write_object_anchor_worklist(
        patch_directory, TILE_LATITUDE, TILE_LONGITUDE,
        [{"icao": "KTST"}], "/xplane")
    with open(path, encoding="utf-8") as handle:
        assert json.load(handle)["airports"] == [{"icao": "KTST"}]
    inside = types.SimpleNamespace(lat=TILE_LATITUDE + 0.4,
                                   lon=TILE_LONGITUDE + 0.9)
    assert post_mesh.object_anchor_worklist_path(inside) == path


@pytest.mark.parametrize("pack_root, protected", [
    ("/XP/Custom Scenery/KCLT pack", False),
    ("/XP/Global Scenery/Global Airports", True),
    ("/XP/Resources/default scenery/airport scenery", True),
    ("/XP/Custom Scenery/Resources of KCLT", False),   # a NAME, not a component
    ("/XP/Custom Scenery/pack/../../Global Scenery/x", True),
])
def test_only_base_simulator_roots_are_protected(pack_root, protected):
    """``rebake_after_mesh`` never places into the base simulator: any
    ``Global Scenery`` / ``Resources`` path COMPONENT (amendment A15)."""
    assert post_mesh._is_protected_scenery_root(
        pack_root.replace("/", os.sep)) is protected


# ── the driver's per-(airport, pack) entry builder (amendment A22) ───
#
# Field case LSGL 2026-07-23: the custom pack's apt.dat lost the quality
# contest to Global Airports, so the single apt.dat-derived worklist
# entry pointed at the Global Airports DSF (A15-skipped) and the custom
# pack's objects were never re-seated.  Object discovery must enumerate
# packs independently of the apt.dat contest.

APT_DAT_STUB = "I\n1100 Version\n99\n"

# A DSF that defines an object resource but places none — the apt.dat
# winner's DSF in the two-pack scenario.
NO_PLACEMENT_DSF_BODY = "OBJECT_DEF objects/unused.obj\n"

# A placement ~45 km east of the airport — inside the tile, far outside
# the DSF_OBJECT_WORKLIST_BBOX_MARGIN_M bbox.
FAR_PLACEMENT_DSF_BODY = "\n".join([
    "OBJECT_DEF objects/far.obj",
    f"OBJECT 0 {ANCHOR_LONGITUDE + 0.5:.9f} {ANCHOR_LATITUDE:.9f} 0.0",
]) + "\n"


def _make_airport_pack(custom_scenery, pack_name, dsf_body,
                       objects_by_resource):
    """``_make_pack`` plus the ``Earth nav data/apt.dat`` marker that
    makes the directory an airport pack for the worklist scan."""
    dsf_path, pack_root = _make_pack(
        custom_scenery, pack_name, dsf_body, objects_by_resource)
    with open(os.path.join(pack_root, "Earth nav data", "apt.dat"),
              "w", encoding="utf-8", newline="") as handle:
        handle.write(APT_DAT_STUB)
    return dsf_path, pack_root


def _write_scenery_packs_ini(custom_scenery, enabled=(), disabled=()):
    lines = [f"SCENERY_PACK Custom Scenery/{name}/" for name in enabled]
    lines += [f"SCENERY_PACK_DISABLED Custom Scenery/{name}/"
              for name in disabled]
    (custom_scenery / "scenery_packs.ini").write_text(
        "I\n1000 Version\nSCENERY\n\n" + "\n".join(lines) + "\n", encoding="utf-8", newline="")


def _worklist_entries(icao, xp_root, seen=None, scan_cache=None):
    runways = {"RW16": {"lat": ANCHOR_LATITUDE, "lon": ANCHOR_LONGITUDE}}
    return driver._object_anchor_worklist_entries(
        icao, str(xp_root), runways, TILE_LATITUDE, TILE_LONGITUDE,
        set() if seen is None else seen, scan_cache)


@pytest.fixture()
def scan_xplane_root(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "_dsftool_path", lambda: "/bin/true")
    xp_root = tmp_path / "XPlane"
    custom_scenery = xp_root / "Custom Scenery"
    custom_scenery.mkdir(parents=True)
    return xp_root, custom_scenery


def test_worklist_entries_cover_object_packs_beyond_apt_dat_winner(
        scan_xplane_root, monkeypatch):
    """apt.dat winner in pack A, placements in pack B → both entries
    present, B tagged as a pack-scan discovery."""
    from auto_patch import build_support

    xp_root, custom_scenery = scan_xplane_root
    dsf_a, pack_a = _make_airport_pack(
        custom_scenery, "Pack A", NO_PLACEMENT_DSF_BODY, {})
    dsf_b, pack_b = _make_airport_pack(
        custom_scenery, "Pack B", SINGLE_PLACEMENT_DSF_BODY,
        {"objects/offset_bake.obj": OFFSET_SLAB_OBJECT})
    _write_scenery_packs_ini(
        custom_scenery, enabled=["Pack A", "Pack B"])
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda root, icao: os.path.join(
            pack_a, "Earth nav data", "apt.dat"))

    entries = _worklist_entries("LSTS", xp_root)

    assert [(e["dsf_path"], e["source"]) for e in entries] == [
        (dsf_a, "apt_dat"), (dsf_b, "pack_scan")]
    assert entries[1]["pack_root"] == pack_b
    assert all(e["icao"] == "LSTS" for e in entries)
    assert entries[1]["dsf_mtime"] == os.path.getmtime(dsf_b)


def test_worklist_scan_skips_disabled_far_and_global_airports(
        scan_xplane_root, monkeypatch):
    from auto_patch import build_support

    xp_root, custom_scenery = scan_xplane_root
    _make_airport_pack(
        custom_scenery, "Disabled Pack", SINGLE_PLACEMENT_DSF_BODY, {})
    _make_airport_pack(
        custom_scenery, "Far Pack", FAR_PLACEMENT_DSF_BODY, {})
    _make_airport_pack(
        custom_scenery, "Global Airports", SINGLE_PLACEMENT_DSF_BODY, {})
    _write_scenery_packs_ini(
        custom_scenery, enabled=["Far Pack", "Global Airports"],
        disabled=["Disabled Pack"])
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda root, icao: None)

    assert _worklist_entries("LSTS", xp_root) == []


def test_worklist_entries_dedupe_winner_pack_and_repeat_airports(
        scan_xplane_root, monkeypatch):
    """The apt.dat winner's DSF is never queued twice by the scan, and a
    second AIRPORT now queues it once for itself (round-4 spec R2: the
    entry key is (airport, DSF), and Phase 2 partitions the cell's
    placements between the two by containment).  The tile-wide dedup
    this replaced gave a shared cell whole to whichever airport sorted
    first — measured on +25+051, OTBD owned all of OTHH's pack."""
    from auto_patch import build_support

    xp_root, custom_scenery = scan_xplane_root
    _dsf_b, pack_b = _make_airport_pack(
        custom_scenery, "Pack B", SINGLE_PLACEMENT_DSF_BODY,
        {"objects/offset_bake.obj": OFFSET_SLAB_OBJECT})
    _write_scenery_packs_ini(custom_scenery, enabled=["Pack B"])
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda root, icao: os.path.join(
            pack_b, "Earth nav data", "apt.dat"))

    seen = set()
    first = _worklist_entries("LSTS", xp_root, seen)
    assert [e["source"] for e in first] == ["apt_dat"]

    second = _worklist_entries("LSTT", xp_root, seen)
    assert [e["icao"] for e in second] == ["LSTT"]
    assert [e["source"] for e in second] == ["apt_dat"]
    assert first[0]["dsf_path"] == second[0]["dsf_path"]
    # Still deduped WITHIN an airport: asking twice adds nothing.
    assert _worklist_entries("LSTT", xp_root, seen) == []


def test_worklist_scan_enumerates_packs_once_per_tile(
        scan_xplane_root, monkeypatch):
    """The pack enumeration and positions reads are airport-invariant;
    with the tile-wide scan cache a second airport must not re-list
    Custom Scenery (optimization review 2026-07-24)."""
    from auto_patch import build_support

    xp_root, custom_scenery = scan_xplane_root
    _make_airport_pack(
        custom_scenery, "Pack B", SINGLE_PLACEMENT_DSF_BODY,
        {"objects/offset_bake.obj": OFFSET_SLAB_OBJECT})
    _write_scenery_packs_ini(custom_scenery, enabled=["Pack B"])
    monkeypatch.setattr(
        build_support, "_pick_best_apt_dat_against_osm",
        lambda root, icao: None)
    enumerations = []
    real_enumerate = driver._enabled_airport_pack_tile_dsfs
    monkeypatch.setattr(
        driver, "_enabled_airport_pack_tile_dsfs",
        lambda *args: (enumerations.append(args)
                       or real_enumerate(*args)))

    seen: set = set()
    scan_cache: dict = {}
    first = _worklist_entries("LSTS", xp_root, seen, scan_cache)
    second = _worklist_entries("LSTT", xp_root, seen, scan_cache)

    assert [entry["source"] for entry in first] == ["pack_scan"]
    # Round-4 spec R2: the second airport gets its OWN entry for the
    # same pack; what stays once per tile is the ENUMERATION.
    assert [entry["source"] for entry in second] == ["pack_scan"]
    assert [entry["icao"] for entry in second] == ["LSTT"]
    assert len(enumerations) == 1


def test_object_positions_sidecar_serves_repeat_reads(
        tmp_path, monkeypatch):
    """The positions sidecar answers a repeat scan without the text
    dump: after the first read, the (migrated) ``.dsf.text`` can vanish
    and the in-process line cache be cleared, and the positions still
    come back."""
    monkeypatch.setattr(D, "_dsftool_path", lambda: "/bin/true")
    dsf_path, pack_root = _make_pack(
        tmp_path, "Pack S", SINGLE_PLACEMENT_DSF_BODY, {})

    first = D.read_dsf_object_placement_positions(dsf_path, pack_root)
    assert first is not None and len(first) == 1
    assert first[0][0] == pytest.approx(ANCHOR_LONGITUDE)
    assert first[0][1] == pytest.approx(ANCHOR_LATITUDE)

    # The pre-seeded in-pack dump was migrated to the data-root cache
    # on first read (ruling 2026-07-15); remove the migrated copy too,
    # so only the sidecar can answer.
    assert not os.path.isfile(dsf_path + ".text")
    migrated = D._default_pack_text_cache_path(
        D.airport_mod_cache_dir(pack_root), dsf_path)
    os.remove(migrated)
    monkeypatch.setattr(D, "_DSF_LINES_CACHE", {})
    assert D.read_dsf_object_placement_positions(
        dsf_path, pack_root) == first


# ── text dumps never litter scenery packs (ruling 2026-07-15) ────────

def test_fresh_in_pack_text_dump_is_migrated_on_sight(
        tmp_path, monkeypatch):
    monkeypatch.setattr(D, "_dsftool_path", lambda: "/bin/true")
    dsf_path, pack_root = _make_pack(
        tmp_path, "Pack M", SINGLE_PLACEMENT_DSF_BODY, {})

    lines = D._load_dsf_text(dsf_path)

    assert lines and "OBJECT_DEF" in lines[0]
    assert not os.path.isfile(dsf_path + ".text")
    migrated = D._default_pack_text_cache_path(
        D.airport_mod_cache_dir(pack_root), dsf_path)
    assert os.path.isfile(migrated)


def test_stale_in_pack_text_dump_is_removed_and_redumped_to_data_root(
        tmp_path, monkeypatch):
    """A stale legacy in-pack dump is deleted; the fresh dump lands in
    the data-root cache — the scenery pack stays clean."""
    dsf_path, pack_root = _make_pack(
        tmp_path, "Pack N", SINGLE_PLACEMENT_DSF_BODY, {})
    # Invert the harness mtimes: DSF newer than its pre-seeded text.
    now = os.path.getmtime(dsf_path)
    os.utime(dsf_path + ".text", (now - 20, now - 20))
    # A DSFTool stand-in that actually writes the requested dump.
    # A Python stub behind a shebang (POSIX) or a .cmd shim (Windows cannot
    # exec a shell script, WinError 193 — #92).
    stub_py = tmp_path / "dsftool_stub.py"
    stub_py.write_text("import sys\n"
                       "open(sys.argv[3], 'w', newline='').write("
                       "'OBJECT_DEF objects/x.obj\\n')\n",
                       encoding="utf-8", newline="")
    if sys.platform == "win32":
        stub = tmp_path / "dsftool_stub.cmd"
        stub.write_text(f'@"{sys.executable}" "{stub_py}" %*\r\n',
                        encoding="utf-8", newline="")
    else:
        stub = tmp_path / "dsftool_stub"
        stub.write_text(f"#!{sys.executable}\n" + stub_py.read_text(encoding="utf-8"),
                        encoding="utf-8", newline="")
        stub.chmod(0o755)
    monkeypatch.setattr(D, "_dsftool_path", lambda: str(stub))

    text_path = D.ensure_dsf_text_path(dsf_path)

    assert not os.path.isfile(dsf_path + ".text")
    assert text_path == D._default_pack_text_cache_path(
        D.airport_mod_cache_dir(pack_root), dsf_path)
    with open(text_path, encoding="utf-8") as handle:
        assert handle.read() == "OBJECT_DEF objects/x.obj\n"


def test_bare_dsf_outside_a_pack_keeps_legacy_alongside_cache(
        tmp_path, monkeypatch):
    """No ``Earth nav data`` component → no pack to keep clean: the
    dump still lands next to the DSF (probe/fixture behaviour)."""
    dsf_path = tmp_path / "fake.dsf"
    dsf_path.write_text("binary-placeholder", encoding="utf-8", newline="")
    text = tmp_path / "fake.dsf.text"
    text.write_text(SINGLE_PLACEMENT_DSF_BODY, encoding="utf-8", newline="")
    now = os.path.getmtime(text)
    os.utime(dsf_path, (now - 10, now - 10))
    monkeypatch.setattr(D, "_dsftool_path", lambda: "/bin/true")

    assert D.ensure_dsf_text_path(str(dsf_path)) == str(text)
    assert text.is_file()


# ── the O4_Mesh_Utils hook (amendment A4) ────────────────────────────

def test_mesh_hook_swallows_exceptions(monkeypatch):
    """``build_mesh``'s tail (and ``sort_mesh``'s) calls the shared
    guard ``_auto_patch_post_mesh_rebake``; a raising re-seat must never
    propagate out of it.  The re-seat is v2's ``rebake_after_mesh`` (v1
    retired, RULINGS 2026-09-13au — the guard no longer dispatches to
    ``post_mesh_v1.rebake_dsf_objects``)."""
    from auto_patch import object_stage

    def exploding_rebake(tile):
        raise RuntimeError("synthetic post-mesh failure")

    monkeypatch.setattr(object_stage, "rebake_after_mesh", exploding_rebake)
    messages = []
    monkeypatch.setattr(
        O4_Mesh_Utils.UI, "vprint",
        lambda level, *message_parts: messages.append(
            " ".join(str(part) for part in message_parts)))

    tile = types.SimpleNamespace(lat=35, lon=-81, build_dir="/nonexistent")
    O4_Mesh_Utils._auto_patch_post_mesh_rebake(tile)  # must not raise

    assert any("re-anchor failed" in message for message in messages)


def test_mesh_hook_is_wired_into_build_mesh_and_sort_mesh():
    """The guard must be CALLED from both tails (amendment A4).  Source
    inspection keeps this hermetic — running a real mesh build is out of
    the question."""
    import inspect

    build_mesh_source = inspect.getsource(O4_Mesh_Utils.build_mesh)
    sort_mesh_source = inspect.getsource(O4_Mesh_Utils.sort_mesh)
    assert "_auto_patch_post_mesh_rebake(tile)" in build_mesh_source
    assert "_auto_patch_post_mesh_rebake(tile)" in sort_mesh_source


# ---------------------------------------------------------------------------
# amendment A15: base/global scenery and library-resolved resources are
# never rebaked (found live: Global Airports static airliners pass the
# reach floor, and only an unwritable directory stopped a base-sim write)
# ---------------------------------------------------------------------------

# ── Phase 2 short-circuit (O4_REANCHOR_SHORT_CIRCUIT) ────────────────
#
# The re-anchor re-derived every structure on every mesh build (10,607
# structures, ~811 s of hook wall at +30+031, profile 2026-07-26) even
# when nothing had changed.  The pack's provenance sidecar now carries a
# fingerprint of EVERY input the decision reads; a run whose fingerprint
# still matches is skipped.  These tests pin the hit case and each miss
# case — the whole value of the short-circuit is that it misses whenever
# it possibly could matter.


# ── object_rebake run-record unit cases (synthetic sidecar) ──────────
