"""#2301: the Qt map draws last session's stale pills at launch; they
describe only the folder pair their check ran against."""
import O4_Qt_Stale_Cache as STALECACHE


def test_verdicts_round_trip_per_folder_pair(tmp_path):
    path = str(tmp_path / "stale.json")
    row = {"lat": 51, "lon": -1, "checked": True, "stale": True,
           "airports": [{"icao": "EGKK", "reason": "changed", "pack": "A",
                         "now_pack": "A", "text": "t"}],
           "packs": {"EGKK": "A"}}
    STALECACHE.save(path, {(51, -1): row}, "/w", "/cs")
    assert STALECACHE.load(path, "/w", "/cs") == {(51, -1): row}
    assert STALECACHE.load(path, "/other", "/cs") == {}
    assert STALECACHE.load(path, "/w", "/other") == {}


def test_a_missing_or_foreign_file_is_no_verdicts(tmp_path):
    assert STALECACHE.load(str(tmp_path / "none.json"), "/w", "/cs") == {}
    bad = tmp_path / "bad.json"
    bad.write_text('{"version": 99}', encoding="utf-8", newline="\n")
    assert STALECACHE.load(str(bad), "/w", "/cs") == {}
