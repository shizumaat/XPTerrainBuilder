# Groundside network, v2: the network is solved first and its levels are constants

Scout lgfrspec2 (Fable), 2026-12-10. Status: PROPOSED (section 4 row 5 needs the master's
ruling before a lane starts). TWO-ROUND-CAP-REVIEW of the HECA prototype round
lgfr2 (`claude/lgfr2` @ e5ab3041a) on spec `docs/specs/groundside-free-spec-20261210.md`
(here "v1"). Spec only: nothing built, replayed or implemented. Law: RULINGS 2026-12-10c
(owner), 12-07d (bar template), 08-30l (one derivation site, consumer census), 11-17r (no
tile build in a lane). `S/` = `Ortho4XP/src/auto_patch_v2/`, `T/` = `Ortho4XP/tools/`,
`F/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/lgfr2/`. Code line numbers are
at e5ab3041a. What was measured here and what was not is section 9.

v1 sections 1 (law, classes, numbers), 2A (G0-G3 as the owner's shape), 10 (owner
answers), 11.1 (kerb = witness) and 12 (expansion) STAND. This spec replaces v1 2.0-2.5
(the mechanism), re-reads v1 section 4 (bars) with matched-control numbers, and replaces
v1 section 5 (rounds).

## 0. Short version

- lgfr2 traced a network and then handed it to the gap stage as per-vertex ROWS. The old
  regime stayed the hard set: every standing face beside a road was a pin at its old
  level, the roads' own hard rows stayed, and the solver's relaxation (1,870 hard rows
  against the control's 574) decided the surface. The network was a wish list.
- v2: the network is a small problem of its own, solved FIRST on the route graph (one
  level per route station), from pins that are rigid, airside, structure and boundary
  levels, plus the base's own level where the network hands the road back to it. Its
  result is a grade-feasible profile by construction. Every late face under a network
  road takes that profile as a CONSTANT; nothing about the network enters a solve as a
  row. Everything else in the last stages (gap parts, pad roads, car lots) then conforms
  to it, as the airside's neighbours conform to the airside.
- Half of the control's T3 road steps lie within 6 m of the generated ground of a held
  landing (its collar, run-out or edge), which lgfr2 treated as a pin and as a non-kerb.
  v2 makes that ground yield to a network road (section 2.5); without it bar 1 cannot be
  met.
- One Opus round, HECA only, replay only, in three measured steps with a stop rule each.
- Bar 5 as v1 wrote it (airport-wide navscore at most 50 % of control) cannot be met by
  any T3 mechanism: 955.8 of the control's 1536.2 lies outside the T3 circle. Section 4
  proposes the circle reading; the master rules on it before the lane starts.

## 1. What failed, and why (architecture)

Lane result (arm vs matched control, same base pickle, `F/rs_*.json`, `F/nav_*.json`):
T3 road runs over 0.5 m 39 / 100.39 m -> 33 / 55.09 m (bar: 80 % fall in both); navscore
roads 1536.2 -> 1327.0 (bar read as 855.5); late clock about +46 % (bar +15 %), 385 parts
against 154; relaxed hard rows 1,870 against 574; 2 new floaters.

### 1.1 The cause, in the code

| # | defect | where | consequence |
|---|---|---|---|
| C1 | The network's FREE set is the gap stage's follower set: a route node is free only inside a gap piece or on a ribbon welded to one. Every other face a road meets (the same way's base ribbon one face on, a lot, a free pad, a landing's collar or run-out) is a PIN, at the base level of that face's NEAREST RING VERTEX | `S/airport/ground_network.py:444-450` (free), `:312-320`, `:456-458` (levels), `:476-484` (pins); its own docstring `:44-46` | The base levels are the old regime's (every pad and lot a road contact, v1 section 0 (a)). The network is short runs between frozen old levels: hence 20 % rungs, a 14.74 m lift, and the residual steps exactly at those junctions (lane diagnosis 2). A collar is a 1:3 bank: its nearest ring vertex is its top or its toe, several metres apart |
| C2 | A landing-edge witness node is a kerb only if it is free. A node within 3.5 m outside a landing's edge normally lies on that landing's own collar, which is a base face, so it is neither free nor a kerb | `ground_network.py:462` with `:444-450` | The road is cut from its own kerb by the collar. Read from code; the count is S0's first number (section 5) |
| C3 | The zone is a disc (`dz / design grade` about the block) intersected with the free set, not the roads | `_zone` `:374-392` | A road leaves the zone inside a piece and crosses a knife of the same piece |
| C4 | The target is `clip(floor, lower, upper)` with the RAW interpolated vertex DEM as the floor in a piece. v1 2.3 and §37 (6) say the CLAMPED floor. A clip of a rough floor between two grade envelopes is not grade-feasible | `:291-309` (`_floor`), `:486-492` | The target itself breaks the caps wherever the DEM does |
| C5 | The target reaches the map as rows: a soft `Linear` and a hard ceiling `Band` (`target + visual_m`) per vertex, taken from the NEAREST ROUTE NODE OF ANY WAY (5 m samples), not from the vertex's own way and station | `GroundNetwork.nearest` `:268-279`; `S/pipeline/ground_network_stage.py:185`, `:213-217` | The two kerbs of one section get different ceilings (worst 8.54 m; inferred, not read: a node of another road or of a deck) against the hard cross-section row |
| C6 | Only `road_ramp` and `gap_follow` rows on those vertices are dropped; the faces' 10 % cap rows, pavement ceilings and cross-section rows stay, against a ladder that goes to 20 % | `ground_network_stage.py:204-208` | Relaxed: cross-section 728, road-ramp ceiling 362, pavement ceiling 289. §5a picks which hard law gives, so the result is not the trace's |
| C7 | The cut runs before any network level exists: a corridor is separated from its piece by a knife each side, and the rest is terraced against BASE stations only | `corridor_split` `:133`; `late_stations` reads `pm_base` (`S/pipeline/late_stage.py:80`) | 385 parts against 154; steps between a corridor and the step part beside it; the clock |

One sentence: targets were imposed as rows inside a stage whose constants and hard rows
belong to the regime the targets contradict, instead of solving the network first as its
own problem whose output IS the constant set.

### 1.2 Where the steps are (scout read of the registered patches, section 9)

Faces within 6 m of each T3 road run's worst step (`patch_faces.PatchFaces.at` on
`F/HECA_auto.patch.{ctl,arm}.osm`, sites from `F/rs_{ctl,arm}.json`):

| faces within 6 m | control runs / sum | lgfr2 arm runs / sum |
|---|---|---|
| generated ground of a held landing (`#collar`, `runout:`, `/landing`) | 19 / 45.11 m | 22 / 38.16 m |
| gap parts, no generated ground | 19 / 50.71 m | 8 / 9.02 m |
| road on the apron (`pav1`, way -18779) | 1 / 4.57 m | 1 / 4.57 m |
| corridor against pad / ribbon only | 0 | 2 / 3.34 m |
| total | 39 / 100.39 m | 33 / 55.09 m |

lgfr2 removed most of the gap-part steps and almost none of the generated-ground ones.
Bar 1 allows 7 runs: both groups must go. This is an association by distance, not a
causal read; S0 repeats it on the route graph.

## 2. Mechanism

Order (all inside the last stages; the base map and its solve are untouched):

    stage 1 airside -> group seat -> base stage 2            (unchanged: the BASE)
    -> N0 TRACE (route graph, classes)                      before any late cut
    -> N1 PROFILE (the network's own solve, 1-D)            before any late cut
    -> N2 the late cuts read the profile; the late map's network faces are CONSTANTS
    -> gap stage -> pad roads -> car lots                   (existing, on those constants)
    -> N3 pull report, N4 wall / bank table                 (lists this round; section 6)

THE INVARIANT (what makes steps impossible by construction): wherever a network road
meets a surface the network does not own, the profile EQUALS that surface's level at
that point, read on the surface itself (`S/constraints/face_index.FaceIndex`, the
barycentric read `group_publish.SolvedReader` uses), never a ring vertex. A step on a
network road can then stand only at a LISTED conflict. Bar 1 is therefore a question of
how much surface the network owns: gap pieces (2.4), base ribbons (2.4), the generated
ground of held landings (2.5).

### 2.1 N0 trace: node classes (replaces lgfr2's free / pin rule and `_zone`)

Route graph as lgfr2 (`_routes`: ribbon-class ways, 5 m samples, tunnels out, bridges in
as DECK nodes). Each node has a HOST: the smallest base face covering it (`_hosts`), else
the gap piece containing it, else none. Class by host, the FIRST matching row, one table,
one site:

| class | host | in the profile |
|---|---|---|
| RIGID | a held block or landing (`_rigid_faces`: `registries.held`; never `#collar`, `#sheet`, `#strip`, `runout:`) | PIN at the face's level |
| AIRSIDE | `is_airside(face)` | PIN at the surface (FaceIndex) |
| STRUCTURE | a structure's floor and ramp roles (`emit.graded.FLOOR_ROLES`), its wall void (`planar.basins.WALL_ROLE`), `retaining_wall`, a deck face: the set `late_stage.BEHIND_STEP` already names, confirmed in S0 | PIN at the surface |
| KERB | any non-rigid host, named by `kerb_witness` (v1 11.1: landing edge, road end at a rigid pad) | PIN at the landing's / pad's level |
| BOUNDARY | none, and not in a gap piece (patch edge, patch hole) | PIN at the DEM |
| CORRIDOR | a gap piece | FREE, floor = clamped DEM |
| RIBBON | a base mapped-road ribbon (`is_osm_ribbon_ref`, `service_road`) | FREE, floor = the base level |
| BANK | generated ground of a held block: `#collar`, `runout:` strip or bank, `#strip`, `#sheet` | step S2: PIN at the surface, and the walk passes THROUGH it; step S3: FREE, no floor (2.5) |
| DECK | mapped bridge way | FREE, no floor (pass-through, v1 11.1 (3)) |
| CARRIED | any other standing face (lot, free pad, apt.dat road, band) | PIN at the surface, LISTED (`carried`, section 6) |

A SEED is a KERB node standing off its floor by more than a storey (`storey_m`, as
lgfr2; the floor of a node on no ribbon is the DEM, `_floor`). No seed: nothing is
traced, the plan is `None`, and the last stages are the control's by construction
(twin T6).

THE NETWORK is found by walking the graph from the seeds through FREE nodes:
- a pin ends the walk (and is a pin of the profile), except a BANK node, which the walk
  always passes through: the road beyond a collar belongs to the kerb behind it (C2);
- on RIBBON nodes the walk goes no further than `D = max seed stand-off / design grade`
  of route distance from the nearest seed (HECA: about 9.5 m / 5 % = 190 m); the first
  ribbon node past `D` is an EXIT pin at its base level (FaceIndex);
- a gap piece the walk enters is ENTERED: every ribbon-class road node in that piece is
  network, connected or not (a road in an entered piece is never "the piece"; this is
  C3's fix and v1 2.1's "the road is its own corridor"). Where such a road leaves the
  piece, the classes above apply.
Report: metres by class, seeds by host class, entered pieces, exits.

### 2.2 N1 profile: the network's own solve

Unknown: one level per network node. No map, no rows, no QP.

1. CLAMP: on CORRIDOR and RIBBON nodes the floor `f`; its graph Lipschitz mid-envelope
   at the road cap (`pavement_fallback_cap`, 10 %): `clamp = (U + L) / 2`,
   `U(v) = max_u f(u) - c d(u,v)`, `L(v) = min_u f(u) + c d(u,v)`, `d` the walked
   route distance. Two multi-source runs of lgfr2's `_envelope` with every floored node
   a source. (§37 (6): "the floor is the core's clamp", C4's fix. The core's own clamp
   is a chain function, `O4_Vector_Utils.cap_lipschitz_profile` through
   `S/geom/core_clamp.core_vector_utils`; twin T1 compares the two on a straight route
   and the lane reports any difference. The graph form stands either way: feasibility
   is what the round needs.)
2. LADDER: lgfr2's `_ladder` unchanged (design 5 % -> road cap 10 % -> steep cap 20 %,
   edge by edge, only between the pins that need it), on the pins of 2.1. Gives
   `lower`, `upper`, the rung of each edge, and the conflict nodes.
3. PROFILE: `z = clip(clamp, lower, upper)`; BANK and DECK nodes (no floor)
   `(lower + upper) / 2`. Because `clamp`, `lower` and `upper` are each Lipschitz at
   `max(edge rung, road cap)`, so is `z`, and `z` equals every pin. THE HARD SET IS
   FEASIBLE BY CONSTRUCTION; twin T1 asserts it on every edge.
4. CONFLICT (no rung opens between two pins): the edge at the JUNIOR pin is cut (rank
   airside > structure > rigid > kerb > exit > boundary > carried), the profile is
   re-run, and the remainder stands as ONE declared step there, listed with place and
   height (v1 2.3; published as lgfr2 publishes `conflict_nodes`). v1 11.1 read 0 cross
   pairs at T3 at 10 % and 20 %.
5. ROUNDING ("eliminate sharp peaks"): along each chain between pins / junctions, the
   mean of `z` over a window that shrinks symmetrically to zero at the chain's ends,
   half-width `[road_profile] station_m` (20 m, existing key). A symmetric mean of a
   Lipschitz profile is Lipschitz at the same grade and keeps the chain's end values. A
   chain on which any edge would pass its rung keeps the unrounded `z` (counted). Report
   `breaks` (grade change over the road cap between consecutive 10 m windows) before and
   after. No new number.
6. PATCH EDGE ("grow the patch as a last resort"): a BOUNDARY pin the ladder cannot meet
   at 20 % is listed `edge_short` with the run it lacks. v1 11.1 read 0 at HECA, so
   growth is NOT built this round; its near-fit is named for the round that needs it:
   the pad roads' patch exit (`late_stage.late_cut`, `roads_only` branch, `:313`: "each
   pad road runs on from its patch exits until a design-grade profile ... meets the
   DEM").

`level_at(way, xy)`: the profile at the projection of `xy` on THAT WAY's own polyline,
linear between its nodes (C5's fix). It replaces `GroundNetwork.nearest`.

### 2.3 N2 the profile is the constant of every network face

A NETWORK FACE of the late map is: a corridor ribbon (`#gz`, 2.4), a base ribbon with
released nodes (2.4), a run-out strip whose lead is a network way (2.5).

- `network_levels(pm, plan) -> {vertex: z}`: every vertex of a network face takes
  `level_at(the face's own way, vertex)`; a junction face naming no single way takes the
  nearest network node of the ways meeting there. A vertex also carried by a RIGID,
  AIRSIDE or STRUCTURE face keeps its base level, and `|profile - base| > 0.05 m` there
  is listed `pin_mismatch` (expected 0).
- These vertices go into the stage's `fixed` (over the base's value) and out of its
  followers, in EVERY last stage (`late_solve`, after `late_fixed`, `:422`). No row is
  added. `late_constraints` already drops a row with no unknown (`S/pipeline/
  stage_one_map.py:354`), so the roads' own caps, ceilings and cross-section rows on
  network faces leave the solve (C5, C6: nothing is left to relax).
- A vertex a network face shares with a standing FREE face (a lot's edge along a ribbon)
  moves with the road; the neighbour's other vertices keep their base levels. Published:
  `moved_constants` by neighbour role (count, max). This is the only pull this round.
- The cuts read the network before they cut: `run_last_stages` builds the plan ONCE,
  before the three cuts, and hands every cut and every stage a base view whose levels
  are the profile on released base-ribbon vertices (`base_with_network`). Then
  `late_stations` reads a released ribbon as the standing road ring it is, at its new
  level, with no edit.

### 2.4 Corridors and released ribbons

- CORRIDOR: lgfr2's `corridor_split` is kept: the ribbon cell (`<feed>:<way>#gz<k>`)
  cut from the gap piece, for every network way of an ENTERED piece. Changed: NO knife
  beside it (`rest = piece - corridors`), and the piece's terrace jobs (`rest_jobs`)
  receive the corridor's rim as STATIONS of class ROAD at `level_at` (C7's fix). A
  corridor is then to its piece what a standing road ring beside a piece is today: the
  parts follow it (`gap_follow`), the terrace groups by it, and no knife can cross it.
  Fewer parts than lgfr2 (no knife strips); the count is reported.
- RELEASED RIBBON: a base ribbon's vertices whose station lies between the network's
  pins take the profile (2.3). Past an exit pin the profile equals the base, so nothing
  moves there. `exit_mismatch > 0.05 m` is listed (expected 0).
- A network face is never a follower: `gap_follower_faces`' welded ribbons and the
  corridors are constants in the gap stage.

### 2.5 The generated ground of a held landing yields to a network road (S3)

Law (v1 2A G3 rule 3: "never across a route"; v1 1.1: collars' ground is FREE GROUND):
a landing's collar, strip, sheet, run-out strip and run-out bank never stand across a
network road. Derivation site: their mint, `S/planar/landing.py` (`landing_regions`,
`_runout_regions`), which already keeps collars out of what they may not take
(`structures`, `taken`, `_reached_part`).

1. The late classification carries, beside the gap-piece corridors, a corridor cell for
   each network stretch whose host is BANK (the same `corridor_split` body, cut from the
   host's footprint instead of a piece; evidence `ground_network`).
2. In the LATE derive only, `landing_regions` keeps collars, strips and sheets out of
   those corridor bodies (one more keep-out, read from the cells; an additive keyword).
   The base map has no such cell, so the base is unchanged; the late map joins the base
   by coordinate as ever (`late_fixed`; unjoined vertices are counted).
3. A run-out strip whose lead way is a network way is a NETWORK FACE (2.3): it takes the
   profile; its bank follows in the pad roads' stage as today.
4. The landing itself is RIGID and is never cut. The corridor ends at the landing's
   edge at the landing's level (the KERB pin).

PROBE FIRST (twin T9, synthetic: one platform, one landing, its collar, one way across
it): the late map has a ribbon face through the collar, collar parts either side, the
landing whole, and every base vertex joined. If the map build refuses (unjoined standing
vertices, a renamed landing, an airside ring node added), STOP S3 and report with S2's
numbers; do not move the mint before the base. That is a base-map change and belongs to
the master (section 7).

Until S3 lands, a BANK node is a PIN at its surface (2.1), so S2 is step-free at every
corridor / collar junction and merely leaves the road on the bank, as the control does.
S3 re-runs N0-N1 with BANK free: the kerb's ramp then runs out through the collar into
the piece at the ladder's grade, and the corridor levels beyond it change with it.

## 3. lgfr2 code: keep or replace, file by file

| file | keep | replace / delete | add |
|---|---|---|---|
| `S/airport/ground_network.py` (511 lines) | `_routes`, `_Routes`, `kerb_witness`, `landing_keys`, `_rigid_faces`, `is_airside`, `face_polygon`, `_hosts`, `_envelope`, `_ladder`, `_rungs`, `STEP_M`, `REACH_M`, `GroundNetwork.corridor_lines`, the report keys | the free / pin block of `trace` (`:444-462`, `:476-484`) by 2.1; `_zone` DELETED (C3); `_face_level` / `_levels` (nearest ring vertex) by a FaceIndex read; `_floor` kept only as the clamp's input; the target (`:486-492`) by 2.2; `GroundNetwork.nearest` DELETED | node classes, the walk, `_clamp`, rounding, `level_at`. If the file passes about 800 lines the profile math (clamp, ladder, rounding) moves to a new `S/airport/ground_profile.py` |
| `S/pipeline/ground_network_stage.py` (222) | `CorridorPlan`, `plan_corridors`, `corridor_split`, `rest_jobs`, `CORRIDOR_TAG` | `corridor_split`'s knife (`:133`); `_targets` and `network_rows` DELETED (rows -> constants) | corridor-rim stations in `rest_jobs`; `network_levels`; `base_with_network`; BANK corridor cells (2.5) |
| `S/pipeline/late_stage.py` | `cut_classification(plan=)`, `LateCut.plan` | the `network_rows` hook in `late_solve` (`:550-557`) DELETED; `plan_corridors` moves out of `late_cut` (`:348-352`) into `run_last_stages`, once, before the cuts | in `late_solve`: followers less network vertices, `fixed` updated from `network_levels`; `run_last_stages` passes the base view |
| `S/planar/landing.py` | all | none | the corridor keep-out of 2.5 (S3 only) |
| `S/pipeline/stage_one_map.py`, `S/solve/*`, `S/constraints/*`, `S/classify/gap_terrace.py` | all, signatures frozen | none | none |
| `T/ground_zone_read.py` | all | none | S0's host-class table (it already imports the engine's `kerb_witness`) |
| `T/v2_solve_replay.py` | all | none | `--no-ground-network`, a MEASUREMENT ARM like `--no-bridge`: the plan is `None`. It replaces lgfr2's private "`plan_corridors` forced None" as the matched control; index row in `tools/INDEX.md` |
| `tests/auto_patch_v2/test_ground_network.py` | the three ladder twins, the inert twin | the three corridor twins (knife beside it) rewritten for 2.4 | T1-T9 below |
| RULINGS 12-10c, v1 spec | stand | none | one line in v1 section 5 pointing here |

No law key is added. Public interfaces are frozen; `landing_regions` gains one optional
keyword. A new module is registered wherever the CI registry twins ask (the root
`CLAUDE.md` landing check); `ratchets.py dupes --near`, `unused`, `layers` may not rise.

Twins (synthetic, no capture):
- T1 profile feasibility: rough floor (a 3 m spike, a 2 m pit), three pins: every edge
  within its rung, every pin exact; on a straight route the clamp against the core's.
- T2 ladder runs: a kerb 10 m up with 250 / 120 / 60 m of run takes 5 / 10 / 20 % only
  on the stretch that needs it; 30 m lists ONE conflict at the junior pin.
- T3 own way: two parallel ways 8 m apart at levels 9 m apart (a deck over a road): no
  vertex of one takes the other's level; both kerbs of every section are equal.
- T4 classes: a kerb 9 m up, 100 m of corridor, 300 m of base ribbon: the ribbon is
  released, meets its exit pin, and the surface read each side of every class boundary
  agrees within 0.05 m (the invariant).
- T5 cut: no knife beside a corridor; its rim stations are in the jobs at `level_at`;
  no knife crosses a corridor; step-part names as lgfr2.
- T6 inert: no seed -> plan `None`, the base view IS the base, the stage's followers,
  constants and rows are the control's.
- T7 constants: network vertices are in `fixed`, not in the followers, and
  `late_constraints` keeps no row whose vertices are all network.
- T8 rounding keeps pins, junction levels and every edge's rung; the fallback counts.
- T9 the S3 probe of 2.5.

## 4. HECA bars (v1 section 4 rows; matched control)

METHOD. One base pickle: `v2_solve_replay.py --replay <frames>/lb12r1/cap/HECA.pkl --from
classify --gap-free --solved-out BASE.pkl` at the lane's sha (no capture is taken; the
base is not rebuilt per arm). ARM = `--late-from BASE.pkl --emit`; CONTROL = the same
command with `--no-ground-network`. Readings on the two emitted patches:
`harness/roadstep.py PATCH <sites> --json`, `harness/drawn_navscore.py --patch-surface
--patch PATCH [--centre 30.1116,31.3930 --radius 600] --json`, `harness/drawn_gate.py
HECA --predict PATCH --site ...`. The patches and readings are registered as frames
(`tools/harness/frames.py`), as lgfr2's are. Sites: gantry=30.111544,31.39146,150
G4319=30.1116804,31.3928104,150 AWN=30.1118429,31.3935263,150 T3=30.1116,31.3930,600
T2glass=30.114161,31.397447,60. Every bar is computed from the lane's OWN control; the
lgfr2 numbers below are the reference and should reproduce within the materiality floor.

| # | bar | lgfr2 control | lgfr2 arm | v2 passes at |
|---|---|---|---|---|
| 1 | T3: road runs over 0.5 m fall by at least 80 % in count AND in sum; every remaining run is in a published list (conflict, carried, pin_mismatch, or `untraced`: a way with no network node) | 39 / 100.39 m | 33 / 55.09 m (-15 % / -45 %) | at most 7 runs and at most 20.08 m |
| 2 | gantry, G4319, AWN: count, sum and max each at most control, AND no run over one storey (3.0 m) | 5 / 10.25 / 3.19; 6 / 12.59 / 3.19; 12 / 35.84 / 7.49 | 5 / 9.06 / 3.19; 6 / 10.60 / 3.19; 11 / 20.63 / 4.51 | both clauses. lgfr2 met the first and MISSED the second at all three sites (3.19 m, way -1090 beside `building5/landing4#collar`; 4.51 m at AWN); the brief's summary records these sites as passed |
| 3 | network roads: 0 samples over 20 %; over 10 % only on listed ladder stretches; 0 knife or generated step across a network road | n/a | not read | the profile's own report (by construction) plus `roadstep` on the network ways |
| 4 | T2glass unit:46 foot residual: REPORTED, not a no-go (a route under a rigid pad is v1 R4, not this round) | 2 / 2.77 / 1.93 | 2 / 2.26 / 1.42 | reported |
| 5 | navscore `roads`, patch surface. v1: "at most 50 % of control". PROPOSED READING (the master rules before the lane starts): (a) inside the T3 circle at most 50 % of control; (b) outside it at most control, each new or worse row listed with its cause | whole 1536.2; circle 580.4; outside 955.8 | whole 1327.0; circle 365.5 (-37 %); outside 961.5 | (a) at most 290.2; (b) at most 955.8 |
| 6 | airside and rigid: 0 stage-1 nodes differ; every rigid group's `z0` within 0.01 m of control; no new airside violation; object count unchanged; 12-07d template: no rigid group worse than control by more than 0.5 m, 0 new floaters | n/a | 0 stage-1 movers; 27 building nodes on run-out collars within 0.13 m; 2 NEW floaters (`concrete_3__b5` / `b6`, about 6 m, 30.1190, 31.4026) | as written; the two floaters are named witnesses: gone, or their cause stated |
| 8 | late-stage clock at most control + 15 %, three foreground runs each, median, `O4_DEV_NICE=0` (ab-time skill); parts count reported | 154 parts | about +46 %, 385 parts | at most +15 % |
| 10 | NEW (the architecture's own test): relaxed hard rows in the last solves at most control; 0 relaxed row names a network vertex | 574 | 1,870 | at most control; 0 |

Row 7 (certified airports) and v1 4A tier C (drawn gate, critic) are not this round's:
the integration builds HECA once on the merged code (11-17r). The lane names its
`drawn_gate.py --site`s (the five above).

Why row 5 needs a ruling: the card sweeps the whole patch (1,254 km of mapped road,
10,405 ways). With the control's rows cut at 600 m about T3, 955.8 of 1536.2 lies
outside; a perfect T3 result would read 955.8 against a bar of 855.5 (50 % of the v1
reference 1710.9) or 768.1 (50 % of this control). The mechanism fires only where a
witnessed kerb is off its ground (12-10c), so it cannot answer for roads it does not
trace. If the master keeps the airport-wide reading, row 5 is a known miss before the
round starts and the round should not be launched on it.

Verdict rule (12-07a (8), counted per objective): a miss here is the second on this
objective, so no third spec follows it: an architecture review, then the owner. (v1
section 4 also counted the earlier HECA lanes; the master's count governs.) PASS = rows
1, 2, 3, 5, 6, 8 and 10. VERDICT rows are 1 and 5 (a). Rows 2, 3, 6, 8 or 10 missed with
1 and 5 (a) met are defects: fixed inside the round (at most two fix iterations) or
reported with the residual quoted for the master's sign-off.

## 5. The round (one Opus lane, effort high, HECA only, no tile build)

| step | work | stop rule |
|---|---|---|
| S0 census, about 1 h, no `src` edit | `ground_zone_read.py` on the base pickle with the classes of 2.1: route metres and seeds by host class; kerb witnesses whose host is BANK (C2's count); the control's 39 T3 runs by the class of the faces under them (1.2's table on the route graph). Consumer census (08-30l) of the CONSTANT set: every pass that reads `fixed`, `late_followers`, `late_stations`' rings or a `#gz` ref | bar 1 leaves 7 runs / 20.08 m: if fewer than 32 of the control's runs, or less than 80.3 m of their sum, lie on ways the trace reaches through classes the network owns (CORRIDOR, RIBBON, BANK), bar 1 is out of reach by ownership alone: report before coding (1.2 reads 38 runs / 95.82 m by proximity) |
| S1 profile, about 3 h | 2.1-2.2 in `ground_network.py`; T1-T4, T8 | twins green; the profile report on the base pickle: 0 edges over their rung, pins exact, conflicts and `edge_short` listed |
| S2 constants, about 3-4 h | 2.3-2.4; T5-T7; `--no-ground-network`; ARM and CONTROL replays; rows 1-3, 5, 6, 10 read (the stage clocks from the report as a tripwire only; row 8 is timed once, after S3) | expected from 1.2: about 20-23 runs / 45-55 m left at T3 (the generated-ground group and the apron run), row 10 met. If T3 reads over 28 runs or 65 m, or row 10 misses, STOP: the invariant is broken somewhere; find it with `roadstep` on the network ways before S3 |
| S3 generated ground, about 2-3 h | T9 probe, then 2.5; replays; all rows | the verdict of section 4 |

About 10-14 h wall-clock: one base replay (HECA base, once), then ARM + CONTROL late
replays per reading (v1 quotes 183.5 s niced for the control's late stage), sequential,
memory-gated (`O4_Machine_Slots`), never two replays at once in the lane. The three
timed runs of row 8 are foreground and last. Report: site numbers first (rows 1-10
against the lane's control), the published lists, net lines and new public symbols, a
Process line. Never raise the lane cap; delete scratch builds when you report; never
comment on issues.

Build-time impact statement: N0-N1 are graph passes on some thousands of route nodes
(lgfr2's `_envelope` plus two clamp runs and one rounding pass; expected well under 1 s
at an airport with no seed, where only the kerb witness runs). The last solves lose
unknowns (network faces are constants) and the relaxation should lose lgfr2's 1,296
extra rows;
the cut gains corridor parts but no knife strips. Expected late clock: at or under the
control + 15 %. Not measured; row 8 is the measurement.

## 6. What the round does not build, and what it publishes instead

The owner's shape is v1 2A: trace, network, pull, walls and banks. This round builds the
first two and the part of the third that falls out of the map (shared edges; gap parts
following corridor stations; the pad roads' and car lots' stages running on the new
constants). The rest is published as lists so the next round is measured, not guessed:

| owner's words | this round | published for the next |
|---|---|---|
| "pulls the elements along the way, like building pads" | shared edges, gap parts, later stages on new constants | `carried` (lots, free pads a network road runs on: pins today) and `pull_owed` (free pads and lots whose network frontage stands more than 0.5 m off their level). Next: the pad takes the whole remainder (`pad_road_reach.pad_shifts`, today capped by `pad_shift_max_m`; v1 1.4), the lot sits at its road (`lot_follow`) |
| "it can't tilt rows of parked cars ... the lot could be terraced" | none (v1 11.1: 4 lots crossed, 0 over 5 %) | lots a network road crosses with the along-route tilt the profile implies; over 5 % = `terrace_owed` |
| "place walls and banks at plausible places" | banks and knives as the existing gap terrace makes them, now beside corridors instead of across them; nothing across a route (2.4, 2.5) | wall table: every knife and declared step within 15 m of a network road, with height and where it stands (building wall, road edge, mid-strip). Next: v1 G3's placement order fed to `terrace_cut` |
| "eliminate sharp peaks" | rounding (2.2 step 5) | `breaks` before / after |
| "grow the patch ... as a last resort" | none (0 at HECA) | `edge_short` |
| rail as a network, structure footprints no road target (v1 10, 12) | none | expansion round |

## 7. Risks

- Bar 1 needs both the gap-part group and the generated-ground group gone (1.2). S3
  rests on an unread assumption: that the late map may differ from the base inside a
  collar (2.5). If the T9 probe refuses, the round ends at S2 with about half of bar 1,
  which is a miss; the remedy (minting corridors before the base, from predicted
  levels, `registries.held` `datum_pred`) changes the base map and the control method,
  and is an architecture decision.
- Bar 5 is unreachable as v1 wrote it (section 4). Unruled, the round is a miss by
  arithmetic.
- The kerb witness pins a ground road passing within 3.5 m of a landing's edge to the
  landing's level. Where the real road passes BESIDE a raised landing at ground level
  this lifts it (the lt2glass case is the same family). lgfr2's arm read better than
  control with this rule, but only a sim read at integration says it looks right.
- Constants are not re-checked by their own laws: a lot whose edge moved with a road
  keeps rows nobody solves. `moved_constants` and the census (reported, never gated)
  are the only read this round.
- The gap terrace beside a raised corridor may cut more level groups (walls in the
  forecourt). Row 5's `wall` rows and the wall table read it.
- Free groups standing on a network road's ground move with it (intended, 12-07d
  template table 4); the two lgfr2 floaters suggest a seat read before the ground moved.
  Row 6 names them.
- Projection near sharp bends and at junction faces: a vertex takes its own way's
  station; a hairpin can project to the wrong leg. T3 covers parallel ways only; the
  lane lists vertices whose two nearest stations of one way differ by more than 0.5 m.
- Time: more corridor parts. If row 8 misses with row 10 met, the cost is the cut, and
  the corridor count in entered pieces is the lever (report it by piece).

## 8. Process

lgfr2's brief let the prototype defer G2 and "pins = every standing face" in a docstring;
that deferral was the architecture. A spec's mechanism section should name the constant
set and the pin set as tables (2.1, 2.3) so a lane cannot narrow them silently. v1's
bar 5 was fixed before anyone cut the control's card by place. The lane's worktree and
its written report were gone at review time; only the brief's summary and the frames
remained (the per-step attribution in 1.2 had to be re-read from the patches).

## 9. Verified, and not

Measured here (read-only, registered frames, scratch scripts not committed):
- T3 run counts / sums and the per-site rows: `F/rs_ctl.json`, `F/rs_arm.json`.
- Navscore by place: the rows of `F/nav_ctl.json` / `F/nav_arm.json`, weight
  `min(excess / bar, 10)` (`drawn_navscore._weight`, `WEIGHT_CAP`), cut at 600 m about
  T3 with a flat-earth distance; the totals reproduce 1536.2 and 1327.0. The lane
  re-reads with `--centre / --radius` and uses its own numbers.
- 1.2's table: `PatchFaces.at` over a 6 m disc about each run's worst step. Proximity,
  not cause.
Read from code, not run: C1-C7; `late_constraints`' no-unknown rule; `late_followers`,
`late_fixed`, `run_last_stages`' order and base hand-over; `terrace_cut` taking any
station list; `landing_regions`' keep-outs; `FaceIndex`.
NOT verified:
- That the late planar build accepts a collar cut by a corridor (2.5): T9.
- That late corridor cells whose host is not a gap piece reach `landing_regions` (how
  `platform_split`'s caller gathers `strips` / `lots` / `structures` was not read).
- Whether the core's `cap_lipschitz_profile` is the mid-envelope v1 says it is
  (`S/geom/core_clamp.py` header only: "minimum-intervention profile"); T1 reads it.
- That every network face's ref names its way (`<feed>:<way>#...`), and what a junction
  face's ref is.
- How run-out strips record their lead way (`reg.landing_runouts`).
- The lane's 1,870 / 574, 385 / 154, +46 %, 14.74 m, 8.54 m and the floaters: quoted
  from the master's brief; no lane report exists in the repo or the frames.
- C2's count, the host classes' metres, and how many of the 39 runs each step removes:
  S0. The S2 / S3 expectations in section 5 are projections from 1.2.
- Whether lgfr2's control reproduces at the new lane's sha.
- `drawn_gate.py --predict PATCH` exists (`:834`); what its rows hold was not re-read.
- Run-out strips and their banks are re-solved in the pad roads' stage: a BANK pin read
  on the base (S2) may not be the level they end at. S2 lists the difference
  (`bank_drift`); S3's rule 3 removes the case for a strip on a network way.
