# Groundside one road solve, closing spec: the ramp's seeds and caps must match what the solve holds

Review after lgfr8 (Fable scout; TWO-ROUND-CAP-REVIEW; RULINGS 2026-12-07a (8)), 2026-12-12. Nothing built or replayed; all numbers are offline reads of existing frames. Law: RULINGS 12-11a, 12-11c, 12-12a, 12-12b, 12-10h, 12-07a (2), 12-07d, 10-13a/d/e, 10-04u, 10-06d, 11-17 steep ground. `S/` = `Ortho4XP/src/auto_patch_v2/` at a576a72b1; `F/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/`; ctl = `F/lgfr7/ctl` + `F/lgfr7/ctl.base.log`; arm1/arm2 = `F/lgfr8/arm1|arm2`. Continues `groundside-one-solve-architecture-20261212.md` ("the first spec").

## 0. Finding

lgfr8's map change is right (99 % of non-pad, non-lot mapped-road metres are now ribbon, `arm2/rs.txt:2`). What failed is the ramp around it, in three ways:
1. The 20 % steep-ground cap and the public-road release are granted from the ramp's own TARGET, not the ground. A ramp too short for 10 % is legalised at 20 % instead of spreading.
2. The seed set is incomplete: bank rims, airside across a stand-off and free pads are levels the solve holds but the ramp does not seed.
3. A free (stage-2) pad and the base ribbon serving it have no relation in stage 2, and M4 removed the follower run that used to hide this.

## 1. Mechanisms (failures numbered as in the review brief)

| # | lgfr8 said | Measured | Evidence |
|---|---|---|---|
| 2, 7 | -1220/-1221 fall 18 % after an off-spec bank change | The falls are the 20 % cap: `-1220#9` 20.0 % over 45 m, `-1221#1` 20.1 % over 31 m, `-1221#4` 20.1 % over 60 m. `steep_road_lifts` and `public_road_lifts` grant it to any face whose ramp target runs over 10 %. Faces granted: ctl 143, arm1 367, arm2 471. Unresolved runs: 4 of 16, 28 of 119, 82 of 218. | `S/airport/public_road.py:92-143`; `S/airport/road_ramp.py:2692-2703`; `base.log:69-70` in each frame; arm2 `HECA.graded.json` |
| 2 | bank change is the cause | It is a contributing cause and stays: it removed 8 collar steps of arm1 (-1224 4.57, -4023 3.80, -19779 2.58 ...). What is missing is a seed. A ribbon vertex on a `#collar` rim is made "no contact" (`_only_bank`), while the bank's 1:3 rows hold it near the pad. 11 of 78 measurable pad-exit seed vertices stand more than 0.5 m under their pad (worst 2.29 m, v42924); all 11 are on a bank rim. | `road_ramp.py:425-429, 1000-1045`; `S/constraints/pavement_cap.py:24`; `arm2/base.log:71-188` against arm2 graded |
| 1 | PHground: gap knives and building144 | No pad is involved. Ribbon `-3932#2` ends at 64.05 m, 4-6 m short of apron `route10#apron2` at 67.05 m; `-18850#3` at 61.8 against 65.89. The piece part between them holds the apron's level, the lot part the road's: a knife across the way. The airside reach contact is a one-way ceiling, so nothing lifts a road standing under the airside. | arm2 graded at 30.129188,31.400835 and 30.129059,31.399967; `road_ramp.py:239-267` |
| 1 | PHfore, OBasph3N, PrivHallSW: building144 | Correct pad, wrong reason. building144 is a free group pad at its own ground (seat 73.488, estimate 73.472). The base ribbons beside it solve at 75.3-75.9 with no row to the pad; the late pad road or gap piece must join 1.9-2.3 m in a few metres. In ctl those ribbons were followers and ramped (73.42-75.12). | arm2 and ctl graded at 30.125837,31.404247 and 30.125181,31.40321; `arm2/late.log:31` (78 exits, 62.5 m of run in all) |
| 3 | building68 unchanged from control | Wrong on -1171: 5.82 m in ctl, 13.98 m in arm2; -5397 is 16.66 against 15.77. The cause is seating. Group 63300 (865 parts, about 700 m, the people-mover line) is one rigid free group owning building25 (beside T3's landing5, about 101 m) and building68 (ground about 84 m). Seat 101.607 against estimate 83.926: +17.68 m. Its roads are released to 94 % over 20.9 m and 187 % over 9.0 m. | `arm2/o4_v2_rebake_HECA.json` group_seats/677, groups/982; `arm2/late.log:208-209`; `F/lgfr8/ctl/rs.txt` RAIL |
| 4 | cause not established | -20888 3.79: the way crosses `building5/p1#strip` and `landing6#collar`, inside a pad of record (12-12a (c)). -3972 1.31 and -1530 1.10: bank-rim seeds 1.3-1.6 m under landing14 and landing11 (-1530 is also between landing10 and landing11). -923 1.66: the junction where `-1221#1/#4` arrive at 20 %. -19779 1.02: late road `-19779#1` joins two base ribbons 1.7 m apart. | `arm2/rs.json` faces; arm2 graded |
| 5 | not investigated | Stage 1 is identical (15,729 columns, 342,663 hard rows, `arm2/s1.log`). The +35 is airside +23 (cross_shape +9, plane_gradient +14, terrace_actual_step +5, hard_conflict -3, within_shape -2) and mixed +12. Pad faces carry side "airside" in the census (building68 does), so the likely source is banks and pads re-cut by roads. Probable, not proven. | `arm2/census.txt:51`, `ctl/census_ctl.txt:51`, family tables |
| 6 | gap/ribbon pairs 1 to 24, RAIL 20.16 | The RAIL pair is row 3 again (gap:227 at 77.6-81.1 follows the road beside a pad at 100.87). The rest are 06d terraces at a road's edge, lawful only where 12-12b (3) holds. Counts not re-derived. | arm2 graded around building68 |

Relaxed rows (hard rows / relaxed; stage 2, follow, gap stage, pad roads):
- ctl: 428,907/446; 652,195/38; 186,907/752; 33,840/743. Total 1,979.
- arm1: 636,207/568; 653,759/40; 86,724/832; 34,230/762. Total 2,202.
- arm2: 714,194/1,280; 653,947/54; 81,064/965; 18,278/338. Total 2,637.
- Stage-2 rate per 1,000 hard rows: 1.04, 0.89, 1.79.
- Census `hard_conflict` worst 23.107 m at 30.11736,31.39936, beside landing6/p1, agrees with lgfr8's "ceiling worst 23.1 m".

## 2. Change set, in order

Stays from lgfr8, no edit: M1 carve (`classify/gap_carve.py`, `ribbon_mint.mint_through_ribbons`, the loop interval fix); M3 seeds; M4 (no follower ribbon in the gap stage); M2 for stage-1 pads (`classify/base_pad_road.py`); roads through `#collar` banks (`planar/ribbons.py`, `planar/overlay.py`, `constraints/pads.py:467-482`); `_welded_pad_levels`; `roadstep.py --graded`. Removed: nothing.

Iteration A (the ramp is true to the solve):
- K1. `public_road._steepest` is fed the road's FLOOR (`floor_of`, the route clamp), not the ramp target, for both `steep_road_lifts` and `public_road_lifts` (call sites `road_ramp.py:2692-2699`). 11-17 says "when terrain demands it". A ramp never earns 20 %.
- K2a. Replaces `_only_bank`'s "no contact". A ribbon vertex inside a bank is a seed at the least level the bank's own rows allow: pad level minus the law-table bank slope times its distance to the pad's flat face, where that is over the floor by `STAND_M`. Read through `model.platform.held_levels`; no new record. `_owned` keeps the vertex.
- K2b. Airside across a stand-off: in the between-stage rewrite (`pipeline/build.py:835`) a route end's reach contact is two-sided against stage 1's constants and seeds the ramp at that level. No airside row is added or moved. First read why `reach_contacts` did not name the two PHground ends.
- K3. A late pad-road cell that serves no free pad (its pad is of record, or it only joins two ribbons, as `-19779#1`) is base: widen `keep_base_pad_roads` (`base_pad_road.py:56`). 461 m of late road are left in arm2.
- M8a. `step_lines` and `_say_step_lines` from `F/lgfr8/m8_not_replayed.patch` as a report only, at today's cap (12-12b (3) needs the list).

Spread the lift for #2: yes. Through the ribbon's own stations, junction vertices (`road_descent.descend`, higher envelope), carved gap stretches (M1), bank stretches (K2a), base pad roads (M2, K3), and across a pad of record a road crosses (both rims are exits). Not through airside, lots, or free pads. With K1 a run 10 % cannot close is no longer hidden; it ends one of three ways: the junction carries it on, a fixed level stops it (M6), or the network ends (listed; M7).

Iteration B (free pads, then what is listed):
- K4. The #609 pad-road stage takes the run it needs. Its follower ribbons are the mapped road from each free pad's exit for |pad - road at the weld| / design grade, stopped at a fixed level, walked by `pad_exits._walk` (its `need` argument). The pad-road stage runs BEFORE the gap stage (`late_stage.py:647-666`), so pieces follow the final roads (12-12a (a)). This is 13a/13d/13e with enough run, and 12-11c (1) keeps this path for groundside pads. A pad more than one storey from its own estimate is not chased and is listed (12-07a (2); see §6).
- K4 as built (lane lgfr9, `pipeline/free_pad_run.py`): the run is solved on the BASE map before the three last-stage cuts, since all of them read the base (#2206): after the pad-road stage the gap cut's stations would still have read the old road. The stage order gap -> pad_roads -> car_lots stands, so no reader of it changed. A road join on the run yields, as a pad road's does.
- Rejected for K4: seeding free pads from `z0_est`. 47 of 179 free groups with pads solve more than 0.5 m from it, 27 more than 1 m, 6 more than 3 m (arm2 rebake).
- M6 as the first spec wrote it, for runs between two fixed levels. M7 only for ends listed at a patch edge.
- Before K4: re-read rows 7 and 9 of the first spec's §4 census, and every reader of the stage order (#2206 "gap -> pad_roads -> car_lots").

## 3. M8

Split. M8a (listing) goes in iteration A. M8b (class per piece, per-piece caps, `slab_role` deleted) goes later as its own arm after B: it changes every piece's cap, and no failing site is caused by class. The first-piece-cap defect (census row 17b) is real and stays in M8b.

## 4. Falsification before any HECA solve

- F1 (run by the review). Seed vertices more than 0.5 m under their pad: arm1 13 of 46, arm2 11 of 78. After K2a, twin: 0.
- F2 (lane, constraints-only replay, as `s1.log`'s "replay HECA@constraints", 4 GB, no solve). With K1, faces at the 20 % cap or public release: STOP over 143. List the faces that lose it with their target grade.
- F3 (same state, K1-K3 in). Unresolved runs classed by end: fixed level, junction carried, true dead end, patch edge, graph break at a late cell. STOP if more than 20 stay unresolved after junction carry, more than 5 end at a patch edge, or any ends at a graph break.
- F4 (twins, `tests/auto_patch_v2/`): (i) road through a landing's bank on 8 m of fill, 200 m of road: one ramp at most 10 %, no 20 % face, no relaxed ceiling; (ii) real 15 % ground still takes 20 %; (iii) a road ending a stand-off short of an apron 3 m higher meets it inside the cap, airside unmoved; (iv) a free pad on a slope with two exits 2 m apart: both inside the cap, pad within 0.05 m of its level without the roads (B).
- F5 (classify output). Late-road metres by the pad they serve (record, free, none). STOP if more than 50 m fit no class.
- F6 (first replay, before the last stages). Stage-2 relaxed per 1,000 hard rows over 1.30, or ramp-ceiling relaxed rows over the control's, is a STOP.

## 5. Bars (12-07d template, evidence is replay)

1. `roadstep.py` at the 14 sites: no site worse than the control by more than 0.5 m in worst step (arm2 fails four: PHfore +1.31, PHground +1.80, OBasph3N +1.55, PrivHallSW +1.31). No unlisted step over 1 m. Listed causes: 12-12a (c)'s three, 13e release (grade, run), patch edge, and §6 if the owner says yes.
2. New: mapped-road faces over 10 % at most the control's 143, each with its floor grade; none made by a ramp. Without this a step count can fall by turning steps into 20 % ramps.
3. Airside: stage-1 dump identical; movers at most 0.5 m; `airside_for_acceptance` reported split by role. Rows on runway, taxi and apron faces must equal the control's; pad and bank rows are reported.
4. Seat agreement per group 0.05 m / 0.5 m; free pads moved more than 0.5 m against the control are listed.
5. Relaxed-row tripwire: the total is no longer meaningful (stage-2 hard rows are 1.67x the control's). Use F6's two numbers; report the total and the last stages by head.
6. F-D: the control's "166" is terrace-cut PARTS ("62 pieces -> 167 parts", `ctl/late.log:29`). Compare parts with parts: arm1 486 (2.9x), arm2 514 (3.1x), under 4x, no STOP. Pieces (62, 408, 441) count the carve's blocks and are not gated. Knives fell 108, 75, 69.
7. Time: stage clocks are the instrument, normalised by the stage-1 clock, which is identical work in both runs. arm2 ran under load (stage 1 73.15 s against 53.23 s). Normalised, stage 2 is about 47.8 s against 27.23 s and the solve about 157 s against 134.0 s. Report the normalised sum of classify, planar, stage 2, follow and last stages minus the control's, as a share of 1,881 s; over 5 % is a STOP (12-12a (d)). Foreground, control and arm back to back; two runs each if within 1 % of the STOP.
8. Other airports as the first spec's §8.5 (LGAV, KATL, PHNL, KPHX): not run by lgfr8, still owed before landing.

> CORRECTION (master, 2026-12-12): §1 row 3 and §6 misread group 63300. It is not the people-mover line but a separate Hangar_Tower building at 30.1200, 31.4020, seated by another building's perimeter (a part-attribution bug). Fixed by lane lhrail (243aaab57): seat 101.6 -> 83.6 m, RAIL steps 15.8 / 14.0 -> about 1.0 m. The §6 question is withdrawn; the owner (2026-12-12T03:24Z) restated 12-04c: the rail is cut at stations and tilted to follow the terrain, so each station stands where its roads need it.

## 6. Owner decision: one (OPEN)

RAIL: the people-mover line is one rigid group seated at T3's level, so its far station pad (building68) stands 17.7 m over its own ground and the two roads meet it at 94 % and 187 % (16.66 m already in the control). Leave it listed for the seating round and do not lift the roads and lots around the station by up to 17 m in this round? Recommendation: yes. 12-07a (2) allows one storey on the model alone, and the fix is where the group is split or seated, not the road solve. A no means K4 chases it under 12-10h (b), with 170-340 m ramps and the neighbouring pads (building71 at 83.3 m, building90 at 78.7 m) lifted or left in pits.

## 7. Landing iteration 2 of lgfr8 as it stands: no

Four sites are worse than the control by 1.3-1.8 m (bar 0.5 m); part of the step gain is paid for with 20 % ramps (471 faces against 143); stage-2 relaxed rate 1.79 per 1,000 against 1.04 (arm1 0.89); RAIL -1171 is 8.2 m worse; other airports, M8 and a clean time are not measured. The branch is the right base: iteration A edits three functions on top of it.

## 8. Not verified

That arm2 contains commits 989d36e56 and 3d5aabb37 (committed 18:05, `arm2/base.log` written 18:19); lgfr8's "ceiling rows 250 to 529" (the per-head stage-2 table is not in the logs); row 5's attribution and row 6's counts; why `reach_contacts` missed the PHground ends; that -923 and -1221 are public class; the `public_road_lifted` counts; F1 takes "its pad" as the nearest flat pad vertex within 10 m; that group 63300 is held at 101 m by building25's welds (inferred); that K4's reorder is safe for every reader of the stage order. Not read: `road_descent.descend`, `pad_exits._walk`, `deck_ends`. Not run: any twin, any replay, any other airport. M6 and M7 are not on the branch (`pad_grade_release` is called only from `late_stage.py:456-468`).
