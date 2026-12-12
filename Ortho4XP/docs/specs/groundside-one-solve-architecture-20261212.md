# Groundside, one road solve: every mapped road stretch is a stage-2 ribbon; the pack pavement follows

Architecture review (Fable scout; RULINGS 2026-12-07a (8), third miss: lgfr5, lgfr6, lgfr7), 2026-12-12. Owner: "Run it" (2026-12-12T00:12Z). Status: PROPOSED; §9 lists the owner's open decisions. Nothing was built or replayed; §1 is offline reads of existing frames. Law: RULINGS 2026-12-11a (sequence; 15:00Z one utility), 12-11c, 12-10h, 12-07d, 10-13a/d/e (#609), 10-04o/q/u, 10-06d, 10-20d, 08-30l, airside is king. `S/` = `Ortho4XP/src/auto_patch_v2/` at origin/claude/beta12-int c2d79a0ac; `L/` = the same tree at origin/claude/lgfr7 266a9124c; `F/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/`.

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
| Gap pieces | 04o (a), 04q (i), 04u, 06d; master 10-04 "pieces follow, never lead" (`S/pipeline/stage_one_map.py:108`) | the sheet may not move airside, pads, lots or roads | HOLDS for the non-road sheet; airside and stage-1 pads are safe by staging (stage 1's map has no ribbon and no gap piece) |
| Ribbons sharing a vertex with a gap piece (followers) | master 10-04 reading (`S/model/planar.py:1539`; `S/constraints/gap_follow.py:283`) | "a ribbon is never lifted above the fixed ground it runs beside" | DOES NOT HOLD: road network is primary (12-11a (3)); lift runs through gap-piece road stretches (12-11c (2)); 06d and 10-20d put the terrace at the road's edge |
| No reach ribbon through a gap piece | `S/classify/ribbon_mint.py:511-519` | minted first, the reach re-cut LGAV `gapapron` cells (81 airside nodes, 0.26 m) | HOLDS for `gapapron` only |
| Pad roads | 13a (1), 13d, 13e, 13f (`planar.py:1569`; `S/classify/pad_road_exit.py:11-14`) | free pads dragged up to 4.53 m; pad level unknown before the solve | HOLDS for pads stage 2 solves; NOT for pads stage 1 fixes |
| Car lots | #2114 round 2 (`S/pipeline/car_lot_stage.py`) | cut against solved ground | HOLDS; no HECA step on one |

## 3. The change

Iteration 1:
- M1 (mint). `S/classify/ribbon_mint.py:511 mint_reach_ribbons`: a mapped road of a ribbon class is ribboned THROUGH every late gap piece it crosses (`gap_mint.KIND`, never `APRON_KIND`); the piece is replaced by itself minus the ribbon, remainders admitted by the gap mint's own test (area floor, one-lane disc), each still an `is_gap_ref` cell. Mint order of `S/classify/roles.py:1016-1038` stays; no non-late-gap cell touched.
- M3 (seed). Cherry-pick lgfr7 (650e39c48, 46461af51, 46c2751a3, 266a9124c): `level_pads`, `pad_exits`, `exit_seeds`, `deck_end_seeds`, `road_ramp._dominated_pad_seeds`, the `agp_level` shift. No edit.
- M4 (gap stage follows roads). `S/model/planar.py:1539 gap_follower_faces` returns no ribbon; `S/pipeline/late_stage.py:80 late_stations` drops the weld skip (:110-118), so every ribbon is a ROAD station; `S/constraints/gap_follow.py:283-291` binds the pieces to them (06d). A pass-C node on a ribbon ring takes its base edge's level (`stage_one_map.late_rim_levels`).
- `road_ramp.py` / `road_descent.py`: no edit.

Iteration 2 (by the leftover list; M2 by default):
- M2. Pad roads welded to a stage-1 pad stay in the base: `stage_one_map.py:91 gap_free` keeps them; one predicate beside `roles.is_pad_road_cell` (frontage test hoisted, not copied); readers of `PlanarMap.pad_roads` then mean last-stage pad roads. Guard: each such pad in `level_pads`, mismatch = STOP.
- M6. A run between two stage-1 constants the cap cannot close: `constraints/pad_road_reach.pad_grade_release` called from the between-stage rewrite (`pipeline/build.py:835`) with stage-1 levels as `fixed` (13e; one utility, two callers).
- M7. Patch growth only for listed patch-edge steps: one term in `ribbon_mint.road_extent` (:110).

Not built: a second solver, a plate, `R = DEM + delta`, a per-airport gate, moving car lots or group pads, #609 changes for groundside pads.

## 4. Consumer census (08-30l)

| # | Reader | Today | After |
|---|---|---|---|
| 1 | `stage_one_map.py:91 gap_free` (`build.py:733`, `tools/v2_solve_replay.py:2876`, `tools/prefix_twice_arm.py:76`) | drops gap, pad-road, car-lot, group-pad cells | it1 unchanged; M2 keeps stage-1 pads' roads |
| 2 | `stage_one_map.py:76 ribbon_free`, `roles.py:1182 is_late_cell`, `planar/overlay.py:350,359,865` | stage 1 and pass C without ribbons | unchanged (new ribbons are late refs) |
| 3 | `classify/gap_mint.py:111` | appends only | unchanged; re-cut after by M1 |
| 4 | `planar.py:1539 gap_follower_faces` (`gap_follow.py:289`, `stage_one_map.py:131`, `tools/v2_late_read.py:128`) | ribbons at a piece follow | no ribbon follows |
| 5 | `late_stage.py:80 late_stations` | welded ribbon no station | every ribbon a station |
| 6 | `stage_one_map.py:163 late_fixed`, `:217 late_rim_levels` | ribbons free | ribbons fixed; report `unjoined`, `off_edge` |
| 7 | `late_stage.py:647 _junior_faces`, `:666 run_last_stages` | gap, pad roads, car lots | same order |
| 8 | `classify/gap_terrace.terrace_cut`, `late_stage.py:160 cut_classification` | knives between frozen stations | stations include roads; a knife ends at a road |
| 9 | `planar.py:1569 pad_road_faces` (`pad_ramp.py:112,170`, `pad_road_reach.py:89,229`, `foot_road.py:113`, `neck_release.py:61`, `late_stage.py:380,659`, `overlay.py:635`, `tools/road_necks.py`) | all pad roads | it1 unchanged; M2 late ones only |
| 10 | `airport/road_ramp.py:151,433,495,890`; `airport/deck_ends.py:32` | base ribbons | more ribbons, same code |
| 11 | `constraints/road_ramp.py:637,1327` (`build.py:841`) | ribbon mouths on stage-1 edges | a carved ribbon at an apron rim is a mouth at the apron's level (04q (i)) |
| 12 | `planar/structure_approach.py` (`is_road_reach`) | reach ribbon never leads a structure | carved ribbons carry `ROAD_REACH_KEY` |
| 13 | `classify/wall_cutback.cut_roads_at_walls` | roads cut at walls | must include carved ribbons (check order in `roles.classify`) |
| 14 | `publication.py:1173` followers sidecar; `emit/osm_adapter.py:280`; `tools/check_grade.py:9609,9700`; `tools/harness/census.py:1815` | late pair priced cap x d + floor | followers lose ribbons; groundside counts move for this alone — say so |
| 15 | `car_lot_stage.py:124`, `group_pad_stage.py`, `lot_follow.py`, `seat_carry.py`, `build.py:999-1013` | last / follow / carry | unchanged |
| 16 | `stage_code.py`, `late_records.py`, `derive_ahead.py`; `constraints/pads.py`, `pad_fronting.py`, `planar/zones.py`, `landing.py`, `airport/deck_end_read.py`, `classify/apt_shoulder.py`, `fence_yard.py`, `facade_mint.py`, `edge_line_mint.py`, `centreline_gaps.py` | name a late accessor | NOT READ: the lane reads each before its first edit and adds its row |

Emittability: a ribbon is an ordinary face; the drop beside a raised road is the existing road-edge riser (10-20d, `model/planar.drop_edges`).

## 5. How the lift spreads

Through the ribbon graph: `road_descent.descend` gives each run 5 %, steepens toward the 10 % cap only where the run is short, takes the higher envelope across junctions, stops at the first meet with the floor. Today the run ends where a gap piece begins. Airside contact: the road takes the airside's level (airside is king; 04q (i)). Two immovable levels closer than the cap allows: 13e (steepen over the whole run, no step, listed) — M6, toy count 3. A dead-end stub shorter than its ramp is listed. Patch edge: steepen in what it has; leftovers listed; M7 grows the reach only for those ways.

## 6. Size, time, risk

- +25-30 km of ribbon, about +4,000-5,000 stage-2 unknowns on 40,325 (+10-12 %); predicted +40-80 s on HECA's 1,881 s (+2-4 %), NOT measured; over the 1 % line (owner §9 d). More than +5 % at the first replay = STOP.
- Airside: stage 1 is derived without late cells; M1 only adds/re-cuts late cells. Prediction: stage-1 identical; a difference is a STOP.
- Other airports (same code): LGAV (`gapapron` byte-identical; trench roads), KATL (walls at pad roads, #2435-#2437), LDSP, KMSO, PHNL (flatten), KPHX (way -21842 at Terminal 3 stays welded; two tiles). Breaks reported, never gated per airport.
- Shredding: 414 `service` ways near T3, no aisle tag; F-D counts it first.

## 7. Falsification first

- F-A (run, 10 s): share of mapped-road metres at the 14 sites on last-stage cells 72.2 %. STOP under 30 % on a fresh control.
- F-B (run, 6 s): toy of §1. STOP if more than 25 % of branches fail inside the patch at the cap (measured 5 %).
- F-C (lane, minutes, base pickle): `road_descent.descend` on the ribbon graph joined through the mapped centrelines across gap pieces at T3, seeds from `exit_seeds`. STOP if more than 10 runs stay up or fewer than 25 of the 35 late-cell steps are covered.
- F-D (lane, after M1, one classify replay ~100 s): new ribbon cells, gap parts, sheet area dropped. STOP if a non-late cell differs, parts > 4x control, or > 5 % of sheet dropped.

## 8. Acceptance (12-07d; replay evidence; integration builds each touched airport once)

1. Roadstep at the 14 sites: zero steps > 1 m attributable to road grade (none on a gap-piece terrace line, none between a pad road and a ribbon); every leftover listed by cause (inside a pad of record; dead-end stub; patch edge; 13e release; -1090 per 12-10h (c)); no site worse than control by > 0.5 m worst step.
2. Airside: stage-1 dump identical (control columns 15,729, hard rows 342,663); movers <= 0.5 m; no new airside violation; `airside_for_acceptance` reported (control 3,508).
3. Seat agreement: 0.05 m airside contact, 0.5 m elsewhere.
4. Reported: groundside rows (row 14 note); relaxed rows by head (arm 385 + 790 + 734); ramp table; road height over DEM by site; `unjoined`/`off_edge`; object-count counter. Total relaxed > control + 25 % = STOP.
5. Other airports: control and arm replay at LGAV, KATL, PHNL, KPHX (LDSP, KMSO if time): stage-1 identity; roadstep not worse by > 0.5 m; CRITICAL not up.
6. Time: §6.

Lane brief: Opus high. Branch from origin/claude/beta12-int c2d79a0ac; cherry-pick the four lgfr7 src commits. Control: `F/lgfr7/ctl`; capture `F/lhecactl/HECA.pkl`. Arm: `tools/v2_solve_replay.py --replay CAP --from classify --gap-free --solved-out BASE`, then `--replay CAP --from classify --late-from BASE --emit DIR --rebake-plan`, `--stage1-dump`, `tools/harness/roadstep.py` at `F/lgfr7/sites.txt`, `tools/harness/census.py`. One HECA replay at a time (~25 GB). Order: F-C, M1, F-D, M3, M4, arm. `tools/blast.py` per file; `--find gap_follower` / `reach_ribbon` first. Twins in `tests/auto_patch_v2/`: road across a late gap piece ribboned and the piece cut, `gapapron` not; stage-1 classification identical with/without the carve; a ribbon at a piece fixed in the gap stage and the piece meets it (06d); a pad on 8 m fill with 200 m road through a sheet gives one 5 % ramp, no step. Gates: `ratchets.py dupes --near`, `unused`, `layers`; `test_stage_code_closure`; `test_no_airport_specific_code`; CI registry gates. Promote the step-to-face and road-class reads into `roadstep.py` with an INDEX row. Two iterations max; further need = report to owner. Never raise the lane cap; delete scratch on report. Report: sites first, leftovers by cause, stage-1 identity, bar-4 tables, stage clocks, net lines, new public symbols, Process.

## 9. Owner decisions (recommendation: yes to each)

a. Roads lead the pack pavement: 04q/04u bind the non-road remainder only; "a ribbon along a gap piece follows it" is withdrawn?
b. Between two immovable levels closer than 10 % allows, 13e applies (steepen, no step, listed)?
c. Listed, not counted as road-grade steps: inside a pad of record, dead-end stubs, -1090?
d. Up to +5 % HECA auto-patch time?

## 10. Not verified

Every prediction of the toy (raw DEM floor, exits independent, lots and groundside pads not fixed); time and size estimates; F-C, F-D; the M2 witness; §4 row 16; road metres beyond the boundary reach; group-seat pad pins against a welded road; lgfr7's patch-edge and airside-contact counts; all other airports. Probes ran lgfr7 code (266a9124c) on a base pickle from e347b8424.
