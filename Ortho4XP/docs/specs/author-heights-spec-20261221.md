# Spec: ground, roads and seating between the author's shapes (goal card author-heights-20261221, XPTerrainBuilder side)

M = measured by me. C = read in code. I = inferred.
Paths are under `/Users/noah/XPTerrainBuilder/.claude/worktrees/keen-chandrasekhar-f773ea/Ortho4XP/src/auto_patch_v2/` unless they start with `src/`, `tools/` or `docs/`.
"Drawn" means the built patch and mesh in worktree `vibrant-moser-4c72f2`. "Survey" is the usgs3dep raster.

## 0. What to know first
1. **The 1 % apron preference lifts the KMRY terminal and apron (M).** Without it they stand 0.55 and 0.70 m over the survey, instead of 2.55 and 3.35. It is an owner ruling (2026-10-09k), so it needs one intent answer (part 7).
2. **At KDFW 11 and 13 the survey itself buries the pack's roads (M).** The survey there is 180-182 m and the pack's roads are 176-179.5. "Follow the survey" alone would bury them deeper. The converter's road surfaces, used as an upper limit, are required.
3. **Dropping the duplicate map road alone makes 11 and 13 worse (M).** Our road is already below the survey there. The limit must land first or together with the drop.
4. **The rule for (1) already exists.** `constraints/object_floor.py:173` holds ground under a deck at min(underside - 0.05, survey). Feed it road surfaces.
5. **Two listed faults are not simple errors of ours (M).** The -10.50 at KMRY 36.583201,-121.831259 is the author's own step. The north hangar pads at KMRY stand over the survey under hard airside grade law.

## 1. Causes

### a. KMRY terminal pad `building5` (57.55): caused by b
- M: its corner v7608 is shared with apron pav2921 and stands at 57.55 (survey 54.99, apron trend target 54.56).
- C: the pad takes the level of the apron it fronts (`constraints/pads.py` `pad_frontage_level`; `constraints/platform.py` `frontage_hold_rows`). Its own survey level is dropped in `pad_datum_withdrawn` (`pads.py:588`).
- M: with the preference dropped, v7608 falls to 55.55.

### b. KMRY apron pav2921 (+3.35 at v7538): proven by ablation
- Setter: the 1 % "preferred tier" rows, `constraints/apron.py:111` (`PREFERENCE_RULING`), minted by `_Tier` at `apron.py:257-261`. They are priced at `law` = 300 against `apron_trend` = 30 (`law/emit.toml:514`, `:629`).
- M: the survey breaks 16,199 of the 30,397 preference rows on this apron, by up to 3.53 m. The survey slope is about 2.2 % toward the lots.
- KMRY replays from classify, height over survey:

| Arm | v7538 apron | v7608 terminal | Stage-1 hard rows violated |
|---|---|---|---|
| base | +3.35 | +2.55 | 71 |
| drop deck anchors | +3.35 | +2.55 | 71 |
| drop no_step | +3.65 | +2.84 | 72 |
| drop apron body chords | +3.22 | +2.47 | 73 |
| `apron_trend` 3000 | +0.87 | +0.33 | 274 (max 0.315 m) |
| **drop 1 % preference** | **+0.70** | **+0.55** | **16** |

- Refuted as causes: the author's contacts through the deck-anchor rows, the no_step pairs, and the trend fit (its target there is 53.31, the survey 53.24).
- M: hard law allows 52.13 at v7538, so airside grade law does not force the lift.
- Raising the trend weight is not the fix: it breaks more hard rows and is a tuned number.

**The other pads near his ground at KMRY (M).** Buildings 7-16 (north hangars, 36.5910..36.5918) stay about +3 to +3.8 m in every arm that keeps the no_step rows.
- They front apron pav2966, which stands at 52.4-53.7 on a survey of 49.3-50.6.
- For v3324 (built 53.68) the hard rows from a runway point at 67.16 (survey 67.07) give a floor of 53.97. My bound is approximate by about 0.3 m.
- So these are to be listed as "airside grade law", not fixed.

**Not attributed:** the KPHX and KDFW pads over 1 m (12/41, 14/69, 13/40). They need fresh captures (part 6).

### c. KMRY east end: two different causes
**+10.15 at 36.582242,-121.833863 is ours.**
- M: v34091 (73.24, survey 63.09) is on `graded_strip adjacent_ground:taxi:F:zone2#21`. Its only row is the strip law (`constraints/zones.py`), which holds it -0.71..-0.30 m under the taxiway edge.
- M: going north the survey rises from 63.1 to 77.0 over about 52 m. Service road pav2403 lies 4-6 m south at 62.2.
- C + M: the strip should end where the ground falls away (`planar/terrain_edge.py` `_crest_geometry`, called from `planar/zones.py` `zone_regions`).
  - The code asks whether the DEM falls more than 1:3 over a 15 m probe.
  - This slope is right at that limit. Only 11 cells of a 156,241 m2 region qualify, the nearest 19 m from the site, so the strip is not cut there.
- C: ruling 2026-09-10b says "where the DEM falls below **the ring's surface** faster than the bank slope". The code compares the DEM with itself. **This is a missed reading of an existing ruling.**

**-10.50 at 36.583201,-121.831259 is his.**
- M: his pad #492 (61.09 drawn) lies 0.7 m from his floor #1543 (70.0-70.6 before the +0.996 shift). It is drawn as authored.
- The card also says "must not change: the ground the author shaped". Leave it, and ask the converter to confirm both shapes.

### d. KPHX 33.43485,-111.9925
- **Hump (M + C):** deck #605 (4,677 m2, underside about 342) has no floor of the file under it.
  - `planar/object_floor_cells.py:219-236` mints `object_floor:ag1.605` as UNDER_DECK.
  - `constraints/object_floor.py:173` pins it at 341.81. His floors on either side are at 337.35..341.93 (#197) and 341.04 (#200).
  - The rule only keeps ground from piercing the deck. Nothing carries the passage through.
- **Spike (M):** `service_road pav183#5` (506 m2, 344.79..346.59, survey about 345.3) is an 8.5 m strip of pavement page between the edge of floor #200 and the edge of deck #605. No authored face covers it, so it stays on the survey.

### e. KDFW
**Site 9, 32.908711,-97.040756: same cause as d.** Pieces `ag1.843#2-#5` are pinned at 176.57..178.45. His floors either side are 172.3 and 172.5 (converter's figures). Floor #21 is drawn at 169.15..173.47.

**Sites 11, 12, 13: visible pack road faces against our mesh (M).**
Up-facing `KDFW_Central_bridges` faces within 60 m, at the installed rows, against the nearest mesh node.

| Site | On no floor/pad of his | Main cover | Face height | Buried area | Worst |
|---|---|---|---|---|---|
| 11 | 42 % | our `big_roads:-10756` | 178.36..178.59 | 457 of 457 m2 | +3.72 |
| 11 | | no way of ours (mesh) | 176.23..179.52 | 403 of 760 m2 | +4.62 |
| 11 | | our `big_roads:-1539` | 176.23..179.21 | 117 of 119 m2 | +3.07 |
| 12 | 45 % | `building18`, `big_roads:-27440`, mesh | 173..178.6 | about 290 m2 | +2.26 |
| 13 | 99 % | our `big_roads:-5952` | 176.38..177.68 | 759 of 759 m2 | +3.16 |
| 13 | | no way of ours (mesh) | 176.38..179.27 | 948 of 1,147 m2 | +3.31 |

- The converter's site 11 figures are **confirmed**: faces 176.23..179.52 (it said 176.2..179.3), our road 178.76..182.13. Its 47-67 % off-shape share uses an 80 m radius; mine is 42 / 45 / 99 % at 60 m.
- M: these map roads are below the survey, not above it. Medians: -10756 is -1.15 m, -5952 -0.98 m, -1539 -0.68 m. Their survey is 179.6-182.6.
- M: at site 11 the elevated road is OSM way -1538 (`bridge=yes`, `layer=1`), 0.8 m from the point. We correctly do not grade it. The burying way -10756 (`highway=secondary`, no bridge tag) is 6.3 m away.

**Site 12, not fully traced.** `building18` is his own pad #539 with `z: null`, which `airport/authored_ground.py:178-193` turns into one of our flat pads (176.16..176.44). It touches only his walls, no pavement. **I could not prove which row sets 176.3.** The lane's first step is `--why-at` there on a fresh KDFW capture.

**Site 13:** also his pad #188 (169.19 drawn) beside pad #511 (174.13), with walls between. Drawn as authored; leave it.

**Limits of the table.** Nearest-node reading overstates burial beside walls. At site 9 it also found 1,578 m2 of up-faces under his own floors #21 and #22. I take those to be hidden lower slabs (I), so the converter must export only faces visible from above.

## 2. The rule for ground between his shapes

> Ground between his shapes is the survey. It is lowered where a pack road or deck is above it, carried level-to-level where a way passes under a deck, and sloped at the bank grade to his edges and wall feet. Aircraft pavement and strips keep their hard grade law and win where they conflict; each such place is counted with its reason.

| # | Change | Where | Removed or narrowed |
|---|---|---|---|
| R1 | No 1 % preference where the pack ships its ground. The helicopter-apron switch already does this (`None if heli else pref_l`, `apron.py:257`), and the edge portion rows (`apron.py:480-508`) follow the same condition. | `constraints/apron.py` | 30,397 rows on pav2921 alone; no new key |
| R2 | The strip ends where the survey falls below **the strip's own surface**: pavement-edge level less the zone law's fall, exceeding `bank_slope` x distance out. The cut goes back along the ray to the last point within `edge_min_drop_m` of that surface. | `planar/terrain_edge.py` `_crest_geometry` | the 15 m DEM-against-itself test |
| R3 | Pack road surfaces are upper limits for ground (part 3b). | `planar/object_floor_cells.py`, `constraints/object_floor.py` | nothing new; the UNDER_DECK path gains input |
| R4 | Carry-through under decks (part 3a). | same two files | "held under the deck" as the level of a passage |
| R5 | His open edge with no wall gets the existing bank: `planar/pit_bank.py` pieces, toe pinned on the survey by `constraints/fill_bank.py` `_pit_toe`. Admit AUTHORED and UNDER_DECK floors to `model/floor_ground.banked_floors`. | those files | the vertical void band where the file has no wall and the ground beside it is not pavement |

- R5 as built (2026-12-23, KMRY past the end of 28L): an edge he blends (`FlattenFalloff`) is open even where it lies on the survey, since the structure's shift may lift it off. The strip that takes no bank ends at the top of a drop beyond the runway end (RULINGS 2026-10-15g (C)), as our own strip does. His banks that meet are one piece, and a slot between two of his edges on one level is sloped from the one to the other.
- R2 check on this site (I, from measured points): the drop is about 10 m at about 25 m from the pavement, about 0.38 against 0.33, so it triggers. Without the walk back a cliff of about 7 m would remain.
- R2 has no airport switch. It is the general ruling, so it must be replayed on every test airport.
- With R1 the pads need no rule of their own: a fronting pad follows its apron. Do not add a pad rule before the KPHX and KDFW replays show it is needed.
- Our flat pads yield under R3 because the knife already cuts pads (`cut_pads=True`, `object_floor_cells.py:243`).

## 3. Roads under decks, pack road surfaces, duplicate roads

### 3a. Carry-through (sites 5 and 9)
Site of change: the deck loop at `object_floor_cells.py:219-236`.
1. For each deck part with no floor of the file, find the floors of the file that meet that part, or face it across a strip.
2. **Two sides:** the surface runs straight between the two floors' edge heights. **One side:** it leaves the floor's edge level and climbs at the road cap to the survey at the far side.
3. The passage includes our groundside piece lying between a floor's end edge and the deck, limited to the ground between the two facing edges (reuse the pairing in `_midway`, :562). This removes pav183#5. Aircraft pavement is never taken.
4. Always at or below underside - 0.05 m. Where the carried level is less than the road's design clearance below the deck (`model/road_clearance.design_clearance_m`), count it; do not lower his floors.
5. Emit it as the same `tunnel_trench` face with its own triangles, so `Shape.triangles` and `_authored_z` work. In `_authored_pins` the min(z, survey) line (:173) must **not** apply to a carried part; it stays for part 3b.
6. If no floor meets the deck on either side, today's behaviour stays.

Reused law: 2026-12-18c (a ramp between two walls goes from one level to the other). `road_bridge_ceiling.py`, `bridge_span_release.py` and `viaduct_floor.py` read generated or mapped bridges and get no input at these packs, so they are models, not call sites.

### 3b. Pack road surfaces as a limit (sites 11, 12, 13)
**Existing pass that does it:** UNDER_DECK in `authored_ground_cells` plus `_authored_pins`.
- Input: the converter's visible road surfaces in `msfs_terrain.geojson` as `deck` features marked `source: "derived"`, with `under` = the lowest visible height of the drawn road there.
- `_shape` (`airport/authored_ground.py:142`) passes the mark through to `geom/authored_ground.Shape`.
- Inside his floors and pads nothing changes: line :223 already subtracts his own ground.
- Everywhere else ground becomes min(underside - 0.05, survey). Faces are also minted where we have no way today, which site 13 needs (948 m2 is bare mesh).
- **Airside exception:** a derived surface must not cut aircraft pavement, runway or strip cells. Today the deck knife cuts every cell except the runway, so this needs a condition. Where airside stands over a road face, airside wins; count it as `authored_road_under_airside`.
- Beside the road the ground rises to the survey on the R5 bank, unless his wall stands there.

### 3c. Duplicate map roads
**Existing pass that does it:** the ribbon mint's cover. `classify/ribbon_mint.py:498` `_cover` returns the ground where a mapped road is dropped as a duplicate of the pack's own route network, and `_mint_spans` (:393) drops those parts.
- Add the union of the derived road surfaces to `_cover`, and to its twin in `classify/evidence.py:472`.
- `frontage_road.py:146` and `pad_road_exit.py:169` read `_ribbon_ways` directly. The lane must confirm they do not re-mint a dropped road.
- `road_bridge_pack.pack_provides` is the same idea for generated bridges, but it reads placements, which are off at these packs.
- Expected drops: -10756, -5952, -1539 and -27440, over the parts under pack faces only.
- **3b and 3c land together**, for the reason in part 0 item 3.

## 4. Seating converted structures whole

### Which pass does it
- Today `seat_rows` / `row_seats` (`airport/authored_ground.py:220-262`) turn the numbered fixed rows into `MslSeat`s. `emit_stage.py:658-666` puts them in the plan, `src/auto_patch/object_stage.py:882` `_authored_half` writes them.
- `airport/dsf_write.py` `edit_dump` already rewrites a row of **any** kind as `OBJECT_MSL` when it has an `MslSeat`. Terrain-following rows need no new writer.

### New behaviour
1. **One zero per structure, no tilt.** At each contact, zero = finished ground - `up`. The structure's zero is the median over its contacts. If any contact has a `shape`, only those contacts are used; for them the result is his height plus the airport's one shift.
2. Every member row is written at zero + the member's `up`.
3. **Finished ground** is the solved patch surface, or the survey outside the patch. It is computed once, after the solve, in `emit_stage._rebake`.
4. **Disagreement:** seat anyway, and count `structure_contacts_disagree` with id, spread and worst contact when the spread exceeds `tolerance_m`.
5. **`up` null:** the member keeps today's treatment for its row (fixed rows + shift, others follow terrain), counted `structure_member_unknown`. Never guess.
6. **Two tiles:** the zeros go in the same record as the shifts (`pipeline/prefix.py:301` `_shift_record`, `o4_authored_shift_<ICAO>.json`) and into its digest, so `recorded_shift` rebuilds a tile whose patch stands on other zeros. Each tile writes only its own rows.

### What happens to today's rows

| Row today | After |
|---|---|
| Fixed, in a structure | zero + `up`; equals height + shift where the author stated the ground |
| Fixed, in no structure | unchanged: height + shift |
| Terrain-following, in a structure | written `OBJECT_MSL` at zero + `up` |
| In `follow` | untouched |
| In neither, or in both | file refused with the row named |

KMRY today: 3,040 fixed rows and 5,591 others (M).

**Removed:** the `runs` numbering for rows a structure covers. When every fixed row is covered by a structure, delete `DsfRows.fixed` and the run arithmetic in `row_seats`.

### Fields (draft schema, both copies identical when I read them)
- **Needed and present:** `id`; `members[].up.value`; `members[].rows[]` with tile, object, at, hdg, kind, value; `contacts[].member`, `at`, `up`, `shape`; `tolerance_m`; `tiles`; `follow[].rows`.
- **For checks only:** `zero_msl`, `stated`, `origins_on_shapes` (the 15 cm check), `spread_m`, `contacts[].ground_msl`, `contacts[].kind`.
- **Unused:** `fallback`, `evidence`, `counts`, `terrain_read`, `path`, structure `kind`.
- **Missing, required:**
  1. Per DSF: name, sha256 and object row count, as `msfs_terrain.geojson` has. Without it a changed pack is not caught.
  2. The sha256 of the `msfs_terrain.geojson` that `shape` indexes into.
  3. A rule for identical rows (same object, place, heading, value): a `count`, or a promise that each is listed.
  4. The precision of `at`, `hdg` and `value` as written in the DSF, so rows match exactly.
  5. A statement that every object row is in exactly one of `structures` or `follow`.
  6. For `path: true` members: whether the animated object has a DSF row to move.
- **Missing, required in `msfs_terrain.geojson`:** the derived road and ramp surfaces of 3b, visible-from-above faces only, with the lowest visible height per point.

## 5. Consumer census
Predicate everywhere: `airport.authored_ground is not None`, or a floor ref `object_floor:ag…`. Rows marked = are unchanged.

| Pass | file:line | Effect |
|---|---|---|
| Reader, `_shape`, `buildings` | `airport/authored_ground.py:115,142,178` | derived mark; structures file read here |
| Load | `airport/load.py:544-552,614` | reads the second file; same DSF check |
| DEM inset mask | `src/O4_Airport_Elevation_Insets.py:3612-3634` | must **exclude** derived surfaces, or the survey under elevated roads is masked |
| `Ground.plan` | `geom/authored_ground.py:183` | must exclude derived surfaces; feeds the three rows below |
| Apron trend sampling | `constraints/apron_trend.py:140-154` | = once `plan` excludes them |
| Footprints dropped on his ground | `airport/authored_ground.py:178` | = once `plan` excludes them |
| Author islands, reach after pads | `planar/reach_after_pads.py:200-250` | = ; check a road surface is not an island |
| Faces, bands, decks | `planar/object_floor_cells.py:143-262` | CHANGED: 3a, 3b |
| Our pads on two levels | `object_floor_cells.py:260` | = |
| Joined contacts | `object_floor_cells.py:415` | = |
| Walled cuts | `planar/walled_cuts.py:227` | = |
| One branch, no cuts of ours | `planar/build.py:336-354,741` | = |
| Seam carry | `planar/seam_carry.py:82-91` | carried parts must be included at a tile edge |
| Generated road bridges | `planar/road_bridge_gen.py:287` | = (off) |
| Zone regions, terrain edge | `planar/zones.py:314`, `planar/terrain_edge.py` | CHANGED: R2; keepouts gain the road surfaces |
| Banks | `planar/pit_bank.py`, `constraints/fill_bank.py:153` | CHANGED: R5 |
| Ribbon mint and reach | `classify/ribbon_mint.py:111,498,600` | CHANGED: 3c |
| Road chains | `classify/evidence.py:472` | CHANGED: 3c |
| Shift LP | `constraints/authored_ground.py:100` | = ; derived surfaces never enter it |
| Floor and rim pins | `constraints/object_floor.py:71-265` | CHANGED: carried parts skip min(survey) |
| Pavement inside a deck | `object_floor.py:140` `_under_decks` | = ; strips handled by 3b's airside condition |
| Contacts as anchors | `constraints/water_deck.py:98`, `deck_anchor.py:97,127` | = |
| Wall steps | `constraints/structure_wall_step.py:154` | reads decks: derived surfaces excluded |
| Threshold ranking | `constraints/runway_profile.py:576` | = |
| Apron tiers | `constraints/apron.py:257,480` | CHANGED: R1 |
| Shift record | `pipeline/prefix.py:277-345` | gains structure zeros |
| Partition skipped | `pipeline/build.py:196` | = |
| Rebake plan, header digest | `pipeline/emit_stage.py:285-300,486,658` | carries structure rows; digest covers zeros |
| Sidecar floors | `pipeline/publication.py:1636`, `emit/osm_adapter.py:230-244` | gains counts for carried and limited areas |
| Object stage writer | `src/auto_patch/object_stage.py:882-925,1857-1918` | writes structure rows |
| Freshness stamps | `src/auto_patch/driver.py:545,745`, `engine_v2.py:253` | must also hash the structures file |
| Code digests | `src/O4_Step_Code.py`, `src/O4_Object_Stage_Code.py`, `src/auto_patch/provenance_code.py` | = while no module is added |
| Drawn checks | `tools/harness/drawn_authored.py`, `drawn_roads.py`, `wall_matrix.py`; `tools/drawn_check.py:313`, `drawn_deck_trench.py:385`, `bridge_census.py:126` | the first extended; the rest must accept carried parts |

Other modules mention authored heights by name only, or I did not open them (part 8).
Emittability: carried and limited parts are triangle faces with their own corners, as his floors are today.

## 6. Lanes
Five lanes on separate files, able to run at the same time. No new module.

**First, for the master:** fresh KPHX and KDFW captures. The held ones read older `msfs_terrain.geojson` files (KPHX e83ec43c, installed 34630beb; KDFW d9277f85, installed abc4efb4). KMRY's matches the pack.
`venv/bin/python tools/v2_solve_replay.py --capture ICAO --out DIR/ICAO.pkl --stage-cache`

| Lane | Files | Card sites |
|---|---|---|
| A apron | `constraints/apron.py` | 7 (36.5874,-121.8506); 8 (36.5878,-121.8515; 36.5875,-121.8522) |
| B strip edge | `planar/terrain_edge.py`, its call in `planar/zones.py` | 6, first point (36.5822,-121.8339) |
| C decks and roads | `planar/object_floor_cells.py`, `constraints/object_floor.py`, `geom/authored_ground.py`, `model/floor_ground.py`, `planar/pit_bank.py`, `constraints/fill_bank.py`, `constraints/structure_wall_step.py`, `classify/ribbon_mint.py`, `classify/evidence.py` | 5 (33.4349,-111.9925); 9; 11; 12 (walls); 13 |
| D seating | `airport/authored_ground.py`, `airport/load.py`, `pipeline/prefix.py`, `pipeline/emit_stage.py`, `src/auto_patch/object_stage.py`, `src/auto_patch/driver.py`, `engine_v2.py`, `src/O4_Airport_Elevation_Insets.py` | 1, 2, 3, 4 |
| E checks | `tools/harness/drawn_authored.py`, `tools/harness/group_integrity.py` | all |

- D also makes the small `_shape` pass-through of the derived mark. C builds on synthetic `Ground` objects until D and the converter's export exist.
- C and D cannot close sites 1-4 and 11-13 before the converter ships the new data. A, B and the 3a half of C can start now.
- Effort: C high; A, B, D and E medium.
- Lanes stop at replay evidence. Each brief says: never raise the lane cap; delete your scratch builds when you report.

**Fast replay** (KMRY took about 6-7 min with three at once):
`venv/bin/python tools/v2_solve_replay.py --replay DIR/ICAO.pkl --from classify --judge --site LAT,LON`

**Targets on the replay**
- A: v7538 and v7608 within 1 m of the survey (the ablation gave +0.70 and +0.55) and no more hard rows violated than the base. Also replay KPHX and KDFW, and report every pad over 1 m with its reason.
- B: no strip vertex near 36.582242,-121.833863 more than 2 m (`edge_min_drop_m`) over the survey. Replay all test airports; runway and taxiway heights and the airside grade census must stay lawful.
- C: ground under decks #605 and #843 between the levels of the floors either side; pav183#5 gone; no groundside ground above a derived road surface; dropped map roads listed.
- D: for structures with an author-stated ground, every row equals today's height + shift. The 554 of 605 KDFW floor objects do not move. Both tiles write one zero.

**Absolute checks on products at integration (KPHX, KMRY, KDFW)**
- C1-C7 of `docs/SEATING-CONTRACT.md`. C1 and C2 need `group_integrity.py` to read the structure rows: a pack like this makes no groups today, so it would pass empty.
- The card's own checks, added by lane E to `drawn_authored.py`:
  - objects within 15 cm of their floor (`origins_on_shapes`)
  - one base per structure
  - a road profile through each deck
  - mesh never above a pack road surface
  - a list of every place over 1 m off the survey, with reason `airside grade law`, `author's ground` or `none`. `none` fails.

## 7. For the owner
**One question of intent.** On 2026-10-09k you ruled that aprons prefer flat and should not follow the ground just because the 1.5 % limit allows it. The new card wants the KMRY terminal and the apron by the lots down at the survey. Those two conflict.
- *Where a converted airport brings its own ground, should our aprons between his areas follow the real slope, up to the normal 1.5 % limit?*
- **Recommended: yes, at those airports only.** The KMRY terminal would come down about 2 m. KPHX and KDFW are affected too, not yet measured. Every other airport keeps 10-09k unchanged. The master may judge that card rule 3 already answers this.

**No question needed, but tell him:** the second KMRY cliff point (36.5832,-121.8313) is a step between two of the author's own shapes. The default is to leave it.

## 8. Not verified
- What sets `building18` at 176.3 (site 12).
- Causes of the individual KPHX and KDFW pad offsets.
- What produces the bare-mesh heights at sites 11 and 13 (survey alone, or road levelling in the base mesh).
- R1-R5 and 3a-3c are designs. Only R1 has a replay behind it, and that replay drops the rows airport-wide rather than through the proposed switch.
- The KDFW floor figures 172.3 / 172.5 and the 554/605 count are the converter's and the card's.
- `authored_ground` readers I did not open: `basin_author_ground.py`, `basins.py`, `group_frame.py`, `riders.py`, `below_grade_witness.py`, `level_witness.py`, `isolated_seat.py`. I expect no effect because no object is read at these packs (I).
- No tile build was run. The master's closing build is `tools/harness/build_airport.py ICAO`.

## 9. Master's decisions (2026-12-21)
- Part 7's question is already answered by the approved goal card (rows 7 and 8, rule 3): R1 applies where the pack ships its ground; 2026-10-09k stands everywhere else.
- Lanes A, B, C, D, E run as in part 6. 3b and 3c land together.
- KMRY 36.5832,-121.8313 stays as the author drew it unless the converter finds its two shapes wrong.
