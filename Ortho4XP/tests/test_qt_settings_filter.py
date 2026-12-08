"""Offscreen tests for the settings window's panes, search and overrides.

The sidebar shows one pane (not a scroll position), search matches across
every category regardless of the sidebar selection, an overridden row is
listed in Selected Overrides as well as in its category (the Mac's
``SettingsView.swift``), and cleaning_level is a regular (non-Expert)
setting. Headless: QT_QPA_PLATFORM=offscreen, tmp_path cwd, no network.
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest
from PySide6.QtWidgets import QApplication

import O4_Qt_Settings as QTSET
import O4_Settings_Model as SM
from O4_Qt_Settings import SettingsWindow


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no real global cfg / prefs picked up
    win = SettingsWindow(prefs={}, tiles=[], custom_build_dir="")
    yield win
    win.close()


def _visible_categories(win):
    cats = set()
    for row in win.rows.values():
        if not row.isHidden():
            cats.add(row.setting.category)
    return cats


def test_sidebar_selection_filters_to_one_category(window):
    for key, _ in SM.CATEGORIES:
        window.sidebar.select(key)
        visible = _visible_categories(window)
        assert visible <= {key}, (
            f"category {key!r} selected but rows from {visible - {key}} "
            "are visible"
        )
        # Headers of other categories are hidden too; an all-Expert
        # category shows no title, only its Expert disclosure (the Mac's
        # ``if !plain.isEmpty``).
        for other_key, _ in SM.CATEGORIES:
            plain = any(not s.advanced for s in SM.settings_for(other_key))
            expected = other_key == key and plain
            assert window._headers[other_key].isHidden() == (not expected)


def test_search_matches_across_all_categories(window):
    window.sidebar.select("general")
    first_key = SM.CATEGORIES[0][0]
    # Pick a setting from a *different* category and search for its name.
    target = next(
        s for s in SM.settings() if s.category != first_key and not s.advanced
    )
    window.search_edit.setText(target.name)
    assert not window.rows[target.name].isHidden()
    assert window.pane_title.text() == "Search"
    window.search_edit.setText("")
    # Clearing the query returns to the selected-category view.
    assert _visible_categories(window) <= {first_key}
    assert window.pane_title.text() == "General"


def test_search_finds_expert_rows_and_says_when_nothing_matches(window):
    """The Mac's SearchResultsPane lists Expert rows like any other, and
    ``ContentUnavailableView.search`` when nothing matches."""
    window.search_edit.setText("curvature_tol")
    assert not window.rows["curvature_tol"].isHidden()
    assert window.no_results.isHidden()
    window.search_edit.setText("no such setting at all")
    assert not window.no_results.isHidden()
    assert "No Results" in window.no_results.text()
    assert _visible_categories(window) == set()
    window.search_edit.setText("")
    assert window.no_results.isHidden()


def test_enumerated_menus_show_labels_but_store_raw_values(window):
    """Combos display value_labels titles; stored values stay raw."""
    row = window.rows["cleaning_level"]
    combo = row.control
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert texts == [
        "Keep every file (DEM iteration)",
        "Keep files to redo any step",
        "Lean - rebuilds restart from step 1",
        "Minimal - X-Plane files + config only",
    ]
    row.set_value("2")
    assert row.value() == "2"
    assert combo.currentText() == "Lean - rebuilds restart from step 1"
    # Unlabeled enumerated settings still show and store the raw value.
    tech = window.rows["water_tech"]
    tech.set_value("XP12")
    assert tech.value() == "XP12"
    # Labels are searchable.
    window.search_edit.setText("dem iteration")
    assert not window.rows["cleaning_level"].isHidden()
    window.search_edit.setText("")


def test_cleaning_level_is_a_regular_setting(window):
    setting = next(s for s in SM.settings() if s.name == "cleaning_level")
    assert setting.advanced is False
    # Visible with Expert collapsed once its category is selected.
    window.sidebar.select(setting.category)
    assert not window._expert[setting.category][0].is_expanded()
    assert not window.rows["cleaning_level"].isHidden()


# ---------------------------------------------------------------------
# Blended sheet: the sidebar, sparse write-through, Selected Overrides
# (Option C, 2026-07-16; the Mac layout, hotfix 1.0.618 round 6)
# ---------------------------------------------------------------------
@pytest.fixture
def tile_window(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "XPTerrainBuilder.cfg").write_text("road_level=3\n", encoding="utf-8", newline="")
    win = SettingsWindow(
        prefs={}, tiles=[(48, -6)], custom_build_dir=str(tmp_path) + "/"
    )
    yield win
    win.close()


def _sidebar(win):
    lst = win.category_list
    return [lst.item(i).text() for i in range(lst.count())
            if not lst.item(i).isHidden()]


def test_sidebar_lists_the_macs_entries(window):
    titles = [title for key, title in SM.CATEGORIES if key != "general"]
    assert _sidebar(window) == ["General", "Engine"] + titles
    assert window.search_edit.placeholderText() == "Search settings"
    assert window.search_edit.isClearButtonEnabled()
    assert window.sidebar.current_key() == "general"


def test_global_mode_has_no_legend_dot_or_defaults_resets(window):
    """Round 6: the Qt-only extras the Mac lacks are gone — the orange
    dot and its legend, the right-click reset menu, the Customized chip,
    the "This tile" entry and the Reset … to Defaults buttons."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton

    for attr in ("legend", "customized_chip", "reset_category_btn",
                 "reset_all_btn", "advanced_check"):
        assert not hasattr(window, attr), attr
    row = window.rows["road_level"]
    assert not hasattr(row, "dot")
    assert row.contextMenuPolicy() != Qt.CustomContextMenu
    texts = {b.text() for b in window.findChildren(QPushButton)}
    assert not {"Reset Category to Defaults", "Reset All to Defaults"} & texts
    assert window.done_btn.isEnabled()
    assert "global defaults" in window.context_label.text().lower()


def test_selected_overrides_entry_follows_the_overrides(tile_window):
    assert tile_window.context_label.text() == "Editing tile +48-006"
    assert "Selected Overrides" not in _sidebar(tile_window)
    assert not any("This tile" in t for t in _sidebar(tile_window))
    _override(tile_window, "road_level", "5")
    assert _sidebar(tile_window)[:3] == [
        "General", "Selected Overrides", "Engine"]
    tile_window.sidebar.select("overrides")
    assert tile_window.pane_title.text() == "Selected Overrides"
    # Reverting the last override hides the entry; the pane falls back
    # to General, as the Mac's detail does.
    tile_window.overrides_pane.twins["road_level"].revert_button.click()
    assert "Selected Overrides" not in _sidebar(tile_window)
    assert tile_window.sidebar.current_key() == "general"


def test_blended_edit_writes_a_sparse_override_immediately(tile_window):
    row = tile_window.rows["road_level"]
    assert row.value() == "3", "inherited value shown blended"
    row.set_value("5")
    tile_window._row_committed(row)
    raw = SM.read_tile_raw(48, -6, tile_window.custom_build_dir)
    assert raw == {"road_level": "5"}, "sparse: only the override on disk"
    assert tile_window.sidebar.overrides_shown()
    # Returning to the inherited value REMOVES the override.
    row.set_value("3")
    tile_window._row_committed(row)
    assert SM.read_tile_raw(48, -6, tile_window.custom_build_dir) == {}
    assert not tile_window.sidebar.overrides_shown()


def test_overrides_pane_groups_every_override_by_category(tile_window):
    """The Mac's OverridesPane: one section per category, in category
    order, each row with its revert button, then Reset All to Global."""
    _override(tile_window, "road_level", "5")
    _override(tile_window, "min_angle", "11.0")
    tile_window.sidebar.select("overrides")
    pane = tile_window.overrides_pane
    titles = dict(SM.CATEGORIES)
    assert pane.titles == [titles["mesh"], titles["vector"]]
    assert pane.names() == ["min_angle", "road_level"]
    assert not pane.isHidden()
    assert all(not t.revert_button.isHidden() for t in pane.twins.values())
    assert _visible_categories(tile_window) == set(), "only the listing"


def test_a_twin_edit_writes_through_and_shows_in_its_category(tile_window):
    _override(tile_window, "road_level", "5")
    tile_window.sidebar.select("vector")
    twin = _twins(tile_window, "vector")["road_level"]
    twin.set_value("4")
    tile_window._row_committed(twin)
    assert SM.read_tile_raw(48, -6, tile_window.custom_build_dir) == {
        "road_level": "4"}
    assert tile_window.rows["road_level"].value() == "4"


# ---------------------------------------------------------------------
# Multi-tile selection: mixed states, apply-to-all
# ---------------------------------------------------------------------
@pytest.fixture
def multi_window(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "XPTerrainBuilder.cfg").write_text("road_level=3\n", encoding="utf-8", newline="")
    build_dir = str(tmp_path) + "/"
    SM.write_tile(48, -6, build_dir, {"road_level": "5"})  # one overrides
    # The tiles disagree: every change asks first (#1549); say yes.
    asked = []
    monkeypatch.setattr(
        QTSET.QMessageBox, "question",
        lambda *a, **k: asked.append(a) or QTSET.QMessageBox.Yes)
    win = SettingsWindow(
        prefs={}, tiles=[(48, -6), (49, -6)], custom_build_dir=build_dir
    )
    win.asked = asked
    yield win
    win.close()


def test_multi_tile_shows_mixed_state(multi_window):
    row = multi_window.rows["road_level"]
    assert row.is_mixed(), "tiles disagree (5 vs inherited 3)"
    assert _in_overrides(multi_window, "road_level")
    multi_window.sidebar.select("vector")
    assert _twins(multi_window, "vector")["road_level"].is_mixed()
    # Uniform settings are not mixed.
    assert not multi_window.rows["lane_width"].is_mixed()
    assert multi_window.context_label.text() == (
        "Editing 2 tiles · conflicting values")
    # The conflicting row says so (#1549); an agreeing one does not.
    assert not row.conflict_tag.isHidden()
    assert row.conflict_tag.text() == "Conflicting values"
    assert multi_window.rows["lane_width"].conflict_tag.isHidden()


def test_multi_tile_edit_applies_to_every_selected_tile(multi_window):
    row = multi_window.rows["road_level"]
    row.set_value("4")
    multi_window._row_committed(row)
    assert len(multi_window.asked) == 1, "the tiles disagreed: confirmed"
    assert not row.is_mixed()
    for tile in [(48, -6), (49, -6)]:
        raw = SM.read_tile_raw(tile[0], tile[1], multi_window.custom_build_dir)
        assert raw.get("road_level") == "4", "override applied to %s" % (tile,)
    assert multi_window.overrides_pane.names() == []   # not on this pane
    assert multi_window.sidebar.overrides_shown()


def test_multi_tile_revert_clears_every_tile_without_asking(multi_window):
    """The Mac's revertTileOverrides asks nothing, the tiles' conflict
    notwithstanding."""
    multi_window.sidebar.select("vector")
    _twins(multi_window, "vector")["road_level"].revert_button.click()
    assert multi_window.asked == []
    row = multi_window.rows["road_level"]
    assert row.value() == "3" and not row.is_mixed()
    for tile in [(48, -6), (49, -6)]:
        assert SM.tile_override_names(
            tile[0], tile[1], multi_window.custom_build_dir) == ()


def _in_overrides(win, name):
    """The selection overrides it: Selected Overrides would list it."""
    return name in win._override_union()


def _twins(win, key):
    """The category pane's Selected Overrides listing, by name."""
    return win._category_overrides[key].twins


def _override(win, name, value):
    row = win.rows[name]
    row.set_value(value)
    win._row_committed(row)
    return row


def test_revert_button_only_on_overridden_rows(tile_window):
    """Owner 2026-12-08 (round 5): no revert icon beside a setting that
    inherits; the circled one beside each override, as on the Mac."""
    tile_window.sidebar.select("vector")
    assert all(r.revert_button.isHidden() for r in tile_window.rows.values())
    assert tile_window._category_overrides["vector"].isHidden()
    _override(tile_window, "road_level", "5")
    # The category's own rows never carry it; the listing's twin does.
    assert all(r.revert_button.isHidden() for r in tile_window.rows.values())
    twin = _twins(tile_window, "vector")["road_level"]
    assert not twin.revert_button.isHidden()
    assert twin.revert_button.toolTip() == "Revert to the global value"


def test_global_mode_has_no_revert_buttons(window):
    _override(window, "road_level", "4")
    window.sidebar.select("vector")
    assert window.rows["road_level"].revert_button.isHidden()
    assert window._category_overrides["vector"].isHidden()
    assert not window.sidebar.overrides_shown()


def test_an_override_is_listed_on_top_and_in_its_category(tile_window):
    """The Mac CategoryPane lists an overridden row in Selected Overrides
    AND in the category's own section."""
    tile_window.sidebar.select("vector")
    row = _override(tile_window, "road_level", "5")
    section = tile_window._category_overrides["vector"]
    assert section.names() == ["road_level"]
    assert section.titles == ["Selected Overrides"]
    assert not section.isHidden()
    assert section.reset_all_button.text() == "Reset All to Global"
    assert not row.isHidden(), "still in its category"
    assert section.twins["road_level"].value() == "5"
    layout = tile_window.content_layout
    order = [layout.itemAt(i).widget() for i in range(layout.count())]
    assert order.index(section) < order.index(tile_window._headers["vector"])
    assert order.index(tile_window._headers["vector"]) < order.index(row)
    # Another category's pane does not list it.
    tile_window.sidebar.select("mesh")
    assert tile_window._category_overrides["vector"].isHidden()


def test_revert_drops_the_listing(tile_window):
    tile_window.sidebar.select("vector")
    _override(tile_window, "road_level", "5")
    _twins(tile_window, "vector")["road_level"].revert_button.click()
    assert tile_window.rows["road_level"].value() == "3"
    assert tile_window._category_overrides["vector"].isHidden()
    assert SM.read_tile_raw(48, -6, tile_window.custom_build_dir) == {}


def test_reset_all_to_global_clears_the_pane(tile_window):
    _override(tile_window, "road_level", "5")
    _override(tile_window, "min_angle", "11.0")
    tile_window.sidebar.select("overrides")
    assert set(tile_window.overrides_pane.names()) == {
        "road_level", "min_angle"}
    tile_window.overrides_pane.reset_all_button.click()
    assert tile_window.overrides_pane.isHidden()
    assert SM.read_tile_raw(48, -6, tile_window.custom_build_dir) == {}
    assert tile_window.rows["road_level"].value() == "3"


def test_category_reset_all_reverts_only_that_category(tile_window):
    _override(tile_window, "road_level", "5")
    _override(tile_window, "min_angle", "11.0")
    tile_window.sidebar.select("vector")
    tile_window._category_overrides["vector"].reset_all_button.click()
    assert SM.read_tile_raw(48, -6, tile_window.custom_build_dir) == {
        "min_angle": "11.0"}


def test_grouping_audit_pins():
    """The 2026-07-16 audit: imagery-pipeline switches live under
    Imagery, water policy under Water & Masks, performance under the
    renamed Performance & Network."""
    assert SM.get_setting("skip_downloads").category == "imagery"
    assert SM.get_setting("skip_converts").category == "imagery"
    assert SM.get_setting("min_area").category == "water"
    assert SM.get_setting("max_area").category == "water"
    assert SM.get_setting("water_simplification").category == "water"
    assert SM.get_setting("max_build_slots").category == "network"
    titles = dict(SM.CATEGORIES)
    # Plain titles since issue #823 (the keys are unchanged).
    assert titles["network"] == "Speed & Downloads"
    assert titles["vector"] == "Roads & Map Data"
    assert titles["mesh"] == "Ground Shape"
    assert titles["elevation"] == "Elevation & Airports"


def test_expert_section_is_collapsed_and_names_the_key(window):
    """Issue #823 (the Mac's ExpertSection): a category's Expert rows sit
    under a collapsed "Expert (n)" disclosure with the Mac's footer, the
    cfg key as secondary text; an all-Expert category shows only it, and
    each showing of the category starts collapsed."""
    import O4_Qt_Settings_Expert as EXPERT
    from PySide6.QtWidgets import QLabel

    window.sidebar.select("mesh")
    toggle, footer = window._expert["mesh"]
    count = sum(1 for s in SM.settings_for("mesh") if s.advanced)
    assert toggle.text() == "▸ Expert (%d)" % count
    assert footer.text() == EXPERT.FOOTER_TEXT
    assert not toggle.isHidden() and not footer.isHidden()
    assert window.rows["curvature_tol"].isHidden()
    toggle.setChecked(True)
    assert not window.rows["curvature_tol"].isHidden()
    texts = [label.text() for label
             in window.rows["curvature_tol"].findChildren(QLabel)]
    assert "curvature_tol · Recommended: 2.0" in texts
    window.sidebar.select("vector")
    assert window._expert["mesh"][0].isHidden()
    window.sidebar.select("mesh")
    assert not toggle.is_expanded()
    assert window.rows["curvature_tol"].isHidden()


def test_plain_row_shows_summary_and_recommended_value(window):
    from PySide6.QtWidgets import QLabel
    row = window.rows["road_level"]
    texts = [label.text() for label in row.findChildren(QLabel)]
    assert row.setting.secondary_text() in texts
    assert row.setting.hint not in texts          # the hint is the tooltip
    # Search still matches the plain label, the summary and the key.
    for query in ("roads should the ground", "railways", "road_level"):
        window.search_edit.setText(query)
        assert not row.isHidden(), query
    window.search_edit.setText("")


def test_a_row_shows_the_engines_warning_while_a_fine_level_is_chosen(window):
    """#2318: the coastline tiers' fine levels warn beside the row, in the
    engine's words (the Mac row reads the same ``value_warnings``)."""
    import O4_Coastline_Band_Detail as DETAIL

    near = window.rows["coastline_detail_near_m"]
    window.rows["elevation_level"].set_value("coastline")
    near.set_value("1")
    assert not near.warning_label.isHidden()
    assert near.warning_label.text() == DETAIL.FINE_DETAIL_WARNING
    near.set_value("auto")
    assert near.warning_label.isHidden()
    mid = window.rows["coastline_detail_mid_m"]
    mid.set_value("5")
    assert mid.warning_label.isHidden()
    mid.set_value("2")
    assert not mid.warning_label.isHidden()


def test_a_band_detail_the_elevation_level_ignores_says_so(window):
    """#2311 (Mac twin ``SettingsLayout.unusedNote``)."""
    level = window.rows["elevation_level"]
    level.set_value("auto")
    row = window.rows["coastline_elevation_level"]
    row.set_value("1")
    assert row.warning_label.text() == SM.COASTLINE_BAND_UNUSED
    level.set_value("coastline")
    assert row.warning_label.text() != SM.COASTLINE_BAND_UNUSED
    level.set_value("auto")
    row.set_value("auto")
    assert row.warning_label.isHidden()


def test_the_band_rule_is_the_macs():
    import re

    path = os.path.join(os.path.dirname(__file__), "..", "..", "Sources",
                        "XPTerrainBuilder", "SettingsLayout.swift")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    names = text.split("coastlineBandOnly: Set<String> = [", 1)[1].split("]")[0]
    assert set(re.findall(r'"(\w+)"', names)) == set(SM.COASTLINE_BAND_ONLY)
    assert '"%s"' % SM.COASTLINE_BAND_UNUSED in text
