# Groundside is free: rigid airside groups, free roads / lots / unconnected buildings

Scout lgroundfree (Fable), 2026-12-10. Design spec only: nothing built, replayed or
implemented. Code read at beta12-int f9652b9a9 (this worktree). `S/` =
`Ortho4XP/src/auto_patch_v2/`, `T/` = `Ortho4XP/tools/`. Everything not measured here is
listed in section 9. Owner statement (2026-12-10T14:15Z) is quoted in the brief; proposed
RULINGS text in section 1.5 (to be recorded as 2026-12-10c by the implementing lane).

## 0. Short version

AMENDED for the owner's addition of 2026-12-10T14:22Z ("a solve similar to how we solve
airside ... tracing the road network from airside building groups out to the airport
boundary, which then pulls the elements along the way, like building pads ... eliminate
sharp peaks, steps in roads, and place walls and banks at plausible places"): SECTION 2A
is the mechanism of record. It replaces 2.0's distance band with a TRACE and splits 2.4's
one zone solve into a network solve and a pulled solve; sections 2.1-2.3, 2.5-2.7 stand
as its parts. Section 4A is the plausibility test (roadstep, navscore, the local critic).

- The owner's law needs NO new solver. The engine already has the three pieces; they are
  applied to the wrong population and in the wrong order:
  1. the seat source of every group (`S/constraints/group_seat.py:27-55`: `airside`,
     `held`, `groundside`, `ground`, `isolated`) IS "connected to airside or not";
  2. a road's vertical alignment is already a closed-form ramp along ROUTE distance from
     its contacts, design 5 %, steepening only as far as needed, floor = the clamped DEM
     (`S/airport/road_ramp.py:1-70`, §37 (6); `road_descent.descend/climb`);
  3. a subset of the map is already re-solved against constants by the existing design
     solve (`S/pipeline/late_stage.py:1-25`, `solve_late_stage`, followers / fixed sets of
     `S/pipeline/stage_one_map.py`).
- Why HECA fails today (and why P0 failed): (a) EVERY pad and every lot is a road contact
  (`road_ramp._contacts` :433, `law/tables.contact_roles` :114 + `[road_contact]
  extra_roles` = lot), so unconnected buildings and lots hold the roads; (b) a road inside
  a lot or gap piece has no ribbon and therefore no alignment (`S/classify/lot_roads.py:1-16`;
  review M4); (c) the gap pieces between the T3 platform and the roads are solved LAST
  against roads already frozen about 10 m lower (`late_stage.py:4-12`). P0 kept (a)-(c)
  and only replaced the last solve, so 233 conflicts were between two FIXED things.
- The mechanism (section 2): classify RIGID / FREE once; derive ONE region, the GROUND
  ZONE, where a rigid level and the ground disagree by more than the bank can hide; inside
  it (Z1) every mapped road gets a route, through lots and gap pieces too; (Z2) only RIGID
  levels and the DEM at the zone exit / patch edge are contacts; (Z3) the alignment is
  §37 (6)'s own envelope; (Z4) ONE extra last-stage solve (`solve_late_stage`) with the
  zone's roads, lots and free pads as followers; (Z5) the gap cut, pad roads, car lots and
  G3b pads then run unchanged on the new constants; unconnected groups are read on the
  solved surface as today.
- An airport with an empty zone is byte-identical by construction: that is the certified
  airports' protection, measured in R0 before any code.
- The premise is NOT yet measured: whether the kerbs are reachable in the run the roads
  have once only rigid things are fixed. R0 (3-4 h, no production code) answers it and is
  the go/no-go for the rounds after it.

## 1. Law

### 1.1 Classes (every groundside thing is exactly one)

| class | members | data it is read from (existing) |
|---|---|---|
| AIRSIDE | every stage-1 vertex | `S/solve/design_stage.py:27` `stage_split`, `design_roles.airside_stage_vertices` |
| RIGID GROUP | a non-excepted group record whose seat source is `airside` (door line) or `held` (a pad the airside solve welded) | `GroupSeat.source`, `group_seat.py:27-36`; report `by_source` |
| RIGID PAD | a pad face owned by a rigid group (`GroupSeat.faces`), its registered levels / landings (`kept` = `landing`), and any pad face sharing a ring vertex with a stage-1 face (the geometric fallback for a pad no group owns) | `group_seat.py:127-142`, `model.platform.held_levels` |
| STRUCTURE | bridge, deck, tunnel, trench, portal, pit, shell, long connector (record `cls`, `S/airport/group_record.py:10-27`) | unchanged: seated by their own code, fixed here (see Q1 for connectors) |
| FREE ROAD | every mapped vehicle road not on airside pavement, with its vertical alignment | the road layer's feeds (`T/harness/drawn_roads.road_lines`): the instrument and the mint must read the SAME lines |
| FREE LOT | lots, groundside pavement, car lots (`LOT_ROLES`) | roles |
| FREE GROUP | group with source `groundside` / `ground` (and their pads, G3b pads included): one rigid body, one offset (12-08l), riding the solved ground | `group_seat.FREE` :108 |
| FREE GROUND | gap pieces, collars' outer ground, bands, open ground | refs |
| BOUNDARY | the patch edge and everything beyond the zone band: the DEM | `solve/design.py:24` |

"Connected to airside" is therefore not a new test: it is rules 1-2 of the seat order
(12-07a (4), 12-07d principle 6). `isolated` bodies stand on airside pavement and are
read on it (unchanged). No shape is classified (12-08l). No airport, pack or coordinate.

### 1.2 Who yields
RIGID and AIRSIDE never move for the groundside (airside is king, unnarrowed). Between
two RIGID levels a free road cannot join inside its caps, nothing rigid moves: the site is
a listed RIGID CONFLICT (section 2.3). Everything FREE yields in this order: road
continuity first, then lots, then free groups (they ride), then open ground.

### 1.3 Numbers (all existing keys; none added except the two marked NEW)
design grade 5 % (`emit.toml:282 ramp_grade`); road cap 10 % (`rulesets.toml:57`); road on
steep ground 20 % (`rulesets.toml:68`, #2122); bank 1:3 (`emit.toml:886`); bank width 15 m
(`platform_collar_max_m`); storey 3.0 m (`low_level_min_step_m`); headroom over a road
5.0 m (`structures.toml:18 clearance_m`); visible on ground 0.5 m. NEW: none required if
Q2/Q4 are answered as recommended; `[ground_zone]` holds only references to these keys.

### 1.4 What it supersedes / subsumes
- 12-09o (kerb forecourt) and 12-09p (road-knife ramp), both only on `origin/claude/lhecakerb`
  (not in beta12-int; `docq.py ruling 2026-12-09o` misses here): SUBSUMED. The kerb reach
  is a rigid contact (2.2); a declared step never crosses a road because the road is its
  own corridor (2.1). Do not merge lhecakerb's `gap_forecourt` / `gap_road_ramp`.
- 12-07d principle 10 (ground follows a pack on the model alone up to one storey): for a
  RIGID group the airside contact is the witness and the ground adapts by any amount; for
  a FREE group the pack follows the ground instead. Principle 10 keeps its text for
  structures.
- 10-13d/f (`pad_shift_max_m` 0.5, "only a free-standing pad shifts"): inside the zone a
  FREE group's pad takes the whole remainder; a rigid pad none.
- 10-14a (2) "roads inside a lot are the lot": stands outside the zone; inside it a route
  is its own corridor (Q3).
- 12-09q (graded levels only for wall-enclosed groups) stands unchanged.
- 10-14c (5) run-out, 10-03e collars: stand; they are regions of RIGID landings.

### 1.5 Proposed RULINGS text (2026-12-10c, OWNER)
"If the object groups are right the airside is solved, and every building group connected
to the airside is rigid with it. The groundside (roads with their vertical alignment,
lots, building groups not connected to the airside, open ground) is adapted however is
necessary to make a plausible, navigable environment between the rigid groups and the
patch edge, where it matches the elevation data. RULED: classes of spec
groundside-free-20261210 §1.1; only airside, rigid pads and structures are levels a road
or lot is held to; a free group rides the solved ground as one body; a step stands only
at a rigid wall, an authored wall or a listed rigid conflict, never across a mapped road."

## 2. Mechanism

### 2.0 The ground zone (ONE derivation site, 08-30l (a))
New `S/airport/ground_zone.py` (airport layer: geometry + levels, no rows), run once
after the group seat (levels of rigid pads are `z0 + y_k`, known between the stages) and
the base stage 2. SOURCE: a rim station of a rigid pad / landing whose level differs from
the base ground beside it (the base solve's own value at the nearest free face, not the
raw DEM) by more than what its bank hides: `platform_collar_max_m x bank_slope` = 4.95 m,
or one storey 3.0 m (R0 picks one from the census of all captures, principle 19; 12-09o
used the storey). ZONE: the free cells within `|dz| / ramp_grade` (10 m -> 200 m) of a
source, measured along the ground (not across airside or through a rigid pad), clipped to
the patch. Published: `PlanarMap.ground_zone` (rings, sources, class counts) and the
sidecar key `ground_zone`. Empty zone -> every later step is skipped and the patch is the
control's byte for byte.

### 2.1 Z1 routes: every mapped road in the zone has a corridor
Where a mapped road line runs in the zone inside a lot, a gap sheet or a free pad's
set-back and no ribbon exists, a ribbon cell is minted for it BEFORE the gap mint (which
already subtracts every standing cell, `S/classify/gap_mint.py:5-12`) and cut out of the
lot (the one exception to `lot_roads`, at its derivation site). Same ribbon ref family
(`is_osm_ribbon_ref` true: 25 readers class it with no edit), half-width as the ribbon's.
Only where needed: a stretch is minted only if its alignment target (2.3) leaves the
host's base level by more than 0.5 m; elsewhere the lane stays lot. Plan geometry is the
mapped line, never altered: no switchback is invented.

A ROUTE UNDER A RIGID PAD (the lt2glass finding: `building5` at about 98.6 over the curb
road at about 91 under the elevated T23 drive, 30.114161,31.397447): a mapped road that
enters and leaves a rigid pad's plan, where the group's underside over the corridor
stands `clearance_m` or more above the route's target, is the witness that the pad there
is a deck over free ground (12-07d principles 7-8). The corridor plus stand-off is cut
out of the pad at the pad's derivation (near-fits to read first: `S/planar/pad_cut.py`,
`S/planar/reach_under_covers.py`, `upper_pads`); the step stands at the building line.
The group stays rigid; no part of it is taken apart.

### 2.2 Z2 contacts: only what is rigid
At `road_ramp._contacts` / `reach_contacts` (`S/airport/road_ramp.py:239,433`), for zone
routes: a contact is (1) an airside vertex (as today), (2) a structure end (as today,
§34), (3) a RIGID pad's ring where the route comes within its half-width (the kerb reach;
level = the pad's solved level), (4) the zone exit: the route's own base level where it
leaves the zone, and the clamped DEM at the patch edge (BOUNDARY). A lot, a free pad, a
gap part and a collar toe are NOT contacts in the zone. Contact levels are solved
constants here (stage 1 and the seat are done), not the pre-solve estimates of
`road_ramp.py:62-70`.

### 2.3 Z3 the alignment (no search, no QP)
§37 (6) as written: from every contact along walked route distance `s`,
`target = min(max(clamp, descent), climb)`, design 5 %, steepening only where the run
cannot meet the floor or the next contact, at the smallest grade that does
(`road_ramp.py:11-45`; `geom/ramp_grade.grade_envelope`). Ladder when the run is short:
5 % -> 10 % -> 20 % (the steep-ground cap, Q2) -> RIGID CONFLICT: the pair of rigid
stations, the run, the missing height; the road keeps the ladder's top grade and the
remainder stands as ONE declared step at the junior contact's wall (rank: airside >
structure > landing > kerb reach; a kerb reach reverts to a wall the road passes, P0's
"unreached kerb"). Junctions: the envelope is taken on the route graph (the function
already walks the ribbon graph, `_graph` :495), so two roads meeting agree. The target is
a function of (route, station) alone, so it is known BEFORE the solve and the gap cut
can read it.

### 2.4 Z4 the zone solve (existing solve, rows freed)
One more mode of `run_last_stages` (`late_stage.py:666`), FIRST of the last stages:
followers = the zone's ribbon vertices, lot vertices and free-pad vertices not shared
with a rigid or airside face (`late_followers`' held rule); fixed = every other level;
rows = stage 2's own rows with a follower in them (`late_constraints`) with the ramp
targets and their hard ceiling re-derived per 2.2-2.3, the lot rows, pad-flat rows (a
free pad stays one flat plane; its level is free), and `pad_road_reach` with the zone
rule of 1.4. Solver: `solve.design.solve_late_stage`, unchanged. Unknowns are map
vertices of the zone (thousands), not grid nodes (P0: 456,024).

### 2.5 Z5 everything after, unchanged code on new constants
`late_stations` reads the zone's solved roads and lots; `terrace_cut` groups them; a
knife cannot cross a route because the route is not part of the piece. Pad roads, car
lots, G3b pads (`group_pad_stage`: seat read once on the standing surface), publication
(`group_publish`: free groups read `median(S - y)` on the final surface) run as today.
Free groups therefore re-seat with no new code; the object stage reads the same plan.

### 2.6 Why this frees P0's failures
- 233 STANDING CONFLICTS were pairs of rank <= 3 welds with ribbons, lots and unconnected
  pads held (P0 design 2.3 rule 2: "E0 cannot fix it; E1 frees the ribbons"). Under 2.2
  only rigid-rigid pairs can conflict. How many of the 233 are rigid-rigid is NOT known
  (the P0 table by rank pair is not in the frames); R0 counts them.
- 74 UNREACHED KERBS: P0's run was the gap piece (tens of metres) between the kerb and a
  ribbon frozen near 91 m; 10 m needs 100 m at 10 %, 200 m at 5 %. Under 2.2 the run is
  the route out to the zone exit or the next rigid contact. Whether that run exists at
  each kerb is R0's number.
- Walls 190 %: generated walls stood between frozen neighbours. Here the only steps are
  rigid walls, authored walls and listed conflicts; the gap knives that remain are
  between level groups of designed roads.
- QP 12.7x slower / no convergence: no grid QP exists in this design.

### 2.7 What is deliberately not in it
No grid field, no TIN minter, no new face class (heightfield emittability: every new
face is a ribbon or a cut part of an existing lot / pad, triangulated on its ring as
today). No change to stage 1, the seat order, the object stage, or any airside row.

## 3. Consumer census (08-30l): every pass reading the rigid / standing set

| # | pass (file:line) | reads today | change |
|---|---|---|---|
| 1 | `S/constraints/group_seat.py` `seat_groups`, `pin_pads`, `FREE` :108 | seat sources; pins pads of rules 1-2 | publishes `rigid_gids` in its report; no behaviour change |
| 2 | `S/solve/design_stage.py:27` `stage_split` | airside columns | none |
| 3 | `S/airport/road_ramp.py:433` `_contacts`, :239 `reach_contacts`, :890 `road_ramp_targets` | every airside-side face incl. EVERY pad; lot via `extra_roles` | zone routes: rigid-only contacts, kerb reach, zone exit (2.2); ladder (2.3) |
| 4 | `S/law/tables.py:114` `contact_roles` | the contact role set | table unchanged; the zone filter lives at row 3's site only |
| 5 | `S/airport/road_profile.py` (core clamp = floor) | ribbon routes | routes extended over minted corridors |
| 6 | `S/classify/lot_roads.py`, ribbon mint (`classify/roles`, `planar/ribbons` pass C) | "a road in a lot is the lot" | zone corridors minted (2.1) |
| 7 | `S/classify/gap_mint.py` | sheet minus standing cells | none (corridor stands before it) |
| 8 | `S/planar/pad_cut.py`, pad mint | pad outlines | corridor under a rigid pad cut out (2.1, R4 only) |
| 9 | `S/pipeline/stage_one_map.py` `late_fixed` / `late_followers` / `late_constraints` | last-stage sets | new follower set "zone" (2.4) |
| 10 | `S/pipeline/late_stage.py:80` `late_stations`, :68 `_class_of`, `_RANK` | standing rings as stations (road, apron, pad, lot, band, structure) | none in code; zone levels are the new constants. A free pad stays a PAD station AFTER the zone solve |
| 11 | `S/classify/gap_terrace.py` `level_groups`, `terrace_cut`; `S/constraints/gap_follow.py` | stations | none |
| 12 | `S/constraints/pad_road_reach.py:218` `free_standing_pads`, `pad_shift_max_m` | which pad may shift, 0.5 m | zone: free group's pad takes the remainder; rigid none |
| 13 | `S/constraints/pads.py` `pad_frontage_level`, pad datum | pad plane fit to frontage | free pad in zone: frontage = route level (existing rows, new constants) |
| 14 | `S/pipeline/lot_follow.py`, `S/solve/follow_stage.py` | lot follows its pad, pad held | zone lots are solved in Z4 with the roads; the follower pass must skip them (else a free pad leads its lot twice) |
| 15 | `S/pipeline/lot_neck.py`, `neck_release.py` | road leaving a lot climbs with its group | read the zone's road level; check order against Z4 |
| 16 | `S/planar/landing.py` collars, `S/constraints/platform.py` bank rows, `ramp_runout` | banks of landings | none; a collar toe is no contact (2.2). Review M2's mitre spikes (R-round, branch lhecaround, not in beta12-int) still feed wrong PAD stations: land R-round first |
| 17 | `S/pipeline/car_lot_stage.py` | gap piece and pad road are standing | none |
| 18 | `S/pipeline/group_pad_stage.py`, `group_pad_weld.py` (`held_host_roles`), `S/constraints/group_publish.py` `SolvedReader` | standing surface, seats blind to pads | none; free groups in the zone move with the ground (intended; 12-07d template table 4) |
| 19 | `S/airport/placement_read.py:177` `_banks_as_platform`, object stage (`auto_patch/object_rebake` via the plan's `group_seats`) | seats | none |
| 20 | `S/pipeline/ribbon_steps.py`, `terrace_witness.py`, `band_road_wall.py`, `kerb_publication.py`, sidecar `terrace_joints` | declared steps | rigid conflicts published as declared steps beside the road; new sidecar key `ground_zone` |
| 21 | `S/verify/*`, `T/check_grade.py`, `T/harness/census_class.py`, `T/v2_late_read.py` (readers of `late_fixed`, `late_followers`, ribbon refs) | classes for the census | zone stage named in the late report; groundside rows reported, never gated (principle 16) |
| 22 | `T/harness/drawn_roads.py`, `roadstep.py`, `drawn_navscore.py`, `drawn_gate.py` | road lines, steps | none; a declared step on a road still counts (12-09p) |
| 23 | `T/v2_solve_replay.py` (`--late-from`, `--solved-out`) | two-pass replay | carries the zone stage; `--zone-read` (R0's read, promoted on second use) |
| 24 | `S/solve/ground_band.py` | DEM hull | none |
| 25 | `auto_patch/provenance.py` config digest | law keys | a `[ground_zone]` table invalidates built patches once |

Not re-read line by line: rows 13-15, 20-21 (listed from headers and greps).

## 4. Go / no-go bars (fixed before any arm is read)

R0 GO (premise), all three: (a) zone non-empty at HECA and its sources include the T3
block; (b) with rigid-only contacts, at least 80 % of T3's kerb reaches (R 600 m) are
joinable at <= 10 % and at least 95 % at <= 20 % in the run they have; (c) rigid-rigid
conflicts on routes at T3 <= 10 (P0: 233 standing). A miss on (b)/(c) means the plan
geometry itself cannot carry the law: stop and take Q2 to the owner with the numbers.

HECA (replay, patch-level `roadstep.py`, CTL = beta12-int at the pinned sha; integration
drawn gate once, 11-17r), sites gantry=30.111544,31.39146,150
G4319=30.1116804,31.3928104,150 AWN=30.1118429,31.3935263,150 T3=30.1116,31.3930,600
T2glass=30.114161,31.397447,60:
1. T3: road steps over 0.5 m fall by >= 80 % in count and in sum against CTL (reference
   38 / 98.5 m at c058933d2, learth1 R0); every remaining one is a listed rigid conflict.
2. gantry, G4319, AWN: count, sum and max each <= CTL (drawn reference on 84676a12c:
   AWN 3.41; ways -1090 3.06, -3979 2.09), and no step over one storey.
3. Zone routes: 0 samples over 20 %; over 10 % only on listed ladder stretches; 0 knife
   or generated step across a route.
4. T2glass (R4 only): unit:46 foot residual from -7.71 to within 0.5 m; reported, not a
   no-go for R1-R3.
5. Navscore `roads` family, patch surface: at most 50 % of CTL (reference 1710.9;
   P0 2672.4); drawn card at integration better than b12h's.
6. Airside and rigid: 0 stage-1 nodes differ; every rigid group's `z0` within 0.01 m of
   CTL; no new airside violation; object-count counter unchanged (12-07b).
Certified (KEGE BIKF OMDB LGAV KDEN KBIL PHLI LDSP KATL; captures: `lb12r2/cap/` KEGE
BIKF OMDB LGAV KDEN, `lhecaround/KBIL.pkl`, `lb12r1/cap/` PHLI KATL, `lb12base/cap/LDSP.pkl`):
7. Empty zone -> patch identical to CTL (hash of the body). Non-empty zone -> row 6, plus
   no road step over 0.5 m that CTL lacks, navscore not worse, free groups reported by the
   12-07d template (table 4, never gated). "0 movers" is NOT the bar for free groups.
Wall time: 8. zone derive < 1 s at an empty-zone airport; at HECA the zone stage adds
<= 15 % of CTL's `late_stage` clock (183.5 s niced -> <= 28 s), 3 foreground runs,
median, `O4_DEV_NICE=0`. HECA is already over the 60 s budget (848 s ledger), so any
+1 % (8.5 s) needs the owner's written approval (Q5).
NO-GO: rows 1 or 5 miss after R3 -> this is the third miss on the HECA objective: stop,
owner. Rows 6-7 miss -> defect, fix, not a verdict.

## 5. Rounds (Opus lanes, spec-first, narrow; estimates are wall-clock)

SUPERSEDED for the mechanism and the rounds by `docs/specs/groundside-network-spec-v2-20261210.md` (one-miss review of lgfr2; navscore bar ruled RULINGS 2026-12-10f).

| round | effort | work | files | wall |
|---|---|---|---|---|
| R0 read | medium | scratch read on `learth1/{base,late}.pkl` + the nine captures (two-pass replay each, sequential, memory-gated): seat `by_source` and the T3 block's source; zone sources and area per airport at 3.0 m and 4.95 m; per kerb reach: run to zone exit / next rigid contact, grade needed; rigid-rigid conflicts; roads in zone without a ribbon (m). Reuse `tools/earthwork_proto/sweeps.py` (branch learth1) on the ROUTE graph only. Report against R0 GO | scratch only | 3-4 h |
| R1 classes + zone | medium | `rigid_gids` in the seat report; `airport/ground_zone.py` + sidecar key + law refs; report-only (no row changes); twins: synthetic platform 10 m over flat ground gives a 200 m zone, a pad at grade gives none | `constraints/group_seat.py`, new `airport/ground_zone.py`, `pipeline/publication.py`, `law/*` | 3-4 h |
| R2 routes + contacts | high | Z1 corridor mint (lots, gap sheets), Z2 rigid-only contacts + kerb reach + exit, Z3 ladder and conflict list; synthetic twins (kerb 10 m up with 250 m / 120 m / 40 m of run; two rigid levels 30 m apart; road through a lot) | `classify/lot_roads.py`, ribbon mint, `airport/road_ramp.py` (2,666 lines: split the zone part into a new module of the package) | 6-8 h |
| R3 zone stage | high | Z4 follower set and stage in `run_last_stages`; lot-follow / neck order (census 14-15); HECA replay against bars 1-3, 5-6; certified replays against 7; timing 8 | `pipeline/stage_one_map.py`, `late_stage.py`, `lot_follow.py`, `constraints/pad_road_reach.py`, `T/v2_solve_replay.py` | 6-8 h |
| R4 road under a rigid pad | medium, parallel with R3 after R2 | 2.1's second rule; census of every capture for pads a mapped road crosses with clearance; T2glass bar 4 | `planar/pad_cut.py` family | 4-5 h |
| integration | low (master) | HECA build once + drawn gate at the five sites + navscore; any certified airport with a non-empty zone built once | harness | 1.5-2.5 h |

R1 can start with R0 (it is report-only). Critical path R0 -> R2 -> R3 -> integration:
about 17-22 h, roughly 1.5 calendar days; R1 and R4 ride in parallel. First land R-round
(lhecaround, review 4.2) or fold it into R2's brief: collar spikes still mint false
stations. Every brief: never raise the lane cap; delete scratch builds on report; cites
RULINGS 12-07d (bar template), 12-08l, 08-30l, this spec's section 3 table.

## 6. Owner questions (intent only)

- Q1 CONNECTORS. A building joined to a rigid terminal only by a long connector
  (walkway, skybridge), with no airside contact of its own: rigid at the connector's
  level, or free on the ground with the connector's far end reported? Recommend FREE
  (else the T3 problem repeats at every linked garage); HECA already reads 11 of 12
  connector ends failing on b12h.
- Q2 SHORT RUN. Where a road cannot reach a rigid kerb at 10 % in the run it has: allow
  up to 20 % (the steep-ground cap of 11-17) before the road ends at a wall? Recommend
  yes: 5 -> 10 -> 20 %, then a listed wall. Never grow the patch for it.
- Q3 LOTS. Inside the zone, may a mapped lane through a car park become a ramp of its
  own with the lot terraced beside it (refines 10-14a (2) there only)? Recommend yes.
- Q5 TIME. Accept the measured HECA increase (bar 8) under the build-time law?
(Q4, the zone threshold 3.0 vs 4.95 m, is measured in R0, not asked.)

## 7. Risks

- The premise (R0 GO b/c). If T3's kerb roads loop between the platform and airside
  gates within about 100 m, rigid-rigid conflicts remain and only Q2 or a wall answers.
- `building5` may not be seated `airside` / `held` at HECA (b12h scorecard: 212 of 470
  groups "unenforced"); then the fallback of 1.1 (pad touching a stage-1 face) carries
  the class, and R0 must show it.
- Z1 changes face topology inside lots in the zone: seats read on those lots move
  (intended, reported); the cut must keep airside and pad vertices byte-identical (the
  ribbon pass C bar `ribbon_airside_added / _removed` 0 / 0).
- Free pads with `unpinned` reasons (`group_seat.py:83-88`: "a road runs out to") are
  the population Z4 moves most; a free group between two roads at different levels
  tilts <= 1 % and otherwise sits on a step at its own wall.
- Structures stay fixed: a groundside road bridge or portal inside the zone is still a
  weld and can still conflict (listed).
- Zone exit continuity: the exit contact is the base level, so a ramp that has not met
  the floor at the exit is extended by widening the zone once (bounded: one pass).

## 8. Process
The owner's law is mostly a re-reading of §37 (6) with the contact set narrowed and the
late order changed; P0 and both HECA lanes worked downstream of the road contacts and
never questioned them. `docq.py ruling` cannot read 12-09o/p (unmerged branch only).

## 9. Not verified
- No replay or build was run. HECA seat sources (`by_source`, building5's source), the
  zone's area, the kerb runs, and how many of P0's 233 / 74 are rigid-rigid: unknown
  until R0. The 233 / 74 / 190 % / 12.7x figures are quoted from the master's brief; the
  learth1 final report was not found in the branch (resume note has the superseded first
  read only). Navscore 1710.9 / 2672.4 read from `learth1/nav_ctl.json`, `nav_p0.json`.
- That `solve_late_stage` accepts the zone follower set with ramp targets re-derived on
  solved constants: read from module headers, not from the function bodies.
- `road_ramp_targets` internals (:890-1296), `reach_contacts`, `lot_neck`, `lot_follow`
  ordering, `pad_cut` near-fit for 2.1: headers only.
- That every pad carries the airside side in `precedence.toml` (inferred from
  `contact_roles`' docstring), and that `[road_contact] extra_roles` holds the lot.
- Whether lhecaround (R-round) is merged anywhere; KBIL capture path is from the review.
- Certified airports' zone emptiness: expected, not measured (LDSP's wall foot is 2-3 m,
  near the 3.0 m threshold: the reason R0 reads both thresholds).
- The lt2glass numbers are from `docs/cloud-briefs/2026-12-09/lt2glass-resume.md`.

## 2A. The groundside network solve (owner 2026-12-10T14:22Z; mechanism of record)

The airside is solved as a network first (runway, then taxi routes, then aprons conform:
`S/solve/runway_first.py`, `stage_split(stage_v=...)` `S/solve/design_stage.py:63-66`).
The groundside gets the same shape, one level down:

    stage 1 airside -> group seat (rigid pads known) -> base stage 2 (as today)
    -> G0 TRACE -> G1 ROAD NETWORK SOLVE -> G2 PULLED ELEMENTS -> G3 WALLS AND BANKS
    -> gap pieces, pad roads, car lots, G3b pads, publication (unchanged, 2.5)

G0 TRACE (replaces 2.0's band; still ONE derivation site, `airport/ground_zone.py`).
Seeds: every contact of a mapped road with a RIGID pad / landing (the kerb reach, 2.2)
and every airside mouth of a groundside road. From each seed the route graph (ribbons
plus the corridors of 2.1; `road_ramp._graph` :495) is walked OUTWARD, away from the
rigid group, until the route (a) has met its floor (the §37 (6) envelope of 2.3 equals
the base level within 0.5 m and stays there for one ramp length), (b) reaches another
rigid contact, or (c) reaches the patch edge, where it is pinned to the DEM (BOUNDARY).
The traced stretches whose target leaves the base level by more than 0.5 m are the
NETWORK. A seed whose rigid level agrees with the ground traces nothing, so an airport
whose rigid groups sit on their terrain has an empty network and an identical patch.
The trace is pure geometry on known constants; it also yields, before any solve, the
run each seed has and the conflict list (R0 reads exactly this).

G1 ROAD NETWORK SOLVE: the primary solved structure. Unknowns: the network's route
vertices only (the narrower-stage form `stage_v`, as stage 0 solves the runway family
alone). Pins: rigid contacts at their solved levels; boundary and trace ends at the
DEM / base level. Target: 2.3's envelope at the design-target weight with its hard
ceiling. Hard rows: the road cap ladder of 2.3 and the cross-section (a road is
laterally flat, 08-25g). Objective: the road chains' own bending (`w_road`, `bend_road`,
`S/solve/design.py:21,31`), which is what removes sharp peaks and grade breaks: a crest
or sag is a vertical curve, not a kink. Solver: `solve_design` / `solve_late_stage`
unchanged; a few thousand unknowns. Nothing but the network moves.

G2 PULLED ELEMENTS: every FREE element that touches the solved network, in this order,
each solved against the network as constants (the follower form of 2.4):
1. free pads (unconnected groups): a pad touched by a network road takes the road's
   level along its frontage (`pad_frontage_level`, `S/constraints/pads.py:57-66`, the
   road as its frontage) as one flat plane, the whole remainder (1.4), the group riding
   it as one body; a pad touched by two network roads at levels its 1 % tilt cannot
   join follows the one with the longer contact and the other meets it at a declared
   step at the pad's own wall (listed);
2. lots: flat at the road's level carried across within the lot cap, terraced by the
   road (06d), cut along corridors only where 2.1 requires;
3. second ring: a free road NOT in the network that meets a pulled pad or lot is traced
   from that contact by the same G0 rule and solved the same way (the pull propagates
   outward once; a second propagation is a reported count, not a loop).
An element the network does not touch is not pulled: it keeps its base level.

G3 WALLS AND BANKS: placed after G1-G2, where two neighbouring constants differ, by
fixed criteria in this order (all numbers existing keys):
1. height difference over the free width between them <= 1:3 (`bank_slope`) and the
   width <= what is there: a BANK; the ground between interpolates (gap follow, 2.5);
2. otherwise a WALL of the missing height, placed (a) on an authored wall line or
   retaining-wall class piece (`S/airport/wall_class`) lying in the strip; (b) at the
   wall of the rigid or free BUILDING on the high or low side (a step at a building
   wall is plausible, review O4); (c) along the uphill edge of the road, beyond its
   half-width plus the stand-off, with a bank using the rest of the width; (d) only
   then a generated line on the midline of the strip, COUNTED as a defect;
3. never across a route or a mapped footway; never inside a lot's drive lane; a wall
   over one storey that is not at a building or authored line is LISTED for the critic.
The existing gap-terrace knife is rule 2 (d); 2 (a)-(c) are a placement preference fed
to `terrace_cut` as where the knife may stand, not a new region.

Changes to earlier sections: census rows 9-15 read "network (G1) then pulled (G2)" for
"zone"; row 11 gains "`terrace_cut` takes G3's allowed knife lines". Rounds: R2 = G0 +
2.1-2.3 (trace, corridors, contacts, envelope); R3 = G1 + G2 (two follower modes);
G3's placement order is a new R3b (high, 5-6 h, after R3; `classify/gap_terrace.py`
`_knife` :205 and the wall-line reads). Critical path becomes about 22-28 h.

## 4A. The plausibility test: three tiers, each catching what the one before cannot

| tier | when | instrument | what it decides |
|---|---|---|---|
| A in the solve | every build | G0's conflict list; G3's wall table; hard rows | by construction: no step on a network road except a listed rigid conflict; walls only at 2 (a)-(d); published in the sidecar (`ground_zone`: network, pulled elements, walls with rule and height, conflicts) |
| B replay (lanes) | every round, no build | `T/harness/roadstep.py` at the sites; `drawn_navscore.py --patch-surface --against CTL`; `drawn_gate.py --predict` | bars 1-3, 5 of section 4. Navscore gains one row kind in R1 (report, no bar changed): `break`, a change of grade between two consecutive `GRADE_WINDOW_M` windows over the road cap: the "sharp peak" read; walls from the sidecar scored by G3 rule (a-c 0, d at its height) |
| C drawn (integration, once per touched airport) | after the tile build | `drawn_gate.py --navscore` on the mesh; then `T/harness/critic.py --tile-dir ... --sites-json GATE.json --site` for every listed conflict, every G3 2 (d) wall and every wall over a storey from the sidecar, views `top,ne,sw,lo_se,bare_ne` | the master's session views the PNGs (12-10a: local only, no API, never in the app or the build) and answers the rubric; `critic.py --answers` maps findings to lat/lon |

How the critic is used, and how it is not: it is never a gate inside the engine and never
tunes a number per airport (05e/05g). A critic finding is (1) joined to tier A's lists by
place: a finding at a listed conflict or wall says which G3 rule produced an implausible
result, and that RULE's order or criterion is revised for every airport, then re-measured
across the registered captures (principle 19); (2) a finding at no listed place is a
missing instrument row: it becomes a navscore family row or a roadstep site first, a rule
second. Acceptance at HECA adds: bar 9, the critic's review of the five sites plus every
listed conflict holds no finding of the classes "road into a wall or terrain", "cliff
across a road", "building in the air / buried" that the b12h control review lacks (the
control is reviewed with the same views in the same session). Rubric additions for
`critic_model` (R1, text only): road continuity from the terminal kerb to the patch edge;
wall stands at a building, an authored wall or a road edge; no peak or pit on a road; a
free building sits on its ground and meets its road.

Not verified for 2A / 4A: `critic.py` was read from its header only (this tree has it;
branch lcritic2 may be newer); it needs a built tile, so it cannot serve tier B. That
`pad_frontage_level` accepts a road as frontage, that `terrace_cut` can take allowed
knife lines without a redesign, and the navscore `break` row: design claims, unread code.

## 10. Owner answers (2026-12-10T14:32Z-14:46Z, relayed by the master; verbatim in the master's thread)

- Q1 CONNECTORS: free only "as long as it doesn't also touch airside like HECA's two terminals
  connected by the elevated rail line. Sky bridges remain rigid connections." Clarified 14:36Z:
  connectors are SLOPE-CAPPED LINKS, not strictly rigid: a skybridge <= 5 % (wheelchair, 1:20;
  master default), a rail / people-mover <= 4 % (master default); piers and supports extend to the
  ground (taller allowed); nothing floats. 14:38Z: a rail line is a NETWORK like a road: pinned at
  each station's level, no steps, smooth between stations under the rail cap (KLAX has steps today).
- Q2 SHORT RUN: yes, and "we can grow the patch as needed past the airport boundary as a last resort".
- Q3 LOTS: yes, "but it can't tilt rows of parked cars past what is plausible for a parking lot. The
  lot could be terraced if cut at the right spots" (plausible tilt read here as 5 %, master default).
- Q5 TIME: yes.
- Scope (14:36Z): below-grade roads (trenches / underpasses) and roads crossing bad bridge data
  (KPHX, KDFW, LFPG) belong to the network solve; "all roads end up navigable".
- 14:46Z: "trying this as a prototype at one airport ... to keep the rounds small before expanding
  it": the rounds below run at HECA only; certified-airport bars (section 4 row 7) move to the
  expansion round.

## 11. R0 read (lane lgfr0, 2026-12-10, HECA; tool `Ortho4XP/tools/ground_zone_read.py`)

Input: `frames/learth1/base.pkl` (two-pass base, `--gap-free --solved-out` of `lb12r1/cap/HECA.pkl`
at c058933d2). Route graph = `drawn_roads.road_lines` (bridges and tunnels LEFT OUT), 5 m samples,
clipped to the patch outline; floor = the vertices' DEM. Rigid sets read: B = seat pads + held
blocks (block, landings, strips/sheets) + pads touching a stage-1 face; C = seat pads + held
blocks and landings only.

Seat sources: airside 25, held 3, groundside 75, ground 596, isolated 6 (classes: building 699,
long_connector 12, soft 306). T3 is NOT a group pad: `building5` is a HELD BLOCK
(`registries.held`, platform 198,144 m2, datum_pred 100.67) with 13 landings and strips/sheets;
no seat lists its faces (the seats' `faces` hold only `gpad:` faces: 215). Its faces stand at
FIVE+ levels (89.36, 94.40, 101.54, 104.86, 105.12 m) against a 92 m floor. Only 4 rigid-seat
faces exist at HECA; the rigid set is the held registry. Spec 1.1 must name the held registry
as the T3 class (it does by `held_levels`; R1 must read `registries.held`, not the seat faces).

Findings that change the spec:
1. A KERB REACH CANNOT BE "within half-width of a rigid pad". No mapped road lies ON a pad
   face (the ribbon is always its own face), so the reach is proximity; at 3.5 m it makes 361-742
   T3 "kerbs", 88-96 % of which have NO free route at all: they are apron service roads lying
   between airside faces and pier walls, their only neighbours rigid stations 5 m away. The
   kerb must be a WITNESS (door line / landing edge the road ends at or runs along on the
   landing's side), not a distance. R2's first task.
2. A FACE PAD (`side = airside`) is not airside: every pad carries the airside side in the
   precedence table; a reader must test the role (tool `is_airside`).
3. THE NETWORK IS NEVER EMPTY when airside mouths seed it: airside faces stand off the coarse
   DEM by > 3 m along many roads (HECA 47-52 km of route at 5 %; LDSP 1.2-1.6 km, KEGE 1.1-1.4 km,
   BIKF 0.6-1.3 km, KBIL 9.9-12.5 km, read before the 14:46Z narrowing). The "empty zone ->
   byte-identical" protection of 2.0 / bar 7 does not hold; seeds must be kerbs only (HECA
   kerb-seeded network 5.2-15.3 km) or the zone must be read against the base solve's own road
   level, not the DEM.
4. P0's failures were NOT rigid-rigid (the spec's diagnosis holds): re-derived P0 table
   (learth1 code 3aba80242 on lhecabis m46f; 233 standing / 74 yield_kerb / 281 generated
   reproduced exactly): standing 233 -> 1 rigid-rigid (12 if held sheets count rigid); the rest
   127 DEM-weld (patch hole / edge) vs free, 64 free-free, 10 airside-DEM; unreached kerbs 74 ->
   0 rigid-rigid (4 with sheets).
5. Q2 (patch growth): 0 T3 reaches meet the patch edge before joining at 20 %; the misses are
   short runs between rigid levels, not the boundary.
6. Q3 (lot tilt): the 5 % envelope crosses 10-27 lots at HECA; 9-13 would tilt along the route
   over 5 % (max 55-957 %, i.e. lots between two rigid levels): terracing is needed, as the owner
   allows.
7. Connectors (HECA): 12 long_connector records; the 1,661 m rail (T3 gid 55556 `airside` <->
   gid 42794, not seated) has no grade read (one end unseated); the two 240 m links read
   1.1-1.5 % (under both caps); 9 are self-ended (one group).

R0 table (HECA, sites T3 600 m, gantry, G4319, AWN 150 m, T2glass 60 m):

| read | set B | set C |
|---|---|---|
| T3 kerb reaches (3.5 m proximity) | 742 | 361 |
| ... with a free route | 29 | 42 |
| ... joinable <= 10 % / <= 20 % (free-route) | 19 / 21 (66 / 72 %) | 32 / 35 (76 / 83 %) |
| ... off the floor > 3 m, joinable <= 10 % / <= 20 % | 10/19, 11/19 (53 / 58 %) | 17/22, 20/22 (77 / 91 %) |
| T3 rigid-rigid conflict pairs at 20 % (all / free-route reaches) | 324 / 25 | 136 / 35 |
| ... by kind (all, 20 %) | pad-airside 171, intra 122, pad-pad 31 | pad-airside 99, pad-pad 25, intra 12 |
| HECA network at 5 %, thr 3.0 / 4.95 m (all seeds) | 47.4 / 44.7 km | 52.0 / 49.2 km |
| HECA network, kerb seeds only, thr 3.0 / 4.95 | 15.3 / 13.5 km | 5.7 / 5.2 km |

R0 GO: (a) MET (zone non-empty, building5 among the sources); (b) MISSED on every reading (best,
set C, free-route reaches off the floor: 77 % at 10 %, 91 % at 20 %; bar 80 / 95); (c) MISSED
(25-35 pairs on free-route reaches, bar 10). Per section 4 the plan cannot go to R1-R3 as
written; the misses are dominated by the kerb definition (finding 1) and by building5's own
multi-level faces (intra pairs), not by the run (finding 5).

Not read: bridge ends as structure contacts (the elevated T3 drive is a mapped bridge and is out
of the graph, so its kerbs read as dead ends); levels at the nearest ring vertex (a sloped face
reads its nearest corner); the floor is the base map's vertex DEM, not the clamped DEM; the
certified airports, KPHX (the only capture of KPHX / KDFW / LFPG / KLAX in the frames) and KLAX
rail steps: dropped at 14:46Z.

### 11.1 R1 read (lane lgfr0b, 2026-12-10, HECA only; same pickle, same sites)

FIRST: R0's geometry was VOID. `Face.ring` is a cycle of EDGE ids (`model/planar.py`
`Face`, `face_cycles`, `face_vertex_set`); R0's tool read it as vertex ids, so every face
polygon, host, "airside" set and level in the R0 table above was a polygon over unrelated
vertices (1,974 of 3,502 faces had a ring "edge" over 500 m; `building159/landing1` read as
a 4.96 km2 face spanning 61.7-129.8 m). Findings 1 (proximity kerbs between airside faces),
the 742 / 361 kerb counts, finding 6 (lot tilts 55-957 %) and the R0 GO table are
WITHDRAWN; finding 2 (pads carry `side = airside`) and 7 (connectors, read from records)
stand; finding 3's "network never empty with airside seeds" and finding 4's P0 table were
read with other code and are not re-checked here. The tool now reads rings through
`face_cycles`.

Changes made (tool `Ortho4XP/tools/ground_zone_read.py`, R0's proposed round):
1. KERB = WITNESS (`kerb_witness`): a node within 3.5 m of a held LANDING's EDGE (one kerb
   per landing ref; a node deeper inside a landing is a RIGID contact, not a kerb), or the
   end run of a mapped road that ENDS within 3.5 m of a rigid pad. `GroupRecord.door_line`
   was read as a third witness and names 0 nodes (a door line is the AIRSIDE wall bottom):
   refuted, deleted. A road on a rigid face that no witness names is a RIGID contact.
2. G0 seeds are kerbs only (`network`); airside mouths seed nothing.
3. Mapped road BRIDGES are in the graph as DECK nodes (`drawn_roads.road_lines(bridge_ways=)`):
   walked, aloft, never the floor. HECA's base map has NO deck faces (`deck_refs` empty,
   `airport.road_bridges` empty), so a deck end carries no level of its own: the deck is a
   pass-through whose length counts in the run.
4. building5's levels: each landing is its own kerb; same-block (`intra`) conflict pairs are
   counted apart from `cross` pairs. On the corrected geometry T3's kerbs stand at ONE level,
   the departures landings 101.24-101.58 m (datum_pred 100.67), not five.
5. Q3: lots the 5 % envelope crosses, their implied along-route tilt, and the one-storey
   terrace walls a lot over 5 % would need.

R1 table (HECA; rigid set C = seat pads + held blocks + landings; reach 3.5 m; "joinable" as
R0: the ramp meets the floor OR a rigid contact it can join; "floor" = meets the floor only):

| read | R1 (witness) | attribution: R0 proximity kerb on the corrected geometry |
|---|---|---|
| T3 kerb reaches (landing / end) | 68 (53 / 15) | 86 |
| ... with no free route | 5 | 34 |
| ... via a deck | 22 | 16 |
| T3 reaches off floor > 3 m, joinable <= 10 % / <= 20 % | 59/59, 59/59 (100 / 100 %) | 73/73, 73/73 |
| ... same, free-route only | 54/54, 54/54 | 47/47, 47/47 |
| ... floor-only, free-route off > 3 m, <= 10 % / <= 20 % | 43/54, 44/54 (80 / 81 %) | 33/47, 35/47 (70 / 74 %) |
| ... edge met before the floor (Q2) | 0 | 0 |
| T3 rigid-rigid pairs at 20 %, cross / intra | 0 / 0 | 0 / 0 |
| T3 rigid-rigid pairs at 10 %, cross / intra | 0 / 0 | 0 / 2 |
| airport pairs at 10 %, cross / intra | 0 / 1 (`building5/p1`-`landing6`) | 1 / 4 |
| G0 network at 5 %, thr 3.0 / 4.95 m (kerb seeds) | 12.9 / 11.9 km | 15.9 / 14.6 km |
| ... of which in patch faces (free pad / ribbon / lot) | 4.6 km (2.5 / 1.7 / 0.5) | 5.4 km |
| ... of which in patch HOLES (host none) | 8.3 km | 10.5 km |
| Q3 lots crossed / over 5 % / terrace walls | 4 / 0 / 0 | 5 / 0 / 0 |
| set B (adds held sheets + airside-touching pads) | 73 reaches; 64/64 joinable; floor 43; T3 pairs 0 cross / 5-7 intra (all `building5` sheets, strips, landings) | - |

Sites gantry / G4319 / AWN / T2glass: 5 / 6 / 6 / 4 reaches, all joinable, floor-joinable
5/5, 5-6/6, 5-6/6, 2/4.

R0 GO re-read: (a) MET (19-20 kerb-seeded source faces, building5's landings among them);
(b) MET (100 % / 100 % on R0's definition; the stricter floor-only reading is 80 % / 81 %:
the 10-11 not floor-joined T3 reaches are kerbs wedged between neighbouring landing kerbs
at the same level, joined at 4-30 m); (c) MET (0 cross pairs at T3 at 10 % and 20 %; one
airport-wide intra pair). The attribution column says the R0 misses were the ring defect,
not the kerb definition: on correct geometry even proximity kerbs meet (b)/(c); the witness
removes 29 of 34 dead-end kerbs and lifts floor-joins from 74 % to 81 %.

Not read in R1: deck levels (none in the map: a deck end is a pass-through, not a level);
levels at the nearest ring vertex; the floor is the vertices' DEM, not the clamped DEM;
the 8.3 km of network in patch holes (the outline fills holes; R2 must pin a route at a
hole edge as BOUNDARY, which shrinks the network to the in-face 4.6 km); P0's 233-standing
attribution (other code) not re-checked against the ring defect.

R2 starts with: G0 TRACE in `S/airport/ground_zone.py` on this kerb rule (landing edge, road
end) and deck pass-through; hole edges as BOUNDARY; then 2.1-2.3 (corridors, contacts,
envelope) on the 4.6 km in-face network.

## 12. Expansion round (after the HECA prototype; not lgfr2's scope)

- Certified-airport bars (section 4 row 7) and the airports of the owner's 14:36Z scope (KPHX,
  KDFW, LFPG: below-grade roads, roads crossing bad bridge data) run here.
- STRUCTURE FOOTPRINTS ARE NO ROAD TARGET (owner 2026-12-10T16:06Z, #2430 KPHX, #2361 KDFW,
  verbatim: "Another issue I'm hoping our new groundside solve will fix is the case we see at
  KPHX where the roads jump up under each skybridge (probably following the lidar) but should
  stay smooth at their lower road level. KDFW has the same issue with roads on a rollercoaster
  due to bridges being in the lidar data"): in the network solve (G1), the ground under a
  structure footprint (skybridge, bridge deck, connector) is not a road target: the floor of a
  route node under one is not read there; the road keeps a smooth profile at its own level
  through it (the envelope interpolates the floor across the footprint from the route's
  nodes either side, as a deck pass-through does in G0).
