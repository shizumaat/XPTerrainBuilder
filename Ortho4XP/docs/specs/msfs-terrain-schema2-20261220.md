# msfs_terrain.geojson schema 2: one shift per structure, ground cut exactly, objects written once (2026-12-20)

Scout spec (Fable, rule 2026-11-17q (b)); an Opus lane implements. Read at 65181e2e9 (branch lkdfw2461).
Paths are under `Ortho4XP/src/auto_patch_v2/` unless they start with `src/`, `tools/` or `tests/`.
Law: RULINGS 2026-08-30l (census), 2026-12-16d (reuse first), 2026-12-18r + `docs/SEATING-CONTRACT.md` (C1-C7),
2026-11-17r (no closing build), 05e (no airport code). Format: `~/msfs2xp` branch xpab `terrain_contract.py`
at commit 0865267 (docstring = format, `check()` = checker; `git -C ~/msfs2xp show 0865267:terrain_contract.py`).
Samples in the final form: `/Users/noah/Scenery Dev/{KPHX,KDFW,Made-up airport}/terrain schema 2 2026-12-20/`. Owner words 2026-12-20T16:37Z / 17:19Z / 17:30Z as in the brief.

## 0. Design in one paragraph

The file is read ONCE at load into `Airport.authored_ground` (reader `airport/authored_ground.py`, rewritten).
That one value is the switch: with it the load reads no placement and no facade, the pack stage returns
empty, and our bridge/tunnel/cut passes get no input. After the planar map and before the constraints, ONE
function computes a shift per structure from the lawful trend targets at its airside contacts, stores it in
a record both tiles read, and adds it to every authored height in the map. From there the file's features
ride passes that exist: floors and pads through the object-floor cut, walls and portals through the walled
cut and the wall weld, decks through the deck knife, airside contacts through the absolute deck anchor
(a hard pin in stage 1 and a contact of the trends), road contacts as road end pins in stage 2. The object
stage writes fixed rows as pristine height + shift through the row-seat edit of `dsf_write`. Schema 1, its
DEM baking and the `ENABLED` flag are deleted in the same round. No new module name.

## 1. Consumer census (trim at the derivation site: G1 load, G2 pack stage, G3 planar structures; nothing per consumer)

Predicate everywhere: `airport.authored_ground is not None` (field exists, `model/airport.py:607-611`).

| # | pass (reads) | file:line | for a pack with the file |
|---|---|---|---|
| 1 | DSF placements, .agp hangars, object footprints | `airport/load.py:543-668` | OFF (G1): skip the placement loop; `dsf_objects=()` |
| 2 | DSF facades, lots (buildings -> pads) | `airport/load.py:590-594` (`polys.read(..., rest=True)`) | OFF (G1): `rest=False`; pavement pages (`pages=`) UNCHANGED |
| 3 | apt.dat, CIFP, OSM ways, DEM, pavement pages | `airport/load.py:324-540` | unchanged |
| 4 | the file itself + per-DSF sha256 check | NEW in `airport/load.py` before :543 (moved from `pipeline/build.py:420-426`) | FED: sets `authored_ground`; mismatch stops (§4) |
| 5 | pack read, partition, groups, links, clusters, undersides, walled plates, terrain decks/models | `pipeline/build.py:146-590` (read :262, partition :270, groups :311, clusters :392) | OFF (G2): one early return of the empty stage dict at :168; no partition, no partition cache (the DSF dump is still made: rows 2 and 20 read it) |
| 6 | pack reads for the map: tunnel walls, plates, wells, sunken roads, object floors, take-frames | `planar/build.py:335-403` | no input (objects empty); `object_floor_stage` :370 FED from the file (§3) |
| 7 (decided 2026-12-20: nothing of ours anywhere at such an airport) | channels, edge bridges, pack/generated decks, deck cuts, structures (OSM bores), basins, storey pads, stacks | `planar/build.py:403-678` | OFF (G3): one branch round the block; `PlanarMap` defaults carry the empties; mapped bridge/tunnel ways stay excluded from the ground as today |
| 8 | generated road bridges / Gateway offers | `pipeline/build.py:702-706` (`attach_road_bridges`), `:734` (`span_cells`), `:826-836` | OFF (G3) |
| 9 | water decks (knife) | `planar/build.py:383` `cut_water_decks`, `planar/water_deck.py:48` | FED: file decks join the knife (§3) |
| 10 | building pads (OSM, dsf:fac, dsf:agp, jetway expansion) | `classify/evidence.py:387-395` | OSM buildings inside any file pad/floor/deck are dropped; free pads (z null) FED as pad polygons; rest unchanged |
| 11 | pad, group-seat, cluster, platform, frontage generators | `constraints/__init__.py:74-195` | unchanged code; no input from fixed structures (twin asserts 0 rows naming an authored ref) |
| 12 | object-floor pins and rim pins | `constraints/object_floor.py:67-159` | FED: authored faces at height + shift, clearance 0; no rim pin on airside pavement (#2461 arm already there) |
| 13 | deck anchors, absolute anchors | `constraints/runway_chord.py:838-854`, `constraints/water_deck.py:46-81`, `constraints/deck_anchor.py:522-531` | FED: airside contacts become absolute anchors |
| 14 | taxi trend contacts | `constraints/taxi_trend.py:403-417` | unchanged code (reads absolute anchors at :415) |
| 15 | apron trend, body datum | `constraints/apron_trend.py:154`, `solve/design_assemble.py:716-838` | EXTENDED: re-based through the anchors on the body (§3) |
| 16 | tile-seam pins, seam carry | `constraints/seams.py`, `planar/seam_carry.py:64-87` | EXTENDED: `tunnel_trench` is not a value role (`law/precedence.toml:96`), so `carries` :78 takes authored faces by ref; an absolute anchor outranks a seam pin at one vertex (§3) |
| 17 | stage-2 rewrites (floor follow, group seat, walled apron rise) | `pipeline/build.py:863-910` | unchanged; no-op without groups (twin) |
| 18 | wall weld, wall jogs | `emit/wall_weld.py`, `emit/wall_jogs.py` | FED: file walls and portals as `WalledCut` faces |
| 19 | rebake plan | `pipeline/emit_stage.py:570, 612-630` | FED: the plan is the shift plan (§4), never the seating plan |
| 20 | object stage | `src/auto_patch/object_stage.py:1554-1650` | FED: one branch writes fixed rows; partition/seat/split paths get no plan |
| 21 | DEM prep: authored overlay | `src/O4_Airport_Utils.py:12, 1066, 1218` | DELETED |
| 22 | DEM prep: pack footprints masked out of the surface model | `src/O4_Airport_Elevation_Insets.py:3581-3725` | FED: the file's pad/floor/deck polygons replace the object-footprint read for this pack |
| 23 | freshness stamp | `src/auto_patch/driver.py:718-746` | kept (`|ag:<sha>`), plus the shift digest (§8) |
| 24 | dead schema-1 arms | `airport/obj8.py:1468-1470, 1603-1625`; `airport/terrain_feature.py:100-103` | DELETED |
| 25 | drawn gate authored layer | `tools/harness/drawn_authored.py` | REWRITTEN for schema 2 (§6) |

Emittability: every authored face is a plane with its corners only (`planar/object_floor_cells.py:123-166`), which
the mesh reproduces exactly; walls need LOW and HIGH at least one DSF cell diagonal apart (`planar/cut_lines.py:1-16`).

## 2. The shift

- **Unknowns.** One number `s_k` per structure that has at least one feature with a height. A structure
  whose pads are all free (z null) has no shift and no record entry; its pads take our normal pad level.
- **Order (owner 2026-12-20T17:00Z, RULINGS 2026-12-20a: the file ranks above the CIFP threshold heights).**
  One LP; the trend-median candidate of the earlier revision is deleted.
  Graph: the route graph `constraints/routes.routes` on the map with the runways' target profiles
  (`constraints/runway_chord.with_runway_chord`). Points: one vertex per airside contact line (the route
  graph's vertex on it nearest its middle; on pavement with no centreline, an apron, the graph vertex a
  straight line over the pavement reaches first, at that pavement's cap), height `a_i + s_k + e_i`, weight `l_i` = the line's length.
  Runway points: where a taxi centreline meets a runway-family face, at `preferred_z`. Pairs `p = (i, j)`:
  `routes.route_neighbours` (the 8 nearest contact points of OTHER structures and the 8 nearest runway
  points), which returns route metres `d_p` and the law budget `B_p = sum cap * len`. `D_p` = height
  difference of the pair's two points. Unknowns: `s_k`, a slack `e_i` per point, the largest grade `g`.
  1. min `sum l_i |e_i|` subject to `|D_p| <= B_p`, the thresholds on their CIFP heights.
  2. Only if that optimum is above 0, the thresholds get unknown moves `t_e`. A runway point's height
     answers them linearly (its target profile read again with each end moved; crossing and seam knots
     included). Subject to every `runway_profile` row of the runways (longitudinal cap, end zones up to it), and at
     every control point of a profile (threshold, crossing node, tile seam) a grade change within
     `runway_vertical_curve_bound` over the mean of the two lengths that meet there (the target turns
     sharply at a control point; the built runway is held to the curve), none made worse than it stands:
     first the least `sum l_i |e_i|`, then the least `sum |t_e|`, then the least largest `|t_e|`. The moved
     heights replace the ends' pins and the profiles are read again.
  3. With the thresholds so fixed: min `g` subject to `|D_p| <= g * d_p`; then min `sum |s_k - t_k|`
     (terrain fit `t_k = median(DEM - authored)`, sampled every `[tunnel.object] wall_sample_m` where the
     structure's ground meets its surroundings at its own level: the pads' outline with no floor, deck or
     wall within `NEAR_M` beside it, and the airside contacts; with none, the road contacts; with none, the
     wall tops; never a floor and never a wall's low side, which lie under the terrain on purpose: master
     2026-12-20); then min `sum l_p |D_p|` (deviation). Terrain before deviation:
     master ruling 2026-12-20 on the approved plan (at KPHX the other order left 24 structures over 1 m off
     their ground for no gain in grade, this one 1). Each keeps the optimum
     before it.
  A structure with a contact but no route to any runway or other contact takes `t_k`. The moved heights are
  the stage 0 runway pins (`RunwayEnd.threshold_elev_m`, both ends of every runway made explicit), so every
  reader of a pin reads one value. Each moved threshold is logged by runway end and metres and stands in the
  report and the sidecar (`authored_ground.threshold_moves`). The LP's wall time is reported; over 20 s at
  KDFW the choice goes back to the master.
- **No airside contact** (road-only or none; KPHX 182 of 252, KDFW 99 of 285 in the final samples): `s_k = t_k`
  (agreed rule). A pad's `z_from` (`joints`, `beside`, `terrain`) changes no rule; the shift table reports per
  structure how much of its ground is a `terrain` estimate. **Constraints:** none in the shift; the law acts in the trend targets before and in the
  anchored solve after. Shifts are rounded to 0.001 m.
- **Where.** `constraints/authored_ground.py` (rewritten): `shifts(pm, law, airport) -> {id: s}` and
  `with_shift(pm, s) -> PlanarMap`, the ONE site that adds `s_k` to authored heights (floor faces, wall crest
  and foot, portal, deck, contact tops). Called once in `pipeline/prefix.run_prefix` after the planar stage
  and before `with_runway_chord` (`constraints/runway_chord.py:889`).
- **Record.** `<mod cache>/<pack>/o4_authored_shift_<ICAO>.json` (folder = `airport/file_readings.folder_for`
  :112): `{key, shifts, thresholds, threshold_moves, terrain_fit, converter, file}`. `key` = sha256 of: the geojson
  sha256, every DSF sha256 in it, the law digest, the code digest of the shift's stage
  (`pipeline/stage_code.py` entry `channels`), and the LP's inputs (contact heights, runway points, terrain
  fits) rounded to 0.01 m. Read-or-run: compute, take the pack lock
  (`airport/pack_lock`), and if a record with the same key stands USE IT and drop the computed one, else
  write. Both tiles of a two-tile airport therefore build on one record even when started together.
  **Invalidated by** any key part: a new export, a changed DSF, a law or code change, a DEM or apt.dat change
  that moves a reference by 0.01 m.
- **Refused at read.** Two airside contact points of ONE structure at the same place (within
  `terrain_contract.NEAR_M`, 0.6 m) whose heights differ by more than 0.05 m plus 1.5 % of their distance (the converter's own rule, master 2026-12-20): the reader refuses the file
  and names both points (twin 6.1 H). No count of today's samples is a pass limit.
- **No answer.** (a) No route from any contact of a structure: `s_k = t_k`, counted
  `authored_shift_terrain_only`. (b) What step 2 leaves above 0 (contacts that contradict each other, no runway matter), and any
  contact the anchored stage 1 cannot hold within law: each contact station is a pair of HARD one-sided
  rows (head `authored_ground.contact meets the pavement`, `constraints/deck_anchor.CONTACT_RULING`) in the
  `pad` tier of `[design] hard_conflict_ranks`, under every airside law; §5a relaxes only the contacts a
  law conflict contains (reported `hard_conflict`) and holds the rest within `hard_tol_m`. (Round 1 minted
  a yielding pin instead: `solve/pin_yield`'s trial judged each pin against the PRICED rows too, so the
  apron's 1 % preference and bending released 166 of KPHX's anchors and left 44 places 0.05-0.64 m off with
  no law conflict; deleted, master 2026-12-20.) It is listed with lat/lon, metres and the binding row in the report key
  `authored_ground.unmet`, the build log and the sidecar. The shift is not changed afterwards. Never a silent
  re-seat; grade limits are never relaxed.

## 3. How each feature kind enters (existing carrier; all after `with_shift`)

| kind | planar map | constraints | emit / mesh |
|---|---|---|---|
| floor; pad with z | `airport/object_floor.ObjectFloor` with new `kind="authored"`: `faces` = the polygon triangulated at its corner heights, `clearance_m=0.0`, `footprint` = the union of the structure's touching ground. `planar/object_floor_cells.add_object_floor_cells` :68 cuts ONE face per file polygon (corners only, `_corners` :153; role `tunnel_trench`, ref `object_floor:ag<structure>.<n>`) and NO void band except along its walls | `constraints/object_floor.object_floor_pins` :67: one senior `Pin` per face vertex at plane height; no rim pin on airside pavement | plane faces as today; carried through a tile-seam band by `seam_carry.carry_roles` :64 |
| pad, z null | a building pad polygon through `classify/evidence._pads` :387 (source tag `authored:free`) | today's pad law | today's |
| wall | `model/structures.WalledCut` / `CutFace` :857-894 on the floor it bounds: `high` = the file line, `low` = that line moved `max(thickness_m, one DSF cell diagonal)` to the `low` side, `crest` = top heights, `flush` = the whole line when `flush` | floor side pinned to `foot`; high side: the ground or pad there; `flush`: takes the pavement's solved height (existing `CutFace.flush` reading) | `emit/wall_weld.wall_welded` moves floor vertices to LOW and rim vertices to HIGH; `wall_jogs.RingJogs` |
| portal (only where a floor goes under a deck) | no map feature: the floor runs on under the deck, which the knife has cleared | report per point `roof - floor` against the authored value (equal by the rigid shift) and that a deck covers the line; else counted `authored_portal_no_deck` | none |
| deck | joins the deck knife (`planar/water_deck.cut_water_decks` :48, `cut_pads=True`): airside pavement cells over the deck ring leave the map whatever is under them; the file's floors or pads under it fill it; nothing else there | ground under a deck with no file floor: ceiling `under - 0.05` | no patch face over the deck |
| contact, airside | its line is `DeckLandfall`-shaped (`model/water_deck.py:21`) input to `water_deck.anchors` :46 | `DeckAnchor(absolute=True)` -> `deck_anchor_pins` :522 (two hard one-sided rows per station, contact head of §2); a contact of the taxi trend (`taxi_trend.py:415`); apron trend and body datum re-based: `apron_trend_targets` adds the least-squares plane through `anchor - trend` on that body, and the anchored vertices leave every body's datum fit exactly as hard-plane, courtyard and riser-rim vertices do (`solve/design_assemble.py:766-787`; the vertex set lives in `model/`, solve never imports constraints) | bar: pavement within 0.05 m of the line |
| contact, road | noding line of the road ribbon | `Pin` on each road-family vertex on the line, in stage 2 (the road stage), same yielding head | road meets the complex at that height |

A floor edge that steps more than 0.05 m to what lies beside it and has no wall in the file (the made-up cut
has none; so has the strip under a deck between the deck's edge and the floor's) is counted
`authored_edge_no_wall` and closed by what exists: under a deck a `CutFace` on the floor's edge (vertical), in
the open the cut's own bank (`planar/cut_lines.py:11-13`). The count is reported per airport.
A wall that turns back on itself within its own thickness (no LOW line can be drawn) is counted
`authored_wall_folded` with its place and stays the floor's edge.
An airside contact with only road or groundside pavement at it in our map is a road contact
(`airside_contacts_on_road`: the floor's level is the road's fixed end, no anchor); one with no pavement at
all is listed (`contacts_no_pavement`) and acts on nothing; an anchored one no route leads from takes no
part in the shift (`authored_contact_no_route`, counted). Master ruling 2026-12-20.
Rules: on airside pavement ONLY contacts act (no pad or floor height reaches an airside vertex); a vertex that
carries both an absolute anchor and a seam pin keeps the anchor (extend the "senior datum" withdrawal in
`constraints/seams.py`, counted `seam_pin_withdrawn_senior`); runway vertices take no anchor, and a contact
lying on a runway is listed as unmet when it is more than 0.05 m off.
**Pads with z: cut face (role `tunnel_trench`) or ordinary pad (role `building`)? Chosen: the cut face.**
Read at the lines named; the count that decides is the exemptions each needs.

| pass | cut face `tunnel_trench` (structure, not value; `law/precedence.toml:96`) | pad `building` (rigid, value; `:74`) |
|---|---|---|
| heights | `object_floor_pins`: any plane, clearance 0 | flat only: a ramp or sloped floor cannot be a rigid group, so floors need the cut face anyway (two paths) |
| site-wide preferences, bending, DEM datum | none on a structure role (`solve/design_roles.py:26-32`, `constraints/flat_site.py:98`, `water.py:106`, `ceiling.py:97`) | priced like a pad: body datum, relief, DEM fit must each be switched off |
| pad law (`pads`, `platform.frontage_hold_rows`, `cluster_pad`, `pad_fronting`, `pad_frontage_gs`, `free_pads`, `kerb_frontage`, `walled_apron_rise`) | not read: none reads this role | all act: the apron round the pad is held at its level (against "only contacts act") and `pad_road_reach.pad_grade_release` may release the fixed level; each needs an exemption (>= 6) |
| stage 1 | pinned before the solve; never an airside column (`solve/design_stage.py:27-40`) | a rigid group welded to an apron vertex IS an airside column (same lines): the airside would move the pad |
| steps between pads of one structure | walls through `WalledCut` | `riser`, `structure_wall_step`, storey machinery |
| rim checks | `verify/structures.py:309-322` prices a rim against a floor: no rim where there is no band | none |
| deck rows over it | never tied to deck seats (`constraints/edge_deck.py:140-146`, `deck_floor_follow.py:43`) | would need the same |
| emit | floor role, ring as is (`emit/graded.py:27-37`); weld knows it (`wall_jogs.py:240`) | pad emit |
| tile seam | NOT carried (not a value role): 1 exemption in `seam_carry.carries` | carried only when "held" by the airside: 1 exemption too |
| zone / groundside laws beside it | treated as a structure neighbour (`constraints/groundside.py:30-39`, `planar/deck_skirt.py:51`) | frontage laws |
| exemptions needed | 2: seam carry; the band rule below | 8 or more, and a second path for floors |

Band rule (the one topology rule; today every object floor gets a void band all round,
`object_floor_cells.py:98-110`): an authored face's edge gets two rings (role `retaining_wall`, the file's
`thickness_m` wide on the low side for a wall, else half `wall_face_max_thickness_m`) where a file wall runs,
and where airside or road pavement lies across it with no contact. It shares its vertices where a contact
runs, where the neighbour is another face of the structure within 0.05 m, and where open ground lies
beyond (the ground then blends away from the pinned edge as today).
**Inside the author's ground the author wins (who yields; RULINGS 2026-12-20b, replacing the "lid" of
v3).** Per authored pad or floor outside every file deck (`floor - union(decks)`):
| what lies over the pad or floor | who yields | result |
|---|---|---|
| runway family | the authored face | not cut there; listed in the sidecar `authored_ground.on_runway` and the log with m2 and the worst runway-minus-file height; the runway keeps its own law |
| anything else: taxi pavement, apron, service road, groundside pavement, pack draped polygon, our graded strip | the pavement | the authored face cuts the cell and every vertex inside it, the pavement's shared ones included, is a hard pin at the authored height plus the shift (`constraints/object_floor._authored_pins`); the face is never cut back. A taxi route over a floor with no deck therefore runs into the cut: the file's fault, listed by the converter |
Contacts stay the boundary where our pavement starts; the band rule above acts only where our pavement
meets the authored ground's outer edge with no contact.
Measured on the corrected samples against the installed packs' apt.dat (scratch `lid3.py`; roles from
captures `lkatledge/KPHX` and `lkdfw2459/emit2`, which are of the installed packs, not of these files):
runway overlap 0 at both. **Lids (v3, history):** KPHX 1: taxi route S crosses 42 m of structure 1's floor at
`33.43498,-112.00389` with no deck (file decks only at 33.43536,-112.00469, 33.43571,-111.99217 and
33.42641,-112.02282). KDFW 18 floors: structure 17 under routes A and B at `32.88971,-97.05986` and
`32.8911,-97.05988` (no file deck within 1.7 km; this is named site DFW2), structure 7 under EL at
32.89421,-97.01576, structure 57 under ER at 32.87825,-97.01565, and structure 1 where routes A, B, Y, Z
run 9-37 m past the ends of its 8 decks (e.g. 32.88549,-97.0419; 32.90909,-97.04179; 32.91012,-97.04175).
The six places the converter session listed are all on apt.dat pavement but none lies in a file floor
(nearest floor 41, 28, 36, 27 m at KPHX; 12 and 5 m at KDFW): our roles there are junction (route T),
primary_parallel (route S), apron, building; service road, and our own old deck strip. So at the listed
points nothing is cut and the pavement stands; the cut floors beside them take apron by the rule above:
KPHX structure 1, 2,255 m2 of apron polygon at 33.43433,-112.00564; structure 7, 2,037 m2 at
33.43662,-112.00671; structure 8, 633 m2 at 33.43634,-111.99337; structure 6, 18,347 m2 of apt.dat pavement
over its 35,033 m2 floor at 33.43602,-111.98978, no route. **File change asked:** wherever an apt.dat taxi
route or taxiway pavement crosses a floor, the converter writes a deck (corner heights, `under`) reaching
both floor edges, its airside contacts and portals, and the floor continuous beneath; or trims the floor
if nothing passes under. `check()` should refuse a taxi route over a floor outside a deck once it is given
the route lines. (v3's lid count; the lid is deleted by RULINGS 2026-12-20b.)
Walls enter `planar/walled_cuts.walled_cuts` :222 (it returns nothing without objects, :225): one new
helper beside `_object_floor_cuts` :167 builds the `CutFace`s from the file's lines instead of reading pack
faces, and hands them to the existing `_cut` :145 (which drops a face shorter than `hull_min_length_m` or
whose lines stand more than 2 x `wall_face_max_thickness_m` apart; 0.5 m passes).
REUSE evidence: `blast.py --find shift rigid` -> "does not exist yet"; `--map auto_patch_v2/constraints` shows
`object_floor`, `water_deck`, `deck_anchor`, `wall_zone`, `taxi_trend_cap` as the carriers above. The shift
lives in the existing `constraints/authored_ground.py` name, so no module is added.

## 4. The object write

- **Rows.** For every DSF in `objects`: each run `[first, last]` under structure `k` -> one row seat per
  ordinal at `pristine elevation + s_k`. Ordinals are `airport/dsf_rows.placement_rows` :21 (0-based over
  OBJECT / OBJECT_AGL / OBJECT_MSL, the file's own count). Refuse (ValueError, airport fails) when the dump's
  row count != `rows`, a fixed row is not `OBJECT_MSL`, or the count of MSL rows != `msl_rows`.
- **Path reused.** A `PlacementPlan` holding only `msl_seats`, each `MslSeat(index, def_path, lon, lat,
  heading_deg, elevation, why)` built as `user_seats._kept_lifted` builds a whole row moved by an offset
  (`airport/user_seats.py:207-222`; plan precedent `airport/sibling_riders.py:150-158`) -> `placement_write.apply_routed` :911 -> `dsf_write.write_pack` :1317
  (`edit_dump` :427, encode, `verify_roundtrip` :1189, provenance record). No conversion, split, body file,
  restore of `.obj`, agp or facade edit. Rows "on ground" are not in the plan, so their text is untouched.
- **Plan hand-off.** `pipeline/emit_stage._rebake` :630 returns `None` today when there are no pack objects (:642-643); that
  line becomes the branch that returns `Rebaked("plan", ...)` (the inline-plan arm of :660-668) with
  `kind: "authored_shift"`, the geojson sha, and per DSF `{sha256, runs: [[first, last, s]]}`;
  `src/auto_patch/object_stage._object_stage` gains ONE branch for that kind (needs no mesh; keeps the pack
  journal, lock, `O4_PACK_WRITES=measure_only` and `DSF_OBJECT_REANCHOR` switches).
- **Rebuild safety.** `write_pack` always dumps the pristine `<name>.dsf.anchor_bak` (kept once), so a second
  build writes pristine + shift again, never shift twice; equal plans give equal bytes.
- **sha256.** At load and again in the object stage: sha256 of the PRISTINE DSF (the backup when the live
  file carries our mark `PROPERTY o4/placement_rewrite`, else the live file; `airport/file_hash.sha256_file`)
  must equal the file's. Else the airport stops with one registered failure line naming the DSF
  ("... is not the file msfs_terrain.geojson was written for; re-export the pack"); nothing is written.
- A file of another schema (schema 1 is on the installed packs) is NOT this path (decided 2026-12-20): the
  pack builds exactly as today, as a pack without a file, with one log line asking for a new export.

## 5. Deleted / changed / added

DELETED: `src/O4_Authored_Ground_DEM.py` (124); schema-1 bodies of `airport/authored_ground.py` (183),
`geom/authored_ground.py` (154: `compose`, `Feature`, `Metric`), `constraints/authored_ground.py` (57);
`ENABLED`; `airport/obj8.py:1468-1470, 1603-1625`; `airport/terrain_feature.py:100-103`;
`src/O4_Airport_Utils.py:12, 1066, 1218`; `pipeline/build.py:420-426`; `tests/auto_patch_v2/
test_authored_ground.py` (177), `test_authored_ground_disabled.py` (10); entries for
`O4_Authored_Ground_DEM` in `src/O4_Step_Code.py:193`, `src/auto_patch/provenance_code.py:299`.
CHANGED: the three `authored_ground.py` modules (new content, same names); `airport/load.py`,
`pipeline/build.py`, `pipeline/prefix.py`, `planar/build.py`, `planar/object_floor_cells.py`,
`planar/water_deck.py`, `planar/walled_cuts.py`, `airport/object_floor.py` (kind), `classify/evidence.py`,
`constraints/water_deck.py`, `constraints/deck_anchor.py` (holes), `constraints/apron_trend.py`,
`constraints/seams.py`, `planar/seam_carry.py`, `solve/design_assemble.py`, `law/emit.toml` (+1 yielding head),
`pipeline/emit_stage.py`, `src/auto_patch/object_stage.py`, `src/auto_patch/driver.py`,
`src/O4_Airport_Elevation_Insets.py`, `src/O4_Tile_Failures.py` (registered line),
`tools/harness/drawn_authored.py` + `tests/test_drawn_authored.py`, the code lists (`pipeline/stage_code.py`,
`airport/partition_code.py`, `O4_Step_Code.py`, `O4_Object_Stage_Code.py`, `provenance_code.py`; their closure
tests say what to list). ADDED: tests only (`tests/auto_patch_v2/test_authored_ground.py` re-made,
`fixtures/authored2/`).
Expected net: source about -560 / +780 (net +220); tests about -260 / +520. New public symbols:
`authored_ground.read/Ground/Structure` (reader), `constraints.authored_ground.shifts/with_shift`,
`object_floor.AUTHORED`. Report the real figures.

## 6. Proof, in the owner's order

**6.0 A test pack without touching the install.** The sample DSFs hold objects only and the file's sha256
values are theirs. Lane-local, under the worktree's `tmp/`: make `xp_view/Custom Scenery/<pack>` as an APFS
clone of the installed pack (`cp -cR`), copy the sample `Earth nav data/<bucket>/*.dsf` and
`msfs_terrain.geojson` over it, delete every `*.anchor_bak` and `o4_placement_provenance.json` in the clone,
link the rest of the owner's root (Resources, Global Scenery, the other packs, a copy of `scenery_packs.ini`)
into `xp_view`, and run captures with `XPLANE_ROOT=<xp_view>` (`tools/harness/build_airport.py:1283, 1460`) and a
lane-local `--mod-cache-root`. Writes go to a second clone through `--pack-copy DIR`
(`tools/harness/pack_copy_arm.py`); the harness write guard refuses the install under every scope. State in the
report whether the installed DSFs carried pavement pages the sample DSFs lack (then the page read moves).

**6.1 The made-up airport** is the fixture: copy `msfs_terrain.geojson`, `Earth nav data/apt.dat` and
`Earth nav data/+10+020/+10+020.dsf` (583 bytes) into `tests/auto_patch_v2/fixtures/authored2/TEST/`; tests
never read the Scenery Dev folder.
USED FROM THE FILE: runway 09/27 (lat 10.00271, lon 19.99453..20.01276; it crosses lon 20, so two tiles);
taxiway A, 40 m wide, crossing a cut; structure 1 = flat floor 95.00 (30 x 330 m), deck 40 x 40 m at 102.00
with under 101.00, two airside contacts on the deck's west and east edges at 102.00, two road contacts at
the floor's ends at 95.00, 2 portals; structure 2 = pads 102.00 and 104.00 (the 2 m difference) and the wall
between them (top 104.00, foot 102.00, 0.5 m), no contact; structure 3 = one free pad; DSF 6 rows, 4 MSL
(rows 1, 3, 4 fixed to 2, row 2 to 1). Field elevation 330 ft = 100.584 m.
THE TEST SUPPLIES: a flat DEM at 100.584 with +1.000 inside a box round structure 2 (else both structures
shift alike), no CIFP, two service roads ending at the floor's ends.
LACKING IN THE FILE (kept as edits of the loaded JSON, numbers below; the converter is asked to add them):
a ramp; walls along the cut; a `flush` wall; an airside contact on a pad; an apron; a tie case.
Assert on the file as shipped: (1) `shifts == {1: -1.416, 2: -0.416}` (+-0.002); structure 3 has no entry.
(2) Taxiway vertices on both deck contact lines: 100.584 +- 0.005; runway vertices equal the no-file build to
0.001. (3) Floor face vertices 93.584 +- 0.001; no taxiway-role face inside the deck ring; floor faces exist
under it; `roof - floor` = 6.000 at both portals. (4) Pads at 101.584 and 103.584 +- 0.001; after the weld
the wall has LOW at 101.584 and HIGH at 103.584, >= 0.5 m apart in plan. (5) Road end vertices on the road
contacts 93.584 +- 0.005. (6) Written rows: row 2 = pristine - 1.416, rows 1, 3, 4 = pristine - 0.416 (4
decimals); rows 0 and 5 text identical; a second write gives identical bytes; the backup's sha256 is the
file's. (7) 0 airside grade violations; 0 rows from pad-law/group/bridge generators naming structures 1-2;
the pack stage read 0 objects; structure 3's level equals the same polygon as an OSM building in the
no-file build to 0.01. (8) `unmet == []`; `authored_edge_no_wall` > 0 and named. (9) Built as tile +10+019
and as +10+020: the second build's log says the record was READ; shifts equal to 0.000.
With edits: (B) ramp: a floor from 95.00 to 102.00 over 140 m (5.0 %) at the floor's south end, the road
contact moved to its top: ramp plane fit <= 0.001, top 100.584. (C) walls along the cut, top 102.00, foot
95.00: LOW at 93.584, HIGH at 100.584 +- 0.05; `authored_edge_no_wall` only under the deck. (D) pad contact:
an apron polygon south of taxiway A and an airside contact on pad 102's north edge at 102.00: shift of 2 =
-1.416 (the contact now decides, not the DEM box), apron vertices on it 100.584 +- 0.005, pad 104 at 102.584.
(E) tie: an even split of the routes leaves an interval of equal grade and deviation: the point of it
nearest the terrain fit (on the LP itself).
(F) one byte of the DSF changed: the build stops with the registered line and writes nothing. (G) `schema`
set to `xptb.authored_ground/1`: the build equals the build of the same pack with no file, plus one log
line asking for a new export. (H) two airside contact points of one structure at one place, 3.00 m apart in
height: the reader refuses the file and names both points. (I) a structure whose two contacts need more than
the law allows with the thresholds where they stand: the least total threshold move, known by hand, to 0.005 m;
no unmet contact; runway grade legal. (J) the file as shipped: 0 threshold moves.

**6.2 One KPHX taxiway bridge, then KPHX, then KDFW** (replay only, 11-17r; the final samples in a test pack per 6.0;
`tools/v2_solve_replay.py --capture ICAO`, then `--replay CAP --from classify --judge --probe-site`). Existing
captures (`../tools/harness/frames.py list KPHX|KDFW`) are of other packs or older exports and do not serve.
Named sites (corrected samples; ids are today's, find by coordinate): bridge A `33.43535,-112.00423`
(structure 1, under the 9,964 m2 deck); KDFW `32.88505,-97.04126` (structure 1, 2,513 m2 deck); KDFW
`32.8895,-97.0598` (structure 17: floors, NO deck: since RULINGS 2026-12-20b the floor holds and the routes run
into it until the file carries a deck; its bar there is the floor at its height, the file's fault listed).
Pass limits (absolute, per SEATING-CONTRACT): C1/C2: per structure, max minus min of (written - pristine)
over its fixed rows = 0.000 m; no row outside `fixed` changed. C3: solved face vs authored + shift <= 0.05 m
on every authored face vertex; pavement at every met airside contact <= 0.05 m. C4: each deck end <= 0.05 m
(`drawn_gate.py` layer `bridge_ends` at integration; replay: the anchor residual). C5: no new airside grade
violation (law-true, grade-check skill), runway thresholds on their pins, stage 1 solved without
`hard_conflict`. C6: reported (pads come from the file). Unmet contacts: every one listed with lat/lon and the
binding row; the lane reports the count and total length per airport and the three sites must have 0. `authored_ground.on_runway` is reported per airport with coordinates; it is never a pass limit. Also
report, per airport, every threshold move (0 expected at both), the LP's wall time and
the shift table (count, min, median, max, how many terrain-only) and stage times against the ledger.
Integration `--site`s: `BRA=33.43535,-112.00423,40`, `DFW1=32.88505,-97.04126,40`, `DFW2=32.8895,-97.0598,40`.

## 7. Lanes

ONE lane, three commits in proof order (reader + shift + map/constraints with the made-up airport; the
object write and plan; deletions and code lists). A split is not safe: the reader, `pipeline/build.py`,
`emit_stage.py` and all five code lists are touched by both halves. Effort high (solver-adjacent geometry).
Frozen interface for the converter side: the format as `terrain_contract.py` states it, plus §9 items 1-2.

## 8. Build time, freshness, law hygiene

- Time (ledger `~/.ortho4xp/auto_patch_build_times`, last KPHX: partition 141 s, planar 294 s, classify
  164 s, solve 405 s; KDFW: 33 / 83 / 17 / 78 s). Off: the partition and the pack reads inside planar and
  classify. Added: one extra pass of the taxi and apron trend targets (seconds, not measured) and a JSON
  read. Expected lower per-airport wall at both; the lane states measured stage clocks from the replay, no
  timing build.
- Freshness: `|ag:<geojson sha>` stays in the pack-state stamp (`driver.py:746`); the shift digest (sha of
  the record's `shifts`) is the patch header's `o4_authored_shift`, written by the emitter as `o4_osm` is (the
  shifts are not known before the build, so it is no `provenance.FRESHNESS_KEYS` member) and compared by the
  gate with the recorded shifts, so a changed file OR a changed shift rebuilds the patch once; the object
  stage seats a tile's rows on its own plan's shifts, whatever the record says since (its mesh stands on them).
- No ICAO, pack name, coordinate window or tuned number: 0.6 m and 0.05 m are the format's own
  (`terrain_contract.NEAR_M`, `STEP_M`), the rest are existing law keys. `tests/test_no_airport_specific_code.py`.
- CI registries to name in the brief: windows_text_io, patch_env_classification, tile_failures, and the
  closure twins for the code lists; `tests/test_v1_retired.py` (object_stage stays in KEEP).

## 9. Not verified, said plainly

1. **Corrected samples re-read** (their `converter` field still says 0865267; counts match the master's):
   KPHX 254 structures, 249 contacts, 118 walls (25 flush), 73 structures with airside contacts; KDFW 241,
   915, 378 (248 flush), 147. Same-structure airside contact pairs over 5 % of distance + 0.05 m: 0 and 0
   (was 2,002 and 117,571). Flush walls are now the common case at KDFW: `CutFace.flush` (item 4) is on the
   main path, so the lane reads the weld's flush handling first. No count here is a pass limit.
2. Fixed rows 3,333 (KPHX, 79 structures) and 11,973 (KDFW, 158) = `msl_rows`. The lid list in §3 uses the
   INSTALLED packs' apt.dat and straight-line 110 rings (no curves); roles are from captures of the
   installed packs, where our own old cut and deck roles still appear. `check()` was not run on them here and the sample
   DSFs were not dumped: `rows` and the made-up DSF's row kinds are taken from the file. KPHX has 3 features
   crossing lon -112. The 6.0 recipe was not run; that `XPLANE_ROOT` alone redirects every pack read of a
   capture is read from two lines, not proven.
3. Not run: any solve, either shift method, the LP's run time, or whether `route_neighbours` reaches
   every contact vertex (answered in §2: a contact on an apron hops to the graph over the pavement).
4. Read by the lines cited, not whole: the passes in the §3 table (each row names what was read); an
   at-grade cut face with no band is new to all of them. Not read: `cut_lines.cut_faces`' handling of
   `CutFace.flush` in the weld beyond its docstring; whether two tile builds of one airport give bit-equal
   trend targets (the record covers it either way).
5. `airport/load.py:1238-1316`: `rest=False` skips facade buildings and line lots and keeps pavement pages
   (read); the dump is still parsed there. Row 22's line numbers are from the function names, not a full read.
6. Lines cited from `msfs-authored-ground-design-20261216.md` were re-checked only where listed in §1.

## 10. Decided by the owner's plan (2026-12-20, via the master); no open question left

1. At a pack with the file we build no bridge, tunnel or cut of our own anywhere at that airport.
2. A pack with a schema-1 file builds as today, as a pack without a file, with one log line.

## 11. What each shape is (RULINGS 2026-12-22b, 22c, 22e; issues #2474, #2475) -- replaces the roles of section 3

`geom/authored_ground.Ground.classes` names each shape the author drew (`Shape.author_shape`), at load,
against the survey; the first that fits: model floor; bank (steeper than the `garage_ramp` cap); cut (his own steep
edges stand up on opposite sides over half its outline); level pad; road strip (road width and grade, a
mapped road along it or long and narrow); ramp; sloped lot. Role by class (`ROLE_OF`): cut = `tunnel_trench`,
ramp and road strip = `service_road`, sloped lot = `groundside_pavement`, everything else = `object_pad`
(a bank too: `graded_strip` is read by the runway strip checks). No role of its own for a ramp: its heights
are pinned, by ref, whatever the role.

- **Buried** (`Ground.buried`, owner KMRY read 2026-12-23): a terrace model's face under his ground -- his pad or
  cut where one lies, else the survey -- shapes nothing: no floor, limit, wall or rim, and `Ground.of` gives it
  to no pass. Faces that touch are one: buried when over `[tunnel.object] shell_rim_ground_share` of them lies more
  than `shell_rim_ground_m` under that ground. A face in a cut he dug counts.
- **Kept whole** (`airport/authored_ground._joined`): a ramp, road strip, bank or cut that stands at his kept
  objects, meets a pad or lot that does, or meets another one that is kept, edge to edge or along a mapped
  road across less than twice the 5 m reach; the pad keeps its edge at that joint. The rest is trimmed (21d).
- **His heights win**: no row between two of his pinned vertices, none of a face of his, none between his
  height and ours on one wall's own outline (`constraints/structure_wall_step.authored_wall_release`).
- **Aircraft ground** (`classify/sources.aircraft_ground`): the mapped aprons, and off them what a taxi route
  or a stand reaches. An apron page beyond it is groundside; a mapped road runs across it (`gap_carve.led`).
- **Links** (`Ground.links`): per ramp, road, lot and bank the shapes at its low and high end and its cap,
  the larger of its role's cap and its own built grade; per pair of levels with a wall between them, the wall.
- **Refuted, deleted**: keeping a cut because a model with no outline in the file stands on it. The model then
  took its level from the top of his sloping cut (KPHX 33.43457,-111.9981: 3,340 m2 of pads under 22 models
  went from 338.2 to 342.6 m, the apron beside them at 338). Such a cut is dropped today.
- **Open, measured on the replays of 1401e0e96** (KMRY / KPHX / KDFW): 76 / 61 / 75 % of his kept ramp area is
  drawn within 0.05 m of his height. The rest: aircraft pavement over it (10 / 0 / 12 %); a kept shape whose map
  vertices are all shared with aircraft pavement holds no pin (`_under_decks`, KMRY 36.591751,-121.855465, up to
  1.6 m); a curved ramp has no map vertex inside it (KPHX 33.431385,-112.036753, up to 0.4 m).
