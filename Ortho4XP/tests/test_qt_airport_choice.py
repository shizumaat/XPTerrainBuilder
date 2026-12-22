"""The Airports card's checkboxes (owner 2026-12-22): which airports are
graded, saved as the tile's ``detail_airports``."""
import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

import O4_Qt_Build_Airports as CARD  # noqa: E402
import O4_Qt_GUI as GUI  # noqa: E402
import O4_Settings_Model as SM  # noqa: E402
from o4_engine import detail_airports as DETAIL  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

TILE = (33, -85)
CASES = json.loads((Path(__file__).parent / "fixtures"
                    / "airport_choice_cases.json").read_text(encoding="utf-8"))


def _row(icao, tiles, graded, default, seconds=(60, 120)):
    return {"icao": icao, "name": icao.title(), "ruleset": "FAA",
            "tiles": tiles, "graded": graded, "default": default,
            "estimate_s": list(seconds)}


def _answer(card, *rows):
    card._on_ready((card._generation, {"airports": list(rows), "packs": [],
                                       "total_s": [1620, 2580]}, ""))


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def card(qapp, monkeypatch, tmp_path):
    made = CARD.AirportsCard()
    monkeypatch.setattr(made, "_ask", lambda: None)
    monkeypatch.setattr(made, "grading", lambda: True)
    made.folder = str(tmp_path)
    yield made
    made._debounce.stop()


def _saved(card, tile=TILE):
    return (SM.read_tile_raw(*tile, card.folder) or {}).get(CARD.DETAIL_KEY)


@pytest.mark.parametrize("case", CASES["tile_choice"], ids=lambda c: c["name"])
def test_the_value_the_rows_make(case):
    rows = [_row(*row) for row in case["rows"]]
    assert DETAIL.tile_choice(rows, case["tile"], case["keep"]) == case["value"]


@pytest.mark.parametrize("case", CASES["proposed"], ids=lambda c: c["name"])
def test_what_a_search_starts_with(case):
    proposed = DETAIL.proposed_choices(
        {TILE: case["codes"]}, {TILE: {}} if case["built"] else {})
    assert proposed.get(TILE) == case["value"]


def test_a_checkbox_is_saved_for_its_tile_and_the_time_asked_again(card):
    told = []
    card.on_airports_chosen = told.append
    card.request([TILE], card.folder)
    _answer(card, _row("KATL", [[33, -85]], True, True),
            _row("KPDK", [[33, -85]], True, True),
            _row("9A5", [[33, -85]], False, False))
    asked = card._generation
    card.airport_checks["KPDK"].click()
    card.airport_checks["9A5"].click()
    assert _saved(card) == "9A5,KATL"
    assert told == [{TILE}, {TILE}] and card._generation > asked
    card.btn_default.click()
    assert _saved(card) in (None, "")            # Settings' airports again
    card.btn_largest.click()
    assert _saved(card) == "KATL"


def test_the_last_checked_airport_stays_checked(card):
    card.request([TILE], card.folder)
    _answer(card, _row("KATL", [[33, -85]], True, True),
            _row("KPDK", [[33, -85]], False, True))
    box = card.airport_checks["KATL"]
    assert not box.isEnabled() and box.toolTip() == CARD.LAST_AIRPORT_TIP
    card._choose(lambda row: False)
    assert _saved(card) is None and box.isChecked()


def test_a_searched_tile_can_go_back_to_settings_airports(card):
    card.request([TILE], card.folder, {TILE: "KATL"})
    _answer(card, _row("KATL", [[33, -85]], True, True),
            _row("KPDK", [[33, -85]], False, True))
    card.btn_default.click()
    assert _saved(card) == "KATL,KPDK"           # "" would propose KATL again


def test_the_line_and_the_summary_count_the_checked_ones():
    answer = {"airports": [_row("KATL", [[33, -85]], True, True),
                           _row("KPDK", [[33, -85]], False, True)],
              "packs": [], "total_s": [1620, 2580]}
    assert CARD.total_line(answer, True) == (
        "KATL · 1 of 2 airports · adds about 27–43 min to this build")
    assert CARD.total_line(answer, False) == (
        "1 of 2 airports · not graded in this build")
    assert CARD.summary_suffix(answer).startswith(" · 1 airport")


def test_the_press_saves_the_searched_airport_and_keeps_a_saved_one(
        tmp_path, monkeypatch):
    class Window:
        output_dir = staticmethod(lambda: str(tmp_path))
        _built = {(35, -85): {}}
        _search_tags = {TILE: ["KATL"], (34, -85): ["KRMG"], (35, -85): ["KCHA"]}
        _proposed_airports = GUI.MainWindow._proposed_airports

    SM.write_tile(34, -85, str(tmp_path), {CARD.DETAIL_KEY: "KCTJ"})
    GUI.MainWindow._save_proposed_airports(
        Window(), [TILE, (34, -85), (35, -85), (36, -85)])
    saved = {lat: (SM.read_tile_raw(lat, -85, str(tmp_path)) or {}).get(
        CARD.DETAIL_KEY) for lat in (33, 34, 35, 36)}
    assert saved == {33: "KATL", 34: "KCTJ", 35: None, 36: None}
