"""Settings' "Inset providers" picker (#2395): the engine lists the airport
inset providers covering the selected tiles (``o4_engine.inset_providers``,
JSONL ``inset_providers``, capability ``inset_providers``); both Settings
windows show that list and write ``providers_value``'s value.

Offline: the coverage test reads declared boxes and cached footprints."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

from o4_engine import events as EV  # noqa: E402
from o4_engine import inset_providers as IP  # noqa: E402


def _codes(reply):
    return [row["code"] for row in reply["providers"]]


def test_the_tile_lists_its_covering_providers_in_ladder_order():
    reply = IP.inset_providers([[52, -2]], "auto")
    codes = _codes(reply)
    assert codes[0] == "ENGLAND1M"           # regional lidar outranks
    assert {"FABDEM", "COPERNICUSGLO30"} <= set(codes)
    assert reply["auto"] and all(row["checked"] for row in reply["providers"])
    england = reply["providers"][0]
    assert england["label"] == "England lidar · 1 m"
    assert england["resolution_m"] == 1.0


def test_a_tile_elsewhere_does_not_list_england():
    assert "ENGLAND1M" not in _codes(IP.inset_providers([[-34, 18]], "auto"))


def test_an_explicit_value_checks_only_its_codes():
    reply = IP.inset_providers([[52, -2]], "FABDEM, copernicusglo30")
    checked = {row["code"] for row in reply["providers"] if row["checked"]}
    assert not reply["auto"] and checked == {"FABDEM", "COPERNICUSGLO30"}


def test_no_tile_lists_every_enabled_provider():
    every = _codes(IP.inset_providers([], "auto"))
    assert set(_codes(IP.inset_providers([[52, -2]], "auto"))) <= set(every)


def test_the_value_written():
    listed = ["A", "B", "C"]
    assert IP.providers_value(listed, listed) == "auto"
    assert IP.providers_value([], listed) == "auto"
    assert IP.providers_value(["C", "A"], listed) == "A,C"


def test_the_command_and_its_flag_are_wired():
    import inspect

    from o4_engine import jsonl

    assert "inset_providers" in EV.CAPABILITIES
    assert '"inset_providers": inset_providers' in inspect.getsource(jsonl)


def test_the_qt_picker_writes_the_engine_value():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    import O4_Qt_Inset_Providers as QTINSETS

    app = QApplication.instance() or QApplication([])
    picker = QTINSETS.InsetProvidersPicker([(52, -2)])
    seen = []
    picker.changed.connect(lambda: seen.append(picker.value()))
    assert picker.text() == QTINSETS.AUTO_TITLE
    actions = {a.text(): a for a in picker.menu().actions() if a.text()}
    actions["England lidar · 1 m"].setChecked(False)
    app.processEvents()
    assert seen and "ENGLAND1M" not in seen[0].split(",")
    picker.set_value("FABDEM")
    last = {a.text(): a for a in picker.menu().actions() if a.text()}
    assert not last["FABDEM · 30 m"].isEnabled()   # the last one stays


def test_the_qt_settings_row_uses_the_picker():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    import O4_Qt_Inset_Providers as QTINSETS
    import O4_Qt_Settings as QTS
    import O4_Settings_Model as SM

    QApplication.instance() or QApplication([])
    setting = next(s for s in SM.settings()
                   if s.name == "airport_elevation_providers")
    row = QTS._SettingRow(setting, tiles=[(52, -2)])
    assert isinstance(row.control, QTINSETS.InsetProvidersPicker)
    row.set_value("FABDEM")
    assert row.value() == "FABDEM"
    row.set_mixed(True)
    assert row.control.text() == QTINSETS.MIXED_TITLE
