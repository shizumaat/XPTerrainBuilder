"""Settings ▸ General's app-level sections, as the Mac app shows them (#1267).

``SettingsView.swift``'s GeneralPane, section for section:

* **Application** — the version, the X-Plane folder's status, and the data
  folder with its chooser (#1266: the folder the Mac app uses too).
* **Build Engine** — which engine runs, its version, the runtime, the
  imagery provider count and where the config schema comes from.

Provider Accounts follows them (``O4_Qt_Settings._ProviderSignInSection``).
The Appearance row is the Mac's System / Light / Dark picker
(RULINGS 2026-12-08t); :mod:`O4_Qt_Theme` applies it.  Building these
never touches the network.
"""

import os
import sys

import O4_Build_Info as BUILD
import O4_File_Names as FNAMES
import O4_Qt_Theme as THEME
import O4_Settings_Model as SM
from O4_Qt_Widgets import ElidedRowLabel
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

__all__ = ["ApplicationSection", "BuildEngineSection", "SECTION_TITLES",
           "app_version"]

#: The General sections above the engine defaults, in the Mac app's order.
SECTION_TITLES = ("Application", "Build Engine", "Provider Accounts")


ENGINE_FOOTER = (
    "XPTerrainBuilder ships with its own build engine (derived from "
    "Ortho4XP) and uses it by default.")
RESTART_NOTE = "XPTerrainBuilder uses this folder the next time it starts."

def app_version():
    """The app version the Mac app's Settings shows (``AppVersion.current``)."""
    return BUILD.app_version()


def _header(layout, title):
    label = QLabel("<b>%s</b>" % title)
    label.setContentsMargins(*THEME.margins(0, "group", 0, "line"))
    layout.addWidget(label)
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: palette(mid);")
    layout.addWidget(line)
    return label


def _row(layout, title, *widgets):
    """A named row; returns its name label (hidden with an empty value).
    A ``None`` among ``widgets`` takes the rest of the row as space."""
    row = QHBoxLayout()
    name = QLabel(title)
    name.setMinimumWidth(130)
    row.addWidget(name)
    for widget in widgets:
        if widget is None:
            row.addStretch(1)
            continue
        row.addWidget(widget, 1 if isinstance(widget, QLabel) else 0)
    layout.addLayout(row)
    return name


def _value(text="", role=None):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return THEME.tint(label, role)


class _Section(QWidget):
    """A titled block; :meth:`matches` serves the settings search."""

    title = ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.header = _header(self.layout_, self.title)
        self._haystack = self.title.lower()

    def _searchable(self, *words):
        self._haystack += " " + " ".join(words).lower()

    def matches(self, query):
        return query in self._haystack


class ApplicationSection(_Section):
    title = "Application"
    #: The Appearance the user picked (one of ``O4_Qt_Theme.APPEARANCES``),
    #: already applied; the Settings window remembers it.
    appearance_changed = Signal(str)

    def __init__(self, xplane_dir="", parent=None, appearance="system"):
        super().__init__(parent)
        self.version_label = _value("XPTerrainBuilder %s" % app_version())
        self.version_label.setToolTip("Include this when reporting a problem.")
        _row(self.layout_, "Version", self.version_label)

        self.xplane_label = _value()
        self.xplane_status = _value()
        _row(self.layout_, "X-Plane Folder", self.xplane_label)
        # Only with a folder to judge: no folder, no Status row (the
        # label stood alone over nothing).
        self.xplane_status_name = _row(self.layout_, "Status", self.xplane_status)
        self.set_xplane(xplane_dir)

        # One line, its middle elided (the Mac's pathText): a wrapped
        # path broke after "C:".  The tooltip has it whole.
        self.data_label = ElidedRowLabel(
            FNAMES.current_data_root(), elide=Qt.ElideMiddle)
        self.data_label.setMinimumWidth(1)
        self.data_button = QPushButton("Choose…")
        self.data_button.clicked.connect(self.choose_data_folder)
        _row(self.layout_, "Data Folder", self.data_label, self.data_button)
        self.data_note = THEME.caption(_value())
        self.data_note.setVisible(False)
        self.layout_.addWidget(self.data_note)
        self.appearance_combo = QComboBox()
        for key in THEME.APPEARANCES:
            self.appearance_combo.addItem(THEME.APPEARANCE_LABELS[key], key)
        if appearance in THEME.APPEARANCES:
            self.appearance_combo.setCurrentIndex(
                THEME.APPEARANCES.index(appearance))
        self.appearance_combo.currentIndexChanged.connect(self._appearance_picked)
        _row(self.layout_, "Appearance", self.appearance_combo, None)
        self._searchable("version x-plane folder data folder storage "
                         "appearance light dark mode theme")

    def _appearance_picked(self, _index):
        value = self.appearance_combo.currentData()
        THEME.set_appearance(value)
        self.appearance_changed.emit(value)

    def set_xplane(self, path):
        """Show ``path`` and the SAME verdict Build uses (beta plan §1 B2)."""
        path = (path or "").strip()
        self.xplane_label.setText(path or "Not set")
        problem = SM.xplane_install_problem(path) if path else None
        self.xplane_status.setVisible(bool(path))
        self.xplane_status_name.setVisible(bool(path))
        self.xplane_status.setText(problem or "Looks like an X-Plane installation")
        THEME.tint(self.xplane_status, "warning" if problem else "success")

    def choose_data_folder(self):
        start = FNAMES.current_data_root()
        chosen = QFileDialog.getExistingDirectory(self, "Choose a Data Folder", start)
        if chosen:
            self.adopt_data_folder(chosen)

    def adopt_data_folder(self, path):
        """Remember ``path`` for both apps' next launch; refuse an unusable one."""
        path = os.path.abspath(os.path.expanduser(path))
        problem = FNAMES.data_root_problem(path)
        if problem:
            QMessageBox.warning(
                self, "Folder not usable",
                "XPTerrainBuilder cannot write to this folder:\n\n%s\n\n%s"
                % (path, problem))
            return False
        FNAMES.write_data_root_pointer(path)
        self.data_label.setText(path)
        pending = os.path.normcase(path) != os.path.normcase(
            FNAMES.current_data_root())
        self.data_note.setText(RESTART_NOTE)
        self.data_note.setVisible(pending)
        return True


class BuildEngineSection(_Section):
    title = "Build Engine"

    def __init__(self, parent=None):
        super().__init__(parent)
        info = BUILD.build_info()
        frozen = FNAMES.is_frozen_app()
        _row(self.layout_, "Engine", _value(
            "Bundled with the app" if frozen
            else "This checkout: %s" % os.path.abspath(".")))
        _row(self.layout_, "Status", _value("Engine %s" % info.engine, "success"))
        _row(self.layout_, "Runtime", _value(
            "Self-contained — no Python setup needed" if frozen
            else "Python %d.%d — %s" % (sys.version_info[0], sys.version_info[1],
                                        sys.executable),
            "success"))
        self.providers_label = _value(self._providers_text(), "secondary")
        _row(self.layout_, "Imagery Providers", self.providers_label)
        _row(self.layout_, "Config Schema", _value(
            "From engine %s" % info.engine, "secondary"))
        footer = THEME.caption(_value(ENGINE_FOOTER))
        self.layout_.addWidget(footer)
        self._searchable("engine status runtime python imagery providers schema")

    @staticmethod
    def _providers_text():
        try:
            import O4_Imagery_Utils as IMG
        except Exception:
            return "Not loaded"
        count = len(getattr(IMG, "providers_dict", {}) or {})
        return "{:,} available".format(count)
