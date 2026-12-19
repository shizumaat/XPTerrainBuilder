"""One edited patch and one custom-patch use choice per airport (owner
RULINGS 2026-12-08h, #2409): a straddling airport edited on either tile is
built from the same edited patch on both tiles (same manual set, same
patch bytes); older per-tile files are read newest-first and set aside,
never deleted, at the next save; the choice of how a custom patch is used
is kept once, in the home tile's folder."""
from __future__ import annotations

import hashlib
import os
import time
from types import SimpleNamespace as NS

import O4_Bank_Annulus as BANK
import O4_Custom_Patch_Use as CU
import O4_Custom_Patches as CUSTOM
import O4_File_Names as FNAMES
import O4_Step_Reuse as REUSE
import pytest
from o4_engine import airport_home as AH
from o4_engine import patch_commands as PC
from o4_engine import patch_file as PF
from tile_bundle import inputs as TB

_A, _B = (48, 2), (49, 2)          # the home (reference point) and the other tile
_ICAO = "ZZZZ"


def _auto(directory, icao=_ICAO, tiles="48,2;49,2", name=None):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name or FNAMES.auto_patch_name(icao))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"""<?xml version='1.0' encoding='UTF-8'?>
<osm version='0.6' generator='auto_patch_v2' o4_icao='{icao}' o4_dsf_tiles='{tiles}'>
  <node id='-1' lat='48.99' lon='2.5'><tag k='alt_abs' v='100.0' /></node>
  <node id='-2' lat='49.01' lon='2.5'><tag k='alt_abs' v='101.0' /></node>
  <node id='-3' lat='49.01' lon='2.51' />
  <way id='-10'><nd ref='-1' /><nd ref='-2' /><nd ref='-3' /><nd ref='-1' />
    <tag k='aeroway' v='apron' /></way>
</osm>
""")
    return path


@pytest.fixture
def straddler(tmp_path, monkeypatch):
    monkeypatch.setattr(FNAMES, "Patch_dir", str(tmp_path / "Patches"))
    monkeypatch.setattr(AH, "airport_tiles", lambda icao, lat, lon: [_A, _B])
    for t in (_A, _B):
        _auto(FNAMES.patch_dir(*t))
    return tmp_path


def _built_from(tile):
    """What a build of ``tile`` reads of the airport's patch: the selection's
    manual set, the edited patch it applies, its digest, the bank annulus
    read and the vector step's reuse inputs."""
    folder = FNAMES.patch_dir(*tile)
    path = CU.edited_patches(folder).get(_ICAO)
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    t = NS(lat=tile[0], lon=tile[1], auto_patch="All", auto_patch_selection=())
    return {"manual": FNAMES.manual_patch_icaos_in(folder), "path": path,
            "digest": digest, "reads": [p for p in BANK.patch_paths_read(t) if "_edited" in p],
            "reuse": path in REUSE._patch_files(t)}


def _save(tile, base):
    doc = PC.patch_load(FNAMES.short_latlon(*tile), _ICAO, staleness=False) if base is None \
        else None
    path = base or doc["path"]
    d = PF.read_patch(path)
    return PC.patch_save(FNAMES.short_latlon(*tile), _ICAO, path, d.nodes, d.ways)


@pytest.mark.parametrize("opened", [_A, _B])
def test_a_straddler_edited_on_either_tile_builds_one_patch_on_both(straddler, opened):
    saved = _save(opened, None)
    assert saved["path"] == os.path.join(FNAMES.patch_dir(*_A), FNAMES.edited_patch_name(_ICAO))
    a, b = _built_from(_A), _built_from(_B)
    assert a == b and a["manual"] == {_ICAO} and a["reads"] == [saved["path"]] and a["reuse"]
    assert CU.patch_tiles(saved["path"]) == {_A, _B}
    assert [x["icao"] for x in PC.patch_list("+49+002")["airports"]] == [_ICAO]
    assert PC.patch_load("+49+002", _ICAO, staleness=False)["source"] == "manual"
    again = _save(_B, None)                       # reopened on the other tile: same file
    assert again["path"] == saved["path"] and "set_aside" not in again


def test_a_neighbours_edited_patch_of_another_airport_is_not_this_tiles(straddler):
    _auto(FNAMES.patch_dir(*_A), "YYYY", tiles="48,2", name=FNAMES.edited_patch_name("YYYY"))
    assert "YYYY" in CU.edited_patches(FNAMES.patch_dir(*_A))
    assert "YYYY" not in CU.edited_patches(FNAMES.patch_dir(*_B))
    assert "YYYY" not in FNAMES.manual_patch_icaos_in(FNAMES.patch_dir(*_B))


def test_older_per_tile_edits_newest_wins_then_the_save_sets_the_other_aside(straddler):
    old = _auto(FNAMES.patch_dir(*_A), name=FNAMES.edited_patch_name(_ICAO))
    new = _auto(FNAMES.patch_dir(*_B), name=FNAMES.edited_patch_name(_ICAO))
    now = time.time()
    os.utime(old, (now - 60, now - 60))
    assert _built_from(_A)["path"] == _built_from(_B)["path"] == new
    said = CU.edited_patch_conflicts(FNAMES.patch_dir(*_A))
    assert len(said) == 1 and old in said[0] and new in said[0]
    saved = _save(_A, new)                        # the newer one, saved: kept at home
    assert saved["path"] == old and saved["set_aside"] == [new + ".disabled"]
    assert os.path.isfile(new + ".disabled") and not os.path.exists(new)
    assert CU.edited_patch_conflicts(FNAMES.patch_dir(*_B)) == []
    reverted = PC.patch_revert("+49+002", _ICAO)
    assert reverted["disabled_path"] == old + ".disabled"
    assert CU.edited_patches(FNAMES.patch_dir(*_B)) == {}


def test_the_editor_stamp_is_never_rekeyed_as_a_recorded_stamp():
    raw = [("version", "'", "0.6"), ("o4_dsf_tiles", "'", "48,2"),
           ("o4_airport_tiles", "'", "1,1")]
    header = PF.edited_header(raw, [_A, _B])
    assert ("o4_airport_tiles", "'", "48,2;49,2") in header
    assert ("o4_edited_from_dsf_tiles", "'", "48,2") in header
    assert not any(n == "o4_edited_from_airport_tiles" for n, _q, _v in header)
    assert ("o4_airport_tiles", "'", "48,2;49,2") not in PF.edited_header(header)


def test_the_custom_patch_use_choice_is_one_per_airport(straddler):
    custom = os.path.join(FNAMES.patch_dir(*_B), _ICAO + ".patch.osm")
    _auto(FNAMES.patch_dir(*_B), name=os.path.basename(custom))
    CU.set_use(FNAMES.patch_dir(*_B), _ICAO, CU.AS_MADE)        # an older engine's, on B
    CUSTOM.set_use(*_B, _ICAO, CU.AUTO_PATCH)
    assert CU.folder_record(FNAMES.patch_dir(*_A)) == {_ICAO: CU.AUTO_PATCH}
    assert CU.folder_record(FNAMES.patch_dir(*_B)) == {}
    for t in (_A, _B):
        assert CU.use_of(FNAMES.patch_dir(*t), _ICAO) == (CU.AUTO_PATCH, True)
    assert os.path.basename(custom) not in CU.applied_manual_files(FNAMES.patch_dir(*_B))
    assert REUSE._custom_patch_use(FNAMES.patch_dir(*_B)) == {_ICAO: CU.AUTO_PATCH}


def test_a_tile_package_carries_the_airports_home_files(straddler):
    saved = _save(_B, None)
    members = dict(TB.files(*_B, airports=[_ICAO], kind="patch"))
    assert members["patches/+48+002/" + FNAMES.edited_patch_name(_ICAO)] == saved["path"]
    assert TB.destination("patches/+48+002/" + FNAMES.edited_patch_name(_ICAO)) == saved["path"]
