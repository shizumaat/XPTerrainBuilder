"""The Qt window's look: its style, light or dark, and the colors that
carry a meaning (spec ``docs/specs/qt-native-platform-20261208.md``
sections 2-3; owner RULINGS 2026-12-08t).

The Mac app decides WHAT is shown; the platform decides HOW it looks.
This module is the one place the Qt window chooses a style, follows or
pins the color scheme (the Mac's Settings ▸ General ▸ Appearance:
System / Light / Dark), and names a color.  No other chrome file holds a
color literal (``tests/test_qt_theme.py``); they ask for a ROLE:

* ``secondary``/``tertiary`` -- the Mac's ``.secondary``/``.tertiary``;
* ``warning``/``error``/``success`` -- the Mac's orange/red/green, in the
  platform's hue (Windows' amber, red and green; WinUI 3 values);
* ``accent``/``link``/``selection`` -- the platform palette's own.

Styles (Phase 0, run 48200254223): ``windows11`` on Windows 11, Fusion on
Windows 10 (``windowsvista`` never turns dark); both follow Windows'
"app mode" themselves.  Linux keeps its platform's style.  Where the
platform cannot give the scheme asked for (Linux without a desktop
theme, the ``offscreen`` platform of the tests), the module installs its
own Fluent-valued palette.  A Contrast theme (high contrast) replaces
every role by the system's own text, highlight and link colors.
"""

import sys
from typing import Callable, Optional

import O4_Qt_Text_Scale as QTTEXT
from PySide6.QtCore import QEvent, QOperatingSystemVersion, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QStyleFactory, QWidget

__all__ = ["ROLES", "APPEARANCES", "APPEARANCE_LABELS", "PREF_KEY",
           "ROLE_PROPERTY", "install", "set_appearance", "appearance", "color",
           "role_css", "tint", "render", "caption", "note", "heading"]

ROLES = ("secondary", "tertiary", "warning", "error", "success",
         "accent", "link", "selection")
#: The Mac's ``AppearanceSetting`` (XPTerrainBuilderApp.swift), in order.
APPEARANCES = ("system", "light", "dark")
APPEARANCE_LABELS = {"system": "System", "light": "Light", "dark": "Dark"}
PREF_KEY = "appearance"            # Qt prefs; the Mac's key is "Appearance"

#: The fixed hues, (light, dark): WinUI 3's caution / critical / success
#: foregrounds, >= 4.5:1 on Fluent's light and dark window and base.
_HUES = {
    "warning": ("#9D5D00", "#FCE100"),
    "error": ("#C42B1C", "#FF99A4"),
    "success": ("#0F7B0F", "#6CCB5F"),
}
#: Secondary text: the window text at this opacity over the window.
_SECONDARY_ALPHA = {"light": 0.606, "dark": 0.786}
#: Notes are the platform's Caption: body x 12/14, never under 9 pt.
_CAPTION_RATIO, _CAPTION_FLOOR = 12.0 / 14.0, 9.0

#: Fluent-valued palettes, used only where the platform gives none.
_PALETTES = {
    "light": {
        "Window": "#F3F3F3", "WindowText": "#1A1A1A", "Base": "#FFFFFF",
        "AlternateBase": "#F9F9F9", "Text": "#1A1A1A", "Button": "#FBFBFB",
        "ButtonText": "#1A1A1A", "BrightText": "#FFFFFF",
        "Light": "#FFFFFF", "Midlight": "#EDEDED", "Mid": "#C8C8C8",
        "Dark": "#A0A0A0", "Shadow": "#767676",
        "Highlight": "#005FB8", "HighlightedText": "#FFFFFF",
        "Accent": "#005FB8", "Link": "#005FB8", "LinkVisited": "#6B2FBA",
        "ToolTipBase": "#F9F9F9", "ToolTipText": "#1A1A1A",
        "PlaceholderText": "#6E6E6E", "_disabled": "#A0A0A0",
    },
    "dark": {
        "Window": "#202020", "WindowText": "#FFFFFF", "Base": "#2C2C2C",
        "AlternateBase": "#323232", "Text": "#FFFFFF", "Button": "#2D2D2D",
        "ButtonText": "#FFFFFF", "BrightText": "#FFFFFF",
        "Light": "#454545", "Midlight": "#3A3A3A", "Mid": "#4A4A4A",
        "Dark": "#141414", "Shadow": "#000000",
        "Highlight": "#60CDFF", "HighlightedText": "#000000",
        "Accent": "#60CDFF", "Link": "#60CDFF", "LinkVisited": "#C3A5FF",
        "ToolTipBase": "#2C2C2C", "ToolTipText": "#FFFFFF",
        "PlaceholderText": "#9D9D9D", "_disabled": "#787878",
    },
}

#: The dynamic property naming a tinted widget's role (``""``: none).
ROLE_PROPERTY = "o4_theme_role"
_RENDER_PROP = "o4_theme_render"
_SCHEMES = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}


class _State:
    appearance = "system"
    own_palette = False
    sentinel = None


class _Sentinel(QWidget):
    """Never shown: hears the application's palette change (the OS went
    dark, a Contrast theme, our own palette) and re-tints."""

    def event(self, event):  # noqa: D401 (Qt's name)
        if event.type() == QEvent.ApplicationPaletteChange:
            _refresh()
        return super().event(event)


def _platform_style() -> Optional[str]:
    """The style key this platform's users should see, or None to keep
    the platform's own choice (Linux: Fusion unless the desktop's)."""
    keys = [key.lower() for key in QStyleFactory.keys()]
    if sys.platform == "win32":
        win11 = (QOperatingSystemVersion.current()
                 >= QOperatingSystemVersion.Windows11)
        return "windows11" if win11 and "windows11" in keys else "Fusion"
    if sys.platform.startswith("linux"):
        app = QApplication.instance()
        current = app.style().name().lower() if app is not None else ""
        return "Fusion" if current in ("", "windows") else None
    return None


def install(app, appearance: str = "system", style: Optional[str] = None
            ) -> None:
    """Choose the window's style (``style`` names one; None: the
    platform's, see above), apply ``appearance`` and follow the OS.  Call
    right after the QApplication exists, before the first widget and
    before any proxy style wraps it."""
    style = style or _platform_style()
    if style:
        if app.setStyle(style) is None:
            print("Qt style %r is not available; keeping %r"
                  % (style, app.style().name()))
    if _State.sentinel is None:
        _State.sentinel = _Sentinel()
        app.styleHints().colorSchemeChanged.connect(
            lambda _value: (_sync_palette(), _refresh()))
    set_appearance(appearance)


def set_appearance(value: str) -> None:
    """System (follow the OS), Light or Dark; applied at once."""
    app = QApplication.instance()
    _State.appearance = value if value in APPEARANCES else "system"
    if app is None:
        return
    hints = app.styleHints()
    if _State.appearance == "system":
        hints.unsetColorScheme()
    else:
        hints.setColorScheme(_SCHEMES[_State.appearance])
    _sync_palette()
    _refresh()


def appearance() -> str:
    """The Appearance in force: one of :data:`APPEARANCES`."""
    return _State.appearance


def _sync_palette() -> None:
    """Install the module's palette where the platform did not give the
    scheme asked for; take it away where it now does."""
    app = QApplication.instance()
    wanted = _SCHEMES.get(_State.appearance)
    needed = wanted is not None and app.styleHints().colorScheme() != wanted
    if needed:
        _State.own_palette = True
        app.setPalette(_palette(_State.appearance))
    elif _State.own_palette:
        _State.own_palette = False
        app.setPalette(QPalette())       # back to the style's own


def _palette(name: str) -> QPalette:
    values = _PALETTES[name]
    palette = QPalette()
    for role, value in values.items():
        if not role.startswith("_"):
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(value))
    disabled = QColor(values["_disabled"])
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, disabled)
    return palette


def _app_palette() -> QPalette:
    app = QApplication.instance()
    return app.palette() if app is not None else QPalette()


def _opaque(color: QColor, over: QColor, alpha: float = 1.0) -> QColor:
    """``color`` at ``alpha`` (times its own) composited over ``over``."""
    a = alpha * color.alphaF()
    return QColor(*(round(a * getattr(color, c)() + (1 - a) * getattr(over, c)())
                    for c in ("red", "green", "blue")))


def _scheme() -> str:
    """``"light"`` or ``"dark"``: what the window shows now (read from the
    palette in force, so a platform's own dark counts)."""
    return "dark" if _app_palette().color(QPalette.Window).lightness() < 128 \
        else "light"


def _high_contrast() -> bool:
    app = QApplication.instance()
    if app is None:
        return False
    hints = app.styleHints()            # held: the hints own accessibility()
    access = hints.accessibility()
    return access.contrastPreference() == Qt.ContrastPreference.HighContrast


def color(role: str) -> QColor:
    """The color of ``role`` (one of :data:`ROLES`) in the scheme in force."""
    palette = _app_palette()
    window = palette.color(QPalette.Window)
    text = _opaque(palette.color(QPalette.WindowText), window)
    if role == "accent":
        return QColor(palette.color(QPalette.Accent))
    if role == "link":
        return QColor(palette.color(QPalette.Link))
    if role == "selection":
        return QColor(palette.color(QPalette.Highlight))
    if _high_contrast():
        return text
    if role == "tertiary":
        return _opaque(palette.color(QPalette.Disabled, QPalette.WindowText),
                       window)
    current = _scheme()
    if role == "secondary":
        return _opaque(text, window, _SECONDARY_ALPHA[current])
    return QColor(_HUES[role][current == "dark"])


def role_css(role: str) -> str:
    """``#rrggbb`` of ``role``, for rich text (re-rendered by :func:`render`)."""
    return color(role).name()


def _apply(widget, role: str) -> None:
    palette = QPalette()               # only these roles; the rest inherit
    if role:
        value = color(role)
        for group in (QPalette.Active, QPalette.Inactive):
            for which in (QPalette.WindowText, QPalette.Text,
                          QPalette.ButtonText):
                palette.setColor(group, which, value)
    widget.setPalette(palette)


def tint(widget, role: Optional[str]):
    """Color ``widget``'s text by ``role`` (None or "" takes the tint off);
    it follows every scheme change.  Returns ``widget``."""
    widget.setProperty(ROLE_PROPERTY, role or "")
    _apply(widget, role or "")
    return widget


def render(label, html: Callable[[], str]):
    """Set ``label``'s rich text from ``html()`` now and again at every
    scheme change (for text that embeds :func:`role_css`).  Returns it."""
    label.setProperty(_RENDER_PROP, html)
    label.setText(html())
    return label


def _caption_points() -> float:
    """The note size at Actual Size: the platform's Caption."""
    return max(_CAPTION_FLOOR, QTTEXT.base_points() * _CAPTION_RATIO)


def caption(widget, role: Optional[str] = "secondary"):
    """Give ``widget`` the note look: caption size following the text
    size (#827), tinted ``role`` (None: the window's text color)."""
    QTTEXT.size_text(widget, points=_caption_points())
    return tint(widget, role)


def note(text: str = "", role: Optional[str] = "secondary") -> QLabel:
    """A wrapping :func:`caption` label."""
    label = QLabel(text)
    label.setWordWrap(True)
    return caption(label, role)


def heading(widget, on: bool = True):
    """Make ``widget``'s font semibold (Windows' emphasis; bold
    elsewhere reads the same), or regular again with ``on`` False; its
    size still follows the text scale."""
    font = QFont(widget.font())        # keeps what the widget set itself
    font.setWeight(QFont.DemiBold if on else QFont.Normal)
    widget.setFont(font)
    return widget


def _refresh() -> None:
    """Re-tint every tagged widget and re-render every rich-text one.

    First every widget with a style sheet takes it again: under a style
    sheet a widget and its subtree keep the palette they were polished
    with when the application's changes (measured offscreen, PySide6
    6.11.1: the side column stayed light in dark)."""
    widgets = QApplication.allWidgets()
    for widget in widgets:
        try:
            sheet = widget.styleSheet()
            if sheet:
                widget.setStyleSheet(sheet)
        except RuntimeError:
            pass                       # deleted mid-walk
    for widget in widgets:
        try:
            role = widget.property(ROLE_PROPERTY)
            if role:
                _apply(widget, role)
            html = widget.property(_RENDER_PROP)
            if callable(html):
                widget.setText(html())
        except RuntimeError:
            pass                       # deleted mid-walk
