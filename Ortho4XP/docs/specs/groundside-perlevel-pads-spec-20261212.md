# Groundside, per-level pads and the one road ramp: the pad's level seeds the road network (HECA; owner sequence 2026-12-11a)

Scout review (Fable, TWO-ROUND-CAP-REVIEW after lgfr6), 2026-12-12. Status: PROPOSED; waits for the owner's answer to §0. Nothing was built or replayed; §1 lists the offline reads it rests on. Law: RULINGS 2026-12-11a (owner 13:47Z, 14:56Z sequence, 14:58Z / 15:00Z reuse), 2026-12-10h, 2026-12-07d (bar template), 2026-10-13a/d/e (#609), 2026-10-20d, 2026-10-09c (2b), 2026-08-30l (consumer census). `S/` = `Ortho4XP/src/auto_patch_v2/` at beta12-int 3c3766acd; `F/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/`.

## 0. Two-miss statement and the owner's question

This objective has missed twice (lgfr5: second solver, +135 airside; lgfr6: 76 steps against 61). RULINGS 2026-12-07a (8): the owner answers before another round.

QUESTION 1 (architecture). The road that leaves a terminal pad is solved in two places today: the stage-2 road ramp (the base ribbons; it reads a pad standing on fill at the DEM), and the last-stage pad-road solve (#609), which works between levels already frozen. At T3 the pad is at 101.18 m, the ribbons 15 m away are frozen 8 m lower, and the 8 m has to fit in the cells between. Proposal: for every pad the airside solve has already fixed, the pad's level seeds the stage-2 road ramp where a mapped road leaves it — one road solve, the existing one (owner 15:00Z; 12-10h (d), which neither lgfr5 nor lgfr6 built). The last-stage pad-road solve stays only for groundside pads seated afterwards (step 6). Yes or no?

QUESTION 2 (what it does to T3's landside). The T3 pad stands a median 8 m (up to 15.5 m) above the lidar ground at its landside rim. At 5 % (cap 10 %) the roads leave it on ramps up to about 160-300 m long, on fill up to about 15 m over today's terrain; 13 of 40 ramps cannot reach the ground inside the cap before the road ends or meets another fixed level, and stay as listed steps. Proposal: accept roads on fill, ground between them by the existing gap-piece and lot rules; lift the whole inset (12-10h (b)) only if the measured kerb-to-ground bar of §5 fails.

## 1. Measured (control = lhecactl, beta12-int e347b8424, original Tai pack)

| What | Number | Source |
|---|---|---|
| Road steps > 1 m, 14 sites | control 61 (40 unique); lgfr5 plates only 74; lgfr5 plates + network 26 (20 unique); lgfr6 it1 75, it2 76 (47 unique), arm2 73 | `F/lgfr5/rs_*.json`, `F/lgfr6/rs_*.json` |
| Control steps with a held pad > 1 m above the low side within 60 m | 36 of 40 (31 within 30 m); 33 are `building5`; pad over low side median 7.9 m, max 16.3 m | control patch `F/lgfr5/HECA_auto.patch.ctlrep.osm` |
| Control steps by the faces they sit on | gap piece only 16; touching pad / landing / collar 19; patch edge 3; other 2. lgfr5 arm: gap-only 0 | same |
| T3 unit pad `building5` in the control | 245,377 m2 at 100.96-101.19 m (slice `building5/p1` 17,735 m2 at 100.19); 71 landing collars, 70,403 m2, dropping up to 12.98 m | same; block: `F/lhecactl/base.log:48` (b0 198,025 m2, front 3,952 m, D 100.67) |
| Apron within 8 m of the group's level rings | 100.61-101.28 m (279 nodes) | control patch |
| g55556 | 105 rows, 33,601 parts; root y 0 (42,063 m2, accepted); lowers -1.44 m (17,062 m2) and -0.573 m (352 m2) both `unwitnessed`; seat airside z0 101.594; door line y -0.415, 26.6 m | `F/lhecactl/ctl/o4_v2_rebake_HECA.json` |
| HECA groups | 705 seats: airside 2, held 8, groundside 85, ground 610; levels: 692 roots, 2 unaccepted lowers | same; `base.log:84` |
| Road nodes by distance from the T3 pad, control | 0-15 m median 99.9; 15-30 m 94.1; 30-60 m 91.7; 60-120 m 91.0 | control patch |
| Base-road vertices within 15 m of the pad | 279; 225 solved > 1 m under the pad (median 8.08, p90 8.59, max 15.52 m); ramp target - DEM median 0.02 m; 85 reach-seeded | offline probe on `F/lhecactl/HECA.base.pkl` |
| Touching mouths on the pad | 19, all seeded > 1 m under the solved pad (median 9.08 m; 13 exactly the DEM) | same |
| Road ramp, whole airport | 22,815 targets, 22,393 on the DEM, 417 on a ramp; 16 ramps, 192 m, longest 58 m | same; `base.log:70` |
| Last-stage belt | 370 last-stage cells dropped from the base; pad roads 299 cells; 60 gap pieces -> 157 parts; pad road exits 87, run_complete 2, re_entered 43, at_grade 17 | `base.log:29`, `F/lhecactl/ctl/late.log:29-31` |
| Offline arm A: touching mouths lifted to the block's level | 6 lifted; 17 ramps, 231 m; 0 of 40 step sites touched; 23 of 40 have no base-road vertex within 12 m | probe |
| Offline arm B: base-road vertices within 15 m of the block seeded at level - 5 % x d via `road_ramp_targets(foot=)` | 207 seeds; 40 ramps (27 at 5 %, 1 steepened, 12 at the cap, 13 not brought down); 1,628 m, longest 162 m, reach 218 m; 461 targets up > 0.5 m, max 14.90 m over DEM | probe |
| Stage-2 hard rows relaxed, control | 394 (groundside 380, pad 14) | `base.log:86` |

## 2. Why a per-group plate is wrong, even with the flatten clue

1. The ground is already a pad. The control holds T3's whole footprint flat (245,377 m2, stage 1, apron brought to it within 0.67 m along 3,952 m of frontage). The plate was a second record of the same ground: two authorities, which the owner's 15:00Z forbids.
2. It stood at another level. `group_plate._ground_y` fell back to the root's y (the seat carries no pad face for a stage-1 block) and laid the plate at z0 + 0 = 101.594 m; the group's ground line is its door line, y -0.415, 101.18 m, the pad's solved level. It was also laid at a predicted seat of 99.4 m and shifted 2.19 m; the block's own `datum_pred` (100.67) is 0.51 m off.
3. Its road seeds found no road. `plate_road_levels` reads at-grade base-road vertices INSIDE the plate; inside a pad's hull the roads are last-stage pad-road cells, absent from the base map. The ribbons beyond stayed on the DEM (15-30 m band median 94.1 -> 95.1 m).
4. The clue is not violated by T3. g55556 has one accepted level; no cut of its footprint and no regrouping is supported by the data. The drop is between the pad and the lidar ground outside it, and 12-10h (b) already rules that the ground serves the rigid group there.

## 3. The pads of record (answer to "per-level pad derivation"; consumer census, 08-30l)

A group's per-level pads from the underside mapping already exist. Nothing new is minted in this round.

| Kind | Producer | Level |
|---|---|---|
| unit block `<unit>`, `<unit>/b<k>` | `S/planar/platform.py` (`pad_blocks.plan_blocks`), `registries.held` | stage-1 datum (`datum_pred` before) |
| underside slice `<root>/p<k>` | `S/planar/low_slices.py:294 slice_pads` from `S/airport/underside_levels.py:267 flat_levels` | block level + `y_lo` |
| landing / pad fill `<unit>/landing<k>` | `S/planar/landing.py`, `registries.landings` | block datum + y, held in stage 2 |
| group pad `gpad:<gid>:<k>` | `S/classify/group_pad_mint.py:179`, `S/pipeline/group_pad_stage.py:212` | z0 + root y, last stage; never fronts airside |

Ownership and level, the ONE reader: `S/constraints/group_pads.py:177 owned_pads` (which group a pad is, at what `y_k`).

Readers of a pad's level today (every one must agree after this round):

| Reader | Site | Reads |
|---|---|---|
| seat pin | `S/constraints/group_seat.py:717 pin_pads` | z0 + y_k |
| platform rows | `S/constraints/platform.py` | datum column (`S/model/platform.py:300 datum_vertices`) |
| road ramp, landing seed | `S/airport/road_ramp.py:982-985` | `fill_levels` z_hi (`S/model/platform.py:149`) |
| road ramp, cut mirror | `S/airport/road_ramp.py:1007-1013` | `held_levels` (`S/model/platform.py:180`) |
| road ramp, mouth | `S/airport/road_ramp.py:218 _airside_level` | published airside target, else DEM — THE GAP |
| reach seed between stages | `S/constraints/road_ramp.py:637`, `:1327`; called `S/pipeline/build.py:841` | stage-1 solved edge, cap cone, gap <= one lane |
| pad road exit | `S/classify/pad_road_exit.py:128 extend_pad_roads`; called `S/pipeline/late_stage.py:299` | solved pad levels (last stage) |
| pad road ramp / reach | `S/constraints/pad_ramp.py:222`, `S/constraints/pad_road_reach.py`; `late_stage.py:437` | rim constant |
| G3b level, publication | `S/pipeline/group_pad_stage.py:212`, `S/constraints/group_publish.py` | z0 read once |

D1 (the utility). Add to `S/constraints/group_pads.py` one function, `level_pads(planar, law, airport) -> tuple[LevelPad, ...]`: for every pad that is a constant before stage 2 (a held block, its slices and landings) its `ref`, block, owning `gid`, `y`, face ids, predicted level (`datum_pred + y`) and datum vertex. It reads `registries.held` / `registries.landings` and `owned_pads`; it derives nothing. The road hand-off (§4), F1-F3 (§6) and the tests read it. Not `floor_split`, `unit_storey` or `frame_deck_rows`: those part clusters and seat deck rows; they are not pad sources.

## 4. The hand-off: pad exits seed the one road ramp

What lgfr5's network did that `road_ramp` does not: (a) it seeded where a pad stands more than a storey over the road's floor; (b) it re-levelled base ribbons already solved; (c) it gave roads in gap pieces their own cells. `road_descent` already has the rest: design grade then cap per run, the higher envelope across the road's own graph and its junctions, the stop at the first meet with the floor, the run that does not fit reported. So (a) is one new seed source, (b) disappears when the seed arrives before stage 2, and (c) is deferred (D4).

D2 (one exit derivation). The points where a mapped way leaves a pad are derived inside `extend_pad_roads` today. Move that derivation to one function, `pad_exits(...)`, in the layer both callers can import (`S/model/` or `S/airport/`, as `model/deck_ends` was placed), returning per exit: pad ref, way, rim crossing, the way's first base-ribbon vertices beyond the rim and their walked distance `s0`. `extend_pad_roads` calls it; no copy stays behind. An exit needs the witness that the way ENTERS the pad (crosses its rim or continues a pad road); a road passing beside the pad is no exit.

D3 (the seed). In `S/airport/deck_ends.py:32 deck_end_seeds` — already the one collector of "a road leaves a fixed level" (deck ends, access roads, AGP plate roads, crossings) — add the pad exits of `level_pads`: `{v: (L_pred - design x s0, step)}` (no hold), `stacks[v] = "pad:<block ref>"`, for ribbon vertices with `s0 <= [road_contact] contact_reach_m` (15 m, the existing number; no new one). `road_ramp_targets` (:890) needs no change: the seeds join at :1103 as deck ends do. `_ramp_groups` (:2420) names the group; `S/constraints/agp_level.py:60 datum_rewrite` gains the pads' deltas (the block's stage-1 level at its datum vertex minus `datum_pred`) and `:110 _ramp_rewrite` moves targets and ceilings — the one shift. The #609 last-stage path is untouched: its pad road now lies between the rim and a ribbon already on the ramp.

D4 (deferred; build only on the measured leftover). The exit walk stops where the road re-enters the patch (43 of 87). If, after D1-D3, steps remain in gap-only cells whose road has no ribbon inside the ramp's run, let the walk continue through gap pieces for the run and mint the stretch with the existing mint. Not in iteration 1.

Scope. Pads fixed by stage 1 only (owner steps 4-5). Groundside pads keep #609 and G3b (step 6: "they may move"). No gate on the flatten clue and none per airport.

Not built: any plate record; `R = DEM + delta`; patch growth; a same-level hold between two exits of one group (the design ramps make at most a dip of 2.5 m per 100 m between them — count the dips > 0.5 m in the report first).

## 5. Acceptance (12-07d template; evidence is replay; the integration builds HECA, KATL, PHNL once)

1. Sim-visible road steps (12-10h (a), 12-11a (3)): `roadstep.py` at the 14 HECA sites of `F/lgfr5/rs_ctl.json` (gantry, G4319, AWN, T3, T2glass, RAIL, PHfore, PHground, OBasph3N, OBasph2, Seasonal, RoadTrain, T23sw, PrivHallSW; reuse lgfr6's NAME=LAT,LON,R list). No site worse than the fresh control in count or worst step by more than 0.5 m. Named witnesses improve: T3 at most 40 % of the fresh control's count (lgfr5 reached 12 of 34), and the class "held pad > 1 m above the low side within 60 m" at most one third of the control's (33 on the old control). Every leftover listed with its cause (run the cap does not bring down, dead end, patch edge, -1090 per 12-10h (c)).
2. Airside: movers <= 0.5 m, no new airside violation (12-07a (1)), thresholds on pins. PREDICTION, checked with `--stage1-dump`: stage-1 levels identical to the control (the change feeds stage-2 targets only). `airside_for_acceptance` <= fresh control, reported; a stage-1 difference is a STOP, not a bar to tune.
3. Seat agreement per group, patch against object stage: 0.05 m airside contact, 0.5 m other. g55556's z0 unchanged.
4. Reported, not gated: groundside rows, stage-2 relaxed rows by head, `pad_frontage`, dips between same-level exits. Tripwire: stage-2 relaxed > 2x control is a STOP with the heads listed.
5. Kerb-to-ground (Question 2): census CRITICAL visual and roadstep `face_edge` steps not worse than the control; the raised ribbons' height over the ground beside them reported as a table (max, p90, by site).
6. KATL (#2435 west terminal entrance garages; #2436 retaining wall 33.641186, -84.420892; #2437 bridge deck 33.640999, -84.414343) and PHNL (the other flatten pack): control and arm replays; scorecard at those sites not worse by more than the visibility bar; each issue's measured cause written down. They are measured here, not promised fixed. Object-count counter (12-07b).

## 6. Falsification first (before any src edit; each about 2 minutes on the fresh `--solved-out` base pickle, which loads in seconds)

Load `{pm, z, airport}`; `Law.for_airport`; use `model.platform.held_levels`, `airport.road_ramp._contacts / _owned / road_ramp_targets`, `road_descent.descent_line`. Consult `tools/INDEX.md` first (`--probe-site`, `door_line_read.py` read solved pickles); extend the nearest fit, else one new tool with its index row.

- F0 (control patch + rs json). Share of control steps > 1 m with a held pad > 1 m above the low side within 60 m. Old control: 36 of 40. STOP under 50 %: pad exits do not own the steps.
- F1 (seed gap). Base-road vertices within 15 m of each stage-1 pad: solved level under the pad, and ramp target minus DEM. Old control at T3: 225 of 279 more than 1 m under, target on the DEM. STOP if those vertices already carry targets within 0.5 m of the pad's ramp: the cause is then downstream (run `--why-hard` / `--probe-site` at way -18876, 30.113551, 31.395561).
- F2 (does the existing ramp close). Seeds from the D2 exits (with the entry witness) handed to `road_ramp_targets(foot=...)`: ramps, metres, runs the cap does not bring down, targets raised. Old control without the witness: 207 seeds, 40 ramps, 1,628 m, 13 not brought down. STOP if fewer than half the ramps close inside the cap: the objective then needs patch growth or the inset lift, and that goes to the owner.
- F3 (the belt). Per control step: is there a base-road vertex within 30 m whose target F2 raises? Old control: 10 of 40, and 12 of 40 have no base road within 30 m at all. Record the number; it sizes D4. No STOP: the claim that belt steps vanish once the ribbons beyond are on the ramp is tested by the first replay, and if the T3 count there is above 40 % of control with the leftovers in gap-only cells, iteration 2 is D4; otherwise stop and report.

## 7. Build-time impact

HECA's auto-patch is already far over the 60 s budget (1,881 s in the lhecactl tile build; classify 247 s, planar 117 s, solve 271 s in `base.log`), so a regression of 1 % (19 s) needs a written explanation and owner approval. Expected well under that: one exit derivation moved earlier (87 exits at HECA), one more seed source into a function already called once, about 24 more ramps, no new rows (the 22,815 road targets exist; their values change), no new faces, no new stage. Unknown: stage-2 solve iterations with roads up to 15 m over the DEM; read the stage clocks from the replay log against the control. No timing build; ledger tripwire only.

## 8. Lane brief

- Branch from claude/beta12-int (3c3766acd or later; it contains lhecaair2). Take nothing from claude/lgfr5 or claude/lgfr6 src. RULINGS 2026-12-11a must be on the base first (master).
- Fresh evidence chain on the merged base, original Tai pack: `v2_solve_replay.py --capture HECA`; base `--replay CAP --from classify --gap-free --solved-out BASE`; control `--replay CAP --from classify --late-from BASE --emit DIR --rebake-plan`; `roadstep.py` and `census.py` on the emit. Then §6, then D1-D3, then the arm by the same recipe. One capture at a time; never raise the lane cap; delete scratch builds on report.
- `tools/blast.py` on each file before editing; `tools/blast.py --find pad_exit` / `level_pads` before adding. Tests: `tests/auto_patch_v2/` twins for `level_pads` (every stage-1 pad once, levels equal to the registries), `pad_exits` (entry witness; a passer-by is no exit), the seed (a block on 8 m of fill gives a 5 % ramp to the floor; a block on its ground gives none; the between-stage shift moves target and ceiling). Gates: `ratchets.py dupes --near`, `unused`, `layers`; `test_stage_code_closure`, `test_no_airport_specific_code`; the CI registry gates.
- At most two iterations (D1-D3, then D4 if §6 F3 and the first replay call for it). A third need is a report, not a round.
- Report: site numbers first (14 sites, control against arm), the leftover list, the kerb table, stage-1 identity, net lines and new public symbols (`level_pads`, `pad_exits`), a Process line.

## 9. Not verified by this review

The belt prediction (§6 F3); the entry-witnessed seed count; everything at KATL and PHNL; lgfr6's unreproduced figures (airside hard conflicts 89 -> 584, pad_frontage 6.87 m, relaxed 1,545, plate 241,067 m2); the plate-level reading of §2 (2) is from code and patch, not from a replay. The offline arms ran code at a02e3bde0 on a pickle from e347b8424.
