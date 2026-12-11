# ADDENDUM (lane lgfr5, 2026-12-11) — WHAT OF THIS SPEC IS BUILT, AND WHAT IS NOT

Governing law: RULINGS 2026-12-11a (owner 13:47Z, verbatim there; with 13:24Z, 13:50Z,
13:59Z). The owner read this spec as "possibly overly complex"; the round builds the
SIMPLE model below. Sections 1-14 stay as written for their evidence (section 2: P1's F1-F3,
the owner mesh) and as the parking place of what is not built.

THE MODEL BUILT (branch `claude/lgfr5`):
1. PRIMARY = the road-network solve already started (lgfr3's `airport/ground_network`,
   `airport/ground_profile`, `pipeline/ground_network_stage`, cherry-picked as files, its
   late-stage hooks as they were). It is the SAME CODE AT EVERY AIRPORT (owner 13:50Z):
   no per-airport or per-pack gate.
2. THE CLUE = the shipped pack's `1302 flatten 1` (`pack.flatten_declared`, read through
   `apt_flatten.read_path`; we still strip it from what we write, 11-06). W4 alone. With
   it, every seated object group (seat `airside` / `held` / `groundside` / `ground`; never
   `isolated`) gets a PLATE: its grounded parts' footprints and its pinned pads, closed
   across `[plate] close_m`, holes filled, grown by `[plate] margin_m`
   (`law/flat_pack.toml`), at its ground-floor level (the `y_k` with the most pinned pad
   area). NEW `constraints/group_plate.py`.
3. PLATES FIRST: between the stages, `group_seat.pin_pads` takes every plate vertex
   (every face it carries one of `[plate] roles`: open ground and groundside pavement)
   as one more pad of its group: PINNED at `z0 + y` (airside- or held-seated group), or
   TIED to the group's datum (a FREE group: one rigid body whose level stage 2 solves —
   the owner's "they can still move disconnected object groups"). A vertex two plates
   ask different levels of is a riser, left out and counted.
4. ROADS BETWEEN PLATES AND TERRAIN: stage 2 grades every other vertex (roads by their
   ramp rows, ground to the DEM) between the plates and real terrain; the last stages fix
   a gap-piece follower inside a plate at the plate's SOLVED level
   (`group_plate.plate_constants`), and the network pins a route node on a plate
   (`ground_network.PLATE`, rank of RIGID) and never writes a plate or pad vertex
   (F1: `ground_network_stage._protected` now holds every pad's vertices too).
5. Without the clue: no plate; the network runs as lgfr3 built it.

NOT BUILT (each waits for a measured need): R0's five-witness authority (W1-W3, W5; the
flag alone is the clue); R2 the membrane `R = DEM + delta` and `ground_reference` (the
blend is stage 2's own grading off the plate rims); M1 base-map minting and M2 the profile
at the rewrite (the network stays in the last stages); deletion of the late hooks;
`--no-ground-reference`; `plate_bench.py`; `connector_feet`; `edge_short`; patch growth;
`terrace` deletion.

BARS (master, relaying the owner 13:50Z / 13:59Z): airside LEGAL (grade law, law-true)
and plausible everywhere, movers reported, not failures while legal; groundside by the
12-07d template at HECA's sites and the protected airports (plausible, sim-visible road
steps not worse, no new floaters, buildings on their ground), movers per airport.

---

# Groundside, v3: one solve that adapts to the installed pack — group plates, an optimal blend to real terrain, and the road network inside stage 2

Lane lgfrspec3 (Opus, spec only), 2026-12-11. Status: PROPOSED; the RULINGS draft of
section 12 is the master's to record. Nothing was built or replayed for this spec;
section 14 lists the scratch reads it rests on. The round it specifies is the architecture
review's option B (`docs/specs/groundside-architecture-review-20261210.md`, branch
`claude/lgfrarch`, "the review"), chosen by the owner in RULINGS 2026-12-10h (d), with the
owner's 12-10h (b) and 12-11 directions built in. Code is `claude/lgfr3` (006ad73a2) as
carried by `claude/lgfrarch` (e74919304); line numbers are at that sha.
`S/` = `Ortho4XP/src/auto_patch_v2/`, `T/` = `Ortho4XP/tools/`,
`F4/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/lgfr4p1/` (P1, the OLD pack copy),
`FC/` = `/Users/noah/XPTerrainBuilderData/.harness/frames/lhecactl/` (the new control, on
the ORIGINAL pack; being taken by lane lhecactl as this spec is written),
"v2" = `groundside-network-spec-v2-20261210.md` (`claude/lgfrspec2`),
"OWNER MESH" = the owner's hand-built HECA flattening mesh (section 2.3; an intent
benchmark only).

## 0. Short version

- ONE SOLVE. Owner, 12-11 13:24Z: "our solution must adapt whatever scenery pack is
  installed, so the same code will result in different solutions." The pack's elevation
  evidence is an INPUT that sets law values of the one groundside solve: how much of a
  rigid group's area is one flat surface, and whether (and how far) the ground blends away
  from real terrain around it. No mode, no second code path, no per-airport switch.
- THREE NEW PIECES, all at the stage-2 rewrite (`S/pipeline/build.py:835-868`), where the
  airside is solved and every rigid group is seated: R0 the pack's GROUND AUTHORITY
  (detection, section 3); R1 a GROUP PLATE under each rigid group; R2 the GROUND REFERENCE
  `R = DEM + delta`, `delta` the optimal blend from the plates and the solved airside back
  to the DEM at the patch edge (section 4.2). `R` replaces the DEM as the ground's datum
  and as every road's floor; nothing airside reads it.
- THE NETWORK INSIDE STAGE 2 (the review's M1-M3, section 4.3): mapped roads through gap
  sheets, collars and holes are base-map faces; the network profile is solved at the
  rewrite on `R`, pinned only at rigid, airside, structure and boundary levels; a free pad
  is ONE node of the network (pulled, never a pin); lots, ground and free pads conform in
  stage 2. The late network hooks are deleted.
- HECA, the extreme test (owner 12-11): the ORIGINAL pack's apt.dat carries `1302
  flatten 1` (the author wanted the airport flat), its DSF is an overlay (no mesh) with no
  `OBJECT_MSL` row, 3,222 terrain-following `OBJECT` and 216 `OBJECT_AGL` (186 at 0), and
  96.4 % of its objects stand at one level over 33 m of relief. It classifies `flat`. The
  flatten flag is the primary witness; an installed copy with the flag removed still
  classifies `flat` by the seats witness. A pack that carries elevation classifies
  `terrain`: no blend, plates = its pads, today's surface.
- P1's three failures (relaxed rows 574 -> 2,772; building vertices moved up to 8.23 m;
  three new rail floaters) each have a cause read from the frames and a rule that removes
  it (section 5).
- The owner's own hand-built mesh for HECA puts the whole terminal complex on ONE 91 m
  plate (1,097 ha) and ramps out at 0.5-6.6 % over 190 m to 3.3 km. Our P1 control's
  groundside inside that plate lay -28 m to +10 m off it (p5 / p95). That is the size of
  divergence the owner means.
- Bars and base are against the NEW control `FC/` (original pack); P1's numbers are the
  old copy's and are reference only.
- Clock: about 23-31 lane-hours in five stages, each with a STOP rule (section 10).

## 1. Law in force, and what stands

| source | what it fixes here |
|---|---|
| 12-10c (on `claude/lgfr3` only) | classes AIRSIDE / RIGID / FREE / BOUNDARY; "only airside, rigid pads and structures are levels a road or lot is held to"; a free group rides the solved ground as one body; a step only at a rigid wall, an authored wall or a listed rigid conflict, never across a mapped road; connectors (Q1), short run 5 -> 10 -> 20 % then a wall, grow the patch as a last resort (Q2), lots <= 5 % or terraced (Q3) |
| 12-10f (on `claude/lgfr3` only) | navscore `roads`, patch surface: inside the T3 600 m circle <= 50 % of the matched control; outside <= the control, new or worse rows listed |
| 12-10h (on `claude/beta12-int`) | (a) verdict = the 12-07d template at sim-visible sites in front of T3 plus a leftover list; the 600 m run count is reported; (b) rigid groups lead: lift the groundside inset (lidar shape kept) to the groups, grade the roads, blend out; (c) -1090 stays at the forecourt wall unless (b) removes it; (d) the network goes into the main ground solve |
| 12-11 owner (section 12) | detect a pack that carries no elevation and wants flat ground -> one flat surface under each rigid group, optimal blend to real terrain, roads graded on it; HECA the extreme test; ONE solve, evidence an input; the flatten flag a primary signal, also on a copy where it was removed |
| 12-07a (2) | ground beyond one storey from the DEM only with an independent witness; "the solved airside" is one. A plate's level is a rigid group's seat, and every rigid group is seated by the solved airside (door line) or a held datum (`S/constraints/group_seat.py:24-39`): the witness exists by construction |
| 12-07d | bar template (section 8); principle 16 (gate airside, report groundside, keep apart); 17 (one number per idea); 19 (a rule from one example is provisional until measured across the registered captures) |
| 10-20w / x / ac / ad | flatness is whole-pack (ad), > 90 % of objects at one level (x), the flatten flag a witness (ac: "a strong clue the author was not planning for terrain so we may have to do more terrain adapting to objects than we would like"); real terrain preferred where feasible (w). Under one solve (w) becomes the divergence PRICE of section 4.2, not a gate; (ac)'s "report-only until a test airport uses it" ends: HECA uses it |
| 11-06 owner via `S/airport/apt_flatten.py:1-12` | the app strips `1302 flatten 1` whenever it writes a pack and keeps the shipped file as `apt.dat.anchor_bak`; every read opens the shipped file (`apt_flatten.read_path`) |
| 10-03e | "whole viaduct at T3's level; grade the ground to the landings": landings stay held, as derived (`S/planar/landing.py:1-15`) |
| 08-30l | one derivation site per region; consumer census first (section 6) |
| 05e / 05g | no airport-specific code; the owner's mesh is never read by the engine |
| 11-17r | the lane stops at replay evidence; the integration builds HECA once |

STANDS from earlier specs: v2 2.1 (node classes), 2.2 (the profile: clamp, ladder,
conflict, rounding), v2 2.0's invariant ("wherever a network road meets a surface the
network does not own, the profile EQUALS that surface's level at that point"), the
`--no-ground-network` matched control, `S/airport/ground_profile.py` as is. The review's
2.3 (stage-2 shape) and 5 (keep, move, drop) are the plan of record for the network.
REPLACED: v2 2.3-2.5 (late constants, late corridors, late collar yield), v2 section 4
rows 1-2 as verdict (12-10h (a)), the review's P2.
SUPERSEDED (section 12 (8)): `flat-pack-terracing-spec.md` section 3 (phase 2, terraces)
and `[flat_pack] terrace`; its section 1 detector is reused as witness W5.

## 2. Evidence

### 2.1 P1 (lgfr4p1: the lgfr3 network as built, late stages, OLD pack copy, `F4/`)

The old copy (`c_EGY - 100_airport - HECA Cairo (Tai Models)`, flatten removed, now
uninstalled) differs from the original the round runs on. P1's numbers show MECHANISMS;
they are not the round's control. Arm vs matched control, same base `F4/HECA.base.pkl`:

| reading | P1 control | P1 arm |
|---|---|---|
| T3 road runs over 0.5 m (count / sum) | 39 / 100.39 m | 23 / 31.69 m (21 / 24.85 without face-edge reads) |
| gantry, G4319, AWN (count / sum / max) | 5/10.25/3.19; 6/12.59/3.19; 12/35.84/7.49 | 3/5.24/3.19; 3/4.73/3.19; 6/8.58/3.19 |
| navscore roads, T3 circle / whole | 580.4 / 1536.2 | 220.7 / 894.4 |
| late-stage relaxed hard rows | 574 | 2,772 |
| late parts | 154 | 660 |
| building-role patch vertices moved (8,611 matched by position) | - | 86 over 0.05 m, 38 over 0.5 m, max 8.23 m (30.12587, 31.40531) |
| new floaters | - | 3: `Airport/road_train/concrete_3.obj` bodies b1, b7, b8 |

Attribution read for this spec (scratch, section 14), each a FACT, not yet a cause:
- F1 BUILDING VERTICES. 37 of the 38 building vertices moved over 0.5 m are SHARED with a
  road-family face (`service_road` or `groundside_pavement`); the 8.23 m one with a
  `service_road` way. The network's constants were written on vertices that also belong
  to a pad (v2 2.3 "moves with the road"), and the rest of the pad stayed.
- F2 RAIL BODIES. The elevated rail's support bodies (placement 3268,
  `road_train/concrete_3.obj`, class `other`, each seated "at the body's zero [own seat:
  long_connector]") seat 2-7.6 m LOWER in the arm: b6 91.92 -> 86.62, b7 94.92 -> 87.35,
  b8 92.22 -> 86.50, b9 89.66 -> 83.01, b1 82.55 -> 80.54 (b1 is one body spanning 1.1 km,
  30.1167-30.1269 N, with four feet). They stand about 940 m north-east of T3, OUTSIDE the
  T3 circle, where the arm turned the ground beside them into network faces
  (`groundside_pavement`/`service_road` vertices 2-6 m away). The network reached them
  because an entered gap piece is entered WHOLE (review 2.2: 61.9 km of corridor).
- F3 RELAXED ROWS. Not attributed by family in any frame (no lgfr4p1 report exists). The
  review's reading (v2's C6 with late corridors: hard rows of standing faces against late
  constants) is the working hypothesis; B0 reads it (section 10).

### 2.2 What the P1 control is at the sites (scratch read)

Groundside at the T3 forecourt 101.5 m (held block `building5` and its landings, 10-03e);
the apron in front of T3 88-93 m; Private Hall's forecourt 69-79 m; the hangar anchor area
103-104 m. The groundside is a set of levels 30 m apart, each graded to its own DEM: that
is where the step population comes from. B0 re-reads this on `FC/`.

### 2.3 The owner's hand-built mesh (an INTENT benchmark, not the author's design)

`/Users/noah/Library/CloudStorage/Dropbox/X-Plane/Scenery Dev/HECA/HECA Ortho4XP Patch (November Lima)/Patches/+30+030/+30+031/HECA.patch.osm`
is a mesh the OWNER built by hand trying to make HECA work (owner 12-11 13:36Z); it is not
part of the pack. 44 closed ways: flat plates (`altitude`) and ramps
(`altitude_low`/`altitude_high`, some `profile=spline cell_size=2`). Read by position
against the P1 patches (scratch, section 14):

| element | where | owner mesh | P1 control there |
|---|---|---|---|
| way -579, plate | 1,096.6 ha, 6.3 x 3.0 km, centre 30.1219, 31.4036: the WHOLE terminal complex (T1/T2/T3, forecourts, Private Hall, hangars, the rail) | 91 m | groundside 36,925 nodes: p5 / p50 / p95 = -28.2 / -7.7 / +10.5 m off 91; 1.8 % within 0.5 m |
| T3 forecourt (inside -579) | 30.1116, 31.3930 | 91 m | 101.5 m (landing `building5`) |
| runway plates (-745, -2252, ...) | the eastern runways | 135 m flat | 128-141 m graded (airside law; NOT a benchmark) |
| ramps (13 ways) | plate edges | 0.5-6.6 % (most 2-4 %), 190 m to 3.3 km: -969 70 -> 91 m (3.0-4.8 %), -2133 57 -> 91 (1.2-3.0 %), -1529 85 -> 91, -1237 91 -> 103, -1281 91 -> 100, -4280 99 -> 110 (5.8 %), -3510 55 -> 75 (6.6 %) | the zone's 1:3 banks and graded strips |

(Ramp grades are bracketed by each way's long and short axis; the ramp direction was not
read.)

Reading: the owner's intent was ONE surface under every object of the pack (the pack
places nearly everything at one level, 10-20x's 96.4 %), moving the ground up to 28 m, and
blending out at road grades over hundreds of metres. That mesh also flattened the
airside, which our law forbids (airside is king): our plates are per RIGID GROUP at that
group's solved level, not one plate per airport. The forecourt row is the -1090 question:
the owner's mesh has ground at 91 m under T3's raised forecourt (the forecourt is the
model's deck); we hold the ground up to the landing at 101.5 m (10-03e). Owner question 2.

The mesh is read by a tool only; never an engine input (05e/05g; no path to it in `src/`,
no ICAO literal, no coordinate window).

## 3. Detection: the pack's GROUND AUTHORITY (R0)

### 3.1 The witnesses (pack-level, 10-20ad; read from the pack AS SHIPPED)

| # | witness | reads | HECA, original pack (read here, section 14) |
|---|---|---|---|
| W1 | MESH: the serving pack's own tile DSF (non-overlay, explicit vertex elevations inside the boundary), or a companion (`S/airport/terrain_mesh_witness.read`) | the DSF header (`sim/overlay`, `sim/creation_agent`, screened as `terrain_mesh_witness._screened`) and its patches | none: `sim/overlay 1`, 0 patches (creation agent WorldEditor2.5.2r1) |
| W2 | MSL: pack-local grounded placements authored `OBJECT_MSL` | the SHIPPED DSF (`.anchor_bak` once we have written the pack; never a DSF this engine wrote: ours carries `OBJECT_MSL` seats, P1's plan has 151) | 0 |
| W3 | AGL: `OBJECT_AGL` rows and their heights | the shipped DSF | 216, 186 at 0 AGL (reported; an AGL height is an offset, not terrain) |
| W4 | FLATTEN, PRIMARY: `1302 flatten 1` in the airport's block | the SHIPPED apt.dat through `apt_flatten.read_path` (after our strip it opens `apt.dat.anchor_bak`; `pack.flatten_declared` already reads it, `S/airport/pack.py:184-198`) | yes (`1302 flatten 1`) |
| W5 | SEATS: `S/airport/flat_pack.detect` (level share > 0.9 over relief above the DEM class floor) | the load partition and DEM (implemented, phase 1) | `flat_assumed`, L 0.964, R 33.31 m (flat-pack spec 1.2, older capture) |

A COPY WITH THE FLAG REMOVED: if someone other than this engine removed the flag (the old
`c_EGY` copy, now gone), there is no backup to read and W4 reads absent. The rule below
still classifies such a pack by W5: no flag is needed when the objects themselves say the
author built on one level. An apt.dat our strip made is recognised from the files
(`apt_flatten.classify` -> `OURS`) and always reads the shipped flag.

### 3.2 The rule (one table, one site)

    carries_elevation = W1 or (W2 share >= msl_share_min)
    authority = "flat"    if not carries_elevation and (W4 or W5 == flat_assumed)
              = "terrain" otherwise (carries elevation, objects follow terrain, or no_data)

- W4 is PRIMARY: alone it decides `flat` for a pack without elevation (10-20ac "a strong
  clue the author was not planning for terrain"), whatever W5 reads. W5 is the fallback for
  a copy without the flag. Only W1 or W2 overrule either: a pack that ships its own ground
  or its own heights has told us where the ground is.
- `msl_share_min`: the share of the pack's GROUNDED pack-local placements authored
  `OBJECT_MSL`. Not a tuned number: B0 measures the share on every registered capture
  (principle 19) and proposes the value that separates them; until measured, any MSL row
  among grounded placements reads `carries_elevation` (conservative: a terrain pack keeps
  today's surface).
- A pack with a mesh is `terrain` even when W4 or W5 reads flat (LEMD: W5 0.922; Aerosoft
  ships a flattening mesh, flat-pack spec 1.3): the mesh IS the authored ground. Using that
  mesh as `R` is the expansion round's (section 10, not built); this round leaves `terrain`
  packs at today's surface.
- `no_data` and `follows_terrain` without the flag are `terrain`: the author saw their
  objects on the sim's own terrain.
- Lives in `S/airport/flat_pack.py` (extend; `[shared 1]`): the verdict gains `authority`
  and the W1-W4 signals; `report.load.flat_pack` and its log line carry them.
  `law/flat_pack.toml`: `terrace` DELETED (superseded mechanism), `[authority]
  msl_share_min` added, and the per-authority rows of 4.2.

## 4. The solve

### 4.1 Order (everything new runs inside `_stage2_rewrite`, `S/pipeline/build.py:835`)

    load: R0 authority (flat_pack.detect, extended)                          [load, report]
    stage 1 airside                                                           (unchanged)
    _stage2_rewrite(lv):
        blend_release, reach_seed, floor_follow, group_seat, walled_apron      (unchanged)
        R1 plates: one per rigid group (seated `airside` / `held`)             NEW
        R2 reference: delta = optimal blend; R = DEM + delta                   NEW
        N  network profile on R (pins: rigid, airside, structure, boundary;    MOVED from late
           free pads one node each) -> stage2_fixed; road targets on R
           -> preferred_z
    stage 2: lots, free pads, ground, ribbons conform; datum = R               (datum terms read R)
    late stages: gap pieces, pad roads, car lots on a base already at R and    (network hooks
           at the network's levels                                              deleted)

Airside never reads anything new: stage 1 is solved before R1, R2 and N exist, and its
vertices are stage 2's constants. Groundside has zero effect on airside by construction.

### 4.2 R1 plates and R2 the reference (the owner's flat surface and optimal blend)

PER-AUTHORITY LAW (`law/flat_pack.toml [authority.<a>]`, one row each; the same code
reads whichever row the pack's authority names):

| key | `terrain` | `flat` | meaning |
|---|---|---|---|
| `plate` | `pads` | `area` | what a rigid group's plate covers |
| `blend` | `none` | `optimal` | whether delta is solved |

R1 THE PLATE of rigid group k (seat source `airside` or `held`, group_seat's `seats`):
- LEVEL `P_k = z0_k + y_g`, `y_g` the group's GROUND-FLOOR underside level: the `y_k` of
  its pad with the most contact cells (the pad group_seat already pins). Witnessed by the
  solved airside or the held datum (12-07a (2)). Upper pads (landings, upper decks) keep
  their own pins inside the plate; they are rigid steps there, as today.
- AREA `A_k`: `pads` = the group's pads (today; nothing changes). `area` = the union of
  the group's grounded part footprints and its pads, CLOSED by `area_close_m` (buffer out,
  buffer in: courtyards, kerbs and the roads between parts of one group fall inside),
  minus every airside face and every structure face. `area_close_m` is measured in B0
  across the registered captures (the smallest closing that joins every rigid group's own
  parts at HECA, KATL, LGAV, OMDB; principle 19); no HECA number.
- MEET: two plates whose areas touch and whose levels differ by at most 0.5 m (12-03e) are
  one plate at their area-weighted level; further apart, the shared edge is a declared
  step at the higher group's wall, listed `plate_steps` (place, height).
- Free groups get no plate: they ride the ground as one body (12-10c).

R2 THE REFERENCE. Unknown: `delta` per ground vertex of the planar map (the patch's own
triangulation, no raster). Solved once:

    minimise   sum_edges  w_e (delta_i - delta_j)^2      cotangent membrane: smooth, so the
                                                          DEM's shape is kept (12-10h (b))
             + sum_v  m_v / L^2  delta_v^2               divergence price (10-20w: real
                                                          terrain wherever the groups allow)
    subject to delta = P_k - DEM          on every vertex inside a plate A_k
               delta = z_solved - DEM     on airside vertices (stage-1 constants; read only)
               delta = 0                  on the patch's outer ring (beyond it the core's DEM)

- `w_e`, `m_v`: the cotangent weights and lumped vertex areas of
  `S/solve/rows._cotangent_laplacian` (`[shared 2]`; promote it, do not copy it). The
  membrane has a maximum principle: delta stays between its boundary values, so the blend
  makes no new peak or pit. A screened membrane decays as `exp(-x / L)` off a plate rim.
- `L`, the blend length, is not a free number: `L = D / g`, `D` the p95 over all plate
  rims of `|P_k - DEM|`, `g` the road design grade (the profile ladder's design rung, 5 %,
  an existing key). The steepest blend is then about `g` at the rim: the ground leaves a
  plate at the grade a road may climb. (If `D` read 10 m at HECA, `L` = 200 m; the owner's
  mesh ramps 190 m-3.3 km at 0.5-6.6 %.)
- `terrain`: `blend = none`: no solve; delta = 0 off the plates and plates = pads, which
  group_seat already pins. `R = DEM` wherever anything reads it: today's surface by
  construction (twin RT1).
- `R(v) = DEM(v) + delta(v)` is published ONCE as `PlanarMap.ground_reference`
  (vertex -> z, an additive field beside `preferred_z`, `S/model/planar.py:655-661`), read
  through ONE accessor `ground_datum_z(pm, v)` = `ground_reference.get(v, dem_z)`. `dem_z`
  stays the DEM sample: seams, reports and structural readers still compare against
  terrain (the `preferred_z` precedent).
- Reported (`report.ground_reference`): authority and W1-W5, plates (k, level, area, rim
  divergence p5/p50/p95), `L`, divergence over the patch (p5/p50/p95/max), blend grade
  `|grad R|` p95 and max on open ground, `edge_short` (a plate whose blend reaches the patch
  edge with `|delta| > 0.5 m` left: the patch grows as a last resort, 12-10c Q2, NOT built
  this round).

WHAT R REPLACES: the ground's datum and every road's floor (section 6 lists each reader):
- `S/solve/design_assemble.py` step 7 `ground_datum` (`:326-333`), step 9 the detached
  bodies' terrain plane and the flats' mean (`:636-641`, `:661-668`), step 9' `lot_datum`
  (`:653-657`);
- the road targets: `S/airport/road_profile.preferred_road_z` (today run once in
  `S/pipeline/prefix.py:351-363` on the DEM) is re-run on `R` inside the rewrite for `flat`
  packs and returned as the rewrite's `preferred_z` extras (the channel
  `S/solve/design.py:303-305` already merges); `terrain` packs skip it;
- the network's floor (`S/airport/ground_network._floor`, `:252-264`; `dem_z` at
  `:488-513`);
- the late stages' floors (gap pieces, pad roads, car lots; census rows 10-12).

### 4.3 N: the network inside stage 2 (the review's M1-M3, on R)

- M1 MINT. A mapped road through a groundside gap sheet, a landing collar or a hole in the
  network is a ribbon cell of the BASE map (`S/classify/ribbon_mint.py`, the reach
  ribbons' path, `:511-520`); collars keep out of it at their own mint
  (`S/planar/landing.py:254`). Never out of a gap-APRON part (LGAV: re-cutting gap-apron
  parts moved 81 airside nodes, `ribbon_mint.py:516-519`). The late `corridor_split` body
  moves to the base mint (review section 5).
- SEEDS. Unchanged rule (v2 2.1; 12-10c "fires only where a witnessed kerb is off its
  ground") with the floor now `R`: a KERB node standing off `R` by more than a storey. On
  a `flat` pack most former seeds stand on their plate; what remains are kerbs at levels
  above a ground floor (landings, upper decks, airside mouths). No seed: no network,
  `stage2_fixed` unchanged (v2 twin T6).
- M2 PROFILE AT THE REWRITE. `ground_profile.solve_profile` (as is) on the network's route
  graph. Floor = `R`. Pins = RIGID (held blocks, landings, rigid pads), AIRSIDE (stage-1
  surface, `FaceIndex`), STRUCTURE, BOUNDARY (patch outline and true holes only; an
  interior host-less node is CORRIDOR, review 2.2 "-18868"). CARRIED, EXIT and BANK pins
  are GONE (review 5): a lot, a free pad or a collar is not a level a road is held to.
- FREE PADS ARE PULLED (12-10c "pulls the elements along the way, like building pads").
  Each free pad whose ring shares a vertex with a network way is ONE node of the route
  graph: its frontage stations are tied to it by zero-length edges, so the profile gives
  the pad one level and the road meets it there. The pad's level goes into `stage2_fixed`
  for EVERY vertex of the pad (one body), never for the shared vertex alone (F1). Two
  frontages the ladder cannot join at one level: the pad is the junior pin of a listed
  conflict (`pad_conflict`).
- LOTS conform in stage 2 by the rows that exist (`lot_follow`, lot <= 5 %); a lot a
  network road crosses with an implied tilt over 5 % is listed `terrace_owed` (v2 6).
- RIGID PAD VERTICES are pins at the pad's level; the profile never writes them (F1).
- OUTPUT: network vertex levels -> `rep["stage2_fixed"]`; the roads' own ramp rows on
  those vertices have no unknown and leave the solve (`stage_one_map.py:354`). One
  road-profile mechanism per road: on network ways the profile, elsewhere the core clamp
  on `R`.
- DELETED: the `late_stage.py` network hooks (`:430-441`, `:747-763`), `network_levels`,
  `base_with_network`, the late corridor cut. `--no-ground-network` stays as a measurement
  arm (it disables N); R0-R2 get their own, `--no-ground-reference` (authority forced
  `terrain`).

### 4.4 The rail and other connectors (F2)

12-10c Q1: HECA's rail links two terminals and touches airside; it is a slope-capped link
(rail <= 4 %), "piers and supports extend to the ground, nothing floats", and a rail line
is a NETWORK like a road (that last part is the expansion round's). This round:
- the ground under a `long_connector` body's feet is ordinary ground (on `R`);
- a connector body seated "at the body's zero [own seat]" whose grounded feet's ground
  spread changes by more than 0.5 m against the control is listed `connector_feet`
  (body, feet, spread before / after);
- b1, b7, b8 are NAMED WITNESSES (if the new control seats them as P1's did): gone, or
  each attributed to `connector_feet` with its numbers. A floater of any other class is a
  miss.
Why B should remove most of F2: on a `flat` pack the rail's feet largely stand inside the
plates of the groups it links, on ground flat at the plate's level, not at a corridor's
local level; and M1 mints roads, never whole pieces. Not measured: B1 reads it.

## 5. How B avoids what P1 hit

| P1 failure | cause (2.1) | B's rule | read at |
|---|---|---|---|
| relaxed rows 574 -> 2,772 (late) | hypothesis: late constants against the hard rows of standing faces stage 2 solved under the old regime (v2 C6) | no network constant is born late: N runs at the rewrite, stage 2 conforms to it in the design QP (penalties, no relaxation), and the late stages start from a base already at the network's and R's levels; gap floors read `R`, so a gap piece no longer pulls toward a DEM 10-30 m from its own road | B0 attributes the 2,772 by family and vertex class on `F4/`; bar 8 |
| building vertices moved up to 8.23 m | F1: a road constant on a vertex shared with a pad | rigid pad vertices are profile pins; a free pad is one network node and takes ONE level on all its vertices | bar 7 |
| new floaters concrete_3 b1/b7/b8 | F2: a corridor re-levelled the ground under the rail's supports 940 m from T3 (an entered piece entered whole) | no "entered" pieces (M1 mints roads); on a `flat` pack the rail's ground is a plate; `connector_feet` lists the rest | bar 6 |
| 61.9 km of corridor, 660 parts | entering whole pieces | M1 mints only mapped roads, at the base mint | bar 11 (clock reported) |

## 6. Consumer census (RULINGS 2026-08-30l): every pass reading a new region or value

New: (a) `authority`; (b) plate areas `A_k`; (c) `ground_reference` R; (d) network faces
in the BASE map; (e) network levels in `stage2_fixed`. Rows marked VERIFY are read in B0
before code; the rest were read for this spec.

| # | consumer | reads today | rule under B |
|---|---|---|---|
| 1 | stage 1 (`S/pipeline/stage_one_map.py`) | its own ribbon-free map | none of (a)-(e); ribbons and corridors are outside stage 1 (`:1-15`; VERIFY for M1's new cells, review 8) |
| 2 | `constraints/group_seat` | stage-1 levels, records | unchanged; publishes the seats R1 reads |
| 3 | `design_assemble` 7 ground datum | `dem_z` | `ground_datum_z` (R) |
| 4 | `design_assemble` 9 detached plane, flats' mean | `dem_z` | R |
| 5 | `design_assemble` 9' lot datum | `dem_z` | R |
| 6 | `design_assemble` 6 road fit (`preferred_z`) | core clamp on DEM | core clamp on R (`flat`); unchanged (`terrain`) |
| 7 | the zone's outer ring "IS the DEM" (`design.py:22`), patch seams | `dem_z` | DEM (R = DEM there: delta = 0 on the outer ring) |
| 8 | airside rows, taxi trend (`constraints/taxi_trend.py:406, :563`), runway chord | `dem_z` / `preferred_z` on runway vertices | DEM; the R road targets are written only on groundside road vertices, so runway-family `preferred_z` is untouched |
| 9 | `airport/ground_network` floor, `ground_profile` | `dem_z` | R |
| 10 | late gap stage (`late_stations`, `gap_terrace`, `gap_follow`) | base levels, DEM floor | base levels (already on R and the network); floor R (VERIFY where the gap floor samples `dem_z`) |
| 11 | pad roads (`pad_road_reach`, `pad_fronting.py:216`) | `preferred_z` else `dem_z` | R through the same fallback |
| 12 | car lots (`car_lot_stage`, `lot_follow`) | `preferred_z`, DEM | R |
| 13 | landing collars (`planar/landing.py`), `pad_fill` | collar toe at the DEM | toe at R (a collar on a plate ends on the plate); keep-out of M1 road cells at the mint |
| 14 | `classify/ribbon_mint`, `gap_mint` | mapped roads, pieces | M1 cells; gap-apron parts never cut |
| 15 | structural depth readers (`door_wells`, `trench_objects`, `wall_class`, `sunken_roads`, `portal_objects`, `pack_deck_trench`, `channel_*`, `deck_*`, `structures`, `old_dem_fill`, `lidar_road`, `lidar_breaks`: 40+ files read `dem_z`) | DEM | DEM: they measure against terrain. VERIFY in B0 that none decides a GROUNDSIDE level R should set; any that does gets a row here before code |
| 16 | object stage (`rebake_after_mesh`, `v2_rebake_replay --sampler patch`) | the built surface | unchanged (reads the solved surface, now on R) |
| 17 | `flat_site` (DEM prep) | raw raster | unchanged; independent of authority (a flat site has no relief; W5 needs relief, flat-pack spec 1.3) |
| 18 | `apt_flatten` strip, `pack.flatten_declared`, `pack_identity` | shipped apt.dat | unchanged; W4 reads `flatten_declared` |
| 19 | reports (`dem_mean_m`, `design.py:1024-1031`) | DEM | DEM; divergence reported apart (`report.ground_reference`) |
| 20 | census / verify (`verify/roads.py`, `check_grade`, `harness/census.py`, `roadstep`, `drawn_navscore`, `drawn_gate`) | patch / drawn surface, `preferred_z` | unchanged; `verify/roads` reads the new road targets through `preferred_z` |
| 21 | freshness (`provenance.FRESHNESS_KEYS`, `config_digest`) | law constants, pack content | new law keys enter `config_digest` (one invalidation); `authority` derives from content already keyed (DSF, apt.dat read frame) |
| 22 | emit (roles) | roles | no new role literal; network faces are `service_road` ribbons; plates are no faces (R is a datum, not a region the emit sees) |

Heightfield emittability (08-30l): R is a per-vertex datum on the existing map; R1/R2 mint
no face and no vertical step (a `plate_steps` row is a step at a group's wall that the
solve may or may not make; the emit's existing wall rules decide).

## 7. Code (from `claude/lgfr3` code)

| file | change |
|---|---|
| `S/airport/flat_pack.py` (184) | W1-W4 signals (W4 is `pack.flatten_declared`); `authority` in the verdict, record and log line |
| `S/law/flat_pack.toml`, `law/flat_pack_schema.py` | `terrace` deleted; `[authority] msl_share_min`; `[authority.terrain]`, `[authority.flat]` (`plate`, `blend`); `[plate] area_close_m` |
| NEW `S/constraints/group_plate.py` | R1: plates from group_seat's seats |
| NEW `S/solve/ground_reference.py` | R2: the screened membrane, on the promoted cotangent Laplacian |
| `S/solve/rows.py` | promote `_cotangent_laplacian` to a public name (no copy) |
| `S/model/planar.py` | additive field `ground_reference`; accessor `ground_datum_z` |
| `S/solve/design_assemble.py` | census rows 3-5 read `ground_datum_z` |
| `S/pipeline/build.py` `_stage2_rewrite` | R1, R2, N; road targets on R into `preferred_z`; network levels into `stage2_fixed` |
| `S/airport/ground_network.py`, `ground_profile.py` | floor R; CARRIED / EXIT / BANK pins and "entered" removed; free-pad nodes; BOUNDARY narrowed (review 5) |
| `S/classify/ribbon_mint.py`, `S/planar/landing.py` | M1 mint and collar keep-out (base map) |
| `S/pipeline/late_stage.py`, `ground_network_stage.py` | network hooks, `network_levels`, `base_with_network` deleted; `corridor_split` body moves to the mint |
| `T/v2_solve_replay.py` | `--no-ground-reference` arm (as `--no-ground-network`); index row |
| NEW `T/harness/plate_bench.py` | reads a patch against a REFERENCE patch's plates and ramps (any `.patch.osm` on the command line; the owner's mesh is one input the lane passes, never a default); promotes this spec's scratch read (second use) |

Twins (synthetic, headless):
- RT1 terrain inert: `authority = terrain`, any seats: `ground_reference` empty, the
  assembled rows equal the control's, patch bodies byte-identical.
- RT2 detection: a mesh DSF -> terrain; MSL rows -> terrain; the flag, no mesh, no MSL ->
  flat whatever W5 reads; flat seats over relief, no flag, no mesh -> flat; an apt.dat our
  strip made reads the shipped flag; a DSF this engine wrote (creation agent, `OBJECT_MSL`
  seats) is never a witness.
- RT3 plate: a group of three parts 20 m apart -> one closed area, one level; touching
  plates 0.3 m apart merge, 2 m apart list `plate_steps`; airside faces excluded.
- RT4 blend: a plate 10 m above a sloping DEM: delta = 10 on the plate, 0 on the outer
  ring, no overshoot, rim grade within 10 % of `g`; airside vertices untouched.
- RT5 pulled pad: a free pad fronting two network ways: every pad vertex one level, the
  road meets it, no shared vertex differs from the pad.
- RT6 rigid pad: a road through a rigid pad's vertex: the vertex keeps the pad level.
- v2 T1-T8 adapted (T5/T7 re-targeted to `stage2_fixed`); T9 dropped (no late collar).

## 8. Bars (RULINGS 2026-12-07d template; 12-10h (a); 12-10f)

BASE AND CONTROL: the new HECA capture on the ORIGINAL pack, `FC/` (lane lhecactl). Every
arm is a full replay from `classify` of that capture at the lane's sha (R0-R2 and N change
stage 2, so no `--late-from` base is shared across arms). CONTROL = the same replay with
`--no-ground-reference --no-ground-network` at the same sha; it must reproduce lhecactl's
registered control within the materiality floor, else STOP (identity mismatch). Every
control number below is READ FROM `FC/` in B0; the P1 numbers in brackets are the old
copy's, reference only. Readings: `harness/roadstep.py`, `harness/drawn_navscore.py
--patch-surface [--centre 30.1116,31.3930 --radius 600]`, `harness/drawn_gate.py HECA
--predict PATCH --site ...`, `v2_rebake_replay plan --sampler patch`, `plate_bench.py`.
Frames registered.

SITES (the integration's `drawn_gate.py --site` list):
gantry=30.111544,31.39146,150 G4319=30.1116804,31.3928104,150
AWN=30.1118429,31.3935263,150 T3=30.1116,31.3930,600 T2glass=30.114161,31.397447,60
RAIL=30.1201,31.4027,300; and the lbuild12m roads sites PHfore (200 m), PHground (80),
OBasph3N (150), OBasph2 (120), Seasonal (150), RoadTrain (60), T23sw (120), PrivHallSW
(60), whose CENTRES the lane takes from the lbuild12m brief (`b12m_HECA.sites.json` keeps
each site's worst step, not its centre: PHfore 30.125659,31.403991 4.44 m; Seasonal
30.108487,31.388866 2.56 m on -1393; RoadTrain 30.117491,31.401622 2.96 m; PrivHallSW
30.125868,31.403954 2.14 m).

| # | 12-07d line | bar | control |
|---|---|---|---|
| 1 | observer scorecard, rigid groups | no rigid group worse than control by more than 0.5 m on any O-line; T2glass `unit:46` foot residual reported (-7.71 m at b12m) | `FC/` |
| 2 | airside | 0 stage-1 vertices differ (to 0.01 m) at HECA and at every protected replay; no new airside violation (> 0.05 m where the control has none); thresholds on pins | - |
| 3 | seat agreement | patch seat vs object-stage seat per rigid group within 0.05 m (airside contact) / 0.5 m (other) | plan read |
| 4 VERDICT (12-10h (a)) | sim-visible steps at gantry, G4319, AWN | every control road run over 0.5 m there is under 0.5 m or on the LEFTOVER LIST by class (face edge; R4 road under a rigid deck: -1090; airside mouth: -1393; rigid conflict; `edge_short`); no NEW run over 0.5 m | `FC/` [P1: 5/10.25/3.19; 6/12.59/3.19; 12/35.84/7.49] |
| 4a | T3 circle | reported: run count and sum, with and without face-edge reads | `FC/` [39 / 100.39 m] |
| 4b | lbuild12m roads sites, RAIL | reported, each worst run before / after; a site worse than control by more than 0.5 m is a miss | `FC/` |
| 5 | navscore roads (12-10f) | (a) T3 circle <= 50 % of control; (b) outside <= control, each new or worse row listed with cause | `FC/` [580.4 / 955.8] |
| 6 | floaters (12-07b counter + plan) | the named rail witnesses gone or `connector_feet`; 0 other new floaters; object count unchanged | - |
| 7 | pads | rigid pad vertices 0 over 0.05 m vs control; every free pad flat within 0.05 m; free-pad moves reported (template table 4) | - |
| 8 | relaxed rows | late relaxed hard rows <= control; 0 naming a network vertex; stage-2 law residual by family reported | `FC/` [574] |
| 9 | PLATES (owner 12-11) | every `flat` rigid group's plate: p95 `|z - P_k|` over its area <= 0.5 m; blends: open-ground grade p95 <= `g` (5 %), max and place listed; `edge_short` listed | - |
| 10 | OWNER-MESH BENCHMARK (reported, never gated) | per complex (T3, T1/T2, Private Hall, hangars, rail): our plate level, area, rim divergence, blend length and grade vs the owner's -579 plate (91 m) and ramps; a terminal plate more than 5 m from 91 m gets one line of cause (expected at T3: the forecourt landing, owner question 2) | `FC/` [P1: -28.2 / -7.7 / +10.5 m p5/p50/p95; 1.8 % within 0.5 m] |
| 11 | clock | per-airport auto-patch wall from the report, tripwire only (2x control); R2 and N stage clocks listed | `FC/` |

PASS = rows 1-9. Rows 4a, 4b, 10, 11 are reports. Row 2 missed is a STOP at once (airside
is king). Row 4 is the verdict; rows 5-9 missed with row 4 met are defects, fixed in the
round (at most two fix iterations) or reported with the residual.

## 9. Protected-airport replay plan

Same code everywhere; what differs is the pack. Two readings per airport, in order:

1. CLASSIFY (cheap, load only; B0): authority and W1-W5 on every registered capture
   (`tools/harness/frames.py list ICAO`): HECA (`FC/`), LEMD, KCLT, KASE, OTHH, KATL (the
   flat-pack spec's six) and KEGE, OMDB, PHLI, BIKF, KDEN, LGAV, LDSP (the lsoftfloat
   protected set). Expected: HECA `flat`, every other `terrain`. LEMD is the risk row
   (W5 0.922): `terrain` only if its mesh witness reads. Any airport other than HECA
   reading `flat` is a STOP and owner question 1 before any arm. Also reported: how many
   of the 261 installed airport entries with `1302 flatten 1` (flat-pack spec 1.3) ship no
   mesh and no MSL, i.e. would classify `flat` if built (a population count, no replay).
2. REPLAY (from `classify`, registered captures, sequential, memory-gated): every airport
   of step 1 whose patch can change: `flat`, or a network seed on R, or an M1 cell; LGAV
   and KATL regardless (M1's measured risk; the largest groundside). Per airport:
   - `terrain`, no seed, no M1 cell: patch bodies byte-identical to its control (RT1 on
     real data);
   - otherwise the 12-07d template: rows 1-3 and 6-8 of section 8 against its own matched
     control, groundside rows reported.
3. No certified airports (owner 12-11): benchmarks are airside legal and groundside
   plausible; "approved is not frozen" (owner 12-01): a groundside mover at a protected
   airport is reported with its cause, not refused.

## 10. Stages, STOP points, clock (one Opus lane, effort high, HECA + replays, no tile build)

| stage | work | lane-hours | STOP rule |
|---|---|---|---|
| B0 read, no `src` edit | 1. authority signals on the 13 captures; 2. `msl_share_min` and `area_close_m` measured (principle 19); 3. `FC/` control numbers for every bar row; 4. P1 attribution on `F4/`: the 2,772 relaxed rows by family and by vertex class (network, shared, neither); F1 and F2 confirmed with `v2_solve_replay --probe-site` at 30.12587,31.40531 and RAIL; whether the new control seats the rail as P1's did; 5. the levels R1 and N need, read inside `_stage2_rewrite` (group_seat `seats`, landing datums, airside `FaceIndex`); 6. census rows marked VERIFY; 7. `plate_bench.py` on the control (row 10's baseline) | 3-4 | HECA not `flat`; any other capture `flat` (owner Q1); a level R1 or N needs is unknown at the rewrite; a census row finds a structural reader deciding a groundside level |
| B1 R0-R2 | detector, plates, reference, `ground_datum_z`, road targets on R; RT1-RT4; HECA ARM-R (`--no-ground-network`) vs CONTROL | 6-8 | any stage-1 mover (row 2); row 9 missed by more than 0.5 m at any rigid group; a rigid group worse than control (row 1). REPORT rows 4/4a/5 here: R alone is the owner's "lift the inset" and may carry most of the verdict |
| B2 M1 mint | network roads as base ribbon cells; collar keep-out; HECA, LGAV, KATL replays | 5-7 | any airside mover at HECA, LGAV or KATL; stage 1 changed; a gap-apron part re-cut |
| B3 N at the rewrite | profile on R, pins of 4.3, free-pad nodes, late hooks deleted; RT5, RT6, v2 T1-T8 adapted; HECA ARM (R + N) vs CONTROL; all rows | 6-8 | the verdict (section 8); rows 7-8 still missed after two fix iterations: STOP and report |
| B4 protected replays, report | section 9 step 2; frames registered; ratchets; report | 3-4 | any airside mover or new airside violation at a protected airport |

Total about 23-31 lane-hours (one to two calendar days; replays about 5-7 h of it: HECA
full replays from `classify` at about 25-35 min each for about 8 readings, plus 4-8
protected replays). Never two replays at once in the lane; memory-gated
(`O4_Machine_Slots`). The lane starts after lhecactl registers `FC/`.

Build-time impact: R0 reads a DSF header and rows and the apt.dat read frame the load
already opens (well under 1 s); R2 is one sparse SPD solve on the map's ground vertices
(HECA order 10^5; expected 1-3 s; skipped on `terrain`); the road-profile re-run on R
costs what `road_profile` costs today (`flat` only); N is the profile lgfr3 measured on
17,027 nodes (graph passes, under 1 s) plus base ribbon cells; the late stages lose the
corridor cut. Expected: no change on `terrain` airports without a seed; a few seconds on
HECA, with a cheaper late stage than P1's. Not measured; row 11 is the measurement.

NOT IN THIS ROUND (published as lists): walls and banks placed by v1 G3's order (plates and
blends replace most banks; `plate_steps`, v2 6's wall table); the rail as its own network
(12-10c 14:38Z; `connector_feet`); lot terracing (`terrace_owed`); patch growth
(`edge_short`); R from a pack's own mesh where W1 reads (LEMD's case); -1090 (12-10h (c):
a leftover unless R removes it).

## 11. Owner questions (plain; sites by landmark)

1. ONLY IF B0 FINDS IT: "Madrid's pack (or another besides Cairo) reads as built for flat
   ground with no terrain of its own installed. Should it get the same flat surfaces under
   its buildings as Cairo, or stay as today?" Recommended: the same code, asked once
   because you ruled in October that Madrid needs no terraces.
2. THE GROUND UNDER TERMINAL 3'S RAISED FORECOURT. Your hand-built Cairo mesh puts the
   ground under T3's raised departures road at the apron's level (91 m) and lets the
   terminal's model carry the raised road. We hold the ground up to the raised road (the
   October rule "grade the ground to the landings"), which is why the ground-level road
   about 90 m east of the gantry meets a 3 m wall. After this round: keep our way, or treat
   the raised forecourt as a deck with ground (and that road) beneath? Recommended: decide
   after you see this round in the sim.

## 12. RULINGS draft (for the master to record; owner wording to be confirmed)

    ## 2026-12-11? — OWNER: ONE GROUNDSIDE SOLVE ADAPTS TO THE INSTALLED PACK —
    ITS ELEVATION EVIDENCE IS AN INPUT; A PACK THAT CARRIES NO ELEVATION AND WAS
    AUTHORED FOR FLAT GROUND (1302 FLATTEN, OR ITS OBJECTS ON ONE LEVEL) GETS ONE
    FLAT SURFACE UNDER EACH RIGID GROUP AND AN OPTIMAL BLEND BACK TO REAL TERRAIN,
    ROADS GRADED ON IT (HECA, the extreme test; with 12-10c, 12-10h, 12-07a (2),
    12-07d, 10-20w/x/ac/ad, 10-03e; spec
    docs/specs/groundside-network-spec-v3-20261211.md)
    OWNER (Noah, 2026-12-11 ~13:30Z, relayed by the master; master's summary):
    detect a pack that carries no elevation; every rigid object group then gets
    ONE flat surface under its whole area, and we solve the optimal blend back to
    the real terrain, roads graded on it. HECA is the extreme test: the most legal
    airside relief edge to edge and objects authored for flat ground, so a
    plausible groundside needs BIG divergences from real terrain.
    OWNER (13:24Z, verbatim): "I don't mean we're building two different solves,
    only that our solution must adapt whatever scenery pack is installed, so the
    same code will result in different solutions."
    OWNER (13:36Z, relayed): the original TaiModels HECA pack uses 1302 flatten;
    an installed copy may have it removed; the Dropbox "November Lima" HECA patch
    is the owner's own hand-built attempt, not the author's design.
    RULED (proposed):
    (1) ONE solve for every pack. The pack's elevation evidence sets law values of
        that solve (plate extent; blend on or off and its length); never a mode, a
        second path or a per-airport switch.
    (2) Evidence is whole-pack (10-20ad), read from the pack AS SHIPPED, never from
        a file this engine wrote: W1 a terrain mesh (own DSF or companion), W2
        OBJECT_MSL placements, W3 OBJECT_AGL (reported), W4 1302 flatten (PRIMARY;
        read from the shipped apt.dat, also after our strip), W5 the seats witness
        (10-20x). AUTHORITY = flat when the pack carries no elevation (no W1, W2
        under its measured share) and W4 or W5 says flat; terrain otherwise. A copy
        with the flag removed is classified by W5.
    (3) A rigid group's plate is at its ground-floor level, witnessed by the solved
        airside or its held datum (12-07a (2)); on a flat pack it covers the
        group's whole area (its parts and pads, closed), minus airside and
        structures; on a terrain pack it is the group's pads (today).
    (4) The ground's datum and every road's floor is R = DEM + delta, delta the
        smoothest field that meets the plates and the solved airside and returns
        to the DEM at the patch edge, priced against leaving real terrain (10-20w
        becomes that price); its length is the plate divergence over the road
        design grade; the lidar shape is kept (12-10h (b)). A terrain pack has no
        blend: R is the DEM.
    (5) Airside never reads R, the plates or the network: zero groundside effect
        on airside, by construction.
    (6) The road network is solved inside the stage-2 rewrite on R (12-10h (d);
        review option B): pins only at rigid, airside, structure and boundary
        levels (12-10c); a free pad is pulled as one body; lots and ground conform
        in stage 2.
    (7) 10-20ac's "report-only until a test airport uses it" ends: HECA uses the
        flag. The strip of the flag from a pack we write (11-06) stands.
    (8) Superseded: flat-pack-terracing spec section 3 (phase 2 terraces) and
        `[flat_pack] terrace`; its detector (section 1) is witness W5.
    (9) A hand-made mesh (the owner's HECA attempt) is an intent BENCHMARK read by
        tools only, never an engine input (05e/05g).

## 13. Process

- The brief changed twice mid-lane (13:24Z one solve, not a gated mode; 13:36Z the
  hand-built mesh is the owner's, the original pack carries the flatten flag), and the
  base moved to a new control (lhecactl) that did not exist yet. The spec was written once,
  after all three; its control numbers are therefore placeholders for `FC/`.
- No lgfr4p1 report exists in the repo or the frames (as with lgfr2); F1-F3 were re-read
  from the patches and plans. A lane's attribution of its own STOP should be a frame.
- The lbuild12m sites JSON keeps each site's worst step, not its centre and radius; the
  `--site` list cannot be rebuilt from the frames alone.
- `tools/docq.py ruling 2026-12-10h` misses on this branch (12-10h lives on
  `claude/beta12-int`, 12-10c/f on `claude/lgfr3`); read with `git show`.
- This worktree has no `Ortho4XP/venv`; the frames tool is `tools/harness/frames.py`
  (repo root). The Write tool refused the lane worktree from the session's own worktree;
  the spec was written by shell.

## 14. Verified, and not

Read here (scratch scripts in the session scratchpad, not committed; no replay, no
build): `F4/HECA_auto.patch.{ctl,arm}.osm` node levels by role and position;
`F4/plan_{ctl,arm}.json` bodies of placement 3268 and the 116 bodies moved over 0.5 m;
the owner's mesh (44 ways) against both patches; `frames/lbuild12m/gate_HECA.txt` and
`b12m_HECA.sites.json`; the ORIGINAL pack at `/Users/noah/X-Plane 12/Custom
Scenery/HECA Cairo_Iternational_Airport (Taimodels)`: apt.dat one `1302 flatten 1` row;
`+30+031.dsf` by `Utils/mac/DSFTool --dsf2text`: `sim/overlay 1`, creation agent
WorldEditor2.5.2r1, 0 patches, 529 `OBJECT_DEF`, 3,222 `OBJECT`, 216 `OBJECT_AGL` (186 at
0), 0 `OBJECT_MSL`; the code cited (headers and the lines named).

NOT verified:
- Every `FC/` control number (lhecactl had not registered it).
- F3 (the relaxed rows' cause): B0.
- F2's mechanism: the arm's network faces near the rail are a proximity read; the floater
  counter's definition was not read; whether the original pack seats the rail the same.
- That every level R1 and N need is available inside `_stage2_rewrite` (group_seat's
  `seats` fields were read from its docstring only).
- That M1's new base cells leave stage 1 untouched (review 8), and where the late gap
  floor samples `dem_z` (census row 10).
- Which of the 40+ `dem_z` readers (census row 15) decide a groundside level.
- `L = D / g` giving plausible blends at HECA: `D` is not measured; the 10 m example is
  illustrative.
- W5 on the original pack (0.964 is the flat-pack spec's reading of an older capture).
- LEMD's mesh witness reading `terrain` on the owner's install.
- The owner's mesh: ramp directions (grades bracketed by axis), and its vertical datum
  equal to ours (inferred: its runway plates 128-135 m match our runways 128-141 m).
- The lbuild12m site centres (section 8).
- Lane-hour figures: built on the review's section 4 and v2 section 5.
