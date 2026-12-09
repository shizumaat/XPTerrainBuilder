# KATL cut portals: the wall foot at the back face (one-miss review of lportalroad)

Scout lportalrev, 2026-12-09. TWO-ROUND-CAP-REVIEW of lportalroad (`7c7c8aad5`, merged `079779828`,
reverted `b165b20c4`). Objective: RULINGS 2026-12-09g (2), drawn road gate at KATL `objpav15`.
Base for every number here: `b165b20c4` (beta12-int), capture
`/Users/noah/XPTerrainBuilderData/.harness/frames/l2415fix/KATL.pkl`, replay `--from classify --emit`.
Read-only review; the prototype lived only in the session scratchpad (diff against `b165b20c4`
beside this file: `prototype.diff`, 145 lines, state B of §3; a sketch for the lane to read, not code
to land: it has no tests, no registry rows and R3 is emulated in the predictor only). Nothing here is a drawn result: a tile build at integration is still owed.

## 1. Why the round missed

1. What lportalroad did: the four portals' plans became `classification.keepouts`
   (`planar/build.py`), so `zone_regions` stops `groundside_cutback_m + snap` = 0.954 m short of each plan.
2. What the zone strip had been doing, unnoticed: in the control the runway 10/28 zone-2 strip
   (`adjacent_ground:runway:4:zone2#112` / `#105`) and taxiway E's strips lay under the portals and put a
   patch vertex 1-2 m from the deck's edge. At road -10688 the control patch reads deck 301.17 at
   33.620712,-84.430548, a 2 m stand-off gap, then strip 289.58: that gap IS the wall the gate
   exempts (drawn control mouth faces 6.70 + 4.72 m, `lbuild12b/b12b_KATL.sites.json`).
3. With the strip gone the plan is a hole with no vertex of ours in it. The core mesh's first floor
   vertex on -10688 is about 9 m east of the deck's edge: drawn 301.18 at the edge, 284.73 at
   +9 m, 2.17 m per 1 m sample over six samples (profile of
   `lkatlbis/tiles/tile_bis079_KATL` `+33-085.dsf`). The gate exempts only 2.5 m either side of
   the claimed mouth (`tools/harness/drawn_roads.py` `MOUTH_FACE_M`).
4. The replay could not see it: `roadstep.site_row` read NaN in the hole (harness defect, another
   lane's). Read with the inset in the holes the same patch predicts 16.79 m at that mouth.
5. The strip was also wrong where it stood: 3-8 m over the cut's floor under the roof
   (288.08..293.17 against the DEM's 284.40..285.55 on -10688), and welded to the airside junctions
   it ramped 301.9 -> 287.5 in 46 m on -2192 (the control's own 0.91 m FAIL). 12-09g (2) is right
   to remove it; what was missing is the foot.

## 2. The rule

**R1. UNDER A PORTAL IN A CUT THE ZONES KEEP OFF (lportalroad's change, re-landed unchanged).**
`cut_portal.plan_rings` and the `planar/build.py` keep-out, with its test
`test_the_zones_keep_off_the_portals_plan` (cherry-pick `7c7c8aad5`).

**R2. THE DECK'S EDGE ON A PORTAL'S PLAN HAS A FOOT.** Where a deck cell ends on the plan of a
portal in a cut, the band of the plan beyond the stand-off from that cell is graded ground of its
own, on the DEM: the wall between the deck and the cut's floor is the stand-off gap, stated by the
patch on both sides, and the core mesh inside the plan starts from the floor.

* Deck cell: every standing cell (any pavement page or pad of the classification, whatever its
  role) within the stand-off of the plan, except a mapped road's ribbon (`is_osm_ribbon_ref`, the
  late ribbon cells) and the runway family (never under a portal, `cut_portal` test 5). Not only
  `deck_pages`: see §3, `dsf:objpav159`.
* Piece: `plan ∩ (deck.buffer(cut + w) − deck.buffer(cut))`, less every other region, ribbon and
  keep-out grown by `cut`; `cut = [zones] groundside_cutback_m + snap_margin_m` (0.954 m, the
  zones' own stand-off), `w = [emit.design] edge_grid_m` (5 m), a vertex every `edge_grid_m`,
  parts under 4 m2 or hairline dropped. No new law key.
* Form: a `graded_strip` region with no zone class under a new ref prefix
  `PORTAL_FOOT_PREFIX = "portal_foot:"` (`model/planar.py`, with `is_portal_foot_ref`), minted in
  `planar/overlay.build_arrangement` beside `stack_ground` / `pit_bank` by a NEW file
  `planar/portal_foot.py` (`portal_foot_pieces`). Ref `portal_foot:<portal object id>#k`.
* Height: every vertex pinned at its `dem_z` by the existing loop
  `constraints/fill_bank.fill_toe_pins` (one more row in its family table,
  `(is_portal_foot_ref, PORTAL_RULING, None)`): every foot vertex stands on an open edge and
  belongs to foot faces alone, so every one is pinned. The piece stands 0.954 m off the deck, outside
  `covered_ground`'s 0.5 m pavement tolerance, so its `dem_z` is the real floor, never the lift.
* The runway-edge tie (`constraints/zones.strip_transverse`, 2026-09-06p/q, two-way, every role)
  mints no row on a vertex carried by foot faces alone, as it mints none under a road ribbon
  (`road_cap`). Without it a pin 17 m under a runway edge 30 m away contradicts the tie's fall
  side. Consumer census of this exemption: §4.

**R3. THE MOUTH IS CLAIMED ON THE WALL LINE.** For every bore of the portal, the point where its
axis crosses the middle of the stand-off between the deck's edge and the foot is a claimed mouth of
that portal (`CoveredGround.portal_mouths` -> `publication.cut_portal_mouths` -> the gate's
`claimed_mouths`), replacing the claim `_claimed_mouth` takes from the covered footprint's edge
where the two differ by more than the identity spacing. Needed because (a) at `stripedge` the
standing claim for -10693 at `obj36540` is 33.621649,-84.427079 while the deck page
`dsf:objpav159` ends 24 m on at 33.621524,-84.427296, so the deck's real edge is judged as a road
step in the control too (predicted 4.20 m control, drawn 2.41 m in the arm); (b) a road crossing the
edge at a shallow angle spends 3-4 samples in the 0.954 m gap, which fits the gate's window only
when the claim is centred on the gap.

Against scout lkatlvis's drawn read of the reverted arm (earth ramp starting 5.8 m in front of
`obj36539`'s back wall, toes 8-15 m out, mesh through the roof 2.7-4.0 m along the wall): with R2
the floor stands at the lidar from 0.954 m in front of the plan's edge, the whole drop is inside
that 0.954 m, and nothing of ours inside the bay is over the floor (prototype foot 282.3..293.5 on
the eight bores, roofs written at 298.2).

Nothing names a pack, a resource or an airport; every number is an existing law key.

Rejected alternatives (measured or read):
* Zone strip kept under the portal: against 12-09g (2); 0.91 m at -2192 and the floor 3-8 m high.
* A floor face over the whole plan: a face carries ring vertices only, so a 170 m x 40 m piece
  would be interpolated bank to bank; the lidar is better drawn by the core mesh.
* Minting the bores' ribbons under the roof: the ways are `tunnel=yes` to their ends; opening them
  changes `covered_cuts`, the mouths and every bore reader. Too wide for this objective.
* Foot beside EVERY cell, ribbons included (prototype A): pieces at the plan's far side beside
  road ribbons, 4,568 m2 against 3,983, no use. Foot beside deck pages + airside only
  (prototype B): misses `dsf:objpav159`. Hence every standing cell but the ribbons.

## 3. Evidence (replays; predictor reads the inset in patch holes)

Predictor: `tools/harness/roadstep.site_row` with `patch_faces.inset_path` overridden to
`Elevation_data/+30-090/N33W085_airport_insets/KATL_usgs3dep.tif` (`pred4.py` beside this file;
its `claim` argument emulates R3 by adding a mouth at each bore's deck-to-foot crossing).

Max road step per site, metres (bar 0.5; FAIL rows name the way and the two samples):

| site | control replay (`b165b20c4`) | lportalroad patch | drawn, lportalroad (`bis079`) | drawn control (`b12b`) | prototype B, stock claims | prototype A + R3 claims |
|---|---|---|---|---|---|---|
| objpav12 | 0.37 | 16.79 | 2.17 | 0.22 | **0.22** | **0.22** |
| mouth | 0.36 | 16.79 | 2.17 | 0.22 | **0.22** | **0.22** |
| newmouth | 2.34 (strip end 288.08 / lidar 285.74) | 16.79 | 2.17 | 0.36 | **0.22** | **0.22** |
| objpav15 | 4.30 (-10690, strip end); also -10688 2.34, -2192 0.91 | 18.72 | 2.17; also -10690 1.48, -2192 1.11, -2189 0.71 | 0.91 (-2192) | 1.17 (-10690 at 33.619500,-84.430782, lidar 282.62 / ribbon 283.79); no other run over the bar | 1.08 (same place) |
| mover | 2.40 (-10690, strip end); -2192 0.53 | 14.90 | 0.92 (-10690) | 0.29 (`gmover`) | 0.53 (-2192 at 33.621114,-84.428555, lidar 289.13 / ribbon 289.66) | 0.53 (same) |
| stripedge | 4.20 (-10693 at 33.621529,-84.427287) | 4.42 | 2.41 | not a b12b site | 4.42 (no foot at `objpav159`, see below) | **0.14** |

Prototype A = foot beside every cell near the plan (first replay). Prototype B = foot beside
`deck_pages` + airside cells only (second replay). The rule in §2 is A less the mapped-road
ribbons; that exact set was NOT replayed (two prototype replays used; the lane's first replay is
it). Why A-less-ribbons: B loses `stripedge` because `dsf:objpav159` (a `service_road` page
standing at 300.24 on the plan's edge) is neither a deck page nor airside, yet it is the cell whose
edge is the cliff; A's only defect was its pieces beside ribbons at the plan's far side.

The mouths, all eight bores, both prototypes: the drop from the deck to the foot is inside the
gate's window (mouth faces -10688 9.24 + 7.30; -10690 4.43 / 4.97 / 5.01 / 2.94 south and
5.45 / 8.51 north; -2192 and -2189 3.48..8.46), and the foot reads the lidar: -10688 foot
284.73..284.43 against inset 284.62..284.40; -2189 286.54..286.38 against 286.56..286.38; -2192
north 287.08..287.26 against 287.08..287.26; worst -10690 south 284.10..284.34 against
283.61..283.50 (a 5 m quad on a cross slope).

The two remaining predicted FAILs are the predictor's patch-edge pessimism, each measured on the
arm's DRAWN mesh, which has the same hole and the same ribbon at both places:
objpav15 -10690 at 33.619500,-84.430782: predicted 1.17, drawn worst 0.27 per sample (profile
±9 m); mover -2192 at 33.621114,-84.428555: predicted 0.53, drawn 0.07 per sample. Both stand in
the control's prediction as well (0.53 identical; the 1.17 is under the control's 4.30). So the
expected drawn result is PASS at all six sites, with these two named as the places to read first
if it is not. That expectation rests on one drawn tile, not on a build of this rule.


How to read the predictor: it is exact where the patch has faces and pessimistic at a patch edge
whose level differs from the lidar (it switches to the raw inset 3 m out; the mesh spreads the
difference over a triangle). Calibration on the one patch with a drawn tile (`bis079`): predicted
16.79 / drawn 2.17 at the missing wall; predicted 0.53 on -2192 at 33.621114,-84.428555 (lidar
289.13 meeting ribbon `big_roads` at 289.66) / drawn 0.07 per sample there. The foot removes the
first class at the mouths by construction (the foot IS the lidar, measured 0.0-0.2 m off the inset
along the eight bores); the second class is unchanged from the control.

Prototype B solve: `hard_settled True`, `relaxed 0`, hard max violation 0.000989 m; `--verify`
defect families (runway_transverse, runway_vertical_curve, runway_step, sentinel_elevation) ALL
ZERO (prototype A the same). The tie exemption was in both prototypes; the un-exempted arm was not
run, so "needed" is by reading `strip_transverse`, not by measurement. The lane measures it once
(`--why-hard` with the exemption off) or keeps it on the reading and says which.


## 4. Consumer census

Portal plans (`Airport.cut_portals`, derived once in `airport/cut_portal.attach_cut_portals`,
`pipeline/build.py:467`, `tools/v2_solve_replay.py:718, 2516`):

| reader | file:line | reads | changed by this spec |
|---|---|---|---|
| entrance shade | `airport/entrance_shade.py:110` | `plan_union` | no |
| deck cut-back | `classify/portal_deck.py:95` (`roles.py:1072`) | plans, cuts deck + airside cells | no |
| covered ground deck | `planar/covered_ground.py:406` | plans, `deck_pages` | no |
| walled mouths / claims | `planar/covered_ground.py:324, 384` | `plan.intersects(seg / cut)` | R3 moves the claim point |
| zone keep-out | `planar/build.py` (R1) -> `planar/zones.py:394` | plan rings, grown by `cut` | R1 |
| graded-ground families | `planar/overlay.py:404-505` (`wall_slope`, `fill_bank`, `mouth_strip`, `stack_ground`, `agp_ground`, `pit_bank`, `deck_skirt`) | keep-outs as `apart` | stand off the plan after R1 (none stands there at KATL) |
| ridge cut | `planar/overlay.py:270` | keep-outs, only for a runway cell with `structure_cut` | no (a portal is never over a runway, test 5) |
| foot (new) | `planar/portal_foot.py` | plans + standing cells | new |
| mouth wall pieces | `airport/road_ramp.py:1991` | `PlanarMap.mouth_walls` | no |
| rebake below-grade regions | `pipeline/rebake_inputs.py:553, 596` | plans, `mouth_walls` | no; rebake plan diff required (§6) |
| published mouths | `pipeline/publication.py:864, 1390`; `emit/osm_adapter.py:182`; `tools/check_grade_lib/context.py:379`; `tools/harness/drawn_roads.py:77` | `portal_mouths` | R3 values |
| bridges in the cut | `airport/cut_bridge.py:206` | portals | no |
| group records (pit) | `airport/group_record.py:254` | ids | no |
| seat | `airport/cut_portal_seat.py:103` | portals, `airport.dem` | no |

Foot faces (`graded_strip`, no class, ref `portal_foot:`): every pass that reads a classless
graded strip reads them.

| pass | what it does with a foot vertex | action |
|---|---|---|
| `constraints/fill_bank.fill_toe_pins` | hard pin at `dem_z` | one table row (R2) |
| `constraints/zones.strip_transverse` | two-way tie to a runway edge within zone-2 half width | exempt (R2) |
| `constraints/zones.zone_bands` | class members only | none (no class) |
| `constraints/geometry.py:720` | slope caps skip `graded_strip` | none |
| `solve/design_ground` | weak ground datum | none (pinned) |
| `planar/covered_ground` lift | vertices inside the covered footprint | none: foot is 0.954 m off it; assert in the test |
| `constraints/agp_plate`, `deck_stack`, `mouth_back`, `edge_deck`, `end_lip`, `runway_chord`, `water`, `road_ramp`, `strips` | named `graded_strip` readers | lane reads each once and lists the verdict in its report; the prototype solved with 0 relaxed rows and all four verify defect families zero, so none bound a foot vertex infeasibly |
| emit (`emit/osm_adapter`, `wall_weld`) | emitted as any strip | none; heightfield emittable (a strip of quads, one z per vertex) |
| `pipeline/stage_code.py`, `auto_patch/provenance_code.py`, `O4_Step_Code.py` | module registries | add `auto_patch_v2.planar.portal_foot`; twins `test_stage_code_closure`, `test_patch_code_closure`, `test_step_code_closure` |

## 5. Tests (synthetic, in `tests/auto_patch_v2/test_portal_deck.py`, its `_runway` / `_portal` fixtures)

1. `test_the_zones_keep_off_the_portals_plan` (re-landed).
2. Foot geometry: a deck page ending on the plan gives one piece inside the plan, `cut` off the
   page (distance = 0.954 ± 0.01), `edge_grid_m` wide, no vertex spacing over `edge_grid_m`; a road
   ribbon or a zone beside the plan's other sides gives none; no portal, no piece; a two-part plan
   gives a piece per part that a deck cell meets.
3. Airside junction ending on the plan (the -2189 / -2192 case) gets the same foot; the runway
   family never does.
4. Height: on a small planar map with a 16 m cut, every foot vertex carries a `Pin` at its
   `dem_z`, `covered_ground` lifts none of them, and `strip_transverse` returns no row for them
   while it still returns rows for a classless strip that is not a foot.
5. Claim: the published mouth of a bore crossing the edge at 15° and at 90° lies in the stand-off
   gap, within 0.5 m of its middle, and `drawn_roads._straddles` exempts every sample pair of a
   synthetic 16 m cliff across that gap at both angles.
6. Predictor twin: `roadstep.site_row` on the synthetic patch passes with the foot and fails
   (step over 0.5 m outside the window) without it. This is the test the first round lacked.

## 6. Gate at integration and lane evidence

`drawn_gate.py KATL --tag T --against lbuild12b/b12b_KATL.sites.json` with
`--site objpav15=33.61992,-84.43004,150 --site objpav12=33.62072,-84.43077,60
--site mouth=33.62053,-84.43089,60 --site newmouth=33.62072,-84.43054,60
--site mover=33.620636,-84.428428,60 --site stripedge=33.621484,-84.427043,30`.
`mover` and `stripedge` are not in the b12b control: judge them against the bar, not `--against`.

Lane stops at: the six predicted rows with the hole-reading predictor (after the other lane's
`roadstep` fix lands, the stock `drawn_gate.py --predict`); `--verify` defect families zero;
`rebake_plan_diff` against the control plan (lportalroad measured 0 z0 changes with R1 alone; the
foot adds no object reader, but it is ground under four `pit` groups, so the diff is owed);
`airside_value_delta.py` at 0.05 m.

## 7. Movers and risk

Control replay vs prototype B (`airside_value_delta.py --tol 0.05`, and a node diff):

* Solve-owned airside pavement: 18,596 nodes, 0 moved, worst 0.0000 m. Structures: 452 nodes, 0 moved.
* Ground / road frame: 14 nodes over 0.05 m, all within 150 m of the four portals. The two
  largest (2.08 m, 1.95 m) are not movers: a foot vertex now stands on the lattice point a zone
  strip's vertex stood on (286.96 strip -> 284.88 foot, lidar floor). Standing surfaces that moved:
  taxiway E zone-2 ring at 33.621484,-84.427043 -0.74 m (the `stripedge` site: the band's new edge
  at the keep-out, R1's doing, over the 0.5 m ground bar: named for the integration read), its
  neighbour +0.26, zone-1/2 at 33.622286,-84.428212 -0.19, ribbons `small_roads:-10694` -0.21 and
  `-10691` -0.17.
* One node off the site: ribbon `small_roads:-1436` at 33.652727,-84.409669 +0.16 m (3.5 km
  north, groundside road, under the 0.5 m bar). Present in both prototypes; cause not traced.
* Objects: `rebake_plan_diff.py samples` against lportalroad's control plan
  (`lportalroad/o4_v2_rebake_KATL.ctl_c86ce2e9d.json`, an older base) printed "0 bodies moved
  (0 samples)", which may be vacuous; `zeros` raised `KeyError: 'splits'` on these dumps. Treat
  object seating as NOT measured here; the lane runs the diff against a same-base control plan.


* Other airports: cut portals are admitted only at KATL among the registered captures
  (`airport/cut_portal` docstring census, lane lkatlP; frame logs under
  `/Users/noah/XPTerrainBuilderData/.harness/frames` carry the "portal in a cut" line for KATL
  only, 140 lines, no other ICAO). With no portal, R1-R3 mint nothing and the tie exemption's set
  is empty: the patch of every other airport, the protected and read ones included, is
  byte-identical by construction. The lane confirms with one replay body hash at one other
  airport that has a capture (KPHX `l2415fix/KPHX.pkl`), not a sweep.
* KATL is not on the certified list I could read (memory index: KEGE, BIKF, OMDB, LGAV).

## 8. Not fixed here (report to the master)

1. Base mesh inside the plan beyond the foot is the core's reading of the lidar. The arm's drawn
   -10688 has a 0.78 m sample step 16 m past the mouth (284.87 -> 285.65 at about
   33.620806,-84.430378) that no patch face states and no replay can predict. It may or may not
   survive the foot; if it does it is a core-mesh question, not this rule's.
2. From scout lkatlvis (not verified by me): portal `obj36539` is written with its roof at
   298.22 MSL while the deck at its back wall is 301.2 (south portal 298.28): the frame sits about
   3 m low, the scorecard's `O5_post_bottoms` pit rows (+10.89 / +18.27). The foot keeps terrain
   under the roof inside the bay (floor 282-293) but the deck stands 3 m over the roof at the wall
   line. That is `airport/cut_portal_seat`'s, a separate objective.
3. From the same scout (not verified): a ~2 m dip strip behind the south wall's top. In the
   patch the deck pages droop toward their free end before the mouth (`dsf:objpav159`
   302.33 -> 300.24, `dsf:objpav162` 301.94 -> 299.81); same in control and prototype.
4. The wall face is the 0.954 m stand-off in front of the plan's edge. If the owner wants it on
   the back wall's own line the emitter's wall weld would have to carry it; not specced.

## 9. Build-time impact

Four portals, 4 foot pieces, 3,983 m2 (prototype B; A 4,568 m2): one `deck_pages` call and one buffer per portal in the
arrangement, under 0.1 s at KATL; zero at an airport with no portal.
