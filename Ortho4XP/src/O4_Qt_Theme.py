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
from PySide6.QtWidgets import (QApplication, QLabel, QStyle, QStyleFactory,
                               QWidget)

__all__ = ["ROLES", "APPEARANCES", "APPEARANCE_LABELS", "PREF_KEY",
           "ROLE_PROPERTY", "SPACING", "install", "set_appearance",
           "appearance", "color", "role_css", "tint", "render", "caption",
           "note", "heading", "space", "margins", "keep_selection_visible"]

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

#: Layout spacing on Windows' 4 px grid (Fluent "content basics", spec
#: 4.4): ``line`` between the lines of one item (the Mac's
#: ``VStack(spacing: 2)``), ``tight`` within a row, ``related`` between
#: buttons and from a header to its control, ``label`` from a control to
#: its label, ``group`` between groups, ``edge`` from a window's edge to
#: its content, ``indent`` from a check box's or radio button's edge to
#: its text (a note under one lines up with its words).  macOS and Linux
#: read ``related`` and ``edge`` off their style, every platform reads
#: ``indent`` off its style (:func:`space`).
SPACING = {"line": 2, "tight": 4, "related": 8, "label": 12, "group": 12,
           "edge": 16, "indent": 24}
_STYLE_SPACING = {"related": QStyle.PM_LayoutHorizontalSpacing,
                  "edge": QStyle.PM_LayoutLeftMargin}
#: An unfocused or inactive selection: the selection over the base at
#: this opacity (Windows' own is the window grey, #f0f0f0 on white).
_RESTING_SELECTION_ALPHA = 0.35

#: The dynamic property naming a tinted widget's role (``""``: none).
ROLE_PROPERTY = "o4_theme_role"
_RENDER_PROP = "o4_theme_render"
_SELECTION_PROP = "o4_theme_selection"
_SCHEMES = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}


class _State:
    appearance = "system"
    own_palette = False               # or the scheme ours shows
    sentinel = None
    contrast = None                   # None: the platform's; True/False forced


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


def install(app, appearance: str = "system", style: Optional[str] = None,
            contrast: Optional[bool] = None) -> None:
    """Choose the window's style (``style`` names one; None: the
    platform's, see above), apply ``appearance`` and follow the OS.  Call
    right after the QApplication exists, before the first widget and
    before any proxy style wraps it.  ``contrast`` True takes the
    Contrast-theme look whatever the platform says (the screenshot tool's
    forced high-contrast palette); None follows the platform."""
    _State.contrast = contrast
    style = style or _platform_style()
    if style:
        if app.setStyle(style) is None:
            print("Qt style %r is not available; keeping %r"
                  % (style, app.style().name()))
    if _State.sentinel is None:
        _State.sentinel = _Sentinel()
        app.styleHints().colorSchemeChanged.connect(
            lambda _value: (_sync_palette(recheck=True), _refresh()))
    set_appearance(appearance)


def set_appearance(value: str, root=None) -> None:
    """System (follow the OS), Light or Dark; applied at once.  ``root``
    (a window being built) re-tints only that window's widgets: a new
    window never restyles every other live widget (the suite's windows
    made each new one slower, 9 s a window on the Windows runner)."""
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
    _refresh(root)


def appearance() -> str:
    """The Appearance in force: one of :data:`APPEARANCES`."""
    return _State.appearance


def _sync_palette(recheck: bool = False) -> None:
    """Install the module's palette where the platform did not give the
    scheme asked for; take it away where it now does.

    A platform can take the request (``colorScheme()`` answers it) and
    still paint the other scheme: a QPA without a real theme (offscreen
    on the Windows runner) records the scheme but never re-polishes the
    palette, so the window stayed light in Dark.  The palette in force
    is the witness, not the answer.  ``recheck``: the platform's scheme
    changed, so a palette of ours is taken away to see whether the
    platform's own now shows the scheme."""
    app = QApplication.instance()
    name = _State.appearance if _State.appearance in _SCHEMES else None
    if _State.own_palette == name and not recheck:
        return                           # ours already shows it
    _drop_own_palette(app)               # never judge by our own palette
    if name is None:
        return
    if (app.styleHints().colorScheme() != _SCHEMES[name]
            or _scheme() != name):
        _State.own_palette = name
        app.setPalette(_palette(name))


def _drop_own_palette(app) -> None:
    if _State.own_palette:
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
    if _State.contrast is not None:
        return _State.contrast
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


def space(name: str) -> int:
    """The spacing ``name`` of :data:`SPACING` in px: the Fluent value on
    Windows, the style's own layout metric elsewhere where it has one;
    ``indent`` is the style's check box indicator and its gap."""
    metric = _STYLE_SPACING.get(name)
    app = QApplication.instance()
    if name == "indent" and app is not None:
        style = app.style()
        return (style.pixelMetric(QStyle.PM_IndicatorWidth)
                + style.pixelMetric(QStyle.PM_CheckBoxLabelSpacing))
    if metric is not None and app is not None and sys.platform != "win32":
        value = app.style().pixelMetric(metric)
        if value >= 0:
            return value
    return SPACING[name]


def margins(*names) -> tuple:
    """``setContentsMargins`` arguments from :data:`SPACING` names (0 for
    none): one name for all four sides, else left, top, right, bottom."""
    if len(names) == 1:
        names = names * 4
    if len(names) != 4:
        raise ValueError("one name or four: %r" % (names,))
    return tuple(space(name) if name else 0 for name in names)


def keep_selection_visible(view):
    """Keep ``view``'s selection readable while another control has the
    focus or the window is in the background: Windows' own inactive
    selection is the window grey (#f0f0f0 on #ffffff light, #1e1e1e on
    #2d2d2d dark, Fusion and windows11), which reads as no selection.
    The resting selection is the platform's selection over the base;
    the text stays the base's.  Follows every scheme change.  Returns
    ``view``."""
    view.setProperty(_SELECTION_PROP, True)
    _apply_selection(view)
    return view


def _apply_selection(view) -> None:
    palette = _app_palette()
    selection = palette.color(QPalette.Active, QPalette.Highlight)
    text = palette.color(QPalette.Active, QPalette.HighlightedText)
    if not _high_contrast():
        selection = _opaque(selection, palette.color(QPalette.Active,
                                                     QPalette.Base),
                            _RESTING_SELECTION_ALPHA)
        text = palette.color(QPalette.Active, QPalette.Text)
    own = QPalette()                   # only these roles; the rest inherit
    own.setColor(QPalette.Inactive, QPalette.Highlight, selection)
    own.setColor(QPalette.Inactive, QPalette.HighlightedText, text)
    view.setPalette(own)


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


def _refresh(root=None) -> None:
    """Re-tint every tagged widget and re-render every rich-text one
    (``root`` given: that widget and its descendants only).

    First every widget with a style sheet takes it again: under a style
    sheet a widget and its subtree keep the palette they were polished
    with when the application's changes (measured offscreen, PySide6
    6.11.1: the side column stayed light in dark)."""
    widgets = (QApplication.allWidgets() if root is None
               else [root, *root.findChildren(QWidget)])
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
            if widget.property(_SELECTION_PROP):
                _apply_selection(widget)
            html = widget.property(_RENDER_PROP)
            if callable(html):
                widget.setText(html())
        except RuntimeError:
            pass                       # deleted mid-walk
