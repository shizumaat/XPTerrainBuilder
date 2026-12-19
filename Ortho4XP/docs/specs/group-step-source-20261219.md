# Where a group's step between two separately placed blocks comes from

**DRAFT FOR REVIEW, NOT RULED.** Lane ldeckflush, 2026-12-19. Nothing here is
coded. Decided for 1.0.630: no code, not even rule (a); the terminal over the
garages at KATL and `T3_middle_glass` at KPHX stay known faults.

**Result: the rule below is not ready.** It gets the five cases it was fitted
to right on paper, and both CYYZ cases of the blind test. At KLAX it tears one
walkway system apart by about 3.5 m.

## 1. The fault

A seat group is one rigid assembly. Where two of its blocks are separate
on-ground `OBJECT` rows, the pack's files give no step between them (0). We
replace that 0 by the difference of two single DEM readings:

- `airport/obj8.py:1532` `anchor_z = dem_z(anchor)`: one DEM point.
- `airport/group_frame.py` `_lands`: the block's ground is that `anchor_z`.
- `airport/group_blocks.py` `_bound` (THE STOREY BOUND, RULINGS 2026-12-07a (2),
  12-18b (6)) and the fallback `_authored`: a step more than a storey off the
  anchors' difference, with no second witness, takes that difference.

An anchor on a local high spot therefore moves a whole building.

The pack's own mesh is not available at that point. `terrain_mesh_witness`
gives cuts and one field level, and the build attaches it after the frames are
made. KATL's mesh pack names Ortho4XP as its creation agent, so `_own()` takes
it for our output, and it is disabled in `scenery_packs.ini`. KPHX, CYYZ and
KLAX had no pack mesh to read in this trace. KPHX's `msfs_terrain.geojson` is
switched off (owner 2026-12-17) and covers none of the pairs tested.

## 2. The cases the rule was fitted to (metres)

"Whole plan": median DEM under the block's outline. "Ground cells": median DEM
where the model reaches its ground. Each is the block less the group's root.

| Case | Now | Right | Pack mesh | Whole plan | Ground cells |
|---|---|---|---|---|---|
| KATL g117336, terminal over garage | +5.00 | 0 | 0.00 | +3.33 | +0.86 |
| KPHX g11850, T3 garage | -5.61 | about -5.5 | none | -5.55 | -4.05 |
| KPHX g11850, T3_middle_glass | -4.19 | 0 | none | -5.45 | none |
| KPHX g48170, T4 LandsideTermSouth | +3.94 | 0 | none | +2.70 | +3.62 |
| KPHX g48170, T4 MainGarage | +3.11 | 0 | none | +2.85 | none |

Evidence for "right": the KATL pack mesh (305.00 at all anchors); for the T3
garage, lidar 337.3 landside against 342.6-342.8 at the taxiway side (lane
lbuild630), and the author's sea-level cars on its decks (347.3, 351.1, 354.2),
which fit a zero near 337.5; for the glass, its levels match T3_middle's
floors; for LandsideTermSouth, its twin LandsideTermNorth stands at 0; for
MainGarage, the author's sea-level rows (lane lbuild630) and 14 corners shared
with HelixWest at step 0.

No single source gets all five right. Always 0 fails the T3 garage.

Steps over 0.5 m that come from anchor heights: KPHX 34 in 8 groups, KATL 6 in
4, KLAX 26 in 2, CYYZ 2 in 2. Captures: KPHX 279, KATL 373, KLAX 171, CYYZ 92
buildings. KPHX, KLAX and CYYZ equal lane lbuild630's build reports; for KATL
no build report was found to compare with.

## 3. The combined rule, as tested

- **(a)** Blocks whose plan corners coincide (8 cm) at the files' own zero
  (within 5 cm; at least 10 matches and half the shared points) are ONE piece.
  A piece holding a block the files already placed takes that block's step.
- **(b)** A block that does not reach the ground takes the file zero of the
  grounded neighbour under most of its plan, unless anchor AND whole plan both
  differ from that neighbour by more than a storey.
- **(c)** Otherwise the files' step of 0 stands, unless every available reading
  (anchor, whole plan, ground cells) differs from the root by more than a
  storey (3 m). Then the step is the whole-plan difference.

The ground-cells test was added after KATL's terminal failed without it (+3.33).
The first simulation left it out; the results below are of a second simulation
with it in. It changes three answers: KATL's terminal (+3.33 to 0), KPHX
g87073 BridgeEast12 (-3.17 to 0) and KLAX TBIT_Large_Building (-4.18 to 0).

## 4. Weak points known before the blind test

- LandsideTermSouth passes by 0.30 m (2.70 against 3.0).
- The rule was partly fitted to the cases it answers.
- **Gets worse:** the T3 garage files that sit in g91445 go from -5.43 to 0.
  It needs a clause that keeps one model's pieces together across groups.
- KATL g124446 `katl125_wall`: now -10.56, pack mesh -15.0. (b) gives -15 only
  if it compares FILE zeros; the simulation compared floor heights and gave 0.
- T3_middle's own height is open: the DEM where it reaches the ground is 338.3,
  near the garage's 338.9 and not the apron's 342.9. The glass may be right
  relative to it while both stand about 4.6 m too high.
- Not judged: KATL bridge g2 (now +3.38, mesh +7.07, rule +3.97), KPHX bridges
  g87073, g91444 and g89157, the absolute height of T4's corridors.
- On a DEM that is not credible lidar the two area readings are not made today.

Also supported: KPHX fire station g41069 (now +5.15; 72 author rows there read
337.56; rule 0) and the KATL tower g122638 (now -7.24, mesh -6.27, rule -6.82).
T4's corridor pieces share 24-40 corners at step 0, and we set neighbours up to
0.87 m apart; (a) closes that.

## 5. Blind test: CYYZ and KLAX

What counts as right was written down before the rule's output was read. The
present step and, in the log, a little of the DEM evidence had been seen.

| Group | Right, written first | Now | Rule | Result |
|---|---|---|---|---|
| CYYZ g14673, tanks and trucks over the Triturador base | 0 +-1, strong: six author rows within 90 m all read 156.148 | -8.0 | 0 | pass |
| CYYZ g12013, trailer over an underground bridge | 0 +-1, weak: the bridge's zero is the surface | -3.8 | 0 | pass |
| KLAX g6642, Terminal_2, Terminal_3, Terminal_15, Walkway_2, Middle_Buildings, TBIT_Large_Building on one zero | pairwise +-1, thought strong: author cars and bridge lights at 38.0/39.0 beside all six | spread -4.98 to +1.72 | all at 0 | pass, see below |
| KLAX g6642, Tracks with Walkway_3, Walkway_4, Station_West_CTA | pairwise +-1, weak: drawn to meet | -2.32, -3.16, -3.64, -3.16 | 0, -3.34, -3.57, 0 | **fail** |

The other 17 KLAX steps have no evidence independent of the DEM and are not
judged.

- **The walkway failure is the rule's own.** Walkway_3 and Walkway_4 touch the
  Tracks (326 and 213 m2 of shared plan). Their readings lie between 2.3 and
  3.6 m, so the 3 m limit puts neighbours on opposite sides. Today they stand
  within 1.3 m of each other: the rule makes this group WORSE.
- **The one-zero pass is weak, and was nearly a fail.** The ground-cells test
  alone decides TBIT_Large_Building: anchor -4.98, whole plan -4.18, ground
  cells -0.18. That test was in the rule before the blind test, but the first
  blind simulation lacked it, gave -4.18, and its output was read before the
  correction. The criterion is weaker than first thought too: the cars and
  lights stand on the raised roadway, and equal roadway heights do not prove
  equal zeros.
- **Ground cells depend on the root.** The root, Terminal_8, reads 35.39 under
  its whole plan and 33.67 at its ground cells, so every ground-cells reading
  in the group moves by 1.7 m with that choice.
- **(c) also hides real ground.** The DEM under KLAX's airside terminals runs
  from 35.4 to 37.7. The rule puts them all on one zero, up to 2.3 m off it.

## 6. What the review has to decide

1. A single limit in metres cannot separate "invented" from "real": the true
   T3 garage step is 5.5 m, the false KATL one 3.3-5.0 m, and KLAX's readings
   straddle 3 m. Should touching blocks be decided together, as one component?
2. Whether (a) and (b) stand alone. They fix the glass, MainGarage and the
   corridor tears without a DEM limit for (a); they do not fix KATL's terminal.
3. Whether a pack mesh made with Ortho4XP may be a witness, and whether a
   disabled one may.

Likely place of a change: `_bound` and `_authored` in `group_blocks.py`, and
two new `Node` fields filled in `nodes_of`.

## 7. Separate open case: 6.75 m between T4's piers and its landside (KPHX)

Not the fault above: these steps come from the files (`contact/far`,
`apron/far`), and LandsideTermNorth's own step is 0. The files put the piers
6.75 m above the landside. The DEM shows about 341.5 under LandsideTermNorth
and 343.5 to 346.2 under the piers, so 2 to 5 m. With T4's zero at 336.41 the
landside stands about 5 m under its DEM. Whether this also pulls down the low
airside east of T4 is untested.

## 8. Open work: what a capture lacks against a build

The field-by-field comparison of a build's airport with a capture's was NOT
run (dropped for now). Read from the code, `tools/v2_solve_replay.py --capture`
has no step for `authored_ground`, `terrain_decks` and helipads on structures
(`helipad_structure.split`). The lasting cure is for the capture to call
`pipeline/build.pack_stage`.
