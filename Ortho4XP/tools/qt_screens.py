"""Screenshots of the Qt window on the platform's own plugin and style.

Usage (from ``Ortho4XP/``)::

    venv/bin/python tools/qt_screens.py --out DIR [--tag NAME]

Opens the real ``MainWindow`` (and Settings / Export Package) under a
PRIVATE data root and home folder (a fresh temp directory: nothing of the
user's is read or written), seeds one built tile with a tile override and
three modified airport packs, and saves PNGs at the platform's device pixel
ratio with ``QWidget.grab()``.  ``DIR/<tag>-info.txt`` records the platform
plugin, the style, the DPR and each widget's size.

The platform is NOT forced: run it on a desktop session (the Windows
runner of ``.github/workflows/win-qt-screens.yml``, or a Mac) to see the
native style.  ``QT_SCALE_FACTOR=1.25`` stands in for a 125 % display.
``--style NAME`` sets a style before the window exists (else the app's
own choice, ``O4_Qt_Theme``), ``--appearance light|dark`` pins Settings ▸
General ▸ Appearance, ``--contrast`` forces a Windows-like Contrast theme
(black, white text, cyan selection, yellow links) and the
module's Contrast look (every role the window's text), and ``--brief``
grabs only the main window, Settings General, a message box and About (the
light/dark x style sweep of spec qt-native-platform-20261208 Phase 0);
``DIR/<tag>-facts.txt`` holds ``tools/qt_platform_facts.py``'s readings.
A review aid only: it asserts nothing (the Qt tests are the gates).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TILE = (49, -124)
PACK = "c_CAN - 100_airport - CYCD Nanaimo Airport (CFXP) v2.1 freeware"
KINDS = {"kinds": [
    {"kind": "exact", "title": "Exact match", "available": True, "why": "",
     "explanation": "The airport with the elevation and map data it was "
                    "graded on; the recipient rebuilds it offline.",
     "figures": "about 14.3 MB · builds in about 32–51 min (estimate)"},
    {"kind": "tile", "title": "Whole tile", "available": True, "why": "",
     "explanation": "Every airport and all data of the tile (largest).",
     "figures": "about 14.3 MB · recipient downloads only imagery"}]}


#: A Windows Contrast theme as a palette (black, white text, Aquatic's
#: cyan selection, yellow links): Qt cannot switch the OS to one.
CONTRAST_PALETTE = {
    "Window": "#000000", "WindowText": "#FFFFFF", "Base": "#000000",
    "AlternateBase": "#000000", "Text": "#FFFFFF", "Button": "#000000",
    "ButtonText": "#FFFFFF", "Highlight": "#8EE3F0", "HighlightedText": "#263B50",
    "Accent": "#8EE3F0", "Link": "#FFFF00", "LinkVisited": "#FFFF00",
    "PlaceholderText": "#A6A6A6", "ToolTipBase": "#000000",
    "ToolTipText": "#FFFFFF",
}
CONTRAST_DISABLED = "#A6A6A6"


def _contrast_palette():
    from PySide6.QtGui import QColor, QPalette

    palette = QPalette()
    for role, value in CONTRAST_PALETTE.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(value))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(CONTRAST_DISABLED))
    return palette


def _private_root(appearance: str = "system") -> str:
    """A fresh data root and home; must run before any engine import."""
    root = tempfile.mkdtemp(prefix="qt_screens_")
    home = os.path.join(root, "home")
    data = os.path.join(root, "data")
    os.makedirs(home)
    os.makedirs(data)
    for var in ("HOME", "USERPROFILE"):
        os.environ[var] = home
    os.environ["ORTHO4XP_DATA_ROOT"] = data
    # An EXISTING prefs file: an absent one arms the first-run wizard.
    with open(os.path.join(data, ".qt_prefs.json"), "w", encoding="utf-8") as fh:
        json.dump({"output_dir": os.path.join(data, "Tiles"),
                   "appearance": appearance}, fh)
    return data


class Shots:
    def __init__(self, app, out, tag):
        self.app, self.out, self.tag, self.lines = app, out, tag, []

    def settle(self, rounds=12):
        for _ in range(rounds):
            self.app.processEvents()

    def grab(self, widget, name, note):
        self.settle()
        pixmap = widget.grab()
        path = os.path.join(self.out, "%s-%s.png" % (self.tag, name))
        pixmap.save(path, "PNG")
        self.lines.append("%-28s %4dx%-4d logical, %dx%d px  %s" % (
            name, widget.width(), widget.height(), pixmap.width(),
            pixmap.height(), note))
        # The window takes sys.stdout into its console; not ours.
        print("saved", path, file=sys.__stderr__, flush=True)


def _seed_tile(window, data):
    """One built tile with an override, selected; three modified packs."""
    import O4_File_Names as FNAMES
    import O4_Settings_Model as SM
    import O4_Tile_Info as TINFO

    tile_dir = FNAMES.build_dir(TILE[0], TILE[1], window.output_dir())
    os.makedirs(tile_dir, exist_ok=True)
    SM.write_tile(TILE[0], TILE[1], window.output_dir(), {"cover_zl": 17, "road_level": 1})
    window._built[TILE] = TINFO.TileInfo(
        lat=TILE[0], lon=TILE[1], build_dir=tile_dir,
        dir_name=os.path.basename(tile_dir), dsf_present=True, provider="Arc", zl=16)
    window.map.set_active(*TILE)
    window.map.set_selection({TILE})
    window.map.center_on_tile(*TILE, zoom=8)
    window.info_group.setVisible(True)
    world = window.tile_world_row
    world.setVisible(True)
    for button in (world.rebuild_button, world.export_button,
                   world.remove_button):
        button.setVisible(True)
    world.status_label.setText("Built (in the World pack): mesh, 0% shared")
    window.info_built_by.setText("XPTerrainBuilder 1.0.618 on this PC")
    window._pack_row_busy = lambda pack: False
    window._on_reanchor_ready((TILE, [
        {"pack_name": PACK, "objects": 6, "forests": 1}] * 3))
    window.pack_choices_btn.setVisible(True)


def _settings(shots, window):
    from O4_Qt_Settings import SettingsWindow
    from PySide6.QtCore import QPoint

    dialog = SettingsWindow(dict(window.prefs), [TILE], window.output_dir(),
                            window)
    dialog.show()
    shots.grab(dialog, "settings-general", "Settings, General")
    dialog.sidebar.select("imagery")
    shots.grab(dialog, "settings-imagery", "Settings, Imagery")
    if "imagery" in dialog._expert:
        toggle = dialog._expert["imagery"][0]
        toggle.setChecked(True)
        shots.settle()
        dialog.scroll.verticalScrollBar().setValue(
            toggle.mapTo(dialog.scroll.widget(), QPoint(0, 0)).y() - 40)
        shots.grab(dialog, "settings-imagery-expert",
                   "Settings, Imagery scrolled to Expert, open")
        toggle.setChecked(False)
        shots.settle()
        dialog.scroll.verticalScrollBar().setValue(
            toggle.mapTo(dialog.scroll.widget(), QPoint(0, 0)).y() - 200)
        shots.grab(dialog, "settings-imagery-expert-closed",
                   "Settings, Imagery scrolled to Expert, closed")
    dialog.show_selected_overrides()
    shots.grab(dialog, "settings-overrides",
               "Settings, Selected Overrides (cover_zl, road_level on the tile)")
    dialog.search_edit.setText("road")
    shots.grab(dialog, "settings-search-road", "Settings, search 'road'")
    dialog.search_edit.setText("")
    dialog.close()


def _message_box(shots, window):
    """A confirmation as the app asks it (``O4_Qt_Ask``): the action named,
    Cancel beside it, in the style's own button order (spec 4.3)."""
    import O4_Qt_Ask as ASK

    box, _action = ASK._box(window, "Remove from World Pack",
                            "Remove this tile from the World pack?",
                            "Remove", destructive=True)
    box.show()
    shots.grab(box, "message-box", "O4_Qt_Ask confirmation Remove | Cancel")
    box.close()


def _about(shots, window):
    """Help ▸ About XPTerrainBuilder, as the menu opens it."""
    import O4_Build_Info
    import O4_Qt_About as QTABOUT

    box = QTABOUT.AboutDialog(window, "XPTerrainBuilder",
                              O4_Build_Info.build_info().app,
                              window.about_text())
    box.show()
    shots.grab(box, "about", "Help ▸ About XPTerrainBuilder")
    box.close()


def _menus(shots, window):
    """Each menu of the bar, open, its access keys assigned (Windows
    underlines them only after Alt, or with "Underline access keys")."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu

    tops = {action.text() for action in window.menuBar().actions()}
    for menu in window.menuBar().findChildren(QMenu):
        if menu.title() not in tops:
            continue
        menu.popup(window.mapToGlobal(QPoint(40, 40)))
        name = menu.title().replace("&", "").lower()
        shots.grab(menu, "menu-%s" % name, "the %s menu, open" % name)
        menu.hide()


def _export(shots, window):
    import O4_Qt_Tile_Package as QTPKG

    found = {"tiles": {"+49-124": ["CYCD"]}, "custom": {}, "default": "CYCD"}
    dialog = QTPKG._ExportDialog(window, found, lambda airport: KINDS)
    dialog.show()
    shots.grab(dialog, "export-sheet", "Export Package sheet")
    dialog.close()


def main(argv=None) -> int:
    sys.path.insert(0, os.path.join(ROOT, "src"))
    import O4_Console_Encoding

    O4_Console_Encoding.configure_console_streams()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--tag", default="")
    parser.add_argument("--style", default="",
                        help="a QStyleFactory key to set before the window")
    parser.add_argument("--appearance", default="system",
                        choices=("system", "light", "dark"),
                        help="Settings ▸ General ▸ Appearance")
    parser.add_argument("--contrast", action="store_true",
                        help="a forced Contrast theme (high contrast)")
    parser.add_argument("--brief", action="store_true",
                        help="main window, Settings General, a message "
                             "box, About")
    args = parser.parse_args(argv)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    data = _private_root(args.appearance)
    os.chdir(ROOT)
    sys.path.insert(0, os.path.join(ROOT, "src"))

    from PySide6.QtWidgets import QApplication, QStyleFactory

    app = QApplication(sys.argv)
    style = app.style().name() or app.style().metaObject().className()
    if args.style and QStyleFactory.create(args.style) is None:
        print("no style", args.style, file=sys.__stderr__, flush=True)
        return 2
    import O4_Qt_Control_Height
    import O4_Qt_GC_Guard
    import O4_Qt_Theme

    O4_Qt_GC_Guard.install(app)
    # As the app does (Ortho4XP_Qt.main); --style replaces its choice.
    O4_Qt_Theme.install(app, style=args.style or None,
                        contrast=True if args.contrast else None)
    if args.contrast:
        app.setPalette(_contrast_palette())
    O4_Qt_Control_Height.install(app)
    app.setApplicationName("Ortho4XP")
    import O4_File_Names as FNAMES

    FNAMES.set_data_root(data)
    import O4_Qt_About

    O4_Qt_About.install_window_icon(app, FNAMES.Utils_dir)
    sys.path.append(FNAMES.Provider_dir)
    import O4_Imagery_Utils as IMG

    for directory in (FNAMES.Preview_dir, FNAMES.Tile_dir, FNAMES.Tmp_dir):
        os.makedirs(directory, exist_ok=True)
    IMG.initialize_extents_dict()
    IMG.initialize_color_filters_dict()
    IMG.initialize_providers_dict()
    IMG.initialize_combined_providers_dict()
    import O4_Qt_GUI

    window = O4_Qt_GUI.MainWindow()
    window.refresh_tiles = lambda: None      # the seeded tile stays seeded
    window.show()
    screen = window.screen()
    tag = args.tag or style
    shots = Shots(app, out, tag)
    shots.lines += [
        "platform   %s" % app.platformName(),
        "style      %s (now %s)" % (
            style, app.style().metaObject().className()),
        "DPR        %s" % screen.devicePixelRatio(),
        "screen     %dx%d logical @ %.0f dpi" % (
            screen.size().width(), screen.size().height(),
            screen.logicalDotsPerInch()),
        "font       %s %spt" % (app.font().family(), app.font().pointSizeF()),
        "scale env  %s" % os.environ.get("QT_SCALE_FACTOR", ""),
        ""]
    import O4_Qt_Toolbar as QTTOOLBAR

    shots.lines += ["field inset %d px (toolbar fields made 2x taller;"
                    " panel alpha by row %s)" % (
                        QTTOOLBAR.field_inset(), QTTOOLBAR.field_alphas()), ""]
    _seed_tile(window, data)
    shots.settle(40)
    shots.grab(window, "main-default", "main window, default size")
    sys.path.insert(0, HERE)
    import qt_platform_facts as FACTS

    with open(os.path.join(out, "%s-facts.txt" % tag), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(FACTS.platform_facts(app)
                           + FACTS.window_facts(window)) + "\n")
    if args.brief:
        _brief(shots, window)
        return _finish(shots, window, out, tag)
    window.map.set_scan_status("Scanning Custom Scenery…", 12, 40)
    shots.grab(window.map, "map-scanning",
               "map with a scan in progress (chip above the map key)")
    window.map.clear_scan_status()
    shots.grab(window.toolbar, "toolbar", "toolbar close-up")
    shots.grab(window.side_panel, "side-panel-tile",
               "side column: built tile, world row, 3 pack rows")
    shots.grab(window.panel_scroll.widget(), "side-panel-content",
               "side column's whole scrolled content (pack rows below)")
    window.set_side_column_width(10)
    shots.grab(window, "main-narrow-side", "main window, narrowest side column")
    shots.grab(window.side_panel, "side-panel-narrow",
               "side column at its narrowest")
    window.resize(1280, 800)
    window.set_side_column_width(O4_Qt_GUI.SIDE_COLUMN_MAX_PX)
    shots.grab(window, "main-1280x800", "main window 1280x800, widest side")
    shots.grab(window.statusBar(), "status-bar", "status bar close-up")
    _settings(shots, window)
    _export(shots, window)
    _message_box(shots, window)
    _about(shots, window)
    _menus(shots, window)
    return _finish(shots, window, out, tag)


def _brief(shots, window):
    from O4_Qt_Settings import SettingsWindow

    dialog = SettingsWindow(dict(window.prefs), [TILE], window.output_dir(),
                            window)
    dialog.show()
    shots.grab(dialog, "settings-general", "Settings, General")
    dialog.close()
    _message_box(shots, window)
    _about(shots, window)


def _finish(shots, window, out, tag):
    with open(os.path.join(out, "%s-info.txt" % tag), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(shots.lines) + "\n")
    print("\n".join(shots.lines), file=sys.__stderr__, flush=True)
    window._building = False
    window.close()
    os._exit(0)                     # worker threads must not hold the exit


if __name__ == "__main__":
    sys.exit(main())
