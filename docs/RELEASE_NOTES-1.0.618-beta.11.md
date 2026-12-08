# XPTerrainBuilder 1.0.618-beta.11

**Beta 11 hotfix: a prerelease for outside testers.** 1.0.618 is Beta 11
(1.0.617) plus fixes to the Windows and Linux app (the Qt window). The Mac
app and the scenery it builds are unchanged. For everything else in Beta 11,
read the [1.0.617 Beta 11 notes](https://github.com/shizumaat/XPTerrainBuilder/blob/v1.0.618-beta.11/docs/RELEASE_NOTES-1.0.617-beta.11.md); for a
first build, step by step, the [testing guide](https://github.com/shizumaat/XPTerrainBuilder/blob/v1.0.618-beta.11/docs/TESTING-GUIDE.md).

## What this is

XPTerrainBuilder builds X-Plane photoscenery ("ortho" scenery): you pick
1°×1° tiles on a map, choose an imagery provider and build options, and it
produces the mesh, textures and DSF files X-Plane needs. It additionally
regrades paved airport surfaces to FAA/EASA/ICAO geometry instead of draping
them over raw elevation data, and reseats custom airport objects onto the
surface it built.

It is a fork and derivative of
**[Ortho4XP](https://github.com/oscarpilote/Ortho4XP) by Oscar Pilote**.

## What changed in this build (Windows and Linux app)

- **Settings opens again on Windows.** File > Settings… (Ctrl+,) and the
  toolbar's Settings gear open the Settings window on every platform; in
  1.0.617 the button did nothing on Windows #2412
- **Selecting tiles on the map is much faster.** A click or drag selection
  now answers in well under a tenth of a second, and the map redraws more
  cheaply #2413
- **The window is laid out like the Mac app.** A proper Build · Fly switch,
  a Filter button with its icon, a search field the height of the buttons,
  a full-height side column you can resize (it no longer runs off the
  screen), airport switches that wrap instead of clipping, one consistent
  button look, fields as tall as buttons, and labelled checkboxes; the
  status line no longer covers its row, and long folder paths shorten in
  the middle #2413
- **Settings matches the Mac app.** The search field sits above the list of
  sections, a Selected Overrides section shows what a tile or airport
  changes from your global settings, each overridden setting can be
  reverted on its own, and Reset All to Global clears them together; empty
  paths read "Not set" and long setting names wrap #2413
- **Export and tile windows fit their content** and stay on small screens
  #2413

## Download and first launch

| Platform | Artifact |
| --- | --- |
| macOS 14+, **Apple Silicon only** | `XPTerrainBuilder-1.0.618-beta.11-mac.zip` |
| Windows 10/11 x64 | `XPTerrainBuilder-1.0.618-beta.11-win.zip` |
| Linux x86_64 (built on Ubuntu 22.04) | `XPTerrainBuilder-1.0.618-beta.11-linux.AppImage` (or `…-linux.tar.gz`) |

**macOS.** The app is signed with a Developer ID and notarized by Apple, so
there is nothing to bypass.

1. Quit X-Plane and any earlier XPTerrainBuilder, and unzip the download.
2. Move `XPTerrainBuilder.app` where you want it (e.g. `/Applications`).
3. Double-click it. **No Gatekeeper dialog is expected.**

If a dialog does appear — "cannot be opened because the developer cannot be
verified", "damaged", or any unverified-developer warning — the build you
have is not the signed one. **Report it** with the exact file name you
downloaded, rather than working around it.

macOS builds are **arm64 (Apple Silicon) only**. There is no Intel build.
macOS will ask once for access to removable volumes if your X-Plane folder,
data folder or storage tier is on an external drive; allow it, or the build
waits.

**Windows.** Unzip anywhere and run `XPTerrainBuilder.exe`. The app is not
code-signed yet, so SmartScreen warns about an unrecognized app: click
**More info → Run anyway**. Keep the folder contents together — the app is
portable, not installed.

**Linux.** Download the **AppImage**, make it executable, and run it:

```sh
chmod +x XPTerrainBuilder-1.0.618-beta.11-linux.AppImage
./XPTerrainBuilder-1.0.618-beta.11-linux.AppImage
```

If your system has no working FUSE, add `--appimage-extract-and-run`. The
**tar.gz** is the same build as a plain folder:

```sh
tar xzf XPTerrainBuilder-1.0.618-beta.11-linux.tar.gz
cd XPTerrainBuilder && chmod +x XPTerrainBuilder && ./XPTerrainBuilder
```

On a minimal system install the prerequisites first (both artifacts need
them):

```sh
sudo apt-get install -y libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 p7zip-full
```

`p7zip-full` is required, not optional: installing scenery overlays
extracts 7-Zip archives, and the app refuses that step without it.

## The two folders

XPTerrainBuilder keeps everything writable in **one data folder**, and
installs finished scenery into **your X-Plane folder**. It asks for both on
first run.

- **Data folder** — imagery downloads, elevation and OSM caches, masks,
  built tiles, configuration, logs. Default `~/XPTerrainBuilderData` on
  every platform, deliberately outside the app so that updating the app is
  just replacing the app. Remembered in `~/.ortho4xp/data_root.txt`; the
  `ORTHO4XP_DATA_ROOT` environment variable overrides it. Already have a
  folder from an earlier beta or from Ortho4XP? Point the chooser at it;
  existing downloads, tiles and settings are used as they are.
- **X-Plane folder** — your X-Plane 12 installation. It must contain
  `Custom Scenery` and `Resources/default data/CIFP`; the app checks and
  tells you what is missing. Finished tiles go into the
  `zXPTerrainBuilder World` pack in `Custom Scenery`, and the airport data
  there is what the grading is computed against.

**Disk space.** Settings › Storage › Disk budget holds one budget for
everything the app stores and clears the least recently used tiles first;
an optional external drive (storage tier) takes sharp imagery and rebuild
data. Where on-demand loading is off, budget **3–8 GB per 1°×1° tile at
zoom level 16**, more at higher zoom, plus several GB of shared elevation
and OSM cache and a few GB of temporary space while a build runs.

## How to report a problem

On a failed tile, **Report this problem** fills most of this in for you.
Otherwise open an issue at <https://github.com/shizumaat/XPTerrainBuilder/issues>
and include, in this order:

1. **The version triple.** `VERSION.txt` at the root of your download has
   three lines — `app=`, `engine=`, `sha=`. Paste all three. The same three
   are in the app: **XPTerrainBuilder ▸ About XPTerrainBuilder** on macOS,
   **Help ▸ About** on Windows and Linux.
2. **Your platform** (macOS / Windows / Linux and version), **what you
   did**, which airport (ICAO) or tile coordinates, the imagery provider,
   and which custom scenery pack the airport comes from, if any.
3. **The log.**
   - macOS: `~/Library/Logs/XPTerrainBuilder/engine-stderr.log`
   - Windows and Linux: `<data folder>/logs/engine-stderr.log`
   - That file is the **latest build run only** (its first line names the
     time, the versions and the tiles); the five runs before it are
     `engine-stderr.1.log` (most recent) … `engine-stderr.5.log`.
   - plus the build console pane, copied (it has a copy button).
4. **Screenshots** from the sim of anything visibly wrong, with the airport
   and the rough position (a runway end and a distance, or the taxiway or
   stand name).

## Known issues (planned for Beta 12)

**Multi-level terminals.** How buildings with several floor levels are
seated, and how the ground is graded under them, is being redesigned for
Beta 12. Until then, some terminals with stacked or elevated pieces (decks,
piers, parking garages, island-wide package objects) can show floating or
sunken pieces, for example at MMUN, LEMD's central terminals, LGKR (Corfu)
town objects and RJTT's reclaimed island edges #2266 #2302 #2250 #2363

**Other airport terrain**

- EKVG: the runway is wrapped by a pavement the package draws as taxiway,
  turn pads cut into the safety area, a steep valley past the runway 30 end,
  and the access road and car park leave a cliff #2281 #2282 #2283
- TNCS: turn-around pads are not flat, a terrain model floats at the west
  runway end, and the hill road is cut below grade #2284 #2285 #2286
- TFFJ: terminal and apron sit too high, with a steep slope into the
  approach road #2274
- PHLI: the area north-west of the retaining wall is one flat level with no
  tunnels or trenches #2279
- Bridge and tunnel cases remain: CYYZ tunnel ramps, a taxiway over a tunnel
  and bridge-to-taxiway welds #2237–#2241; thin-walled cuts at KMSO and CYYZ
  #2356; ESSA embankments #2165; RJTT pier decks #2156; KIAH road cuts
  #2128; LFPG's two-level terminal #1717; GEML ground between runway 33 and
  the tunnel mouths #2348
- Airports spanning a tile edge can split a building group across the two
  tiles (EDDH terminal) #2129
- LPPD's bluff would benefit from better elevation data #2166
- An airport that straddles two tiles can be prepared again for the second
  tile, adding most of an hour at LFPG #2384
- Some airports are still slow: EDDF about 70 minutes, KMCI about 26 #1706
  #1951

**Imagery and app**

- Placeholders are still 512 px, so a whole-world install needs more disk
  than planned; 1 px colour placeholders are coming #2147
- Sharp imagery can end in a visible line over water #2049
- The live flight preview can draw a texture X-Plane does not use #2370
- With world-wide packs such as AEP or simHeaven, the overlap prompt appears
  on every build #2227
- Storage cleanup can remove a tile's map cache earlier than its setting and
  does not say why #2207

**Platforms**

- Windows and Linux builds are not code-signed; see the SmartScreen note
  above.
- macOS is Apple Silicon only.
