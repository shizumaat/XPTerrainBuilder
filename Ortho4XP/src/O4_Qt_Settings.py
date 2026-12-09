"""Categorized settings window for the Ortho4XP Qt UI — the BLENDED view,
laid out like the Mac app's Settings (``SettingsView.swift``, the layout
authority, #1244).

A sidebar (O4_Qt_Settings_Sidebar): the search field over the list —
General, Selected Overrides (while the selected tiles override
something), the "Engine" header and the categories.  The pane beside it
shows the chosen entry; a search query shows the matching rows of every
category instead.  One sheet, no scope toggle (docs: Option C,
2026-07-16): with tiles selected every tile-scope row shows the
selection's EFFECTIVE value; an overridden one is listed again in
"Selected Overrides" with a revert button (O4_Qt_Settings_Overrides) —
on top of its category's pane, and in the Selected Overrides pane with
every other override, grouped by category.  Each category's Expert rows
sit collapsed under "Expert (n)" (O4_Qt_Settings_Expert).

Changes apply IMMEDIATELY (Apple Human Interface Guidelines style):
tile-row edits write sparse overrides through
:func:`O4_Settings_Model.write_tile` (a value equal to the inherited one
REMOVES the override), app/global edits write the global config and
apply to the running app, and the dialog's Close button just closes.  All
file/value semantics live in O4_Settings_Model (headless, tested); this
module is presentation and interaction only.

Where the Mac pattern would feel foreign on Windows/Linux the window
keeps the platform's (``test_qt_layout_parity``): a QDialogButtonBox
Close button (the Mac window has none; a modal dialog needs one), and no
sidebar icons (SF Symbols are Mac-only).
"""

import re
import weakref

import O4_Airport_Detail as AIRPORT_DETAIL
import O4_Cfg_Migrations as CFG_MIGRATIONS
import O4_File_Names as FNAMES
import O4_Qt_Airport_Detail as QTDETAIL
import O4_Qt_Inset_Providers as QTINSETS
import O4_Qt_Library_Storage as QTLIBSTORE
import O4_Qt_Settings_Expert as EXPERT
import O4_Qt_Settings_General as GENERAL
import O4_Qt_Settings_Overrides as OVERRIDES
import O4_Qt_Settings_Sidebar as SIDEBAR
import O4_Qt_Theme as THEME
import O4_Settings_Model as SM
import O4_Settings_Presets as PRESETS
import O4_Settings_Selection as SEL
from O4_Qt_Preset_Cards import PresetCards
from O4_Qt_Settings_Selection import SelectionEdits
from O4_Qt_Widgets import (
    ElidedRowLabel,
    SqueezableLineEdit,
    shrink_in_row,
    wrap_and_never_widen,
)
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

#: The Detail row's help (the Mac app's Settings picker says the same).
DETAIL_HELP = ("More detail means sharper imagery and much larger downloads: "
               "one step (one ZL) \u2248 4\u00d7 the data. Most sources top out "
               "below ZL21 \u2014 the map's zoom badge shows each source's "
               "ceiling.")
PATH_SUFFIXES = ("_dir", "_src", "_path", "_src_alternate")
#: An empty path field's placeholder (the Mac's words).
NOT_SET = "Not set"
#: General's settings section (the Mac GeneralPane's Section title).
ENGINE_DEFAULTS_TITLE = "Engine Defaults"


def _is_path_setting(setting):
    return setting.name.endswith(PATH_SUFFIXES) or setting.name in (
        "xplane_dir",
        "output_dir",
        "custom_overlay_src",
        "custom_dem",
    )


def html_escape(text):
    """Escape &, <, > so provider-supplied text is safe as rich text."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


_URL_IN_TEXT = re.compile(r"(https?://[^\s<>]+)")


def _linkify_urls(escaped_text):
    """Turn bare http(s) URLs in already-escaped text into <a> links."""
    return _URL_IN_TEXT.sub(
        lambda match: '<a href="%s">%s</a>'
        % (match.group(1), match.group(1)),
        escaped_text,
    )


class _SettingRow(QWidget):
    """One label + control + description row, a revert button (shown
    only in a Selected Overrides listing), and immediate-apply commit
    signalling (the Mac's ``ConfigItemRow``)."""

    committed = Signal(object)               # row (value already validated)
    shown = Signal()                         # the shown value was refreshed
    revert_requested = Signal(str)           # setting name

    def __init__(self, setting, parent=None, tiles=()):
        super().__init__(parent)
        self.setting = setting
        self._mixed = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*THEME.margins("related", "tight", "related", "tight"))
        lay.setSpacing(THEME.space("line"))

        top = QHBoxLayout()
        # The row NAME would be the biggest per-row floor (184 px on
        # macOS, ~276 px on the Windows runner), and a settings sheet is
        # 100+ such rows: it takes the row's free width and WRAPS into it
        # (the Mac's LabeledContent), never flooring the row — eliding
        # hid the end of a question ("… come fr…") in the narrower
        # search results.  The tooltip is the row's explanation.
        self.name_label = wrap_and_never_widen(
            QLabel(setting.label), setting.hint or setting.name)
        top.addWidget(self.name_label, 1)
        # The selected tiles disagree on this setting (#1549).
        self.conflict_tag = QLabel(SEL.CONFLICT_TEXT)
        THEME.heading(THEME.caption(self.conflict_tag, "warning"))
        self.conflict_tag.setToolTip(
            "The selected tiles use different values. A change applies "
            "to all of them, after you confirm.")
        self.conflict_tag.setVisible(False)
        shrink_in_row(self.conflict_tag)   # beside a stretch (#2413)
        top.addWidget(self.conflict_tag)

        # base_elevation_source's choices are files (Providers/Elevation/
        # *.elv), not registry values — enumerate them into a combo.
        dynamic_values = (
            SM.elevation_source_options()
            if setting.name == "base_elevation_source"
            else None
        )
        if setting.name == "airport_elevation_providers":
            # #2395: the engine's inset providers covering the selection.
            self.control = QTINSETS.InsetProvidersPicker(tiles)
            self.control.changed.connect(self._commit)
        elif setting.vtype is bool:
            self.control = QCheckBox()
            self.control.toggled.connect(self._commit)
        elif setting.values or dynamic_values:
            # Menu shows the human-readable title; the raw config value
            # rides along as item data so storage never sees the label.
            self.control = QComboBox()
            for raw in setting.values or dynamic_values:
                label = (
                    "Auto — best available source"
                    if dynamic_values and raw == "auto"
                    else setting.label_for(raw)
                )
                self.control.addItem(label, raw)
            # As wide as its longest choice (owner 2026-12-08T17:52Z:
            # squeezed to 8 characters, "Auto + coastline b" clipped):
            # the name beside it elides instead, and the window's
            # content clamp counts this width (_clamp_width_to_content).
            self.control.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            self.control.currentIndexChanged.connect(self._commit)
        else:
            # PREFERS the same width the fixed one had (identical form
            # on screen), but may give way before the window does.
            self.control = SqueezableLineEdit(
                280 if _is_path_setting(setting) else 110
            )
            # Free-text commits when editing FINISHES (Enter / focus out),
            # so half-typed numbers are never written.
            self.control.editingFinished.connect(self._commit)
        top.addWidget(self.control)
        if isinstance(self.control, QLineEdit) and _is_path_setting(setting):
            browse = QPushButton("…")
            browse.setFixedWidth(28)
            browse.clicked.connect(self._browse)
            top.addWidget(browse)
        # Revert to the global value: shown only while the row sits in
        # Selected Overrides (the Mac's ConfigItemRow(showsRevert:)).
        self.revert_button = OVERRIDES.revert_button()
        self.revert_button.clicked.connect(
            lambda: self.revert_requested.emit(self.setting.name))
        top.addWidget(self.revert_button)
        lay.addLayout(top)

        # The grey lines under the name (issue #823): the one-line summary
        # and the recommended value — or, in Expert, the cfg name — then,
        # for an Expert row only, the registry's full hint.  Outside Expert
        # the full hint is the tooltip.
        for text in (setting.secondary_text(),
                     setting.hint if setting.advanced else ""):
            if not text:
                continue
            desc = QLabel(text)
            desc.setToolTip(setting.hint)
            # Word wrap alone still floors the row at the longest
            # unbreakable run (a URL, a path): 156 px on macOS here.
            wrap_and_never_widen(desc)
            THEME.caption(desc)
            desc.setContentsMargins(*THEME.margins("indent", 0, 0, 0))
            lay.addWidget(desc)
        # The engine's words for a costly value (Setting.warning_for; the
        # Mac row shows the same field), shown while that value is chosen.
        self.warning_label = QLabel("")
        wrap_and_never_widen(self.warning_label)
        THEME.caption(self.warning_label, "warning")
        self.warning_label.setContentsMargins(*THEME.margins("indent", 0, 0, 0))
        self.warning_label.setVisible(False)
        lay.addWidget(self.warning_label)

        self._search_blob = (
            "%s %s %s %s %s" % (
                setting.label,
                setting.name,
                setting.summary,
                setting.hint,
                " ".join(title for _, title in setting.value_labels),
            )
        ).lower()

    # -- value plumbing -------------------------------------------------
    def value(self):
        if isinstance(self.control, QTINSETS.InsetProvidersPicker):
            return self.control.value()
        if isinstance(self.control, QCheckBox):
            return "True" if self.control.isChecked() else "False"
        if isinstance(self.control, QComboBox):
            return self.control.currentData()
        return self.control.text().strip()

    def set_value(self, text):
        self._mixed = False
        self.conflict_tag.setVisible(False)
        self.control.blockSignals(True)
        if isinstance(self.control, QTINSETS.InsetProvidersPicker):
            self.control.set_value(text)
        elif isinstance(self.control, QCheckBox):
            self.control.setTristate(False)
            self.control.setChecked(str(text).strip() in ("True", "true", "1"))
        elif isinstance(self.control, QComboBox):
            index = self.control.findData(str(text))
            if index < 0:
                # A stored value that is not one of the combo's own: a
                # LEGACY scalar of a setting that used to be a bool and is
                # now a three-valued enum (``airport_elevation_insets``
                # since 2026-09-18, ``auto_patch`` before it).  SM.coerce
                # carries the one legacy map (RULINGS 2026-09-18e), so the
                # menu selects the mode the config really means instead of
                # silently sitting on item 0 ("Off").
                try:
                    (ok, normalized, _) = SM.coerce(self.setting.name, str(text))
                except KeyError:
                    ok = False
                if ok:
                    index = self.control.findData(normalized)
            if index >= 0:
                self.control.setCurrentIndex(index)
        else:
            # An empty path reads "Not set" (the Mac's ConfigPathRow),
            # never an empty box.
            self.control.setPlaceholderText(
                NOT_SET if _is_path_setting(self.setting) else "")
            self.control.setText(str(text))
        self.control.blockSignals(False)
        self.mark_valid()
        self.refresh_note()

    def set_mixed(self):
        """Display the multi-tile MIXED state: the selected tiles disagree.

        The control goes value-less (blank text / dash menu / partial
        checkmark); the first user edit replaces the mixed state with one
        value for every selected tile.
        """
        self._mixed = True
        self.conflict_tag.setVisible(True)
        self.control.blockSignals(True)
        if isinstance(self.control, QTINSETS.InsetProvidersPicker):
            self.control.set_mixed()
        elif isinstance(self.control, QCheckBox):
            self.control.setTristate(True)
            self.control.setCheckState(Qt.PartiallyChecked)
        elif isinstance(self.control, QComboBox):
            self.control.setPlaceholderText(SEL.CONFLICT_TEXT)
            self.control.setCurrentIndex(-1)
        else:
            self.control.setText("")
            self.control.setPlaceholderText(SEL.CONFLICT_TEXT)
        self.control.blockSignals(False)
        self.mark_valid()
        self.refresh_note()

    def is_mixed(self):
        return self._mixed

    @staticmethod
    def elevation_level():
        """The elevation level the window shows (it installs its own)."""
        return "coastline"

    def refresh_note(self):
        """The row's warning line for the value it shows."""
        warning = "" if self._mixed else (
            self.setting.unused_note(str(self.value()), self.elevation_level())
            or self.setting.warning_for(str(self.value())))
        self.warning_label.setText(warning)
        self.warning_label.setVisible(bool(warning))
        self.shown.emit()

    def mark_invalid(self, message):
        """The value was not saved: its text in the error role and the
        reason in the tooltip (a border style sheet made Qt draw the
        field instead of the style, spec risk 1)."""
        THEME.tint(self.control, "error")
        self.control.setToolTip(message)

    def mark_valid(self):
        THEME.tint(self.control, None)
        self.control.setToolTip("")

    def matches(self, query):
        return query in self._search_blob

    def _commit(self, *_):
        if (self._mixed and isinstance(self.control, QLineEdit)
                and not self.control.isModified()):
            # Focus merely passed through a mixed field: nothing typed,
            # nothing to apply — the mixed state stands.
            return
        if self._mixed:
            # The user picked one value for every selected tile: the
            # mixed display resolves (a tristate checkbox goes two-state
            # again so it can never be cycled back to partial).
            self._mixed = False
            self.conflict_tag.setVisible(False)
            if isinstance(self.control, QCheckBox):
                self.control.setTristate(False)
        self.refresh_note()
        self.committed.emit(self)

    # -- browse ---------------------------------------------------------
    def _browse(self):
        if self.setting.name == "custom_dem":
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Choose DEM file",
                "",
                "DEM files (*.tif *.hgt *.raw *.img);;All files (*)",
            )
            if path:
                current = self.control.text().strip()
                self.control.setText(
                    current + ";" + path if current else path
                )
                self._commit()
        else:
            path = QFileDialog.getExistingDirectory(self, "Choose folder")
            if path:
                self.control.setText(path)
                self._commit()


class _SignInDialog(QDialog):
    """Credentials prompt for one provider account session.

    Adapts to the definition's credential kind: username + password for
    cookie sessions and HTTP Basic providers, a single key field for
    API-key providers.  The sign-in itself (network) runs on a worker
    thread; the result is marshalled back through a signal (never touch
    widgets from the thread, never QTimer.singleShot from a Python
    thread).
    """

    _sign_in_finished = Signal(object)  # None on success, else LoginError

    def __init__(self, definition, parent=None):
        super().__init__(parent)
        import O4_Authenticated_Sessions as SESSIONS

        self._sessions = SESSIONS
        self.definition = definition
        self._api_key_kind = (
            SESSIONS.credential_kind(definition)
            == SESSIONS.CREDENTIAL_KIND_API_KEY
        )
        reference_url = str(
            definition.get("login_url")
            or definition.get("registration_url")
            or ""
        )
        service_host = (
            reference_url.split("/")[2] if "://" in reference_url else ""
        )
        self.setWindowTitle(
            "Sign in — %s" % (definition.get("attribution") or service_host)
        )
        layout = QVBoxLayout(self)
        if self._api_key_kind:
            introduction = QLabel(
                "This provider requires a (free) account at %s and an "
                "API key generated there.  Paste the key below; it is "
                "stored in the system keychain." % service_host
            )
        else:
            introduction = QLabel(
                "This provider requires a (free) account at %s.  Your "
                "password is sent only to that service." % service_host
            )
        introduction.setWordWrap(True)
        layout.addWidget(introduction)

        registration_url = definition.get("registration_url")
        if registration_url:
            registration_link = QLabel(
                '<a href="%s">No account yet?  Create one here.</a>'
                % registration_url
            )
            registration_link.setTextFormat(Qt.RichText)
            registration_link.setOpenExternalLinks(True)
            layout.addWidget(registration_link)

        steps = SESSIONS.setup_steps(definition)
        if steps:
            # Some accounts need work before credentials will work at all
            # (Sweden: order the free product; Denmark: copy a token).
            # Show the checklist right here so the user does it first.
            # Any http(s) URL in a step becomes a clickable link.
            items = "".join(
                "<li>%s</li>" % _linkify_urls(html_escape(step))
                for step in steps
            )
            steps_label = QLabel(
                "<b>Setup</b><ol style='margin-left:-20px;'>%s</ol>" % items
            )
            steps_label.setTextFormat(Qt.RichText)
            steps_label.setWordWrap(True)
            steps_label.setOpenExternalLinks(True)
            layout.addWidget(steps_label)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("Username or email address")
        layout.addWidget(self.username_edit)
        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText(
            "API key" if self._api_key_kind else "Password"
        )
        self.password_edit.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.password_edit)
        if self._api_key_kind:
            # One secret string IS the whole credential.
            self.username_edit.setVisible(False)

        self.remember_check = QCheckBox(
            "Remember on this device (stored in the system keychain)"
        )
        if SESSIONS.credential_store_available():
            self.remember_check.setChecked(True)
        else:
            self.remember_check.setChecked(False)
            self.remember_check.setEnabled(False)
            self.remember_check.setToolTip(
                "No system keychain is available on this machine; the "
                "session lasts until it expires, then sign in again."
            )
        if self._api_key_kind:
            # An API key only works stored: it is read back at build
            # time, unlike a session which persists as cookies.
            self.remember_check.setChecked(True)
            self.remember_check.setVisible(False)
        layout.addWidget(self.remember_check)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        THEME.tint(self.error_label, "error")
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)  # style's order
        buttons.rejected.connect(self.reject)
        self.sign_in_button = buttons.addButton(
            "Sign in", QDialogButtonBox.AcceptRole)
        self.sign_in_button.setDefault(True)
        self.sign_in_button.clicked.connect(self._start_sign_in)
        layout.addWidget(buttons)

        self._sign_in_finished.connect(self._finish_sign_in)

    def _start_sign_in(self):
        import threading

        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if self._api_key_kind:
            if not password.strip():
                self.error_label.setText("Paste an API key.")
                self.error_label.setVisible(True)
                return
        elif not username or not password:
            self.error_label.setText("Enter both a username and a password.")
            self.error_label.setVisible(True)
            return
        self.error_label.setVisible(False)
        self.sign_in_button.setEnabled(False)
        self.sign_in_button.setText("Signing in…")
        for widget in (self.username_edit, self.password_edit,
                       self.remember_check):
            widget.setEnabled(False)
        remember = self.remember_check.isChecked()
        api_key_kind = self._api_key_kind

        def _worker():
            try:
                if api_key_kind:
                    self._sessions.sign_in_api_key(
                        self.definition, password, remember=remember
                    )
                else:
                    self._sessions.sign_in(
                        self.definition, username, password,
                        remember=remember,
                    )
            except self._sessions.LoginError as error:
                self._sign_in_finished.emit(error)
                return
            except Exception as error:  # network hiccups, anything odd
                self._sign_in_finished.emit(
                    self._sessions.LoginError(str(error))
                )
                return
            self._sign_in_finished.emit(None)

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_sign_in(self, error):
        if error is None:
            self.accept()
            return
        self.error_label.setText(str(error))
        self.error_label.setVisible(True)
        self.sign_in_button.setEnabled(True)
        self.sign_in_button.setText("Sign in")
        for widget in (self.username_edit, self.password_edit,
                       self.remember_check):
            widget.setEnabled(True)
        self.password_edit.setFocus()


class _ElidedLabel(QLabel):
    """One-line label that elides its text and keeps the full string.

    QLabel has no eliding mode of its own, so the widget re-elides on
    every resize and carries the untruncated text as its tooltip.  Its
    horizontal size policy is Ignored: it accepts whatever width the row
    has left over instead of demanding room for the longest state, which
    is what lets a fixed control beside it stay pinned.
    """

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.set_full_text(text)

    def full_text(self):
        """The complete, un-elided text (what the tooltip shows)."""
        return self._full_text

    def set_full_text(self, text):
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self._apply_elide()

    def setText(self, text):  # noqa: N802 (Qt naming)
        """Any caller setting text sets the FULL text (never a stale one)."""
        self.set_full_text(text)

    def resizeEvent(self, event):  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self):
        width = self.width()
        if width <= 0:  # not laid out yet: nothing to elide against
            QLabel.setText(self, self._full_text)
            return
        QLabel.setText(
            self,
            self.fontMetrics().elidedText(
                self._full_text, Qt.ElideRight, width
            ),
        )


# The one context-aware action a provider row offers.  Dialog-opening
# actions carry the ellipsis; the direct sign-out does not.
ACTION_SIGN_IN = "sign_in"
ACTION_SIGN_OUT = "sign_out"
ACTION_ADD_API_KEY = "add_api_key"
ACTION_EDIT_API_KEY = "edit_api_key"

ACTION_LABELS = {
    ACTION_SIGN_IN: "Sign in…",
    ACTION_SIGN_OUT: "Sign out",
    ACTION_ADD_API_KEY: "Add API Key…",
    ACTION_EDIT_API_KEY: "Edit…",
}



def provider_row_action(api_key_kind, is_stored):
    """The action a provider row offers, from its kind and local state.

    ``api_key_kind`` providers store a key (add it, or edit/replace it);
    session and http_basic providers hold a session (sign in, or sign
    out).  ``is_stored`` is LOCAL state only — a stored key, saved
    credentials or a saved cookie jar.
    """
    if api_key_kind:
        return ACTION_EDIT_API_KEY if is_stored else ACTION_ADD_API_KEY
    return ACTION_SIGN_OUT if is_stored else ACTION_SIGN_IN


class _ProviderSignInSection(QWidget):
    """Account sign-ins for providers that require one (app-level).

    Lives in General, after Build Engine (#1267).  Status is derived from
    LOCAL state only (saved session cookies / stored account) — building
    the settings window never touches the network; the build pipeline
    verifies and re-logs sessions on its own (O4_Authenticated_Sessions.
    ensure_session).

    Each row carries ONE context-aware button (owner ruling 2026-08-12):
    what it says is what it does — Sign in…/Sign out for session and
    http_basic providers, Add API Key…/Edit… for api_key ones.  The
    button is pinned to the row's right edge and the status text takes
    whatever space is left.
    """

    _sign_out_finished = Signal(str)  # session_name

    def __init__(self, parent=None):
        super().__init__(parent)
        import O4_Authenticated_Sessions as SESSIONS

        self._sessions = SESSIONS
        self._actions = {}  # session_name -> ACTION_* the button performs
        self._busy = set()  # session_names with an action in flight
        self._sign_out_finished.connect(self._finish_sign_out)
        self._search_haystack = "sign in account provider "
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QLabel("<b>Provider Accounts</b>")
        header.setTextFormat(Qt.RichText)
        header.setContentsMargins(*THEME.margins(0, "group", 0, "line"))
        layout.addWidget(header)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: palette(mid);")
        layout.addWidget(line)
        note = QLabel(
            "These data sources need a signed-in account.  Sessions are "
            "kept alive automatically once you sign in."
        )
        note.setWordWrap(True)
        THEME.caption(note)
        layout.addWidget(note)
        self._rows = {}  # session_name -> (definition, status, action btn)
        for definition in self._session_definitions():
            self._add_row(layout, definition)
        self._refresh_statuses()

    @staticmethod
    def _all_account_definitions():
        """Every enabled definition that declares an account session
        (elevation and imagery providers, the engine's own list)."""
        import O4_Provider_Accounts as ACCOUNTS

        return ACCOUNTS.account_definitions()

    @classmethod
    def _session_definitions(cls):
        """One representative definition per account session."""
        by_session = {}
        for definition in cls._all_account_definitions():
            by_session.setdefault(definition["session_name"], definition)
        return list(by_session.values())

    @classmethod
    def _definitions_sharing_session(cls, session_name):
        """All enabled definitions using one account session."""
        return [
            definition
            for definition in cls._all_account_definitions()
            if definition["session_name"] == session_name
        ]

    def _add_row(self, layout, definition):
        session_name = definition["session_name"]
        row = QHBoxLayout()
        codes = ", ".join(
            sorted(
                other.get("code", "")
                for other in self._definitions_sharing_session(session_name)
            )
        )
        name = definition.get("attribution") or session_name
        title = QLabel()
        title.setTextFormat(Qt.RichText)
        THEME.render(title, lambda: "%s  <span style='color: %s;'>(%s)</span>"
                     % (name, THEME.role_css("secondary"), codes))
        # Long attributions wrap rather than forcing the row (and with
        # it the whole settings window) wider than the viewport.  NOT
        # never_widen: this row's law (test_qt_provider_accounts) is
        # that the title keeps its ideal width and the STATUS absorbs
        # the slack, and Ignored policy would collapse it to zero.
        title.setWordWrap(True)
        if definition.get("registration_url"):
            title.setToolTip(
                "Create an account: %s" % definition["registration_url"]
            )
        row.addWidget(title)
        # The status is the row's ONLY elastic element and the button
        # keeps its ideal width, so every row's button shares the same
        # trailing edge whatever the status says (Qt twin of the SwiftUI
        # fixedSize()/layoutPriority idiom).
        status = _ElidedLabel("")
        status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(status, 1)
        action_button = QPushButton("")
        action_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        action_button.clicked.connect(
            lambda _=False, n=session_name: self._activate(n)
        )
        row.addWidget(action_button, 0, Qt.AlignRight)
        container = QWidget()
        container.setLayout(row)
        layout.addWidget(container)
        self._rows[session_name] = (definition, status, action_button)
        self._search_haystack += " ".join(
            str(definition.get(key, ""))
            for key in ("code", "attribution", "session_name")
        ).lower()

    def matches(self, query):
        return query in self._search_haystack

    def _refresh_statuses(self):
        import os

        for session_name, (definition, status, action_button) in (
            self._rows.items()
        ):
            api_key_kind = (
                self._sessions.credential_kind(definition)
                == self._sessions.CREDENTIAL_KIND_API_KEY
            )
            if api_key_kind:
                is_stored = bool(self._sessions.load_api_key(session_name))
                text = "API key stored" if is_stored else "No API key"
            else:
                credentials = self._sessions.load_credentials(session_name)
                has_cookies = os.path.isfile(
                    self._sessions.cookie_file_path(session_name)
                )
                is_stored = credentials is not None or has_cookies
                if credentials is not None:
                    text = "Signed in as %s" % credentials[0]
                elif has_cookies:
                    text = "Session saved"
                else:
                    text = "Not signed in"
            THEME.tint(status, "success" if is_stored else "secondary")
            status.set_full_text(text)
            if session_name in self._busy:
                # In flight: the label stays whatever it said when the
                # user pressed it, just disabled.
                action_button.setEnabled(False)
                continue
            action = provider_row_action(api_key_kind, is_stored)
            self._actions[session_name] = action
            action_button.setText(ACTION_LABELS[action])
            action_button.setEnabled(True)

    def _activate(self, session_name):
        """Run the row's one context-aware action."""
        definition = self._rows[session_name][0]
        if self._actions.get(session_name) == ACTION_SIGN_OUT:
            self._start_sign_out(session_name)
        else:  # sign in, add or replace an API key — all one dialog
            self._sign_in(definition)

    def _sign_in(self, definition):
        dialog = _SignInDialog(definition, self)
        if dialog.exec():
            self._refresh_statuses()

    def _start_sign_out(self, session_name):
        """Forget the session off the UI thread (keychain deletes can
        block), then re-derive the row from local state."""
        import threading

        self._busy.add(session_name)
        self._refresh_statuses()

        def _worker():
            try:
                self._sessions.sign_out(session_name)
            except Exception:
                # Best effort, like sign_out's own OSError swallow: a
                # failed delete simply leaves the row signed in, which
                # is the honest status.
                pass
            self._sign_out_finished.emit(session_name)

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_sign_out(self, session_name):
        self._busy.discard(session_name)
        self._refresh_statuses()


class SettingsWindow(SelectionEdits, QDialog):
    """The blended settings sheet (Option C), multi-tile aware.

    ``tiles`` is the map selection (#1549, RULINGS 2026-10-28i/j): zero
    tiles edits the defaults for new tiles; one tile shows its own
    settings; several tiles edit them TOGETHER — settings the tiles
    disagree on show "Conflicting values", and while they disagree any
    change asks before it applies to every selected tile.  The detail
    level and the preset cards follow the selection too
    (``tile_zooms``: each tile's recorded zoom; ``selection_zl``: one
    already chosen for this selection).
    """

    #: Hard ceiling on the window's own minimum width, whatever the
    #: platform font makes of the content: a 1280 px laptop (and a
    #: Windows display at 125 % scaling) must be able to hold the sheet.
    MAX_MINIMUM_WIDTH = 720

    #: Ceiling on the window's PREFERRED size, so it opens inside a
    #: 1280 x 720 laptop with room for the chrome and the menu bar
    #: whatever the platform font (the Windows runner's is ~1.5x the
    #: Mac's).  The rows scroll, so a smaller default loses nothing.
    MAX_DEFAULT_SIZE = (1200, 640)

    def __init__(self, prefs, tiles, custom_build_dir, parent=None,
                 tile_zooms=None, selection_zl=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(880, 620)
        self.prefs = dict(prefs)
        # Whether the user chose a detail level here (Detail or a preset
        # card): the main window then makes it the default (#1539).
        self.zoom_chosen = False
        if tiles and isinstance(tiles, tuple) and isinstance(tiles[0], int):
            tiles = [tiles]  # a bare (lat, lon) is one tile
        self.tiles = sorted(tiles or [])
        self.custom_build_dir = custom_build_dir
        self.tile_written = False
        self._init_selection(tile_zooms, selection_zl)

        # Global-effective values (registry default overlaid by the global
        # config file), plus preference values from the caller.
        # The global cfg's one-time migrations first (O4_Cfg_Migrations;
        # the Mac app re-reads on the engine's hello), so the cards and
        # Detail never show pre-migration values.
        CFG_MIGRATIONS.migrate_global()
        self._global_file_vals = SM.read_global_raw()
        self._global_vals = {}
        for setting in SM.settings():
            if setting.scope == "pref":
                self._global_vals[setting.name] = str(
                    self.prefs.get(setting.name, "") or ""
                )
            else:
                self._global_vals[setting.name] = SM.global_effective_value(
                    setting.name, self._global_file_vals
                )
        # Sparse overrides per selected tile (blended at display time).
        self._overrides_by_tile = {}
        for tile in self.tiles:
            blended = SM.effective_tile_settings(
                tile[0], tile[1], custom_build_dir
            )
            self._overrides_by_tile[tile] = {
                name: value
                for name, (value, origin) in blended.items()
                if origin == "tile"
            }

        self._width_clamped = False
        self._build_ui()
        self._load_values()

    def showEvent(self, event):
        super().showEvent(event)
        self._clamp_width_to_content()

    def sizeHint(self):
        hint = super().sizeHint()
        width, height = self.MAX_DEFAULT_SIZE
        return hint.boundedTo(QSize(width, height))

    def _clamp_width_to_content(self):
        """Keep every description wrapped inside the window width.

        The scroll area re-wraps description labels only down to the
        content widget's minimum width; narrower than that it scrolls
        horizontally — which macOS draws as an invisible overlay
        scrollbar, so long descriptions simply look clipped at the
        right edge.  The dialog's own minimum does not cover this
        because QScrollArea never propagates its content's minimum.
        Clamp the dialog minimum so the viewport always fits the
        widest row of ANY category (hidden categories count: switching
        category must not start clipping).  Needs the window shown
        once, to measure the chrome between window and viewport.

        The clamp is CAPPED at :data:`MAX_MINIMUM_WIDTH` (2026-09-17).
        Uncapped it was the Windows 1228 px floor: it copied the widest
        row's font-scaled minimum straight onto the window, so a laptop
        screen could not hold the dialog at all.  Rows now elide and
        squeeze, so the computed number is small everywhere; the cap is
        the guarantee that a future row can never take the window off
        the screen again — past it the scroll area scrolls, which is
        recoverable, where a too-large window minimum is not.
        """
        if self._width_clamped:
            return
        self._width_clamped = True
        widest_row = 0
        for index in range(self.content_layout.count()):
            widget = self.content_layout.itemAt(index).widget()
            if widget is None:
                continue
            widest_row = max(widest_row, widget.minimumSizeHint().width())
        margins = self.content_layout.contentsMargins()
        chrome = self.width() - self.scroll.viewport().width()
        scrollbar_allowance = (
            self.scroll.verticalScrollBar().sizeHint().width()
        )
        self.setMinimumWidth(min(
            widest_row + margins.left() + margins.right()
            + chrome + scrollbar_allowance,
            self.MAX_MINIMUM_WIDTH,
        ))

    @property
    def blended(self):
        return bool(self.tiles)

    def _override_union(self):
        """Names overridden on AT LEAST one selected tile."""
        union = set()
        for overrides in self._overrides_by_tile.values():
            union.update(overrides)
        return union

    def _tiles_label(self):
        if len(self.tiles) == 1:
            return FNAMES.short_latlon(*self.tiles[0])
        return "%d tiles" % len(self.tiles)

    # ------------------------------------------------------------------
    def _build_ui(self):
        root = QVBoxLayout(self)
        middle = QHBoxLayout()
        # The sidebar: the search field over the pane list (the Mac's).
        self.sidebar = SIDEBAR.SettingsSidebar(SM.CATEGORIES)
        self.search_edit = self.sidebar.search_edit
        self.category_list = self.sidebar.category_list
        self.sidebar.query_changed.connect(self._apply_filter)
        self.sidebar.pane_changed.connect(self._pane_changed)
        middle.addWidget(self.sidebar)

        detail = QVBoxLayout()
        detail.setSpacing(0)
        # The pane's title and, under it, what an edit changes (the Mac's
        # navigationTitle and navigationSubtitle).
        self.pane_title = QLabel()
        font = self.pane_title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        self.pane_title.setFont(font)
        detail.addWidget(self.pane_title)
        self.context_label = ElidedRowLabel()
        THEME.tint(self.context_label, "secondary")
        detail.addWidget(self.context_label)
        detail.addSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setSpacing(THEME.space("line"))
        # A search that finds nothing (the Mac's ContentUnavailableView).
        self.no_results = QLabel()
        self.no_results.setAlignment(Qt.AlignCenter)
        wrap_and_never_widen(self.no_results)
        self.no_results.setContentsMargins(0, 40, 0, 0)
        self.content_layout.addWidget(self.no_results)
        # The Selected Overrides pane: every override, by category.
        self.overrides_pane = self._overrides_listing()
        self.content_layout.addWidget(self.overrides_pane)

        self.rows = {}               # name -> _SettingRow (its category's)
        self._headers = {}           # category key -> section header
        self._category_overrides = {}   # category key -> OverridesSection
        self._expert = {}            # category key -> (toggle, footer)
        self._provider_signin_section = None
        self._app_sections = []
        self.storage_section = None
        for key, title in SM.CATEGORIES:
            if key == "general":
                self._add_general_head()
            elif key == "imagery":
                # The build zoom (#1242), moved here from General (#1985).
                self.imagery_zoom_row = QTDETAIL.ImageryZoomRow(DETAIL_HELP)
                self.detail_combo = self.imagery_zoom_row.combo
                self.detail_combo.currentIndexChanged.connect(
                    self._detail_changed)
                self.content_layout.addWidget(self.imagery_zoom_row)
            elif key == "storage":
                # The data folder, the disk budget, Convert existing
                # tiles and the Caches line (RULINGS 2026-11-11k (2);
                # Library mode's 10j-11k), above the cleanup settings, as
                # on the Mac.  A weak method: a bound one is a
                # window<->section cycle, and a QDialog the cyclic GC
                # frees later can crash Qt.
                import O4_Config_Utils as CFG

                busy = weakref.WeakMethod(self._engine_busy)
                self.storage_section = QTLIBSTORE.StorageRows(
                    CFG.custom_scenery_dir,
                    busy=lambda ref=busy: bool(ref() and ref()()))
                self.content_layout.addWidget(self.storage_section)
            if key != "general":
                # The selection's overrides of this category, on top
                # (the Mac CategoryPane's "Selected Overrides" section).
                section = self._overrides_listing()
                self._category_overrides[key] = section
                self.content_layout.addWidget(section)
            header = OVERRIDES.section_header(
                ENGINE_DEFAULTS_TITLE if key == "general" else title)
            self.content_layout.addWidget(header)
            self._headers[key] = header
            self._add_category_rows(key)
        self.content_layout.addStretch(1)
        self.scroll.setWidget(content)
        detail.addWidget(self.scroll, 1)
        middle.addLayout(detail, 1)
        root.addLayout(middle, 1)

        # Close (the platform's dialog button; the Mac window has none).
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        self.done_btn = buttons.button(QDialogButtonBox.Close)
        if self.storage_section is not None:
            # Convert existing tiles holds Close while it runs (owner
            # 2026-11-11T15:32Z); its Cancel ends it.
            self.storage_section.convert_box.running_changed.connect(
                self._convert_running)
        root.addWidget(buttons)

        self.sidebar.select(SIDEBAR.GENERAL)

    def _add_general_head(self):
        """General's head, in the Mac GeneralPane's order: the preset
        cards (#822), the airport Detail choice under them (#1985), then
        the app-level sections; the engine defaults follow."""
        self.preset_cards = PresetCards()
        self.preset_cards.chosen.connect(self._apply_preset)
        if self.blended:
            self.preset_cards.set_note(SEL.TILES_NOTE)
        self.content_layout.addWidget(self.preset_cards)
        self.airport_detail_row = QTDETAIL.AirportDetailRow(
            tiles=self.tiles if self.blended else ())
        self.airport_detail_row.chosen.connect(self._apply_airport_detail)
        self.airport_detail_row.airports_changed.connect(
            self._apply_detail_airports)
        self.content_layout.addWidget(self.airport_detail_row)
        self._add_app_sections()

    def _add_category_rows(self, key):
        """A category's rows; its Expert ones (the last, O4_Settings_Model
        ._LAYOUT) under the collapsed "Expert (n)" disclosure."""
        settings = SM.settings_for(key)
        experts = [s for s in settings if s.advanced]
        for setting in settings:
            if experts and setting is experts[0]:
                toggle = EXPERT.ExpertToggle(SM.EXPERT_TITLE, len(experts))
                toggle.expanded_changed.connect(self._apply_filter)
                self.content_layout.addWidget(toggle)
            row = self._make_row(setting)
            self.content_layout.addWidget(row)
            self.rows[setting.name] = row
        if experts:
            footer = EXPERT.expert_footer()
            self.content_layout.addWidget(footer)
            self._expert[key] = (toggle, footer)

    def _make_row(self, setting):
        row = _SettingRow(setting, tiles=self.tiles)
        row.committed.connect(self._row_committed)
        row.revert_requested.connect(self._revert_one)
        row.elevation_level = self._elevation_level
        level = self.rows.get("elevation_level")
        if setting.name in SM.COASTLINE_BAND_ONLY and level is not None:
            level.shown.connect(row.refresh_note)
        return row

    def _overrides_listing(self):
        section = OVERRIDES.OverridesSection(
            lambda name: self._make_row(SM.get_setting(name)),
            self._sync_twin)
        section.reset_all.connect(self._reset_tiles_to_global)
        return section

    def _sync_twin(self, twin):
        """An overrides listing's row shows what its category's row does."""
        home = self.rows[twin.setting.name]
        if home.is_mixed():
            twin.set_mixed()
        else:
            twin.set_value(home.value())

    def _engine_busy(self):
        """Is the main window's engine building (Storage never deletes
        then)?"""
        session = getattr(self.parent(), "_session", None)
        return bool(getattr(session, "_building", False))

    def _add_app_sections(self):
        """General's app-level sections, in the Mac app's order (#1267):
        Application, Build Engine, Provider Accounts (only when a provider
        needing one is installed), then the engine defaults (the rows)."""
        self.application_section = GENERAL.ApplicationSection(
            self.prefs.get("xplane_dir", ""),
            appearance=self.prefs.get(THEME.PREF_KEY, THEME.appearance()))
        self.application_section.appearance_changed.connect(
            self._remember_appearance)
        self.engine_section = GENERAL.BuildEngineSection()
        self._app_sections = [self.application_section, self.engine_section]
        section = _ProviderSignInSection()
        if section._rows:
            self._provider_signin_section = section
            self._app_sections.append(section)
        else:
            section.deleteLater()
        for section in self._app_sections:
            self.content_layout.addWidget(section)

    # ------------------------------------------------------------------
    # Value display
    # ------------------------------------------------------------------
    def _load_values(self):
        for name, row in self.rows.items():
            setting = row.setting
            if self.blended and setting.scope == "tile":
                self._show_tile_row(name)
            else:
                row.set_value(self._global_vals.get(name, setting.default))
        self._show_selection_zoom()
        self._refresh_presets()
        self._apply_filter()

    def _elevation_level(self):
        """The elevation level shown now (a mixed selection: none said)."""
        row = self.rows.get("elevation_level")
        return "coastline" if row is None or row.is_mixed() else row.value()

    def _show_tile_row(self, name):
        """A tile row shows the selection's value, or the conflict."""
        merged = self._tile_merged(name)
        row = self.rows[name]
        if merged is SEL.CONFLICT:
            row.set_mixed()
        else:
            row.set_value(merged)

    def _preset_current(self):
        """The preset keys' current values: the GLOBAL ones with no
        selection (presets then set defaults), else the selection's."""
        if self.blended:
            return self._selection_preset_current()
        return PRESETS.current_values(self._global_vals, self._default_zl())

    def _refresh_presets(self):
        self.preset_cards.set_current(self._preset_current())
        self.airport_detail_row.set_current(self._airport_detail_current(),
                                            self._detail_airports_value())
        self.context_label.setText(self._scope_text())

    def _detail_changed(self, _index):
        text = self.detail_combo.currentText()     # the zoom level
        if not text:
            return
        if self.blended and not self._confirm_selection_change():
            self._show_selection_zoom()
            return
        self._choose_zoom(int(text))
        self._refresh_presets()

    def _apply_preset(self, key):
        """Apply a preset: with tiles selected, to every selected tile
        (its config keys as tile values, its zoom as the selection's);
        else its config keys in one global write and its zoom to the
        preferences.  The rows show the new values at once."""
        entry = PRESETS.preset(key)
        self._apply_values(PRESETS.cfg_values(entry), PRESETS.zoom_value(entry))

    def _airport_detail_current(self):
        """The Detail shown for the selection (or the defaults), else
        None: Custom.  A conflicting key holds no state."""
        return AIRPORT_DETAIL.from_states(
            self._airport_feature_states(),
            bool(self._detail_airports_value().strip()))

    def _detail_airports_value(self):
        """The selection's Only-these airports (#2397): ``""`` with no
        selection, or when the selected tiles disagree."""
        if not self.blended:
            return ""
        merged = self._tile_merged(AIRPORT_DETAIL.LIST_KEY)
        return "" if merged is SEL.CONFLICT else str(merged or "")

    def _airport_feature_states(self):
        if self.blended:
            current = {}
            for name in AIRPORT_DETAIL.SCOPE_KEYS:
                merged = self._tile_merged(name)
                if merged is not SEL.CONFLICT:
                    current[name] = merged
        else:
            current = {name: self._global_vals[name]
                       for name in AIRPORT_DETAIL.SCOPE_KEYS}
        return AIRPORT_DETAIL.feature_states(current, same=SM.values_equivalent)

    def _apply_airport_detail(self, key):
        """A Detail choice (#1985): its keys, like a preset's — from ICAO
        or All only the features that are on change scope."""
        states = self._airport_feature_states()
        listed = self._detail_airports_value()
        current = AIRPORT_DETAIL.from_states(states, bool(listed.strip()))
        codes = (listed.split(",") if current == AIRPORT_DETAIL.ONLY
                 else self.airport_detail_row.preselect())
        self._apply_values(AIRPORT_DETAIL.values(key, current, states, codes),
                           AIRPORT_DETAIL.zoom(key, current))
        self._refresh_presets()

    def _apply_detail_airports(self, value):
        """The Only-these airports checked (#2397): the selection's
        ``detail_airports``."""
        self._apply_values({AIRPORT_DETAIL.LIST_KEY: value}, None)

    def _apply_values(self, values, zoom):
        """Write ``values`` (cfg literals) and choose ``zoom`` (None: keep
        it): to every selected tile, else to the global config and the
        preferences."""
        if self.blended:
            if not self._confirm_selection_change():
                self._refresh_presets()
                return
            for name, value in values.items():
                self._write_tile_value(name, value)
        else:
            try:
                SM.write_global(values)
            except OSError as exc:
                QMessageBox.critical(
                    self, "Settings", "Could not save: %s" % exc
                )
                return
            SM.apply_runtime(values)
            for name, value in values.items():
                self._show_global_value(SM.get_setting(name), value)
        if zoom is not None:
            self._choose_zoom(zoom)
            self._show_selection_zoom()
        self._refresh_presets()

    def show_selected_overrides(self):
        """Open on Selected Overrides, the search cleared: the tile
        pane's "Edit settings…" (#1350; the Mac's settingsPaneRequest)."""
        self.search_edit.clear()
        if self.sidebar.overrides_shown():
            self.sidebar.select(SIDEBAR.OVERRIDES)

    # ------------------------------------------------------------------
    # Immediate apply
    # ------------------------------------------------------------------
    def _row_committed(self, row):
        setting = row.setting
        ok, normalized, error = SM.coerce(setting.name, row.value())
        if not ok:
            row.mark_invalid("Not saved: %s" % error)
            return
        row.mark_valid()
        home = self.rows[setting.name]
        if row is not home:
            home.set_value(normalized)   # a Selected Overrides twin's edit
        if SEL.edits_tiles(setting.scope, len(self.tiles)):
            if not self._confirm_selection_change() \
                    or not self._confirm_custom_fit(setting.name, normalized):
                self._show_tile_row(setting.name)
                self._apply_filter()     # its twin too
                return
            self._write_tile_value(setting.name, normalized)
            self._refresh_presets()
        else:
            self._write_global_value(setting, normalized)
        if setting.name == "xplane_dir":
            self.application_section.set_xplane(normalized)

    def _confirm_custom_fit(self, name, normalized):
        """Turning "Fit custom airport buildings" on for tiles with custom
        patches asks first (owner RULINGS 2026-11-18l, #2172)."""
        import O4_Custom_Patches as CUSTOM_PATCHES
        import O4_Qt_Build_Airports as CARD

        if name != CUSTOM_PATCHES.FIT_KEY or str(normalized) != "True":
            return True
        icaos = sorted({icao for (lat, lon) in self.tiles for icao in
                        CUSTOM_PATCHES.unmodified_airports(lat, lon)})
        return CARD.confirm_fit(self, CUSTOM_PATCHES.fit_confirm_text(icaos))

    def _write_tile_value(self, name, normalized):
        """Apply one value to EVERY selected tile (sparse per tile)."""
        for tile in self.tiles:
            try:
                SM.write_tile(
                    tile[0], tile[1], self.custom_build_dir,
                    {name: normalized},
                )
            except OSError as exc:
                QMessageBox.critical(
                    self, "Settings", "Could not save: %s" % exc
                )
                return
            if SM.values_equivalent(
                name, normalized, self._global_vals[name]
            ):
                self._overrides_by_tile[tile].pop(name, None)
            else:
                self._overrides_by_tile[tile][name] = normalized
        self.tile_written = True
        self.rows[name].set_value(normalized)  # uniform across tiles now
        # The Selected Overrides listings derive from the override set,
        # which just changed.
        self._apply_filter()

    def _write_global_value(self, setting, normalized):
        if setting.scope == "pref":
            self.prefs[setting.name] = normalized
            self._global_vals[setting.name] = normalized
            self.rows[setting.name].set_value(normalized)
            return
        try:
            SM.write_global({setting.name: normalized})
        except OSError as exc:
            QMessageBox.critical(
                self, "Settings", "Could not save: %s" % exc
            )
            return
        SM.apply_runtime({setting.name: normalized})
        self._show_global_value(setting, normalized)
        self._refresh_presets()

    def _show_global_value(self, setting, normalized):
        """Record a written global value and show it in its row."""
        self._global_file_vals[setting.name] = normalized
        self._global_vals[setting.name] = normalized
        if self.blended and setting.scope == "tile":
            # Inherited tile rows track the global value live; a tile
            # that overrides it keeps showing its own value.
            self._show_tile_row(setting.name)
        else:
            self.rows[setting.name].set_value(normalized)

    # ------------------------------------------------------------------
    # Panes
    # ------------------------------------------------------------------
    def _apply_filter(self, *_):
        """Show the chosen pane — or, while the search field holds text,
        the matching rows of every category (the Mac's SearchResultsPane;
        the app-level sections, the Imagery zoom and Storage's rows match
        their words too)."""
        query = self.sidebar.query()
        union = self._override_union() if self.blended else set()
        overridden = [s for s in SM.settings()
                      if s.scope == "tile" and s.name in union]
        self.sidebar.set_overrides_shown(bool(overridden))
        pane = self.sidebar.current_key() or SIDEBAR.GENERAL
        searching = bool(query)
        titles = dict(SM.CATEGORIES)

        def overridden_in(key):
            return [s.name for s in overridden if s.category == key]

        self.overrides_pane.show_groups(
            [] if searching or pane != SIDEBAR.OVERRIDES
            else [(title, overridden_in(key)) for key, title in SM.CATEGORIES])
        for key, section in self._category_overrides.items():
            section.show_groups(
                [] if searching or pane != key
                else [(OVERRIDES.SECTION_TITLE, overridden_in(key))])
        found = {key: 0 for key, _ in SM.CATEGORIES}
        for row in self.rows.values():
            s = row.setting
            if searching:
                show = row.matches(query)
            else:
                show = s.category == pane and (
                    not s.advanced or self._expert[pane][0].is_expanded())
            row.setVisible(show)
            found[s.category] += int(show)
        for key, _ in SM.CATEGORIES:
            in_pane = not searching and pane == key
            has_plain = any(not s.advanced for s in SM.settings_for(key))
            self._headers[key].setVisible(
                found[key] > 0 if searching else in_pane and has_plain)
            if key in self._expert:
                for widget in self._expert[key]:
                    widget.setVisible(in_pane)
        self._headers["general"].label.setText("<b>%s</b>" % (
            titles["general"] if searching else ENGINE_DEFAULTS_TITLE))
        in_general = not searching and pane == "general"
        for widget in (self.preset_cards, self.airport_detail_row):
            widget.setVisible(in_general)
        extras = list(self._app_sections) + [self.imagery_zoom_row]
        homes = ["general"] * len(self._app_sections) + ["imagery"]
        if self.storage_section is not None:
            extras.append(self.storage_section)
            homes.append("storage")
        shown_extras = 0
        for widget, home in zip(extras, homes, strict=True):
            shown = (widget.matches(query) if searching
                     else pane == home)
            widget.setVisible(shown)
            shown_extras += int(shown)
        if (self.storage_section is not None and not searching
                and pane == "storage"):
            # The background scan at once, refreshed when old (#2029).
            self.storage_section.show_shared()
        nothing = searching and not shown_extras and not any(found.values())
        self.no_results.setText(
            "<b>No Results for “%s”</b><br>Check the spelling or try a new "
            "search." % html_escape(self.search_edit.text().strip()))
        self.no_results.setVisible(nothing)
        self.pane_title.setText(
            "Search" if searching
            else OVERRIDES.SECTION_TITLE if pane == SIDEBAR.OVERRIDES
            else titles[pane])

    def _pane_changed(self, _key):
        # Each showing of a category starts with Expert collapsed (the
        # Mac's ExpertSection is a fresh view per category).
        for toggle, _footer in self._expert.values():
            toggle.collapse()
        self._apply_filter()
        self.scroll.verticalScrollBar().setValue(0)

    # ------------------------------------------------------------------
    # Reverting
    # ------------------------------------------------------------------
    def _revert_one(self, name):
        self._reset_tiles_to_global([name])

    def _reset_tiles_to_global(self, names=None):
        """Drop the selected tiles' overrides of ``names`` (all of them:
        None) without asking — tiles that disagree included — as the
        Mac's revert and Reset All to Global do."""
        union = self._override_union()
        for name in sorted(union if names is None else union & set(names)):
            self._write_tile_value(name, self._global_vals[name])
        self._load_values()

    # ------------------------------------------------------------------
    # Closing (changes are already applied; every close path accepts)
    # ------------------------------------------------------------------
    def reject(self):
        self.accept()

    def accept(self):
        """Every close path; held while Convert existing tiles runs."""
        section = self.storage_section
        if section is not None and section.convert_box.running:
            return
        super().accept()

    def _convert_running(self, running):
        self.done_btn.setEnabled(not running)

    def _remember_appearance(self, value):
        """Settings ▸ General ▸ Appearance: applied already; kept for the
        next launch with the other prefs."""
        self.prefs[THEME.PREF_KEY] = value

    def result_prefs(self):
        return self.prefs
