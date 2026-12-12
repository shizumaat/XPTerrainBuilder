# Groundside, one road solve: every mapped road stretch is a stage-2 ribbon; the pack pavement follows

Architecture review (Fable scout; RULINGS 2026-12-07a (8), third miss: lgfr5, lgfr6, lgfr7), 2026-12-12. Owner: "Run it" (2026-12-12T00:12Z). Status: APPROVED by the owner 2026-12-12T01:06Z (RULINGS 2026-12-12a: yes to §9 a-d). Nothing was built or replayed; §1 is offline reads of existing frames. Law: RULINGS 2026-12-11a (sequence; 15:00Z one utility), 12-11c, 12-10h, 12-07d, 10-13a/d/e (#609), 10-04o/q/u, 10-06d, 10-20d, 08-30l, airside is king. `S/` = `Ortho4XP/src/auto_patch_v2/` at origin/claude/beta12-int c2d79a0ac; `L/` = the same tree at origin/claude/lgfr7 266a9124c; `F/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/`.

## 0. Finding

The stage-2 road ramp (`S/airport/road_ramp.py:890`, `S/airport/road_descent.py`) is the right solver and lgfr7's pad-exit seeds are right. The ramp only sees base ribbons. At the 14 HECA sites 7.6 % of the mapped-road length is a base ribbon; 58.4 % runs over pack-pavement gap pieces with no road cell at all, 10.8 % is a ribbon whose stage-2 level is thrown away and re-solved after, 3.0 % is a pad road. Those are solved between frozen levels, and a gap piece that cannot span two frozen levels is cut by a terrace line (04u) — across the road. The change is which cells are base, not how roads are solved.

## 1. Measured (control `F/lgfr7/ctl`, arm `F/lgfr7/arm`, sites `F/lgfr7/sites.txt`; base pickle `F/lhecactl/HECA.base.pkl`)

| What | Number | Source |
|---|---|---|
| Steps > 1 m, 14 sites | control 63 (42 unique); arm 57 (38 unique) | `rs_ctl.json`, `rs_arm.json` |
| Arm steps within 3 m of a last-stage cell | 35 of 38 unique (52 of 57): gap parts only 19, gap + pad road 7, pad road only 3, with a follower ribbon 6; car lots 0 | `rs_arm.json` x `arm/HECA.graded.json` x `arm/late.log:174,183` |
| Arm steps inside the T3 pad's own faces | 3 (landing collars: -20888 9.82 m, -4095 1.29 m, -1530 1.18 m) | same |
| Mapped-road metres in the 14 circles | 43,131 m unique: base ribbon 3,279 (7.6 %); gap piece, no ribbon 25,194 (58.4 %, 297 ways); follower ribbon 4,677 (10.8 %); pad road 1,290 (3.0 %); on pads 3,690; on lots 2,655; no face 1,521 | `drawn_roads.road_lines` x `arm/HECA.graded.json` |
| Last stages, arm | gap stage: 200 gap faces + 838 follower ribbon faces, 790 rows relaxed (worst 34.90 m); pad roads: 260 faces, 734 relaxed (road_cross_section 492, worst 16.58 m); car lots 11 | `arm/late.log:174-188` |
| Stage 2, arm | 40,325 unknowns / 169,599 rows, 36.22 s of a 130.7 s solve; 385 relaxed | `arm.base.log:158,573` |
| Ramp, arm | 86 ramps, 2,894 m, longest 231 m, 25 the cap does not bring down; 30 of 72 pad-exit ramp lines end at "the road's end" | `arm.base.log:70-142` |
| Toy, continuous mapped network, 5 % | 233 exits (all `building5`); 757 branches: 364 close in the patch, 254 meet a pad and 22 meet airside inside the cap, 111 dead-end stubs over the floor (22 at 10 %), 3 close outside the patch (1 at 10 %), 3 need more than the cap (13.8 %, 13.8 %, 11.7 %) | probe: `L/airport/pad_exits._network` on the base pickle |
| Toy, extent of the lift | runs median 201 m, p90 296, max 394; 14,750 m of road on a ramp, median 4.47 m over the DEM, p90 8.64, max 14.36 | same |
| Stage-1 population, control = arm | columns 15,729, hard rows 342,663 | `F/lgfr7/s1_ctl.log`, `s1_arm.log` |

## 2. Why these cells are last, and what still holds

| Cells | Put there by | Reason given | Under 12-11a/c |
|---|---|---|---|
| Gap pieces | 04o (a), 04q (i), 04u, 06d; master 10-04 "pieces follow, never lead" (`S/pipeline/stage_one_map.py:108`) | the sheet may not move airside, pads, lots or roads the airport has without it | HOLDS for the non-road sheet. Airside and stage-1 pads are safe by staging itself (stage 1's map has no ribbon and no gap piece, `stage_one_map.py:1-23`) |
| Ribbons sharing a vertex with a gap piece (followers) | master 10-04 reading of the free-road ruling (`S/model/planar.py:1539`; `S/constraints/gap_follow.py:283`) | "a ribbon is never lifted above the fixed ground it runs beside" | DOES NOT HOLD: the road network is the primary model (12-11a (3)), the lift runs through gap-piece road stretches (12-11c (2)); 06d and 10-20d put the terrace at the road's edge |
| No reach ribbon through a gap piece | `S/classify/ribbon_mint.py:511-519` | minted first, the reach re-cut LGAV `gapapron` cells (81 airside nodes, 0.26 m) | HOLDS for `gapapron` (stage-1 airside) only |
| Pad roads | 13a (1), 13d, 13e, 13f (`planar.py:1569`; `S/classify/pad_road_exit.py:11-14`) | solved with free pads a road dragged 92 HECA pads up to 4.53 m; the pad's level is unknown before the solve | HOLDS for pads stage 2 solves (12-11c (1)). NOT for pads stage 1 fixes: their level is a stage-2 constant |
| Car lots | #2114 round 2 (`S/pipeline/car_lot_stage.py`) | cut against solved ground | HOLDS; not a road; no HECA step sits on one |

## 3. The change

Iteration 1:
- M1 (mint). `S/classify/ribbon_mint.py:511 mint_reach_ribbons`: a mapped road of a ribbon class is ribboned THROUGH every late gap piece it crosses (`gap_mint.KIND`, never `APRON_KIND`), inside the boundary reach or on the piece itself (the piece is patch); the piece is replaced by itself minus the ribbon, its remainders admitted by the gap mint's own test (area floor, one-lane disc), each still an `is_gap_ref` cell. The mint order of `S/classify/roles.py:1016-1038` stays; no cell that is not a late gap piece is touched. This is what the envelope already does (865 follower-ribbon faces at HECA): no new cell class.
- M3 (seed). Cherry-pick lgfr7 (650e39c48, 46461af51, 46c2751a3, 266a9124c): `L/model/level_pads.py:46 level_pads`, `L/airport/pad_exits.py:166 pad_exits`, `:217 exit_seeds`, `deck_end_seeds`, `road_ramp._dominated_pad_seeds`, the `agp_level` shift. No edit: with M1 the exit's walk reaches a ribbon at once.
- M4 (the gap stage follows roads). `S/model/planar.py:1539 gap_follower_faces` returns no ribbon; `S/pipeline/late_stage.py:80 late_stations` drops the weld skip (:110-118), so every ribbon is a ROAD station; `S/constraints/gap_follow.py:283-291` binds the pieces to them (06d's lot terrace at the road's level exists). A node pass C adds on a ribbon's ring takes its base edge's level (`stage_one_map.late_rim_levels`), as on every standing ring.
- `S/airport/road_ramp.py` and `road_descent.py`: no edit. `_owned`, `_contacts`, `_graph` read the map; the new ribbons join their graph.

Iteration 2 (by the leftover list; M2 by default, 12-11c (1)):
- M2. Pad roads welded to a pad stage 1 fixes stay in the base: `S/pipeline/stage_one_map.py:91 gap_free` keeps them; one predicate beside `roles.is_pad_road_cell` (the pad fronts airside by `law.tables.frontage_roles`, the planar planner's own test hoisted, not copied); every reader of `PlanarMap.pad_roads` (§4 row 9) then means "last-stage pad roads". Guard after the planar stage: each such pad is in `level_pads`; a mismatch is counted and is a STOP.
- M6. A run between two stage-1 constants that the cap does not close: `S/constraints/pad_road_reach.pad_grade_release` called from the between-stage rewrite (`S/pipeline/build.py:835`) with stage 1's levels as `fixed` (13e; one utility, two callers).
- M7. Patch growth only for listed patch-edge steps: one more term in `ribbon_mint.road_extent` (:110), as `bridge_reach` / `agp_reach` are.

Not built: a second solver, a plate, `R = DEM + delta`, a per-airport gate, moving car lots or group pads, any change to #609 for groundside pads.

## 4. Consumer census (08-30l): every reader of "late" against "base"

| # | Reader | Today | After |
|---|---|---|---|
| 1 | `stage_one_map.py:91 gap_free` (callers `pipeline/build.py:733`, `tools/v2_solve_replay.py:2876`, `tools/prefix_twice_arm.py:76`) | drops gap, pad-road, car-lot, group-pad cells | iteration 1 unchanged; M2: keeps stage-1 pads' roads |
| 2 | `stage_one_map.py:76 ribbon_free`, `classify/roles.py:1182 is_late_cell`, `planar/overlay.py:350,359,865` | stage 1 and pass C without ribbons | unchanged; the new ribbons are late refs (stage-1 identity) |
| 3 | `classify/gap_mint.py:111` | appends only | unchanged; its late cells are re-cut after it by M1 |
| 4 | `planar.py:1539 gap_follower_faces` (`gap_follow.py:289`, `stage_one_map.py:131`, `tools/v2_late_read.py:128`) | ribbons at a piece follow | no ribbon follows |
| 5 | `late_stage.py:80 late_stations` | a welded ribbon is no station | every ribbon is a station |
| 6 | `stage_one_map.py:163 late_fixed`, `:217 late_rim_levels` | ribbons free | ribbons fixed; report `unjoined`, `off_edge` |
| 7 | `late_stage.py:647 _junior_faces`, `:666 run_last_stages` | gap, pad roads, car lots | same order; M2 shrinks the pad roads' stage |
| 8 | `classify/gap_terrace.terrace_cut`, `late_stage.py:160 cut_classification` | knives between frozen stations | same code; stations now include the roads, so a knife ends at a road |
| 9 | `planar.py:1569 pad_road_faces` (`constraints/pad_ramp.py:112,170`, `pad_road_reach.py:89,229`, `foot_road.py:113`, `pipeline/neck_release.py:61`, `late_stage.py:380,659`, `planar/overlay.py:635`, `tools/road_necks.py`) | all pad roads | iteration 1 unchanged; M2: the late ones only |
| 10 | `airport/road_ramp.py:151,433,495,890`; `airport/deck_ends.py:32` | base ribbons | more ribbons, same code |
| 11 | `constraints/road_ramp.py:637,1327` reach seed (`build.py:841`) | ribbon mouths on stage-1 edges | same; a carved ribbon reaching an apron rim is a mouth at the apron's level (04q (i)) |
| 12 | `planar/structure_approach.py` (`is_road_reach`) | a reach ribbon never leads a structure | same; carved ribbons carry `ROAD_REACH_KEY` |
| 13 | `classify/wall_cutback.cut_roads_at_walls` | roads cut at retaining walls | must include the carved ribbons (check the order in `roles.classify`) |
| 14 | `pipeline/publication.py:1173` sidecar `late_stage.followers`; `emit/osm_adapter.py:280`; `tools/check_grade.py:9609,9700`; `tools/harness/census.py:1815` | a pair of two late unknowns is priced at cap x d + floor | followers lose the ribbons: they are priced at the plain road law; groundside counts move for this alone — say so in the report |
| 15 | `pipeline/car_lot_stage.py:124`, `pipeline/group_pad_stage.py`, `pipeline/lot_follow.py`, `pipeline/seat_carry.py`, `build.py:999-1013` | last / follow / carry | unchanged |
| 16 | (read by lane lgfr8 before its first edit; each asks `is_late_ref`, and a carved ribbon is a mapped-road ref, so late) | | |
| 16a | `constraints/pads.py:248,302,530`, `constraints/pad_fronting.py:151` | a late face is no pad frontage | unchanged (the carved ribbon is late where the gap piece was) |
| 16b | `planar/zones.py:425`, `classify/apt_shoulder.py:254` | a late cell keeps no set-back from a zone band or the shoulder | unchanged: a gap piece stands clear of every band (§53 (12)) and the ribbon through it is inside the piece |
| 16c | `planar/landing.py:603` | the run-out strip is not cut by a late region | unchanged |
| 16d | `classify/centreline_gaps.py:99 _held_near` | a missed-pavement REPORT: gap pieces and pad roads are no standing cell | a carved ribbon counts as one; a reading only, nothing downstream |
| 16e | `classify/facade_mint.py`, `edge_line_mint.py`, `fence_yard.py` | docstring only; `facade_mint` runs before the ribbons, the other two on free ground | unchanged |
| 16f | `pipeline/late_records.py`, `derive_ahead.py` | keyed by stage and code closure, read no cell class | unchanged |
| 16g | `pipeline/stage_code.py` | closures by module name | `classify.gap_carve` joins every closure that carries `classify.gap_mint` |
| 16h | `airport/deck_end_read.py` | names no late cell | unchanged |
| 17 | (M8, owner RULINGS 2026-12-12b; read by lane lgfr8 before its M8 edit: who reads a gap piece's CLASS) | | |
| 17a | `classify/gap_mint.py` | every piece minted `groundside_pavement` (10 % / 2 %), a base-slab piece a lot by its PROPORTIONS (14d (2) `slab_role`) | minted one role; `slab_role` deleted -- the class is read after the carve by `lot_evidence.class_gap_pieces` (E1 / E2 through `mapped_evidence`, shared with `sources._record`; E3 `cars_evidence`; the role `open_default.unclassified_groundside_role`) |
| 17b | `pipeline/late_stage.cut_classification` | the FIRST piece's role cap stood for every piece (stations and knives) | each piece at its own role's cap |
| 17c | `constraints/gap_follow.gap_follow_rows` | the same, for the follow rows and the lot rows' transverse cap | one pass per class, the stricter first; a vertex of two classes takes the lot's |
| 17d | `planar/overlay.cell_region` | stands a `default_road` cell on the lot's plate | not reached: a gap piece never carries `DEFAULT_ROAD_KEY` |
| 17e | `constraints/pavement_cap.py`, the census `pavement_over_road_cap` | read the cap of the face's role | unchanged (a lot piece is measured at 5 %) |
| 17f | `planar` face map, `is_gap_ref` readers (rows 16a-16h) | the REF, never the role | unchanged |
| 17g | the 04u step line (`classify/gap_terrace.terrace_cut`) | cut wherever two stations disagree at the cap; not listed | unchanged; `step_lines` lists each with both levels and the distance, and flags one the cap could join |

Emittability: a ribbon is an ordinary face; the drop beside a raised road is the existing road-edge riser (10-20d, `model/planar.drop_edges`).

## 5. How the lift spreads

Through the ribbon graph: `road_descent.descend` gives each run the design grade (5 %), steepens toward the cap (10 %) only where the run it has is short, takes the higher envelope across junctions and stops at the first meet with the floor. Today the "run it has" ends where a gap piece begins. Airside contact: the road takes the airside's level (airside is king; 04q (i)); no airside row yields. Two immovable levels closer than the cap allows: 13e (steepen over the whole run, no step, listed) — M6, toy count 3. A dead-end stub shorter than its ramp stays a road that ends at the pad (`pad_road_exit.py`, KCLT) and is listed. Patch edge: the run steepens in what it has; what is left is listed, and M7 grows the reach only for those ways.

## 6. Size, time, risk

- Size: +25-30 km of ribbon at 115-190 vertices/km, about +4,000-5,000 stage-2 unknowns on 40,325 (+10-12 %); the gap sheet is cut into more parts (166 today). Predicted +40-80 s on HECA's 1,881 s auto-patch (+2-4 %). Not measured. HECA is over the 60 s budget, so more than 1 % needs the owner's approval (§9 d). Read the stage clocks of the first replay against the control; more than +5 % is a STOP.
- Airside: stage 1 is derived on the classification without late cells, and M1 adds or re-cuts late cells only. Prediction: stage-1 population and levels identical; a difference is a STOP.
- Other airports (same code; base slabs are gap sheets, so the carve runs wherever a pack is installed): LGAV (`gapapron` must stay byte-identical; trench roads), KATL (walls at pad roads, garages #2435-#2437; the largest prefix cost), LDSP, KMSO, PHNL (flatten pack), KPHX (way -21842 at Terminal 3 must stay welded; two tiles). A break is reported, never gated per airport (12-11a (3)).
- Shredding: near T3 there are 414 mapped `service` ways and the feed keeps no aisle tag; ribbons through a car-park page cut it into strips. F-D counts it before any solve.

## 7. Falsification first (before any src edit unless noted)

- F-A (run by this review, 10 s). Share of mapped-road metres at the 14 sites on last-stage cells: 72.2 %. STOP under 30 % on a fresh control.
- F-B (run, 6 s). Toy of §1. STOP if more than 25 % of branches fail to close inside the patch at the cap (measured 5 %).
- F-C (lane, minutes, base pickle). Hand `road_descent.descend` the ribbon graph joined through the mapped centrelines across gap pieces at T3, seeds from `exit_seeds`, floors from the route clamp. Count runs the cap does not bring down (lgfr7 arm: 25) and how many of the 35 late-cell steps lie on a covered stretch. STOP if more than 10 runs stay up or fewer than 25 steps are covered.
- F-D (lane, after M1 only; one classify replay, about 100 s). New ribbon cells, gap parts, sheet area dropped as slivers; every non-late cell identical to the control's. STOP if a non-late cell differs, if parts exceed 4x the control's, or if more than 5 % of the sheet is dropped.

## 8. Acceptance (12-07d template; evidence is replay; the integration builds each touched airport once)

1. Road steps (owner "no steps"): `roadstep.py` at the 14 sites. Zero steps > 1 m attributable to road grade: none on a terrace line of a gap piece, none between a pad road and a ribbon. Every step left is listed with its cause from: inside a pad of record; dead-end stub; patch edge; 13e release (grade, run); -1090 (12-10h (c)). No site worse than the control by more than 0.5 m in worst step.
2. Airside: stage-1 dump identical (control: columns 15,729, hard rows 342,663); movers <= 0.5 m; no new airside violation; thresholds on pins; `airside_for_acceptance` reported (control 3,508).
3. Seat agreement per group: 0.05 m at an airside contact, 0.5 m elsewhere.
4. Reported, not gated: groundside rows (with row 14's note); relaxed rows by head, base + last stages (arm 385 + 790 + 734); the ramp table; road height over the DEM by site (max, p90); `unjoined` / `off_edge`; object-count counter (12-07b). Tripwire: total relaxed above the control's by 25 % is a STOP.
5. Other airports: control and arm replay at LGAV, KATL, PHNL, KPHX (LDSP, KMSO if time): stage-1 identity; roadstep at their registered sites not worse by more than 0.5 m; census CRITICAL not up.
6. Time: §6.

Lane brief. Opus, effort high. Branch from origin/claude/beta12-int c2d79a0ac; cherry-pick the four lgfr7 src commits. Control: reuse `F/lgfr7/ctl` (no src or tools change since its base); capture `F/lhecactl/HECA.pkl`. Arm: `tools/v2_solve_replay.py --replay CAP --from classify --gap-free --solved-out BASE`, then `--replay CAP --from classify --late-from BASE --emit DIR --rebake-plan`, `--stage1-dump`, `tools/harness/roadstep.py` at `F/lgfr7/sites.txt`, `tools/harness/census.py`. A HECA replay reserves about 25 GB: one at a time. Order: F-C, M1, F-D, M3, M4, arm. `tools/blast.py` on each file; `tools/blast.py --find gap_follower` / `reach_ribbon` before adding. Twins in `tests/auto_patch_v2/`: a road across a late gap piece is ribboned and the piece cut, a `gapapron` piece is not; the stage-1 classification is the same with and without the carve; a ribbon at a piece is fixed in the gap stage and the piece meets it (06d); a pad on 8 m of fill with 200 m of road through a sheet gives one 5 % ramp and no step. Gates: `ratchets.py dupes --near`, `unused`, `layers`; `test_stage_code_closure`; `test_no_airport_specific_code`; the CI registry gates. Promote the step-to-face and road-class reads into `roadstep.py` with their INDEX row. Two iterations at most (§3); a further need is a report to the owner. Never raise the lane cap; delete scratch builds on report. Report: site numbers first, the leftover list by cause, stage-1 identity, the tables of bar 4, stage clocks, net lines and new public symbols, a Process line.

## 9. Owner decisions (recommendation: yes to each)

a. Roads lead the pack pavement: 04q/04u bind the non-road remainder only, and "a ribbon along a gap piece follows it" is withdrawn?
b. Between two immovable levels closer than 10 % allows, 13e applies (steepen, no step, listed)?
c. Listed and not counted as road-grade steps: inside a pad of record, dead-end stubs, -1090?
d. Up to +5 % HECA auto-patch time for this change?

## 10. Not verified

Every prediction of §1's toy (raw DEM floor, exits independent, lots and groundside pads not fixed); the time and size estimates; F-C and F-D; the M2 witness against `registries.held`; row 16 of §4; road metres on gap pieces beyond the boundary reach; that group-seat pad pins hold against a welded road (read from one log line); lgfr7's "-21052 / -19152 leave the patch" and "3 airside-contact conflicts" (not re-derived); all other airports. Probes ran lgfr7 code (266a9124c) on a base pickle from e347b8424.
