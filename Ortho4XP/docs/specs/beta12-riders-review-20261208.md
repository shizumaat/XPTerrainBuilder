# Beta 12 seating, objective "riders": one-miss review of lb12r2d

Scout (Fable, TWO-ROUND-CAP-REVIEW), 2026-12-08, read-only. Nothing was built or replayed; every number is read off existing products with scratch scripts. Read: `origin/claude/lb12r2d` 2e55b064d (`S/` = `Ortho4XP/src/auto_patch_v2/`): `S/airport/group_attach.py`, `group_frame.py`, `group_record.py`, `footprint_view.py`, `S/constraints/group_seat.py` (rider rule only), `tools/harness/record_card.py` (options only); specs `beta12-seating-arch-review-20261208.md` ("arch review"), RULINGS 12-07g/h, 12-08b/c/e on that branch. Products: `/Users/noah/XPTerrainBuilderData/.harness/frames/lb12r2d/{r5,o6}` (plans, cards, gates), `lb12r2b/stepB`, `lb12r2c`, `lb12r2/ctl/{HECA,KATL,CYYZ,PHLI}` (control plans). Section 9 lists what was not verified.

Owner law this spec is written to (verbatim; the 07:40Z words reached the scout through the master's relay):
- 2026-12-07T20:08Z: "The only time we should be splitting objects is if they are not connected and need their group for seating. If they already have their one anchor, then we just realign the anchor with the building and set the MSL level right?"
- 2026-12-08T01:05Z (RULINGS 12-08c): on ground is the default; the fix class is many objects on one anchor assuming flat ground; the patch shapes terrain.
- 2026-12-08T07:40Z: "Why would we be trying to identify any shapes at all? I thought we used a simple test to identify what objects were connected, and those all become a group that moves together. We don't want to take apart any of the users objects, except for splitting off entire separate objects that have a clear visible gap between them and anything else."

## 0. Verdict

1. **The "30 floaters" and the "76 step B riders" are one population.** All 149 KMCI `hang` riders are pieces the author placed 3.42 to 14.98 m above the floor of a building of their own anchor family. The 31 that step B had on the ground (authored 3.42 to 5.54 m above that floor) are the same files at the same heights as pieces step B rode; 7 of them have an exact twin (same file, same `y`, same host) that step B itself rode. Step B's DEM test split twins. No geometry separates them because nothing does. Step B dropping them to the ground was the defect.
2. **lb12r2d's rule was right in kind and wrong in its reference.** It judged "a storey up" against the family's frame zero and let any ground read (door, floor, feet) veto it. The frame zero is not the ground (LDSP: apron at `y` +2.99), and a "door read" on a 3 m trim strip is not ground (g46383). Judge the height against the ground levels the piece's own anchor family shows near it, and drop the veto: g46383 rides, the LDSP stairs stay on the ground, the six LDSP riders that float 3.3 m come down. One comparison of authored heights; no shape test.
3. **The owner's 07:40Z law covers every case but one**, and that one needs his answer (section 4): a separate piece the author hung in mid-air has no bottom to put on the ground. KMCI has 150.
4. **The HECA "movers" are an instrument reading; KATL terminal F is a seat-routing defect, not a rider defect** (section 5).

## 1. Evidence

| # | Fact | Numbers |
|---|---|---|
| E1 | KMCI riders in lb12r2d | 190: 149 `hang`, 41 `air`. Against step B: of the 149, 93 rode, 25 were `authored`, 31 were `ground`. Every one of the 149 is in the same anchor family as its host (149 of 149). |
| E2 | The 31 are twins of riders | By (file set, base `y`, host): `Nghia-Trimsheet02` y 4.78 on g15547: step B rode 7, grounded 4 (g8442, g8485, g8477, g8483); `Thong_Trimsheet_08` y 5.5 on g25518: rode 1, grounded 3. The rest are whole sets step B grounded together (`Thong_Trimsheet_03` y 4.29 on g26434, 8 pieces of 0.3 m2; `surface.obj` y 3.94 on g26111, 6; `Nghia-Trimsheet02` y 5.1 and 3.6 on g11116, 6). Card height over the ground when riding: +3.98 to +5.85, equal to the authored height within the relief between host and piece. |
| E3 | They are separate objects by the connectivity test | `footprint_view` is plan-only (touch 0.1 m; solids 1.0 m). Plan gap from each of the 150 (149 + g46383) to the nearest part taller than 0.3 m of any other group: 19 within 0.1 m, 6 within 1 m, 22 within 2 m, 50 within 5 m, 30 within 15 m, 12 within 30 m, 11 with nothing in 30 m. So 125 of 150 stand more than 1 m clear of everything the reader sees. |
| E4 | g46383 | `Airport/Terminal/white.obj`, row `dsf:obj10450`, family unit 20 (151 rows on the terminal's anchor), one part, base `y` 4.482. Its twin g46382 (same row, same `y`, 4.6 m away) rides g81002. g46383 alone carries a 3-station airside perimeter stretch at `y` 4.482; `_attach` counts that as ground (`grounded`), rule 3 skips it, I5 makes it `isolated`, and it lands at z0 300.388: lowest point 304.870, 10.299 m under its twin's 315.169. In the same frame the terminal's own door line is `y` -5.816 (1,212 stations): the piece's "door" is 10.30 m above it. |
| E5 | LDSP family 5 holds two ground conventions | 44 rows on one anchor, P 18.469. Terminal g2500: floor `y` -0.93, lower -2.89, wall door line `y` +2.992, seated z0 15.674 (dz -2.795). Tank farm g9650: floor `y` 0.00, z0 18.670 (dz +0.201). Real ground at both: 18.55 to 18.67. Stairs g3110, g3182, g3092, g3074: base `y` 3.000 (0.008 off the terminal's door line); g3265 `y` 3.14. Against frame zero or the tank's floor they read "a storey up"; against the terminal's door line they stand on the ground. The reverted variant "a door read grounds only a piece below one storey" un-isolated the stairs by +2.9 m, consistent with riding the tank (its dz less the terminal's is 3.0). |
| E6 | LDSP's six riders float | g9761, g9762, g9763, g9792, g9803, g9813 (`PlLocid_5.obj`, base `y` 3.279; g9763 with a 268 m2 `PTerminal-3.obj` part) ride the tank farm at z0 18.670; no tank part lies within 30 m of any of them; the terminal's outline is 0 to 9.2 m away. Card: g9761 +3.299 over the ground. Step B had all six on the ground. `y` 3.279 is 0.29 above the terminal's door line. |
| E7 | Ground reads do not need a veto | With the rule of section 3, no piece that has feet or a floor read comes out hung at KMCI or LDSP (0 of 464 and 0 of 22 pieces). The veto's only effect was g46383. |
| E8 | Other cards: riders are mostly authored aloft | Riders with a contact read more than 0.5 m off the ground, by authored base `y`: KATL 148 (134 authored 3 m or more up, e.g. g12283 `y` 8.94 reads +9.267; 11 at `y` under 3 m on isolated hosts: 6 at `y` 0.0 to 0.22 riding terminal F at +5.92 to +6.28, 5 on g95517 and g92150 at +0.70 to +1.85); HECA 30 (24 authored aloft; 5 at `y` -0.18 riding g55556 at +5.1); CYYZ 27 (22 authored aloft, `y` up to 38.0). The card prints an aloft rider's authored height as a contact failure. |

## 2. What the law settles, case by case

"Connected" is the footprint view's test (plan view from underneath, RULINGS 12-02a); a GROUP is one connected set and moves by one vertical displacement `dz`. Nothing in this spec adds a class or reads a shape.

| Case | Law | Outcome |
|---|---|---|
| Parts of one group | move together | unchanged (I1/I2) |
| A separate object that reaches the ground (stairs, vehicles, aircraft, signs, sheds, the LDSP `PlLocid` pieces) | split off, seated on its own | its own lowest geometry on the solved surface; aircraft and other self-placed rows are not written (12-08c (1)) |
| A piece lying over a group's own outline | connected in the plan view | rides that group (rule 1 of `group_attach`, unchanged) |
| A separate piece the author hung in the air (E1 to E4) | "seated on its own" has no meaning: it has no bottom at the ground | **owner question, section 4**; recommended: it keeps its authored height beside the nearest building of its own anchor family and moves with it |
| The 22 posts g68697..g68720 on the terminal's lower road level | separate objects | on their own ground once the lower pad exists (G3c); until then they keep rule 2 (`level`), which passed in lb12r2d |

## 3. The decision rule

For every `building` record with no floor of its own (a PIECE; the seed test is unchanged), in this order:

1. **OVER** (unchanged): at least half its plan footprint lies over a seed's level outlines (touch 1.0 m): it rides that seed.
2. **ON A LOWER LEVEL** (unchanged, interim until G3c): it shares its row with a seed within reach and its lowest geometry stands within 0.5 m of one of that seed's lower levels: it rides the seed.
3. **HUNG** (replaces today's rule 3): let `G` be the ground levels of every seed of the piece's own anchor family whose outlines lie within `coarsen_reach_m` (100 m): each seed's floor `y`, lower-level `y`s and wall door line `y`, moved into the piece's frame. If `G` is not empty and `low >= max(G) + storey` (3.0 m, `law.tables.storey_m`), the piece is hung: it rides the nearest such seed at that seed's `dz`. No other read is consulted: `Piece.grounded` is deleted.
4. **ON GROUND** (default, 12-08c): everything else, including a piece with no seed of its own family in reach. Its own lowest geometry on the solved surface; I5 applies as today to pieces on the airside.

Inputs and why each can be trusted:
- `low`: `Part.base_y` of the piece's solid parts in its family's frame. A pack fact.
- Same anchor family: X-Plane stands every row of one anchor at `P + y`, so heights inside a family are exact on any terrain (arch review I1). The comparison never crosses families and never reads the DEM or the solved surface, so it cannot split twins (E2) and is the same on both sides of a tile edge.
- `G`: the levels and door line the seed's own seat already uses (12-07a, 12-07h). The door line is in `G` because it is the one place the author's ground is measured against the airside (E5).
- `max` over every seed in reach, not the nearest: a family can hold objects modelled to different ground lines (E5). Taking the highest ground the family shows nearby leans to "on ground", the law's default, wherever the author's ground is in doubt.

Computed by the scout on the lb12r2d plans (re-implementation with part boxes and the records' serialised rings; the lane's own `_outline` may differ by a piece or two):

| | Today (lb12r2d) | Rule above |
|---|---|---|
| KMCI hung | 149 | the same 149 (78 by step 3, 71 by step 1 at a storey or more) + g46383 = 150 |
| KMCI pieces with feet or a floor read that become hung | - | 0 |
| KMCI g9883 (39.2959065,-94.6909304; `y` 1.841, 4.51 over its nearest seed's floor, 1.85 over `max(G)`) | ground | ground (listed; its three neighbours at `y` 3.26 ride g15950) |
| LDSP hung by step 3 | 6 ride the tank farm | 0; g9761, g9762, g9792, g9803, g9813 on the ground; g9763 by step 1 or on the ground, never the tank |
| LDSP stairs g3110, g3182, g3092, g3074, g3265 | isolated | isolated (0.008 to 0.15 over the terminal's door line) |

Twin consistency that this rule does not settle (reported, not gated): g22996 and g23062 (`Thong_Trimsheet_07`, both `y` 2.359, 2.37 m over g26111's floor): one lies over the outline and rides (+2.593), the other stands on the ground. Under a storey the default is the ground; step 1 is the plan-view law. Both lawful, visibly inconsistent; listed for the sim read.

## 4. Owner question (one)

Q1, in the owner's terms: "At Kansas City about 150 small separate pieces sit in mid-air beside buildings: wall lights, roof-edge strips and trim, 3 to 19 m above the building's floor, most of them more than 1 m clear of anything else in the pack (11 have nothing within 30 m). Your rule says a separate object with a clear gap is seated on its own. Seated on its own, each of these drops to the ground. May a separate piece that the author placed a storey (3 m) or more above the ground level of the buildings on its own anchor stay at its authored height beside the nearest of those buildings and move up or down with it? Everything else separate (stairs, vehicles, aircraft, posts, signs) stands on its own ground."

Recommendation: **yes.** It is one height comparison on pack numbers, not a shape test, and it is the reading of 20:08Z's "not connected and need their group for seating". Measured alternative (lb12r2d, rule removed): 101 long-standing riders on the ground 3 to 19 m below their authored height (terminal facade lights, fascia strips 10 to 13 m up).

If the answer is no: step 3 returns "on ground" (one line), the 150 KMCI pieces, 134 at KATL, 24 at HECA and 22 at CYYZ go to the ground, and bars A1/A2 below are replaced by "0 riders by step 3".

Why the reader sees a gap where the sim shows none is not known (section 9): the plan holds only closed solid components, so a wall, pole or bracket modelled as an open sheet is invisible to the connectivity test.

## 5. HECA and KATL attribution

| Item | Class | Evidence | Next round |
|---|---|---|---|
| HECA "movers 200 of 1,067", g64610 -16.0, g63326 -14.4, g4319 +11.1, g4316 +9.9 | **Instrument** | Reproduced exactly as `z0` minus the record's own pre-solve estimate `z0_est` (200 of 969 joined; -16.04, -14.38, +11.09, +9.87). Against the control's object-stage seat, g63326 is 83.063 against 83.063. All four sit within bar of their own contact on the new card (-0.057, 0.000, 0.000, +0.219). | Fix the instrument (B1). No seat change. |
| HECA gate MOVED 297 | **Instrument** | 294 are `new ->` rows: the scorecard is keyed `g<gid>` where the control was keyed `unit:N`. 3 changed (`unenforced` unit:44/45/46, 0 to 1). | Report `new` keys apart from MOVED (B3). |
| HECA, against the control's seats (141 joined) | Ground seats, not riders | 15 moved more than 0.5 m, all `ground` to `ground`: g32859 -4.97 (30.1232988,31.4065067), g63380 -4.33 (30.1240186,31.4064954), g54910 -3.62 (30.1288205,31.4168302), g54714 -2.88, g52170 +2.67. Cause not traced. | Accept this round; listed on the card with both seats. |
| HECA riders of g55556 at `y` -0.18, +5.1 (g27604 30.1112839,31.3958714) | Terrain (G3) | g55556 is one connected group of 33,558 parts on one anchor over real relief; pieces over its outline ride its one `dz`. | Accept; G3 table. |
| KATL terminal F riders +5.4 to +9.6 | **Seat routing (I5), not riders** | Host g124446 (33.6402036,-84.4183336): 6,108 parts, 66 rows, 3 families, own floor 4,108 m2, lower level `y` -11.0 of 13,150 m2, wall door line of 2,232 stations at `y` 0.0. lb12r2d classes it `isolated`, drops the door line and seats it at 307.673; its door estimate is 302.311. Its 6 riders at `y` 0.0 to 0.22 read +5.92 to +6.28 (g96144 reads +31.40, base not read). Cause: `group_record.py:559` isolates any `building` whose contact samples lie mostly on routed pavement (`on_air`), seeds included. Same route: terminal D g95517 (door 4,084 stations), g98238 (9,043 stations, 9,890 m2 floor), g90100. Scout count of seeds on shared anchors with a wall door read classed `isolated`: KMCI 1 (g26432, 39.3068024,-94.719518, 708 m2), KATL 10, CYYZ 17 (g14383: 13,586 stations), HECA 8. | Fix (objective C). |
| KATL gate MOVED 157 | Mixed | 69 `new` keys (instrument); O1_rigidity unit:312 terminal F 0.0 to 15.059, unit:324 0.122 to 5.212 follow from the row above. | Re-read after C. |
| KATL 134, CYYZ 22, HECA 24, EGLL 6 riders read +3 to +38 m | Authored aloft | E8: the reading equals the authored height. | Q1; card reading B2. |
| CYYZ 90 of 393 (41 isolated), PHLI 41 of 209, EGLL 40 of 428 | Instrument (same `z0_est` reading: scout reproduces CYYZ 114 of 358, PHLI 42 of 202 joined) plus the isolated-seed route at CYYZ | | B1, C. |

## 6. Bars

Record cards on replay (RULINGS 12-07h, 12-08b). Control = lb12r2d head replayed by the lane on the same captures. Site radii as in lb12r2d's cards.

**A. Riders rule (KMCI, LDSP).**
- A1 g46383 at 39.2987924,-94.7194863: rides g81002, z0 310.687 (lowest point 315.169; today 304.870), equal to its twin g46382 at 39.2987414,-94.7195056.
- A2 The 149 KMCI riders of lb12r2d ride the same seed at the same z0 (0 changed). Sites: h46515 39.298786,-94.719668 (authored `y` 13.33); h57346 39.298786,-94.71961 (13.45); h46284 39.296472,-94.72005 (4.48); twins g8442 39.291969,-94.6850895 and g8440 39.2920546,-94.685217 at one z0 on g15547; g24150 39.308771,-94.7189035 on g26434.
- A3 Structural, bar 0 at every replayed airport: a rider by step 3 with `low < max(G) + storey`; a rider whose host is of another anchor family by step 3; a step 3 rider not at its host's `dz` (`R_carried`).
- A4 LDSP stairs 43.536407,16.297824: g3110 15.743, g3182 15.749, g3092 15.719 isolated, each within 0.001 of today and contact within 0.05 (today +0.023, +0.029, 0.000). g3265 43.5347263,16.2964908 isolated (today +0.442, reported).
- A5 LDSP p9762 43.5371488,16.2993434: none of g9761, g9762, g9763, g9792, g9803, g9813 rides g9650; g9761 contact within 0.5 (today +3.299); all six listed with rule and z0.
- A6 Held from lb12r2d: #2405 row-frame census 0 exceptions (KMCI, LDSP); 12 KMCI aircraft groups isolated and not written (g539 39.293029,-94.6961281 z0 311.264); posts g68697..g68720 (39.29712,-94.71908) one z0 310.687 on g81002; doors KMCI 39.298659,-94.721299 310.687 and LDSP 43.53686,16.298783 15.674 (98 % within 0.05); tank g9650 18.670; contacts g10496 39.294624,-94.686764 0.000, g14429 39.293412,-94.687121 -0.006, g3253 43.5349256,16.2962195 -0.133; masts m424 291.957, m358 298.296, m382 298.640, m370 299.821; `unseated` 0 and I4 failed reads 0; `object_defs` KMCI not above 1,826, LDSP not above 290 with every new cut listed with its `dz` difference (today 285); patch bodies identical to the control at KMCI and LDSP, except pads pinned by a record that objective C re-classes (KMCI g26432), listed.

**B. Card readings (tools only).**
- B1 Movers = new `z0` against the control card's `z0`, joined by record id then by place within 30 m; never against `z0_est`. Check: HECA g63326 30.1174004,31.4084577 reads 0.000 against the control (not -14.38).
- B2 A rider is judged by `R_carried` only (bar 0). Its door and contact lines leave the failing lists (today KMCI g62071 +11.075, g65880 +6.720, g65881 +6.387; KATL g67268 +9.847, g84181 +6.143, g84409 +5.933, g27262 +2.469) and go to a table "hung and carried pieces": rule, host, authored height over `max(G)`, height over the surface, and their difference (the relief between host and piece; over 0.5 m it also appears in the G3 table).
- B3 Gate scorecard rows that are `new ->` only because the key changed from `unit:N` to `g<gid>` are counted apart from MOVED (HECA 294 of 297, KATL 69 of 157).

**C. A building with its own floor is never isolated by standing on pavement.**
- C1 KATL terminal F g124446 33.6402036,-84.4183336: class `building`, door line kept (2,232 stations); z0 reported against 302.311; riders g84181 33.6391006,-84.4194865, g84409 33.639628,-84.420241, g84206 33.6378068,-84.4201388 within 0.5 of the ground (today +6.143, +5.927, +6.284). If the door share is under 80 % within 0.05 the building is listed in the G3 table with its lower level (`y` -11.0), not failed.
- C2 KATL terminal D g95517 33.6406253,-84.4294114 and g98238 33.6404716,-84.4254489: class `building`, door line kept, `R_door` reported.
- C3 KMCI: the 12 aircraft groups stay isolated with z0 within 0.001 of lb12r2d (g1017 311.758, g1137 311.052, g890 311.025 are the three with a floor read of 60 to 91 m2). g26432 39.3068024,-94.719518 becomes `building`; its seat and contact reported (today 300.806, +0.025), contact within 0.05.
- C4 Count of seeds on shared anchors classed `isolated`: 0 at KMCI, KATL, CYYZ, HECA.
- Throughout A and C: airside template bar (movers at most 0.5 m, no new airside violation, thresholds on pins).

## 7. Lane plan: one Opus lane, branch from `claude/lb12r2d` 2e55b064d

Replay evidence only (RULINGS 11-17r); never raise the lane cap; delete scratch builds when reporting; one replay at a time; `tools/blast.py <file>` before each edit; CI registry gates (windows_text_io, patch_env_classification, tile_failures, console_encoding); report net lines and new public symbols. Captures: `lb12base/cap` (KMCI, LDSP), `lb12r1/cap` (HECA, KATL, CYYZ, PHLI, EGLL). Objectives A, B and C count misses separately. Hold step 2 for the owner's answer to Q1, or run it on the recommendation if the master says so.

| Step | What | Files | Evidence |
|---|---|---|---|
| 0 census (tools only) | Per capture, every piece with: family, `low`, `G` (per seed in reach), `max(G)`, rule under today's code and under section 3, plan gap to the nearest other group. Per isolated record: seed or not, self-placed or not, door stations. | `tools/group_census.py` (new mode) | The tables of sections 3 and 5 from the lane's own `_outline` at KMCI, LDSP, KATL, HECA, CYYZ. |
| 1 card | B1, B2, B3. The lane's scratch `analyze`/`movers` scripts are on their second use: fold them into the card's `--against`. | `tools/harness/record_card.py`, `tools/harness/observer_records.py` | Cards of the lb12r2d control re-read: HECA g63326 0.000; rider rows out of the failing lists. |
| 2 riders | Section 3. `Seed` gains `units` (its anchor families) and `grounds` (floor, lowers, door `y`); `Piece.grounded` and its three reads go; step 3 as written; host = nearest same-family seed. | `S/airport/group_attach.py`, `S/airport/group_record.py` (`_attach` only), `tests/auto_patch_v2/test_group_record.py` plus a new `test_group_attach.py` | Synthetic first: twins at one `y` get one verdict whatever the DEM; a trim strip with a door read a storey over its seed's door line hangs; a family with seeds at floor 0.0 and door +3.0 keeps a `y` 3.0 object on the ground. Then KMCI and LDSP replays, cards, row-frame census: bars A. |
| 3 isolation | `group_record.py:559`: the `on_air` route applies to a record that is no seed; a seed is isolated only if every part stands in a self-placed family AND it stands on the airside (the three 747 groups). `_self_placed` returns seeds too for that one use. | `S/airport/group_record.py`, `tests/auto_patch_v2/test_group_record.py` | KMCI replay (C3), then KATL, CYYZ, HECA cards (C1, C2, C4). |
| 4 once | Record cards at CYYZ, EGLL, HECA, KATL, PHLI with B1 to B3; ratchets. | - | Tables for the report. |

STOP and report, do not proceed:
- Step 0: the lane's own tables differ from section 3 by more than 3 pieces at KMCI or 1 at LDSP, or any piece with feet or a floor read comes out hung.
- Step 0: fewer than all 12 KMCI aircraft groups are self-placed and on the airside, or KATL g124446 / g95517 are not seeds under the lane's own seed test (step 3's predicate would then not separate them; report the table, objective C waits).
- Step 2: any of the 149 changes host or z0.
- Step 3: a KMCI aircraft z0 moves; or a re-classed seed's door share is under 50 % with no lower level to explain it.

Not in this round: the view's own classes (ground sheet, free line, solid; RULINGS 12-02a (1)-(3)); G3b/c pads (the lower road pad that retires rule 2, terminal F's lower level, the HECA relief under g55556); the 15 HECA ground seats of section 5; re-anchoring (12-08c (4)).

## 8. Sim reads that would settle what replays cannot

1. Kansas City terminal, apron side near the middle: a row of small white trim pieces about 10 m up the facade. In the lb12r2d result one of them (g46383) lies on the apron; after this round all at one height.
2. Kansas City, hangar g15547 east of the field (39.2919,-94.6852): small boxes 4.8 m up its walls, 11 of them. On the wall, or is there a pole under each?
3. Kansas City, building g26434 (39.3092,-94.7190): eight small pieces 4.3 m up, 1 to 2 m off the wall. Same question.
4. Split, between the terminal and the tank farm (43.53715,16.29935): small `PlLocid` objects. On the ground?

## 9. Not verified

- No build, replay or test was run; `tools/blast.py` was not run; section 7's file list is from module reads.
- Section 3's table is the scout's re-implementation on the saved plans (part boxes for footprints, the records' serialised level rings for outlines, seed = root `own` or root area of 50 m2 or more). The lane's `_outline` and seed test may differ; step 0 re-derives the table. The lane ran g9763 and its five neighbours onto the tank farm although the scout's outlines put the terminal nearer; why was not traced.
- Why the 150 hung pieces show a plan gap (E3): no OBJ file was opened. That open sheets carry them is an inference from `model/rebake.Part` holding only solid components.
- E3's gap is to parts taller than 0.3 m of other groups, a stand-in for the view's node classes, which the plan does not serialise.
- Section 5's isolated-seed counts use the control plans' records (`lb12r2/ctl`) joined to lb12r2d's cards by record id; lb12r2d's own plans for the five obj-6 airports were not kept. That `on_air` and not `_self_placed` isolated g124446 is read from the code (`_self_placed` excludes seeds), not from a trace.
- The lane's mover script was not found; "movers = `z0 - z0_est`" is inferred from reproducing HECA's count and all four named values (CYYZ reproduces as 114 of 358 against the reported 90 of 393, so its join differs).
- HECA's 15 control-joined ground movers and KMCI g28695 (sign riding the terminal from another family, -5.935) were not traced.
- `storey` 3.0 m is `[building_pad] low_level_min_step_m` on the branch. Whether 3.0 is the right height for Q1's test was not swept; the lowest hung piece at KMCI stands 3.42 m over its host's floor, the highest piece left on the ground 2.71 m over its nearest seed's (g4091).
- The owner's 07:40Z words came through the master's relay; RULINGS on the branch end at 12-08e.
