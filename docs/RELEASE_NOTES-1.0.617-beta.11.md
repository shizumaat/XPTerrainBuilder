# XPTerrainBuilder 1.0.617-beta.11

**Beta 11: a prerelease for outside testers.** Beta 11 is Beta 10 plus eleven
fixes: England's 1 m elevation downloads no longer stall, a stopped build no
longer leaves a false elevation warning behind, and heliports without runway
data are patched, on high-resolution elevation and sharper imagery; builds also get priority over background work, the Adjust
report is kept, and Japan elevation downloads are steadier. If you are coming from Beta 8 or earlier, read the
[Beta 9 notes](https://github.com/shizumaat/XPTerrainBuilder/blob/v1.0.617-beta.11/docs/RELEASE_NOTES-1.0.611-beta.9.md)
for everything that changed there, and the
[testing guide](https://github.com/shizumaat/XPTerrainBuilder/blob/v1.0.617-beta.11/docs/TESTING-GUIDE.md)
for a first build, step by step.

## What this is

XPTerrainBuilder builds X-Plane photoscenery ("ortho" scenery): you pick
1°×1° tiles on a map, choose an imagery provider and build options, and it
produces the mesh, textures and DSF files X-Plane needs. It additionally
regrades paved airport surfaces to FAA/EASA/ICAO geometry instead of draping
them over raw elevation data, and reseats custom airport objects onto the
surface it built.

It is a fork and derivative of
**[Ortho4XP](https://github.com/oscarpilote/Ortho4XP) by Oscar Pilote**.

## What's new in Beta 11

- **England 1 m elevation downloads no longer stall.** England's 1 m
  elevation now comes from the Environment Agency's 5 km tiles, so a build
  no longer sits waiting on "too many requests" (HTTP 429) answers #2394
- **A stopped build no longer reads an all-zero base elevation.** Stopping a
  build part-way could leave the next step reading a base elevation of zero
  everywhere and reporting false datum warnings; it now stops cleanly #2399
- **Heliports without runway data are patched.** X-Plane's runway data lists
  no heliports, so they were skipped. A new setting, "Heliports without
  runway data", chooses which ones get an auto-patch: Off, Installed packs
  (the default: heliports an installed scenery pack provides) or All mapped
  (every heliport OpenStreetMap shows with a helipad) #2400
- **Graded heliports get high-resolution elevation.** A heliport that the
  heliport setting patches now gets the same high-resolution airport
  elevation as a graded airport whenever "High-resolution airport
  elevation" is on, so its pad is graded on 1 m data where it exists
  instead of the coarse base elevation
- **Graded heliports also get the sharper airport imagery.** With "Use
  sharper imagery at airports?" set to airports with ICAO codes, a heliport
  the heliport setting patches now counts as one: it gets the airport zoom
  level and the finest imagery inside its boundary, like a graded airport
- **The step line under a tile's progress bar follows a resumed build.**
  After stopping a tile and resuming it, the steps under its progress bar
  could stay on an orange "Map data" while the build went on; they now show
  the resumed build's steps #2403

- **Edited heliport patches get the airport imagery and elevation.** A
  heliport whose auto-patch you edited is graded like any other patched
  heliport: sharper airport imagery, high-resolution elevation and object
  placement (RULINGS 2026-12-08f)
- **Exporting a tile package shows its progress and can be cancelled.** A
  progress sheet follows the export, a Cancel button stops it, and it ends
  with a clear "saved" or "failed" message; a failed or cancelled export
  removes its unfinished .tmp file, and a tile cannot be exported while it
  is building; the package is written in a local scratch folder and moved
  into place under its final name, so a Dropbox/iCloud folder never keeps a
  .tmp; Saved only after the file is confirmed there; Reveal in Finder shows
  the file or its folder #2407
- **Background work yields to builds.** The engine's background jobs (imagery
  follow-up, world-pack work) now pause while an app build runs, so builds
  get the machine first #2360
- **The Adjust report is kept between opens.** Closing and reopening an
  airport's Adjust view keeps its last report instead of starting blank #2366
- **Japan elevation downloads are steadier.** Japan's elevation tiles are read
  PNG-first from a bounded download pool, and "too many requests" or
  "unavailable" answers (HTTP 429/503) are waited out instead of failing #2362

Everything else is as in Beta 10.

## Download and first launch

| Platform | Artifact |
| --- | --- |
| macOS 14+, **Apple Silicon only** | `XPTerrainBuilder-1.0.617-beta.11-mac.zip` |
| Windows 10/11 x64 | `XPTerrainBuilder-1.0.617-beta.11-win.zip` |
| Linux x86_64 (built on Ubuntu 22.04) | `XPTerrainBuilder-1.0.617-beta.11-linux.AppImage` (or `…-linux.tar.gz`) |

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
chmod +x XPTerrainBuilder-1.0.617-beta.11-linux.AppImage
./XPTerrainBuilder-1.0.617-beta.11-linux.AppImage
```

If your system has no working FUSE, add `--appimage-extract-and-run`. The
**tar.gz** is the same build as a plain folder:

```sh
tar xzf XPTerrainBuilder-1.0.617-beta.11-linux.tar.gz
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
