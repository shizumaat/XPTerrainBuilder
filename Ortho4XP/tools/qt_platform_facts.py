"""What the platform gives the Qt window: style, color scheme, palette,
font, metrics and standard keys (spec qt-native-platform-20261208 Phase 0).

Usage (from ``Ortho4XP/``)::

    venv/bin/python tools/qt_platform_facts.py [--out FILE]

Prints one ``key  value`` line per fact for the platform it runs on (never
forced: run it on the platform's own desktop session).
``tools/qt_screens.py`` writes the same lines, plus the main window's side
column and search field readings, next to its screenshots
(``<tag>-facts.txt``); ``.github/workflows/win-qt-screens.yml`` runs both on
Windows (light and dark, each style) and Linux.  A review aid: it asserts
nothing.
"""

from __future__ import annotations

import argparse
import os
import sys

#: The standard keys the window's menus rely on (spec section 4.1).
KEYS = ("Preferences", "Quit", "HelpContents", "Redo", "Refresh", "Find")
#: The palette roles a theme module derives from (spec section 3).
ROLES = ("Window", "WindowText", "Base", "Text", "Button", "Highlight",
         "Accent", "Link", "PlaceholderText")
#: Layout metrics against the Windows 4 px grid (spec section 4.4).
METRICS = ("PM_LayoutLeftMargin", "PM_LayoutTopMargin",
           "PM_LayoutHorizontalSpacing", "PM_LayoutVerticalSpacing",
           "PM_ScrollBarExtent", "PM_SmallIconSize", "PM_ButtonIconSize",
           "PM_DefaultFrameWidth")
#: Font families whose presence decides the Windows 11 font (spec 2.1).
FAMILIES = ("Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI")


def _styles_plugins() -> list:
    """The style plugin files the Qt installation (wheel or bundle) has."""
    from PySide6.QtCore import QLibraryInfo

    folder = os.path.join(
        QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath), "styles")
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def _style_name(style) -> str:
    """The style's name, through our proxies to the platform style."""
    base = getattr(style, "baseStyle", None)
    inner = base() if callable(base) else style
    name = inner.name() or inner.metaObject().className()
    return name if inner is style else "%s (via %s)" % (
        name, style.metaObject().className())


def _hex(color) -> str:
    return color.name(color.NameFormat.HexArgb) if color.alpha() < 255 \
        else color.name()


def platform_facts(app) -> list:
    """``key  value`` lines for ``app`` (an existing QApplication)."""
    import PySide6
    from PySide6.QtCore import qVersion
    from PySide6.QtGui import QFontDatabase, QKeySequence, QPalette
    from PySide6.QtWidgets import QLineEdit, QPushButton, QStyle, QStyleFactory

    hints = app.styleHints()
    style = app.style()
    lines = [
        "platform        %s" % app.platformName(),
        "qt / pyside     %s / %s" % (qVersion(), PySide6.__version__),
        "styles          %s" % ", ".join(QStyleFactory.keys()),
        "style plugins   %s" % (", ".join(_styles_plugins()) or "(none)"),
        "style           %s" % _style_name(style),
        "color scheme    %s" % hints.colorScheme().name,
    ]
    access = getattr(hints, "accessibility", None)
    if access is not None:
        lines.append("contrast        %s" % access().contrastPreference().name)
    font = app.font()
    families = set(QFontDatabase.families())
    lines += [
        "font            %s %spt" % (font.family(), font.pointSizeF()),
        "families        %s" % ", ".join(
            "%s=%s" % (f, "yes" if f in families else "no") for f in FAMILIES),
    ]
    palette = app.palette()
    for role in ROLES:
        lines.append("palette %-16s%s" % (
            role, _hex(palette.color(QPalette.Active,
                                         getattr(QPalette.ColorRole, role)))))
    lines.append("dialog buttons  %s" % style.styleHint(
        QStyle.StyleHint.SH_DialogButtonLayout))
    for name in METRICS:
        lines.append("%-24s%s" % (name[3:], style.pixelMetric(
            getattr(QStyle.PixelMetric, name))))
    lines += [
        "button height   %d" % QPushButton("OK").sizeHint().height(),
        "field height    %d" % QLineEdit().sizeHint().height(),
    ]
    for key in KEYS:
        bindings = QKeySequence.keyBindings(getattr(QKeySequence.StandardKey, key))
        lines.append("key %-20s%s" % (key, ", ".join(
            b.toString(QKeySequence.NativeText) for b in bindings) or "(none)"))
    return lines


def _widest(widget, count=4) -> list:
    """The ``count`` descendants of ``widget`` with the widest minimum."""
    from PySide6.QtWidgets import QWidget

    rows = []
    for child in widget.findChildren(QWidget):
        if child.isVisibleTo(widget):
            hint = child.minimumSizeHint().width()
            name = child.objectName() or type(child).__name__
            text = getattr(child, "text", None)
            label = text() if callable(text) else ""
            rows.append((hint, "%s %r" % (name, str(label)[:40])))
    rows.sort(key=lambda row: -row[0])
    return rows[:count]


def window_facts(window) -> list:
    """The side column's floor and the search field's fit in ``window``
    (an O4_Qt_GUI.MainWindow): the readings behind the 1.0.618
    follow-ups (column opened at 404 px; placeholder clipped)."""
    import O4_Qt_Toolbar as QTTOOLBAR

    lines = ["side column     %d px (min %d, floor %d)" % (
        window.side_panel.width(), window.side_panel.minimumWidth(),
        window.side_column_floor.needed())]
    for scroll in window._pane_scrolls:
        content = scroll.widget()
        lines.append("  pane %-10s min %d" % (
            content.objectName() or type(content).__name__,
            content.minimumSizeHint().width()))
        for hint, name in _widest(content):
            lines.append("    %4d  %s" % (hint, name))
    edit = window.search_edit
    lines.append("search field    %d px, placeholder %d px, fit %d px" % (
        edit.width(),
        edit.fontMetrics().horizontalAdvance(edit.placeholderText()),
        QTTOOLBAR._search_field_width(edit)))
    return lines


def main(argv=None) -> int:
    _src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    if _src not in sys.path:
        sys.path.insert(0, _src)
    # the console is UTF-8 before anything prints (#171, #125)
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    text = "\n".join(platform_facts(app)) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
