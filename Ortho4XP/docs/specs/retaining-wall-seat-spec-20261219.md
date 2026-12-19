# Spec: a retaining wall is seated by what it retains, never by a group

Review of the missed round lwallroot (claude/lwallroot 461d49224 + trial
`trial_split_ground.patch`), TWO-ROUND-CAP-REVIEW, KATL Concourse F.
Read-only review: every number below is from dumps and replay artefacts, no
build and no solve was run. Paths are in the lwallroot worktree
(`/Users/noah/XPTerrainBuilder/.claude/worktrees/lwallroot/Ortho4XP`) unless
said otherwise. Scripts and raw outputs: this folder (`k1..k6.py`, `cmpw.py`,
`cmp_<ICAO>.txt`, `k3.out`).

## 1. Verdict on the miss

RULE flaw, not a test or goal flaw. Two authorities write one row.

* Every build already computes the right seat for these walls. The F1 replay
  log (`frames/lwallroot/F1_KATL/log.txt:807-818`) and
  `KATL.plate_seats.json` carry `retaining` plates: obj36546/47/48
  (katl126_wall, unit 304) y 19.812 on 85 stations; obj36549/50/51
  (katl125_wall, unit 323) y 20.000 on 46 stations; obj36545 (katl127_wall)
  y 18.289 on 36; obj36560-64 (katl838_underground_wall1) y 6.096 on 34.
  Rule: `airport/retaining_seat.py` (RULINGS 2026-11-20m, 16d, 13u (1)).
* G4 (`airport/group_write.py` `_route` :426-445, called from
  `placement_write.py:254-262` BEFORE the per-body chain) writes any row
  with parts in a `building` record as `rigid`. The plate is then dead. All
  four KATL wall families and the KLAX wall are `why: group` /
  `G4 seat_directive` in their placement plans.
* The stated cause (the split terminal's ground read at its floor 299.10,
  not its road 284.10, in `group_frame._lands`) is a true observation but
  not the cause, and it cannot be fixed there. 299.10 is where the terminal
  file's zero really lands. The pack states NO height between the terminal
  and either wall: three files, three anchors, three ground reads (terminal
  anchor ground 299.10 agl 0; wall 304 anchor ground 301.08 agl -19.812;
  wall 323 anchor ground 290.52 agl -4.572). On our lidar the anchor grounds
  differ by +1.98 and -8.58 where the author's mesh would need about +14.8
  and -0.4. Both arms only pick a different wrong relation:
  461d49224: rule 1 "road" step 0 -> 301.24 - 15 - 19.812 + 20 = 286.43
  (15 m low); trial: authored/bound 16.98 / 6.42 -> 303.41 / 308.08 (2 m and
  7.6 m proud). No chooser rule can be right, because the file relation does
  not exist. Reordering rules 1 and 2 (the lane's proposal) is a third guess.
* The wall as a group node also damages the group: zero of the group in
  b630; a pad on the wall's own plan in 461d49224 (`building130/p2` 286.43,
  1,449 m2 = the wall's wrong top); G5 rows obj36549-51 (dz 12.86).

What the files do decide: inside one wall family the body, railing and cap
sheet share one anchor (rigid, kept). The retained line is in the file:
`retained_top_y` 19.812 (304, 0.19 m parapet), 20.0 (323), 18.289 (127,
1.71 m parapet), 6.096 (838, 1.02 m parapet). What they do not decide: any
height between a wall and a building.

## 2. The rule (plain words)

A retaining wall stands where the ground it holds back meets its retained
line. Its row is written once, by the wall seat that already exists, on the
solved surface along its high face (20m footing branch unchanged). No group
reads it: it is never a group's zero, never a link between two families,
never a pad or a level, never a contact of the group's seat, never a G5 or
G6 row. This holds whether or not the outline put it in a group, so it does
not depend on how llinkwall draws walls. Buildings keep their groups
exactly as they are.

No new seat code. No new threshold. Nothing airport-specific.

## 3. Changes (exact)

Do NOT merge 461d49224 or the trial. Take a56bef0e5 (HECA crash fix) and
4aa2c1f80 (frames registration) only if the master wants them; they are
separate.

O. Object stage, one authority per row: `airport/structure_rows.py`
   (owner RULINGS 2026-12-18a B1-B4 is exactly this principle; `retaining`
   is the one seat-carrying plate kind it does not read).
   * `kinds()`: a `retaining` plate (`retaining_seat.RETAINING_PLATE`) makes
     the row a structure row of kind `pit` (the chain's `_own_class`,
     `placement_plan.py:1334`, already returns `pit` for a plate-led row and
     seats it at `anchor_rule.datum_of`).
   * `free_standing()`: a `retaining` plate is always free-standing, like
     the taxiway deck plate (`_AIRSIDE_DECK`).
   Effect with no other edit: B2 gives an all-wall group class `pit`; B4
   gives a wall row in a building group `FREE_RELATION`, and `_route`
   returns `chain_structure` for it. `group_write._route` is not edited.
   Check first that the retaining plates are in `plates` when
   `rebake_inputs` calls `kinds`; if they are computed later, move the
   call. Do not add a second reading.

P. Pack stage, the group never reads the wall.
   * `airport/wall_class.py`: one small function returning the object ids
     of WALL FAMILIES: an anchor family (partition unit) whose every
     standing tall body (not `line`, height >= `free_law().walled_m`) is a
     wall-class component with `retains`. The railing and cap sheet ride.
     A family with any other tall body is NOT a wall family (terminal T,
     the KPHX T4 halves stay whole).
   * `airport/wall_shade.attach_wall_shade` (already the one wall-class
     reading, `comps`): also set `Airport.wall_rows` (new field,
     `model/airport.py`). No cfg plumbing: the caller already passes
     `load_rules().service` (`pipeline/build.py:471`).
   * `pipeline/build.py`: call `attach_wall_shade` before
     `attach_undersides` (:368), so `frames_of` sees the same set at :368
     and :529. Same order at the replay preludes
     (`tools/v2_solve_replay.py:705-721`, `:2693`/`:2771`; `:2640-2655`
     already has this order).
   * `airport/structure_rows.bridge_pids`: `rows |= airport.wall_rows`.
     This one line gives never-root (`group_frame.py:445`
     `never = _line_members | bridge_pids`) and out-of-contacts-and-maps
     (`group_record.py:968`).
   * `airport/group_routing._excluded_members` (:65): add
     `airport.wall_rows` ("a member another rule seats whole"), so the pad
     slicer (`planar/low_slices`) and `group_record.build` (:538) leave the
     wall's parts and maps out. Drop this line if the pad on the wall plan
     is already gone without it.
   * `airport/unit_underside._digest`: include `wall_rows`.

Deleted: nothing from base 2a066c759 is proven dead by this review. The
round replaces 461d49224 (+128/-40 over 11 files: `_wall_nodes`,
`retaining_parts`, `service` threading through `frames_of` /
`unit_underside` / `build.py`, the `never_root` argument) and its trial
(`_road_land`). Estimate: source about +25 lines, tests about +70; net
below zero only against landing 461d49224. Two deletions to measure in the
lane, each only with a zero-count proof at the six airports:
`group_blocks._apron_of`'s wall-top level (:41, :193) once no wall family
is a chooser node that matters; the 15a "rides the group it touches most"
branch of llinkwall's `outline_walls.settle` (cross-lane, the master's
call). Report net lines either way.

## 4. Consumer census (RULINGS 2026-08-30l): every pass reading a wall
family's height or membership

| # | Pass (file: function) | Reads | Today | After |
|---|---|---|---|---|
| 1 | `outline_groups.labels` / `_without_walls` (llinkwall: `outline_walls.settle`) | membership at load | wall joined to terminal (304, 323) / tower (127) | unchanged; no longer matters |
| 2 | `group_identity.merge` | pack-stage joins | line-part walls never join | unchanged |
| 3 | `group_routing.seat_groups`, `seat_plan`, `_adapted_pids`, `_excluded_members` | groups, adapted parts | wall parts are group parts | wall parts adapted (P) |
| 4 | `group_frame.frames_of` :417-471 -> `group_blocks.choose` (`_root` :503, `_same`, `_apron_of` :193, `_bound`) | node, zero, link, step | wall = zero (b630, base) or step-0 leaf (461d49224) | never root; a leaf whose step nobody writes |
| 5 | `unit_underside._derive` :375, companion cache `_digest` | frames for underside maps | frames with the wall as zero | digest carries `wall_rows` |
| 6 | `group_record.build` :487-560, `_classes` :248, `map_groups` :538, rebuild :968 | levels, contacts, class | wall contacts and maps in the seat | out; all-wall group class `shell`/`pit` |
| 7 | `walled_apron.walled_aprons` / `_retains`, `constraints/walled_apron_rise` | a group's retaining part (12-09n, 15a) | reads record parts | unverified: confirm it reads parts, not contacts |
| 8 | `constraints/group_seat.seat_groups` :992 | z0, ref from contacts | wall contacts pull the seat | no wall contact |
| 9 | pads: `planar/low_slices` :179, `geom/cluster_outline.pad_shade_extra` :183, `constraints/cluster_pad` :174, `pad_fronting` :118 | pad levels, wall shade | pad p2 286.43 on the wall plan | no group pad on a wall plan (bar) |
| 10 | `group_write._route` :426, `write_groups` :647 | row height | `rigid` (plate dead) | `chain_structure` (B4) |
| 11 | `structure_rows.kinds/free_standing/apply/free_rows/bridge_pids` | structure rows | no `retaining` | reads `retaining`, `wall_rows` |
| 12 | `group_integrity` G1-G9, `tools/harness/group_integrity.py` | G5 undecided, G6 authored/bound | obj36549-51 G5; obj36545 G6 | not listed |
| 13 | `rebake_inputs._retaining_plates` (`taken`), `retaining_seat.retaining_seats` | the wall seat | computed, unused | the only authority |
| 14 | `open_frame_seat` LEAD_PLATES / `plate_led` :557-611, `footprint_unit.UNIT_FREE_PLATES`, `anchor_rule.datum_of` :651-760, `placement_plan._own_class` :1334 | plate datum in the chain | ready | unchanged |
| 15 | terrain: `wall_shade`, `wall_sides`, `wall_top`, `constraints/wall_zone`, `planar/wall_slope`, `planar/ribbons` :46/:176, `planar/overlay` :778/:792, `planar/landing` :353, `planar/apron_shelf` :89, `model/wall_reach` :62, `road_ramp.wall_terraces`, `publication.wall_terrace_joints` | wall plan and top as authored | independent of groups | unchanged; attach moves earlier |
| 16 | other wall seats: `hung_wall_seat` (`wall_top`), `wall_reseat`, `level_wall`, `riser_wall`, `stack_walls` | their own plates | CYYZ obj10875/76 hung wedge | unchanged (`taken`) |
| 17 | lsheetframe (in flight): sheets/slices in the group frame | the wall's cap sheet (obj36546, 8,159 m2 at y 20) | a group sheet | not a group sheet |
| 18 | tools: `group_blocks_probe.py` :155, `v2_solve_replay.py --judge`, `underside_census.py` :281, `seat_feet_census.py` :907, `underside_doors.py` :84 | groups, frames | - | follow `seat_groups` |

## 5. Comparison with the dumps (no solve)

Sources: slim dumps `/private/tmp/claude-501/s/382443155389/scratchpad/lw/<ICAO>.pkl`
(wall class, families, frames with and without wall families); solved
surfaces `frames/lwallroot/F1_KATL/KATL.graded.json` and
`frames/lpadlevel/rep/A5_KLAX/KLAX.graded.json`; "before" from those
replays' placement plans. "After" = the existing plate evaluated on that
surface.

| Airport | Wall (rows) | lat, lon | Top before | Top after | Move | High side |
|---|---|---|---|---|---|---|
| KATL | katl126_wall (obj36546-48) | 33.638726, -84.417280 | 286.43 | 301.13 | +14.70 | pavement 300.94 (junction 34, connector 24, pad 14, apron 13 of 85 stations): toward |
| KATL | katl125_wall (obj36549-51) | 33.641094, -84.421442 | 293.08 | 300.48 | +7.40 | apron/junction 300.48 (p10-p90 299.97-301.86): toward |
| KATL | katl838_underground_wall1 (obj36560-64) | plate stations on the apron | 308.68 | 302.51 | -6.16 | apron 301.49, retained line lands on it: toward |
| KATL | katl127_wall (obj36545) | 33.642056, -84.421696 | 301.30 | 304.19 (302.86 on raw lidar) | +1.56 to +2.89 | graded ground only, no pavement either side |
| KLAX | Fence_Terminal_1 (obj18194) | 33.947701, -118.399578 | 44.12 (footing 36.13) | 42.07 (footing 34.07) | -2.06 | 20m branch: footing onto the road beside it (34.07) |
| CYYZ | Bridge_Underground_Infield_Tx_E family (obj10874-76) | 43.677767, -79.627529 | - | - | not computable | no retaining plate in production (hung wedge / entrance plates lead) |
| KPHX | none | - | - | - | 0 | 16 retaining components, all inside 8 mixed building families (T4CenterEast/West among them); 0 wall families of 1,115 units; 0 retaining plates |
| OMDB, HECA, LGAV (also SPJC, LDSP) | none | - | - | - | 0 | 0 retaining components; KSEA 2, both in mixed families |

Groups when the wall family leaves (frames re-derived, no solve):
KATL terminal group: root katl126_wall -> katl30_terminal_f_000; the
terminal is one family, relative rearrangement 0.00. KATL tower group
g4314: root katl127_wall -> katl41_tower_000; its three `authored/bound`
-7.245 steps go (one becomes `authored` 0.00, two carry no step); parts
shift <= 0.03 m.
KPHX T4 +6.75: no node is removed and no row changes route at KPHX, so the
step is untouched by construction (not re-solved).

Stated outcomes:
* Pavement on the high side: retained line on that pavement; a parapet
  stands above it by what the file gives (0.19 m at 304).
* Pavement on neither side (katl127): same seat, retained line on the
  solved ground of its high side. Logged, not gated on pavement. The +2.89
  is circular (the strip beside it is graded to the wall as it sits today);
  a replay gives the real number.
* Two levels above it: one rigid row, one height: the median of the
  high-face stations. The lane LISTS any wall whose high-face spread
  (p10-p90, solved surface) exceeds `retaining_wall_clear_step_m` (2.0 m).
  KATL 323: 5.46 m on raw lidar, 1.89 m on the solved surface.
* Free-standing parapet, or any tall slab that retains nothing: not a
  retaining wall, no plate, not in `wall_rows`; it stays under the free-line
  rule or as an object on its own ground (llinkwall's wall files).
* Wall alone on a level break with a road on its low side: footing on the
  road (20m), as the KLAX row above.

## 6. Synthetic twins (before any replay)

1. `structure_rows`: a `retaining` plate row in a group with a building row
   -> `FREE_RELATION`, the building row untouched; an all-wall group ->
   class `pit`; a `walled` / `cut_bridge` / `split_level` row's verdict is
   unchanged.
2. `group_write._route`: that row -> `chain_structure`; the chain seats it
   at the plate datum (zero = station median - y).
3. `wall_class` wall family: body + railing + cap sheet -> a wall family;
   a building file with one retaining component -> not one.
4. `frames_of`: wall family + split building in one group -> the building
   is the root with lift 0; the group's frame is identical to the frame of
   the building alone.
5. A T4-like group (two building families with a +6.75 file step, each
   holding a retaining component) -> step +6.75 unchanged, nothing routed.
6. Build order: frames at the two derivation sites are equal; one
   wall-class reading per build.

## 7. Replay bars (fresh KATL capture after llinkwall;
`tools/v2_solve_replay.py --replay CAP --from classify --judge`, then
`tools/harness/group_integrity.py`)

* Wall 304 (obj36546-48): written by its plate; top within 0.5 m of 301.13
  and within 0.25 m of the solved pavement along its high face
  (300.77-301.24 in F1).
* Wall 323 (obj36549-51): written by its plate; top within 0.5 m of 300.48
  and of the apron along its high face; no G5 row.
* Terminal F: floor 301.24 +/- 0.5 (apron); S1 33.64097, -84.419155: pad
  290.24 +/- 0.5 at the landside road (roads 289.6-291.1).
* S2 33.640106, -84.417368 and S3 33.640074, -84.417274 lie INSIDE wall
  304's plan (4.0 m and 12.7 m from its high face). No building-group pad
  face there (today `building130/p2#strip` 291.10 and `building130/p2`
  286.43); nothing above the wall's cap (301.13 + 0.05); the only step is
  across the wall: high face >= 300.5, low side at the service roads
  (287.5-290.0).
* obj36545 and obj36560-64: written by their plates; report tops (expected
  about 302.9-304.2 and 302.51).
* Report movers by the 12-07d bar template; never compare with a past build
  as a bar.

Comparison bars (existing captures are enough for O; P needs fresh ones):
KPHX, OMDB, HECA, LGAV: 0 rows change route, every chooser step and root
unchanged (`tools/group_blocks_probe.py CAP GID --dump` on the T4 group:
+6.75 present). KLAX: only obj18194 changes, footing on its road
(34.07 +/- 0.5). CYYZ: obj10874-76 keep their plates; expected 0 movers.

## 8. Stop conditions

1. Any row without a `retaining` plate changes route, or any family with a
   tall non-retaining body enters `wall_rows`.
2. Any chooser step or root changes outside the two KATL groups named in 5.
3. KPHX T4 is not +6.75, or any KPHX row moves.
4. The wall-class reading runs twice in a build, or the frames differ
   between `build.py:368` and `:529`.
5. A pad is still minted on a wall plan: report which reader minted it; do
   not shade it away with a new rule.
6. A wall top is more than its parapet + 0.25 m from the solved surface on
   its high face.
7. One round. A miss here is the second on this objective: architecture
   review, then the owner (RULINGS 2026-12-07a (8)).

## 9. Order of work

* Buildable now, on existing captures (`--from classify`): O and twins 1-2.
  It fixes the wall heights whatever the groups are.
* After llinkwall lands (it redraws wall membership at LOAD, so P's replay
  bars need fresh captures): P and twins 3-6. P does not edit llinkwall's
  files (`outline_*.py`).
* lsheetframe: independent code; one shared fact: the wall's cap sheet
  stops being a group sheet. Land either order; rerun the KATL bars after
  both.

## 10. Owner questions (plain words)

1. The seating contract lists bridges, rail, fences and lone objects as
   things that keep their own rule. Retaining walls are not on that list.
   Recommend adding one line: "A retaining wall stands with its top at the
   ground it holds back; no group moves it."
2. A retaining wall with only grass on its high side (KATL, by the control
   tower): seat it on that ground like the others (recommended, it rises
   about 1.6 m), or leave it where the pack file puts it?
3. For information, not a decision: the same rule lowers the KATL
   underground-ramp walls by about 6.2 m (today they stand 7 m above the
   apron) and the KLAX Terminal 1 wall by about 2.1 m (its footing goes
   onto the road beside it).
