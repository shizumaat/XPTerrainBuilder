# lsheetframe: pads, sheets and slices in the group's height frame (2026-12-18)

STATUS: a miss, kept out of 1.0.630. Next step is a design review, not a second
attempt on this branch. Branch `claude/lsheetframe`, base `2a066c759`.

## Goal and cause of the pits
A group's pads, graded sheets and level slices must be read in one height frame
(`Ortho4XP/docs/SEATING-CONTRACT.md` 3 and 5). `airport/sheet_level._shift`
returned 0 for every map, and `planar/low_slices` read raw heights, while the
seat pins at the group's zero. A sheet on an anchor whose zero stands above the
group's was pinned that much too low: KSEA building11 8.585 m, KATL building26
5.307 m.

## What the branch does
`plan_cells`, `shade_cells` and `slice_pads` read through
`geom/underside_map.framed_map` with `Airport.group_frames.ref`. A map with no
frame is left out, counted (`low_level_unframed_maps`) and warned of.
`geom/valid_area.common` also guards a GEOS TopologyException in
`low_slices._root_pieces`; the KSEA capture crashes on it without this branch.

## Why it is a miss
Graded sheets are cut only ABOVE a pad's level; below it only FLAT levels are
cut. In the group's frame the graded floors of a lower anchor stand below the
pad. No rule cuts them, so the pad covers them. Read at zero they were kept by
accident, at the right height.

All figures are judge replays `--from classify`, before and after on one
capture; no tile was built. Captures: KSEA and KATL are Dec 17 (their load stage
is older than the base), KPHX is `ldeckflush/kphx_jetbeam` (Dec 18).

### KATL pits fixed (about 5.3 m low before)
Six of the seven sites end within about 0.05 m of the pack's floor;
33.643103,-84.442743 ends 0.3-0.4 m low.

| Site | Area | What it is | Nearest stand |
|---|---|---|---|
| 33.643103,-84.442743 and 33.643400,-84.442991 | 3,547 m2 | terminal T landside road, open; b630 apron 1.1 m away | 50 m |
| 33.641748,-84.448168 | 1,125 m2 | landside road, open | 500 m |
| 33.639856,-84.448037 | 1,051 m2 | landside road, open | 515 m |
| 33.639219,-84.442726 | 1,300 m2 | landside road, about 30 % covered | 48 m |
| 33.645139,-84.443863 | 476 m2 | landside road, open, 2 parts | 75 m |
| 33.639621,-84.446995 | 243 m2 | paved terminal surface, open | 448 m |

The pack's own ground contacts lie in every pit; no stand does. The block at
33.6408,-84.4183 (building130 in the capture, building137 in b630) also loses
an 8 m pit, and its 15 m pit becomes 4 m. Those 4 m were there before: the
slicer reads the root floor at y 4.0, the seat gives the pad y_k 0.0
(`constraints/group_pads`). Not traced further; recheck after the wall branch.

### KATL floors buried (parking-garage ramps, correct in b630)

| Site | Area | Service road (OSM) | Ground over the floor |
|---|---|---|---|
| 33.642114,-84.446565 | 205 m2 | about 40 m, 14 m on layer 1 | 4.8 m |
| 33.638361,-84.446281 | 74 m2 | about 10 m; b630 road 304.6, pad 309.0 | 4.7-4.8 m |
| 33.638685,-84.445845 | 85 m2 | about 15 m | 4.6 m |

### KSEA
The three apron pits are fixed (47.444399,-122.303555; 47.4453,-122.3042;
47.44598,-122.30444: 109.2-110.1 becomes 117.8-118.7 against a floor of
117.2-118.4). One landside sheet, 1,020 m2 at 47.446298,-122.297639, is buried
6-9 m. b630 has seven such sheets there; expected to go the same way, not
measured.

### KPHX
T4's +6.75 m level holds. The one change over 0.5 m is at building64, a landside
bridge at 33.436199,-111.979194: a 794 m2 slice 0.66 m down. The pack has two
floors there, about 0 and -0.7; the lower one's closed outline takes in the
larger upper one. Cells over 0.5 m off: 265 of 751 before, 474 after.

### Airside
The stage-1 airside census is the same before and after at KATL and KPHX. At
KSEA `transverse` goes from 43 to 45; not explained.

## edit3: the idea that was backed out
`anchor_grounds` listed the height of each anchor's own ground in the group's
frame. `under_sheets` then cut a graded sheet over any such ground a storey or
more under the pad, at its own height, as a lower level is cut. It was written
after the KSEA miss and never replayed or tested. It was backed out because it
is a new rule, and the brief allowed none and asked for a stop at a KSEA miss.
It would not address KPHX building64. Patch: `tools/edit3_not_used.patch` in the
frames below.

## Questions for the review
1. May a graded floor be cut below a pad, for which groups, and how far down?
   RULINGS 2026-12-09q limits sheets to groups with a walled pocket.
2. When a lower level's closed outline holds more cells of the upper floor than
   of its own, which floor does the piece take?
3. Which of the slicer's root level and the seat's `y_k` is right at the KATL
   block above?

## Not done
C1, C3 and C6; full replays; rebake plans; KLAX, CYYZ, HECA, OMDB and LGAV.
Frames: `tools/harness/frames.py list KATL` (also KSEA, KPHX), lane
`lsheetframe`, kind `graded`: before/after dumps, logs and the reader scripts.
