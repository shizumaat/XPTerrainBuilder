# Beta 12 seating core rewrite: implementation spec (V0 + G1-G4, one release)

Scout lspecg (Fable, OWNER-APPROVED-FABLE (b) new architecture), 2026-12-07, read-only. Committed by the master from the scout's report. Nothing was built, replayed or edited. Code read at `origin/claude/frosty-blackwell-5a0407` f87f5e39e (= main 125715669 + RULINGS 12-07a..c) and at parked heads `la2` 801a04663, `lb2s2d` 02ae91855, `project-thread-uw60z9` (code 0b7e41c65). `S/` = `Ortho4XP/src/auto_patch_v2/`. Line numbers name the branch read; after R0 they shift, so briefs cite `file:function`. Unverified items: section 10.

Law: RULINGS 2026-12-02a, 12-03b/d/e, 12-04a..l, 12-05a..g, 12-07a/b/c/d; owner 12-05T14:16-14:31Z (one release, no stopgap, airside solve unchanged, the solved height is final, the object stage decides nothing). Bars: audit R7.3 as adopted by 12-07a (1).

## 0. Three findings that change the plan

1. **Main does not hold the group view.** Beta 9/10 shipped "on the 1.0.607 base" (8037a8351: "grouping code parked"). `S/airport/footprint_view.py`, `group_anchor.py`, `written_group.py`, `soft_join.py` and plan fields `footprint_groups` / `group_seats` exist only on `claude/project-thread-uw60z9` and the parked branches. merge-base HEAD/lb2s2d = 7dca446f5; branches 91+ commits ahead, main 35 ahead. The rewrite starts with a base round (R0).
   - Dry merge of main with `uw60z9`, `la2` or `lb2s2d`: same 5 conflict files each time: `Ortho4XP/docs/RULINGS.md`, `S/airport/own_ground_coarsen.py`, `S/airport/placement_plan.py`, `S/pipeline/stage_code.py`, `Ortho4XP/tests/auto_patch_v2/test_gap_apron.py` (+ `docs/frames.jsonl` for lb2s2d). `la2` x `lb2s2d` merges clean.
   - `claude/lb1` is not built on `la2` (merge-base b0341959e): object half (la1 -> la2) and patch half (lb1 -> lb2b -> lb2s2 -> lb2s2b -> lb2s2c -> lb2s2d) are two linear chains.
2. **V0 (lane lscore) is written on main**, where the rebake plan has no `footprint_groups`. File `Ortho4XP/tools/harness/drawn_observer.py` (not `tools/seat_bars.py`, which exists only on lb2s2b+). Lines: `O1_rigidity`, `O2_airside_flush`, `O3_contact_on_pad`, `O6_foot_residual`, `unenforced`, `seat_disagreement`; `NOT_MEASURED`: `O1_connector_end`, `O4_steps_off_wall`, `O5_post_bottoms`, `O7_ground_through_floor`, `O8_apron_near_pads`, `O9_roof_levels`. Group key falls back to the footprint unit when the plan has no view groups; `moved()` joins control and arm by key, else by place within 30 m, so cards on main and on R0 are comparable. Each `NOT_MEASURED` line turns on in the round that publishes its data (section 6).
3. **The object explosion is built into the write encoding, not into grouping.** `S/model/placement.py` law: X-Plane puts an object's origin on the terrain under its anchor, so every seat is baked into a new `.obj` per body (`placement_file.baked_name`, `_cut_and_file`); stage 5 (`group_anchor.reanchor`, uw60z9) keeps pristine y but still rewrites each file for its x/z offset. One definition per written body: KMCI 442 placements -> 4,684 files (#2390), MMUN 44,953 (#2382). The writer already has a row encoding needing no file: `Body.msl_z` -> `OBJECT_MSL` (`dsf_write._body_row`, #1903) and `MslSeat` (09-13bw). G4 uses it (section 5).

## 1. Target flow

| Step | Where | Decides |
|---|---|---|
| Pack stage | `S/pipeline/build.py:pack_stage` | Group record + contact map (G1). Nothing else derives groups, classes, contacts or levels. |
| Classify / planar | `S/classify/evidence.py`, `S/planar/` | Pad geometry from the record's levels on the group's footprint (G3); airside-fronting outlines as today. |
| Stage 1 | unchanged | Airside, held datums (`constraints/no_step.hold_interval`, `constraints/platform.hold_sets`). G2c adds only datum ties between held blocks of one group. |
| Between stages | `pipeline/build.py:_stage2_rewrite` -> `constraints/group_seat.group_seat_rewrite` | Every non-excepted group's zero (G2); pads pinned at z0 + y_k; groundside groups one free height. |
| Stage 2 | unchanged solver | Roads, lots, ground to the pads; free groups settle. |
| Emit | `pipeline/emit_stage.py` | `RebakePlan.groups` with every seat filled; perimeters read the published zero. |
| Raster / mesh | `auto_patch/terrain_cut_stage.py`, unchanged | Reads perimeters and cut records as today (G5 out of this release). |
| Object stage | `auto_patch/object_stage.rebake_after_mesh` -> `S/airport/placement_plan.build_splits` | Writes. Rigid groups: row at z0 + authored offset, no mesh read. Excepted classes keep their class seat. |
| Verify | `tools/harness/drawn_observer.py` | Scorecard on replay (lane) and on drawn mesh + written pack (integration). |

## 2. G1: the group record and the one contact map

### 2.1 Record

New data module `S/model/group_record.py` (no numpy, no I/O; JSON round-trip like `model/rebake.py`) and builder `S/airport/group_record.py`. One `GroupRecord` per footprint-view group after connector parting:

| Field | Content | Source today (folded in) |
|---|---|---|
| `gid`, `pids`, `rows` | group id (pid of first part), part ids, placement row ids | `footprint_view.view`, `plan_groups`, `cut_groups` |
| `cls` | `building` \| `long_connector` \| `free_line` \| `soft` \| `pit` \| `shell` \| `bridge` \| `isolated` | `group_routing.seat_plan` (lb1), `one_zero.CLASSES` + `placement_plan._own_class` (la1), `connector_track.judge` (la1), `footprint_connector`, `soft_group`, `isolated_seat` admission |
| `members` | per row: relation `rigid` \| `rides:<gid>` \| `connects:<gidA>,<gidB>` \| `bends` \| `inside`; `strength` `exact` (one file, or MSL-authored row) \| `assumed` (separately placed on-ground row); `offset_m` (authored height of the row's y = 0 over the group datum; `Member.zero_y`, authored AGL lift) | `Member.zero_y`, `authored_landing.body_lift`, `one_zero.own_group_carriers` |
| `adapted_pids` | parts that adapt per part (12-04k (1)) | `group_routing._adapted_pids` |
| `map_keys` | keys of the group's underside + water maps (maps stay in partition cache `.under4`; not serialised) | `underside_levels.map_groups` |
| `levels` | per level: `kind` root \| lower \| upper, `y` (from root), `area_m2`, `pieces`, footprint ring(s), `lift`, `standing`, `inside`, `witness` (`none` \| `terrain` \| `pavement` \| `airside` \| `connector`), `accepted`, `why` | `underside_levels.pad_read` / `pad_levels` / `water_law` (lb2s2d), `ground_line` (12-04i) |
| `perimeter` | stretches: `(stations, y_bottom, faces: airside\|pavement\|ground, length_m, lat, lon)` | `unit_perimeter._interval` stations; `unit_underside._near_airside` |
| `door_line` | `{y, length_m, stations, spread_m}`: modal authored bottom of airside-facing stretches, or absent | new (replaces three readers, 3.1) |
| `ends` | for `long_connector`: the two groups joined, each end's `(lat, lon, y)`, plan length, slope cap key | `connector_track.judge` verdicts, `deck_profile` |
| `seat` | filled at G2: `z0`, `source`, `witnesses`, `multi`, `conflict`, `pads` (`[[face, ref, y_k]]`), `feet` | `group_seat.GroupSeat` / `_record` |

Saved as `RebakePlan.groups` beside `footprint_groups` (lb2s2d `model/rebake.py:462`), in `o4_v2_rebake_<ICAO>.json`; in memory `Airport.groups`. `group_seats` stays as a derived view for one release so `drawn_observer` and `seat_feet_census --rigidity` keep reading it; nothing in the engine reads it after G4.

### 2.2 Where built

`pipeline/build.py:pack_stage`, after the view, clusters and `attach_undersides` (lb2s2d :346-382), in order: view groups -> connector verdicts (12-04g/h) -> classes -> maps and water layers -> levels (reader) -> perimeter and door line -> record. Cached with the partition (`partition_cache.companion`, the `unit_underside` discipline).

One "touching" value: 0.1 m, or 1.0 m for walls, roofs and decks (12-07a (6)). The record builder is the only reader of a link gap; `group_seat.TOUCH_M` 1.0, `footprint_touch_m` 0.5 as a grouping value, `rigid_reach_m`, `piece_reach_m`, `post_bridge_gap_m` stop deciding membership (law keys stay only where a non-grouping reader remains; lane lists readers with `tools/blast.py --find`).

### 2.3 The contact map and the level reader

Contact map = S2c/S2d water layers (`S/geom/water_line.py`: `under`, `edge`, `wtread`, `ubase`, `stand`; every static solid part, no feet gate) on the cluster grid, stacked per group (`underside_levels._stacked`). Old `foot`/`tread` layers stay only for the perimeter interval (`unit_perimeter._interval`) until G5.

Reader = spec `one-seat-s2d-20261205.md` sections 3-7 as written (pieces, lift, lower = resting piece more than `floor_split_m` below the root, upper = E1-E5 per PIECE), with 12-07a applied:
- 12-07a (3): E2 stays per piece ("nothing beneath" over the whole piece). The two twins S2d section 10 marked "flip" are flipped.
- 12-07a (5): a bare raised slab is a roof (E4 stands).
- 12-07a (2)/(3) witness: every lower or upper level whose ground move is a storey or more needs a witness (3.4); an upper level always needs one.
- The two shares (standing 5 %, inside 50 %) go into `law/structures.toml` marked provisional (audit R7 principle 19); the census lists every piece within a factor of two of either.
- One minimum floor area (12-07a (6)): new key `[building_pad] level_min_m2`, initial 50 (12-04a (3)); R1's census prints the area histogram of accepted/rejected pieces at all 23 captures so the master records the measured value. `LEVEL_MIN_M2`, `MANY_MIN_M2`, `LEVEL_CELLS_MIN`, `ROOT_CELLS_MIN`, `LEVEL_DZ`, `_NARROW_M`, `FEET_M`, `SAME_M`, `MULTI_MIN`, `READ_MAX` move from module constants into the law table in the same round (audit R8).

### 2.4 Parked branches: take, adapt, drop

| Branch (head) | Verdict | What |
|---|---|---|
| `uw60z9` code 0b7e41c65 (grouping stages 0-5, 12-03b/d/e fixes) | **Take whole** (R0) | `footprint_view.py`, stage 3 bodies (`placement_family.bodies_of_plan`), stage 4 clusters (`plan_clusters`: one cluster per view group and ground floor), `free_line`, `soft_group`, `floor_split`. `group_anchor.py`, `written_group.py` come with it and are deleted in G4. |
| `la1` 98b730471 | **Take** `connector_track.py` (12-04g/h), `footprint_connector` changes, `seat_feet_census --rigidity` classes, `one_zero.tagged` class markers. **Adapt** `one_zero.py`: keep `published`, `keyed`, `own_group_carriers`; `_own_class` moves into the record's `cls`. |
| `la2` 801a04663 | **Take** (-502 lines of dead holds). **Drop in G4**: `one_zero.reduced`, `median_ground`, `first_seat`, `seats`, `standing_roots`, `solo_keys`. |
| `lb1` 230b7c00a | **Take** `constraints/group_seat.py` (`seat_groups`, `_conflict`, `warnings_of`, `pin_pads`, `FREE`, `published`). **Adapt**: seat source 1 becomes the door line; publication no longer filtered to `enforced`. **Drop**: `constraints/group_floor.py` (110), `group_pads._provenance` plurality ownership (G3), `airport/group_routing.py` (146; content becomes record `cls` / `adapted_pids`). |
| `lb2b` 0cb39cd8a | **Take**: `planar/low_slices.py` (`slice_pads`, `level_cut` use, `#strip` risers), `underside_levels` contacts and `ground_line`, `check_grade` same-unit exemption (12-04j/l). `flat_levels` replaced by the S2d reader once R1's S0 passes. |
| `lb2s2` ad1d3fdfe | **Take** (9 lower-level writers removed, -3,771). |
| `lb2s2b` 6afc967c4 | **Take** `_free_cells` / `_beyond` (12-05a (1)) and `tools/seat_bars.py`; in G3 `_free_cells`' nearest-root-pad join is replaced by the group's own root pad. |
| `lb2s2c` 0ede515e3 | **Take** `geom/water_line.py` and `underside_census.py water_lines`. **Drop** `_Sweep`, `_carry`, `_rim_of`, `roofs`, `_gap` (already removed on lb2s2d). |
| `lb2s2d` 02ae91855 (WIP) | **Take as the reader's base**: `pad_read`, `pad_levels`, `water_law`, `_Ground`, `_Upper`, `ubase`, census `--water`, 18 twins. R1 finishes its S0 (6/8 witnesses exact when paused: PHLI +4.01 vs +4.09, LDSP root). |
| `lb2` c6bb58f11 | **Drop** (superseded by lb2b). |

### 2.5 Consumer census for the group record (RULINGS 2026-08-30l)

| Reader | Reads | Replaces |
|---|---|---|
| `planar/cluster.clusters` / `placement_family.plan_clusters` | `gid`, `cls`, cut connectors | its own `connector_verdicts`, `_deck_pids` |
| `classify/evidence.cluster_pad_pieces` (G3) | `levels[].ring`, `accepted` | cluster ring union, floor split |
| `planar/low_slices.slice_pads` | `levels` (lower), owner gid | `flat_levels`, owner by cell plurality |
| `constraints/group_seat.seat_groups` | `door_line`, `levels`, `cls`, `perimeter` | `group_floor`, `group_routing.seat_plan`, `group_pads.owned_pads` provenance |
| `constraints/platform.datum_groups` (G2c) | held pads per gid, `door_line` per stretch | none (new tie) |
| new `constraints/group_couple.py` (G2b) | `ends` | none |
| `airport/unit_perimeter.perimeters` | `seat.z0` | `_zero`, `_no_pad_zero`, `_seated_elsewhere`, `underside_admission` |
| `pipeline/emit_stage` | whole record -> plan | `group_seat.published` |
| `airport/placement_plan.build_splits` -> new `airport/group_write.py` (G4) | `seat.z0`, `members[].offset_m`, `cls`, relations | `one_zero`, `open_frame_seat.root_zeros`, `airside_group_seat`, `footprint_unit.plan_unit_datums`, the chain |
| `airport/deck_profile.warp_decks`, `line_bend.bend_lines` | `ends`, the two seats | `touch_table["connectors"]` |
| `tools/harness/drawn_observer.py` | `groups`, `ends` (-> `O1_connector_end`), `levels` (-> O9, O5, O7) | its unit fallback |
| `tools/seat_feet_census.py --rigidity`, `tools/underside_census.py`, `tools/seat_bars.py` | `cls`, `levels` | their own class regexes on anchor reasons |

Heightfield emittability: no new region kind. Level pads use the existing lower-level kind (`low_level.LOW_KIND`, refs `<root>/p<k>`, `#strip`), already emitted on lb2b.

## 3. G2: every non-excepted group's zero before the mesh

All in `constraints/group_seat.py` unless named. Excepted classes (`long_connector`, `free_line`, `soft`, `pit`, `shell`, `bridge`, `isolated`) take no group zero (12-04a (5)/(6), 12-04c/d, 12-03d, 12-04b (3)); counted per class.

### 3.1 The door-line read (12-07a (4); replaces three readers)

- Airside-facing stretch: perimeter stations within the touching value of rolled-on airside pavement the taxi network reaches (`unit_underside._routed_pavement`, the one airside definition).
- `door_line.y` = mode, by stretch length, of the stations' authored bottom (`min(under, edge)`), binned at the level tolerance. `spread_m` = p5..p95 in the modal bin.
- Seat: `z0 = A - door_line.y`, `A` = median of stage 1's solved airside level at the modal stations (held pad: its datum `D`; `_held` stays as the reader of `D`). Source `airside`.
- LDSP class: airside wall bottoms at +2.97 give `z0 = A - 2.97`; 12-04i applies only when the group has no airside-facing stretch.
- Deleted by this: `group_floor.share_floors` / `group_floors` (23b stand-proximity floor), object stage's `airside_group_seat.airside_zeros` and `geom/foot_planes.floor_plane` as a seat, `underside_seat`'s `t`. `airside_group_seat.storey_m`, `stands_of` stay if another reader needs them (lane checks).
- Regression witness: 10-23b ruled on KMCI (the curb-plane zero 310.70 with the stand-side wall plane at y -5.8 standing at the apron's 304.89; the y -1.0/-1.1 plane is the concourse FLOOR level at 309.7, not an apron-touching wall; corrected by review `beta12-r2-review-20261207.md` §2). R2's S0 prints, per airside group at all 23 captures, door line vs today's floor zero; any group differing by more than 0.5 m listed with lat/lon before the switch. KMCI g16634 / g30217 and LFPG Terminal 2 must not move by a storey.

### 3.2 Seat order (12-04b (2); 12-05f (1))

1. `airside`: door line (3.1). The largest airside-facing stretch by length seats the group.
2. `groundside`: the group touches groundside pavement (a road/lot face shares a vertex with one of its pads, or its perimeter has a `pavement` stretch). Pads are one rigid set with ONE free height in stage 2 (`FREE`, `pin_pads`' datum-vertex ties, as lb1); roads' weld and ramp rows pull it; `z0` read off the solved surface (`published`'s `datum` path).
3. `ground`: `z0 = median(ground - y)` over the root level's contact cells on the DEM (`_seat_of`'s last branch).
4. Off-patch groups (no planar face under them): rule 3 on the tile DEM the pack stage holds; published with `pads: []`. `unit_perimeter` grades around them as today, reading this zero.

A pit or basement is a lower level, never the root (12-05f (1)); the root is the seat's own read (S2d step C).

### 3.3 Publication and agreement

- Every seated group is published, held-only groups included. The b1b R5 filter (`enforced`) is removed: after G4 nothing reads the mesh for a rigid group, so there is no second reading to disagree with (lb1b bar 4's 0.15-0.73 m was `D - y_k` against the object stage's own feet read).
- Counters on every build (review 7.4): groups by class; seated by source; `unseated` (non-excepted groups with no zero: bar 0); `conflicts`; `multi`; `unwitnessed levels`.
- `seat_disagreement` becomes structurally 0 for rigid groups; stays as a tripwire.

### 3.4 Witness rules (12-07a (2)/(3))

Evaluated in the record builder with a pre-solve estimate `z0*` (rule 3's median for ground/groundside groups; airside groups: DEM under the modal door stations minus `door_line.y`), per level:
- move = `|z0* + y_k - median(DEM over the level's footprint)|`.
- Root level: accepted.
- Lower level with move under one storey (`low_level_min_step_m` 3.0, the one storey key): accepted on the model alone.
- Lower level with move of a storey or more, and every upper level: accepted only with one witness: `terrain` (DEM median along the level's outward perimeter within 0.5 m of `z0* + y_k`), `pavement` (a groundside road/lot face meets the level's outline), `airside` (the level has an airside-facing stretch), or `connector` (a `long_connector` end lands on the level from a group seated within 0.5 m of it).
- Not accepted: no pad minted for that level (ground left as is), the group stays rigid at its zero, level listed with lat/lon, y, area and move (`unwitnessed`) = "the pack stays as authored and the site is listed".
- Between the stages the test is re-run on the real `z0`; a flipped verdict is reported (`witness_flip`), not acted on. R1's census lists levels within 0.5 m of the storey threshold.
- STOP conditions from S2d section 9: any upper level with an airside face; any accepted upper level besides the PHLI terrace without a picture.

### 3.5 Connector coupling (12-04c; new `constraints/group_couple.py`)

For each `long_connector` record with ends on groups A and B: `|(zA + yA) - (zB + yB)| <= cap * L` (`cap` = the deck warp slope law key `deck_profile` reads; `L` = plan length), as two `Linear` rows (`group_seat._two_sided`'s shape):
- both groups free: both zeros are unknowns in stage 2;
- one fixed (airside or ground pin): bounds the free one;
- both fixed and violated: no row; listed `connector_gap` with both ends' lat/lon (scorecard `O1_connector_end` fails there).
Enclosed skybridges and the 12 pieces of 12-04h stay rigid members (class from the record, never by name).

### 3.6 Second airside contact (12-07a (7), 12-04e)

- Other airside-facing stretches at a different authored bottom become `multi` contacts: the apron there should stand at `z0 + y_2`.
- G2c: `constraints/platform.datum_groups` / `datum_group_rows` (lb2s2d :1005 / :1032) extended so the held blocks of ONE group are tied at their door-line difference in stage 1, only where the tie moves the apron by 0.5 m or less against stage 1 without the tie and adds no new airside violation (R7.2). A constraint row in the existing pavement solve, not a solver change.
- Otherwise the contact is listed; more than a storey apart and unreachable within grade is the 12-04e warning (`_conflict`, `warnings_of`, already on lb1; the app-side event path verified end to end in this round, audit R4 row 12). (Section 9 Q2: under a storey and unreachable.)

## 4. G3: pads from group levels on group footprints

Highest risk (review 7.1: 09-14 pad-cluster rounds moved 13,637 airside vertices). Staged; each stage its own replay round with its own miss count (12-07a (8)).

### 4.1 Rule

- A pad exists for each accepted level of each seated group, on that level's own footprint (12-05a (1), 12-03e), at `z0 + y_k`, flat, hard in stage 2.
- **Mitigation: an airside-fronting pad keeps today's outline.** A pad piece whose outline comes within `pad_frontage_m` of the airside union (`cluster_pad.airside_union`) is minted exactly as `classify/evidence.cluster_pad_pieces` mints it today (cluster ring union, corrections (a)/(b)); only its level comes from the record. New footprint pads keep `pad_frontage_m` off the airside and off retaining-wall shade (`low_slices._beyond`'s rule).
- Steps between a group's own levels sit inside the object (`#strip` riser, 12-04f), exempt in the census (12-04j/l).
- Sloped base (11-19o): a pad whose outline stays keeps today's `geom/pad_base_slope.py` path. A NEW footprint pad whose root piece is sloped gets no pad and is listed "sloped level, not handled (11-19o)" (planes are step P, after this release).
- A group whose root contact area is under `level_min_m2` gets no pad (12-04b (3)).

### 4.2 Stages

- **G3a, census only** (`tools/underside_census.py pads` mode): per airport, the pads the new mint would make vs today's: count, area, groups with no pad today that gain one, overlap with airside (must be 0), overlap between groups' pads, expected planar vertex growth, pieces under 50 m2. STOP if any new pad touches the airside union or vertex growth exceeds 10 % at any capture.
- **G3b, pads for groups that have none today** (in-patch, off the airside): `group_pad_pieces(airport, law)` beside `cluster_pad_pieces`, same `(piece id, cluster, polygon)` shape; lower levels through `low_slices.slice_pads`. Existing pads untouched.
- **G3c, existing non-airside pads re-minted on footprints**; delete `group_pads._provenance` and the classify-cluster mint for non-airside pads; `_free_cells`' nearest-root join goes.

### 4.3 Consumer census: every pass reading the building-pad population

To be re-verified by the G3a lane with `tools/blast.py --find` (from module reads, not a traced closure):

| Pass | Reads pads for | Effect of a new/moved pad |
|---|---|---|
| `classify/evidence._pads`, `_drop_skirted` | region minting, min area | new pieces enter the same gates |
| `planar/platform`, `planar/overlay`, `planar/low_slices` | faces, slices, risers | more faces; riser strips |
| `constraints/pads.py` (flat, 1 % ceiling, frontage fit) | pad plane | group pads: level = z0 + y_k, frontage fit only for airside-fronting |
| `constraints/cluster_pad.py` (`_face_map`, `plane_groups`, `cluster_offsets`, `pad_cluster_mismatch`) | pad <-> cluster | identity once cluster = group; mismatch rows must not rise |
| `constraints/platform.hold_sets`, `landing_rows`, `no_step.hold_interval` | held blocks | unchanged outlines for airside-fronting pads -> unchanged holds (bar) |
| `constraints/shell_datum`, `pad_sunk_level`, `foot_rows`, `pad_relief`, `door_pad` | special levels | merged into levels per review 4.2; `door_pad` kept |
| `constraints/road_ramp`, pad-road late stage | roads to pads | more welds; road caps reported (groundside, not gated) |
| `constraints/group_seat.pin_pads` | pins | pins every level |
| `emit` graded roles, `verify/steps.py`, `tools/check_grade.py` same-unit exemption | roles, steps | exempt same-unit steps counted |
| `airport/unit_perimeter` (`underside_seat._unit_pad`), `terrain_cut_stage.perimeter_records` | `D` under a unit | reads `seat.z0` instead (G2) |
| object stage: `pad_block_seat.pad_levels`, `footprint_unit.plan_unit_datums`, `anchor_rule` building class | pad under a body | deleted or reduced to class tagging in G4 |
| `drawn_observer` `O3_contact_on_pad` | pad faces | the bar this step is judged by |

## 5. G4: the object stage writes

### 5.1 Rule

For a group with `cls = building` the writer reads `seat.z0` and `members[].offset_m` and nothing else: no mesh sample, no pad read, no vote, no pass after it. Excepted classes keep their class code (`deck_profile.warp_decks`, `line_bend.bend_lines`, `isolated_seat`, bridge family, pits/portals/shells, soft groups, row seats for gantry/centreline/facade/.agp).

New module `S/airport/group_write.py` (`write_groups(plan, records, dump) -> (kept_rows, splits, counts)`), called first in `placement_plan.build_splits`; bodies it takes never reach `_seat_chain` or the passes over final bodies.

### 5.2 Encoding: the seat goes on the row, the authored file is reused

- A placement wholly inside ONE rigid group is not cut and not rewritten. Its row keeps the authored definition, lat, lon and heading and is written `OBJECT_MSL` at `z0 + offset_m` (existing `Body.msl_z` / `MslSeat` path in `dsf_write._body_row`).
- Rigidity exact by construction (every on-ground member gets the same number), no mesh needed, identical in both tiles of a tile-edge group (#2129 class, for the seat).
- 12-03b: an authored file carrying a seat-owned directive (`obj8_split.SEAT_OWNED_DIRECTIVES`, e.g. `TILTED`) is rewritten ONCE per resource with the directive stripped (reason `seat_directive`), not once per placement.
- Row height quantum: DSF object pool `HEIGHTS` quantum (`dsf_write._heights_reconciled`: 0.03125-0.0625 observed; a 1.0 path in DSFTool #181). The writer verifies the re-dumped quantum is 0.0625 or finer and fails the write otherwise (error <= 0.031 m, inside the 0.05 m bar). Mesh vertical step is 0.012 m for tiles under 770 m relief (`O4_DSF_Utils.py:1127-1139`).

### 5.3 When a file may be cut (only reasons; each recorded on the `Split`)

| Reason | Rule | Ruling |
|---|---|---|
| `multi_group` | one placement holds parts of more than one group: one body per (placement x group), file with pristine y, reused across every placement of the same resource with the same partition | 12-02a |
| `excepted_part` | a `long_connector`, bent line, pit/shell part, or soft part inside the placement: that part leaves; the rest stays one body | 12-04c/d, 12-04k (1), 12-03d |
| `warp` / `bend` | the connector or line itself (geometry changes) | 11-17t, 12-01g |
| `terrain_differs` | lone small objects (`isolated`) or soft pieces of one placement: one file per set whose own-ground zeros agree within 0.5 m and lie within `coarsen_reach_m` (`own_ground_coarsen.walk`, extended from free lines to every non-rigid piece) | 12-04b (3), 12-03d, #2390 |
| `seat_directive` | 5.2 | 12-03b |

A rigid group is never cut for any other reason. `placement_file.baked_name` stops baking a seat into a rigid body's name.

### 5.4 The 12-07b counter

Per pack, in the placement plan JSON, build log and scorecard: `object_defs = {authored, written, reused, cut: {reason: n}, rows}` plus listed cuts (resource, reason, bodies, lat/lon of first placement).
- Lane bar (dry run): `written <= authored + sum(cut)` with every cut carrying one of the five reasons; `terrain_differs` cuts list their measured spread.
- Integration gate: `written` not above the last accepted build at every gated airport; at KMCI and MMUN `written / authored` reported against 4,854 / 612 (KMCI 1.0.611) and 44,953 (MMUN 1.0.608). Expected KMCI: of the order of the authored 612 plus `multi_group` bodies; the lane reports the real number, no threshold tuned.

### 5.5 Deletion list (sizes on `la2`)

Bypassed by `group_write`, then deleted where `tools/ratchets.py unused` shows no reader. Before deleting a pass the lane prints how many NON-rigid bodies still reach it at the 23 captures (expected 0 except where noted).

| Module / function | Lines | Fate |
|---|---|---|
| `placement_plan.build_splits`: `_seat_chain`, `_group_zero` call, `_weld_own_ground` for grouped bodies, `_rigid`, `_rigid_keys`, `kept_in_written_groups` block | part of 1,880 | removed |
| `touch_seat.py` (`seat_touching`, `_seat`, stack moves) | 499 | delete |
| `split_bar.py` (`keep_whole`) | 293 | delete |
| `placement_seat_tilt.py` (`seat_tilt`, `frame_tilts`, `shared_frames`), `tilt_float.py` | 678 + 170 | delete for groups; keep only what `isolated_seat` or a bridge class still calls (list it) |
| `footprint_unit.plan_unit_datums`, `_wall_base`, `_airside_floor`, `_cluster_floors`, `_seat` | part of 1,542 | delete |
| `open_frame_seat.root_zeros`, `group_zero` and guards | part of 617 | delete; open-frame class code for bridges/canopies stays if read |
| `one_zero.reduced`, `median_ground`, `first_seat`, `seats`, `standing_roots`, `solo_keys` | part of 366 | delete; `published` replaced by reading `RebakePlan.groups` |
| `airside_group_seat.airside_zeros`, `floor_plane` as a seat | part of 231 | delete |
| `zero_level_seat.py`, `level_base.py`, `one_building.py`, `pad_block_seat.py` | 168 + 62 + 145 + 555 | delete after the reader count |
| `written_group.py`, `group_anchor.py` (`elect`, `reanchor`) | 136 + 197 | delete |
| `underside_seat.py`, `underside_admission.py` | 377 + 75 | delete (every group is published) |
| `unit_perimeter._zero`, `_no_pad_zero`, `_near_base`, `_seated_elsewhere`, `Seated` | part of 473 | delete; `perimeters` reads `seat.z0` |
| `contact.py` grounded-feet gate as seat population (`_grounded`, `elevated_base_m`, `foot_samples_max`) | - | stops founding seats; stays for the stands-over census if read |
| `constraints/group_floor.py`, `airport/group_routing.py`, `group_pads._provenance` | 110 + 146 + part | delete (G2, G1, G3c) |
| Old upper writers (`low_level.plan_up`, `_upper_split`, `group_up`, `upper_level.past_the_wall`) | - | delete in G3c once every accepted upper level comes from the reader and unaccepted ones are listed (12-04k (3), 12-05a) |
| Law keys with no reader (audit R5: 16 `[rebake]`, 5 `base_slab_*`, 3 `[building_pad]`, 4 switched-off placement mechanisms) | - | delete in R6 |

## 6. Scorecard lines each round turns on (`drawn_observer.py`)

| Line | Needs | Round |
|---|---|---|
| `O1_connector_end` | `groups[].ends` + the two seats | R1 (data), R4 (gated) |
| `O9_roof_levels` | `levels` with `accepted`/`witness` | R1 |
| `O5_post_bottoms` | water layers' `edge` at post bottoms vs surface | R1 |
| `O7_ground_through_floor` | `under` inside the footprint vs surface, `pit` class out | R1 |
| `object_defs` | 5.4 | R3 |
| `unwitnessed`, `unseated`, `conflicts`, `connector_gap` | G2 counters | R2, R4 |
| `O4_steps_off_wall`, `O8_apron_near_pads` | per-group join of `census.py` rows to group outlines | R5 (G3b), reported before |

## 7. Round plan

Every round: replay evidence only (11-17r); bars = R7.3 template (12-07d): (1) scorecard, every rigid group, no group worse than control by more than the visibility bar, named witnesses improve; (2) airside movers <= 0.5 m, no new airside violation (R7.2), thresholds on pins; (3) seat agreement 0.05 m airside / 0.5 m other; (4) groundside rows and excepted classes reported, not gated; (5) integration builds once. Miss cap per objective (12-07a (8)). Briefs carry "never raise the lane cap; delete your scratch builds when you report" and the CI registry gates (windows_text_io, patch_env_classification, tile_failures, console_encoding).

Replay recipe: captures in `/Users/noah/XPTerrainBuilderData/.harness/frames/<lane>/cap`; per airport `venv/bin/python tools/v2_solve_replay.py --replay CAP/ICAO.pkl --from classify --emit OUT/ICAO --rebake-plan --why-hard 2000 --json OUT/ICAO/why.json --solved-out OUT/ICAO/solved.pkl`, then `tools/harness/census.py OUT/ICAO/ICAO_auto.patch.osm` (`lb2b/scripts/rep.sh`); object half dry: `tools/obj8_split_report.py` on the emitted rebake plan + graded surface; card: `drawn_observer.replay_card(ICAO, OUT/ICAO)` via the CLI lscore lands. One capture job at a time per lane.

Evidence airports: KATL KMCI CYYZ PHLI LDSP HECA (+ EGLL). Signed-off ten: KEGE BIKF OMDB LGAV KMCO KDEN KPHX KIAH PHLI MMUN. Witnesses: PHLI g28159 building11 (+4.09); HECA g32917 building127; HECA g52161 building5 (-0.99); KATL g124446 building28 (-11.0, -8); KMCI g16634 building16 (-7.59, seat 310.29); KMCI g30217 building28 (-8.21/-3.45/-1.99/-1.09); CYYZ g6548 building19; LDSP g2500 building1 (-2.89; airside walls +2.97).

| Round | Objective | Files | Effort | Depends | Parallel with | Expected net |
|---|---|---|---|---|---|---|
| **R0 base** | `claude/b12-base` = main + `uw60z9` code 0b7e41c65 + `la2` + `lb2s2d` + lscore's V0; resolve the 5 conflict files (keep main's #2382 vegetation coarsening and memory gate; keep uw60z9's stage-4 `placement_plan`); CI Linux/Windows; re-capture 6 evidence + 10 signed-off airports on the base (pickles are code-bound), 13 plan airports census-only; control replays + control cards | merge only | low + medium for `placement_plan.py` conflict | lscore landed | - | ~+9,700 / -8,000 vs main |
| **R1 G1** | Group record + contact map + S2d reader finished; S0 census on 23 captures; door-line census; witness verdicts; scorecard O5/O7/O9/connector data. Census-only for seats and pads (plans identical to R0 except the new plan field) | `model/group_record.py`, `airport/group_record.py`, `airport/underside_levels.py`, `geom/water_line.py`, `pipeline/build.py:pack_stage`, `model/rebake.py`, `tools/underside_census.py`, `drawn_observer.py` | high | R0 | R3-S0 | +700 / -350 |
| **R2 G2a** | Door-line seat; seat order; every group published; `unit_perimeter` reads `seat.z0`; delete `group_floor`, `group_routing`, `underside_seat`, `underside_admission`, perimeter zero readers | `constraints/group_seat.py`, `constraints/group_pads.py`, `airport/unit_perimeter.py`, `pipeline/emit_stage.py`, `pipeline/rebake_inputs.py` | high | R1 | R3, R5-G3a | +250 / -900 |
| **R3 G4** | S0 (tools only, may start with R1): `object_defs` counter and non-rigid-reach counts on today's plans. Then `group_write.py`, MSL rows, cut reasons, coarsening for non-rigid pieces, deletions of 5.5 | `airport/group_write.py`, `placement_plan.py`, `placement_file.py`, `placement_write.py`, `dsf_write.py`, `own_ground_coarsen.py`, deleted modules | high + medium | schema from R1; closes after R2 (bar "0 unseated rigid groups") | R2, R4 | +500 / -3,000..-4,000 |
| **R4 G2b/c** | Connector coupling; second airside contact via `platform.datum_groups`; 12-04e warning reaches the app | `constraints/group_couple.py`, `constraints/platform.py` (datum groups only), `auto_patch/driver.py` warning path | high | R2 | R3, R5 | +250 / -50 |
| **R5 G3** | G3a census (may run with R2); G3b; G3c | `classify/evidence.py`, `planar/low_slices.py`, `planar/low_level.py`, `planar/group_up.py`, `planar/upper_level.py`, `constraints/group_pads.py`, `constraints/cluster_pad.py` | high x 2-4 | R1, R2 | R3, R4 | +500 / -1,200 |
| **R6 cleanup** | Unread law keys, constants into the table, ratchets, remaining audit R8 items, plan of record line | law tables, docs | low | all | - | -300 |

Cannot run in parallel: R1 with anything editing `underside_levels.py` or `pipeline/build.py`; R2 with R4 on `group_seat.py` (R4 owns only its two files); G3b before G3a's STOP checks pass; G3c before G3b lands.

Round-specific bars (added to the template):
- R0: CI green; `tests/auto_patch_v2`, closure/registry twins, `test_v1_retired`; replays complete at all 16 airports; control cards stored in frames.
- R1: S2d section 9 witness table exact (8/8), LDSP building1's door line read +2.97 and its root listed; reader <= 10 s per airport; record round-trips JSON; patches byte-identical to R0 control; plan differs only by `groups`; every group exactly one class; class counts equal to la1's `--rigidity` declared classes.
- R2: `unseated` = 0 non-excepted groups at all 16; LDSP g2500 `z0` = solved apron - 2.97 within 0.05 m (#2385/#2386), `source = airside`; airside-fronting groups with source airside/held above 90 %; KMCI g16634 seat within 0.5 m of 310.29 or the difference explained by the door line with a picture; door-line vs today's floor table at 23 captures with every group over 0.5 m listed; airside template bar.
- R3: `O1_rigidity` failing groups = 0 at 13 plan airports (spread 0.01 m); written zeros = `z0 + offset_m` exactly for every rigid body; `object_defs` as 5.4; HEIGHTS quantum twin; KATL g124446 one zero (was 286.12-301.34); HECA terminals (#2381) and CYYZ T1 (#2380) rigid; certified/read airports' movers over 0.1 m reported (12-01e: report, not gate).
- R4: `O1_connector_end` failing connectors not above control; HECA/OMDB rail ends within 0.05 m; conflicts listed; apron movers from datum ties <= 0.5 m, no new airside violation.
- R5: G3a STOP checks; `O3_contact_on_pad` share not below control and above S2b figures (KATL 16 %, KMCI 38 %, PHLI 42 %, CYYZ 45 %, HECA 68 %, LDSP 3 %); stage-1 hard rows identical to control except pad rows of non-airside pads; airside template bar; O7, O9 not above control; PHLI terrace one accepted upper level (+4.09) with witness named; false levels HECA +4.01 and KATL +3.65 absent; #2371 RJTT class rejected by the witness rule if a capture exists.

## 8. Integration gate

1. Merge R1-R6 on `claude/b12-base` (<= 10 PRs); CI + landing check once.
2. One tile build with `--pack-copy` per evidence airport and per signed-off airport on the merged sha (16 builds; up to 4 at once by memory admission; `df -h` >= 30 GB first).
3. Scorecard on drawn mesh and written pack, all lines, `--against` the last accepted build (Beta 10, 1.0.612; cards joined by place): no line worse by more than its bar; `drawn_gate.py` PASS at each lane's `--site`s; crossing census per the 11-20 rule.
4. Standing counters per airport: groups seated before the mesh (target 100 % of non-excepted), `seat_disagreement`, `object_defs` (KMCI, MMUN), accepted upper levels with witness, unwitnessed levels, conflicts.
5. Owner fly-over list by landmark; certified airports that moved are listed (12-01e).

## 9. Open questions for the owner

1. **Row seat vs one anchor point per group.** 12-02a (4): "one anchor point and one lift per group in the DSF, files without a baked seat, after one sim LOD check". One point per group forces a rewritten file per placement (the x/z offset), the growth 12-07b forbids. This spec keeps each row at its authored point and writes the group's one zero on every row (`OBJECT_MSL`). Recommendation: accept, with one sim LOD/flicker check at KMCI or PHLI before integration.
2. **A second airside contact under a storey off that the apron cannot reach within 0.5 m.** Recommendation: seat by the largest contact, list the second with coordinates as a scorecard failure (no warning state, no extra mechanism).

Not questions (stated so the master can object): an unwitnessed level leaves the ground alone and the group still seats rigid (3.4); the one-storey move is measured at the level's median; held-only groups are published (3.3); the minimum floor area starts at 50 m2 until R1's census is recorded.

## 10. Not verified

- No build, replay, census or test was run. `tools/blast.py --map` not run; consumer tables 2.5 and 4.3 from module docstrings and call sites, not a traced closure.
- `drawn_observer.py` read uncommitted in the lscore worktree; names may change before it lands.
- `constraints/platform.datum_groups` / `datum_group_rows` located by name only; that they can tie two held blocks of one group is an assumption for R4.
- `OBJECT_MSL` behaviour not verified: whether X-Plane honours `TILTED` on an MSL row, LOD behaviour of many MSL rows, which `HEIGHTS` quantum DSFTool writes for thousands of MSL rows.
- That `Member.zero_y` plus authored AGL lift fully gives `offset_m` for MSL-authored rows (12-04b (2)) not traced.
- KMCI 10-23b case under the door-line rule not measured; R2's S0 table decides it.
- Deletion sizes are whole-module counts on `la2`; non-group readers are for R3's count. Net-line figures are estimates.
- That lb1/cap pickles fail on the R0 base is assumed; if they load, R0 skips the six re-captures.
- la1/la2/lb round outcomes as the start note and handoff record them.

## Files

- `Ortho4XP/docs/specs/beta10-seating-start-20261205.md` (Beta 12 start note), `seating-architecture-review-20261205.md`, `seating-rules-audit-20261205.md`, `one-seat-s2d-20261205.md`
- `Ortho4XP/tools/harness/drawn_observer.py` (V0, lane lscore)
- `/Users/noah/XPTerrainBuilderData/.harness/frames/lb2b/scripts/rep.sh` (replay recipe), `/Users/noah/XPTerrainBuilderData/.harness/frames/lb1/cap` (captures)
