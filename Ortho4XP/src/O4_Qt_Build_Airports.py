"""The Build box's Airports card in the Qt window (#818).

Twin of the Mac app's ``BuildAirportsCard.swift``: what airport grading
and custom-airport object fitting do, what they cost, and a switch for
each that changes THIS build only — Settings keeps the defaults, and
:meth:`AirportsCard.take_overrides` hands the press its
``enqueue_build(overrides=...)`` and puts the switches back.  The list is
``o4_engine.build_airports``, the reader the Mac app asks through the
``build_airports`` command, read here on a worker thread.
``tests/test_qt_layout_parity.py`` holds the two cards to one order and
one wording.  Under the packs, one switch PER AIRPORT whose pack may be
fitted (#2182, owner 2026-11-19T14:15Z): kept for that airport's later
builds (``o4_engine.build_airports.set_airport_fit``), asking first
when it turns on an airport with a custom patch (RULINGS 2026-11-18l).
Under the airport list, one picker per airport with a custom patch (#2179,
RULINGS 2026-11-23d/f): "As made" or "Our auto patch"
(``O4_Qt_Custom_Patch_Use``; the Mac card's ``customPatchUseList``).
"Library patches" under the airport list is the patch library's match
list (#1699 phase 2, ``O4_Qt_Patch_Library.LibraryMatchList``; the Mac
card's ``LibraryMatchList``).
"""

import threading

import O4_Airport_Detail as AIRPORT_DETAIL
import O4_Glossary as GLOSSARY
import O4_Qt_Ask as ASK
import O4_Qt_Custom_Patch_Use as QTCUSTOMUSE
import O4_Qt_Patch_Library as PATCHLIB
import O4_Qt_Row_Glyphs as QTGLYPHS
import O4_Qt_Theme as THEME
from O4_Qt_Icon_Button import ICON_PT, FlatButton
from O4_Qt_Widgets import (
    ElidedRowLabel,
    WrappingCheckBox,
    never_widen,
    wrap_and_never_widen,
)
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

__all__ = ["AirportsCard", "confirm_fit", "summary_suffix"]

GRADE_SENTENCE = (
    "Runways, taxiways and aprons are reshaped to meet FAA (USA) or ICAO "
    "slope and smoothness rules, so you don't get bumpy runways or cliffs "
    "at the apron edge. Without this, airports drape over the raw "
    "elevation data.")
FIT_SENTENCE = (
    "Moves the 3-D buildings, jetways and roads of these custom airports "
    "onto the reshaped ground so nothing floats or sinks.")
BACKUP_NOTE = ("Originals are backed up. Restore a pack from Modified "
               "airports in the Selection box.")
NEEDS_GRADING = "Needs airport grading on."
NO_PACKS = "No custom airport with its own 3-D objects in these tiles."
PER_BUILD_TIP = "For this build only. The default is in Settings."
#: The airport checkboxes (owner 2026-12-22): the tile's
#: ``detail_airports``, the setting Detail's "Only these" shows.
CHOICE_NOTE = (
    "Only checked airports are graded and get sharper imagery, elevation "
    "and sea depth. Kept for this tile's later builds.")
LAST_AIRPORT_TIP = "To grade no airport, turn off the switch above."
LARGEST_BUTTON = "Largest only"
DEFAULT_BUTTON = "Same as Settings"
#: Rows shown before the list scrolls.
LIST_ROWS = 8

#: The per-airport switches (#2182): the tooltip, and the tag after an
#: airport whose custom patch is installed.
FIT_AIRPORT_TIP = "Kept for this airport's later builds."
CUSTOM_PATCH_TAG = "custom patch"
#: An ⓘ button's tooltip, closed and open (the Mac card's infoButton).
INFO_HELP = {False: "What does this do?", True: "Hide the explanation"}

#: The engine keys of the two switches (``Tile.apply_build_overrides``).
GRADE_KEY = "auto_patch"
FIT_KEY = "modify_custom_airports"
#: The tile setting the airport checkboxes write.
DETAIL_KEY = AIRPORT_DETAIL.LIST_KEY

#: A drag-selection changes the selection per tile: ask once it settles.
DEBOUNCE_MS = 300


def minutes_text(seconds) -> str:
    """``[low, high]`` seconds as "about 2–5 min" (whole minutes, at
    least one) — the Mac app's ``BuildModel.minutesText``."""
    (low_s, high_s) = (float(seconds[0]), float(seconds[1]))
    low = max(1, int(round(min(low_s, high_s) / 60.0)))
    high = max(low, int(round(max(low_s, high_s) / 60.0)))
    return "about %d min" % low if low == high else "about %d–%d min" % (low, high)


def summary_suffix(card) -> str:
    """" · 4 airports · 1 custom airport (2 packs, 1,204 objects)"."""
    if not card:
        return ""
    count = len(graded_codes(card))
    text = " · %d airport%s" % (count, "" if count == 1 else "s")
    packs = card.get("packs") or ()
    custom = len({icao for pack in packs for icao in pack.get("airports", ())})
    if custom:
        objects = sum(int(pack.get("objects", 0)) for pack in packs)
        text += " · %d custom airport%s (%d pack%s, %s objects)" % (
            custom, "" if custom == 1 else "s", len(packs),
            "" if len(packs) == 1 else "s", format(objects, ","))
    return text


def wire_choices(choices) -> dict:
    """``{(lat, lon): value}`` as the engine's commands key it."""
    import O4_File_Names as FNAMES

    return {FNAMES.short_latlon(*tile): value
            for tile, value in choices.items()}


def graded_codes(card) -> list:
    """The checked airports, in the card's order (largest first)."""
    return [row["icao"] for row in (card or {}).get("airports") or ()
            if row.get("graded")]


def total_line(card, grading: bool) -> str:
    """"KATL, KPDK · 2 of 17 airports · adds about 27–43 min to this build"
    (the codes while there are at most three)."""
    codes = graded_codes(card)
    count = len(card.get("airports") or ())
    airports = "%d of %d airport%s" % (len(codes), count,
                                       "" if count == 1 else "s")
    if not grading:
        return airports + " · not graded in this build"
    if not codes:
        return airports + " graded"
    if len(codes) <= 3:
        airports = ", ".join(codes) + " · " + airports
    return "%s · adds %s to this build" % (
        airports, minutes_text(card.get("total_s") or (0, 0)))


def airport_label(row) -> str:
    """The row's tooltip: "KATL Hartsfield - Jackson Atlanta Intl · FAA"."""
    return "%s · %s" % ((row["icao"] + " " + row.get("name", "")).strip(),
                        row.get("ruleset", ""))


def grade_by_default() -> bool:
    """Settings' ``auto_patch``: on unless its mode is "None"."""
    import O4_Airport_Modes as MODES
    import O4_Config_Utils as CFG

    return MODES.normalize_mode(getattr(CFG, "auto_patch", None),
                                GRADE_KEY) != "None"


def fit_by_default() -> bool:
    import O4_Config_Utils as CFG

    return bool(getattr(CFG, "modify_custom_airports", True))


def confirm_fit(parent, question: str) -> bool:
    """The user's yes to turning "Fit custom airport buildings" on for
    tiles with custom patches (owner RULINGS 2026-11-18l, #2172; the
    engine's words, ``O4_Custom_Patches.fit_confirm_text``).  Cancel is
    the default; no question (no custom patch) is a yes."""
    if not question:
        return True
    return ASK.confirm(parent, GLOSSARY.TERMS["fit_buildings"], question,
                       "Continue", destructive=True)


class _Bridge(QObject):
    ready = Signal(object)


class AirportsCard(QGroupBox):
    """The card: grading switch, its airports, fitting switch, its packs."""

    def __init__(self, parent=None):
        super().__init__("✈ Airports", parent)
        self.overrides = {}
        self.card = None
        self._error = ""
        self._loading = False
        self._generation = 0
        self._pending = None
        self._bridge = _Bridge()
        self._bridge.ready.connect(self._on_ready)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(DEBOUNCE_MS)
        self._debounce.timeout.connect(self._ask)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*THEME.margins("related", "tight", "related", "tight"))
        layout.setSpacing(THEME.space("tight"))
        # Wrapping labels (#2413): a QCheckBox clips mid-word.
        self.chk_grade = WrappingCheckBox(GLOSSARY.TERMS["grade_airports"])
        self.chk_grade.setToolTip(
            GLOSSARY.TERMS["grade_airports"] + "\n" + PER_BUILD_TIP)
        self.chk_grade.toggled.connect(
            lambda checked: self._switched(GRADE_KEY, checked))
        self.grade_text = self._caption(GRADE_SENTENCE)
        self.airports_toggle = FlatButton()
        self.airports_toggle.setCheckable(True)
        self.airports_toggle.setChecked(True)      # the checkboxes show
        self.airports_toggle.toggled.connect(self._render)
        never_widen(self.airports_toggle)
        self.airports_text = self._caption("")
        self._make_airport_list()
        self.chk_fit = WrappingCheckBox(GLOSSARY.TERMS["fit_buildings"])
        self.chk_fit.toggled.connect(
            lambda checked: self._switched(FIT_KEY, checked))
        self.fit_text = self._caption(FIT_SENTENCE)
        self.packs_text = self._caption("")
        self.fit_airports_box = QWidget()
        self._fit_airports_layout = QVBoxLayout(self.fit_airports_box)
        self._fit_airports_layout.setContentsMargins(*THEME.margins("indent", 0, 0, 0))
        self._fit_airports_layout.setSpacing(THEME.space("line"))
        self.fit_airport_checks = {}
        self.custom_patch_use = QTCUSTOMUSE.CustomPatchUseList(
            self._custom_patch_use_chosen, indent=THEME.space("indent"))
        self.custom_patch_use.setVisible(False)
        self.library_match_list = PATCHLIB.LibraryMatchList()
        # The explanations sit behind a small "i" (owner 2026-10-27; the
        # Mac card's infoButton): the card shows switches and lists.
        self.grade_info = self._info_button()
        self.fit_info = self._info_button()
        for widget in (self._row(self.chk_grade, self.grade_info),
                       self.grade_text,
                       self.airports_toggle, self.airports_text,
                       self.airports_box,
                       self.custom_patch_use,
                       self.library_match_list,
                       self._row(self.chk_fit, self.fit_info),
                       self.fit_text, self.packs_text,
                       self.fit_airports_box):
            if isinstance(widget, QHBoxLayout):
                layout.addLayout(widget)
            else:
                layout.addWidget(widget)
        self.grade_text.setVisible(False)
        self.fit_text.setVisible(False)
        self.refresh_switches()

    def _make_airport_list(self):
        """The checkboxes, scrolling past :data:`LIST_ROWS`, over their two
        shortcuts and the note."""
        self.airports_box = QWidget()
        box = QVBoxLayout(self.airports_box)
        box.setContentsMargins(*THEME.margins("indent", 0, 0, 0))
        box.setSpacing(THEME.space("line"))
        rows = QWidget()
        self._airports_layout = QVBoxLayout(rows)
        self._airports_layout.setContentsMargins(0, 0, 0, 0)
        self._airports_layout.setSpacing(THEME.space("line"))
        self.airports_scroll = QScrollArea()
        self.airports_scroll.setWidgetResizable(True)
        self.airports_scroll.setFrameShape(QFrame.NoFrame)
        self.airports_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff)
        self.airports_scroll.setWidget(rows)
        box.addWidget(self.airports_scroll)
        buttons = QHBoxLayout()
        self.btn_largest = FlatButton()
        self.btn_largest.setText(LARGEST_BUTTON)
        self.btn_largest.clicked.connect(self._choose_largest)
        self.btn_default = FlatButton()
        self.btn_default.setText(DEFAULT_BUTTON)
        self.btn_default.clicked.connect(
            lambda: self._choose(lambda row: row["default"]))
        for button in (self.btn_largest, self.btn_default):
            buttons.addWidget(button)
        buttons.addStretch(1)
        box.addLayout(buttons)
        box.addWidget(self._caption(CHOICE_NOTE))
        self.airport_checks = {}

    def _info_button(self):
        # The Mac's info.circle glyph, filled while the words show: a
        # "ⓘ" character drew as a text cursor in Segoe UI.
        button = FlatButton()
        button.setIcon(QTGLYPHS.info_icon(False))
        button.setIconSize(QSize(ICON_PT, ICON_PT))
        button.setAccessibleName("About this switch")
        button.setCheckable(True)
        button.setToolTip(INFO_HELP[False])
        button.toggled.connect(
            lambda on: button.setIcon(QTGLYPHS.info_icon(on)))
        button.toggled.connect(lambda on: button.setToolTip(INFO_HELP[on]))
        button.toggled.connect(self._render)
        # Its own width always: a narrow card clips the switch's label,
        # never the "i" (#2413).
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return button

    @staticmethod
    def _row(check, info):
        # Never Ignored beside a stretch: it got zero width and the switch
        # showed no label (#2413).  The switch wraps, the "i" follows it.
        row = QHBoxLayout()
        row.setSpacing(THEME.space("tight"))
        row.addWidget(check, 1)
        row.addWidget(info, 0, Qt.AlignTop)
        return row

    @staticmethod
    def _caption(text):
        label = QLabel(text)
        THEME.tint(label, "secondary")
        wrap_and_never_widen(label)
        return label

    # ── the per-build switches ─────────────────────────────────────────
    def defaults(self) -> dict:
        """Settings' values; fitting as the engine's card reads the tiles
        (off on a tile a custom patch is new to, RULINGS 2026-11-18l)."""
        fit = (self.card or {}).get("fit_buildings")
        return {GRADE_KEY: grade_by_default(),
                FIT_KEY: fit_by_default() if fit is None else bool(fit)}

    def grading(self) -> bool:
        return self.overrides.get(GRADE_KEY, self.defaults()[GRADE_KEY])

    def _switched(self, key, checked):
        if key == FIT_KEY and checked and not confirm_fit(
                self, (self.card or {}).get("fit_confirm", "")):
            self.chk_fit.blockSignals(True)
            self.chk_fit.setChecked(False)
            self.chk_fit.blockSignals(False)
            return
        if self.defaults()[key] == bool(checked):
            self.overrides.pop(key, None)
        else:
            self.overrides[key] = bool(checked)
        self._render()

    def take_overrides(self) -> dict:
        """The press's ``overrides``; the switches go back to Settings."""
        taken = dict(self.overrides)
        self.overrides.clear()
        self.refresh_switches()
        return taken

    def refresh_switches(self):
        """Show this build's switches (Settings' values unless changed)."""
        defaults = self.defaults()
        for (box, key) in ((self.chk_grade, GRADE_KEY),
                           (self.chk_fit, FIT_KEY)):
            box.blockSignals(True)
            box.setChecked(self.overrides.get(key, defaults[key]))
            box.blockSignals(False)
        self._render()

    # ── the engine's answer ────────────────────────────────────────────
    def request(self, cells, custom_build_dir="", choices=None):
        """Ask for ``cells``' card once the selection settles.  ``choices``:
        ``{(lat, lon): value}``, the airports proposed for tiles a search
        picked (``o4_engine.detail_airports.proposed_choices``)."""
        self._pending = ([(int(c[0]), int(c[1])) for c in cells],
                         custom_build_dir, dict(choices or {}))
        self._generation += 1
        if not self._pending[0]:
            self.library_match_list.request([])
            self._debounce.stop()
            (self.card, self._error, self._loading) = (None, "", False)
            self._render()
            return
        self._loading = True
        self._render()
        self._debounce.start()

    def ask_again(self):
        """The same tiles' card, after something it reads changed."""
        if self._pending:
            self.request(*self._pending)

    def _ask(self):
        (cells, folder, choices) = self._pending
        generation = self._generation
        # Once the selection settles, as the Mac asks after its card's
        # debounce (BuildPane.refreshAirportCard): never a match a click.
        self.library_match_list.request(cells)

        def work():
            from o4_engine import build_airports as CARD

            try:
                answer = (generation, CARD.build_airports(
                    cells, folder,
                    live=lambda: generation == self._generation,
                    choices=wire_choices(choices)), "")
            except Exception as error:       # the card says so
                answer = (generation, None, str(error))
            try:
                self._bridge.ready.emit(answer)
            except RuntimeError:
                pass                          # the window went away

        threading.Thread(target=work, daemon=True,
                         name="o4-build-airports").start()

    def _on_ready(self, answer):
        (generation, card, error) = answer
        if generation != self._generation:
            return                            # a newer selection asks
        (self.card, self._error, self._loading) = (card, error, False)
        self._fill_airports()
        self._fill_fit_airports()
        self.custom_patch_use.set_rows((card or {}).get("custom_patch_use"))
        self.refresh_switches()           # the card's fitting default
        changed = getattr(self, "on_card_changed", None)
        if changed is not None:
            changed()

    # ── which airports are graded (owner 2026-12-22) ───────────────────
    def _fill_airports(self):
        rows = (self.card or {}).get("airports") or []
        if [row["icao"] for row in rows] != list(self.airport_checks):
            while self._airports_layout.count():
                self._airports_layout.takeAt(0).widget().deleteLater()
            self.airport_checks = {}
            self._airport_times = {}
            for row in rows:
                self._airports_layout.addWidget(self._airport_row(row))
        checked = graded_codes(self.card)
        for row in rows:
            box = self.airport_checks[row["icao"]]
            last = row["graded"] and len(checked) == 1
            box.blockSignals(True)
            box.setChecked(bool(row["graded"]))
            box.setToolTip(LAST_AIRPORT_TIP if last else airport_label(row))
            box.blockSignals(False)
            self._airport_times[row["icao"]].setText(
                minutes_text(row.get("estimate_s") or (0, 0))
                .removeprefix("about "))
        if rows:
            height = (next(iter(self.airport_checks.values())).sizeHint()
                      .height() + self._airports_layout.spacing())
            self.airports_scroll.setFixedHeight(
                height * min(len(rows), LIST_ROWS))

    def _airport_row(self, row):
        """The checkbox (its code), the name, elided, and the time."""
        code = row["icao"]
        line = QWidget()
        across = QHBoxLayout(line)
        across.setContentsMargins(0, 0, 0, 0)
        box = QCheckBox(code)
        box.toggled.connect(lambda on: self._choose(
            lambda r: on if r["icao"] == code else r["graded"]))
        name = ElidedRowLabel(row.get("name", ""))
        self._airport_times[code] = QLabel()
        across.addWidget(box)
        across.addWidget(name, 1)
        across.addWidget(self._airport_times[code])
        self.airport_checks[code] = box
        return line

    def _choose_largest(self):
        """Each tile's largest airport alone (its first row)."""
        first = {}
        for row in (self.card or {}).get("airports") or ():
            for tile in row["tiles"]:
                first.setdefault(tuple(tile), row["icao"])
        self._choose(lambda row: row["icao"] in first.values())

    def _choose(self, graded):
        """Check the airports ``graded(row)`` names: saved at once for each
        tile it changes, and the card asked again for its time."""
        import O4_Settings_Model as SM
        from o4_engine.detail_airports import tile_choice

        rows = (self.card or {}).get("airports") or []
        wanted = [bool(graded(row)) for row in rows]
        moved = {tuple(tile) for row, on in zip(rows, wanted, strict=True)
                 if on != row["graded"] for tile in row["tiles"]}
        if not moved or not any(wanted):
            self._fill_airports()           # the last one stays checked
            return
        for row, on in zip(rows, wanted, strict=True):
            row["graded"] = on
        (cells, folder, choices) = self._pending
        try:
            for tile in sorted(moved):
                SM.write_tile(*tile, folder, {DETAIL_KEY: tile_choice(
                    rows, tile, keep=tile in choices)})
        except OSError as error:
            QMessageBox.warning(self, GLOSSARY.TERMS["grade_airports"],
                                "Could not save: %s" % error)
        self._fill_airports()
        self._render()
        changed = getattr(self, "on_airports_chosen", None)
        if changed is not None:
            changed(moved)
        self.request(cells, folder, choices)

    # ── the per-airport switches (#2182) ───────────────────────────────
    def _fill_fit_airports(self):
        while self._fit_airports_layout.count():
            item = self._fit_airports_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.fit_airport_checks = {}
        for row in (self.card or {}).get("fit_airports") or ():
            label = row["icao"] + (" · " + CUSTOM_PATCH_TAG
                                   if row.get("custom_patch") else "")
            box = QCheckBox(label)
            box.setChecked(bool(row.get("fit")))
            box.setToolTip(FIT_AIRPORT_TIP)
            box.toggled.connect(
                lambda checked, row=row: self._airport_switched(row, checked))
            never_widen(box)
            self._fit_airports_layout.addWidget(box)
            self.fit_airport_checks[row["icao"]] = box

    def _airport_switched(self, row, checked):
        """One airport's own switch, kept for its later builds."""
        box = self.fit_airport_checks.get(row["icao"])
        if checked and not confirm_fit(self, row.get("confirm", "")):
            if box is not None:
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
            return
        import O4_File_Names as FNAMES
        from o4_engine import build_airports as CARD

        (lat, lon) = row["tile"]
        folder = self._pending[1] if self._pending else ""
        CARD.set_airport_fit(FNAMES.short_latlon(lat, lon), row["icao"],
                             bool(checked), folder)
        row["fit"] = bool(checked)
        rows = (self.card or {}).get("fit_airports") or ()
        if self.card is not None and rows:
            self.card["fit_buildings"] = any(r.get("fit") for r in rows)
        self.refresh_switches()

    # ── the custom-patch pickers (#2179) ───────────────────────────────
    def _custom_patch_use_chosen(self, row, mode):
        """One airport uses its custom patch *mode* from the next build on
        (``O4_Custom_Patches.set_use``); the card is asked again."""
        import O4_Custom_Patches as CUSTOM_PATCHES

        (lat, lon) = row["tile"]
        try:
            CUSTOM_PATCHES.set_use(lat, lon, row["icao"], mode)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, CUSTOM_PATCHES.CUSTOM_PATCH_TITLE,
                                str(error))
        changed = getattr(self, "on_custom_patch_use", None)
        if changed is not None:
            changed((lat, lon))
        self.ask_again()

    # ── the words ──────────────────────────────────────────────────────
    def fit_disabled_reason(self):
        if not self.grading():
            return NEEDS_GRADING
        if self.card is not None and not self.card.get("packs"):
            return NO_PACKS
        return None

    def _render(self, *_):
        card = self.card
        airports = (card or {}).get("airports") or []
        if self._loading and card is None:
            line = "Reading the airports in the selected tiles…"
        elif self._error:
            line = "The airport list could not be read: %s" % self._error
        elif card is None:
            line = ""
        elif not airports:
            line = "No airport in the selected tiles can be graded."
        else:
            line = ""
        self.airports_toggle.setVisible(bool(airports) and not self._error)
        if airports:
            self.airports_toggle.setText(
                ("▾ " if self.airports_toggle.isChecked() else "▸ ")
                + total_line(card, self.grading()))
        self.airports_text.setText(line)
        self.airports_text.setVisible(bool(line))
        self.airports_box.setVisible(
            self.airports_toggle.isVisibleTo(self)
            and self.airports_toggle.isChecked())
        self.airports_box.setEnabled(self.grading())
        reason = self.fit_disabled_reason()
        self.chk_fit.setEnabled(reason is None)
        self.chk_fit.setToolTip(reason or PER_BUILD_TIP)
        self.fit_text.setText(reason or FIT_SENTENCE)
        self.fit_text.setVisible(bool(reason) or self.fit_info.isChecked())
        self.grade_text.setVisible(self.grade_info.isChecked())
        packs = (card or {}).get("packs") or []
        self.packs_text.setText("\n".join(
            ["%s · %s object%s" % (p["name"], format(int(p["objects"]), ","),
                                   "" if int(p["objects"]) == 1 else "s")
             for p in packs] + ([BACKUP_NOTE] if packs else [])))
        self.packs_text.setVisible(bool(packs))
        self.fit_airports_box.setVisible(bool(self.fit_airport_checks))
        self.fit_airports_box.setEnabled(reason is None)
