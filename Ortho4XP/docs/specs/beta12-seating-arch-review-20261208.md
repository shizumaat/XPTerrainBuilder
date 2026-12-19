# Beta 12 group seating: architecture review after two misses on R2

Scout (Fable, RULINGS 2026-12-07a (8): two misses on one objective), 2026-12-08, read-only. Nothing was built, replayed or edited; every number is read off existing replay products. Read: `origin/claude/lb12r2b` 35edfa7cf, `origin/claude/lb12r3` 9cbf18fe5 (both on `lb12r2` d771df848), specs `beta12-seating-core-20261207.md` ("core") and `beta12-r2-review-20261207.md` ("review"), RULINGS 12-07a..h, 12-04b/k, 12-02a, 11-13y, 10-23b. Evidence: `/Users/noah/XPTerrainBuilderData/.harness/frames/lb12r2b/{stepA/s0,stepB}/{KMCI,LDSP}` (rebake plan `groups`, `record_card.json`, `replay.log`) and `lb12r3/o4_v2_{rebake,placement}_{KMCI,LDSP}.json` (anchors, `anchor_z`, part geometry, written plan). `S/` = `Ortho4XP/src/auto_patch_v2/`. Owner words: 12-07T20:08Z (split only if not connected and needing the group), and, relayed by the master, 12-08T00:44Z (leave objects "on ground"; MSL only where the anchor does not align with what we seat) and 00:56Z (floating and sinking come from terrain the pack was not built for; that is what we fix). Not verified: section 10.

## 0. Verdict

The pipeline order (record at the pack stage, seat between the stages, read the rest on the solved surface, publish, write) is right and stays. Four things under it are wrong; every round-2 miss is one of them.

1. **No single height frame.** A record's maps hold each row's file `y`; rows on different anchors stand at different heights; `z0` is "the zero of the reference unit". The KMCI terminal mixes seven frames up to 8.65 m apart (E6).
2. **A seat contact is not checked against the body's own geometry.** A tank farm whose geometry starts at y 0.00 is seated on an underside at y 5.0 (sunk 4.75 m); masts whose geometry starts at y -15.20 are seated on a read at y +17.33 (32 m low). `unseated = 0` passes over both (E3, E4).
3. **Everything in the plan is a building to be re-seated and rewritten.** An aircraft takes a door line and a pad datum (E5); a file is cut wherever two zeros differ by 0.01 m (E7). The owner's 00:44Z/00:56Z principle removes this class (section 3).
4. **Pieces are attached by placement row.** `S/airport/group_piece.py` finds a piece's host through "the row's main body". In these packs a row is not an object (E2), so the host is arbitrary.

The placement row is NOT the rigid unit (the question asked): at KMCI a row is one material sheet of a whole district (`Airport/Nghia/Nghia-strips.obj` has parts in 168 structures, `Airport/Terminal/white.obj` in 46); at LDSP it is every instance of one kind (`LDSP_Greenhouse7_1.obj` 52 structures, `PAtlasVehicles002.obj` 21). The owner's 20:08Z sentence describes a pack where one row is one object on its own anchor; it holds exactly for that case (the ten KMCI aircraft) and its intent (do not split or rewrite what need not be) holds everywhere. The exact rigid frame the design never names is the ANCHOR FAMILY: the rows placed on one anchor point (today's `Unit`). X-Plane itself moves a family as one.

## 1. Evidence

| # | Fact | Numbers |
|---|---|---|
| E1 | Plan rows share anchors | KMCI 478 plan rows on 41 anchor points (152 on the terminal's, 59, 50); LDSP 49 rows on 6 (44 on one, 43.5366355,16.2990401). Row origin within 1 m of any of its own parts: KMCI 71 of 478, LDSP 9 of 49; over 300 m away: KMCI 142. |
| E2 | Records are fragments of rows, and rows are not objects | Building records that are the main body of no row: LDSP 134 of 144, KMCI 466 of 554. Of LDSP's 110 piece-to-host differences over 0.5 m, 99 are greenhouses (hosts g3672 46, g3607 45, g3659 8: separate ~185 m2 houses 11 m apart, own-ground seats falling 0.10 m at 11 m to 2.07 m at 138 m), lawful by 11-13y (4); 11 are in the terminal's family. KMCI: 393 over 0.5 m, 331 of them more than 100 m from the "host". The "109 tears" line counts lawful own-ground seats. |
| E3 | Seat on an underside above the geometry | LDSP g9650 (`objects/Tanklager_Rohre.OBJ`, one part, geometry y 0.00..5.00, footprint 497 m2, standing on the family's anchor point): record contact y 5.0 (a 65 m2 flat underside), seat 18.425 -> 13.67. |
| E4 | Masts | KMCI rows `dsf:obj8465/8466/8467` (`Airport/day-dien/*`, the review's M4 records): every structure is 13 parts with geometry from y -15.20 to +26.85; g316 and g430 carry a contact at y -15.197, g424, g358, g382, g370 one at y +17.332 and are seated at 259.1-265.0 against 291.0-306.3 for their mates. |
| E5 | Aircraft | Ten rows `Airport/planes/*.obj`, each alone on its own anchor, AGL 0, origin on its own body 0.2-3.7 m from its part-area centroid, lowest part y 0.00..-0.12 (one -0.41). The isolated witnesses admit 7 of KMCI's 561 candidates and refuse four 747-class rows as `structure` (`stepA/s0/KMCI.txt`); those take a door line at gear height and a held pad's datum: door residual g1017 +0.635, g890 +0.814 (g890 is TWO aircraft, 744-white and 757, joined by touching wings), g1137 +0.324, g1636 +0.194. Left as authored, X-Plane stands each on the mesh under its anchor. |
| E6 | Frames | KMCI g81002 holds parts of 7 anchor families whose frame zeros (`anchor_z + agl_m`) are 310.70 (151 rows), 308.21, 304.56, 304.20 (17 rows, 21,225 m2 of parts), 304.09, 303.87, 302.05. `underside_levels._stacked` (:357) takes the lowest touch per plan cell across them as one frame. Card: 80 % of its door cells within 0.05, p95 1.99. `group_write.row_offsets` (lb12r3) repairs the write only. g5443 spans two families 3.62 m apart. |
| E7 | Object count | lb12r3 KMCI: 612 authored definitions, 2,299 written (control 4,510); 190 rows cut into 1,309 `multi_group` bodies, `group_write.RIGID_TOL_M` = 0.01. LDSP: 228 authored, 379 written (133 `multi_group`, 18 `terrain_differs`). |
| E8 | Most rows are already left on the ground | KMCI 10,592 authored DSF rows: 478 in the plan, 929 MSL rider rows. LDSP 1,916 and 49. |
| E9 | Ground first | KMCI g68697..g68720: 22 one-part pieces of 1-2 m2 (g68710: `KCMO-Trimsheet-16.obj`, geometry y -8.14..-5.29) in a 20 m line beside the terminal, at the height of its lower level (y -8.21, 1,793 m2). Seated each on today's ground they step +1.07..+2.51 against the terminal. If that ground becomes the terminal's lower pad (G3), standing on it and riding the terminal agree; until then only riding keeps the line level. |

## 2. Is the decomposition right? (question 1)

Keep record -> seat -> publication on the solved surface -> write. Name three units instead of one:

- FAMILY (the frame): rows on one anchor point. Heights inside a family are exact. Between families they are assumed (our DEM under each anchor stands in for the author's ground).
- STRUCTURE (the body): a touch-component of parts, today's record after connector parting. Class source unchanged (12-07g). A structure with its own floor (root read from `LEVEL_CELLS_MIN` seat cells, or an accepted root of `level_min_m2`) is a SEED and is seated on its own evidence. On the step B plans: KMCI 104 of 554, LDSP 122 of 144 (120 of them greenhouses).
- PIECE: any other structure. Its host is the nearest seed of its own family, never "its row's main body". A piece may still carry a wall door line (KMCI 6, LDSP 8: stairs, kiosks); it seats by it only when I6 does not attach it and it does not stand on the airside (I5).
- ROW: a file to be written; whole unless a measured need cuts it (I3).

## 3. The owner's principle: fix the ground, leave the object on it (00:44Z, 00:56Z)

"Identify or seat?" Identify. No geometric witness tells a 747 from a walled structure (E5), and nothing needs to: the authored row already stands on its wheels. The harm came from seating it.

Principle: **an object that X-Plane places correctly on our ground is not touched; the engine's work is the ground under it. A row is rewritten only when no ground can make the on-ground placement right.** Per row the engine compares `landing = S(anchor) + agl` (X-Plane's own result) with `wanted = P + dz` (section 4). Within the bar: not written, no file. Outside: `OBJECT_MSL` at `wanted` on the authored file, point and heading (12-07e (1), now only for rows that need it). All rows of one body take one decision.

What the ground must satisfy under an on-ground object: it is LEVEL with the anchor, not merely planar (X-Plane does not tilt an object). For every contact of the body at authored height `h` over the row's ground line: `|S(x) - S(anchor) - h| <= 0.05 m` where the contact meets pavement or a pad, `0.5 m` on open ground (09-12y), over the whole contact footprint, and the anchor point lies on that same ground. As a slope: bar / reach (0.05 m over 30 m is 0.17 %). A pad pinned at one height (`group_seat.pin_pads`) meets this by construction; a body authored on its own sloped base keeps 11-19o's plane through the anchor. "Flat floor <= 1 %" (09-05f) alone does not: 1 % under a 60 m hangar is 0.6 m.

| Fixed by the ground (no rewrite) | Needs an MSL row |
|---|---|
| One-anchor building with the anchor over its own floor at the ground line: level pad under footprint and anchor; an airside door ties the pad to the apron. | (a) A body whose rows stand on more than one anchor on different ground (KMCI terminal: 7). |
| Objects standing on the airside (aircraft, GSE, stairs with their own anchor): the solved airside as it is. | (b) A body on a shared anchor away from it: the ground under the anchor is not its ground (KMCI 453 of 478 plan rows, LDSP 44 of 49). |
| Small pad-less objects on their own anchor: the ground at the anchor. | (c) Contact not at the ground line under the anchor: basement, raised zero (LDSP terminal: airside walls +2.99 over y 0), split level. |
| Several structures in one own-anchor file (greenhouses): level pads at the anchor's height, ground moved under a storey (12-07a (2)). | (d) The same beyond a storey: cut into sets (I3). (e) MSL-authored rows; riders on a moved body (authored height + `dz`). |
| The ~95 % of rows outside the plan (E8), as today. | |

Pack facts deciding "the anchor aligns with the contact" (pre-solve, already on the plan): row kind (AGL / MSL); rows per anchor point; distance from the origin to the body's lowest contact footprint; lowest contact `y` against `-agl`; one family in the body. At KMCI exactly the ten aircraft rows pass all five; at LDSP one row. Packs placed one object per anchor will pass far more (not measured; S0).

Residual of an on-ground object: `slope x (plan distance anchor -> contact)`. On 1 %: 5 m (vehicle, GSE) 0.05 m; 10 m 0.10 m; an airliner's nose gear 20-25 m ahead 0.20-0.25 m, nearly all inherent (a level 747, wheelbase ~25.6 m, has 0.26 m between nose and main gear on 1 % under ANY seat). The anchor's own share is `slope x (anchor -> feet centre)`: KMCI 0.2-3.7 m, at most 0.04 m on 1 %. Stand slopes not measured; the best level seat already leaves +0.068 (g1268) and +0.076 (g737).

With 20:08Z: the same rule ("realign the anchor and set the MSL level" is (b)/(c); "leave it" is the aligned case). With 12-07e (1): unchanged for written rows. With 12-07b: fewer rows written, no new files.

## 4. Minimal architecture and invariants (question 2)

- **I1 ONE FRAME.** New `S/airport/group_frame.py`: `P(unit) = anchor_z + agl_m` (an MSL-authored row: its authored height). Every height the record, seat, card and writer see is `W = P + y`; the stacker shifts each family before `_stacked`. No reader sees file `y`.
- **I2 A SEAT IS A DISPLACEMENT.** One `dz` per body (door: `A - W_door`; held: `D - W_k`; contacts: `S - W`). A row stands at `P + dz`, a rider at its authored height `+ dz`. `z0`, `Member.offset_m`, the reference unit and `row_offsets` go. Rigid by construction inside a body and across tiles.
- **I3 A ROW IS WHOLE UNLESS MEASURED.** A row is cut only between parts whose `dz` differ by more than the visibility bar (0.5 m; 0.05 m when both contacts are pavement): one file per set agreeing within the bar and within `coarsen_reach_m` (100 m, `law/structures.toml`), each cut listed with both `dz` and places. `RIGID_TOL_M` 0.01 and the automatic `multi_group` cut go.
- **I4 A SEAT CONTACT IS THE BODY'S OWN LOWEST GEOMETRY** unless the record names a lower level under it (basement, pit: 12-05f (1)). Per body the lowest `W` of its solid parts (`Part.base_y`) and the seat contact are both recorded; a difference of 0.5 m or more with no lower level named is a failed read, counted like `unseated` (bar 0). Catches E3, E4.
- **I5 AN OBJECT ON THE AIRSIDE TAKES IT AS IT IS.** A body whose contact cells lie on routed airside pavement (`unit_underside._routed_pavement`) has no door line, pins no pad, and is read on `S` at its lowest contact feet (`isolated_seat.seat`, 11-13y (5)). A door line belongs to walls facing the airside from outside it. Rows on separate anchors meeting only over the airside are separate bodies (g890). No aircraft is identified.
- **I6 PIECES ATTACH BY FAMILY AND PLACE, IN ONE ORDER.** (1) Inside or within `rigid_reach_m` (2.0 m) of a seed's level rings: rides it (it stands on that seed's pad or hangs off it; E9, review M2a). (2) Else, placed by the nearest seed of its own family within `coarsen_reach_m`, its lowest geometry stands a storey or more off `S`: rides that seed, listed (hanging). (3) Else: its own lowest geometry on `S` (free-standing, 11-13y (5)). No row main body, no DEM in the test.
- **I7 ON-GROUND WRITE** (section 3): the write is decided by `landing - wanted`, never by class.

Seat order: rides (I6 (1)/(2), decided first for pieces) -> wall door line (body off the airside) -> held / pads placed by stage 2 -> own lowest contact on `S` at publication (pad-less seeds, I5 bodies, I6 (3)). The `isolated` class as a seat router and the sources `authored` and `row`-keyed fallbacks go.

## 5. Are the bars right? (question 3)

- **LDSP stairs g3110 (+0.064 against R2's 15.484): wrong reference.** R2's number came from a door with 47 % of cells on the apron; the wall door has 98.4 % within 0.05, p95 0.046. Bar: `R_door` share within 0.05 at the site, never equality with an earlier round's seat.
- **Aircraft "every gear within 0.05" cannot be met on a sloped stand** (section 3). Bar: the row is not written; reported `landing` against the best level seat within 0.05; the highest-ground foot not buried more than 0.05; float at the other feet reported as `slope x span`. Q2.
- **"Contact worse than control" (card: KMCI 79 rows, LDSP 1).** Mostly ground bodies read on the solved surface instead of the DEM, judged at 0.05 because pavement lies under them. 12-07a (1) says worse "by more than the visibility bar": gate the MEDIAN contact residual (the seat) at 0.05 on pavement / 0.5 elsewhere; report the spread under a rigid base in the G3 table ("ground not yet level under the body"), which is section 3's ground condition, not a seat failure.
- **Tears.** Replace by: I6 (1)/(2) pieces not at their seed's `dz` (bar 0, structural), and rows cut (I3, each with its measured difference).
- **`unseated = 0` proves nothing about the seat**: add I4's failed reads (bar 0).

## 6. Keep and discard (question 4)

Keep from lb12r2b: `model/group_record.py` schema (heights become `W`; `Member.offset_m`, `ground_y` go); the wall flag and wall door line (`group_perimeter.py`; KMCI g81002 310.687 and LDSP g2500 15.674 hold); `group_seat.py` rules 1-3, `pin_pads`, `FREE`; `group_publish.SolvedReader` and reading at publication; `group_piece.py`'s `_gaps` and the carried idea (101 KMCI pieces ride correctly); `one_zero.published` by part; `tools/harness/record_card.py`; 12-07g/h. From lb12r3: `Unit.anchor_z`; the MSL row path; partition-named reusable cut files; `seat_directive`; the one-row seat for soft rows; the `object_defs` counter. From lb12g3s: the G3a pad census.

Discard: `group_piece._mains` and the DEM / host-line storey test; rule 5's "largest contact level" as the contact of a pad-less body; rule 6's footed-part fallback without I4; the `isolated` class assignment from `isolated_seat` witnesses (keep `isolated_seat.seat`); door lines on bodies standing on the airside; `group_write.row_offsets`, `RIGID_TOL_M`, the reference-unit frame; the frame-rider drape for seated bodies; the tear script as an instrument.

## 7. Round plan (question 5): one lane, Opus, branch `claude/lb12r2c` = lb12r2b + merge lb12r3

Replay evidence only (11-17r); never raise the lane cap; delete scratch builds when reporting; one replay job at a time; CI registry gates (windows_text_io, patch_env_classification, tile_failures, console_encoding); `tools/blast.py <file>` before each edit; report net lines and new public symbols. Captures `lb12r1/cap`, `lb12r2/cap`; control `lb12r2b/stepB`.

| Step | Objective | Files | Effort |
|---|---|---|---|
| S0 census (tools only) | Per capture: families, rows per family; multi-family structures with their `P` spread and the door line / levels before and after the shift; seeds and pieces by I6 rule; I4 failed reads; bodies on the airside; per plan row `landing - wanted` on today's seats (how many rows stay on the ground); rows I3 would cut at 0.5 m. | `tools/underside_census.py` (new mode), `tools/harness/record_card.py` | medium |
| A frame | I1, I2, I4 | new `S/airport/group_frame.py`; `S/airport/unit_underside.py`, `underside_levels.py`, `group_record.py`, `group_perimeter.py`, `S/model/group_record.py`, `S/constraints/group_seat.py`, `group_publish.py` | high |
| B bodies | I5, I6; seeds; delete the listed sources | `S/airport/group_piece.py`, `group_record.py`, `group_perimeter.py`, `S/constraints/group_seat.py`, `group_publish.py` | high |
| C write | I3, I7; riders by `dz` | `S/airport/group_write.py`, `placement_write.py`, `frame_riders.py`, `object_defs.py` | medium |

S0 STOP (report, do not proceed): a multi-family structure whose door line or a level moves more than 0.5 m under the shift while no single family holds 90 % of its door cells (the between-family relation then needs a ruling); more than 5 % of pieces at any capture with no seed in reach; an I4 failed read S0 cannot trace to a reader.

Bars (12-07d template as read by 12-07h, with section 5):
- A: every single-family body's seat equals step B's within 0.001 m; multi-family bodies listed before/after (KMCI g81002, g5443, g1446). KMCI terminal door 39.298659,-94.721299 within 0.05 of 310.69 (as `P_ref + dz`), `R_door` share not below 80 %. LDSP terminal door 43.536860,16.298783 within 0.05 of 15.674.
- A, I4: LDSP tank farm 43.5366355,16.2990403 (g9650) seated on its geometry's base, within 0.5 m of 18.425. KMCI masts 39.3246366,-94.7003958 (g424), 39.3155488,-94.705801 (g358), 39.317368,-94.7021365 (g382), 39.3161972,-94.7044675 (g370) seated on y -15.20. Failed reads 0 and `unseated` 0 at every replayed airport.
- B, hanging pieces at their seed's `dz`: KMCI 39.298786,-94.719668 (g46515), 39.298786,-94.719610 (g57346), 39.296472,-94.720050 (g46284), 39.299885,-94.719129 (g65880); the 101 pieces riding today still ride. KMCI line of 22 pieces 39.297030,-94.719077 (g68697) to 39.297201,-94.719065 (g68720): one `dz`, the terminal's, if S0 finds them inside its lower-level ring (else reported). LDSP terminal-family pieces 43.5349256,16.2962195 (g3253), 43.5370481,16.3001987 (g10037), 43.5371488,16.2993434 (g9762), 43.5370768,16.3000090 (g9956): listed with their I6 rule, both readings and file; reported, not gated.
- B, airside objects: no door line, no pad pin, section 5 aircraft bar at KMCI 39.291465,-94.696284 (g1017), 39.291768,-94.700197 (g890, two bodies), 39.292004,-94.702019 (g1137), 39.293337,-94.701664 (g1636), 39.292613,-94.695457 (g1268), 39.295751,-94.695637 (g737), 39.293029,-94.696128 (g539), 39.293032,-94.699099 (g777), 39.291754,-94.698554 (g652). LDSP stairs 43.536407,16.297824: `R_door` share at least 90 % within 0.05.
- B, own ground kept: LDSP greenhouses 43.536237,16.304438 to 43.5366838,16.3060265 each within 0.5 m of its own ground; KMCI 39.293510,-94.695181 (g12623), 39.294624,-94.686764 (g10496), 39.297568,-94.693177 (g15381), 39.293412,-94.687121 (g14429) median contact within bar.
- C: the ten KMCI aircraft rows not written, no file; every written row of a body equals `P + dz` within 0.0006; `object_defs` written not above lb12r3 (KMCI 2,299, LDSP 379), reported against authored (612, 228), every cut carrying its measured `dz` difference.
- Throughout: airside template bar (movers at most 0.5 m, no new airside violation, thresholds on pins); patches byte-identical to step B except where a changed seat moves a pinned pad (listed).
- Then once: record cards at CYYZ, EGLL, HECA, KATL, PHLI and the nine signed-off airports.

Miss count: S0+A one objective (frame and contact), B+C another (bodies and write). R4 (G2b/c) and G3b/c wait for step B; G3's pad rule gains section 3's level condition (pad level with the anchor where the body stays on the ground).

## 8. Owner questions (question 6)

- Q1. Rule for every object, not only aircraft: shape the ground so the object lands right where it was placed, and set a fixed height only when no ground can do that (shared or misplaced anchor, building parts on several anchors)? Recommendation: yes.
- Q2. A parked airliner on a sloping stand cannot have every wheel down without tilting; accept "highest wheel on the apron, others up to slope x wheelbase off (about 0.25 m for a 747 on 1 %)"? Recommendation: yes; tilt is post-1.0.
- Q3. Several separate structures in one file on falling ground (Split greenhouses, 2 m over 140 m): seat each on its own ground and cut the file into the few sets that differ by more than 0.5 m, rather than level the ground under the whole file? Recommendation: yes (11-13y (4); a handful of files).
- Master, not owner: record section 5's bar readings as a text-only entry (as 12-07h).

## 9. Sim reads that would settle what replays cannot (1.0.612, or the next test app)

1. Kansas City, remote stands south-east of the terminal: the parked Qantas and KLM 747s and the 777s. On their wheels today? (They are untouched rows in the next round; this is the baseline for Q2.)
2. Kansas City, the tall light masts along the road north of the field: any sunk to the lamp head or standing on nothing?
3. Kansas City terminal, lower road level on the north-east side: a 20 m line of short posts (what they are was inferred from size only); level, or stepping up a bank?
4. Kansas City terminal, kerb and apron side: with rows at fixed heights, any flicker or pop when panning close (12-07e (1))?
5. Split, apron side of the terminal: the passenger stairs' feet on the apron? The tank farm beside the terminal: tanks on the ground or sunk?
6. Split, greenhouse rows east of the car park: floating or buried ends?

## 10. Not verified

- No build, replay or test was run; `tools/blast.py` not run; section 7's file lists are from module reads.
- `S` at the row anchors was not read: how many plan rows stay on the ground is S0's table. Stand slopes were not measured.
- That X-Plane's on-ground height equals our design surface at the anchor within centimetres on a graded face is assumed.
- E3/E4: the geometry extents are the plan's `Part.base_y` / `height_m`; why the reader took y 5.0 and y +17.33 (and why the mast rows hold no water map, review M4) was not traced in code.
- E6: frame mixing is shown from `anchor_z`, `agl_m` and `_stacked`'s code; g81002's stacked map was not loaded, so which of its second contacts are artefacts is unknown. Whether our DEM under KMCI's seven terminal anchors matches the author's ground is unknown (S0 STOP).
- E9: that the 22 posts lie inside the terminal's lower-level ring was not checked (places and heights only).
- The I6 order was checked against the named records only (seed test run on both step B plans); it is provisional until S0 runs it on every capture (principle 19).
- Differences in E2/E9 are between lb12r2b's published `z0`, which carry the defects named here.
- Frames `lb12base`, `lb12r1`, `lb12r2`, `lb12g3s` were not re-read; `group_seat.py` and `group_write.py` were read in part (module docs, constants, `row_offsets`), `isolated_seat.py` not at all.
- RULINGS 12-07a..h were read on `origin/claude/lb12r2b` (this worktree's RULINGS.md has none). The 00:44Z and 00:56Z owner words reached this review through the master's relay.
