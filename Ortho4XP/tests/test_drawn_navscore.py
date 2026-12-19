"""Twin of ``tools/harness/drawn_navscore.py`` (the navigability card):
the sweep's step / wall / grade / cross-slope rows on a synthetic surface,
the rows off a drawn-gate reading, the score, and the diff that compares
only what both cards measured."""
from __future__ import annotations

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools" / "harness"))
sys.path.insert(0, str(HERE.parent / "tools"))

import drawn_navscore as NS  # noqa: E402

BARS = {"ground_m": 0.5, "pavement_m": 0.05, "kerb_m": 0.3, "storey_m": 3.0,
        "grade": 0.2, "transverse": 0.02}
LAT0, LON0 = 45.5, 10.5
M = 111320.0


def _north(lat):
    return (lat - LAT0) * M


def _east(lon):
    return (lon - LON0) * M * math.cos(math.radians(LAT0))


def _sweep(monkeypatch, surface, ways):
    import drawn_roads as DR
    monkeypatch.setattr(DR, "road_lines", lambda root, la, lo, r, b=None, kinds=None:
                        ways if kinds is None else [])
    return NS.sweep(surface, "/nowhere", (LAT0, LON0), 150.0, {}, bars=BARS)


def _road():
    return [(-1, "service", [(LAT0 - 100.0 / M, LON0), (LAT0 + 100.0 / M, LON0)])]


def test_a_flat_road_has_no_defect_and_no_footway_is_not_measured(monkeypatch):
    got = _sweep(monkeypatch, lambda lon, lat: 100.0, _road())
    assert got["roads"]["rows"] == [] and got["roads"]["metres"] >= 199
    card = NS.score({}, got)
    assert card["score"] == 0 and "pedestrian" in card["not_measured"]
    assert "pedestrian" not in card["families"]


def test_steps_walls_grades_and_cross_slopes_are_rows(monkeypatch):
    def lip(lon, lat):                       # a 1 m lip 20 m north, a 4 m wall at 60 m
        n = _north(lat)
        return 100.0 + (1.0 if n > 20.0 else 0.0) + (4.0 if n > 60.0 else 0.0)
    kinds = [r["kind"] for r in _sweep(monkeypatch, lip, _road())["roads"]["rows"]]
    assert sorted(kinds) == ["step", "wall"]

    def ramp(lon, lat):                      # 30 % up the road from 0 to 30 m north
        return 100.0 + 0.3 * min(max(_north(lat), 0.0), 30.0)
    rows = _sweep(monkeypatch, ramp, _road())["roads"]["rows"]
    assert [r["kind"] for r in rows] == ["grade"]          # adjacent windows fold
    assert rows[0]["excess"] > 0.5                          # (0.30 - 0.20) * 10 m

    def tilted(lon, lat):                    # 25 % across the road
        return 100.0 + 0.25 * _east(lon)
    rows = _sweep(monkeypatch, tilted, _road())["roads"]["rows"]
    assert rows and {r["kind"] for r in rows} == {"cross_slope"}
    assert rows[0]["value"] == round(0.25 * 6.0 - 0.02 * 6.0, 2)


def test_reading_rows_score_and_diff_by_place():
    rep = {"patch_to_drawn": {"nodes": 10, "sites": [
        {"lat": LAT0, "lon": LON0, "delta": 0.25, "bar": 0.05, "roles": ["apron"]}]},
        "objects": {"sites": []},
        "scorecard": {"lines": {
            "O6_foot_residual": {"bar": None, "failing": ["g1"], "values": {
                "g1": {"v": -40.0, "bar": 0.5, "lat": LAT0, "lon": LON0}}},
            "O5_post_bottoms": {"bar": 0.5, "failing": [], "values": {}}}},
        "roads": {"bar_m": 0.5, "sites": [{"site": "s", "over_bar": [
            {"max_step_m": 1.5, "lat": LAT0, "lon": LON0}]}]}}
    card = NS.score(rep, label="arm")
    fam = card["families"]
    assert fam["mesh_vs_patch"]["score"] == 4.0          # 0.20 over a 0.05 bar
    assert fam["objects"]["score"] == NS.WEIGHT_CAP      # 39.5 m capped
    assert fam["objects"]["measured_kinds"] == ["O6_foot_residual", "objects_site"]
    assert fam["site_roads"]["count"] == 1
    base = NS.score({"patch_to_drawn": {"nodes": 10, "sites": []}}, label="ctl")
    d = NS.diff(card, base)
    assert d["verdict"] == "WORSE" and d["score"] == [0.0, 4.0]
    assert "objects" in d["not_compared"] and "site_roads" in d["not_compared"]
    assert d["families"]["mesh_vs_patch"]["new_or_worse"][0]["control"] is None
    assert NS.diff(base, card)["verdict"] == "BETTER"


def test_a_card_line_one_side_did_not_measure_is_not_compared():
    def rep(lines):
        return {"objects": {"sites": []}, "scorecard": {"lines": lines}}
    o5 = {"bar": 0.5, "failing": ["g"], "values": {"g": {"v": 2.0, "lat": LAT0, "lon": LON0}}}
    o6 = {"bar": 0.5, "failing": [], "values": {"h": {"v": 0.1, "lat": LAT0, "lon": LON0}}}
    arm = NS.score(rep({"O5_post_bottoms": o5, "O6_foot_residual": o6}))
    ctl = NS.score(rep({"O5_post_bottoms": {"failing": [], "values": {}},
                        "O6_foot_residual": o6}))
    d = NS.diff(arm, ctl)
    assert d["verdict"] == "SAME" and "objects:O5_post_bottoms" in d["not_compared"]


def test_law_bars_read_the_owner_numbers():
    bars = NS.law_bars()
    assert bars["ground_m"] == 0.5 and bars["pavement_m"] == 0.05
    assert bars["grade"] >= 0.1 and bars["storey_m"] > bars["kerb_m"] > 0
