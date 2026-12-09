# Qt window: native look on Windows and Linux, light and dark (spec, 2026-12-08)

Lane `lqtnative` (spec only, no production code). Base: `origin/main` fba765f0d.
Runs in the round AFTER the #2413 layout hotfix (lanes `lqtlayout`, `lqtmap`
edit `O4_Qt_GUI.py` now); line numbers below are at fba765f0d and drift once
those land. Phase 1 re-runs the census (Appendix A) before editing.

**Rebased 2026-12-09 (lane `lqtn0`) onto `origin/main` 34e776966 (1.0.618,
the #2412/#2413 Qt hotfix).** Owner answers: RULINGS 2026-12-08t (Q1 the
System/Light/Dark choice; Q2 Windows greys + accent + amber warnings; Q3 all
phases in Beta 12; Q4 File ▸ Settings… with Ctrl+, and no gear). What the
hotfix changed in the references below (section 1's line numbers otherwise
drift by tens of lines; Phase 1 re-runs Appendix A):

| Spec reference (fba765f0d) | At 34e776966 |
|---|---|
| `tests/test_qt_layout_parity.py:326` (Appearance exception) | same line, 326 |
| `O4_Qt_Settings_General.py:11` (exception docstring) | lines 10-11 |
| GUI 1195 toolbar stylesheet `QToolBar { padding: 6px 10px; spacing: 6px; }` | GUI 1206 |
| GUI 1736 splitter handle `palette(mid)` | GUI 1761 (console split) and GUI 1884 (the new side-column split, #2413) |
| `_make_menus` GUI 1845–1922 | GUI 1931–2030 |
| 4.1d "`QKeySequence.Preferences` = no shortcut on Windows or GNOME" | **done in the hotfix**: File ▸ Settings… is the first item with an explicit `Ctrl+,` (GUI 1939) and the macOS `PreferencesRole` |
| 4.1c Quit, 4.1e "About Ortho4XP" | unchanged: GUI 1968 `QAction("Quit")` + `QKeySequence.Quit`; GUI 2015 `"About Ortho4XP"` |
| 4.5 `setFixedHeight(18)` on pack-row buttons (GUI 3889/3903/3914, Pack_ReadOnly 89) | gone: the hotfix's `O4_Qt_Control_Height` style sizes controls; no 18 px pins remain |
| 4.10 / 1.1 Settings 1074 category list pinned to 190 px | the sidebar is `O4_Qt_Settings_Sidebar.SettingsSidebar`, `WIDTH = 230` (Mac `navigationSplitViewColumnWidth(min: 210, ideal: 230, max: 280)`) |
| GUI 259 `COMPLETED_TITLE_COLOR = "#c0c0c0"` | GUI 274 |

Phase 0 landed in lane `lqtn0` as an extension of the existing review
workflow (section 6): `tools/qt_platform_facts.py` and
`.github/workflows/win-qt-screens.yml`. The control-by-control parity census
the owner asked for (2026-12-08T21:02Z) is
`docs/specs/qt-parity-census-20261209.md`, gated by
`tests/test_qt_parity_census.py`.

Owner 2026-12-08T16:00Z, verbatim: "Does the QT app support light/dark
interfaces like the Swift app? If not, I would prefer we mimic the dark style
of the Swift app. My goal is to ideally create something as close as possible
to a native windows app as we can with the QT framework, that follows Windows
conventions for consistent layout, spacing, control styles etc, the same way
we make the Swift app a good native mac app. I love the concept coined by John
Gruber of a "mac assed" mac app. I want us to achieve that with our mac app,
and the similar equivalent on Windows and Linux if possible."

Law in force: RULINGS 2026-10-22f (#1244: the Mac app is the layout
authority; a UI change to one app lands with the other's, gated by
`tests/test_qt_layout_parity.py`); feature freeze until 1.0 (owner
2026-11-27, see Q3); root `CLAUDE.md` "Two UIs".

## 0. Answer to the owner's question, and what was measured

**Short answer: partly, by accident, and it breaks.** The Qt window sets no
style, no palette and no color scheme anywhere (`Ortho4XP_Qt.py` builds a
plain `QApplication`; no `setStyle`/`setPalette`/`QStyleHints` call in any
`O4_Qt_*.py`). Whatever the platform gives by default is what users get:

| Platform | Qt 6.11 default style | Follows OS dark mode today? |
|---|---|---|
| Windows 11 | `windows11` (Qt 6.7+ default there) | yes, the style's own palette flips |
| Windows 10 | `windowsvista` (windows11 style does not run on 10) | **no**, always light |
| Linux | `Fusion` + platform theme | only if the platform theme reports dark (KDE plasma-integration; GNOME via the xdg portal in the gtk3 theme, QTBUG-116197); otherwise light |
| macOS (dev only) | `macos` | yes |

Where it does flip, **154 hard-coded chrome color/style lines** (section 1)
are painted on top. No single hex color is readable in both schemes;
measured WCAG contrast of the colors we hard-code today (4.5:1 is the
minimum for body text):

| Hard-coded today | Used for | on light #FFFFFF | on dark #202020 (Win 11 dark) |
|---|---|---|---|
| `#C03030` / `#C0392B` | errors (Settings, storage) | 5.67 / 5.44 | **2.88 / 3.00** |
| `green` (#008000), `#2E7D32` | done / signed in | 5.14 / 5.13 | **3.17 / 3.18** |
| `#D9822B`, `#C7861B` | warnings, modified-setting dot | **2.93 / 3.06** | 5.57 / 5.32 |
| `#D4A017` | "built with warnings" gold | **2.38** | 6.86 |
| `#FFD60A` | unsaved-edit / pinned star (text) | **1.41** | 11.54 |
| `#c0c0c0` | completed-row title (#1542) | **1.82** | 8.96 |
| `gray` (#808080) | 60 secondary-text sites | **3.95** | **4.13** |
| `#2A7AE2` | running step | **4.22** | **3.86** |

Two more measured defects that this spec fixes on the way:

- **Text size (#827) is ignored by 23 chrome labels.** A stylesheet
  `font-size: 11px` overrides the widget font, so View ▸ Bigger Text never
  reaches it. Measured offscreen (PySide6 6.11.1): at scale 1.6 a plain label
  goes 12 → 19 px, a label with `font-size: 11px` stays 11 px.
- **The `#1244` exception is wrong.** `tests/test_qt_layout_parity.py:326`
  and `O4_Qt_Settings_General.py:11` record "The Mac's Appearance picker is a
  recorded exception: Qt follows the system theme." It does not on Windows 10
  or on most Linux desktops, and where it does, the hard-coded colors fail.
  The Mac app has Settings ▸ General ▸ Appearance (System / Light / Dark,
  `SettingsView.swift:251`, `AppearanceSetting` in
  `XPTerrainBuilderApp.swift:129`); Qt gets the same row (Phase 1) and the
  exception is retired. This is a parity fix, not a new feature (Q3).

Measured in this venv (PySide6 6.11.1, macOS host): `QStyleFactory.keys()` =
`macOS, Windows, Fusion` (no `windows11` plugin on a Mac wheel); on the
`cocoa` platform `setColorScheme(Dark)` flips the palette (Window #1e1e1e,
Accent #0a60ff) and back; **on `offscreen` (what CI runs) `colorScheme()`
stays `Unknown` and `setColorScheme` is ignored** — the palette stays light.
Dark screenshot tests therefore need our own palette (section 3.3, 6.3).

### Qt facts this spec relies on (Qt 6 docs, checked 2026-12-08)

- `QStyleHints.colorScheme` (Qt 6.5) with `colorSchemeChanged`;
  `setColorScheme` / `unsetColorScheme` (Qt 6.8) — "a hint to the system …
  not supported on all platforms" (doc.qt.io/qt-6/qstylehints.html).
- `QStyleHints.accessibility` → `QAccessibilityHints` (Qt 6.10): high
  contrast preference; Qt 6.10 Widgets honor increased contrast in the
  Fusion, macOS and Windows 11 styles; the Windows 11 style reads
  `GetSysColor` under a Contrast theme, else its own Figma colors
  (qt.io blog "High Contrast Mode in Qt 6.10").
- `QPalette.Accent` (Qt 6.6), `PlaceholderText` (5.12), `Link`,
  `LinkVisited`; stylesheets may say `palette(accent)`, `palette(link)`,
  `palette(placeholder-text)`.
- `windows11` style: Qt 6.7+, default on Windows 11, dark + light, does not
  work on Windows 10 (Qt forum / OpenMW #7985); 6.8/6.9 fixes stopped it
  rewriting palettes of scroll bars, menus, combo boxes (QTBUG-138401);
  Segoe UI Variable is used by the Qt Quick Fluent/Universal styles only —
  Widgets keep the application font (QTBUG-139316, Qt 6.9.1).
- `QDialogButtonBox` orders buttons by the style's `SH_DialogButtonLayout`
  (WinLayout / MacLayout / KdeLayout / GnomeLayout); X11 desktops may
  override.
- Standard keys (doc.qt.io/qt-6/qkeysequence.html): `Preferences` = none on
  Windows and GNOME, Ctrl+, on macOS, Ctrl+Shift+, on KDE; `Quit` = none on
  Windows (Alt+F4 is the system's), Ctrl+Q elsewhere; `Refresh` F5;
  `HelpContents` F1 (Windows/Linux); Redo on Windows = Ctrl+Y.
- Windows design (learn.microsoft.com, "Content layout and spacing",
  "Typography", "Geometry"): 4 epx grid; 8 between buttons, 8 control↔header,
  12 control↔label, 12 between content areas, 16 surface edge↔text; type ramp
  Caption 12/16, Body 14/20, Body Strong 14/20 semibold, Subtitle 20/28,
  Title 28/36; semibold (not bold) for emphasis, sentence case everywhere,
  minimum 12 px regular / 14 px semibold; corners 4 px for in-page controls,
  8 px for windows, flyouts, dialogs; menu bar File / Edit / View / … / Help,
  File ends in "Exit".

## 1. Census of hard-coded look in `O4_Qt_*.py`

Regex census (Appendix A) over the 101 `O4_Qt_*.py` files, comments and prose
lines excluded. A line can sit in two categories (e.g. a gray 11 px note),
so category counts sum to more than the unique lines: **153 unique chrome
lines, 128 unique overlay lines**. Plus 42 non-zero `setContentsMargins`
and 37 non-zero `setSpacing` literals (section 1.3).

"chrome" = window furniture drawn on the system background (panes, dialogs,
Settings, rows); "overlay" = drawn ON the map, the 3D preview or imagery,
where the background is the picture, not the theme. Overlay colors may
legitimately keep their own values (section 3.4).

### 1.1 Chrome (replace with semantic roles / platform metrics)

| Purpose → role | Lines | file line(s) (file = `O4_Qt_<name>.py`) |
|---|---|---|
| Secondary text → `secondary` | 60 | Airport_Detail 48; Build_Airports 226; Convert_Tiles 102; Core_Rows 90; Custom_Patch_Use 75; Flight_Plan 131; Fly_Pane 117; GUI 254,258,259,1538,1601,1736,2760,4039,4996,5039,5045,5068; Imagery_OnDemand 26; Library_Storage 48; Pack_Overlaps 249; Patch_Library 152; Patch_Panel 65,85,106,367; Patch_Role 38,50; Patch_Shape_Alt 55,67; Plan_Estimate 92; Preset_Cards 27,55,72,86; Settings 139,227,665,716,723,765,1046,1123,1176,1194; Settings_General 41,59,178,181; Settings_Storage 45; Step_Strip 23,26,39; Storage_Tiers 27; Tile_Path_Row 54; Tile_Stale_Row 52; Tile_World_Row 73; Wizard 304; World_Onboard 45 |
| Warning / caution → `warning` | 15 | Fly_Pane 166; GUI 252,1676; Imagery_Freshness 26; Mesh_Order 23; Missing_Textures 24; Patch_Panel 41,309,323,367; Plan_Estimate 24; Settings 67,68,70; Settings_General 40 |
| Error / destructive → `error` | 8 | Flight_Plan 218; GUI 239,255; Library_Storage 49; Settings 69,526; Settings_Storage 46; Step_Strip 27 |
| Success / done → `success` | 5 | GUI 248,254; Settings 664; Settings_General 39; Step_Strip 25 |
| Accent / link / selection → `accent`, `link`, `selection` | 8 | GUI 1425,1442,1589 (`palette(link)`: already semantic, keep); Imagery_OnDemand 31 (star); Library_Storage 80 (storage bar series — data colors, keep); Patch_Panel 42; Preset_Cards 29 (`palette(highlight)`, keep); Step_Strip 24 |
| Other color literals (icons painted in chrome) | 22 | Activity_List 65; Flight_Plan 40; GUI 239,248,252,259,483,507 (stop/resume glyphs: white on red/green — keep as icon colors, take red/green from roles); Imagery_Freshness 26; Mesh_Order 23; Missing_Textures 24; Patch_Panel 41,42,309; Patch_Shape_Alt 44,45,228,229,231 (slope chart drawn on its own dark plate — overlay-like, keep); Plan_Estimate 24; Step_Strip 24 |
| Inline HTML colors (`<span style='color: …'>`) → `role_css()` | 12 | Settings 765,1221,1227; Settings_Storage 230,231,235; Step_Strip 35,39; Wizard 364,366,368,373 |
| `font-size: Npx` (breaks #827) → caption font via `O4_Qt_Text_Scale.size_text` | 23 | Airport_Detail 48; Convert_Tiles 102; GUI 2760; Imagery_OnDemand 26; Library_Storage 48,49,157; Patch_Role 50; Patch_Shape_Alt 55; Preset_Cards 72,86; Settings 68,70,139,227,723,1176,1194; Settings_General 41; Settings_Storage 45,46; Storage_Tiers 27; World_Onboard 45 |
| `font-weight: bold/600` → `heading` font (semibold on Windows) | 13 | GUI 1601; Gateway_Airports 85; Pack_Adjust 182; Pack_Optimise 132; Pack_Overlaps 189; Patch_Panel 194,222,248; Patch_Shape_Alt 103; Settings 67,68; Tile_World_Row 62; Wizard 304 |
| Box-model stylesheets (padding, radius, borders, splitter) → style metrics | 9 | Activity_List 66,67; GUI 1195 (toolbar `padding: 6px 10px; spacing: 6px`), 1736 (splitter handle `palette(mid)`); Patch_Panel 309; Preset_Cards 27,29; Settings 69 (invalid-field red border); Wizard 128 |
| Fixed pixel sizes → font/style-derived | 25 | Build_History 231; Core_Rows 63,75; GUI 711 (font-derived: OK),1256,1790,2164,3876,3889,3903,3914,5025,5057; Library_Storage 85,147; Pack_Overlaps 186,316; Pack_ReadOnly 89; Patch_Shape_Alt 69,166; Settings 195,205,1074; Widgets 133 (docstring); Wizard 126 |

Notable single sites: `GUI 259` `COMPLETED_TITLE_COLOR = "#c0c0c0"` (1.82:1
on light); `GUI 3889/3903/3914` and `Pack_ReadOnly 89` pin buttons to 18 px
high — the windows11 style draws ~32 px buttons, these will clip; `Settings
1074` pins the category list to 190 px (Segoe UI at 125 % scaling overflows).

Six private copies of one helper — `_caption` (Fly_Pane 113, Patch_Library
150), `_note` (Library_Storage 56, Patch_Panel 60, Patch_Shape_Alt 52),
`_value` (Settings_General 74) — and eight copies of `NOTE_STYLE = "color:
gray; font-size: 11px;"` collapse into the theme module's label factory
(REUSE BEFORE NEW; the duplicate ratchet falls).

### 1.2 Overlay (keep their own colors; review only)

| Purpose | Lines | file line(s) |
|---|---|---|
| Map / 3D / patch overlay colors (tiles, bands, airports, routes, nodes, terrain, markers) | 102 | Fly_Layer 33,38,39,40; Live_Preview 288,289; Map 101,111,120,121,125,342,445,458,1383,1385,1386,1403,1439,1627,1631,1633,1659,1676,1687,1691,1692,1694,1697,1698,1700,1708,1711,1722,1732,1735; Map_Controls 35,56,59,98; Map_Favorite 21,68,73; Map_Hint 32; Map_Key 23,103,114; Map_Labels 32,33,34,35; Map_Legend 28,30,33; Map_World 28,29,30,31,38,116; Object_Inspector 231,233; Pack_Outlines 62,66,67,70,409,414; Patch_Gestures 56,429,430,454,457; Patch_Overlay 50,299,320; Patch_Toolbar 30,34,35; Preview3D_Scene 37,38,39,40,41,416; Preview3D_Window 46,144,184,188,189,193,194,196,199,243; Reticle 62,63; Rotate_Cursor 37; Terrain_Relief 27; Tile_Band 93,119,143,148 |
| HUD box model over the map (dark translucent plates) | 19 | Map 445,459,460; Map_Controls 56; Map_Hint 33; Patch_Toolbar 30,33,36; Preview3D_Window 46,151,155,184,187,190,191,193,196,198,252 |
| Fixed sizes on HUDs | 8 | Map 456; Map_Controls 90,97; Patch_Toolbar 73; Preview3D_Window 53,228,233,251 |
| `font-size: Npx` on HUDs | 4 | Map 452; Map_Controls 58; Preview3D_Window 150,244 |

The map legend colors (`Map_Legend`, `Map_World`) are shared with the Mac
app by value (#1229, #2097) and stay identical across schemes — the tile on
the map does not change color when the OS goes dark, in either app.

### 1.3 Layout metrics

`setContentsMargins`: 107 calls, 65 are `(0, 0, 0, 0)` (nested layouts, fine).
The 42 others use 2, 3, 5, 6, 9, 10, 14, 18, 22 px — off the 4 px grid.
`setSpacing`: 45 calls, values 0/1/2/3/4/6/8. Heaviest files: GUI 28,
Settings 12, Patch_Panel 11, Fly_Pane 8, Build_History 7.

## 2. Target per platform

The rule (section 5): **the Mac app decides WHAT is shown; the platform
decides HOW it looks.** One code path; the platform choice lives in one
module.

### 2.1 Windows 11 — "Windows-assed"

- Style `windows11` (set explicitly, so a stray `QT_STYLE_OVERRIDE` or a
  missing plugin is detected and logged, not silent). Phase 0 confirms the
  PySide6 Windows wheel AND the frozen bundle (`Ortho4XP_Qt.spec`) carry
  `plugins/styles/qmodernwindowsstyle.dll`; the bundle's `excludes` list
  touches no style plugin today.
- Light/dark follow Windows (Settings ▸ Personalization ▸ Colors) through
  the style; Appearance = Light/Dark pins it with `setColorScheme`.
- Accent: the user's Windows accent via `QPalette.Accent` (Qt reads it);
  our `accent`/`selection` roles derive from it, never a literal.
- Font: Qt's Windows default (system message font, Segoe UI 9 pt at 100 %).
  If `Segoe UI Variable Text` is installed (Windows 11), use that family at
  the same point size — never change the size: it carries the user's
  Accessibility ▸ Text size. Headings semibold (600), never bold.
- Metrics: the style's own control heights and paddings (no stylesheet
  padding/border on standard controls — a box-model stylesheet makes
  `QStyleSheetStyle` draw that control itself and it stops looking Fluent).
  Our layouts use the Fluent spacing set (section 4.4).
- Mica / acrylic / custom title bar: not required, not planned (Qt has them
  only as plans: QtCS2024 "Qt on Windows").
- Windows 10: `windows11` does not run there; use `Fusion` with the
  module's Fluent-valued light/dark palettes and follow the registry's
  `AppsUseLightTheme` through `colorScheme` (Phase 0 confirms Qt reports it on Windows 10).

### 2.2 Linux

- Style: whatever the platform theme picks (`Fusion` unless KDE's Breeze or
  a user `QT_STYLE_OVERRIDE`); we never force Fusion over Breeze.
- Light/dark: `colorScheme` from the platform theme (KDE; GNOME via the
  portal's `org.freedesktop.appearance color-scheme` in the gtk3 theme).
  When the platform reports `Unknown` and the user chose System, stay light;
  Appearance = Light/Dark installs the module's Fusion palette for that
  scheme (works on every desktop, also where `setColorScheme` is a no-op).
- Dialog button order from the style (GNOME: Cancel left of OK; KDE: OK
  left) — automatic if every dialog uses `QDialogButtonBox` roles (4.3).
- Font: the desktop's; no family override.

### 2.3 macOS (Qt, developers only)

Users run the Swift app. Qt on macOS stays on the `macos` style and follows
the OS; the same semantic roles apply. No Mac-specific work beyond "it does
not look broken" — it is the developers' smoke test, not a product.

### 2.4 Light / dark, all platforms

- `Ortho4XP_Qt.py` calls `O4_Qt_Theme.install(app, prefs)` right after the
  `QApplication` exists and before the first widget: picks the style
  (2.1–2.3), applies the saved Appearance (System → `unsetColorScheme()`;
  Light/Dark → `setColorScheme(...)` and, where the platform ignores it,
  the module's own palette), and connects `colorSchemeChanged` and
  `QEvent.ApplicationPaletteChange` to one `refresh()`.
- `refresh()` re-colors every widget tagged with a role (the same
  property-tag + `allWidgets()` walk `O4_Qt_Text_Scale.apply_text_scale`
  already uses — reuse that pattern, do not invent a second registry
  shape) and re-renders rich-text labels that embed role colors.
- High contrast (`styleHints().accessibility().contrastPreference()` ==
  `HighContrast`, Qt 6.10+): every semantic role falls back to the platform
  palette's `WindowText` / `Highlight` / `Link` (the system's contrast
  colors); no Fluent hue is painted over a Contrast theme.

## 3. Semantic roles — one small module

New file `Ortho4XP/src/O4_Qt_Theme.py` (one responsibility: the window's
look: style choice, color scheme, semantic roles; ~200 lines). No other
`O4_Qt_*.py` file may contain a chrome color literal after Phase 1.
`tools/blast.py --find palette|theme|note_style` found no existing home
(only `O4_Qt_Selection_Ring.ring_color(palette)`, which becomes a caller).

### 3.1 Public API (frozen for the Phase 1 lane)

```python
ROLES = ("secondary", "tertiary", "warning", "error", "success",
         "accent", "link", "selection")
APPEARANCES = ("system", "light", "dark")     # the Mac's AppearanceSetting
PREF_KEY = "appearance"                        # Qt prefs; Mac: "Appearance"

def install(app, appearance="system") -> None
def set_appearance(appearance: str) -> None     # Settings row calls this
def scheme() -> str                             # "light" | "dark"
def color(role: str) -> QColor                  # for painters
def role_css(role: str) -> str                  # "#rrggbb" for rich text
def tint(widget, role: str) -> widget           # tag + color; follows refresh
def note(text="", role="secondary") -> QLabel   # caption-size label, wraps
def heading(widget) -> widget                   # semibold, scale-following
def refresh() -> None                           # re-tint all tagged widgets
```

`note()` replaces the six private `_note`/`_caption`/`_value` helpers and the
eight `NOTE_STYLE` constants; its size goes through
`O4_Qt_Text_Scale.size_text(points=caption_points())` so #827 holds.

### 3.2 Values

One table, two schemes; contrast ≥ 4.5:1 against `Window` and `Base` of the
same scheme (measured below on Fluent backgrounds #FFFFFF/#F3F3F3/#F9F9F9
and #202020/#2C2C2C/#1E1E1E). Values are the WinUI 3 system fill colors
(Phase 1 confirms them against microsoft-ui-xaml's Common theme resources;
a third-party table was the only web source found).

| Role | Light | Dark | Min contrast measured | Mac app equivalent |
|---|---|---|---|---|
| secondary | `WindowText` at 60.6 % over `Window` (≈#606060–#646464) | `WindowText` at 78.6 % (≈#CFCFCF) | 5.67 / 9.24 | `.secondary` |
| tertiary | `QPalette.Disabled, WindowText` | same | (style's) | `.tertiary` |
| warning | #9D5D00 | #FCE100 | 4.73 / 10.58 | `.orange` |
| error | #C42B1C | #FF99A4 | 5.10 / 6.88 | `.red` |
| success | #0F7B0F | #6CCB5F | 4.90 / 6.88 | `.green` |
| accent | `QPalette.Accent` | `QPalette.Accent` | style's | `.accentColor` |
| link | `QPalette.Link` | `QPalette.Link` | style's | `.link` |
| selection | `QPalette.Highlight` | `QPalette.Highlight` | style's | selection |

`secondary` is blended opaque (not alpha) so rich text and contrast tests
read one color. Hue may differ from the Mac (orange vs Fluent caution
amber/yellow): the MEANING is the Mac's, the HUE is the platform's.

### 3.3 Palettes the module owns

The module carries a full light and a full dark `QPalette` (Fluent-valued:
Window #F3F3F3 / #202020, Base #FFFFFF / #2C2C2C, Text, Button, Highlight
from Accent, Disabled group) used only where the platform cannot give the
scheme: Windows 10 (Fusion), Linux when Appearance is pinned or the
platform reports Unknown, and the `offscreen` platform in tests (measured:
it ignores `setColorScheme`). On Windows 11 and macOS the style's own
palette is never replaced.

### 3.4 Overlays

Map, 3D preview and patch-editor overlays keep their own colors (section
1.2): they sit on imagery, and the Mac app's map does not recolor with the
appearance either. Their HUD plates stay dark translucent in both schemes
(as the Mac's do: `MapCanvasView.swift:760` `.black.opacity(0.45)`). Two follow-ups only: (a) the HUD
`font-size` px literals go through `size_text` (#827), (b) the empty-map
background `Map 342 #233240` is reviewed against the Mac's empty map in
Phase 3. Overlay files are listed by name in the Phase 1 census test as
the allowed set; a new chrome file cannot join it silently.

## 4. Windows conventions checklist (and what changes in our window)

Current menu bar (`O4_Qt_GUI._make_menus`, GUI 1845–1922): File (Settings…
[QKeySequence.Preferences], Select tiles along a flight plan… Ctrl+Shift+O,
— Export/Install/Combine package, — Save patch, Quit [QKeySequence.Quit]);
Edit (Undo, Redo); View (3D preview Ctrl+3, Refresh tiles F5, Toggle
console, — Bigger/Smaller/Actual Size, — Filter); Tools (Link overlays
folder in X-Plane, Allen Coral Atlas…); Help (Show tips, Run setup
assistant…, About Ortho4XP).

| # | Convention (Windows; Linux in brackets where different) | Today | Change |
|---|---|---|---|
| 4.1a | Menu bar File / Edit / View / Tools / Help, sentence case, `…` on items that open a dialog | present; "Toggle console" is a verb toggle | View ▸ "Console" as a checkable item; keep the order |
| 4.1b | Every top menu AND every item has an access key (Alt navigation) | only the five titles have `&` | add `&` to every item, unique per menu (Qt hides them on macOS) |
| 4.1c | File ends with **Exit** (Alt+F4 from the system; no Ctrl+Q) [Linux: **Quit**, Ctrl+Q] | "Quit", `QKeySequence.Quit` (= no key on Windows) | per-platform title from the module's table; shortcut stays `QKeySequence.Quit` |
| 4.1d | Settings: Windows has no standard key; modern apps (Terminal, VS Code) use **Ctrl+,** | File ▸ Settings… with `QKeySequence.Preferences` = **no shortcut on Windows or GNOME** | explicit Ctrl+, on Windows/Linux (KDE: keep Ctrl+Shift+,); placement Q4 |
| 4.1e | Help: F1 opens help; "About <product name>" last | "About Ortho4XP" while the title bar says XPTerrainBuilder; no F1 | "About XPTerrainBuilder" (the Mac's app menu says so); F1 → Show tips |
| 4.1f | Redo = Ctrl+Y on Windows | Ctrl+Shift+Z plus `QKeySequence.Redo` (= Ctrl+Y on Windows) | already right; keep |
| 4.2 | Toolbar = command bar: style-drawn, no custom padding, 8 px between groups, icon+text buttons | stylesheet `QToolBar { padding: 6px 10px; spacing: 6px; }` (GUI 1195) | delete the stylesheet; spacing via `toolbar.layout().setSpacing(THEME.SPACING.between_buttons)` |
| 4.3 | Dialog buttons: OK/primary left of Cancel on Windows, Help far right; Enter = default, Esc = Cancel [GNOME: Cancel left] | 71 `addButton`/`StandardButton` uses, 45 static `QMessageBox` calls | audit: every dialog uses `QDialogButtonBox` roles (never a hand-ordered `QHBoxLayout` of buttons); a test walks every dialog class (6.2) |
| 4.4 | Spacing on the 4 px grid: 8 between buttons, 8 control↔header, 12 control↔label, 12 between groups, 16 window edge↔content | 42 non-zero margins / 37 spacings, many off-grid (3, 5, 6, 9, 10, 14, 18, 22) | `THEME.SPACING` named constants (`tight 4`, `related 8`, `label 12`, `group 12`, `edge 16`); macOS/Linux read `QStyle.pixelMetric(PM_Layout*)` instead |
| 4.5 | Control heights from the style (Fluent ~32 px standard) | `setFixedHeight(18)` on pack-row buttons (GUI 3889,3903,3914; Pack_ReadOnly 89) | drop fixed heights on buttons; size tool buttons from `pixelMetric(PM_SmallIconSize)` |
| 4.6 | Corners 4 px in page, 8 px on windows/flyouts (style does it) | radius literals in Preset_Cards, Patch_Panel 309 confirm box | cards: `QFrame` with `StyledPanel` shape (style draws); confirm box: role-tinted frame without radius literal |
| 4.7 | Fonts: one family, Body for text, Caption (12 px) for notes, semibold for headings; never below 12 px regular | 23 px literals (10–11 px), 13 bold/600 | `note()`/`heading()` (3.1); caption = app point size × 12/14, floor 12 px equivalent |
| 4.8 | Sentence case for all UI text | mostly; "Link overlays folder in X-Plane" OK; verify Settings categories | sweep in Phase 2 (words follow the Mac where the Mac has them, #1244) |
| 4.9 | Window remembers size/position; snaps; DPI-aware (Qt 6 does per-monitor v2) | `QSettings` for splitter; check main window geometry | confirm `saveGeometry/restoreGeometry`; nothing else |
| 4.10 | Settings window: Windows 11 apps apply settings immediately (no OK/Cancel), Close button / Esc closes | Settings is a dialog with category list (Settings 909, 1073) | keep instant-apply (matches Mac); Esc closes; category list width from font metrics, not 190 px |

Out of scope: the Windows title bar, Mica, ribbon, system tray, jump lists.

## 5. WHAT vs HOW in `tests/test_qt_layout_parity.py`

#1244 stays: the manifest lists WHAT (items, order, words) and both apps
must show exactly that. It gains a second, explicit table for HOW, so a
platform difference is a recorded rule, not drift:

```python
#: HOW the Qt window shows a manifest item may follow its platform; WHAT
#: (item, order, words) may not.  (key, Mac form, Qt form per platform)
PLATFORM_FORMS = (
    ("settings_entry", "app menu ▸ Settings… ⌘,",
        {"win": "File ▸ Settings… Ctrl+,", "linux": "File ▸ Settings… Ctrl+,"}),
    ("quit", "app menu ▸ Quit ⌘Q", {"win": "File ▸ Exit", "linux": "File ▸ Quit Ctrl+Q"}),
    ("about", "app menu ▸ About XPTerrainBuilder", {"*": "Help ▸ About XPTerrainBuilder"}),
    ("appearance", 'Picker("Appearance") .segmented', {"*": "combo System/Light/Dark"}),
    ("dialog_buttons", "SwiftUI order", {"*": "QDialogButtonBox roles (style orders)"}),
)
```

Tests added (offscreen, no network):

- `test_qt_platform_forms_are_the_table(window)` — for `sys.platform`'s
  column, the Qt form is what the table says; the Mac column is checked
  statically against the Swift sources like the rest of the file.
- `test_both_apps_offer_the_appearance_choice` — replaces the exception
  comment at line 326 and adds "Appearance" to the General manifest (Mac
  `Picker("Appearance"` ↔ Qt `appearance_combo`, values System/Light/Dark).
- The look rules (no chrome color literal, contrast, metrics) are NOT in the
  parity file; they are platform law, in `tests/test_qt_theme.py` (6.2). A
  `PLATFORM_FORMS` row added without an owner ruling or a convention cited
  in this spec's section 4 is refused in review.

## 6. Phased plan

Each phase is one Opus lane (effort medium; the module design is fixed
here), synthetic-first: offscreen widget tests and screenshot artifacts are
the evidence; no tile build (nothing touches the engine). Each phase lands
with its Mac-side change or a "no Mac change" line (#1244).

### Phase 0 — Windows/Linux facts (S; can fold into Phase 1's first commit)

A one-shot CI probe (`workflow_dispatch`, windows-latest + ubuntu-22.04,
source and frozen): print `QStyleFactory.keys()`, default style name,
`colorScheme()`, `QFont` default family/size, `QPalette.Accent`; confirm the
`windows11` plugin in the wheel and the frozen bundle; grab the main window
under each available style, light and dark (Windows: set
`HKCU\…\Personalize\AppsUseLightTheme` 0/1 with `QT_QPA_PLATFORM=windows`
— Phase 0's first job confirms the runner's desktop session; offscreen cannot show dark), upload
PNGs. Extends an existing probe workflow if one fits (`tools/INDEX.md`),
else lands with its index row.

#### Phase 0 results (lane `lqtn0`, run 48200254223, 2026-12-09; PySide6 6.11.1)

Artifacts `win-qt-screens`, `linux-qt-screens`, `frozen-styles` of
`.github/workflows/win-qt-screens.yml` (`<tag>-facts.txt` beside each PNG).

| Fact | Windows (windows-latest, real desktop session) | Linux (ubuntu-22.04, xcb under Xvfb, no desktop) |
|---|---|---|
| `QStyleFactory.keys()` | windows11, windowsvista, Windows, Fusion | Windows, Fusion |
| style plugins (wheel) | `qmodernwindowsstyle.dll` | none (built-ins only) |
| **frozen bundle** | `_internal/PySide6/plugins/styles/qmodernwindowsstyle.dll` shipped by `Ortho4XP_Qt.spec` | — |
| default style | windows11 | Fusion |
| `colorScheme()` | follows `AppsUseLightTheme` at start: Light / Dark | Unknown (no platform theme) |
| **windows11** dark | own palette flips: Window #1e1e1e, Base #2d2d2d, Text #ffffff, Accent #4cc2ff | — |
| **Fusion** dark on Windows (the Windows 10 path) | **flips too, same palette as windows11** (Window #1e1e1e, Accent #4cc2ff) — no module palette needed on Windows 10 | stays light (Window #efefef) |
| **windowsvista** dark | **never flips** (Window #f0f0f0): never used | — |
| light palette (windows11) | Window #f3f3f3, Base #ffffff, Text #e4000000, Highlight/Accent #0067c0 (runner's accent), Link #003e92 | Window #efefef, Highlight #308cc6 |
| font | Segoe UI 9 pt; **Segoe UI Variable Text is installed** on the runner | Sans Serif 9 pt |
| contrast preference | NoPreference | NoPreference |
| `SH_DialogButtonLayout` | 0 = WinLayout (OK, Cancel, Help: seen in `win-*-message-box.png`) | 0 (no desktop: the KDE/GNOME layouts need their platform theme) |
| layout metrics | margins 9, spacing 6, scroll bar 12, frame 2 | margins 9, spacing 6, scroll bar 14, frame 1 |
| button / field height | 26 / 26 | 22 / 22 |
| `Preferences` key | only the `Settings` media key — **no chord** (the hotfix's explicit Ctrl+, is right) | same |
| `Quit` key | only the `Exit` media key — no Ctrl+Q (4.1c: "Exit", Alt+F4) | Ctrl+Q |
| Redo / Refresh / Find / HelpContents | Ctrl+Y (+Ctrl+Shift+Z) / F5 / Ctrl+F / F1 | Ctrl+Shift+Z / F5 / Ctrl+F / F1 |
| side column at open | 320 px, floor 280 (Build pane content 202, Fly 249) | 320 px, floor 280 |

Consequences for Phase 1: (a) on Windows 11 and Windows 10 the platform
already supplies a dark palette (windows11 or Fusion); the module palette is
needed only on Linux without a platform theme and offscreen; (b) on
Windows 10 the module picks Fusion (vista ignores dark); (c) the hard-coded
chrome colors are what is wrong in dark today — visible in
`win-windows11-dark-settings-general.png` (green Status/Runtime rows on
#1e1e1e); (d) Segoe UI Variable Text exists on Windows Server 2022+ runners,
so the Phase 3 font decision can be tested in CI.

### Phase 1 — light/dark correctness + Appearance row (M)

Files: new `src/O4_Qt_Theme.py`; `Ortho4XP_Qt.py` (install); every chrome
site of section 1.1 (≈30 files; GUI, Settings, Settings_General,
Settings_Storage, Patch_Panel the largest); `O4_Qt_Settings_General.py`
(Appearance row: System/Light/Dark, saved in prefs; docstring exception
removed); `tests/test_qt_layout_parity.py` (exception retired, Appearance
row in the manifest). Mac side: none (the Mac already has the row).

Tests (new `tests/test_qt_theme.py`, offscreen):
1. **Census ratchet**: no `#rgb`/`QColor(literal)`/named color/`font-size:
   \d+px`/`font-weight` in any `O4_Qt_*.py` outside `O4_Qt_Theme.py` and the
   named overlay set; count pinned at 0 for chrome.
2. **Contrast**: for scheme in light, dark: install the module palette,
   build the main window + Settings + each role's `note()`; every
   role-tinted label's color vs its background ≥ 4.5:1 (computed, not pixel).
3. **Scheme switch**: switch light → dark → light via `set_appearance`; every
   tagged widget's palette color equals `color(role)` of the new scheme
   (refresh reached it), rich-text labels re-rendered.
4. **Text scale**: at scale 1.6 every `note()` grows (the #827 regression
   test the 23 sites lacked).
5. **Screenshots**: `window.grab()` of main window, Settings (each
   category), a `QMessageBox`, Build History, in light and dark → PNGs to
   `$O4_QT_SHOTS` (CI uploads as artifacts, `if: always()`). Asserted only
   on: Window background luminance matches the scheme, and the image is not
   blank. No golden-image comparison (fonts differ per runner; would be
   flaky).
6. Twins named by `tools/blast.py` for each touched file; `ratchets.py`
   dupes must FALL (six helpers + eight constants removed).

### Phase 2 — Windows conventions (M)

Files: `O4_Qt_GUI.py` menus/toolbar/pack rows; `O4_Qt_Theme.py`
(`SPACING`, per-platform menu words table); dialogs found by the button
audit; `O4_Qt_Settings.py` (category list width, Esc). Section 4 rows
4.1–4.10. Tests: `test_qt_platform_forms_are_the_table`; a menu test (every
item has a unique access key per menu on win/linux; Exit/Quit per platform;
Ctrl+, present; F1); a dialog audit test (instantiate each `QDialog`
subclass in `O4_Qt_*.py` that can be built offscreen; no `QPushButton`
whose text is OK/Cancel/Close outside a `QDialogButtonBox`); a metrics test
(non-zero margins/spacings are `SPACING` members or `pixelMetric` reads).

### Phase 3 — polish and Linux (S)

Overlay `font-size` px → `size_text`; empty-map background vs Mac; Windows
10 Fusion palette check from Phase 0 artifacts; Linux GNOME/KDE dark from
Phase 0; Segoe UI Variable decision from Phase 0's font readout; high
contrast (Qt 6.10 `accessibility()`), screenshot under a forced high-
contrast palette.

#### Phases 2-3 results (lane `lqtn2`, 2026-12-09)

Done (offscreen tests; Windows/Linux pictures from `win-qt-screens.yml` on
`claude/qt-screens/lqtn2`):

- 4.2 toolbar: the `QToolBar { padding; spacing }` style sheet is gone; the
  style draws it, gaps from `O4_Qt_Theme.space`.
- 4.4 spacing: `SPACING` (line 2, tight 4, related 8, label 12, group 12,
  edge 16, indent) with `space(name)` / `margins(*names)`: Fluent values on
  Windows; `related`/`edge` from the style's `PM_Layout*` elsewhere;
  `indent` = the style's check box indicator + its label gap on every
  platform (a note under a check box lines up with its words).  66 literal
  margins/spacings in chrome files moved to names; one kept (the Settings
  empty-search drop, 40 px); `test_chrome_layouts_space_by_the_platform`.
- 4.6 cards: `Preset_Cards` are `StyledPanel` frames the style draws (no
  radius or border literal); the current card's title takes the accent
  (the Mac's accent ring).
- 4.1b access keys: `O4_Qt_Access_Keys.follow` gives every item of every
  menu (and View ▸ Filter) its own key each time the menu opens, from the
  words the item already says (Windows' E&xit); section titles carry
  `HEADER_PROPERTY` and get none.
- 4.1e F1 = Help ▸ Show Tips; Edit ▸ Find Ctrl+F (the Mac's ⌘F) to the
  toolbar search; File in the Mac's order (flight plan, Save, packages).
- About: `O4_Qt_About.AboutDialog`: the window icon (`install_window_icon`,
  shared with `Ortho4XP_Qt.py`), name, "Version", the Mac's build triple
  words (`BuildInfo.short_sha` = `shortCommit`) and credits as a centred
  note; OK closes.
- 4.3 dialog buttons: every OK / Cancel / Close is a `QDialogButtonBox`
  role (5 hand-ordered rows converted); `test_dialog_buttons_are_button_box_roles`.
- Section 5: `PLATFORM_FORMS` lives in `tests/test_qt_platform_forms.py`
  (`test_qt_layout_parity.py` is 1,846 lines): settings_entry, quit, about,
  find, help_key, appearance, dialog_buttons.
- Settings sidebar: the resting (unfocused / inactive) selection was
  Windows' window grey (#f0f0f0 on #ffffff, #1e1e1e on #2d2d2d);
  `THEME.keep_selection_visible` sets the view's Inactive Highlight to the
  selection over the base at 35 % (text = the base's text), from palette
  roles, re-applied at every scheme change; a Contrast theme keeps the
  system's own highlight.
- High contrast: `install(..., contrast=True)` forces the Contrast look;
  `tools/qt_screens.py --contrast` installs a black / white / cyan / yellow
  palette (Qt cannot switch the OS into a Contrast theme), Windows and
  Linux CI steps.

Not done: Segoe UI Variable Text (needs the owner's read of the Windows
pictures first: the size would not change, the family would); overlay HUD
`font-size` px → `size_text` (Map 452, Map_Controls 58, Preview3D_Window
150, 244); the empty-map background review (Map 342); the remaining
box-model sheets (splitter handles GUI 1780/1903, the segmented mode
switch, toolbar glyph buttons; the Settings invalid-field border became
the error role on the field's text);
GNOME/KDE dark on a real desktop (CI has no desktop theme).

### Order and size

Phase 1 is the one that fixes visible bugs (unreadable text in dark, #827
on notes). Phases 2–3 are polish. Net lines: Phase 1 ≈ +250 (module +
tests) −150 (helpers, constants, stylesheets); Phase 2 ≈ +150 −80.

## 7. Risks

1. **windows11 style + stylesheets.** Any box-model stylesheet (padding,
   border, background) on a standard control makes Qt draw that control
   with `QStyleSheetStyle` instead of the Fluent style — it then looks like
   Windows 95 next to its neighbors. Color-only stylesheets are safe. Rule:
   no box-model stylesheets on standard controls; HUD widgets (our own
   plates over the map) may keep theirs.
2. **Offscreen cannot show dark** (measured). Dark tests use the module's
   palette, so they prove OUR colors, not the windows11 style's. Phase 0's
   real-platform Windows screenshots are the only check of the style in
   dark; they are artifacts a human looks at, not a gate.
3. **Linux dark detection is uneven** (portal backends, Flatpak, LXQt —
   QTBUG-116197, KDE bug 496802). Mitigation: Appearance = Dark always
   works (module palette).
4. **Windows 10** loses the native look (Fusion) but gains dark mode; users
   on 10 already get the dated vista style today.
5. **Concurrent edits.** `O4_Qt_GUI.py` (6,630 lines) is being changed by
   `lqtlayout`/`lqtmap`; Phase 1 starts from their merged head and re-runs
   Appendix A. Phase 1 touches ~30 files — one lane, one PR, no parallel
   Qt lane in those files meanwhile.
6. **Theme module grows into a framework.** Cap: roles, palettes, spacing
   table, menu words; nothing else. Widgets stay in their own files.
7. **Frozen bundle**: PyInstaller must ship the style plugin (Phase 0) and
   the Segoe font is the system's (never bundled).
8. **Qt version drift**: `setColorScheme` needs 6.8, `accessibility()` 6.10,
   `windows11` 6.7; we pin PySide6 6.11.1. Guard each with `hasattr` only
   if the pin is ever lowered — not now (no defensive code for a pin we
   do not run).

## 8. Owner questions (plain words)

- **Q1 — Follow the system, or always dark?** The Mac app follows your
  Mac's light/dark setting and has a System / Light / Dark choice in
  Settings. Recommended: the Windows and Linux app does exactly the same
  (follows Windows' own setting, with the same three-way choice). The
  alternative is "always dark", which no other Windows app does by default.
- **Q2 — "Mimic the dark style" means Windows' dark, not the Mac's?** In
  dark mode the Windows app would use Windows 11's own dark greys and your
  Windows accent color (what File Explorer and Settings look like), not the
  Mac's colors. Warnings would be Windows' amber/yellow instead of the Mac's
  orange. Recommended: yes, native per platform; the meaning of every color
  matches the Mac app.
- **Q3 — Before or after 1.0?** The feature freeze says no new features
  before 1.0. Phase 1 fixes text that is hard or impossible to read in dark
  mode, fixes notes that ignore the text-size setting, and adds the
  Appearance choice the Mac already has — recommended as a bug/parity fix
  before 1.0. Phase 2 (menus, spacing, button sizes) and Phase 3 (polish):
  before 1.0, or "Post 1.0"?
- **Q4 — Where does Settings live on Windows?** Recommended: keep File ▸
  Settings… and add the Ctrl+, shortcut (what Windows Terminal and VS Code
  do), no gear button, so the toolbar stays identical to the Mac's.
  Alternatives: Tools ▸ Options… (classic Office style), or a gear button
  at the right end of the toolbar (Windows 11 Notepad / Paint style).

## Appendix A — census command

The census is regex-based (`O4_Qt_*.py`, comment and prose lines dropped),
run with `venv/bin/python` from `Ortho4XP/`. Categories and patterns:

| Category | Pattern (case-insensitive) |
|---|---|
| secondary | `color:\s*gray`, `palette\(mid\)`, `placeholder-text`, `*_MUTED/FINISHED/COMPLETED/NOTE_STYLE =`, `"waiting"/"skipped"/"live": "gray"` |
| warning | `D9822B`, `C7861B`, `D4A017`, `d97706`, `F29419`, `"orange"`, `color: orange`, `rgba(242,148,25` |
| error | `C03030`, `C0392B`, `E5372B`, `"red"` |
| success | `2E9E4F`, `2E7D32`, `2E9E5B`, `"green"` |
| accent | `palette(link)`, `palette(highlight)`, `0A84FF`, `2A7AE2`, `4C8DFF`, `FFD60A`, `FF9F0A`, `BF5AF2` |
| font-size-px | `font-size:\s*\d+px` |
| font-weight | `font-weight` |
| chrome-metrics | `padding:\s*\d`, `spacing:\s*\d`, `border-radius`, `QSplitter::handle`, `alternate-base`, `border:\s*\d` |
| inline-html | `<span style=`, `<font color` |
| fixed-size | `setFixed(Height|Width|Size)\(` |
| qcolor-literal | `QColor\(\s*(\d|"#|0x|"[a-z])`, `"#[0-9A-F]{6}"`, `rgba?\(` |

Overlay files (colors kept): Map, Map_Labels, Map_Key, Map_Favorite,
Map_World, Map_Legend, Map_Controls, Map_Hint, Fly_Layer, Patch_Overlay,
Patch_Gestures, Patch_Toolbar, Tile_Band, Preview3D_* (7), Pack_Outlines,
Terrain_Relief, Reticle, Selection_Ring, Rotate_Cursor, Object_Inspector,
Live_Preview; plus the chart painters in Patch_Shape_Alt and the series
colors of Library_Storage's bar. Phase 1's census ratchet test
(`tests/test_qt_theme.py`) IS this census thereafter; no separate tool.

## Sources

- doc.qt.io/qt-6/qstylehints.html; doc.qt.io/qt-6/qpalette.html;
  doc.qt.io/qt-6/qdialogbuttonbox.html; doc.qt.io/qt-6/qkeysequence.html;
  doc.qt.io/qt-6.11/whatsnew68.html, whatsnew610.html, whatsnew611.html
- qt.io/blog/high-contrast-mode-in-qt-6.10; qt.io/blog/dark-mode-on-windows-11-with-qt-6.5;
  wiki.qt.io/QtCS2024_Qt_on_Windows; QTBUG-116197, QTBUG-138401,
  QTBUG-139316; gitlab.com/OpenMW/openmw/-/issues/7985
- learn.microsoft.com/windows/apps/design/basics/content-basics (spacing);
  …/signature-experiences/typography; …/signature-experiences/geometry;
  …/develop/ui/controls/menus
