# Group integrity: architecture review (2026-12-18)

Scout `larchgroup` (Fable, read-only). TWO-ROUND-CAP review under RULINGS 2026-12-07a (8)
for the objective "a building group is seated rigidly as one" (#2448, #2445), after the
misses of `lgroupheights2` and `lgroupheights3` (merged `0eb798fe5`, app 1.0.629).
Code citations are `Ortho4XP/src/auto_patch_v2/...` at `0eb798fe5` unless a sha is given.
Nothing was built. Every number below was read from the owner's 1.0.629 build products,
from registered replay frames, or from a read-only probe of the registered KPHX capture
(section 9 lists each source and what could not be verified).

## 0. Answer in ten lines

1. There are THREE independent ways a group comes apart in the 1.0.629 products, not one.
2. (A) SPJC: the partition never formed groups. `outline_nodes._rows_of` draws a row only
   when its RESOLVED path ends `.obj`; a re-baked pack resolves to `.obj.anchor_bak`, so no
   body is drawn and `outline_groups.labels` silently gives every part its own group
   (1,618 parts -> 1,596 groups; the terminal anchor's 1,210 parts -> 1,193 groups).
   Present since `1aabe5045` (12-12) and in `ce074b046`.
3. (B1) KPHX: one anchor family is torn across outline groups. Membership is per PART; the
   writer cuts the row per group (`G4 multi_group`). 42 families sit at two or more
   displacements, 17 of them over 3 m apart (SkyTrain `skytrain_tracks_4`: 7.24 m).
   Present in the control too (40 families, 11 over 3 m): since the outline groups.
4. (B2) KPHX: the 12-17a frame. A node whose step nothing decides is put at step 0 on the
   ROOT's ground (`group_blocks.py:343`), so it moves by the whole terrain relief between
   its anchor and the root: the T4 corridors drop 7.8-9.4 m (56 rows) while the concourses
   they join take +6.75 m. 368 of 1,844 group rows stand over 3 m from where the pack puts
   them, 167 over 6 m. New in 1.0.629.
5. (B3) KPHX: a row holding one connector/bridge/pit/shell part leaves the group writer
   whole (`group_write._route`, `chain_excepted`); its building-group parts are then seated
   body by body by the old chain (38 rows, 338 bodies).
6. Why the gates missed (B2): what was replayed is not what shipped. On the same capture
   the lane's arm `1df8d2670` picks step 0.00 for the T4 concourses (root pid 86659, "want
   +2.44 margin 1.86"); the shipped merge `0eb798fe5` (with lguideway4) picks +6.75 (root
   pid 35246, "want +3.18 margin 0.39"). The merge was never replayed or built before the
   handover ("No integration builds/drawn gates yet on 0eb798fe5").
7. Why the gates missed (all): the lane gate compares an arm with a control at seven
   hand-picked sites, the control already breaks the rule, no gate has an absolute bar,
   the observer card keys on the same (broken) group relation, and no harness path ever
   sees a re-baked pack.
8. Architecture: ONE group identity made at the partition from atomic BLOCKS (an anchor
   family's connected pieces), ONE frame with no default step, ONE writer contract, and
   ONE hard check after the write (`group_integrity`), read by the build and by a gate.
9. Gate: `tools/harness/group_integrity.py`, absolute bars, run on build PRODUCTS (the
   integration's and the owner's own `Patches/` folder), and a re-baked-pack fixture.
10. Lane plan: one Opus lane, five stages, tool first; six owner calls in section 8.

## 1. Evidence: the products

Owner products (app 1.0.629, engine `0eb798fe5`):

| File | Read |
|---|---|
| `XPTerrainBuilderData/Patches/-20-080/-13-078/o4_v2_rebake_SPJC.json` (12-17 20:40 local) | groups, units, `footprint_groups` |
| `.../-13-078/auto_patch_verify_debug.log:737,759` | the `[groups]` lines |
| `XPTerrainBuilderData/Airport_mod_cache/SPJC Lima by Los Flipantes 3.0 Nueva Terminal XP12/o4_v2_partition_-13-078_SPJC.cache` | the cached `FootprintView` and its outline masks |
| `XPTerrainBuilderData/Patches/+30-120/+33-113/o4_v2_rebake_KPHX.json`, `o4_v2_placement_KPHX.json` (both tiles) | group records, seats, what each row was written as |
| `.../+33-112/auto_patch_verify_debug.log:18073,18118-18123` | groups and step lines |

Replay frames of the miss: `XPTerrainBuilderData/.harness/frames/lgroupheights3/rep/{G_KPHX,E_KPHX}/o4_v2_rebake_KPHX.json`
(control = `ce074b046`+lguideway3, arm = `1df8d2670`), `.../s/cmpGE_KPHX.txt`, `.../run.sh`.

### 1.1 SPJC (mechanism A)

- Log line 737: `1596 group(s) (12 of 2+ parts, largest 6) over 1618 part(s)`; line 736
  `0 link(s) read, 0 cut`.
- Plan: `unit:1` (anchor -12.029084645,-77.116765851; 11 rows `NUEVA TERMINAL/SPJC_LIMANUEVA_xp11_000..010.obj`)
  holds 1,210 parts in 1,193 groups (classes: building 498, isolated 334, soft 247, bridge 114).
  34 of the pack's 35 member rows have an `authored_path` ending `.obj.anchor_bak`.
- The cached view's outline has 27 masks, the largest 313 m2: the terminal was never drawn.
- Read-only recompute: `outline_groups.labels` on the same cached units, each row resolved
  to its live `.obj`, gives 10 groups; the terminal is one group of 1,174 parts, outline
  67,618 m2. (Same result lane lspjc reports, `claude/lspjc 9d3898ab3`.)
- KPHX is NOT this: "KPHX fork test" has 0 `.obj.anchor_bak` (3 backups: apt.dat and the two
  DSFs); its log reads `2275 group(s) (492 of 2+ parts, largest 52204) over 97002 part(s)`.

### 1.2 KPHX (mechanisms B1-B3)

Rows with a part in a seated group (class building or isolated): 1,419.

| How the row was written | Rows |
|---|---|
| one row seat `group` (G4, at `z0 + offset`) | 1,227 |
| cut by G4 | 123 (109 because the row's parts lie in 2+ seated groups; 24 with a piece cut off to its own ground, `terrain_differs g-1`) |
| left to the per-body chain (row also holds a `long_connector` or `bridge` part) | 38 rows, 338 bodies: `one connected group fu:` 163, `footless_own_ground` 65, `welded` 31, `surface` 26, `§16e deck top` 17, `low-side foot` 10, `line node` 6, other 20 |
| `object_floor` | 18 |
| not rewritten | 13 |

Displacement of each group row from the pack's own landing (`unit.anchor_z + agl`), i.e.
`z0 + offset_m - P_u`:

| Build | rows | over 0.5 m | over 3 m | over 6 m | families at 2+ displacements (over 0.1 / 0.5 / 3 m) |
|---|---|---|---|---|---|
| owner 1.0.629 (`0eb798fe5`) | 1,844 | 914 | 368 | 167 | 42 / 22 / 17 |
| replay control G (`ce074b046`+lguideway3) | 1,844 | 967 | 526 | 58 | 40 / 24 / 11 |
| replay arm E (`1df8d2670`) | 1,844 | 904 | 479 | 48 | 42 / 22 / 12 |

The control is not healthy on this reading either (e.g. `JB_KPHX_Building_MainTower` rows
-94.2..+4.0 m in G); "no worse than control" could never state the invariant.

T4 group `g51051` (454 rows, 54 anchor families, root pid 35246 = `employee_park_garage_2`,
frame 339.78, seat 336.416 airside). Offsets in the plan: `+6.75` 233 rows, `0.00` 197,
`-5.70` 14, `-3.78` 6, `+0.07` 4. Who got what:

| Node (anchor family) | step | rule in the log | row's move from its authored landing |
|---|---|---|---|
| `TERMINALPIER_A1..D2`, `T4_*_interior`, `BUILDING_INTERIOR_D*`, `ElevatedWalkway` | +6.75 | contents / contact/margin / apron / elevated | within 3 m |
| `T4CorridorNormal` (33 rows), `T4CorridorMovingWalkway` (19), `T4CorridorAngle` (4), `T4CorridorSmallConnector` (3) | 0.00 | none | -7.5 .. -9.4 m |
| `skytrain_tracks_4` (17 rows) | 0.00 | none | -8.9 m |
| `T4LandsideTermSouth` (14), `T4CenterDetail1` (7) | 0.00 | none | -7.3, -8.8 m |
| `TaxiwayBridgeC` (2), `LIBRARY_BridgeEast1` (6) | 0.00, -3.78 | none | -9.9, -10.5 m |

So the concourses and the corridors that join them are 6.75 m apart inside one "rigid"
group. This is the owner's "concourse pieces seated at different levels".

`skytrain_tracks_4` (ONE anchor family, `unit:609`, anchor ground 345.339): its parts lie
in `g5761` (T3, z0 340.755), `g51051` (T4, z0 336.416) and `g92617` (isolated, 343.656).
Rows `dsf:obj3806..3813@+33-112` are cut `G4 multi_group` and written at 336.416, 340.755
and 343.656: steps of 4.3 m and 7.2 m inside one model, and its T4 part 8.9 m under the
pack's own landing. This is "the whole portion by the garage dropped to the ground".
`skytrain_tracks_5` (rows `dsf:obj12555..12560`) and `skytrain_tracks_3` (`dsf:obj6121..6123@+33-112`)
go to the per-body chain (68, 11, 10, 13, 7 bodies) because they also hold `long_connector` parts.

Taxiway bridges A and B (`unit:639`, `unit:620`, authored landing 337.55 / 338.16) are
members of the T3 building group `g5761` and are written at its zero 340.755: +3.2 m and
+2.6 m in the air. Bridge C is in `g51051` at 336.416, 9.9 m under its landing. (The
class question is the bridge spec's, `claude/lbridgegroup-spec 9a84f7634`; the integrity
question is section 4.)

### 1.3 What was gated is not what shipped (read-only probe)

`frames_of` (`airport/group_frame.py:374`) run on the registered capture
`.harness/frames/lkphxlvl/cap/KPHX.pkl` (credible lidar; outline groups redrawn as
`tools/v2_solve_replay.py:2347` draws them), once per tree:

| Tree | `g51051` root | T4 concourse step line |
|---|---|---|
| `1df8d2670` (lgroupheights3 arm, what the lane replayed) | pid 86659 | `contact/ground +0.00 (files +6.75 want +2.44 margin 1.86)` |
| `0eb798fe5` (shipped: + lguideway4 merge) | pid 35246 | `contact/margin +6.75 (files +6.75 want +3.18 margin 0.39)` |

The shipped tree reproduces the owner's log line `18122` exactly. The lane's own gate file
`s/cmpGE_KPHX.txt` reads `SITE T4W: 622 nodes, max|dz| 0.01` .. `SITE T4E ... 0.00`: at T4
the arm changed nothing, so nothing was judged there. A 0.74 m change in `want` (another
root after the guideway merge, `828aea2fb` / rule L (1)) flips a 6.75 m step on 233 rows.
Both candidates (0 and +6.75) are 2.4-3.6 m from the ground evidence; the rule picks one anyway.

## 2. The paths, at file:line

### A. Shattered partition (SPJC; 20 re-baked packs per lane lspjc)

1. `airport/outline_nodes.py:270-283` (`_rows_of`): `res = o.resolved_path`; a row is drawn
   only if `res.lower()` ends `.agp` or `.obj`; else `continue`. For a pack a previous
   build re-baked, `airport/pack.py:42-47` (`authored_source`) resolves the row to
   `<name>.obj.anchor_bak`.
2. `airport/outline_groups.py:618-622`: the part's placement has no shape (`fs is None`),
   `kind` stays -1; `:691` `lab[i] = q_lab[i]` reads the raster at the part's own point,
   which is empty; `:708` `key = np.where(lab > 0, lab, -(np.arange(n) + 1))` makes each
   unlabelled part a group of its own. No count, no warning, no error.
3. Everything downstream is "correct": 1,596 records, 879 seats, the writer cuts the 11
   terminal files into one file per part (`SPJC_LIMANUEVA_xp11_003__b0..b29_*.obj`).
4. Before `0eb798fe5`: yes, identical code at `ce074b046` (`outline_nodes.py:276-280`)
   and at `1aabe5045` (12-12). The flat frame of 1.0.628 stood each lone part at its
   family's shared authored zero plus one displacement, so it did not show; the per-group
   underside seat of 1.0.629 seats each singleton on its own lowest point (glass -16.6 m,
   road deck +8.3 m, lane lspjc).
5. Why nothing caught it: the harness builds on a fresh `--pack-copy` and replays read
   captures of such builds, so no test, replay or integration build has ever resolved a
   row to `.anchor_bak`; `test_outline_groups.py` builds synthetic `.obj` rows only; the
   observer card takes `footprint_groups` as the truth (`tools/harness/drawn_observer.py:155`),
   so a group of one part is perfectly rigid.

### B1. An anchor family torn across groups

1. The relation is `part id -> group id` (`airport/footprint_view.py`, `outline_groups.py:707-713`);
   the partition's `Unit` (rows on one anchor, "exact to each other", `group_frame.py:9-12`)
   has no standing in it. `split_links` moves parts by plan area (RULINGS 12-17b (L)).
2. `airport/group_write.py:434-450` (`_row_bodies`) groups a row's parts by `gid`;
   `:187-202` (`_rigid_bodies`) keeps two groups in one body only when their heights agree
   within 0.05/0.5 m; else `_write_row` (`:566-577`) cuts the file, `why = "multi_group"` (`:528`).
3. Before `0eb798fe5`: yes (control: 40 families, 11 over 3 m). 1.0.629 made it larger
   where the two groups' zeros moved apart (B2).
4. Why nothing caught it: it is the documented behaviour of G4 (module doc `:26-31`); the
   observer's O1 reads rigidity per view group, so two halves of one model in two groups
   are two rigid groups.

### B2. The frame's default step and its knife-edge pick

1. `airport/group_blocks.py:343` `c.join(root, k, 0.0, "none")` and `:404`: a node nothing
   decides takes step 0 on the root's ground. RULINGS 2026-12-17a (2) says "Never step 0
   by default ... A pair the files cannot decide is listed in the build log". It is listed
   (`group_frame.py:418` `step_lines`) and then seated at 0 all the same.
2. Step 0 is not "unchanged": the row is written at `z0 + 0` instead of at its own ground,
   so it moves by `P_root - P_u` (KPHX relief 339.8 vs 345.3).
3. `group_blocks.py:305-312` (`_pick`): the ground picks only when the nearest candidate
   beats the runner-up by `group_step_margin_m` 1.0 (`law/structures.toml:776`). There is
   no test that ANY candidate is near the ground, so `{0, +6.75}` against a want of +2.4..+3.2
   is decided by which side of 3.375 the sample median falls.
4. `group_frame.py:296-299`: `airside_near` failing is swallowed (`near = None`), which
   would silently class every node landside. Not the cause here; the same silent-fallback pattern.
5. `airport/unit_underside.py:409-418` (`_digest`): the frames are cached with the
   underside maps under a key of the lidar flag and the cluster part sets only; the frame
   also reads the routed airside and the DEM samples. Not shown to have bitten; listed.
6. Before `0eb798fe5`: no. `group_blocks.py` does not exist at `ce074b046`.
7. Why nothing caught it: section 1.3, plus no absolute bar. RULINGS 2026-12-07a (2)
   ("ground may move up to one storey to follow a pack on the model alone; beyond that
   only with an independent witness; otherwise the pack stays as authored and the site is
   listed") is law and is measured by nothing.

### B3. Class routing at the write

1. `airport/group_write.py:98` `_CHAIN_CLASSES = {long_connector, bridge, pit, shell}`;
   `:414-431` (`_route`): ANY part of such a record sends the WHOLE row to the per-body
   chain (`chain_excepted`); also `chain_unseated`, `chain_frame`, `chain_line`.
2. The chain (`placement_plan.build_splits`) has its own groups (`fu:g...`, `one_zero.py:132-142`,
   `placement_family.py`, `footprint_unit.py`) and its own seats (`footless_own_ground`,
   `welded`, `low-side foot`, ...). Parts of a rigid building group in that row are seated there.
3. Before `0eb798fe5`: yes (G4 since 12-07). 4. Why nothing caught it: counted "by why" in
   the log, never compared with the group's zero.

### Process

- `handoff-20261213-master.md` (04:25Z entry): "No integration builds/drawn gates yet on
  0eb798fe5". RULINGS 2026-11-17r's one build per touched airport on the merged code was skipped.
- `lgroupheights3/run.sh`: seven `--site`s at KPHX; `cmpGE_KPHX.txt` lists 157 rows moved
  over 0.5 m, 94 over 3 m, one group +15.5..+98.2 m, all `site None`, none judged.
- Two lanes (lgroupheights3, lguideway4) each replayed alone; their merge changed the root.

## 3. The defect class

Each miss fixed one rule inside a structure that cannot hold the invariant:

- Group identity is a relation on PARTS, written files are ROWS, exactness lives on
  anchor FAMILIES. Three granularities, reconciled at the write by cutting files.
- There are five derived "group" relations and two writers (census, section 5). Any of
  them may disagree with the others without an error.
- Every reader has a silent fallback (own group; step 0; near = None; the chain).
- No statement of the invariant exists in code, so no test or gate can fail on it.

## 4. Architecture

### 4.1 One identity (`model/group_identity.py`, made once in `pack_partition`, after `split_links`)

- BLOCK: the atomic unit. A connected piece of one anchor family (the family's parts
  whose plans touch, `footprint_touch_m`), or the group's `OBJECT_MSL` rows. A block is
  never divided by anything but a JOINT.
- JOINT: a recorded cut from a closed list: `guideway_span` (12-17b), `thin_link` (13a (3)),
  `bridge_deck` (12-18a, bridge spec), `separate_piece` (a visible plan gap inside a
  family, 13f (2)). A joint names its two sides and its kind; `guideway_span` and
  `bridge_deck` joints are CONTINUOUS (the warped body meets each side at that side's
  final zero, 12-17b (5)); `thin_link` and `separate_piece` may step.
- GROUP: union-find over outline labels AND blocks. A block touching two outline groups
  merges them unless a joint from the list separates them; then the block is split AT the
  joint, at the identity, and the two sides are two blocks. Never by part majority.
- The record: `part -> (gid, block)`, `row -> ((gid, block, parts), ...)`, the joints,
  the class per group. `footprint_view.plan_groups / cut_view / cut_groups / group_seats`
  and `group_routing.seat_groups` become views of it (same contracts, one source).
- ACCOUNTING, hard: every partition part has exactly one of {group, free line, ground,
  joint body}. A part whose row has readable solid geometry and drew no node is an ERROR
  (`outline_groups.py:621/691`: today's silent fallback), not a group of one. `labels`
  returns `undrawn_rows`, `unlabelled_parts`; both are 0 or the partition raises.
  (Mechanism A: at SPJC 34 of 35 pack member rows resolve to a backup and are undrawn. A count of groups against parts is
  not a safe test: KLAX-type packs of scattered objects legitimately have many singles.)
- Resolution: `outline_nodes._rows_of` judges the row by `pack.live_path_of` and READS
  the authored bytes through `authored_source` (lspjc's fix), one helper, used by every
  reader that tests an extension.

### 4.2 One frame (`airport/group_frame.py`, per group, per BLOCK)

`offset(block)` with a provenance from a closed list, in this order of trust:

1. `exact` (same anchor; MSL rows): the pack's numbers.
2. `floor` (12-17a (2)): the files' level, accepted only when CONTACT CLOSES: at the
   touching boundary the two blocks' faces still meet (their height intervals overlap
   within the storey bar) under that step. This is the ruling's own first criterion
   ("where the blocks' floors meet ... edge to edge"), made a check on every chosen step.
3. `ground pick` (12-17a (2')(b)): only when the winning candidate is itself within the
   margin of the ground evidence, not merely nearer than the runner-up.
4. `authored`: nothing decides. The block keeps the relation the pack gives it when
   X-Plane draws it unaided (its own landing against the root's), and is LISTED. Never 0.
   (Owner call 1: this is the one place the DEM under an anchor is read, and it amends
   12-13d (1) for undecided pairs only.)

BOUND (RULINGS 2026-12-07a (2), already law): a block whose written zero would stand more
than one storey (`low_level_min_step_m` 3.0) from its authored landing, with no second
witness, refuses the step that put it there and falls to `authored`; listed.
No `try/except` fallback in the frame's inputs; the frame's cache key carries every input it reads.

### 4.3 One writer contract (`airport/group_write.py`)

- Every part of a seated group is written by G4 at `z0(gid) + offset(block) + row lift`.
  Nothing else may set its height.
- Routing is per PART by the identity, not per row: a row holding a joint body is cut AT
  the joint; only the joint body goes to its mechanism (deck warp, bridge code, pit), and
  its ends are pinned to the two sides' final zeros.
- `multi_group` cuts survive only at a `separate_piece` or `thin_link` joint. A cut with
  no joint is an error.
- The per-body chain keeps the classes that are not rigid groups (soft, free lines,
  self-placed lone rows, pits and shells per 12-04a (6)) and never sees a rigid part.

### 4.4 One check (`airport/group_integrity.py`, called once in `placement_write` after `write_groups`, before the DSF is written)

Pure function of (identity, frames, seats, what was written). It returns a card and the
engine raises on a hard line:

| Line | Statement | Bar |
|---|---|---|
| G0 accounting | undrawn rows, unlabelled parts | 0 (hard) |
| G1 atomic block | blocks written at more than one displacement | 0 (hard) |
| G2 rigid write | parts of a seated group whose written zero differs from `z0 + offset(block)` | 0.01 m (`RIGID_M`), 0 over (hard) |
| G3 one writer | parts of a seated group written by the chain | 0 (hard) |
| G4 joints | cuts with no joint; continuous joints whose end step exceeds 0.05 m | 0 (hard) |
| G5 storey bound | blocks over one storey from their authored landing with no witness | 0 (hard); each witnessed one listed |
| G6 undecided | blocks on `authored` provenance | listed, count on the scorecard |
| G7 contact closure | touching block pairs whose faces part by more than the storey bar | 0 (hard) |

The same module is the gate's library (section 6), registered in `check_grade.LAW_FAMILIES`
as CLAUDE.md requires for new checks. What a hard line does in a user's build is owner call 4.

## 5. Consumer census (RULINGS 2026-08-30l): every pass that reads a group relation

| # | Reader (file:line) | Reads today | After |
|---|---|---|---|
| 1 | `airport/pack_partition.py:904` | makes `FootprintView` via `outline_groups.labels` | makes the identity; raises on G0 |
| 2 | `pipeline/build.py:337`, `planar/cluster.py:168`, `tools/v2_solve_replay.py:2347-2377` | `split_links` (three call sites, the replay's its own) | one function; the replay calls the build's |
| 3 | `airport/group_routing.py:57-60,133` | `plan_groups` + `cut_view` -> seat groups | view of the identity |
| 4 | `constraints/group_seat.py:965` | seat groups -> one `z0` per group | unchanged contract; reads identity classes |
| 5 | `planar/build.py:675` | `seat_plan` for the pad slicer | view |
| 6 | `planar/group.py:434` | `plan_groups` -> clusters and pads | view; cluster = group or block, never re-derived |
| 7 | `planar/deck_carve.py:390`, `airport/placement_family.py:183`, `footprint_view.py:614` | `cut_groups` (connector cut, re-derived per caller) | joints of the identity |
| 8 | `airport/group_frame.py:386,403` | seat groups; nodes = `Unit` | nodes = BLOCKS; provenance; bound |
| 9 | `airport/unit_underside.py:317,375,409-418` | `frames_of`, `cluster_lifts`; cache key lidar + clusters | same frames; full cache key |
| 10 | `airport/group_record.py:499-517,947` | seat plan + frames -> records (`members[].offset_m`) | records carry `block`, provenance, joints |
| 11 | `airport/rebake_plan.py:388`, `model/rebake.py:469-522,714` | publishes `footprint_groups`, `groups` | publishes the identity (blocks, joints, counters); plan version bump |
| 12 | `airport/group_write.py:414-450,633` | records; `_route` per row; cuts per gid | section 4.3 |
| 13 | `airport/placement_plan.py:530-571` | `plan_groups`, `cut_view`, `group_seats` for the per-body chain | the non-rigid remainder only |
| 14 | `airport/one_zero.py:142`, `footprint_unit.py:336-358`, `placement_family.py:138-183`, `open_frame_seat.py:339-370`, `placement_body.py:80,452` | chain's own groups (`fu:g`), one zero per (root, frame) | unreachable for rigid parts (G3) |
| 15 | `airport/isolated_seat.py:379,416`, `soft_group.py:75-80` | `plan_groups` | view |
| 16 | `airport/line_node_seat.py:25-29`, `pier_line.py`, `connector_warp.py:134`, `connector_track.py:231-319` | cut view groups, guideway members | joints `guideway_span`; ends pinned |
| 17 | `airport/object_defs.py:72` | `footprint_groups` for the 12-07b counter | identity; cut reasons = joint kinds |
| 18 | `placement_write.py:253` | calls `write_groups` | then `group_integrity.check` |
| 19 | `tools/harness/drawn_observer.py:155,245` (O1) | `footprint_groups` as the truth | identity blocks; absolute lines of 4.4 |
| 20 | `tools/outline_census.py`, `tools/group_census.py` | view groups | unchanged, plus G0 |

Heightfield emittability: none of this adds a region or a surface constraint; pads keep
reading the group outline (row 6). The apron bound of 12-17a (4) is untouched.

## 6. The gate

`tools/harness/group_integrity.py PATCHES_DIR ICAO [--json OUT]` (new; INDEX row with it).
Reads only what a build leaves: `o4_v2_rebake_<ICAO>.json`, `o4_v2_placement_<ICAO>.json`,
the verify log. Prints the card of 4.4 with ABSOLUTE bars; exit 1 on a hard line. No control.

Red baseline it must reproduce on today's products before any source change (the lane's
first stop): SPJC G0-proxy 1,193 groups in one 1,210-part family; KPHX G1 42 families
(17 over 3 m), G3 38 rows / 338 bodies, G5 368 rows (167 over 6 m), G6 11 `none` nodes (probe on the capture; the owner's log lines 18119-18123 list them).
(G0, G4 and G7 need the plan's new counters and geometry; on old plans they print NOT MEASURED.)

Where it runs:

1. In the build: the engine writes the card into the verify log and the JSONL stream, so
   an owner build carries its own verdict.
2. Integration (17r): on each touched airport's tile build products, beside the drawn
   gate. Required for a handover; a "build now" ask does not waive it (owner call 5).
3. The owner's products: after every owner build of a handed-over app the master runs it
   on `<data root>/Patches/<tile>` (read-only, seconds) and records the card with the sim read.
4. RE-BAKED PACKS: `build_airport.py --pack-copy` gains a second pass on the same copy
   (the pass that sees `.anchor_bak`); the gate runs on the second pass. Twin test in
   `tests/auto_patch_v2/test_outline_groups.py`: the synthetic scene with every row
   resolved to `<name>.obj.anchor_bak` gives the same groups as without.
5. Merges: two lanes touching the identity, the frame or the writer are replayed TOGETHER
   on the merged sha before the integration build (section 1.3).

## 7. Lane plan (one Opus lane, effort high; base `claude/project-thread-bail0q` + lspjc + lbridgegroup as landed)

Brief cites RULINGS 2026-12-07d, 12-13a/d/f, 12-14c/d, 12-17a (+amendments), 12-17b,
12-18a and this review. Never raise the lane cap; delete scratch builds on report.

| Stage | Work | Evidence | STOP when |
|---|---|---|---|
| S0 | the gate tool only, no `src` change | red baseline of section 6 on the owner's SPJC and KPHX products | a baseline number differs: report, do not continue |
| S1 | G0 accounting; `live_path_of` resolution (fold lspjc); `.anchor_bak` twin; second-pass harness option | SPJC replay on a re-baked copy: terminal one group; G0 = 0 at the 20 re-baked packs' partitions | any pack still has undrawn readable rows |
| S2 | identity: blocks, joints, merge rule; views for rows 3-7, 13-17 of the census | KPHX: G1 = 0; group count and joints listed against today's; KATL, OMDB, LGAV, CYYZ, KLAX, KSEA, CYVR, HECA replays | a merge joins two terminals the owner drew apart, or the object-definition counter (12-07b) grows: report with the list |
| S3 | frame per block: no default 0, contact closure, pick needs a near candidate, storey bound, full cache key | KPHX T4: corridors and concourses within the bar of each other; G5 = 0 unwitnessed; G6 list | G5 cannot reach 0 without an owner call (1 or 2): report the list |
| S4 | writer contract; `group_integrity.check` in `placement_write`; observer O1 on blocks | G2 = G3 = G4 = 0 on every replay; airside census no new violation (12-07a (1), R7.2) | the chain still receives a rigid part |
| S5 | wiring: verify log + JSONL card, integration step, INDEX rows, `LAW_FAMILIES` | products gate green on the merged replay set | - |

The lane stops at replay evidence (17r). Integration then builds each touched airport
once on the merged sha, twice on the same pack copy, and runs the products gate and the
drawn gate. This is the third round on this objective: a miss at any stage goes to the
owner with the card, not to another spec.

Not in this lane: bridge and tunnel classes (lbridgegroup, 12-18a), the HECA rail (#2447,
lhecarail), guideway root (lguideway6). They land as joint kinds; the lane takes their
merged state as its base.

## 8. Owner calls (recommendation first)

1. A piece whose level against its neighbours the pack's files cannot decide: where does
   it stand? RECOMMEND: where the pack itself would put it (its own ground, as X-Plane
   draws it), moved with the group, and listed. Never at the group's lowest building's
   ground. Today it takes that ground (KPHX T4 corridors, -8 to -9 m).
2. KPHX T4: the files say the concourses stand 6.75 m over the central buildings' ground;
   the terrain says about 3 m. RECOMMEND: a file level is used only where the pieces that
   join the two (corridors, walkways) still meet at that level; where they do not, the
   pair is undecided (call 1) and listed. The alternative is to hold 6.75 m and cut the
   landside ground about 3.4 m down to it.
3. One model (one anchor) lying in two groups: RECOMMEND: its connected pieces never
   part; the two groups become one, unless the piece between them is a rail or
   people-mover span, which is tilted between its stations with no step at either end.
   Pieces of one model with a visible gap between them (KPHX `BLD_47`: 25 separate
   buildings) may each sit on their own ground.
4. When the build's own check finds a group that would come apart: RECOMMEND: in a user's
   build that group is left exactly as the pack authored it and named in the build
   report; in our integration the build fails. A pack whose objects cannot be read at all
   (the SPJC case) gets no object changes for that airport and a clear message.
5. No app is handed over without one build per touched airport on the exact merged code
   and the new check on its products, also when a build is asked for at once (1.0.629
   skipped it). RECOMMEND yes; cost about one build per touched airport.
6. A piece standing more than one storey (3 m) from where the pack puts it, with no second
   witness, is a failure of the check (your 12-07a rule (2), never measured until now).
   RECOMMEND yes. KPHX 1.0.629 has 368 such rows.

## 9. Sources and what was not verified

- Verified by reading or recomputing: everything in sections 1 and 2 with a file, line or count.
- Probe: `group_frame.frames_of` on `.harness/frames/lkphxlvl/cap/KPHX.pkl` with source
  exported from `0eb798fe5` and from `1df8d2670` (no build, no write; 152 s and 159 s).
- NOT verified: that the replay arm's flat T4 came from the same root difference inside
  the full replay (shown on `frames_of` alone, same capture); which lguideway4 commit
  moves the root (`828aea2fb` is the candidate, not bisected); the 20-pack re-baked list
  (lane lspjc's, relayed by the master); the lspjc fix itself (`9d3898ab3`, not read);
  whether the stale frame cache key (2.B2.5) has ever served a wrong frame; the sim
  appearance of any number here (products only); CYYZ (#2446) and HECA (#2447) products.
- The displacement table reads the +33-113 plan with both tiles' placement files; split
  bodies are attributed by `anchor_reason`. Per-body heights of chain bodies against the
  group zero were not reduced to one number (the body's `y_zero` convention differs by
  class); the row and body counts are exact.
- The capture's pack differs slightly from the owner's (parts 96,357 vs 96,367, members
  4,018 vs 4,019).
