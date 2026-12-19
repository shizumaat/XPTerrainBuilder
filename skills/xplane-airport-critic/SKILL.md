---
name: xplane-airport-critic
description: Grade an X-Plane airport or airport scenery build — terrain plausibility, object placement (floating/buried/intersecting objects, obstacles in runway safety areas, stands and jetways), pavement accuracy against the orthophoto and CIFP, and painted markings, signs and lights against FAA advisory circulars and ICAO Annex 14. Use when asked to review, critique, grade, audit, QA or sanity-check an X-Plane airport, apt.dat, WED export, scenery pack, DSF overlay or ortho tile build, or to compare one with real-world imagery or regulations.
---

# X-Plane airport critic

Measured checks (scripts) + rendered views that YOU view and judge. Local only: no network, no API key,
never downloads imagery. Python 3.9+ with **numpy**; **Pillow** is needed to read the orthophoto (JPEG/PNG)
and to label images — without it the photo witness and photo checks are skipped. A `7z` binary (or `py7zr`)
is needed only for 7-Zip-compressed DSFs.

## Inputs

| Flag | What | Needed for |
|---|---|---|
| `--pack DIR` (repeatable) | airport scenery pack: `Earth nav data/apt.dat` + overlay DSF(s) + its objects | everything |
| `--icao XXXX` | which airport when the apt.dat holds several | |
| `--mesh DIR_or_DSF` (repeatable) | base-mesh tile (e.g. an Ortho4XP `zOrtho4XP_+33-085` folder) | terrain checks, float/bury, 3-D views |
| `--ortho DIR` | orthophotos: `{ty}_{tx}_{prov}{zl}.jpg` web-mercator chunks (Ortho4XP cache) or any image + world file | real-world witness, pavement-vs-photo checks |
| `--xplane ROOT` | X-Plane install, to resolve `lib/...` objects via `library.txt` | footprints of library objects |
| `--cifp FILE_or_DIR` | `Custom Data/CIFP` or `Resources/default data/CIFP` | thresholds vs ARINC 424, markings vs approaches |
| `--site NAME=LAT,LON[,R]` | extra places to look at | |
| `--grid-m 600` | also tile the whole airport with sites | whole-airport sweeps |

Ask the user for the paths you do not know. Never fetch imagery from the internet unless the user asks.

## Workflow

1. **Prepare** (scripts run in seconds to a few minutes):
   ```
   python3 SKILL_DIR/scripts/critic.py prepare --pack PACK [--mesh TILE] [--ortho DIR] \
       [--xplane ROOT] [--cifp DIR] --out OUT
   ```
   It writes `OUT/report.md` (the measured-only grade), `OUT/review.md` (what to look at),
   `OUT/answers.template.json`, `OUT/index.html` (contact sheet) and `OUT/img/*.png`.
2. **Read** `references/rubric.md` (legend + defect types), then `OUT/review.md`. Use
   `references/regulations.md` for numbers and citations and `references/aptdat-codes.md` for codes.
3. **View every PNG** listed in `review.md` with the Read tool (`OUT/img/overview.png` first). Compare the
   overlay with the photo and the rules; judge the 3-D views for floats, burials, steps and cliffs.
   Confirm or reject each measured finding (`M###`) and add what only an eye can see.
4. **Write** `OUT/answers.json` (shape in the rubric; copy the template) and **ingest**:
   ```
   python3 SKILL_DIR/scripts/critic.py ingest --out OUT
   ```
   It validates the answers, maps every image box to lat/lon, and rewrites `OUT/report.md`,
   `OUT/report.json` and `OUT/index.html` with per-category scores (terrain, objects, pavement, markings,
   real_world), each finding with severity, lat/lon, source (measured / visual) and regulation.
5. **Report** to the user: the score table, the critical and major findings with lat/lon and the
   regulation, where the report and contact sheet are, and what could not be graded (missing inputs are
   listed as NOTEs in `report.md`). Describe places by landmark (runway end, taxiway, stand name) as
   well as lat/lon.

Self-test without any data: `python3 SKILL_DIR/scripts/critic.py smoke --out /tmp/critic-smoke`.

## What is measured vs what needs your eye

Measured (deterministic, with numbers): runway grades / steps / cross-slope and pavement slopes on the
drawn mesh; cliffs next to pavement; object float / bury against the drawn ground; objects, stands and
trees inside the runway, RSA/ROFA (FAA) or strip/RESA (ICAO); stands off pavement, obstructed, overlapping
or facing away from their jetway; duplicate and intersecting objects; runway designators vs heading and
reciprocity; thresholds vs CIFP; markings code vs instrument approaches; runway and pavement edges vs the
photo; hold-line distance to the runway centreline (App G / Table 3-2), hold lines without a red sign;
sign offsets from the pavement edge (18H Table 1-1 / Annex 14 Table 5-5); PAPI side, offset, distance and
angle; unlit instrument runways; dead-end taxiway centrelines; missing windsock.

Your eye: anything the photo shows that the scenery lacks or misplaces (buildings, pavement, paint), the
look of markings X-Plane paints procedurally (runway markings, light strings), jetway-to-door fit,
vehicles and people on supports, roads into walls, and whether each measured finding is real. Design
parameters apt.dat does not carry (RDC, code number, approach minima) are inferred — reject a measured
regulation finding when the real layout in the photo agrees with the scenery.
