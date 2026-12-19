"""The Qt window's look follows the platform, light and dark (spec
``docs/specs/qt-native-platform-20261208.md`` Phase 1; owner RULINGS
2026-12-08t).

1. The census ratchet: no chrome ``O4_Qt_*.py`` names a color, a pixel
   font size or a font weight; they ask ``O4_Qt_Theme`` for a role.  The
   overlay files (drawn on the map, the 3D preview or imagery) keep their
   own colors, and so does a line that says why (``# own color: …``).
2. Contrast: every role a label can carry reads >= 4.5:1 on the
   window and the base of both schemes.
3. A scheme switch re-tints every tagged widget and re-renders rich text.
4. Notes follow the text size (#827).
5. Screenshots, light and dark, to ``$O4_QT_SHOTS`` when it is set
   (offscreen: our palette, not the platform's; the real platforms are
   ``.github/workflows/win-qt-screens.yml``'s).
"""

import ast
import json
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import O4_Qt_Text_Scale as QTTEXT  # noqa: E402
import O4_Qt_Theme as THEME  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QMessageBox,
    QScrollBar,
)

#: Drawn on the map, the 3D preview or imagery: colors of their own
#: (spec section 3.4), as the Mac's map keeps its own.
OVERLAY_FILES = {
    "Map", "Map_Labels", "Map_Key", "Map_Favorite", "Map_World", "Map_Legend",
    "Map_Controls", "Map_Hint", "Fly_Layer", "Patch_Overlay", "Patch_Gestures",
    "Patch_Toolbar", "Tile_Band", "Pack_Outlines", "Terrain_Relief", "Reticle",
    "Selection_Ring", "Rotate_Cursor", "Object_Inspector", "Live_Preview",
    "Theme",
}
OWN_COLOR = "# own color"
CHROME_LOOK = re.compile(
    r"""["']\#[0-9a-f]{3,8}["']"""
    r"""|color:\s*(\#|gray|grey|green|red|orange|white|black|yellow|blue)"""
    r"""|QColor\(\s*(\d|["']\#|["'][a-z]|0x)"""
    r"""|rgba?\(|font-size:\s*\d+px|font-weight|<font\s+color"""
    r"""|["'](gray|grey|green|red|orange)["']""",
    re.IGNORECASE)
CONTRAST = 4.5


def _docstring_lines(tree) -> set:
    lines = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            lines.update(range(body[0].lineno, body[0].end_lineno + 1))
    return lines


def chrome_look_lines() -> list:
    """``file:line: text`` of every chrome line that names its own look."""
    found = []
    for path in sorted(SRC.glob("O4_Qt_*.py")):
        name = path.stem[len("O4_Qt_"):]
        if name in OVERLAY_FILES or name.startswith("Preview3D"):
            continue
        text = path.read_text(encoding="utf-8")
        skip = _docstring_lines(ast.parse(text))
        for number, line in enumerate(text.splitlines(), 1):
            code = line.strip()
            if number in skip or code.startswith("#") or OWN_COLOR in line:
                continue
            if CHROME_LOOK.search(line):
                found.append("%s:%d: %s" % (path.name, number, code))
    return found


def test_no_chrome_file_names_a_color_size_or_weight():
    assert chrome_look_lines() == []


def test_the_census_sees_a_literal():
    assert CHROME_LOOK.search('label.setStyleSheet("color: gray; font-size: 11px;")')
    assert CHROME_LOOK.search('WARNING = "#D9822B"')
    assert not CHROME_LOOK.search('line.setStyleSheet("color: palette(mid);")')
    assert not CHROME_LOOK.search("# issue #827")


def _flush_deletes():
    """Run the deferred deletes: ``deleteLater`` outside an event loop
    leaves the widget alive, and every scheme change below re-tints
    every live widget (``THEME._refresh``)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    # the windows earlier test modules left behind: each would be
    # re-tinted at every appearance change here (264 s of the Linux
    # runner's Qt step, 384 s of the Windows one's 900 s)
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    _flush_deletes()
    THEME.install(app)
    yield app
    THEME.set_appearance("system")


@pytest.fixture
def appearance(qapp):
    yield THEME.set_appearance
    THEME.set_appearance("system")


def _luminance(color: QColor) -> float:
    def channel(value):
        value /= 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(color.red()) + 0.7152 * channel(color.green())
            + 0.0722 * channel(color.blue()))


def _contrast(a: QColor, b: QColor) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_every_role_reads_on_window_and_base(appearance, scheme):
    appearance(scheme)
    assert THEME._scheme() == scheme
    palette = QApplication.instance().palette()
    low = {}
    for role in THEME.ROLES:
        if role in ("tertiary", "selection"):
            continue      # the Mac's .tertiary is faint by design; selection is a fill
        for back in (QPalette.Window, QPalette.Base):
            ratio = _contrast(THEME.color(role), palette.color(back))
            if ratio < CONTRAST:
                low[(role, back.name)] = round(ratio, 2)
    assert low == {}


def test_a_scheme_switch_reaches_every_tagged_widget(appearance):
    label = THEME.tint(QLabel("warn"), "warning")
    note = THEME.note("note")
    rich = THEME.render(QLabel(), lambda: "<span style='color: %s'>x</span>"
                        % THEME.role_css("error"))
    seen = []
    for scheme in ("light", "dark", "light"):
        appearance(scheme)
        assert label.palette().color(QPalette.WindowText) == THEME.color("warning")
        assert note.palette().color(QPalette.WindowText) == THEME.color("secondary")
        assert THEME.role_css("error") in rich.text()
        seen.append(THEME.role_css("error"))
    assert seen[0] != seen[1] and seen[0] == seen[2]
    THEME.tint(label, None)
    assert not label.property(THEME.ROLE_PROPERTY) and not label.palette().resolveMask()


def test_system_takes_the_module_palette_away(appearance):
    # the platform's own palette, whatever it is: the style's standard one
    # on Fusion, the platform theme's under windows11 (#efefef, not the
    # style's #d4d0c8 -- the Windows runner, 2026-12-10)
    app = QApplication.instance()
    appearance("system")
    platform = app.palette().color(QPalette.Window)
    appearance("dark")
    assert app.palette().color(QPalette.Window).lightness() < 128
    appearance("system")
    assert THEME.appearance() == "system" and not THEME._State.own_palette
    assert app.palette().color(QPalette.Window) == platform


def test_notes_follow_the_text_size(qapp):
    note = THEME.note("a note")
    try:
        before = note.font().pointSizeF()
        QTTEXT.apply_text_scale(1.6)
        assert note.font().pointSizeF() > before
    finally:
        QTTEXT.apply_text_scale(1.0)
    assert note.font().pointSizeF() == pytest.approx(before)


def test_a_heading_is_semibold_and_keeps_its_size(qapp):
    label = THEME.heading(THEME.note("h"))
    assert label.font().weight() == label.font().Weight.DemiBold
    assert label.font().pointSizeF() == pytest.approx(THEME._caption_points())
    THEME.heading(label, False)
    assert label.font().weight() == label.font().Weight.Normal


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    import O4_Qt_GUI as GUI

    prefs = tmp_path / "prefs.json"
    prefs.write_text(json.dumps({"output_dir": str(tmp_path)}), encoding="utf-8",
                     newline="\n")
    monkeypatch.setattr(GUI, "PREFS_FILE", str(prefs))
    monkeypatch.setattr(GUI.FNAMES, "Tile_dir", str(tmp_path))
    monkeypatch.setattr(GUI, "TILE_SCAN_CACHE_FILE", str(tmp_path / "scan.json"))
    saved_stdout = sys.stdout
    win = GUI.MainWindow()
    monkeypatch.setattr(win, "refresh_tiles", lambda: None)
    try:
        yield win
    finally:
        win._building = False
        win.close()
        win.deleteLater()
        _flush_deletes()
        sys.stdout = saved_stdout
        THEME.set_appearance("system")


def _shot(widget, name):
    """``widget``'s picture; saved to ``$O4_QT_SHOTS`` when set."""
    for _ in range(6):
        QApplication.processEvents()
    image = widget.grab().toImage()
    folder = os.environ.get("O4_QT_SHOTS")
    if folder:
        os.makedirs(folder, exist_ok=True)
        image.save(os.path.join(folder, "%s.png" % name))
    return image


def _scheme_facts(window, image) -> dict:
    """What a wrong scheme is read from: the platform's answer, the
    palettes in force and the widget the edge colour was taken from."""
    edge = window.childAt(image.width() - 3, image.height() // 2)
    chain = []
    widget = edge
    while widget is not None and widget is not window:
        chain.append("%s%s" % (type(widget).__name__,
                               "[sheet]" if widget.styleSheet() else ""))
        widget = widget.parentWidget()
    app = QApplication.instance()
    return {
        "style": app.style().name(),
        "colorScheme": app.styleHints().colorScheme().name,
        "own_palette": THEME._State.own_palette,
        "app_window": app.palette().color(QPalette.Window).name(),
        "window_window": window.palette().color(QPalette.Window).name(),
        "edge_chain": "<".join(chain),
        "edge_palette": (edge.palette().color(edge.backgroundRole()).name()
                         if edge else None),
        "middle": QColor(image.pixel(image.width() // 2,
                                     image.height() // 2)).name(),
        "edge_drawn": _window_color(image).name(),
        "chrome": _window_color(image, window).name(),
    }


def _window_color(image, widget=None) -> QColor:
    """The commonest color along the picture's right edge (window chrome).

    Never a scroll bar's: windows11 draws its resting thumb as a thin
    line in its own grey, and a side column that barely scrolls has a
    thumb nearly its full height, right on the edge (the dark window
    read "#9a9a9a").  ``widget`` given, each sample steps left past any
    scroll bar there onto the chrome behind it."""
    counts = {}
    ratio = image.devicePixelRatio() or 1.0
    for y in range(0, image.height(), 7):
        x = image.width() - 3
        while widget is not None and x > 0:
            under = widget.childAt(int(x / ratio), int(y / ratio))
            if not isinstance(under, QScrollBar):
                break
            x = int(under.mapTo(widget, QPoint(0, 0)).x() * ratio) - 3
        rgb = image.pixel(max(x, 0), y)
        counts[rgb] = counts.get(rgb, 0) + 1
    return QColor(max(counts, key=counts.get))


def _colored(widget, name):
    """``widget``'s picture and its chrome colour, read while it lives."""
    image = _shot(widget, name)
    return image, _window_color(image, widget)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_window_settings_and_a_box_draw_in_the_scheme(window, scheme):
    import O4_Qt_Settings as QTSET

    window.show()
    THEME.set_appearance(scheme)
    images = {"main": _colored(window, "%s-main" % scheme)}
    facts = _scheme_facts(window, images["main"][0])
    dialog = QTSET.SettingsWindow(window.prefs, [], window.output_dir(), window)
    try:
        dialog.show()
        for key in [k for k in dialog.sidebar._keys if k]:
            dialog.sidebar.select(key)
            images["settings-" + key] = _colored(
                dialog, "%s-settings-%s" % (scheme, key))
    finally:
        dialog.close()
        dialog.deleteLater()
    box = QMessageBox(QMessageBox.Icon.Question, "Remove tile",
                      "Remove this tile from the World pack?",
                      QMessageBox.StandardButton.Cancel, window)
    box.show()
    images["box"] = _colored(box, "%s-message-box" % scheme)
    box.close()
    for name, (image, chrome) in images.items():
        assert not image.isNull() and image.width() > 50, name
        dark = chrome.lightness() < 128
        assert dark == (scheme == "dark"), "%s: %s" % (
            name, "; ".join("%s=%s" % kv for kv in facts.items()))


def test_settings_offers_the_appearance_choice(window, appearance):
    import O4_Qt_Settings as QTSET

    dialog = QTSET.SettingsWindow(window.prefs, [], window.output_dir(), window)
    try:
        combo = dialog.application_section.appearance_combo
        assert [combo.itemText(i) for i in range(combo.count())] == [
            "System", "Light", "Dark"]
        combo.setCurrentIndex(2)
        assert THEME.appearance() == "dark" and THEME._scheme() == "dark"
        assert dialog.result_prefs()[THEME.PREF_KEY] == "dark"
    finally:
        dialog.deleteLater()


#: Phase 2 (spec 4.4): chrome layouts space by the platform
#: (``THEME.space`` / ``THEME.margins``), never by a pixel literal.  The
#: one left: the empty search's drop from the top of the Settings pane.
LAYOUT_LITERAL = re.compile(
    r"set(ContentsMargins|Spacing|HorizontalSpacing|VerticalSpacing)\(\s*\d")
LAYOUT_LITERALS_KEPT = {"O4_Qt_Settings.py: self.no_results.setContentsMargins(0, 40, 0, 0)"}


def test_chrome_layouts_space_by_the_platform():
    found = set()
    for path in sorted(SRC.glob("O4_Qt_*.py")):
        name = path.stem[len("O4_Qt_"):]
        if name in OVERLAY_FILES or name.startswith("Preview3D"):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            code = line.strip()
            if LAYOUT_LITERAL.search(code) and "(0, 0, 0, 0)" not in code \
                    and not code.endswith("Spacing(0)"):
                found.add("%s: %s" % (path.name, code))
    assert found == LAYOUT_LITERALS_KEPT


def test_spacing_is_the_grid_or_the_style(qapp):
    from PySide6.QtWidgets import QStyle

    style = qapp.style()
    assert THEME.space("tight") == 4 and THEME.space("group") == 12
    assert THEME.space("indent") == (style.pixelMetric(QStyle.PM_IndicatorWidth)
                                     + style.pixelMetric(QStyle.PM_CheckBoxLabelSpacing))
    if sys.platform == "win32":
        assert THEME.space("related") == 8 and THEME.space("edge") == 16
    else:
        assert THEME.space("related") == style.pixelMetric(
            QStyle.PM_LayoutHorizontalSpacing)
    assert THEME.margins("tight") == (4, 4, 4, 4)
    assert THEME.margins(0, "tight", 0, "line") == (0, 4, 0, 2)
    with pytest.raises(ValueError):
        THEME.margins("tight", "line")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_a_resting_selection_stays_visible(appearance, scheme):
    """The Settings sidebar's selection while the search field has the
    focus: Windows' own inactive selection is the window grey."""
    from PySide6.QtWidgets import QListWidget

    appearance(scheme)
    view = THEME.keep_selection_visible(QListWidget())
    palette = view.palette()
    base = palette.color(QPalette.Base)
    resting = palette.color(QPalette.Inactive, QPalette.Highlight)
    assert _contrast(resting, base) > 1.3
    assert _contrast(palette.color(QPalette.Inactive, QPalette.HighlightedText),
                     resting) >= CONTRAST
    appearance("light" if scheme == "dark" else "dark")    # follows a switch
    assert view.palette().color(QPalette.Inactive, QPalette.Highlight) != resting
    view.deleteLater()


def test_a_forced_contrast_takes_the_windows_text(qapp):
    try:
        THEME.install(qapp, contrast=True)
        text = qapp.palette().color(QPalette.WindowText)
        for role in ("secondary", "warning", "error", "success"):
            assert THEME.color(role).rgb() == THEME._opaque(
                text, qapp.palette().color(QPalette.Window)).rgb(), role
    finally:
        THEME.install(qapp)
