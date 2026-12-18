# The airside serves each group's contacts as one rigid set (spec, 2026-12-18)

Scout `lairgroup-spec` (Fable, read-only design; reason (b), new cross-cutting
architecture with a consumer census). Law: `docs/SEATING-CONTRACT.md` items 1 and 4,
RULINGS 2026-12-18r (3) (the 1.0 m apron allowance of 12-17a (4) is withdrawn), with
12-04a (0)/(4), 12-04e, 12-07a (4), 12-12k, 12-13d, 12-17a (2'), 12-18b.
Code citations are `Ortho4XP/src/auto_patch_v2/...` at `origin/claude/lgroupint3`
`afd2f29f3` unless a sha is given. Nothing was built. Every number was read from the
registered replay products `XPTerrainBuilderData/.harness/frames/lgroupint3/rep/E_<ICAO>/`
(log, rebake plan, graded surface) or computed from them by read-only probes
(section 10 lists each source and what could not be verified).

## Goal card

```
GOAL CARD: the airside serves a building group as one piece
Outcome (owner's words): "airside moves as much as it can within grade law to serve
  the whole group. The grade law is the only limit."
The owner will see in the sim:
  1. KPHX Terminal 3, apron side (33.4352, -112.0079): the apron meets the building
     floor along the whole frontage; today part of it stands 1.25 m over the floor.
  2. KPHX Terminal 4 concourses (33.4355, -111.9981): all concourse floors on ONE
     apron level; today its nine concourse pads sit at 343.00 to 343.56 m, each on its own.
  3. KATL concourse F (33.6406, -84.4177): apron at the door line all round;
     today 0.52 m off at the worst door (33.63754, -84.41996).
  4. KLAX hangar at 33.9410, -118.3957 and CYYZ building at 43.6892, -79.6292: apron
     flush at the doors; today 0.52 m and 0.66 m off.
  5. Where the apron cannot reach a floor inside its slope limits (expected at KPHX
     Terminal 4 west, 33.43478, -112.00005, today 1.55 m): the building stays whole
     and level, and the build report names the place and the remaining step.
Must not change: every row of SEATING-REGRESSIONS.md; runway thresholds on their pins;
  groups with no apron contact (they keep the 12-04a order); KATL, CYYZ, OMDB airside
  census as on lgroupint3 (0 worse).
Checks: C3 at every airside contact of every group (0.05 m), C5 airside grade law-true,
  C1/C2 (group_integrity G0-G5, G8, G9), C6, C7; on the fast judge read while
  iterating, on one build per touched airport before an app.
Out of scope: how a group's internal levels are chosen (12-17a frame), bridge and rail
  classes (12-18a, 12-17b), groundside roads (12-12), retaining walls (12-18c).
Open questions: section 9 (four, each with a site, a recommendation and its effect elsewhere).
```

## 0. Answer in ten lines

1. The airside solve ALREADY serves a building within grade law, but one FOOTPRINT at a
   time: a held pad block has a free datum column in stage 1, hard welds from its apron
   contacts to that column, and a soft pull to the apron's own level
   (`constraints/no_step.py:456` `hold_interval`, `:621-628`; `constraints/platform.py:1058`).
2. The gap is the granularity and the order. Blocks of one group each take their own
   level (KPHX T4: nine held pads at 343.001 to 343.559 m); the group's zero is then
   PICKED between the stages from a door-line median (`constraints/group_seat.py:328-356`),
   and whatever disagrees is only listed (`held_off` `:592`, `multi`, pads left
   `unpinned: apron` `:671-688`).
3. Design: lift the existing hold from the block to the GROUP. One stage-1 datum per
   rigid group; every airside contact of the group is a hard row to that datum at the
   group's own level for that contact. No new solver, no new pass, no new threshold.
4. The seat between the stages stops picking: for a group with an airside contact,
   `z0` is READ off the solved group datum. Rules 1, 2 and 3b of `group_seat` collapse
   into one read; rules 3, 5, 6 (no airside contact) are unchanged (12-04a order).
5. The 1.0 m allowance has no code of its own (grep: no reader); it was a bar number
   in briefs. The 0.5 m door give IS code (`door_pad.blend_release`, law key
   `[placement] door_airside_give_m`, `law/structures.toml:1448`) and is deleted: a small
   sloping building's pad joins the same group hold in stage 1.
6. The only limit left is the hard grade rows. The hold ranks in the existing `pad`
   tier, below runway, taxi and apron (`law/emit.toml:1007`), so when grade law cannot
   serve a contact it is the WELD that gives, never a cap and never the group.
7. Feasibility is not guaranteed and the spec does not pretend it is: KPHX T4 today
   releases 58 of 386 contacts of one block (worst 1.55 m) and its stage 1 has an
   infeasible hard set even before any pad row. The build lists every unserved contact
   with its group, size and place (12-04e made this the lawful state).
8. Cost: no new columns (a group's blocks share one; counts fall), at most two
   one-sided rows per contact vertex: under 0.5 % of stage 1's hard rows at KPHX,
   about 2 % at KATL and KLAX.
9. Lane: one Opus lane, six stages, measure first; every stage is judged on
   `v2_solve_replay.py --from classify --judge` (stage 1 + seats, no groundside solve).
10. Removed in the same lane: the seat's pick rules and its conflict/held-off/apron-held
    paths, `blend_release` and the give band, `base_pad_map`, the zero-tie
    `datum_groups` (generalised). Four owner calls.

## 1. What the code does today

| Step | Where | What |
|---|---|---|
| Stage 1 map | `pipeline/stage_one_map.py:53-73` `base_pad_map` | the airside is solved on a map WITHOUT the 19w slope pads ("pads follow the solved airside, they never lead it", master 2026-10-20) |
| Held block | `planar/platform.py:1-34`, `constraints/platform.py:835` `hold_sets` | a pad fronting airside (unit pad >= 5,000 m2, or a conforming pad under it) is ONE flat face with a datum column and a set of welded apron contacts |
| Pass 1a / 1b | `constraints/no_step.py:957` `HoldPass`, `:456` `hold_interval` | 1a: airside alone. Interval of levels all contacts can take under the caps. 1b: datum free, welds hard (`hold_row` `platform.py:989`), soft pull to the contacts' 1a median |
| One complex, one level | `constraints/platform.py:1007` `datum_groups`, `:1034` | held blocks of one CLUSTER plane entry tied at difference 0 (KPHX 2 groups / 6 rows; KATL 2 / 4; KLAX 3 / 8) |
| Misfit under 1.0 m | `constraints/weld_floor.py:1-60`, `law/emit.toml:320` `pad_terrace_floor_m` | owner 10-08d (2): pavement rows of the fronted faces go OVER their cap by the least grade that opens the interval (ceiling 5 %) |
| Release | elastic LP, pad tier (`law/emit.toml:1007-1017`) | a weld no level can hold is released, the pad's rim steps, `WARNED: Building pad ...` |
| Seat pick | `constraints/group_seat.py:516-638`, rules at `:26-70` | between the stages: door line median `A - y` (rule 1), else largest held pad (2), else floor contact (3b); others reported |
| Pins | `group_seat.py:875-942` `pin_pads` | pads at `z0 + y_k` in stage 2, EXCEPT a face whose apron edge stage 1 levelled more than 0.05 m off (`_apron_held` `:671-688`): left unpinned |
| Door pad give | `constraints/door_pad.py:248-313`, `pipeline/build.py:853` | a small sloping building's pad is stage 2's; airside vertices its hard rows reach are released within +-0.5 m of stage 1 by a hard Band |
| Walled apron | `pipeline/build.py:869-880`, `constraints/walled_apron_rise.py:39` | a wall-enclosed apron pocket is raised to its group's door level after the seat (12-09n) |

So "airside first, group picked afterwards" is true at the GROUP level only. Per block
the joint solve exists and is the mechanism to extend.

## 2. Evidence (lgroupint3 E replays, log files dated 2026-12-18 05:26 local)

Stage 1 and holds, from each `log.txt` (`PASS 1a`, `solve clock`, `group seats`, `PAD READ`):

| | KPHX | KATL | KLAX | CYYZ | OMDB | SPJC |
|---|---|---|---|---|---|---|
| stage-1 columns | 30,934 | 21,710 | 12,202 | 12,862 | 13,939 | 5,861 |
| stage-1 hard rows (pass 1a) | 1,055,077 | 406,272 | 256,970 | 232,800 | 383,640 | 100,916 |
| held blocks / cluster datum groups | 26 / 2 | 28 / 2 | 36 / 3 | 19 / 1 | 23 / 1 | 21 / 0 |
| groups seated `airside` / `held` | 41 / 0 | 25 / 4 | 12 / 5 | 38 / 1 | 6 / 18 | 2 / 0 |
| groups with a door line or airside seat | 47 | 29 | 17 | 39 | 24 | 2 |
| door-line length, sum (m) | 13,211 | 18,053 | 6,179 | 11,811 | 0 | 2,925 |
| other door levels (bins) / their cells | 164 / 12,915 | 309 / 23,635 | 99 / 14,603 | 230 / 16,354 | 0 / 0 | 28 / 2,635 |
| pad vertices shared with airside faces | 2,294 | 3,396 | 2,640 | 3,544 | 3,269 | 1,182 |
| pads left `unpinned: apron` | 13 | 6 | 1 | 8 | 10 | 0 |
| `constant_off` (apron edge off `z0+y_k`) | 328 | 91 | 4 | 331 | 231 | 0 |
| `held pad off the door line` | 1 (T4) | 2 | 2 | 0 | 0 | 0 |
| pads warned "apron cannot be welded" | 3 | 2 | 0 | 0 | 1 | 0 |
| misfit blocks / widened over cap (10-08d) | 4 / 2 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| runway bands pulled for a pad | 0 of 1,785 | 0 of 4,106 | 0 of 2,433 | 0 of 2,778 | 0 of 2,040 | 0 of 1,509 |
| stage 1 wall time (s), solves | 138 (3) | 62 (2) | 29 (2) | 22 (2) | 17 (2) | 7 (2) |

Named readings:

- KPHX T4, `g51051` (33.4355, -111.9981; 52,205 parts; door line 4,215 m at `y` +6.746;
  35 other door levels): seat `z0` 336.416 from the door median, so the concourse floor
  is 343.162; its held pads stand at 343.559, 343.003, 343.001, 343.162, 343.336,
  343.012, 343.336, 343.012, 343.162 (log line 390). Record card `R_door`: 11 % of door
  cells within 0.05 m, p95 0.69 m, worst -0.85 m.
- KPHX T4 blocks the apron cannot reach today (log 813-815): `building16`
  (33.43400, -111.99952) 58 of 386 contacts released, worst 1.55 m at 33.43478, -112.00005;
  `building22` 15 of 173, worst 0.93 m at 33.43624, -112.00005; `building31` 42 of 102,
  worst 0.52 m. Stage 1 there: "16 of them are an INFEASIBLE SET ... min total shortfall
  2.99 m", worst row 0.82 m at 33.43627, -111.99982 (log 784); pass 1a alone already
  relaxes 167 rows (apron frontage chord worst 1.36 m).
- KPHX T3, `g5761` (33.4352, -112.0079; door 1,005 m): 59 % of door cells within 0.05 m,
  worst -1.245 m; 43 pad-rim vertices shared with apron stand 1.25 m over `z0 + y_k`.
- KATL concourse F, `g124446` (33.6406, -84.4177; door 2,105 m at `y` +15.0): 12 % within,
  worst +0.52 m; `building28` 70 of 87 contacts released, worst 0.52 m at 33.63754, -84.41996.
- KATL concourse D, `g95517` (33.6407, -84.4294; door 2,220 m): 98 % within, worst 0.07 m
  (the lgroupint2 1.195 m step at 33.63789, -84.42935 is gone on lgroupint3).
- KLAX `g5041` (33.9442, -118.4022; 203 pads, 87 other door levels): 69 % within, worst
  0.22 m; held pads 5.0 m over the door zero (4) and a walled apron raised 0.72 m.
- CYYZ `g766` (43.6828, -79.6122; door 2,922 m): 95 % within, worst 0.17 m.
- SPJC `g358` (-12.0285, -77.1168; door 1,943 m): 100 % within. OMDB: no group has a door
  line; 18 are seated by a held pad, 6 by floor contact.

Reading: the per-block hold works where a group is one block on one apron (KATL A-D,
SPJC, CYYZ T1). It fails where a group has several blocks or a long frontage on a
sloping or broken apron (KPHX T3/T4, KATL F), which is exactly the owner's case.

## 3. Design

### 3.1 The contact table (made once, before stage 1)

New file `airport/group_contacts.py` (a family member of the group record; no new
relation). For every non-excepted group record (`model/group_record.py:230`) it lists the
group's AIRSIDE CONTACTS, each `(kind, y, stations, length_m)` in the group's own frame:

1. `door`: the door line (`airport/group_perimeter.py:108-133`): its modal wall-bottom
   level and its cells. This is 12-07a (4)'s seat reading, unchanged.
2. `pad`: every pad stamped for the group at its mint (`classify/pad_stamp.py:31`
   `STAMP_KEY`) that fronts airside, at the level the group stands at over it
   (`constraints/group_pads.py:242` `owned_pads`, `y_k`).
3. `floor`: with no door line, the group's floor stations standing on airside pavement
   (rule 3b's reading, `group_seat.py:53-56`; posts and jetway feet at a contact level
   count, 12-05a/b; never a pier foot, a raised or a carried part).
4. `second`: another door level ONLY where it is one of the group's own pad levels
   (within `LEVEL_DZ`, `group_pads.py:46`). A wall-bottom level that is no pad level is
   not a contact; it is counted and listed. (Owner call 2: there are 164 such levels at
   KPHX and 309 at KATL; a terminal's walls end at many heights.)

Every `y` already carries the group's block steps (12-17a (2'); T4's concourses read
+6.746), so the table needs no knowledge of the frame. The table is pack-stage data plus
the pad stamps: it reads no solved value and nothing of the full (ribbon) map, so the
stage-1 run-ahead worker (`pipeline/stage_one_ahead.py`) can use it.

### 3.2 The group hold (stage 1)

One generator replaces the block-level grouping; the hold's passes, heads and reports
are reused as they are.

- ONE DATUM PER GROUP. The group's leader is its held block with the most welded
  contacts; that block's datum column (`model/platform.py:300` `datum_vertices`) carries
  the group. Every other held block of the group is tied to it at the group's own
  difference: `z[dv_b] - z[dv_lead] = y_b - y_lead`, hard, two-sided, head `HOLD_RULING`
  (`datum_group_rows`, `platform.py:1034`, generalised from "cluster entry, 0" to "group
  record, `y_b - y_lead`"; the cluster reading goes).
- EVERY OTHER CONTACT is a hold row to the same datum: `z_c - z[dv_lead] = y_c - y_lead`,
  written on the contact's own airside vertices where stage 1's map carries them
  (`hold_row`, `platform.py:989`), else as one barycentric row at the airside face spot
  nearest the station (`FaceIndex.terms_at`, the reading `group_seat._Surface.airside_z`
  takes today, `group_seat.py:269-274`). A group with no held block takes its first
  contact row's vertex as the datum carrier (the one-datum-vertex `Linear` pattern of `group_seat._addition_ties`, `:757-835`).
- THE PULL. As today for a block (`no_step.py:618-628`): one soft preference of the
  datum toward the median over ALL the group's contacts of `z1a_c - y_c`, pass 1a's
  airside under each contact less its level. Most contacts keep their own apron; the
  apron moves only where a contact disagrees with the rest.
- THE INTERVAL is read per group over its whole contact set, each contact's bounds
  shifted by its `y` (`hold_interval`'s `interval`, `no_step.py:523`). It is the
  feasibility report of section 4.
- WHAT MOVES. Apron and taxi columns are free in pass 1b under their own rows, as today.
  Runway columns keep the existing rule (`no_step.py:462-484`, 09-30as): held at pass 1a
  unless a block's interval is empty, then a band of `runway_flex_share` (0.20) of the
  contacts' lift; at all six airports today no runway band is pulled (section 2).
  The rule is read per group instead of per block and is otherwise untouched (owner
  call 3). Pins stay pins.
- ORDER OF YIELDING is the existing tier order `runway, taxi, apron, pad, groundside`
  (`law/emit.toml:1007`): the group hold rows are `pad` tier. Nothing ranks a building
  over an airside cap, and nothing caps how far a lawful apron may move.

Because the rows carry the existing head, `HoldPass.strip / derive / apply / seal /
rewiden` (`no_step.py:957-1160`), the stage split (`solve/design_stage.py:27`), the trend
and hold retarget passes and the census's `pad_frontage` family read them unchanged.

### 3.3 The seat (between the stages)

For a group with a contact table entry: `z0 = z[dv_lead] - y_lead`, source `airside`,
read, not chosen. `seat_groups` keeps rules 3, 5, 6 and `isolated` for groups with no
airside contact (12-04a (1), 12-12k (3): free buildings go where the roads can serve).
`pin_pads` then pins the group's remaining pads at `z0 + y_k`; a pad's apron edge now
agrees with it by construction, so the `apron` reason for leaving a pad unpinned has no
population left and is deleted.

### 3.4 Small sloping buildings (the 19w door pad)

A door pad is a one-building group with two contacts: its pad rim on the apron and its
door line toward the taxiway. Its rows (`door_pad_level`, `door_pad.py:373`: one level,
and the door line at the apron cap; `relax_apron_caps` `:389`: the side blends up to the
ramp cap, owner 2026-10-20) are grade law and stay. What changes: the pad is on the
stage-1 map and its level is a stage-1 column like any group datum, so the airside
vertices around it are simply free under their own rows. `blend_release`, the give
band and `base_pad_map` go. This reverses the master's 2026-10-20 "pads never lead"
for these pads, on the owner's 12-18r (3); it is staged last (S4) because the HECA
measurement behind that decision (1,902 airside vertices moved up to 0.74 m) was real.

### 3.5 What replaces the two numbers

| Number | Where it lives | After |
|---|---|---|
| 1.0 m apron move beside a group pad (12-17a (4)) | no code reader; a bar line in briefs | gone. The apron's move is whatever the hard rows allow; movers are REPORTED per group, never gated |
| 0.5 m door give (`door_airside_give_m`, 10-19ac; 12-07a (7), 12-05c "apron may move 0.5 m to a second contact") | `law/structures.toml:1448`, `law/rebake_schema.py:434`, `law/emit.toml:980,1017`, `door_pad.py:248-347`, `pipeline/build.py:833,853,979-981`, `tools/v2_solve_replay.py:3454`, `tools/door_line_read.py:99`, `tools/harness/record_card.py:78` | key, band, head and readers deleted. The record card's door line fails over the contract's C3 bar (0.05 m) unless the contact is listed unserved |
| new threshold | - | none. Constants used are existing ones: `MULTI_MIN` 3, `LEVEL_DZ` 0.25, `hard_tol_m` 0.02, `seal_max_m` 0.05 |

## 4. Feasibility: when grade law cannot serve a group

1. WHAT GIVES: the weld of the contacts that cannot be reached. The elastic LP relaxes
   `pad`-tier rows before any apron, taxi or runway row (existing). The group stays rigid
   at the datum the remaining contacts fix; no cap is exceeded; the group is never bent
   and never split (12-04a (4), 12-18b).
2. WHICH CONTACTS: the LP minimises total shortfall (its report today: "min total
   shortfall 2.99 m over 424 free columns"). Rows are weighted by contact length so a
   long door line outlasts a short second contact. No rule picks by airport or class.
3. WHAT THE BUILD LISTS, per group, in the verify log, the JSONL stream and the record's
   `seat`: `z0`; contacts served / unserved (count, metres of frontage); the worst
   remaining step and its lat, lon; the law rows that bind there (`support_by_head`).
   One line replaces today's three (`WARNED: Building pad`, `held pad off the door line`,
   the 12-04e conflict warning).
4. 12-04e stays law in its own words: contacts the pavement cannot join within grade are
   an error state warned with coordinates. Its "the group is not seated" becomes "the
   group is seated on the contacts that can be served"; an unseated terminal is worse
   than a listed step (owner call 1 covers this).
5. THE OVER-CAP WELD (owner 10-08d (2), `weld_floor`, `pad_terrace_floor_m` 1.0): today a
   misfit under 1.0 m lets the fronted apron exceed its cap, up to 5 %. This is the one
   place the code moves the apron by a fixed distance rule, and at KPHX T4 its widened
   rows are themselves in the infeasible set (0.55 m, log 784). Whether it survives
   "grade law is the only limit" is owner call 1; the design works either way.
6. EXPECTATION, to be measured in S0 before any source change: T3 becomes servable
   (one level, 1.25 m of apron move over a 1,005 m frontage); T4 does not become fully
   servable (its blocks want 343.00 to 343.85 and three already release contacts); KATL F
   improves from 0.52 m. The spec's bar for T4 is therefore "listed, with the proof",
   not "0.05 m".

## 5. Consumer census (RULINGS 2026-08-30l)

Every pass that reads a group seat, a door pad, the give, or an airside hold.

| # | Reader (file:line) | Reads today | After |
|---|---|---|---|
| 1 | `constraints/platform.py:835` `hold_sets`, `:1058` `frontage_hold_rows` | held block -> datum, welded contacts | unchanged per block; plus the group's non-block contacts from the contact table |
| 2 | `constraints/platform.py:1007,1034` `datum_groups` / `_rows` | cluster plane entry, tie 0 | group record, tie `y_b - y_lead`; cluster reading deleted |
| 3 | `constraints/no_step.py:456-950` `hold_interval` | per-block interval, median, misfit, widen | per-GROUP interval over shifted contacts; block records kept for the pad warning |
| 4 | `constraints/no_step.py:957-1160` `HoldPass` | strip/derive/widened/rewiden/seal/apply | unchanged (same heads) |
| 5 | `constraints/weld_floor.py` | over-cap weld under 1.0 m | owner call 1: kept as is, or deleted with `pad_terrace_floor_m`'s weld use |
| 6 | `solve/design_stage.py:27,82` `stage_split`, `_unheld_datums` | datum columns are stage-1 columns | unchanged; a group with no held block has no extra column |
| 7 | `solve/design.py`, `design_assemble.py`, `runway_first.py`, `flex.py`, `feasibility.py:348` | hold heads in the hard set and tiers | unchanged |
| 8 | `pipeline/stage_one_map.py:53`, `stage_one_ahead.py`, `pipeline/stage_code.py` | `base_pad_map`: stage 1 without 19w pads | S4: deleted; stage 1 carries the group pads; code keys of the stage cache updated |
| 9 | `constraints/door_pad.py:109,248,373,389`, `constraints/__init__.py:74,260` | door pads, give, level rows, cap relax | level rows and cap relax stay (stage 1); `blend_release`, `_give_set`, `GIVE_*` deleted |
| 10 | `pipeline/build.py:848-891` `_stage2_rewrite` | `blend_release`, `group_seat_rewrite`, `walled_apron_rise`, `connected_pavement_rewrite` | no `blend_release`; seat reads the datum; the rest unchanged |
| 11 | `constraints/group_seat.py:328-470` `_door_seat`, `_floor_door`, `_seat_of` (airside branch), `_conflict`, `_witnesses`, `warnings_of` | the pick and its reports | deleted for groups with a contact table; `_floor_door`'s choice of wall level moves to the contact table (it is a level choice, not a seat) |
| 12 | `constraints/group_seat.py:671-749` `_apron_held`, `_pins` | pad left unpinned where the apron edge disagrees | `apron` reason deleted; `plateau`, `structure`, `runout`, `landing`, `riser` stay |
| 13 | `constraints/group_pads.py:242` | pad owner and `y_k` | read earlier too (contact table); one derivation |
| 14 | `constraints/walled_apron_rise.py:39` | seats -> raises a walled apron pocket in stage 2 | S3 review: the pocket is a `pad`-kind contact of its group in stage 1; delete if the judge read is equal at KLAX, CYYZ, KPHX, LDSP |
| 15 | `pipeline/connected_pavement.py:179` | seats: pads fixed before roads (12-12k) | unchanged contract; sees fewer unpinned pads |
| 16 | `constraints/group_publish.py:105`, `group_seat.py:1009` `published` | seats read at publication | unchanged for FREE/ground seats |
| 17 | `model/rebake.py:478`, `airport/rebake_plan.py:290,390`, `airport/rebake_screen.py:137`, `pipeline/rebake_inputs.py:683`, `pipeline/emit_stage.py:477` | `group_seats`, seat warnings | plus `served` / `unserved` per seat; plan version bump |
| 18 | `airport/one_zero.py:130`, `airport/group_write.py:641`, `airport/unit_perimeter.py`, `airport/placement_plan.py:571`, `airport/group_integrity.py:175` | published `z0` (object stage, G4 writer, perimeters, products gate) | unchanged: they read one `z0` per group |
| 19 | `airport/group_frame.py`, `airport/group_blocks.py:191` `_apron_of` | frame steps; an airside block reads the apron at its contacts | unchanged; the contact table reads its `y` from the frame's result |
| 20 | `tools/replay_judge.py`, `tools/v2_solve_replay.py:3454` | judge read: seats, airside surface, airside census | plus the contact line of section 6; give reader deleted |
| 21 | `tools/harness/record_card.py:78` `DOOR_FAIL_M`, `tools/seat_bars.py`, `tools/door_line_read.py:99` | 0.5 m door bar, give | C3 bar; unserved contacts listed apart |
| 22 | `tools/harness/drawn_observer.py` O2, `drawn_gate.py`, `tools/harness/group_integrity.py` | per-site flush, products gate | C3 per group at EVERY group (contract "TO EXTEND"); no change to G0-G9 |
| 23 | `tools/check_grade_lib/families/pad_frontage.py`, `tools/check_grade.py` `weld_widened_nodes`, `tools/harness/law_support/grade_law.py` | hold records, widened welds | unchanged, or loses the widened reading with owner call 1 |

Heightfield emittability: no new region, role or surface constraint kind. The rows are
`Linear` rows of an existing head on existing vertices; the emitted surface has the same
faces. Stage 1's map gains the 19w pad faces in S4 only (they exist on the full map today).

## 6. Solver cost

The group datum is not a new unknown: a `Flat` group or a datum is already one column
(`solve/rows.py:39-88`), and tying a group's blocks removes freedom rather than adding it.

| | KPHX | KATL | KLAX |
|---|---|---|---|
| stage-1 columns today | 30,934 | 21,710 | 12,202 |
| group datums (groups with an airside contact) | <= 47 | <= 29 | <= 17 |
| of which new columns | 0 (carried by an existing datum or contact vertex) | 0 | 0 |
| block tie rows (two one-sided each) | <= 2 x 26 | <= 2 x 28 | <= 2 x 36 |
| contact rows, upper bound (2 per pad/airside vertex) | 4,588 | 6,792 | 5,280 |
| share of stage 1's hard rows | 0.43 % | 1.7 % | 2.1 % |
| already present as block welds | most of the held blocks' (T4's three warned blocks alone: 661 contacts) | | |

The upper bound takes every pad vertex shared with an airside face; door stations on
bare apron add at most one row per airside edge the door line crosses (door lines sum
13.2 km / 18.1 km / 6.2 km against a mesh of 31,430 / 22,204 / 12,291 airside vertices).
No extra solve is expected: pass 1a and 1b run today (KPHX 3 solves, 138 s; the interval
read is 18 s of it). Estimate: stage 1 within +10 % wall time; one more `rewiden` solve
where a group releases contacts. To be confirmed from the `solve clock stage1` lines in S2.
In S4 stage 1's map grows by the 19w pads (KPHX 58 -> 103 pads); measure, do not assume.

## 7. Bars per site (SEATING-CONTRACT C1-C7; control numbers reported beside, never the pass)

Fast check for C3 at airside contacts, on the judge read: per group, `|z_c - (z0 + y_c)|`
at every contact row (new line of `replay_judge`, also printed by the build).
"Listed" = the contact is in the group's unserved list with size, place and binding rows.

| Site (group at lgroupint3) | lat, lon | C3 at airside contacts | Today | Also |
|---|---|---|---|---|
| KPHX T3 `g5761` | 33.4352, -112.0079 | <= 0.05 m on the whole door line | 59 % within, worst 1.245 m | C5; movers reported (expect up to about 1.25 m of apron) |
| KPHX T4 `g51051` | 33.4355, -111.9981 | <= 0.05 m or listed; held blocks at ONE level (spread 0.56 m -> <= 0.02 m) | 11 % within, worst 0.85 m; 115 contacts released, worst 1.55 m | C7 row "T4 concourses and corridors"; C1, C2 unchanged; unserved metres not above today's |
| KATL concourse F `g124446`, terminal `g4226` | 33.6406, -84.4177; 33.6430, -84.4144 | <= 0.05 m or listed | 12 % within, worst 0.52 m; `building28` 70 of 87 released | `held_off` 15.0 m line is the frame's, not this spec's |
| KATL concourse D `g95517` | 33.6407, -84.4294 | <= 0.05 m | 98 % within, worst 0.07 m | no step at 33.63789, -84.42935 (C5) |
| CYYZ `g766`, `g123`, `g14383` | 43.6828, -79.6122; 43.6857, -79.6200; 43.6892, -79.6292 | <= 0.05 m or listed | worst 0.17 / 0.08 / 0.66 m | C7 row "taxiway M bridge"; `g13961`/`g13933`/`g13953` (7 to 9 m) are bridge/level rows, reported apart |
| KLAX `g5041` (the central terminal area group; position read), `g14367` | 33.9442, -118.4022; 33.9410, -118.3957 | <= 0.05 m or listed | worst 0.22 m; 0.52 m | walled apron pocket unchanged or served in stage 1 |
| OMDB (24 groups, no door line) | e.g. `g890` 25.2544, 55.3816 | pad contacts <= 0.05 m or listed | 10 pads `unpinned: apron`, 231 `constant_off` | seats of the 18 `held` groups unchanged within 0.05 m |
| SPJC `g358`, `g1355` | -12.0285, -77.1168; -12.0234, -77.1083 | <= 0.05 m | 100 % within | C7 row "new terminal and road deck" |

Every site: C5 (no new airside grade violation, thresholds on pins, `check_grade`
law-true), C1/C2 (`group_integrity` G0-G5, G8, G9 = 0 hard), C6, every C7 row. Counters
that must reach 0 at every airport: `unpinned.apron`, `constant_off`, `held_off`.
Reported, not gated: airside vertices moved against the control, per group served.
The site ids are the E replays'; the lane re-reads them on its base.

## 8. Lane plan (one Opus lane, effort high; base = the merged group-integrity state)

Brief cites `docs/SEATING-CONTRACT.md`, RULINGS 2026-12-18r, 12-04a, 12-04e, 12-07a (4)
and this spec. Iteration is the judge read only
(`tools/v2_solve_replay.py --replay CAP --from classify --judge`, 1 to 4 min); one full
replay per airport at the end of S3 and S5; no tile build (17r, 12-18b (5)). Never
raise the lane cap; delete scratch builds on report. Report net lines per stage.

| Stage | Work | Evidence | STOP when |
|---|---|---|---|
| S0 | measure only, no `src` change: the contact table and the per-group interval printed by the judge read | table of section 2 reproduced; per group: contacts, interval, predicted unserved metres, at the six airports plus HECA and KASE (door pads) and LDSP (12-07a (4)) | a number of section 2 does not reproduce; or predicted unserved frontage at any site is above today's released frontage: report, do not continue |
| S1 | `airport/group_contacts.py`; twin test; the seat reads its door level and pads from it (no solve change) | judge read byte-equal seats at all airports | any seat changes |
| S2 | group tie of held blocks; seat reads the datum where a group has a held block | KPHX T4 held spread <= 0.02 m; C5 at all six; `solve clock stage1` | a new airside violation at a site where the control has none (12-07a (1)); stage 1 over +25 % |
| S3 | non-block contacts (door, floor, second) as hold rows; delete seat rules 1/2/3b picks, `_conflict`, `held_off`, `_apron_held`; walled apron review | section 7 bars on the judge read, then one full replay per airport; counters 0 | C3 worse than today at any section 7 site; or the hard set unsettled where it settles today |
| S4 | door pads into stage 1; delete `blend_release`, give, `base_pad_map`, the law key | HECA and KASE judge reads: door lines feasible, C5; airside movers listed | HECA airside census worse; or movers far from any contact (the 2026-10-20 failure): report with the list |
| S5 | build report lines, plan fields, C3 per group in the observer, `tools/INDEX.md` rows, ratchets | full replay per airport, products gate, record card | - |

A miss at any stage goes to the master with the table (contract: after two misses the
review removes before it adds). S4 may land separately from S0-S3.

Expected net lines: S1 +200; S2 +60; S3 -150 (seat picks out, rows in); S4 -180;
S5 +80. New public symbols: `group_contacts.contacts_of`, `Contact`; one generator name.

## 9. Owner calls (intent; recommendation first)

1. KPHX Terminal 4, west side, 33.43478, -112.00005: the apron cannot rise to the
   concourse floor inside its slope limits; 1.55 m is left today. Should the building
   stay whole and level and the report name the step there, or should the apron be
   allowed steeper than its limit to close it (your 2026-10-08 rule for steps under 1 m,
   up to 5 %)? RECOMMEND: the slope limits hold everywhere and the step is listed; the
   steeper-apron rule is retired. Effect elsewhere: the steeper rule is in use at two
   KPHX blocks only among the six airports read (KATL, KLAX, CYYZ, OMDB, SPJC: none);
   HECA, where the rule was first measured, has no replay in these frames.
2. KATL concourse E, 33.6405, -84.4255: its apron-side walls end at 67 different
   heights. Should the apron be shaped to meet only the building's floor levels (the
   levels that get a pad, at most 5), or every wall bottom? RECOMMEND: floor levels
   only; other wall bottoms are listed. Effect elsewhere: KPHX T4 has 35 such levels,
   KLAX's terminal group at 33.9442, -118.4022 has 87, CYYZ's at 43.6828, -79.6122 has 83.
3. KPHX Terminal 4 north taxilane, 33.43627, -111.99982: may a TAXIWAY move within its
   own limits to help the apron reach a terminal, and a RUNWAY only by the small share
   it may give today (one fifth of what the apron moves, thresholds never)?
   RECOMMEND: yes, both as today for a single building. Effect elsewhere: every
   airport; at the six read, no runway moves for a building today.
4. KPHX Terminal 3, 33.4352, -112.0079: serving the whole frontage moves the apron about
   1.25 m there, more than both old limits (0.5 m and 1.0 m). Confirm the 0.5 m limits
   (apron to a second contact, 12-07a (7); the hangar-door give, 10-19ac) go the same
   way as the 1.0 m. RECOMMEND: yes; moves are reported per building, not capped.
   Effect elsewhere: KLAX hangar 33.9410, -118.3957 (0.52 m), CYYZ 43.6892, -79.6292
   (0.66 m), KATL 33.6525, -84.4216 (0.66 m) become servable; small sloping hangars
   (KASE, HECA) are re-solved with the airside.

## 10. Sources and what was not verified

- Read: `SEATING-CONTRACT.md`, `SEATING-REGRESSIONS.md`, `GOAL-CARD.md`, RULINGS
  2026-12-18r at `origin/claude/project-thread-bail0q 63ff2356e`; RULINGS 12-04a, 12-04e,
  12-07a, 12-07d, 12-12c/j/k, 12-13d, 12-17a with amendments, 12-18b (lgroupint3), 12-18a
  (worktree `lretwall`), 10-02ag, 10-08d, 10-19ac; the group-integrity review; the code
  files cited.
- Probes (read-only, scratch): `record_card.py` on the six E folders; door cells and
  pad-rim vertices against `<ICAO>.graded.json`; log greps.
- NOT verified: RULINGS 2026-12-18c (retaining walls) is in no ref or worktree found;
  known from the master's handoff line only. The lgroupint2/3 reports were read as
  handoff summaries and commit messages, not as report files. `lgroupint4` (dcf3fda3f)
  was not read beyond its diffstat against lgroupint3 (6 files, +119/-33).
- NOT verified: that every group contact vertex is a stage-1 map vertex (the stage-1
  map joins the full map by coordinate; KPHX has 1,451 unmapped vertices); S0 measures it.
- NOT verified: feasibility of any group interval. Section 4 (6) is an expectation
  from today's per-block releases; S0 produces the numbers. Needs the judge read
  (`v2_solve_replay.py --from classify --judge`), not a build.
- NOT verified: HECA and KASE door-pad behaviour under S4 (no E replay of either in
  the lgroupint3 frames); the 2026-10-20 HECA numbers are quoted from
  `stage_one_map.py:53-73`.
- Door-cell statistics use the record's 64 sampled door cells per group, most of which
  stand on the group's own pad; they understate the apron mismatch at the pad's edge.
  The pad-rim reading covers pinned pads only (held pads are not in `seat.faces`).
- The "other door levels" count is of bins with at least one listed entry in
  `door_line.others`; whether a bin coincides with a pad level was not computed.
- Site names (terminal letters) are read from positions; the group ids are the E replays'.
- `frames.py list` printed nothing for these ICAOs from the scratch copy; the frames
  were found by path under `.harness/frames/lgroupint3/rep/`.
