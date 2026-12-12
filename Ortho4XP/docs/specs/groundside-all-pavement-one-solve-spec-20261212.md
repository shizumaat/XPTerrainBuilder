# Groundside: all connected pavement in the one solve, steps proven or flagged (spec, 2026-12-12)

Scout spec for ONE Opus lane (`lgsone`). Nothing here was replayed or built; §11 lists what is unverified.
Paths are relative to `Ortho4XP/` unless absolute. `ap2/` = `src/auto_patch_v2/`. Code read at `d41650748`.
Frames: `/Users/noah/XPTerrainBuilderData/.harness/frames/int625/{HECA,LGAV,KATL}` (`base.log`, `late.log`, `rs.txt`, `rs.json`, `<ICAO>.graded.json`).

## 0. Law this spec applies (docs/RULINGS.md, read via `tools/docq.py ruling`)

- 12-12c: connected groundside pavement is solved in the main groundside solve with the roads, not after; a piece
  connected to nothing = lot rules (5 %); pavement touching a pad welds to it. Supersedes "pieces follow, never lead"
  for connected pieces.
- 12-12d (3): ramp or crossing is decided by feasibility: drop against length available at the cap, no angle, no tuned
  number. Whole-airport bar: every step over 0.5 m between connected groundside faces or along a mapped road.
- 12-12e: a road never has a step. Joinable within the cap = our failure; not joinable = a bridge or a wrong input;
  unclear = flagged to the owner, never passed. 12-12f: same for everything actually drivable (lots, forecourts,
  connected pack pavement). 12-12g: ONE whole-airport measurement in the build tests; the critic is only handed
  the flagged spots to propose a fix.
- Kept: 12-12a (roads lead; 13e between two fixed levels; HECA time +5 %), 12-12b (lot 5 % / default road 10 %-2 %),
  11-26c (lot only on E1-E3), 11-25e, 10-04q/10-06d (apron-level weld at the airside rim; lot terrace by the road),
  10-13a/d/e (pad leads the road; pad shift working cap 0.5 m; steepen, no step), 12-07d (bars; principle 10: beyond
  one storey 3.0 m only with a witness, else listed).
- Reading used throughout (flag for the master): 12-12c header + 12-12d/e/f mean the connected network is solved
  TWO-WAY within grade (roads, lots and pieces are unknowns under hard caps); only airside, stage-1 pads and pads
  of record are constants. "Roads lead" survives as rank, targets and seeds (§2.5), not as one-way rows.

## 1. Why each gap piece is late today, and what survives

| Reason today | Where | Survives with airside + stage-1 pads constant in stage 2? |
|---|---|---|
| "Pieces follow, never lead": protect airside, pads, lots, roads from the sheet | `ap2/pipeline/stage_one_map.py:108-124`, `gap_free` `:91-105`, `ap2/pipeline/build.py:731-738` | Airside and pinned pads: NO (constants by staging; stage 1 drops every late ref, `ribbon_free`). Roads/lots: NO as one-way law (12-12c); kept as rank (§2.5). Free pads: YES, one-way (10-13a: 92 HECA pads dragged up to 4.53 m). |
| The 04u terrace CUT is a map change that reads solved neighbour levels | `ap2/pipeline/late_stage.py:151` (`cut_classification` reads `z_base`), `ap2/classify/gap_terrace.py:302` | NO once a step is a released row, not a knife (§3). This was the only structural reason. |
| Follow rows bind only rings with a fixed end (constants) | `ap2/constraints/gap_follow.py:204,258` | Partly: fixed rings are known between the stages (`_stage2_rewrite`, `build.py:835-871`); unfixed neighbours need two-vertex rows (§2.3). |
| K4 free-pad runs move base road vertices after stage 2 (HECA 256 vertices, worst 2.67 m; LGAV 222, worst 9.65 m) | `ap2/pipeline/free_pad_run.py`, `late_stage.run_last_stages` `:677` | YES until iteration 2: a piece solved in stage 2 is stale beside a run (§2.6). |
| First piece's role cap used for every piece (defect 17b) | `late_stage.py:151` | Dies with the cut. |

Evidence that the late path is the source of the steps: int625/HECA gap stage relaxed 576 of 79,033 hard rows
(`late.log:283-284`: follows 270 worst 10.08 m, pavement ceiling 151, lot terrace 108), 32 step lines of which 4 the
cap could join (`late.log:69-101`); `rs.json`: 75 unique off-road steps > 1 m at the 15 sites (gap|pad 33, gap|gap 22,
gap|ribbon 13, lot|pad 5, lot|ribbon 2), worst 15.43 m gap:382 86.17 | building5 101.6.

## 2. Design

### 2.1 Which cells join the base map
All §53 gap pieces (`model.planar.is_gap_ref`). `gap_free` keeps them and still drops late pad roads of free pads,
car lots and group pads (they stay in `run_last_stages`). Stage 1 is unchanged BY CONSTRUCTION (`ribbon_free`
drops every `is_late_cell`); stage-1 identity is a bar (§8).

### 2.2 Connected, disconnected, class, cap
- CONNECTED: the piece shares a rim vertex (flush: aprons, OSM ribbons, other pieces) with, or stands within the
  existing follow reach (`gap_follow.reach_m`; mint stand-off `gap_standoff_m`, about 1.45 m: pads, apt.dat/pack
  roads, lots, facade cells, bands) of a mapped road, a pad, airside pavement, a lot, or a connected piece
  (transitive closure; a mapped wall / drop edge between two faces is NOT a contact, as today). No new number.
- DISCONNECTED: no such contact. Class `parking_lot`, 5 %, follows its ground (11-25e), no contact rows.
  A piece whose only contact is a pad is connected to that pad: welded at pad level (12-12c (3)), class by evidence.
- Class: `classify/lot_evidence.class_gap_pieces` from the unbuilt patch
  `/Users/noah/XPTerrainBuilderData/.harness/frames/lgfr8/m8_not_replayed.patch` (E1/E2 `mapped_evidence` shared
  with `sources._record`, E3 `cars_evidence`): lot on a witness, else default road `groundside_pavement` 10 %/2 %.
  `gap_mint.slab_role` is deleted. Caps come per face through the existing `role_cap` (no per-stage cap).

### 2.3 Unknowns and rows (generated once, in `_stage2_rewrite`, by the ONE generalised `gap_follow` generator)
- Unknowns: every piece vertex not on a stage-1 face or a pinned pad.
- Generic prefix rows on piece faces (cap, cross-fall, weld) exactly as the late derive makes them today.
- Contact rows across a stand-off: holder fixed (stage-1 airside, pinned pad, pad of record) -> today's one-term
  row against the constant; holder unknown (road ribbon, lot, other piece) -> a two-vertex cap row, TWO-WAY;
  holder a FREE group pad -> the same row marked one-way (`follows` = the piece side; existing `[design]
  one_way_rulings` lag, `law/emit.toml:1199-1260`), so a free pad is never dragged.
- Airside rim: shared nodes are stage-1 constants (04q / 10-06d apron-level weld). Nothing else is needed.
- 06d lot terrace: keep `_lot_rows` (`gap_follow.py:384`) as a `preferred_z` target at the road's level, no parts.

### 2.4 Stage-1 pads, pads of record, free pads
Pinned pads and pads of record (`model/level_pads.level_pads:46`) are constants: weld rows are hard. A free pad
more than one storey (3.0 m) from its own estimate, which K4 already declines to chase (`late.log:30`, building32),
is NOT a weld holder: its contacts are listed and flagged "pad level unwitnessed" (12-07d principle 10).

### 2.5 How the sheet is kept from dragging a road ("roads lead")
1. No level target on a default-road piece (DEM follow only); the lot terrace targets the ROAD's level.
2. Rank: every sheet head (contact rows, and the piece faces' `pavement_max_grade ceiling` /
   `road_max_grade pavement fallback`, which rank in the TAXI tier today, re-headed as `last_stage_head` does at
   `stage_one_map.py:340`) goes BELOW `roads.groundside_road ramp ceiling` and `road_cross_section` in
   `hard_conflict_ranks` (`law/emit.toml:1009-1043`; ratio 1000, `:1048`). A cut that must be falls in the sheet.
3. Seeds: the road's ramp must know every fixed level the network welds to. Add sheet-weld seeds to
   `road_ramp_targets` by generalising `airport/pad_exits.bank_seeds:247` (class cap instead of the bank slope),
   beside pad exits, bank rims and the airside stand-off. A relaxed row whose support names a ramp ceiling rather
   than two fixed holders is by §3 "joinable" and fails the bar: missing seeds diagnose themselves.

### 2.6 K4 (free-pad runs)
Iteration 1: K4 stays where it is; its unknown set widens to the pieces flush with a run ribbon, rows from the same
generator; report pieces whose rim moved > 0.05 m. Iteration 2: the runs become stage-2 rows (free pad = one-way
leader), and K4's late solve is deleted.

## 3. The lawful-step test, drivability, proof and flag record

### 3.1 One measurement
`tools/harness/drawn_roads.road_layer` (`:332`) is already one callable taking a `sample(lon, lat)`; it is read on
the patch surface by `roadstep.site_row` (`roadstep.py:79`) and on the drawn mesh by `drawn_gate.py:316`. Extend
THAT measurement (no second checker): whole airport instead of sites (an `ALL` site was already used at int625
LGAV/KATL); off-road bar lowered from 1.0 to 0.5 m (`graded_faces.off_road_steps(bar_m=)`, expose the flag);
off-road steps also read inside a face (today rim-to-rim only, `graded_faces.py`), and each step joined to its
record (§3.3) by vertex / within `REACH_M`. It runs twice, same code: on the lane's replay (patch surface, evidence
only) and at the integration drawn gate on the drawn mesh (`drawn_gate.py ICAO --tag T`, tile build with
`--pack-copy`), which is the bar. No critic reader (12-12g).

### 3.2 "Actually drivable", from evidence already in the data
| Class | Evidence | Held to |
|---|---|---|
| D1 road | mapped vehicle way (`rules.toml:110` `ribbon_highways`), apt.dat / pack road, pad road | followed end to end along its centreline |
| D2 lot | `parking_lot` on E1-E3 (11-26c) with a road contact | no step between its road contact(s) and any point of it |
| D3 connected pavement | default-road piece with a contact to D1/D2 (§2.2) | no step from that contact across it to its other drivable contacts (pad exit, apron gate, next piece) |
| U unclear -> owner flag list | connected piece with NO D1/D2 contact (pad|pad, airside only); a way tagged `access=no/private`, `covered`, `tunnel`, `layer<0` drawn on the surface; a way inside a pad of record | reported, never passed, never guessed |
| not drivable | disconnected piece; a pad face (building floor) away from its exits; faces parted by a mapped wall, drop edge, deck end | 04u / 12-12b (3) step line allowed, listed |

### 3.3 Proof, read from the solve
Generalise `constraints/pad_road_reach.pad_road_reach:78` (rise, run along the network, grade, cap, remainder
between two standing levels) from pad|road networks to the whole connected network; one utility, two callers
(the between-stage rewrite and the pad-road stage). Between the stages, two multi-source shortest-path passes
over the hard-cap graph (edge weight cap x length) from every fixed holder give each vertex a window
`[max_f(z_f - reach), min_f(z_f + reach)]`. For gradient caps with fixed nodes this is exact: the caps are feasible
iff every pair of fixed holders satisfies `|dz| <= cap-weighted shortest path`. An EMPTY window is the proof.
Record per empty set: `{holders: [ref, level] x 2, dz_m, length_m (along the network), cap, need_grade = dz/length,
shortfall_m = dz - cap x length, class (D1/D2/D3/U), at: lat, lon}`. After the solve each `hard_conflict` record
(`solve/feasibility.py:443-457`) of the groundside / sheet tiers is joined to its window record by vertex.

### 3.4 Verdict per step over 0.5 m (whole airport)
1. Parted by a published structure (bridge deck, deck end, tunnel mouth, witnessed retaining wall, drop edge):
   not a connected pair; listed with the structure.
2. Window NOT empty, or the relaxed row's support is not two fixed holders: JOINABLE = solver FAIL.
3. Empty window, D1 served by a pad, `need_grade <=` the existing vehicle limit `service = 0.20`
   (`law/emit.toml:273`): 13e release (`pad_grade_release:173`), a ramp, listed in `lifted_caps`. Not a step.
4. Empty window, D1/D2/D3 otherwise: FLAG, never passed (12-12e (2)): a bridge is needed, or an input is wrong.
5. Empty window, class U: FLAG "drivability unclear".
6. Empty window, not drivable: 04u step line (12-12b (3)), listed.
Site / airport verdict: FAIL if any (2); FLAGGED n if any (4)/(5); else PASS.

### 3.5 Flag record (sidecar key `drivable_flags`; what the owner and the critic are handed)
`{at: lat, lon; landmark (nearest runway end / named road, per the owner's site rule); way id or face refs; class;
drawn levels either side; drop_m; length_m available; cap; need_grade; holders x 2 with level and source (stage-1
face, pad of record, pinned pad, free pad estimate, patch edge, trench floor); bridge evidence: OSM `bridge`,
`layer`, `tunnel`, `covered` on the way or a crossing way (`airport/deck_signature.is_bridge_way`), layout decks
(`road_bridge_decks`, `cut_portal_mouths`, `tunnel_mouth_depths`); likely mistake: one of {bridge not modelled,
false trench / floor, pad level unwitnessed (over one storey), free pad at its shift cap, not a surface road,
patch edge short of base terrain}}`.

### 3.6 The 12-12a (c) exceptions (kept on their own list; review notes for the owner)
| Exception | Navigable road? | What the proof does to it |
|---|---|---|
| Steps inside a pad of record | Unclear: a way mapped through a building footprint is usually covered or internal | Proven trivially (two pad levels, zero length); goes to class U instead of a silent exception |
| Dead-end stubs shorter than their ramp | Yes (a driveway), but with ONE fixed holder nothing is infeasible | Exception unnecessary: a free end has no step; an end at a pad is a weld (FAIL or flag by §3.4) |
| HECA -1090 forecourt (12-10h (2); 2.27 m at 30.111374,31.392372) | Yes: a ground road under T3's raised forecourt | Stays an exception; its record should read "bridge not modelled (forecourt deck over the road)" |

## 4. Census: every place the connected network ends, releases or steps today

| Cut | Where | Neighbour's level known to the ramp? | Does law allow a step? |
|---|---|---|---|
| Gap piece: terrace knife, follow bound, knife exemption | `classify/gap_terrace.py:302`, `pipeline/late_stage.py:151`, `constraints/gap_follow.py:321-325,355-369`, `constraints/pavement_cap.py:206` | No (piece solved after the roads) | Only non-drivable, two fixed holders (12-12b (3)); this spec |
| Pad rim: road stand-off, pruned dead ends, held terrace pairs, upper-pad riser | `constraints/pad_ramp.py:38,222`, `classify/pad_road_exit.py:110,128`, `constraints/pad_frontage_gs.py:462`, `constraints/riser.py:137` | Stage-1 / record pads yes (`level_pads`); free pads only after K4 | No on a drivable path (13e steepens); riser between two pad levels is a pad interior |
| Free-pad run, "worst off its run" | `pipeline/free_pad_run.py`, `pipeline/group_pad_stage.py:274,285` | After stage 2 only | No (10-13a/e); §2.6 |
| Landing bank / collar | `airport/road_ramp.py:439`, `airport/pad_exits.py:247`, collar exclusion in `pavement_cap.py` | Yes (K2a seed) | Bank is ground, not pavement; a road crossing it: no |
| Airside stand-off / band kerb | `airport/road_ramp.py:239` (one-way ceiling), `:423`, `constraints/road_ramp.py:637,1424` | Yes (stage-1 columns) | No where a mouth exists; no mouth at a band kerb = not connected |
| Trench floor / tunnel ramp / wall release | `constraints/airside_top.py:44`, `constraints/edge_floor.py`, `planar/structure_approach.py:583-643`, `constraints/road_ramp.py:330`, `late_stage.py:60` | Partly | No: ramp (12-12d (2)) or bridge/flag. LANE `ltrenchramp`: listed, not designed here |
| Patch edge: coverage join pin and its yield | `classify/ribbon_mint.py:111`, `constraints/road_ramp.py:53` (`JOIN_RULING`), `late_stage.py:222` | DEM only at the extent | No: grade on to base terrain (12-12d (1)). LANE `lkatledge`: listed, not designed here |
| Lot: follower pass, car-lot cut, drop edges, neck release | `pipeline/lot_follow.py:120`, `pipeline/car_lot_stage.py:58,111,143`, `model/planar.py:1562`, `pipeline/neck_release.py:48` | Road level yes (follower) | No on D2 (12-12f); 06d terrace is a capped ramp, not a step |
| Deck end | `airport/deck_ends.py:35` | Yes (seed) | It is the bridge; the approach must ramp to it |
| Pin yield | `solve/pin_yield.py:162,220`, `[design] yielding_pin_rulings` | n/a | A yield is a move, not a step; a step it leaves is judged by §3.4 |
| 13e release; 20 % steep / public-road lifts | `constraints/pad_road_reach.py:173`, `airport/public_road.py:128,143` | Yes (two standing levels) | Ramp, not a step; listed in `lifted_caps` |
| Relaxed hard rows | `solve/feasibility.py:347,443` (HECA stage 2: 887 relaxed, groundside 874) | n/a | Only with a §3.3 proof; else FAIL |
| Road at a wall, wall terraces | `classify/wall_cutback.py:35`, `airport/road_ramp.py:1500,2145` | Yes with a witness | Faces parted by a witnessed wall: yes; a road THROUGH it: no |
| Stage boundary: late fixed rims | `pipeline/stage_one_map.py:156,210` | Constants | Dies for pieces (this spec); stays for pad roads / car lots |

## 5. What remains of the late stage; what is deleted

Remains: K4 (until iteration 2), pad-road cut + solve, car-lot cut + solve, group pads (G3b), the one derive.
Deleted, not gated (refuted or superseded): `gap_terrace.terrace_cut` and `step_lines` as knives; `late_stage`
`late_stations`, `cut_classification`, the gap branch of `late_cut` / `late_solve` / `_junior_faces` /
`run_last_stages`, `_say_step_lines`; `gap_follow.PartStations`, `BehindStep`, `bound_row` conflicts;
`pavement_cap.gap_parts_across_knife`; the gap half of `stage_one_map.late_followers` / `late_fixed` /
`late_rim_levels`; `gap_mint.slab_role`; `publication.gap_pieces` part records and gap `terrace_joints`; the gap
reads of `tools/v2_late_read.py` / `v2_late_site.py`; `v2_solve_replay --gap-free` arm (it becomes the default).
04u step lines that remain: §3.4 case 6 only, published from the proof, with a `lifted_caps` entry so the census
copy skips exactly those pairs.

## 6. Consumer census (readers of `is_gap_ref` / `is_late_ref` / `is_late_cell` / `gap_part_kind` / `gap_free`)

| Reader | Change |
|---|---|
| `pipeline/build.py:733`; `pipeline/stage_one_map.py:80,91,100,126` | pieces stay in the base map; `ribbon_free` unchanged |
| `pipeline/late_stage.py:107,155,167,720,728` | gap branch deleted |
| `constraints/gap_follow.py:272,286,349` | becomes the between-stage generator (§2.3) |
| `constraints/pavement_cap.py:62,129` | knife exemption deleted; pieces capped as any pavement |
| `constraints/slab_weld.py:53,59`; `constraints/pads.py:248,302,536`; `constraints/pad_fronting.py:151` | VERIFY each with a piece present in stage 2 (written for a map without pieces) |
| `classify/gap_carve.py:32,45,50`, `lot_roads.py:45`, `apt_shoulder.py:254`, `ribbon_mint.py:568`, `centreline_gaps.py:100` | none (classify-time) |
| `planar/structure_approach.py:609,628,643`, `shapes.py:272,733`, `landing.py:603`, `overlay.py:351,360,866-872`, `cell_knife.py:63,66`, `zones.py:425` | none expected: they treat late refs like base ribbons; confirm by the F2 dump diff |
| `model/planar.py:1462-1580`, `classify/roles.py:1187,1198` | `gap_part_kind` goes with the parts |
| `emit/rebake.py:47`, `emit/osm_adapter.py:280` (`late_stage` key) | followers list no longer names gap parts |
| `tools/check_grade.py:8270-8275,9609-9628,9700` | `late_stage_unknown_nodes`: gap ways no longer free; skip set = `lifted_caps` |
| `tools/harness/graded_faces.py:69`, `census_class.py:38`, `census.py:1815`, `roadstep.py`, `drawn_gate.py:309-316` | §3.1 |
| `tools/v2_solve_replay.py:2866-2876,2919-3103`, `replay_arms.py:94,156`, `prefix_twice_arm.py:76`, `pavement_admission_report.py:214,282`, `pad_edge_read.py:391`, `v2_late_read.py:128-340`, `v2_late_site.py:207` | arms and reads updated or deleted |
| Tests: `tests/auto_patch_v2/test_gap_terrace.py`, `test_gap_follow.py`, `test_late_stage.py`, `test_late_one_map.py`, `test_late_reuse2206.py`, `test_late_reuse_2b.py`, `test_road_through_gap1212.py`, `test_stage_code_closure.py`, `test_solve_late_records.py` | rewritten or deleted with the code they cover |

## 7. Size and time (estimates, not measured)

int625/HECA stage 2: 53,866 unknowns / 204,889 rows / 709,010 hard rows, 52.99 s (`base.log:506-507`, `:214`).
Pieces add about 6,000-6,700 unknowns (6,017 follower vertices + up to 708 rim nodes, `late.log:281`), +11-12 %,
and about 79,000 hard rows (`late.log:283`), +11 %: stage 2 +6 to +8 s; window passes < 1 s (two Dijkstra runs
over about 45,000 vertices). Removed: gap cut (1.1 s) and the gap-stage solve. Expected net: inside the remaining
+3 % of the HECA auto-patch baseline (1,881 s per the architecture spec, so about 56 s). Risk: the one-way lag is
already not settled at int625 (3,383 of 51,913 rows over 0.01 m, worst 0.4939 m); free-pad weld rows add to it.
More than +5 % in total is a STOP for the owner; no extra time is asked for now.

## 8. Falsification before any HECA solve, then bars

Offline scout read (scratch, on `int625/HECA/HECA.graded.json`; ring-edge cap graph, pads and airside fixed at
their int625 levels, 2.0 m contact links): of the 75 off-road steps, 15 have an empty window nearby (27 with
full-face links); 48-60 are JOINABLE. Joining everything needs 247 of 29,270 road vertices to move > 1 m (114 up,
133 down), 62 over 3 m (max +8.06 / -4.16 m), chiefly at free pads: building146 (57 up), building32 (54 down, the
pad K4 does not chase), building14, building101, building112. Only 8 are forced by building5.

| Check (no HECA solve) | STOP |
|---|---|
| F1 promote the window read to the utility (§3.3) and run it on the int625 HECA capture | road vertices forced > 3.0 m by a pad over one storey from its estimate > 0 after §2.4 is applied; or road vertices forced > 1 m at pads of record > 20 |
| F2 constraints-only dump with pieces in the base map | stage 1 not 15,725 unknowns / 71,129 rows / 347,689 hard rows; any non-piece row differs outside contact rows |
| F3 windows between the stages | empty-window groups on D1 faces not reducible to trench / patch-edge / -1090 sites: name them before solving |
| F4 twins: two fixed levels 20 m apart, dz 1 m (joins, no relaxed row) and dz 3 m (empty window, cut in the sheet, road unmoved); free pad not moved by a piece | any twin fails |
| F5 first replay (`tools/v2_solve_replay.py --capture HECA`, `--replay --from classify`) | stage-2 relaxed > 1,463 (887 + 576); any relaxed road-tier row with a non-empty window; lag worst > 0.55 m; stage 2 > 65 s |

Bars (12-07d template), HECA against int625/HECA `rs.txt`: (1) the 15 sites (14 of `lgfr7/sites.txt` + B125): road
verdict no worse, max road step not above int625 + 0.05 m; (2) off-road steps > 1 m at those sites: <= 75 unique
(118 instances), reported by pair class; (3) joinable = 0 whole-airport; (4) every remaining step named or flagged
(§3.4), flags listed with records; (5) stage-1 identity; (6) free pads moved > 0.5 m and road vertices moved > 3.0 m
listed, with holder; (7) relaxed rows by head against 887 / 576; (8) HECA time <= +5 %. Other airports, replay only:
LGAV and KATL against int625 `ALL` (road runs over the bar 25 / 13; off-road > 1 m 1 / 47), PHNL, KPHX: stage-1
identity, counts not above control, joinable = 0. Drawn-gate sites for the integration: the 15 HECA sites, LGAV s1,
s2, KATL TermF, W986 (the last two lanes' sites are theirs to pass).

## 9. Iterations (at most two)

I1: `pipeline/stage_one_map.py`, `pipeline/build.py` (`_stage2_rewrite`), `constraints/gap_follow.py`,
`constraints/pad_road_reach.py` (network windows), `classify/lot_evidence.py` + `classify/gap_mint.py` +
`classify/roles.py` + `classify/sources.py` (class half of the M8 patch), `law/emit.toml` (sheet ranks),
`pipeline/publication.py` (`drivable_flags`, step lines from proofs), `pipeline/late_stage.py` + `classify/gap_terrace.py`
+ `constraints/pavement_cap.py` (deletions), `pipeline/free_pad_run.py` (§2.6 I1), `tools/harness/drawn_roads.py`,
`roadstep.py`, `graded_faces.py`, `drawn_gate.py`, `tools/check_grade.py`, `tools/v2_solve_replay.py`, tests of §6.
I2 (only if bars 3 or 4 miss): sheet-weld seeds in `airport/pad_exits.py` / `airport/road_ramp.py`; K4 runs as
stage-2 rows; 13e for runs between two fixed levels through a piece.
New public symbols expected: `lot_evidence.class_gap_pieces`, `mapped_evidence`, one network-window function in
`pad_road_reach`, `publication.drivable_flags`. Ratchets: `../tools/ratchets.py` (dupes, unused, layers).

## 10. Owner questions (yes/no)

1. Pad shift: 10-13d left the 0.5 m working cap "to confirm". Keep 0.5 m, and flag a drivable weld that needs more
   (rather than moving the pad further)? Recommendation: YES.
2. May "dead-end stubs" be withdrawn from the 12-12a (c) exception list, and "inside a pad of record" move to the
   unclear flag list (§3.6)? Recommendation: YES. -1090 stays an exception.
Not asked (settled): non-road pavement (12-12f); who reads the measurement (12-12g); roads moved by the weld
(12-12c/d, bounded by 12-07d principle 10).

## 11. Not verified

No replay, build or test was run. The two-way reading (§0). That the L1 relaxation lands as a clean cut line in the
sheet. All of §7. How a free group's pad level is addressed as a stage-2 column (`constraints/group_seat.py:106,
511,744` read only in part). `constraints/pads.py`, `pad_fronting.py`, `slab_weld.py`, `lot_follow.py` with pieces in
the base map. Whether any tool matches the literal ", last stage". The offline read is a scratch script with coarse
classes (every `building` face fixed, int625 levels), not the engine's graph. `service = 0.20` as the release ceiling is
my choice of an existing law number. PHNL / KPHX captures, `lgfr7/ctl`, `lgfr9/ctlx` not opened; `frames.py list`
not run. The 1,881 s baseline and "+2 % spent" are taken from the architecture spec and the brief. Lanes
`lkatledge` and `ltrenchramp` were not read. OSM `access` / `covered` tags may not be carried in the evidence today.

## 12. Master decisions (2026-12-12)

- The two-way reading of §0 is confirmed: 12-12c ("like airside, every connected piece solved") with road rows ranked above sheet rows.
- §10 Q1: keep the 0.5 m pad shift cap (existing law); flag what needs more. §10 Q2: to the owner; until answered, report both classes on the flag list and do not count them as passes.
- Added bar: OMDB `road_cross_section` rose 337 → 847 from 448417d0b to bb4f8ccdb (frames int625/OMDBctl, int625/OMDB). Trace the cause; no airport's count may rise with this change.

### Round 1 result (lane lallpave, 2026-12-12): STOPPED at F1, nothing built

46 to 119 road vertices forced > 1 m at pads of record (bar 20), worst 13.4 m: building5 (T3) is one flat pad at 101.60 and its landside ground is 86 to 98 m. Code `network_windows` on branch lallpave 6b5e6355a. OMDB `road_cross_section` rise: pad-road last stage, roads cutting through building11's landing banks, one side held at the bank rim; likely 68680fb0f (not confirmed by a revert).

**Directions 1 and the last sentence of 2 below are OVERRULED by the owner, RULINGS 2026-12-12i: a flat pack object lifts the terrain however much; only an object that models the terrain keeps it.**

Master's direction for the review (application of 12-07d principle 10 and 12-11c (2)):
1. A contact welds only where the pad stands within one storey (3.0 m, the existing number) of the ground at THAT contact, pads of record and free pads alike. Beyond it the pavement meets the building's lower storey: it keeps the terrain, the building's side is the wall, listed, not a drivable path into the pad.
2. Where it welds, the roads lifting or lowering as far as needed within grade is what the owner asked for (12-11c (2), 12-12a): the count bar of F1 ("more than 20 vertices > 1 m") is withdrawn; the moved roads are listed instead. A road is never moved more than one storey by a pavement contact.
3. §2.4's test must use evidence known between the stages.
