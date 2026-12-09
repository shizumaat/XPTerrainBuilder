# LDSP wall foot (#2386): architecture review and spec

Scout lldsparch, 2026-12-09. Read-only review after two misses on one objective
(lwallpad 7a3e75efa, lwallA bf3f3b8f6; earlier lldspdeck 8fb77bb7c), RULINGS
2026-12-07a (8). Base: origin/claude/beta12-int c86ce2e9d; RULINGS text of
12-09h / 12-09j / 12-09k from origin/claude/lwallA. Intended home:
`Ortho4XP/docs/specs/ldsp-wall-foot-review-20261209.md`.

Evidence written by this review: `scratch-lldsparch/evidence/` (scripts and
their outputs; the master files them under `frames/lldsparch/`).

## 0. Short version

Both failed rounds looked at ONE object (the wall, `PNewApron03`) and at our
flat low ground. The author's own files say something neither round read:

1. The pack draws the ground at the wall's foot itself. `PNewApron04.obj`
   (also a seasonal-only export, so invisible before 12-09j) is a 13,092 m2
   ground sheet lying outside the wall on the west, south and east: a level
   shelf about 4 m wide at the wall's foot height, then a bank falling at
   about 12 % (1:8) to the low ground 20-25 m out.
2. The author's terrain mesh (`... 03 - Mesh (Aerosoft)`, an Ortho4XP patch)
   is a FILLED plateau: flat deck, a near-vertical step hidden under the
   walkway, low ground outside. No road passes under anything.
3. The road openings at R1, R2 and R3 are recesses modelled in the wall
   (2-5 m deep, floor at the wall's foot height). They are dead-end mouths.
4. In the author's frame our group zero (15.576) and our low level (13.54)
   are both right to within 0.1 m.

So the wall does not float because the wall is wrong or the zero is wrong.
It floats because our pad flattens the author's ground sheet to one level:
the sheet and the wall foot stand 1.2-2.0 m over a flat 13.54 pad.

The general rule is not a wall rule and not option A's 1:3 bank. It is:
**where a seated group draws its own ground as a continuous sloped sheet,
the pad under it takes the sheet's heights instead of one flat level.**
With that, the wall foot is on the ground by construction, the bank is the
author's, the -461 question disappears, and 12-09h's generated deck is not
needed.

This changes what option A meant (roads near the wall rise with the sheet),
so it needs the owner's yes before a lane starts (section 9, Q1).

## 1. What was measured

All heights in metres. "Author frame" = the pack's `y`; our frame = `y` +
15.576; the author's world = `y` + 13.243.

### 1.1 One frame, exactly rigid

`PNewApron01/02/03/04` and 52 other rows are placed at ONE origin
(16.299040112, 43.536635481), heading 0, on-ground: 56 `OBJECT` rows of the
pack's pristine tile DSF share it (the DSFTool dump is not kept; command in
section 8.0). The relation between wall, sheet and terminal is therefore
exact, not "assumed" as 12-09k option (B) took it.

The author's terrain at that origin is 13.243 (`evidence/author_zero.txt`).

| level | author `y` | author world | ours (z0 15.576) | our build today |
|---|---|---|---|---|
| deck top (mesh) | +3.06 (DSF +3.00) | 16.30 (16.25) | 18.63 | apron 18.55 at the terminal, 17.6-18.2 at the south edge |
| terminal airside wall bottoms | +2.97 | 16.21 | 18.55 | 18.55 |
| walkway floor | +3.2 to +3.3 | 16.44-16.54 | 18.78-18.88 | 0.6-1.2 over the apron |
| wall foot, S and E | 0.00 | 13.24 | 15.58 | floats 2.04 |
| wall foot, W end | -0.86 | 12.38 | 14.72 | buried 3.5 (apron overrun) |
| sheet shelf at the foot | 0.0 (S/E), -0.55 (W) | 13.24 / 12.69 | 15.58 / 15.03 | floats 1.5-2.0 |
| sheet outer edge | -2.4 to -2.7 | 10.5-10.8 | 12.9-13.2 | buried 0.3-0.6 |
| author mesh at the sheet's outer edge | -2.4 to -2.6 | 10.6-10.8 | 13.0-13.2 | pad 13.54 |
| terminal groundside floor (root) | -2.04 | 11.20 | 13.54 | 13.54 |

Group zero: the author's deck stands 0.09 m over the door line the seat uses
(12-07a (4)). **The zero 15.576 is right.** The root level -2.037 is the
author's low ground to within 0.0-0.5 m. Nothing in the seat should move.

### 1.2 The author's mesh (`evidence/author_patch_xsect.txt`, `author_dsf_xsect.txt`)

The mesh pack ships its Ortho4XP patch (`Patches/+40+010/+43+016/LDSP.patch.osm`,
1,989 triangles with `alt_abs`) and the built DSF. The DSF agrees with the
patch: median -0.05 m, 5th-95th percentile -0.28 to +0.43 over 1,316 vertices.

- Deck: flat 16.30 (DSF 16.25) over the whole walled area.
- Step: 103 triangles drop more than 3 m; mean slope 74 degrees; plan run
  median 1.7 m. It is a cliff, not a bank.
- Where the step stands, measured from the wall's foot line (+ = deck side):
  S and E wall +5 to +7 m (under the walkway floor); W wall 0 to +1 m for
  20-60 m from the west end, +3 to +6 m at the west end.
- Low ground outside: 11.0-11.3 along S and E, rising to 12.2-12.3 at the
  west end.
- Under R1, R2, R3 and where ways -479 and -577 cross: low ground up to the
  step, then the deck (`evidence/author_patch_roads.txt`). Filled, not bored.

Against the wall: the mesh alone leaves the S/E wall foot 2.1 m over the
mesh. The author closes that gap with the sheet, not with terrain.

### 1.3 The sheet `PNewApron04.obj` (`evidence/sheet_PNewApron04.txt`, `sheet_profile.txt`)

417 triangles, 13,092 m2 in plan, 12,775 m2 near-horizontal, no vertical
faces, no `ATTR_hard`, `y` -2.70 to +3.61. Every 10 m along the wall:

- S and E wall (70-210 m): `y` 0.00 from the foot to 4 m out, then a
  constant fall to -2.4 .. -2.7 at 17.5-25.5 m out; mean grade 10.4-12.1 %.
  The author's mesh at that outer edge is within 0.15 m of the sheet.
- W wall (10-60 m): -0.50 to -0.57 for 12-18 m, then -1.0 to -1.9 at
  36-45 m; mean grade 0.9-2.9 %.
- West end (0-10 m): rises to +0.8, the start of a ramp to the deck
  (`y` +1.3 to +3.3 further north-west).
- Slope by plan area: median 9.9 %, 90th percentile 30.9 %, 95th 40.4 %.
- 11,621 m2 of it stands more than 0.5 m over the root level; 400 m2 dips
  under it (the buried outer edge).

Mapped ways on it: -461 reads sheet `y` -0.36 to -0.95 (ours 14.6-15.2,
+1.1 to +1.7 over today's 13.54); -479 climbs -0.82 to 0.00 at the wall;
-577 -0.42 to 0.00; R1 -0.38, R3 +0.02, R2 inside the wall's recess.

The author's own road network (`... 01 - Roads (Aerosoft)`, 275 segments,
`evidence/author_roads_pack.txt`): the nearest road runs 23-32 m outside the
wall on the mesh at `y` -2.4 to -2.8 (ours 12.8-13.2). None lies on the
sheet, none crosses the wall. This is the owner's "roads at 13.1-13.6".

### 1.4 The wall `PNewApron03.obj` (`evidence/pack_obj_xsect.txt`)

Lowest geometry by offset from the foot line: the foot at -1..0 m; walkway
floor 3.2-3.3 from +1 m inward; canopy 4.76 overhanging outward. Three
places have a floor at foot height running into the wall: 0-20 m (to +2 m,
`y` -0.86; R1 at 7 m), 100-140 m (to +5 m, `y` 0.00; R2 at 108 m), 140-160 m
(to +3 m; R3 at 157 m). These are the road mouths. Behind them the author's
mesh is the step.

### 1.5 Not verified

- How beta12-int reads `PNewApron04` today. No capture with the seasonal
  index is kept: `frames/lb12base/cap/LDSP.pkl` predates 12-09j, and the
  lwallpad / lwallA captures were lane-local and are gone. Indirect signs in
  `frames/lwallA/ctl/replay.log`: `sunken_ramp_m2` 0 -> 8,267.1 and the
  slice `building1/p1` `y_lo` -1.96 -> -0.86 (root -0.93 -> -2.04) against
  `frames/lb12base/rep/LDSP/replay.log`. Stage 0 settles it.
- Whether the walkway floor (3.25 over a foot at 0; storey 3.0) enters the
  contact plan or is cut off as an overhang (`geom/underside_map.py`
  module doc, "OVERHANGS SET NO PERIMETER").
- Which roads X-Plane draws at LDSP (the author's Roads pack excludes the
  network over the airport box; our overlay was not read).
- The real airport. Everything here is the author's model, as the owner
  asked.
- RULINGS "2026-10-28t" (cited by 12-09k): `docq.py ruling` finds no such
  entry.

## 2. Root cause

Three gaps, in order of weight.

**G1. A pad is one level; the reader throws the sheet away.**
`airport/underside_levels.py` (module doc, THE LEVELS): a floored piece is a
level only when flat (`pad_slope_max` 1 %, spread <= `LEVEL_DZ` 0.25) and
at least ~50 m2; "A small or sloped piece joins the adjacent LOWER level it
touches, else the ground pad." `planar/low_slices.py:350-351` keeps only
levels at or under `-floor_split_m`; `constraints/group_pads.py:106-110`
gives the root one plurality floor; `constraints/group_seat.pin_pads` pins
every pad face at `z0 + y_k`. A 13,092 m2 authored ground surface that is
neither flat nor one plane (11-19o admits one plane at 5 %) has no
representation, so it is pinned at the root's -2.04. The law already says
otherwise: principle 7 "ground follows the underside", principle 9 "a base
authored on a slope gets ground on that slope", 12-08q (1) "a floor lying on
the ground" is a contact.

**G2. A contact above the root has nowhere to go.** Slices are lower levels
only. The wall foot (75 cells, `y` 0 / -0.86) is neither a floor nor under
the root, so it rides the root 2 m down. This is the gap both lanes named.
It is real, but at LDSP it is a consequence of G1: the foot stands on the
sheet's shelf. Fix G1 and the foot is grounded without a foot rule.

**G3. The wall law lives in another world.** `airport/wall_class.py` admits
free thin walls by plan width, DEM step and a DEM seat. A wall inside a
rigid group has its seat from the group, a plan fused with its walkway, and
(here) a DEM with no step. lwallA forced it through and broke the group
(`retaining_seat` re-seated 56 rows). Do not route group members through
`wall_class`. 12-08l forbids the shape test it would need.

Why two rounds missed: the brief framed the wall as the subject. The sheet
arrived in the same 12-09j change (14 seasonal objects) and was never listed.
Process note for briefs: after a change that makes new objects visible, list
ALL of them at the site before naming a mechanism.

## 3. The rule

**GRADED LEVEL (general; no airport, pack or object named).** Over a root
pad's block, the owner group's FLOORED contact cells that `flat_levels`
today returns as not flat are read again as GRADED PIECES. A graded piece is
a 4-connected set of floored cells where

- neighbouring contact heights differ by at most `SHEET_STEP_M`
  (`geom/underside_map.py`, the existing sheet-continuity number);
- the cell-to-cell gradient is at most `emit.design.bank_slope` (0.33; a
  steeper cell is a wall or a step and ends the piece);
- it holds at least `[building_pad] level_min_m2`;
- somewhere it stands more than `floor_split_m` (0.5) from the level it
  would have joined (otherwise today's behaviour stands and nothing moves);
- nothing of the group lies below it there (it is the contact, 12-08q (1)).

Under a graded piece the ground takes the contact heights:
`z(v) = z0 + max(y(v), y_join) - under`, `y(v)` the piece's contact height
at the vertex (bilinear on the map grid), `y_join` the level of the pad it
borders, `under` the stand-off pack ground already uses
(`geom/terrain_deck.UNDER_M`, 0.1). The `max` makes the piece meet its
neighbour level with no riser and leaves a dipping outer edge buried, as the
author drew it.

Consequences that need no further rule:

- A wall or post foot of the group standing on the piece is on the ground.
- A recess floor at foot height is part of the piece: the ground runs into
  the mouth to the recess's back.
- Mapped roads over the piece are on it, as roads over a lower level are
  today (`planar/low_level._with_roads`, #1291).
- The step from the piece up to the deck stands at the piece's inner edge,
  under the walkway: a riser strip, as every slice has (12-04f).

What it is not: no shape class (12-08l) - the same contact map, read at full
resolution, a flat level being the special case; no change to the group, its
zero or any written row (12-08l/p); no DEM witness.

Numbers: all existing keys. No new threshold.

## 4. Mechanism (for the lane; file names are where the change belongs)

1. READ - `airport/underside_levels.py`: `flat_levels` returns the not-flat
   pieces it now folds away as graded pieces (cells, heights), under the
   gates of section 3. One new record type beside `_Level`.
2. CUT - `planar/low_slices.py`: a graded piece is cut from the root like a
   slice (`low_level.level_cut` inside the root, `_beyond` outside it) and
   registered in `reg.landings` with a NEW kind (not `low_level`: four
   readers branch on that literal, section 5) carrying its height grid.
   Two differences from a slice: (a) it is not trimmed off its own contact
   cells by `wall_shade`; (b) the airside keep-off is section 6's cut, not
   `pad_frontage_m`.
3. FACE CLASS - mint its faces in the bank class pad readers already skip
   (`model/planar.level_pad_ref` returns `None` for a `#` tail that is not a
   digit; `runout:<k>#collar` is the precedent, `classify/ramp_runout.py`),
   so the 1 % pad law and the pad verifier never see it.
4. PIN - `constraints/group_seat._pins` already maps vertex -> (seat, y_k,
   ref); for a graded face `y_k` is per vertex. Hard, between the stages,
   like a pad.
5. PRECEDENCE - a surface that is a graded piece is not a sunken-ramp shade
   (`airport/sunken_ramp.py`) and mints no ramp run-out
   (`airport/ramp_feet.py`): one reading per surface. Stage 0 says whether
   either fires at LDSP today.
6. G3b unchanged: group 61 `has_pad`.

Build time: one extra pass over cells `flat_levels` already holds, one
`level_cut` per piece; milliseconds per airport. Statement for the brief:
under 1 % of the 60 s airport budget; confirm from the stage clocks.

## 5. Consumer census (RULINGS 2026-08-30l) - seed table

One row per pass that reads a registered level or a bank-class pad face.
The lane verifies every row with `tools/blast.py --find` before code and
records the result in the twin test.

| reader | reads | graded piece needs |
|---|---|---|
| `planar/low_slices.py:379` | mints `low_level` records | mint the new kind beside it |
| `constraints/group_pads.py:173` | `kind == "low_level"` -> `y_lo` | owner = slicer's `gid`; level per vertex, not `yk` |
| `constraints/pads.py:606` | `kind != "low_level"` | must not take the pad plane rows |
| `constraints/riser.py:68,169` | low levels' risers | riser only on the deck side; none where `max(y, y_join)` joins |
| `constraints/platform.py:619` | `landing_rows` | no flat hold |
| `planar/build.py:172` | counters `low_level*` | own counters |
| `constraints/group_seat.py` `_pins`, `pin_pads`, `_welds` | pad faces of a seat | per-vertex pin; roads weld to it |
| `constraints/group_publish` | reads seats off solved pads | read `z - y(v)`, or skip the piece |
| `planar/pad_cut.py` `apron_cut_to_pads`, `airside_clip` | pad footprints vs airside | section 6 |
| `planar/low_level.py` `_with_roads` | roads over a level | same reading |
| `constraints/pad_frontage_gs.py`, `pad_fronting.py`, `pad_ramp.py`, `pad_road_reach.py`, `classify/pad_road_exit.py` | roads and lots meeting pads | meet the piece at its edge height |
| `planar/pad_terrace.py`, `emit.toml:313` | pad / apron terrace | the deck-side riser is a declared step |
| `verify/pads.py`, `constraints/pad_relief.py` | pad flatness | skipped by face class |
| `airport/sunken_ramp.py`, `airport/ramp_feet.py`, `classify/ramp_runout.py` | sloped member surfaces | precedence (4.5) |
| `classify/group_pad_mint.py` (G3b) | `has_pad`, shade | unchanged |
| `tools/check_grade.py` `LAW_FAMILIES` | patch faces by role | bank class: groundside, reported not gated |
| `tools/harness/drawn_gate.py` | patch -> drawn, objects | 0.5 m ground bar applies |
| object stage: rebake plan `seat.pads`, `airport/written_seat_census.py` | seat agreement | group seat unchanged; add the piece to `seat.pads` with its kind |
| `provenance` / `pipeline/stage_code.py` | stage digests | new module names registered |

Trim at the derivation site: the piece is clipped once, in `low_slices`.

Heightfield: single-valued everywhere. The piece is a function `z(e, n)`;
the only step is the riser strip under the walkway (1.7-3.0 m over the
strip's width, `max(identity spacing, 2 x grid)`), hidden by the wall and
the walkway floor as a slice's riser is hidden by its wall (12-04f).

## 6. The crossings, the west apron, the bank

**Crossings: follow the author - filled, with the pack's mouths. No
generated deck.** The author bored nothing; the mouths are recesses whose
floors are part of the graded piece. Emittable with no overhang. A mapped
way that runs through a mouth onto the deck (-479: 13.54 -> 17.71 in 10 m
today, the R2 road step 1.21 m) meets the riser at the recess's back. Rule:
a groundside road whose line crosses a graded piece's deck-side riser is
CUT at the riser (the stretch on the piece keeps the piece's height; the
stretch on the deck keeps the deck's); the step is a declared step at a
group's wall (principle 14) and the road-step gate reads it as it reads a
pack wall's terrace (10-15a (2)). If the lane finds no existing "declared
step" row for a road at a group riser, it STOPS and reports; that is the
only place this spec may need a second mechanism.

**12-09h's whole-area deck is no longer needed here.** Its premise was "the
pack provides no hard deck and no walls"; with 12-09j the pack provides the
wall, the mouths and the ground at the foot, and the author's own mesh is a
filled plateau. Recommend recording 12-09h (2) as not applied where the
pack's own wall and mouths bound the area (Q2). The generated-deck family
stays what it is (taxi routes over roads, 11-16y).

**West apron (airside is king).** `pav2` runs 4-8 m past the W wall at
17.6-18.2 over a sheet at 15.0. The piece's cells under airside pavement are
the witness: the pack's own ground lies more than `floor_split_m` under
the solved apron, beyond a wall of the same
group. The cut is 2026-09-23a's (`planar/pad_cut.apron_cut_to_pads`, "apron
does not extend under building pads"; LDSP already cuts 3,216 m2 of `pav2`
this way), extended to graded pieces, under these guards:

- no runway, taxi route (apt.dat 1202 edge) or stand within the cut grown by
  the family's clearance; any hit refuses the whole cut and lists the site;
- the kept apron moves at most 0.5 m anywhere and gains no new airside
  violation (12-07d bar 2);
- the area cut is reported per polygon. Expected at LDSP: about 69 m x 4-8 m,
  roughly 300-550 m2 (the lane measures it).

The apron's height is never changed to meet the sheet.

**The -461 bank.** Dissolved. The author's bank is 10-12 % over 17-25 m, not
1:3 inside 4-6.5 m. Way -461 lies on the bank at sheet `y` -0.4 to -0.95
(ours 14.6-15.2). Its along-road grade on the sheet is at most 5 % (first
10 m), under 1.1 % after; across the road the sheet falls about 12 %. The
road strip is level across by the road law, so it benches into the bank
with side slopes under 1:3. Report the cross-fall; do not add a cap.

**Walkway floor over the apron (0.6-1.2 m).** The author's deck is flat at
the door level; ours sags about 1 m to the south edge because the airside
solve follows a DEM that predates the deck. The walkway's inner edge is a
second airside contact of the group. 12-07a (7) already lets the apron rise
up to 0.5 m to meet it; the rest (0.1-0.7 m) needs the owner (Q3). Not part
of this round's gate.

## 7. Stages and bars

Stage 0 (no code; settles 1.5): one fresh capture on beta12-int, then three
reads. STOP and report if any answer contradicts section 2.

- is `PNewApron04` in group 61, and are its cells floored contact cells?
- what do `flat_levels` return for group 61 over `building1` (expect the
  sheet folded into the root)?
- what is the 8,267 m2 sunken-ramp shade, and does `ramp_feet` find a foot?

Stage 1: read + cut + pin (4.1-4.5), synthetic first (a flat root with a
shelf-and-bank sheet and a wall on it; a sheet that is one plane; a sheet
under 0.5 m off its level, which must change nothing).

Stage 2: the west apron cut and the road cut at the riser (section 6).

Stage 3: census across the registered captures (12-07d (19)): how many
groups gain a graded piece, total area, largest ground move. A population
change at an airport other than LDSP is a rule change and goes to the
master before integration (owner 11-20).

Bars (12-07d template; replay evidence, integration builds once, 11-17r):

1. Scorecard, group 61: the wall foot's distance to drawn ground at every
   10 m of `evidence/author_patch_xsect.txt`'s stations <= 0.5 m (today
   1.48-2.04 afloat S/E, 2.7-3.5 buried W); the sheet nowhere more than
   0.5 m over or under the ground except its dipping edge (<= 0.7 m
   buried). No other group worse than control by more than 0.5 m.
2. Airside: movers <= 0.5 m, no new airside violation, thresholds on pins;
   `pav2` area cut reported; no taxi route or stand in the cut.
3. Seat agreement: group 61 z0 15.576 +/- 0.05 in patch and object stage;
   0 rows of the frame re-seated (lwallA's failure: 56).
4. Groundside table, reported not gated: road steps at R1 / R2 / R3 and
   G2374 (control 1.15 / 1.21 / 0.0 / 1.21), heights of -461, -479, -577,
   -459 along their length, cross-fall of -461.
5. Object count unchanged (12-07b).
6. Ground truth check (acceptance only, never in code, 05e/05g): our ground
   minus (author mesh or sheet, whichever is higher, + 2.333) at the
   stations of section 1.2, reported; expected within 0.5 m outside the
   wall.

## 8. Commands (from `Ortho4XP/`, lane worktree on beta12-int; one heavy job at a time through machine admission)

8.0 The author's files (read-only; what this review ran):

    Utils/mac/DSFTool --dsf2text <copy of the pack tile DSF .anchor_bak> apt.txt
    Utils/mac/DSFTool --dsf2text <copy of the mesh pack DSF> mesh.txt
    venv/bin/python <scratch>/evidence/tin.py | org.py | rd.py | mv.py | mv2.py | ob.py | ob4.py | ob5.py | rn.py

8.1 Capture and control:

    tools/harness/lane_worktree.sh up lgraded origin/claude/beta12-int
    venv/bin/python tools/v2_solve_replay.py --capture LDSP --out tmp/lgraded/cap/LDSP.pkl
    venv/bin/python tools/v2_solve_replay.py --replay tmp/lgraded/cap/LDSP.pkl --from classify --emit --rebake-plan --verify   # control, then the arm
    venv/bin/python tools/harness/drawn_gate.py LDSP --predict <PATCH> \
        --site R1=43.534645807,16.296538798 --site R2=43.534435180,16.297383334 \
        --site R3=43.534651675,16.297919802 --site G2374=43.5349,16.2974,150

The exact replay output flags are as the lwallA control used them
(`frames/lwallA/ctl/replay.log`); the lane copies that invocation.

8.2 Profiles (promote, do not rewrite - second use, RULINGS 7e90032):
`frames/lwallpad/evidence/wallprof.py`, `roadprof.py`,
`frames/lwallA/evidence/xsect.py` on control and arm.

8.3 Census: the Stage 3 replay over the registered captures
(`tools/harness/frames.py list <ICAO>`), `--from classify --emit`, one at a
time.

8.4 Integration (master, once, 11-17r / 11-13g):

    venv/bin/python tools/harness/build_airport.py LDSP --tile 43 16 --pack-copy
    venv/bin/python tools/harness/drawn_gate.py LDSP --tag T --site ... --against BASE.json

A drawn pass needs this build; nothing in this review is a drawn result.

## 9. Owner questions

**Q1. The author draws the ground at the wall's foot as a shelf and a gentle
bank, and the service roads beside the wall ride it. Do we follow that?**
It means the ground and the mapped service roads within about 20-25 m of the
wall rise up to 2 m to the wall's foot (the road along the south wall would
stand 1.1-1.7 m higher than today), and the low road level (13.1-13.6) holds
from the bank's toe outward, where the author's own roads run. It replaces
option A's low roads with a steep bank at the foot. Recommend YES: it is
what the author built, it needs no new number, and it is what "a pad under
the walls and the roads would grade to it" described.

**Q2. At the three road openings, do we do what the author did - solid deck,
the pack's own mouths, roads ending at the mouth - and drop the generated
whole-area deck of 12-09h?** Recommend YES. The author's terrain is a filled
plateau and the mouths are modelled recesses; nothing passes under the
apron in the pack either.

**Q3. May the apron along the covered walkway rise to meet the walkway
floor?** The author's deck is level with the terminal doors; ours dips about
1 m toward the south edge, leaving the walkway 0.6-1.2 m proud. Existing law
allows 0.5 m. Recommend: apply the 0.5 m now, read the result in the sim,
then decide whether this deck may be held level (up to 1.2 m).
