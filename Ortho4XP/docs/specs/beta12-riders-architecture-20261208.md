# Beta 12 seating, objective "riders": architecture review after two misses

Scout (Fable, TWO-ROUND-CAP-REVIEW; RULINGS 2026-12-07a (8): two misses on one objective), 2026-12-08, read-only. Nothing was built or replayed. Every number is read off existing products with scratch scripts, or off pack files with the engine's own OBJ reader. Misses reviewed: lb12r2d (`claude/lb12r2d` 2e55b064d, objective 4) and lb12r2e (`claude/lb12r2e` 5585d2b8b, code dd687817c, spec `beta12-riders-review-20261208.md`, "the riders review"). Read on dd687817c (`S/` = `Ortho4XP/src/auto_patch_v2/`): `S/airport/group_attach.py`, `group_frame.py`, `group_record.py`, `pack_partition.py` (member build), `obj8.py` (components), `S/constraints/group_seat.py` and `group_publish.py` (contact path only), `tools/underside_riders.py`; specs `beta12-seating-arch-review-20261208.md` ("the arch review") and the riders review; RULINGS 12-02a, 12-07a, 12-07d, 12-08c, 12-08e, 12-08l. Products: `/Users/noah/XPTerrainBuilderData/.harness/frames/lb12r2e/` (rebake plans, cards, riders census). Section 11 lists what was not verified. The result of this review goes to the owner (12-07a (8)); section 7 holds the questions.

Owner law this review is written to (verbatim):
- 2026-12-08T07:40Z (RULINGS 12-08l): "Why would we be trying to identify any shapes at all? I thought we used a simple test to identify what objects were connected, and those all become a group that moves together. We don't want to take apart any of the users objects, except for splitting off entire separate objects that have a clear visible gap between them and anything else."
- 2026-12-08T01:05Z (RULINGS 12-08c): "The recommended approach is generally for all objects to be set to "on ground" so x-plane can seat them regardless of the terrain/elevation data used. The primary issue I'm aware of is custom packs that place a large number of objects all with the same anchor, assuming they will be on flat ground."

## 0. Verdict

1. **Both rounds improved a detector. The defect is the fallback behind it.** Every separate body with no floor of its own that no rule catches is seated with *its own lowest geometry on the solved surface* (`group_attach.py:206`, `group_record.py:574-577`, published as `z0 = median(S - y)`, `group_publish.py:19`). That is right only for a body whose bottom is at the ground. For any other body it is wrong by exactly its authored height. Each round wrote a better test for "authored in the air" (lb12r2d: a storey over the family's frame zero, vetoed by any ground read; lb12r2e: a storey over the ground levels of same-family seeds). Whatever a test cannot judge still falls through to that fallback: Toronto's tower lights 38.074 m, a hangar's roof units 14.3 m, Atlanta fuel-plant pieces 4.6 m.
2. **The fallback misreads 12-08c.** The owner's "on ground" is X-Plane's: the object's authored zero line on the ground, its geometry at the authored height above it. The code reads it as "lowest geometry on the ground" (arch review I4, `group_attach` rule 4).
3. **The lowest geometry is measured on a reduced copy of the object.** The plan keeps a file's components only when they are at least 0.3 m tall and not animated (`pack_partition.py:462-465`, `structures.toml:813`). At Kansas City one material sheet has 1,274 of its 2,647 components (105,288 of 224,303 triangles) below that height. At Toronto the SkyCharter hangar's body is one animated component and is not a part: the plan holds the hangar as five roof units 13.9 to 16.3 m up, and seats those (E1). "A separate piece in mid-air with nothing near it" is often a fragment of a connected object whose connecting geometry the reader dropped.
4. **Recommended architecture: the GROUND LINE (section 3).** Groups stay the connected sets of 12-08l. A separate body is put on the ground by its own bottom only when its own frame shows ground there (bottom within 0.5 m of its ground line). Every other body keeps its authored height over its ground line: a storey or more up it rides the building beside it (the pending question, Q1); otherwise its ground line stands on our ground. "Bottom on the surface" stops being a fallback. No row host, no cross-family host, no shape test. The seat and publication code do not change: only what a record's contact height means.
5. **Two of lb12r2e's reported findings are corrections of the control, not regressions** (section 2): the three Kansas City host changes and Cairo g42781. Its bar "0 of 149 change host or z0" compared a nearest-seed rule with a control built by the row-first rule the same spec rejected.
6. **One new owner question (Q2)**: pieces between 0.5 m and 3 m above the ground. About 150 at four airports (152 in section 5's table); today all are on the ground. Recommended: they keep their authored height.

## 1. Evidence

| # | Fact | Numbers |
|---|---|---|
| E1 | The plan's parts are not the object | Engine reader (`obj8.parse_obj8`, `solid_components`) on pack files. KMCI `Thong_Trimsheet_03.obj`: 2,647 components, 1,274 under 0.3 m tall (105,288 of 224,303 triangles), 790 of them at y 3 m or more. `Nghia-Trimsheet02.obj`: 907 of 1,470 thin (8,940 of 31,327 triangles; 349 at y >= 3). KATL `katl372_terminal_d_noao2_015.obj`: 479 of 1,150 thin (15,638 of 75,619; 362 at y >= 3). CYYZ `CYYZ_SkyCharter_HANGAR_8B.obj`: 6 components; the body (793 triangles, y 0.0..18.1) is animated and not a part; the plan's row `dsf:obj10622` is five parts of 14 triangles at y 13.88..16.34. `CA_CYYZ-Warehouse_2_Wall.obj`: 3 animated components hold 502 of 656 triangles. `CYYZ_Avis_Aircond.obj`: animated body 102 of 136 triangles, one part left at y 7.70..9.09. CYYZ plan `counts.moving_parts_dropped` 166. |
| E2 | The fallback | `group_attach.attach` ends in `Attached("free", ...)` (:206). `group_record.build` gives a record with no floor read `contacts=_part_feet(...)` (:577; lowest solid parts) and an `isolated` one `_lowest_feet(...)` (:574). `_isolates` (:585) sends a non-seed body standing on routed pavement to `isolated` with no test of where its bottom is. `self_placed` (`group_frame.py:138`) asks the bottom within 0.5 m of the ground line; the `air` route does not. |
| E3 | Who falls through (lb12r2e riders census joined to the plans; "ground line" here = lb12r2e's `max(G)`, else the family's zero line) | Pieces seated by the fallback with the bottom 3 m or more over the only ground line their frame has (no same-family seed in reach): CYYZ 16, KATL 6, KMCI 0, HECA 0, LDSP 0. Bottom between 0.5 and 3 m: with a same-family seed KMCI 18, CYYZ 6, KATL 67, HECA 43 (134); without one KMCI 2, CYYZ 11, KATL 4, HECA 9 (26). Bottom within 0.5 m or below: KMCI 247, LDSP 22, CYYZ 182, KATL 216, HECA 539. |
| E4 | The named losses are one class | Each stands alone on its own anchor family with no seed in it. CYYZ g10482 / g10481: row `dsf:obj9898` `CA_CYYZ-Tower_1_PosLight.obj`, one row on its anchor (2.6 to 6.0 m away), two components at y 32.32 and 38.00, nothing else in the file; apart from its twin, nothing of any group within 26 m (read out to 30 m). g13116..g13120: E1's hangar, anchor 0.7 m from g13116. g12515 `Warehouse_2_Wall` / `_ROOF` y 6.00; g9615 `Avis_Aircond` / `Avis_wall` y 3.855 up; g13083 ten parts of `FIREHALL_WALL.obj` y 3.71 up, the rest of that row (g13093, root `thin`) 4.0 m away and no seed. KATL g5332 / g5334 `katl413_fuel_plant13_003.obj` (3 components, all at y 4.67..4.74), anchor 5.8 m away, family of 9 rows with no seed; the nearest building with a floor (g101065) is 9.6 m away in another family. g105892 y 3.031 (0.031 over the storey), anchor 5.0 m. |
| E5 | The control held them at their authored height | Control z0 against the family frame `P`: g10482 170.322 / 169.972, g13116 170.752 / 170.658, g12515 172.580 / 172.705, g9615 159.932 / 159.530, g13083 169.801 / 169.632, g5332 293.284 / 293.408, g105892 296.032 / 295.536. The control (and lb12r2d) rode the nearest seed of any family: g5332's control `dz` -0.124 is g101065's `dz` (9.6 m away, another family) and g105892's +0.496 is g107133's (30.2 m away, another family). Across families that `dz` is not exact (arch review I1), but it is small, so the body stayed near its authored height by accident, not by rule. lb12r2e's step 4 sends "no same-family seed" to the fallback. |
| E6 | "New riders" are control defects fixed | CYYZ g4226 (`Terminal1_Parte24`, a 166 m2 slab at y 19.5, 1.2 m from g14636): control 150.870, now 170.328. g8553..g8562 (`Terminal3_Parte_19`, y 10.6 and 14.8): control 155.15, now 169.885. KATL g67374 (y 9.546, 3.0 m from g95517): control 296.384, now 305.925. Each was on the ground under its authored height in the control. |
| E7 | The three KMCI host changes | Plan distance by part outlines: g16778 (y 4.334) is 1.47 m from g15851 (lb12r2e's host) and 18.71 m from g9424 (the control's); the two seats differ by 1.620. g8001: 1.15 m from g9029 (new), 7.48 m from g8895 (control); 0.000. g8062: 20.19 m from g16634 (new), 21.17 m from g8088 (control); 0.060. |
| E8 | HECA g42781 | Three parts: slabs at y 3.82 (365 m2) and 4.16, an edge strip y 3.82..5.45 flagged `line`. Family 39 (9 rows, anchor 22.9 m away, `P` 123.931); host g42772 is the same family's building (base y -0.012, z0 124.397). Now 124.397: the slab 3.82 m over that building's ground. Control 138.959: 14.56 m higher. |
| E9 | "Line-held" pieces are two classes | KATL g4281: six `line` parts y 0.0..3.2 with feet (posts) under a slab at y 3.2; CYYZ g10229: `line` parts from y 0.0 under tanks at y 3.0. Their bottoms are at the zero line; `_solid` (`group_record.py:359`) leaves posts out of `low`, so they read 3.2 and 3.0 and hang. KATL g104065: a 183 m2 slab at y 3.667 with an edge strip from y 3.467: nothing below 3.47; hanging is the right verdict (it rides g104080, 0.89 m away, 303.240). |
| E10 | Hosts that are not same-family seeds do not carry | Scout simulation on the KMCI plan, host = nearest body standing on its own bottom: 16 of 131 riders change host; g9873 -1.45, g8062 +1.09, g8439 -0.99 (non-seed neighbours 2 to 4 m away are seated 1 m or more off the seed beside them). Across families a host's `dz` belongs to its own anchor: CYYZ `Terminal1_Anexo_3` pieces stand 760 to 1,200 m from their anchor. |
| E11 | Riding a far host near the ground is unsafe | Same simulation, pieces 0.5 to 3 m up riding their nearest same-family seed: KMCI g33998 (0.65 m up, host 64 m away) lands 2.23 m under the surface; HECA g4330 (2.83 m up, on g55556, the 33,558-part group over real relief) 11.73 m over it; HECA g35047 (0.53 m up, host 33 m) +4.54. At KATL, where each building is its own family with the anchor at the building, the same pieces rise by exactly their authored height (g67461 2.40 for 2.405, host 2.0 m away). lb12r2e's cards say the same of the riders it has: height over the surface off the authored height by more than 0.5 m for 1 of 165 read at KATL, 50 of 94 at KMCI (35 over 3 m), 18 of 35 at HECA. |

## 2. Root cause of both misses, and lb12r2e's findings one by one

**lb12r2d (30 floaters against 76 step-B riders).** One population judged by two tests (riders review section 0). Its "storey" was measured against the family's frame zero and any ground read vetoed it. The pieces the test let go went to the fallback or to a seed that was not theirs.

**lb12r2e.** The comparison of authored heights inside one anchor family is sound and stays. Three things around it were not:
- Step 4. "No same-family seed in reach" was read as "on the ground". In packs that place one building per anchor (CYYZ, KATL) a hung object often *is* its whole family (E4), so there is never a seed. The spec measured its rule only at KMCI and LDSP, where families are districts (principle 19 of 12-07d).
- Bar A2 and its STOP ("any of the 149 changes host or z0"). Host identity is not an observable. The control's hosts came from the row-first choice the spec itself replaced, and the spec's own section 9 said the lane's outlines might differ. The 12-07d template gates heights at the visibility bar, never identities.
- `low` from solid parts only, while 12-05a/b (12-07d "Numbers") counts posts as contacts.

| lb12r2e finding | Class | Under section 3 |
|---|---|---|
| 3 of 149 KMCI riders change host (g8001 0, g8062 -0.060, g16778 -1.620) | The new host is the nearer seed (E7). Bar defect. | Same hosts as lb12r2e. g16778 39.2971003,-94.6930225 at 304.130 is a named sim read. |
| Step 4 drops CYYZ g10482 -38.074, g10481 -32.374, g13116..g13120 -14.3..-16.1, g12515 -5.7, g9615 -4.3, g13083 -3.8; KATL g5332 / g5334 -4.6, g105892 -3.5 | The fallback (E2 to E5) | Each stands as authored on its own anchor: back within 0.5 m of the control (section 5). |
| KATL g96144 -31.404 | Same class: `katl31_terminal_e_023.obj`, y 18.85, sent to `isolated` by the pavement route and put on the apron | Rides its family's seed if one is in reach, else stands 18.85 m over its ground line. Not re-derived (section 10). |
| New riders CYYZ g4226, g8553..g8562, KATL g67374 | Control defects fixed (E6) | Kept. |
| Line-held pieces hang: KATL g4281, CYYZ g10229 | `low` leaves the posts out (E9) | On the ground on their posts. |
| KATL g104065, HECA g42781 (-14.562) | Right as lb12r2e has them (E8, E9) | Kept. |
| `object_defs` KMCI 1,830 against 1,826 | Not traced (section 10). A changed host changes which parts of a row share a `dz`; a row is cut where they differ by more than the bar (arch review I3). | Reported with each new cut and its `dz` difference; not gated against a control whose hosts differ. |
| B (movers against the control's seat) and C (a seed is isolated only when self-placed AND on the airside) passed | | Kept unchanged. |

## 3. Recommended architecture: the ground line

What moves with what, in three sentences:

1. **Parts joined by the touching test are one group and move by one vertical displacement** (12-08l, 12-07a (6)). Unchanged.
2. **A separate body stands on the ground on its own only when its own frame shows ground at its bottom.**
3. **Any other separate body keeps its authored height.** It is never seated by its bottom.

Definitions, all pack facts, none a shape:
- BODY: a `building` record with no floor of its own (today's PIECE; the seed test is unchanged).
- BOTTOM: the lowest geometry of every part the body holds, posts and edge strips included (12-05a/b), in its family's frame.
- GROUND LINE `L`: the highest ground level its own anchor family shows near it: the floor, lower levels and wall door line of that family's seeds within `coarsen_reach_m` (100 m), which is lb12r2e's `max(G)`; and the family's zero line (`y = -agl`, where X-Plane puts the ground under the anchor) when the anchor point lies within that reach of the body or when no such seed does. `L` therefore always exists.
- `h = BOTTOM - L`: the authored height of the body's bottom over its ground.

| Order | Case | Outcome |
|---|---|---|
| 1 | OVER a seed's level outlines (today's rule 1) | Rides that seed. Unchanged: this is connection in the plan view (12-02a). |
| 2 | On a seed's LOWER level in its own row (today's rule 2) | Rides the seed. Unchanged, interim until the lower pad exists (G3c). |
| 3 | `h <= 0.5` (the ground visibility bar) | ON THE GROUND: its bottom on the solved surface, as today. Arch review I5 (an object on the airside takes it as it is) applies to these bodies only. |
| 4 | `h >= storey` (3.0 m) and a same-family seed in reach | HUNG: rides the nearest such seed at its `dz` (lb12r2e's rule 3; owner question Q1). Nearest is measured to the seed's whole plan footprint. |
| 5 | Everything else: `0.5 < h < storey`, or `h >= storey` with no same-family seed in reach | STANDS OFF THE GROUND AS AUTHORED: its ground line `L` on our ground, its bottom `h` above it. Where the family's anchor is within reach and the family has no seed there, "our ground" is the ground at the anchor: the authored rows stand exactly where X-Plane puts them and are not written (12-08c (1)). Otherwise it is the solved surface under the body. Owner question Q2 covers the part of this row under a storey. |

Why this is one architecture and not a third patch:
- The seat of every body is the same statement: *its ground line goes on our ground.* Rows 3 and 5 differ only in where the line is (at the bottom, or `h` under it). Row 4 is the same statement through the building that owns the line. There is no case left for a fallback.
- It needs no carrier where none is exact. A carrier's `dz` transfers only inside one anchor family (arch review I1/I2). Hosts by row (lb12r2d), by nearest structure of any family, or by non-seed neighbours each fail on some pack (E7, E10).
- It is stable against the reduced reader (E1). A fragment whose body the reader dropped is never dragged to the ground: it stands at the authored height, which is where the dropped body still is.
- Twins get one verdict: only authored heights are compared, never the DEM or the solved surface (riders review section 3, kept).
- A storey is already the law's measure of how far the model is trusted against the ground (12-07a (2), 12-04e). Within a storey of the ground, the ground under the piece places it. A storey or more up, the building does. Measured reason for the split: E11.

How it is carried by the existing code (the reason the change is small): a record's `contacts` are `(lat, lon, y)` samples and the publication seat is `z0 = median(S - y)` over them. Row 3 writes the bottom's `y` there, as today. Row 5 writes `L` there: at the body's lowest parts, or at the family's anchor point in the at-the-anchor case. Nothing in `group_seat.py` or `group_publish.py` changes. The on-ground write (arch review I7: a row whose landing equals its wanted height is not written) then leaves the Toronto rows untouched by construction.

What it does not use: placement rows as hosts; seeds of another family; a piece's shape; the DEM or the solved surface in any verdict.

Consumer census (RULINGS 2026-08-30l) of the one field whose meaning widens, `GroupRecord.contacts`:

| Pass reading it | Today | With row 5 |
|---|---|---|
| `group_seat._estimate` (between-stages estimate) | median of DEM minus `y` | same formula, `y = L` |
| `group_publish._rule5` (`contacts` seat) | median of `S - y` | same |
| `group_publish._isolated` (lowest feet) | reads `contacts` of `isolated` records | row 5 bodies are never `isolated` |
| `group_record._airside_test` (I5 predicate) | most contacts on routed pavement | asked of row 3 bodies only |
| `group_record._place_of` (`group_record.py:779`) | the record's place `at`: root, else door line, else the mean of `contacts`, else parts | A row 5 body at the anchor carries its contact at the anchor point (2.6 to 6.0 m off the body at the Toronto tower lights, up to 100 m by the rule). Its place must stay on the body: take it from the parts for `stand` bodies. Sites, cards and the drawn gate name bodies by `at`. |
| `model/group_record.py:284,308` (plan to / from dict) | carries `contacts` | unchanged; the plan also carries the new `piece` value (section 4) |
| `tools/underside_frame.py:61-87` (`_sig`, `_contact_y`, `_airside` report) | change signature; median contact `y`; share of contacts on routed pavement | report only: for a `stand` body the median `y` is `L`, not a bottom, and the pavement share is asked of row 3 bodies only, as in `_airside_test` |
| `tools/harness/record_card.py` (R_contact, carried table) | contact residual | a row 5 body is judged like a rider: by its clearance `h` against `S`, in the "hung and carried" table |

No heightfield or patch geometry reads it (a pad-less body pins nothing).

## 4. What changes against the lb12r2e design

| File | Change |
|---|---|
| `S/airport/group_attach.py` | `Piece.low` becomes the bottom of every part. `Piece` gains its family's zero line and the plan distance from its footprint to the family's anchor. `_aloft` returns `h` against `L` (always defined). `attach` returns `ground` (row 3), `hung` (row 4, unchanged) or `stand` (row 5, with `h` and an at-the-anchor flag) in place of `free`. `_hung` stays the one comparison Q1 turns off. |
| `S/airport/group_record.py` | `_attach` fills the new `Piece` fields (`low` from all parts, not `_solid`). In `build`: a `stand` body's `contacts` carry `L` (place: the anchor, or its lowest parts). `_isolates` is asked only for `ground` bodies. `_part_feet` and `_lowest_feet` stay for `ground` and `isolated` bodies. `GroupRecord.aloft_m` already carries `h`; `piece` gains the value `stand`. |
| `S/model/group_record.py` | `piece` vocabulary only (plan version unchanged if the field stays a string). |
| `S/constraints/group_seat.py`, `group_publish.py` | None. |
| `tools/underside_riders.py`, `tools/harness/record_card.py` | Census: per body `BOTTOM`, `L` and its source (seed level, or zero line), `h`, row of the table, host, anchor distance. Card: `stand` bodies join the "hung and carried" table with `h`, height over `S` and their difference. |

Deleted: "bottom on the surface" as the catch-all (`free`); the pavement route to `isolated` for bodies with no ground at their bottom. Kept from lb12r2e: the seed test, rules 1 and 2, rule 3's comparison and host, `_isolates`' seed clause (objective C), the card's B1 to B3.

Build-time impact: none expected (one comparison per body; KMCI record build 14.25 s in the census).

## 5. Predicted tables (scout re-implementation on the lb12r2e plans; the lane's census re-derives them)

`max(G)` and "a same-family seed in reach" are taken from the lane's own census (`low - aloft`; `aloft` present); bottoms, zero lines and anchor distances from the plans. "At the anchor": no same-family seed in reach and the family's anchor within 100 m. "Far from it": the surface under the body. Row 3 holds the bodies whose bottom lies more than 0.5 m under their line (KMCI 69, LDSP 9, CYYZ 46, KATL 16, HECA 86), unchanged.

| | Rows 1, 2 | Row 3 ground | Row 4 hung | Row 5 under a storey (Q2) | Row 5 a storey up, no family seed |
|---|---|---|---|---|---|
| KMCI (458 bodies) | 60 | 248 | 131, same hosts as lb12r2e | 18 with a seed, 1 at the anchor (g1766) | 0 |
| LDSP (22) | 0 | 22 | 0 | 0 | 0 |
| CYYZ (261; 16 riders not re-derived) | 7 | 183 + g10229 | 22 | 6 with a seed, 3 at the anchor (the sign boards), 8 far from it | 10 at the anchor (g10482, g10481, g13116..g13120, g12515, g9615, g13083), 5 far from it (`Terminal1_Anexo_3`, y 5.67..6.73) |
| KATL (494; 3 not re-derived) | 22 | 222 + g4281 | 176 | 64 with a seed, 1 at the anchor (g105888) | 3 at the anchor (g5332, g5334, g105892), 2 far from it (g99724, g99725, y 3.9) |
| HECA (634) | 15 | 540 | 28 | 42 with a seed, 9 far from the anchor | 0 |

Predicted seats of the named losses (row 5 at the anchor: the family frame `P`, moved only by what the solve does to the ground at the anchor): g10482 and g10481 169.972 (control 170.322); g13116..g13120 170.658 (170.752); g12515 172.705 (172.580); g9615 159.530 (159.932); g13083 169.632 (169.801); KATL g5332 and g5334 293.408 (293.284); g105892 295.536 (296.032). Off the control by 0.09 to 0.50 m: the control rode each on a seed of another family.

## 6. Bars (12-07d template; record cards on replay; control = lb12r2d head as in lb12r2e; code base = lb12r2e dd687817c)

**1. Scorecard and named witnesses (no group worse than the control by more than 0.5 m; these improve or hold).** A body "as authored at its anchor" passes when its z0 is within 0.05 of X-Plane's own landing (its family frame `P` plus what the solve moved the ground at the anchor) and its rows are not written; the control's z0 is reported beside it.
- CYYZ tower lights 43.67906,-79.63564: g10482 and g10481 as authored at 169.972 (control 170.322; lb12r2e 132.248 and 137.948); row `dsf:obj9898` not written.
- CYYZ SkyCharter hangar 43.6935,-79.6499: g13116..g13120 one z0, as authored at 170.658 (control 170.752; lb12r2e 156.468, 154.606); row `dsf:obj10622` not written.
- CYYZ g12515 43.6796242,-79.6657877 as authored at 172.705 (control 172.580; lb12r2e 166.847); g9615 43.6718369,-79.5923211 at 159.530 (159.932; 155.637); g13083 43.6913726,-79.6465966 at 169.632 (169.801; 165.958).
- KATL fuel plant 33.65222,-84.41790: g5332 and g5334 as authored at 293.408 (control 293.284; lb12r2e 288.687, 288.648); g105892 33.6571096,-84.4181101 at 295.536 (296.032; 292.526).
- KATL g99724 33.6533323,-84.414609 and g99725: bottom 3.898 over the surface under them (control 294.463; lb12r2e 293.380, 293.322).
- KATL g96144 33.6377166,-84.4196753: not 282.680; its bottom at least 18.85 m less `L` over the surface; rule, host and z0 reported against 305.512.
- Kept from lb12r2e within 0.001: CYYZ g4226 43.6800023,-79.6116228 170.328 and g8553 43.6859652,-79.6211911 169.885 on g14636; KATL g67374 33.6413097,-84.4294571 305.925 on g95517 and g104065 33.6529762,-84.4298022 303.240 on g104080; HECA g42781 30.1107073,31.4286652 124.397 on g42772; KMCI g46383 39.2987924,-94.7194863 310.687.
- KMCI: the 131 row-4 riders and the 60 of rows 1 and 2 at lb12r2e's host and z0 (0 changed against lb12r2e). Against the control: g8001 0.000, g8062 -0.060, g16778 -1.620 listed with both hosts and distances (E7), not failed.
- LDSP: all 22 bodies row 3; stairs 43.536407,16.297824 g3110 15.743, g3182 15.749, g3092 15.719 within 0.001; none of g9761, g9762, g9763, g9792, g9803, g9813 rides g9650.
- On their posts: KATL g4281 33.6414538,-84.4215182 and CYYZ g10229 43.668001,-79.6223908 row 3, contact within 0.5 (lb12r2e's card has g10229 0.675 under the surface while riding; control z0 292.420 and 162.956 reported).

**2. Airside.** Movers at most 0.5 m, no new airside violation, thresholds on pins. Patch bodies identical to lb12r2e at every replayed airport (a pad-less body pins nothing); any difference is a STOP.

**3. Structural, bar 0 at every replayed airport.**
- A body with no floor of its own seated by its bottom (`contacts` or `isolated`) while `h > 0.5`.
- A row-4 rider not at its host's `dz` (`R_carried`), or riding a seed of another family.
- A row-5 body whose published bottom is not `h` over its ground within 0.05, or is under the solved surface.
- `unseated`, and failed reads of arch review I4.

**4. Reported in their own tables, never gated.** Row-5 bodies with `h`, place and seat; where a row-4 or row-5 body's height over the surface differs from `h` by more than 0.5 m (relief between the building and the piece: the G3 table); every body whose verdict a `line` part decides; groundside rows and excepted classes.

**5. Evidence.** Replay only (11-17r), captures `lb12base/cap` (KMCI, LDSP) and `lb12r1/cap` (HECA, KATL, CYYZ, PHLI, EGLL). Object count (12-07b): `object_defs` KMCI not above 1,830 and LDSP not above lb12r2e's, each cut against 1,826 listed with its `dz` difference (site 39.3007134,-94.7074407).

**If Q2 is yes** (row 5 under a storey stands off the ground): each such body's bottom `h` over the surface within 0.05. Sites: KATL concourse D 33.6426666,-84.4295272 (g67461, `h` 2.405, today 303.525: expected 305.93); KATL g4242 33.6415196,-84.4217788 (`h` 2.918, today 289.901); KATL fire station g111570 33.6289389,-84.4320552 (`h` 2.576); CYYZ sign boards g13920 43.6581501,-79.6238614, g13922, g13924 (`h` 1.657, each alone on its anchor: rows not written; today 149.821, 145.031, 144.524); CYYZ g14680 43.6784175,-79.6063601 (`h` 2.872); KMCI g22996 39.3124956,-94.7116337 (`h` 2.37) and g4091 39.3042423,-94.7090601 (`h` 2.71). **If Q2 is no**: row 5 under a storey is row 3; those bodies are unchanged against lb12r2e (bar 0 changed) and the tables of section 5 list them.

## 7. Owner questions (plain words)

**Q1 (pending; the master recommended yes; lb12r2e runs on yes).** "At Kansas City about 150 small separate pieces sit in mid-air beside buildings: wall lights, roof-edge strips and trim, 3 to 19 m above the building's floor. May a separate piece that the author placed a storey (3 m) or more above the ground level of the buildings on its own anchor stay at its authored height beside the nearest of those buildings and move up or down with it?" Recommendation: **yes**, unchanged. With "no", those pieces would stand at their authored height over the ground under them instead of moving with the building. Where the ground beside a building is not at the level of its floor they would end that much off: on lb12r2e's Kansas City card, 35 of the 94 carried pieces with a surface read differ by more than 3 m (28 on the terminal), 9 by more than 7 m.

**Q2 (new).** "Small separate pieces between knee height and one storey. At Atlanta, Toronto, Cairo and Kansas City about 150 small separate pieces sit between half a metre and 3 m above the ground of the building beside them: at Atlanta a dozen about 2.4 m up the walls of concourse D, others on concourse F, on the fire station and on the fuel plants; at Toronto pieces 2.9 m up the Terminal 1 annex and three road-sign boards 1.7 m up south of the field. The 3 m rule puts every one of them on the ground today. May a separate piece whose bottom is more than half a metre above the ground keep its authored height above the ground under it, so that only pieces whose bottom is within half a metre of the ground are stood on the ground?" Recommendation: **yes**. At Atlanta one file of concourse D has a piece 9.5 m up that stays on the building and twelve pieces 2.4 m up that lie on the apron.

**For the owner's information, no decision needed.** At Toronto the control tower's two position lights (a small separate object placed beside the tower, 32 m and 38 m up) and the roof units of the SkyCharter hangar in the business-aviation area dropped to the ground in the last round. Under this review such an object is left exactly as its author placed it, which is your 12-08c rule; that last round broke it.

**Master, not owner.** A text-only RULINGS entry: in 12-08c "on ground" means the object's authored zero on the ground (the row unchanged), never its lowest geometry on the ground; and bars for riders gate heights at the visibility bar, never host identity.

## 8. Lane plan (one Opus lane, after the owner's answers; branch from `claude/lb12r2e` dd687817c)

Replay evidence only (11-17r); never raise the lane cap; delete scratch builds when reporting; one replay at a time; `tools/blast.py <file>` before each edit; CI registry gates (windows_text_io, patch_env_classification, tile_failures, console_encoding); report net lines and new public symbols. Brief cites RULINGS 12-07d, 12-08c, 12-08l and this spec.

| Step | What | Files | Evidence |
|---|---|---|---|
| 0 census (tools only) | Per body: `BOTTOM` from all parts and from solid parts, `L` and its source, `h`, table row, host, anchor distance; today's verdict beside it. | `tools/underside_riders.py` | Section 5's table from the lane's own records at KMCI, LDSP, CYYZ, KATL, HECA. |
| 1 rule | Section 3 rows 3 to 5; section 4. | `S/airport/group_attach.py`, `group_record.py`, `S/model/group_record.py`, `tests/auto_patch_v2/test_group_attach.py`, `test_group_record.py` | Synthetic first: a file of two boxes at y 32 and 38 alone on its anchor is not written; a family of one row whose only parts stand 14 m up stands at `P`; a slab on posts from y 0 is on the ground and the same slab with an edge strip from y 3.5 is not; twins at one `y` get one verdict on any DEM; a body 2.4 m up beside its seed stands 2.4 m over the surface under it (Q2 yes) or on it (Q2 no). Then replays and cards: bars of section 6. |
| 2 card | `stand` bodies in the "hung and carried" table; section 6 table 4. | `tools/harness/record_card.py` | Cards at all seven captures. |

STOP and report, do not proceed:
- Step 0: the lane's table differs from section 5 by more than 3 bodies at KMCI or LDSP, or by more than 10 at CYYZ, KATL or HECA (the scout could not re-derive 16 and 3 bodies at the first two); a body with a floor read lands in row 4 or 5; more than 5 bodies per airport change verdict because of a `line` part; any LDSP body leaves row 3.
- Step 1: a KMCI row-4 rider changes host or z0 against lb12r2e; a patch body differs from lb12r2e's; a named loss of section 6 stays more than 0.5 m from the control.

Not in this round: admitting thin and animated components to the connection test (section 9); hosts across families; bodies whose bottom lies more than 0.5 m under their ground line (KMCI 69, CYYZ 46, KATL 16, HECA 86, LDSP 9: bottom on the surface as today); the view's own classes; G3 pads; re-anchoring (12-08c (4)).

## 9. Upstream finding for a later objective: the connection test sees a reduced object

12-08l's "simple test of what is connected" runs on the plan's parts, and E1 shows what is missing from them: every component under 0.3 m tall (roof sheets, slabs, canopies, trim faces) and every animated one (the body of a hangar whose doors move). Section 3 makes seating safe against that loss; it does not restore the connection. The lawful repair is to let such a component LINK what it touches while it still witnesses no ground. First a census, tools only: for every row-4 and row-5 body, does a component of its own row that the plan dropped touch both it and a seed? The answer says how many of the "separate pieces" are separate at all, and what the added parts cost (KMCI holds 79,858 parts today; one material sheet alone would add 1,274). Not measured here; it needs a partition census, not a build.

## 10. Sim reads that would settle what replays cannot

1. Toronto, the control tower: its two red position lights, on the tower or on the ground.
2. Toronto, the SkyCharter hangar in the business-aviation area on the north side: the building itself, and the units on its roof.
3. Kansas City, cargo area east of the terminal (39.2971,-94.6930): the small concrete piece 4.3 m up beside building g15851; on that building, or 1.6 m off it.
4. Atlanta, concourse D, apron side near its north end: the small pieces about 2.4 m up the wall; on the wall, or lying on the apron.
5. Atlanta, the low building with a flat canopy beside it at 33.65298,-84.42980 (g104065): the canopy 3.7 m up beside the building, or on the ground.
6. Cairo, the fire station on the east side (30.11071,31.42867): its canopy beside the station at roof height, or 14 m above it.

## 11. Not verified

- No build, replay or test was run; `tools/blast.py` was not run; section 4's file list is from module reads.
- Section 5 and E10 / E11 are the scout's re-implementation on the saved lb12r2e plans: part rings for footprints, records for seeds, the census's `aloft` for `max(G)`. 16 CYYZ riders and 3 KATL bodies could not be joined (their part ids are not in the plan's units; g8553 and g96144 among them); their rows come from the census and the cards only.
- KATL g96144's family and whether a same-family seed is in its reach were not derived.
- Predicted seats at the anchor assume the solved surface at the anchor equals the plan's `anchor_z`; the cards will show the difference.
- What the writer does with a dropped animated body (E1) was not traced. `pack_partition._still_parts`' doc says a component no body owns goes to the nearest body by plan centroid: on that reading the whole SkyCharter hangar followed its roof units 14.3 m down in lb12r2e. No built scenery was inspected.
- E1 opened eight pack files; no count of dropped components was made per airport. Whether a dropped component joins any Kansas City piece to its building was not checked (section 9's census).
- `object_defs` KMCI 1,830 against 1,826 and the Thong row site were not traced; the lane's report was read through the master's summary only.
- lb12r2d's row-first host rule was read from the riders review and the commit titles, not from its code.
- Whether 0.5 m is the right height for row 3 was not swept. Bodies just over it exist (CYYZ seven `Terminal1_Anexo_3` pieces at 0.51, HECA g35047 0.53, g35059 0.55, KMCI g33659 0.54 by its nearest seed); under row 5 each moves by its own `h`, about half a metre.
- The ground line uses the highest level over 100 m (`max(G)`), as lb12r2e. Judged against its nearest seed alone, KMCI g9883 (39.2959065,-94.6909304) stands 4.51 m up, not 1.85, and would ride g15950 like its three neighbours; under this review it stands 1.85 m over the ground under it. Listed for the sim read; not settled.
- Landmark names in sections 7 and 10 (control tower, concourse D, fire stations, business-aviation area, cargo area) are read from file and folder names in the packs, not from charts.
- RULINGS 12-07a, 12-07d, 12-08l were read on main (2a79c82f3); 12-08c, 12-08e, 12-02a on this branch.
