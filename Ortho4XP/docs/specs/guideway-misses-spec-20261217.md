# Guideway misses: runs, line nodes and the line warp (spec, 2026-12-17)

ONE-MISS REVIEW (RULINGS 2026-11-11c) of the guideway objective (RULINGS
2026-12-17b). Failed round: `claude/lguideway2` 7ec8f5a94 (spec
`guideway-recognition-spec-20261217.md`). Scout: Fable, read-only, on
ce074b046 (`claude/project-thread-bail0q`: lguideway2 + lgroupheights S2).
This spec replaces nothing in the first spec; it adds rules H-L to its A-G.
Law: 12-17b (1)-(8), 12-17a AMENDED (7), 12-07d (principles 16-19, bar
template). No new law key. No airport-specific code (05e/05g).

Every number below is a probe of a capture on ce074b046 unless marked
NOT MEASURED. Captures: `/Users/noah/XPTerrainBuilderData/.harness/frames/`
`lkphxlvl/cap/{KPHX,OMDB,KATL,LGAV,HECA}.pkl`,
`lguideway2/cap/{KLAX,KSEA,KDFW,CYVR}.pkl`, `lb12base/cap/KMCI.pkl`,
`lb12r1/cap/CYYZ.pkl`. The scout's probe scripts were scratch and are
deleted; §9 says how the lane reproduces each table with repo tools.

## 1. What the failed round really did (corrections to the miss list)

| Miss as reported | Measured |
|---|---|
| "Rule D never runs" | It RUNS at KPHX. The lane replayed `v2_rebake_replay.py plan` for KPHX on tile +33-112 only and its OMDB plan replay exited 2 (no DSF dump); three of the four KPHX spans are on tile +33-113. On +33-113 span `guideway:g96008` warps (43 bodies, 2 nodes, grade 0.0037), also on the lane's own 7ec8f5a94. |
| "tilt only works on cut pieces" | True for KSEA, KLAX, OMDB (§2.3), for three different reasons. |
| "KDFW not recognised" | Five link regions carry the guideway verdict today; none cuts, because their cores are also joined by short links (§2.1). |
| "CYVR ground-level piece under the track" | Confirmed, and general: a track that touches down along its way (§2.2). KPHX and KSEA have the same shape and cut only by the storey rule. |

New defect found on the way (not in the miss list, affects the handed-over
KPHX): a pier-standing track stretch between two cut spans becomes its own
group and floats about 13 m (§2.4).

## 2. Mechanisms

### 2.1 KDFW (32.900,-97.040): recognised, nothing to cut

One outline group of 22 cores and 54 link regions (928,126 m2, 982 x
3014 m). Whole-region guideway verdicts today: REG216 (gap 9 m), REG457
(9), REG471 (9), REG987 (2), REG1214 (47 m, 314 cells, 2 piers, share
0.03). All five join: gap <= `link_min_gap_m` 30, or (REG1214) the two
cores are joined by another link (`outline_links.split`, the join at
lines 341-345). `Terminal_AB_Walkway` (REG383, 181 m, 14 m wide) has 0
supports in the region: no pier line, not a guideway (12-17b (2)).

The Skylink is drawn in these files: `KDFW_Skylink_Tracks` (unit:816, 22
parts, 677 x 71 m north of terminals A/B, longest part 681 m, base y
-36.8..6.6, agl 15.5), `KDFW_Skylink_...` (unit:952, 693 parts, 225 x
75 m), `Station_Terminal_A/B` (units 799/786), and inside the terminal
files: long narrow raised parts in `Terminal_D` (30), `Terminal_D_clutter_01`
(26), `Terminal_D_Glass` (22), `Terminal_CD_Walkway` (22),
`Terminal_D_interior_01` (16), `Terminal_D_Parking` (7). The track runs
OVER the terminal roofs and lands on stations in them; between two
terminals there is never a gap over 30 m that some short link does not
also bridge. The exact Skylink parts inside the terminal files were not
isolated.

Consequence: there is no place to slice. The whole terminal complex and
its Skylink are one rigid group; inside it the track keeps its authored
relation to the stations, so "rails never disconnected" holds by
rigidity. What the group must NOT do is take its zero from a guideway
member (12-17a AMENDED (7)). OWNER CALL 1.

### 2.2 CYVR (49.194,-123.170): the track touches down along its way

Canada Line, `ST3.obj`/`ST1.obj` (unit:57), group g23991: ONE link region
REG411 of 22,291 cells with gaps 2, 1636 and 1918 m. Whole-region reading:
supports 21, support share 0.79, standing share 0.41 -> not guideway
(`_guideway`: share <= `[bridge] deck_pier_footprint_max` 0.20 over the
WHOLE region) -> "sunk" -> joined. The region holds five supports longer
than 30 m (13,609 m2/1169 m, 1576/214, 1379/128, 541/54, 252/43): the
track at grade and its ramps. Between them: a run of 715 m, 8 m wide,
4085 cells, 11 piers (median 8 m2), support share 0.02, 6.1 m clear under;
and a run of 60 m, 2 piers, share 0.06.

Second line, `BS1.obj` (unit:44), group g22997: REG8 and REG9, gap 176 m,
share 0.56 each; each holds one ground stretch (1042 m2/115 m, 1389/135)
and one run (90 m, 3 piers, 0.03; 117 m, 4 piers, 0.03).

Same shape elsewhere, cut today only because the storey rule happens to
fire: KPHX REG240 (gap 850, share 0.84), REG303 (501, 0.61), REG212 (90,
0.37); KSEA REG266 (gap 1888, share 0.40, the Link line south).

### 2.3 Rule D refused or empty (placement stage, `deck_profile.warp_decks`)

| Site, tile | Span | Bodies | Nodes | Result | Mechanism |
|---|---|---|---|---|---|
| KPHX +33-113 | g96008 | 43 | 13.045 / 13.815 | WARPS, grade 0.0037 | but lifted ~13 m to floating islands (§2.4) |
| KPHX +33-113 | g96009 | 7 | 1 (12.918) | refused "nodes" | far end is T3 (g5761); its `tracks_5` stub bodies sit at 340.75 and give no contact |
| KPHX +33-113 | g96013 | 15 | 1 (-16.519) | refused "nodes" | far end's parts are on the other DSF tile's plan |
| KPHX +33-112 | g96012 | 22 | 1.431 / 1.684 | refused "grade" 0.0634 | BOTH nodes come from ONE end (two seats 0.253 m apart, knots `TRACK_BIN_M` 4 m apart: 0.253/4); the other end gives none |
| KSEA +47-123 | g33948 | 3 | 1 (1.884) | refused "nodes" | the whole line is ONE file, `KSEA_KJ_02.obj` (255 parts, unit:16); |
| KSEA +47-123 | g33949 | 5 (6 parts, longest 1590 m) | 1 (-6.842) | refused "nodes" | a 1646 m part of it is assigned whole to terminal group g11158 |
| KLAX +33-119 | g15954 | 1 (a `ConRAC_Fence.obj` part, 9 x 8 m) | 0 | refused "nodes" | the geometry that made the 575 link cells has NO part in the plan's span; which file it is: NOT VERIFIED |
| OMDB +25+055 | g8841, g8842 | 0 | - | no row | `duong_ray.obj` (106 parts, one 5832 m long) is ONE body of class `basin` (94 parts, zero 1.24, "basin rim (object_floor_wall:hamnen.obj@pit0...)") spread over three spans and two end groups; `connector_warp.guideway_spans` needs `_pids(pc) <= span` |
| OMDB +25+055 | g8840 | 9 | 0 | refused "nodes" | end stubs at 15.70 give no contact |

Four causes, all general:

- (a) PER-SEAT NODES. `connector_warp._end_nodes` (162-190) makes one node
  per SEAT of the end group, so one station gives two nodes 4 m apart and
  the other station none. A node must be one per STATION.
- (b) ONE POINT PER PART. `outline_groups.split_links` assigns a part to a
  split label by one representative cell (`out.cells[at]`, lines 843-844).
  A rail drawn as one 572 m (KPHX), 1590 m (KSEA) or 5832 m (OMDB) part
  lands whole in whichever region that point is in.
- (c) BODY CLASS BEFORE GUIDEWAY. A basin-class body (OMDB) or a
  kept-whole record holds rail parts of several spans; the span filter
  drops it.
- (d) NO CONTACT AT A STATION. A stub of the same file inside the station
  group is the natural contact; it is not read as one.

### 2.4 The 13 m float (KPHX +33-113; same zeros on 7ec8f5a94, so not S2)

Between spans g96008 and g96009 the SkyTrain runs over two wider track
stretches on piers (cores of 2118 and 2129 m2, 21 x 88 m, 6 and 8 piers,
support share 0.03/0.04; `tracks_5` parts only, 53 and 56 of them). Each
is a CORE (not thin), so the cut spans leave each as its own group
(g48491, g48490). Their zeros: 352.06 and 352.83. The spans' own seats:
about 339.0; unit:637 `anchor_z` 339.789, agl 0.116. Every pier foot in
unit:637 is authored at y = -13.23 (the pack's piers run 13 m below the
unit's zero so they bury on slopes): a pier-only group seated by its
lowest feet stands 13 m too high, and rule D then lifts span g96008 by
13.0-13.8 m to meet it. A third such core: 7252 m2, 24 piers (33.43522,
-112.03201), between REG240 and REG303. KSEA has one (core 9, 3396 m2, 17
piers, share 0.18, 47.44540,-122.29693, between REG70 and REG104).

## 3. Rules (general; added to A-G of the first spec)

**H. GUIDEWAY RUN (recognition; fixes CYVR).** A link region is read per
elevated run. A support of the region whose extent exceeds
`link_min_gap_m` (30 m) is a GROUND STRETCH (track at grade, embankment,
abutment: 12-17b (3) "touches down"), not a pier. Fill the ground
stretches; each remaining connected piece of the region is a RUN. A run
is a guideway run when its extent > `link_min_gap_m`, it has >= 2 piers
and its support share <= `deck_pier_footprint_max` (0.20). The region's
guideway verdict = today's whole-region verdict OR any guideway run (the
OR keeps three short verdicts the run reading alone would drop: KLAX
REG140, KATL REG93, KDFW REG216, all joined either way). A region with a
guideway verdict is never "sunk". Everything else in `split` is unchanged
(min gap, joined-by-another-link).

Simulated on all 11 captures (verdict per link, group sets by union-find,
today vs rule H):

| Capture | Guideway regions today -> H | Links whose join/cut changes | Group sets |
|---|---|---|---|
| KPHX | 9 -> 14 (REG197, 212, 240, 303, 375 gain) | 0 (212/240/303 already cut; 197/375 gap 18/17 join) | unchanged (9 + 1) |
| OMDB | 5 -> 5 | 0 | unchanged (5) |
| KSEA | 2 -> 3 (REG266 gains) | 0 (already cut) | unchanged (3) |
| KLAX | 6 -> 6 with the OR | 0 | unchanged |
| KATL | 2 -> 2 with the OR | 0 | unchanged (Terminal F group, HQ sky bridge REG13 as today) |
| KDFW | 5 -> 8 (REG1013, 1199, 1212 gain) | 2 cut verdicts (1199 gap 47, 1212 gap 90), both cores joined by other links | unchanged (2) |
| CYVR | 1 -> 4 | 4: REG411 gaps 1636 and 1918 cut; REG8, REG9 gap 176 cut | g23991 {1,2,4,5,7,8,14,19} -> {1,5,7,8,14,19} + {2,4}; g22997 {1,2} -> {1} + {2} |
| LGAV, KMCI, CYYZ, HECA | 0 -> 0 | 0 | unchanged |

**I. LINE NODE (fixes the 13 m float).** A core that (1) is open under on
>= 2 piers with support share <= 0.20 (the same reader as H, on the core),
(2) has a long plan (`deck_profile.long_plan`: >= 30 m and >= 3 x its
spread), (3) is met by >= 2 guideway links each over the min gap, and (4)
is not within the min gap of a core that is not itself such a core, is a
LINE NODE: a piece of the line, not a building. It stays level (it is a
node of the warp, like a station), it seats at its AUTHORED zero where it
stands (unit anchor ground + agl at its own centre: the spans' "own seat"
route), never by its lowest feet, and it is never a group root nor a
height witness for any other group (12-17a AMENDED (7)). Its piers get
the same foot stretch as a span's (`pier_foot_stretch_max_m` 3.0).

Simulated: KPHX 3 (the three of §2.4), KSEA 1 (core 9), every other
capture 0. Two KPHX cores fail (4) and stay building stubs (7804 m2 at
33.43571,-112.01440; 1943 m2 at 33.43419,-111.98642). KATL has one core
that passes (1)(2) with ONE guideway link (7513 m2, 19 piers, 33.65728,
-84.42434): (3) keeps it a building. What KSEA core 9 is (a wide track
stretch or a free-standing station on piers) was not identified: OWNER
CALL 2.

**J. ONE NODE PER STATION; THE LINE IS THE WARP GROUP (fixes (a), (d)).**
The warp group is the LINE: the chain of cut guideway spans and line
nodes (I) between two stations (end groups). Nodes, in order along the
track: each station, each line node. A station's node height is ONE
value: the displacement of the station body the track enters (the stub of
the line's own file inside the station group if there is one, else the
group's seat nearest the cut), never one node per seat. A line node's
height is its own displacement under I. Rule D's field is unchanged
(flat over a node's contact stretch, linear between, grade cap
`rail_ramp_max_grade` 0.035, refuse and list beyond it). A line with one
station only (terminus, or the far station on another tile, K) is HELD at
that station's displacement and listed "one node".

**K. HEIGHTS ACROSS ANCHORS AND TILES.** A node from another unit or
another DSF tile is used only where both rows are exact to each other:
same anchor, or both heights absolute (`anchor_z` + agl recorded on both,
`model/rebake.py` 356-363). The plan of each tile must come to the same
D for a body both tiles hold; where the far station is not in this
tile's plan, the node is read from the airport-wide group seats
(`footprint_view.group_seats` / `one_zero.published`), which are not
tile-narrowed. If neither holds, list the span, do not guess.

**L. A GUIDEWAY PART GOES WHERE MOST OF IT IS (fixes (b), (c)).**
(1) `split_links` assigns a part by the MAJORITY of its plan cells among
the split labels, not by one cell; a part spanning a cut (majority below
0.8) is marked a CROSSING part. (2) A crossing part belongs to the LINE
(J) and is warped by the line's field, so it bends across the cut instead
of being torn or left in a terminal: the 572 m KPHX part, the 1590 m and
1646 m KSEA parts, the 5832 m OMDB part. (3) A part of a guideway span is
taken out of any body class before the warp (basin, kept-whole): the
existing route is `_wgroup.release` + `_cut_and_file(always_write=True)`
(`placement_plan.py` 1613-1624); a basin body loses its guideway parts by
group, the rest stays the basin's. (4) Whether `obj8_warp.warp_rows`
bends a triangle longer than the node spacing well enough was NOT
VERIFIED; if a crossing part's longest edge exceeds the distance between
two nodes the lane measures the sag at mid-edge and lists the part when
it exceeds 0.5 m. No mesh subdivision in this round.

**KLAX** needs no new rule but a finding first: the lane identifies the
file behind REG67's 575 cells (33.94966,-118.37612) and why it has no
part in the span (step 1 of §6). If it is a part class the placement plan
drops (a ground-class or library row), the span is listed "not ours" and
left; no rule is written from one site (12-07d (19)).

## 4. Consumer census (regions: GUIDEWAY RUN, LINE NODE, LINE)

Trim at the derivation site: `outline_links.split` produces the verdicts;
nothing downstream re-derives them.

| Pass (file) | Reads today | Change |
|---|---|---|
| `outline_support.column_reader` / `columns` | supports per region | H: extent per support; the ground-stretch fill. I: the same read on a core |
| `outline_links._reads`, `_guideway`, `_sunk`, `split` | whole-region share | H (runs, OR), "never sunk"; I (4 tests) returns the line-node core ids with the links |
| `outline_groups.split_links` | one cell per part | L(1) majority; carries `guideway`, new `line_node`, `crossing` on the verdict (`footprint_connector.ConnectorVerdict`, field `guideway` exists) |
| `footprint_view.cut_view` / `plan_groups` / `group_seats` | group ids, roots | a line node is its own group id, flagged; never `ROOT` of another |
| `connector_track` (long thin, 12-04g) | its own cut | none; a guideway verdict already wins (first spec rule B) |
| `placement_plan._own_class`, `_root_of`, `_member_root` | `long_connector` own seat | I: line node takes the same own-seat route; excluded from root choice |
| lgroupheights2 root choice (12-17a AMENDED (7)) | lowest ground-reaching block | reads the SAME flags (guideway member, line node) to exclude; one predicate, exported once from `connector_warp` |
| `placement_body` basin class, `placement_file._cut_and_file` | body classes, kept/split | L(3) |
| `connector_warp.guideway_spans`, `_end_nodes`, `guideway_groups` | span, per-seat nodes | J: line chains, one node per station; K |
| `deck_profile.warp_decks` (783-799), `_nodes`, `_knots`, `_track` | pieces, field | group = line; nodes from J; grade refusal unchanged |
| `obj8_warp.Field` / `warp_rows` | field on rows | none (L(4) measured only) |
| `outline_pads` / pad and mask writers | group footprints | a line node writes no pad and no flatten mask (piers only, as a span); CHECK heightfield emittability: none of H-L writes a height, so nothing to emit |
| patch stage seats vs object stage (bar 3) | group seat | line node: seat agreement is read at its authored zero |
| harness `check_grade.LAW_FAMILIES` | - | none new; the guideway table is a report (§5.4), not a law family |
| `v2_solve_replay --groups`, `v2_rebake_replay plan` | tables | columns: runs, line nodes, crossing parts; `plan` runs once per DSF tile |

## 5. Bar (RULINGS 2026-12-07d template; replay evidence only, 11-17r)

1. Scorecard, every rigid group at KPHX, OMDB, KSEA, KLAX, CYVR, KDFW,
   KATL, LGAV: no group worse than the control (ce074b046) by more than
   0.5 m. Named witnesses improve:
   - KPHX g48491, g48490 and the 7252 m2 core: zero within 0.5 m of the
     authored seat (about 339, not 352); span g96008 displacement falls
     from 13.0-13.8 m to under 1 m.
   - CYVR: the 715 m run (49.19361,-123.17199) and the two BS1 runs carry
     the guideway verdict; groups split as in rule H's table.
2. Airside movers <= 0.5 m, no new airside violation, thresholds on pins.
3. Seat agreement per group 0.05 m (airside contact) / 0.5 m (other).
4. Own table, reported, never gated, one row per LINE and per span:
   site, tile, stations, line nodes, spans, bodies, crossing parts, node
   heights, max grade, result (warped / held one node / refused + reason),
   end mismatch at every cut. Expected: KPHX g96008, g96009 warp; g96012
   warps or is refused on a REAL grade (not 0.253/4); g96013 warps if K
   finds its far station, else "held one node". KSEA g33948, g33949: two
   nodes each. OMDB g8840-g8842: bodies > 0 on all three.
5. Population checks (a changed population is a rule change; report
   before landing): rule H's table reproduced exactly (0 changed links at
   KPHX, OMDB, KSEA, KLAX, KATL, KDFW group sets, LGAV, KMCI, CYYZ, HECA;
   4 at CYVR); KATL Terminal F and the Delta hangar group
   (33.64217,-84.41662) identical membership; line nodes exactly KPHX 3,
   KSEA 1, others 0; `tests/auto_patch_v2/test_outline_groups.py` green.
6. CONNECTED (first spec rule E): every span-station, span-node and
   span-span cut meets within 0.05 m or the line is listed; 0 unlisted
   gaps. A crossing part (L) counts as connected by construction; its
   mid-edge sag is listed.
7. KDFW: reported only. Guideway regions listed (8 expected); the
   terminal group's root is not a guideway member; no cut.
8. Net lines, new public symbols, the two ratchets
   (`ratchets.py dupes --near`, `unused`), `test_no_airport_specific_code`.

## 6. Lane plan (ONE Opus lane, effort high; reuse first)

Base: `claude/project-thread-bail0q` head. `tools/blast.py` on each file
before editing. Synthetic-first; stop at replay evidence; no tile build.

1. Instrument (no behaviour change): `v2_solve_replay --groups` prints
   runs and line-node candidates; `v2_rebake_replay plan --tile` prints the
   line table; run `plan` ONCE PER DSF TILE of an airport (KPHX: 33 -113
   and 33 -112; OMDB 25 55; KSEA 47 -123; KLAX 33 -119; CYVR, KDFW: read
   the tile from the capture). Reproduce §2.3 and rule H's table on the
   base. Identify the KLAX file. STOP and report if a table differs.
2. Rule H in `outline_links` (+ the support extent in `outline_support`).
   Synthetic twins: track with one at-grade stretch between two elevated
   runs cuts; a region that is all ground stretch does not; a 24 m run
   keeps today's verdict (the OR).
3. Rule I: verdict in `outline_links`, flag through `split_links` and the
   view, own-seat route in `placement_plan`. Twin: pier-only core with
   feet authored 13 m below zero seats at its authored zero.
4. Rule L(1)-(3). Twin: one part across a cut goes to the line.
5. Rules J, K in `connector_warp` / `deck_profile`. Twins: two seats at
   one station give one node; one-station line is held; far station on
   another tile reads the airport-wide seat.
6. Replays at the eight bar sites (<= 3 heavy jobs at once, by memory
   headroom; never parallel captures), bar table, report.

Stop conditions: any changed link outside rule H's table; any line node
outside KPHX 3 / KSEA 1; a group worse than control by > 0.5 m that the
lane cannot attribute. Then report, do not tune a threshold.

Order matters for the master: rule I and the lgroupheights2 root choice
read the same predicate; land this lane's step 3 before or with
lgroupheights2, not after, or the root choice will re-derive it.

## 7. Owner calls (each with a recommendation)

1. KDFW Skylink. The track is drawn through the terminal files and over
   their roofs; there is no span between two separate buildings to slice.
   RECOMMEND: accept it as one rigid complex (track, stations and
   terminals move together, nothing disconnects), list its guideway
   regions in the report, and never seat the complex from a guideway
   piece. Cutting it would need slicing inside a terminal model: a new
   mechanism, post-1.0.
2. A free-standing piece ON PIERS between two guideway spans (KPHX's
   three wide track stretches; KSEA's 3396 m2 one, which may be a
   station). RECOMMEND: treat all of them as level line nodes seated at
   their authored height (rule I): a station on piers stays level and
   where the author put it, the rail tilts to it on both sides. The
   alternative (only narrow ones are track) needs a width number from
   one example.
3. A line whose far station cannot give a height (terminus, or a station
   only on the neighbour tile with no exact relation). RECOMMEND: hold
   the line rigid at the one station and list it; never extrapolate a
   tilt from one end.
4. HECA is on the owner's fixture list; the capture shows 0 guideway
   regions and the rail pack is not installed. RECOMMEND: the owner
   installs it or drops HECA from this round's bar.

## 8. Not verified (every one)

- KLAX: the file behind REG67 and why the span has one fence part.
- KDFW: which parts of the terminal files are Skylink track.
- KSEA core 9's identity (station or track).
- `obj8_warp` on triangles longer than the node spacing (L(4)).
- That `anchor_z` + agl is exact across units at KPHX east (K); read from
  the field's doc only.
- Rules I-L are design: no warp result was simulated. Only H and the I
  population were simulated (probe on captures, not the product code).
- Whether the 13 m float is visible in the handed-over KPHX build: needs
  the integration build (`tools/harness/build_airport.py KPHX --tile 33
  -113`, then `drawn_gate.py KPHX --site` at 33.43570,-112.02077) or a
  sim read at the two wide SkyTrain track stretches on piers west of
  Terminal 3 (landmark name not verified). Not built (scout).
- KATL, LGAV placement replays were not rerun; KMCI, CYYZ, HECA only
  through the rule H/I simulation.
- The first spec's five link-law twin names were not re-checked.
- 12-17b and 12-17a were read through `tools/docq.py`; 12-07d likewise.

## 9. Reproducing the evidence

- Link tables: `tools/v2_solve_replay.py --replay CAP --groups` (lane
  arm output kept in `.harness/frames/lguideway2/probe/*_a2.txt`; the
  lane's own probes `probe/gw4.py`, `probe/links.py` are there).
- Span tables: `tools/v2_rebake_replay.py plan` with `--tile LAT LON`
  per tile; without the right tile it fails "no DSF text dump" (this is
  what hid the KPHX west spans and OMDB from the failed round).
- Runs and line nodes: step 1 of §6 puts them in `--groups`.
