# Relative heights inside an object group — architecture review and spec (2026-12-17)

Fable scout, read-only, under `TWO-ROUND-CAP-REVIEW` (two Opus misses on one objective: lanes
`lkphxlvl` a860aa968 and `lgroupcontact` 4c7fd83ce; RULINGS 2026-12-07a (8) → architecture review,
then the owner). Base: `origin/claude/project-thread-bail0q` 0ca3852b0. Law read: RULINGS 12-13a,
12-13d, 12-14c, 12-07d, 12-15g, and the DRAFT 2026-12-17a (branch `claude/lgroupcontact` 7b9b2ab4b,
not landed). Nothing here is implemented. No build was run; every number below is a probe on existing
captures or on the pack's raw files (probe scripts listed in §9).

The SkyTrain / guideway recognition is a separate review and is not designed here.

## 0. Answer in five lines

1. **A group is a rigid assembly of BLOCKS.** Inside a block every height comes from the pack's files
   alone (same anchor point, MSL rows, a proven 3D floor seam): no DEM, exact on every DEM source.
2. **Between two touching blocks the step is one of the models' own floor levels**; the ground only
   CHOOSES which level (the KATL #2436 tie-break, generalised from "the reference's two levels" to
   "two touching blocks"), read as each block's ground fit under its own ground cells, never one
   anchor point. No clear choice → step 0 (today's 12-13d flat frame) and the pair is listed.
3. **The frame is computed once in the patch build** from files + source DEM, stored in the plan, and
   applied unchanged by the object stage; nothing reads the installed mesh (no chicken-and-egg).
   After that the group moves by ONE displacement: locked, as the owner asked.
4. **Rows and maps read one function.** Today rows are written flat and per-cluster water/underside
   maps stand at DEM-drawn heights (§5); both must read the same per-family offset.
5. **The apron adapts to the group's pads within grade law** (owner 15:09Z); a block spanning a
   sloping apron may need more than the 0.5 m pavement-move bar at its ends — owner call O2.

## 1. What X-Plane (and MSFS) do with an AGL object — and what "locked" can mean

A DSF `OBJECT` row (and an MSFS scenery object with `altitudeIsAgl`) has no height of its own: the
sim stands its `y = 0` on ITS terrain at the row's anchor point. Two AGL rows on different anchor
points are therefore related only through the author's terrain at those two points. The pack's files
carry that terrain only in these forms:

| evidence | what it fixes | DEM-free? | where measured |
|---|---|---|---|
| E1 rows on one anchor point (an anchor family, the partition's `Unit`) | exact | yes | `group_frame.py:9-12` |
| E2 MSL rows (`OBJECT_MSL`; msfs2xp writes rows inside a flatten/ribbon core at MSL) | exact to each other | yes | KPHX: 238 of 11,856 placement rows MSL; 46 groups mix MSL and AGL (`lkphxlvl/s/steps.txt`) |
| E3 apt.dat `1302 flatten 1` (X-Plane packs) | the author's ground was one plane: AGL rows differ only by their own AGL | yes | NOT measured: the engine strips the row (`auto_patch/adjust_stage.py:33`); the lane's census must count which packs carried it |
| E4 a 3D floor seam: horizontal faces of two models coplanar and edge-adjacent | exact, where it is unambiguous | yes | §2.2 |
| E5 the author's shipped ground (MSFS `msfs_terrain.geojson`; an X-Plane pack's own terrain model) | differences of the author's ground at two anchors | yes, but see §2.4 | §2.4 |
| E6 level coincidence: one block's ground line or floor equals a floor of the block it touches | a short candidate list, not a value | the list yes, the choice no | §2.3 |
| E7 our ground under the block | one number per block | no | §3 |

So the correct model is **"AGL = on its own ground, no relative claim" with rigidity where the files
prove it** (option A with proven locks). It is what the sims do, and it is the only model that is
right for both failing cases: the flat frame (12-13d (1)) is wrong at KPHX T4 because the MSFS author
stood the concourses on an apron and the central buildings in a road trench; DEM-drawn per family is
wrong because one anchor point is not the building's ground (§2.1).

**What that means for "locked together"** (owner 13:58Z): the pack does not contain a relative
height for two AGL families that no E1–E5 evidence joins. The engine has to DECIDE it once (E6 + E7)
and then FREEZE it: from that moment the group is one rigid unit with one displacement, on both
sides of a tile edge, in the patch and in the object stage. "Locked" is a property of what we write,
not something we can read from the files for every pair. This is owner call O1.

## 2. Measurements

Pack: `/Users/noah/X-Plane 12/Custom Scenery/KPHX fork test` (msfs2xp 1.2.2). Capture:
`frames/lkphxlvl/cap/KPHX.pkl`. Rasters: production = the capture's `airport.dem` (baked lidar
inset); raw = `Elevation_data/+30-120/N33W112_airport_insets/KPHX_usgs3dep.tif`; base =
`N33W112.hgt` (1 arc-second).

### 2.1 One anchor point is not the building's ground (why "DEM-drawn" was refuted)

Ground at the anchor, and the median under the model's own ground faces (horizontal faces with
y in [-0.3, 0.6], 2 m lattice), production / raw 3DEP / base hgt:

| family | anchor prod | anchor 3DEP | anchor hgt | own-ground median prod (p10..p90) |
|---|---|---|---|---|
| T4CenterEast | 340.23 | 340.32 | 339.74 | 340.78 (340.28..343.88) |
| T4CenterWest | 339.37 | 339.58 | 342.00 | 339.97 (338.76..341.92) |
| T4LandsideTermNorth | 341.75 | 341.71 | 342.00 | 341.83 (340.72..344.69) |
| T4LandsideTermSouth | 343.72 | 343.71 | 342.01 | 343.23 (340.46..344.93) |
| T4MainGarage | 342.89 | 342.86 | 342.21 | 340.63 (339.85..341.75), 54 samples |
| TERMINALPIER A1 / A2 / B1 / B2 | 344.87 / 345.43 / 345.80 / 346.31 | 344.86 / 345.43 / 345.75 / 346.34 | 342.00 / 343.00 / 343.00 / 341.87 | 344.78 / 345.34 / 345.74 / 346.10 |
| TERMINALPIER C1 / C2 / D1 / D2 | 345.90 / 346.17 / 345.34 / 343.65 | 345.93 / 346.27 / 345.31 / 343.67 | 340.68 / 338.02 / 342.00 / 342.00 | 345.67 / 345.91 / 345.14 / 343.50 |

- Central and landside are ONE structure (§2.2: seam 0.00/+0.25) yet their anchors read 339.37 to
  343.72: **4.35 m apart**. Per-family DEM placement breaks their floors by that much.
- The piers do NOT share a height on our ground: 343.65 (D2) to 346.31 (B2), **2.66 m**; the north
  row A1→B2 rises 1.44 m over about 690 m (0.2 %).

### 2.2 3D floor seams (E4) — where they work and where they do not

Probe `seam3d.py`: horizontal faces (|ny| > 0.97) of each placed model sampled at 0.5 m; for a
plan-near pair, the offsets at which faces are coplanar within 0.75 m in plan; EDGE = samples of A
with no face of B within 0.3 m in plan (meets at an edge, not stacked).

| pair | EDGE modes (offset: samples) | reading |
|---|---|---|
| CorridorEndCap ↔ pier A1 | +0.00: 207, -4.25: 126 | locked at 0.00 |
| CorridorIntersection ↔ pier B1 / A2 | +0.00: 182, -4.25: 103 / +0.00: 182, -4.25: 102 | locked at 0.00 |
| C1 / C2 / A1 / A2 / B2 interior ↔ its pier (vertex registration, `reg.py`, 3 cm) | 0.00: 61 % / 40 % / 38 % / 17 % / 28 %, top mode in each | locked at 0.00 (anchors differ: C2 interior and pier C2 are 12 m apart) |
| B1 interior ↔ pier B1 (`reg.py`) | +1.70: 20 %, 0.00: 14 % | NOT clean |
| CenterWest ↔ LandsideNorth | +0.25: 593, +0.00: 228 | one origin (0.25 = slab thickness in the pooled faces) |
| CenterEast ↔ LandsideNorth | +0.25: 657, -5.50: 130 | one origin |
| LandsideNorth ↔ LandsideSouth | +0.00: 32 (only mode) | one origin, thin |
| Corridor* ↔ Landside* | +5.00, +6.25, +9.25, +10.50, +5.75, near-equal | NO reading: every corridor face is matching the landside model's 32,465 m² ground sheet at y = 0 (stacked) |
| CenterWest ↔ Corridor* | -6.00, -4.75, -9.00, -10.25, near-equal | NO reading |
| CenterEast ↔ pier C2 | -5.00: 41, -5.25: 35, -5.50: 31 | NO reading |
| ElevatedWalkway ↔ pier B2 | +14.50: 30, +7.75: 30 | NO reading (tie) |

Lane lgroupcontact's plan-contact votes read the interior ↔ pier pairs as +4.25 / +7.50 (RULINGS
draft 12-17a); the 3D coplanar test reads the same pairs 0.00. **A 3D seam is a valid lock where one
mode dominates; it never yields the concourse ↔ central step** (they do not meet floor to floor;
stacked sheets dominate). A reader that must return a value for every touching pair will fail a
third time. The seam is accepted only on dominance and otherwise returns "no reading".

### 2.3 The floor levels of the models (E6)

Horizontal face area per 0.25 m of y (`floors.py`, up and down faces pooled):

- T4CenterEast / West: 0.25 (10,440 / 15,556 m²), 5.75 (4,082 / 2,318), 6.75 (4,781 / 4,523).
- T4LandsideTermNorth / South: 0.00 (32,506 / 32,465), 5.75, 6.50, 6.75, 10.75, 16.00.
- TaxiwayBridge A/B/C: deck 4.50 (underside) and 5.75 (top).
- Concourse interiors: 4.25 (floor), 7.50; piers: ground skirt 0.25, 3.00, 9.75.
- Corridors: 5.00 (underside), 5.75 (floor), 10.50 (roof); CorridorAngle 4.00..5.50 in steps (a ramp
  from the corridor's 5.75 down to the concourse's 4.25: the corridors and concourses share an origin).

The author's design is readable: road level = 0, the taxiway bridge deck and the central second
slab = 5.75 above road, the concourses stand on the apron = that level. This is the owner's 15:09Z
statement. On our ground the concourse fits less the central fits are (§2.1) **+4.8 to +5.9**
(prod), so 5.75 / 6.5 is the level the ground points at and 0 is not.

### 2.4 The author's shipped ground (E5) — a hint that already arrives as MSL rows

`msfs_terrain.geojson`: 49 flatten, 56 ribbon, 3 heightmap (heightmaps are skipped: footprint
unconfirmed, `authored_ground.py:157-159`). At T4: road plates 337.50–337.59 at both ends and a
337.55 heightmap by CenterWest; apron ribbons 343.23. 343.2 − 337.5 = **5.7**: the same step.
But: no T4 pier, interior, central or landside anchor lies in a feature core (all `authored z = nan`
in probe `ag.py`), three south corridors read 339.89 from a 6 m × 90 m "ribbon" whose orientation is
doubtful, and authored ground is disabled after two misses (`authored_ground.py:82-85`, owner
2026-12-17T05:31Z). Where the converter did prove a core it already wrote the row at MSL: the whole
north corridor row is MSL 343.18–343.21 (probe `ag.py`), which is E2. **Recommendation: do not
re-enable authored ground for this; take what it proved through the MSL rows.** Owner call O4.

## 3. DEM dependence (owner 14:32Z)

| quantity | production | raw 3DEP 1 m | base .hgt 1″ |
|---|---|---|---|
| inside a block (E1, E2, E4) | exact | exact | exact |
| anchor reads, T4 families (§2.1) | — | within 0.22 m of production at every T4 anchor in §2.1 (largest: CenterWest +0.21); T4CenterDetail1 −0.47 | −8.15 (pier C2) to +2.63 (CenterWest) |
| concourse − central, north-west (A1 − CenterWest, anchors) | +5.50 | +5.28 | 0.00 |
| concourse − central, south-east (C2 − CenterEast, anchors) | +5.94 | +5.95 | −1.72 |
| level chosen by §4.3 between {0, second level} | second level | second level | 0 (flat) |
| whole-group placement z0 (`stability_kphx399.txt`) | 341.72 | 341.66 (−0.06) | 341.80 (+0.08) |

- **DEM-independent:** everything inside a block; the VALUE of every inter-block step (it is a
  model level, never a raster number).
- **DEM-dependent, bounded:** WHICH level is chosen. Production and raw 3DEP choose the same level
  with about 3 m of margin, so the relative heights are identical on both. A raster that does not
  contain the 6 m road trench at all (1″ SRTM here reads 342.00 flat) chooses 0: the result is
  today's flat frame, which is consistent with the terrain that raster builds (no trench exists to
  stand the central building in). It cannot be otherwise without E5.
- **DEM-dependent, by design:** the one displacement of the group (owner: "the DEM once per group").

## 4. The architecture

### 4.1 Blocks (DEM-free)

`blocks(group) -> {unit: block id}, {unit: offset within its block}`:
1. every anchor family is a node; its rows are exact (E1);
2. MSL families join one block, offsets = their MSL differences (E2);
3. two touching families join when the 3D seam reading has ONE dominant mode (E4). Law keys (one
   number per idea, in the law table, measured by the lane in S1 across the registered captures,
   12-07d principle 19): `seam_min_samples`, `seam_dominance` (top EDGE mode ÷ runner-up; the
   KPHX locks above are 1.6–1.8, the non-readings ≤ 1.3), bin = `underside_levels.LEVEL_DZ` 0.25;
4. E3 where recorded: a pack whose apt.dat carried the flatten row is one block per group.

No DEM is read. Unit test: the block map of a group is identical with `p_of` stubbed to zeros
(the proof lane lkphxlvl's `stability.py` already uses for the flat frame).

### 4.2 Each block's ground (the only DEM read besides the group's displacement)

`G(block)` = robust fit of the ground under the block's own ground-line cells (the cells of its
lowest level, the existing water/underside maps), NOT the anchor point. Where the block has airside
contacts (12-07d principle 6, 12-15g) `G` is the airside design surface at those contacts — the
engine's own lawful apron, so "the concourses are on the apron" holds by construction on every DEM.
Elsewhere it is the source DEM the patch build already holds (`airport.dem`). Never the installed mesh.

### 4.3 The step between touching blocks (the generalised tie-break)

Along a spanning tree from the reference block (the block holding most part area; `_reference_part`
today), for child block B touching parent A:
- candidates `C = {0} ∪ {level of A − ground line of B} ∪ {ground line of A − level of B}`, levels =
  the underside reader's levels of at least the minimum floor area (12-07d principle 7), ground line
  = the block's lowest level;
- `want = G(B) − G(A)`; choose the candidate nearest `want` **only if** it beats the runner-up by
  `step_margin_m` (law key; KATL's three recorded choices have margins 15.00, 15.00, 2.17 —
  `lkphxlvl/s/steps.txt` — propose 1.0); otherwise step 0 and the pair is LISTED in the build log;
- the step is never a vote count and never a raster value.

KATL #2436 is the special case "A = the reference with a floor zero D, C = {0, D}" and must return
the same three choices (15, 15, 0). KPHX T4: C = {0, second level}, want +4.8..+5.9 → second level.

### 4.4 Freeze, seat, pads, apron

- `family_offset(unit) = step path to the reference block + offset within its block`. Stored in the
  rebake plan with the group; the object stage applies it and reads nothing else.
- The group then seats by ONE displacement exactly as today (12-07d principle 6 first: airside
  contacts seat it). Pads follow the undersides per level (12-15b, 12-17a draft), so the block steps
  become the pad's levels and a block lower than our ground is cut within the one-storey rule
  (12-07d principle 10): at KPHX the central block's road level lands about 0.3–1.9 m (second level read as 5.75 or 6.5) below the 340.0–340.8
  road ground when the concourses sit on the apron — groundside, inside the rule.
- **Airside is king:** the airside solve is never pulled by a groundside block. A group's airside
  contacts enter the airside solve together (12-07d principle 1); the apron blends to the pad edge
  within grade law. A rigid block on a sloping apron costs apron movement at its ends: KPHX north
  row, flat in the pack (MSL corridors 343.18–343.21), stands on apron 344.78..346.10 → about
  **±0.66 m** at the two ends if the whole row is one block. That is over the 0.5 m bar of 12-05c.
  Owner call O2. Thresholds stay on their pins; no new airside violation (12-07a (1)).

### 4.5 Why this will not be a third miss

Both misses asked one reader for a height for EVERY family pair (DEM-drawn + snap; contact votes).
This design lets every reader say "no reading" and falls back to the frame that is in production
today, so outside the pairs that pass dominance/margin nothing moves. The lane measures first (S1)
and stops if KPHX does not produce the three expected blocks and the second-level choice.

## 5. The inconsistent frames (rows flat, maps DEM-drawn) — a defect on its own

- Rows: `group_record.py:520` → `group_frame.flat_lifts` (`group_frame.py:142-177`): every AGL
  family at offset 0 on the group's one datum.
- Water / underside / contact cells: `underside_levels._shift` (`underside_levels.py:136-144`)
  moves a map by `w.zero − P_ref`, and `w.zero` is the map's own reference family's `P` = the DEM
  at ITS anchor (`unit_underside._framed_water`, `unit_underside.py:313-325`,
  `zero = _gf.reference(qs, …)`).
- So a single-family cluster inside a several-family group has its cells at `P_cluster − P_ref`
  (KPHX g399, P_ref 342.89: piers +0.8..+3.4, central −2.7..−3.5) while its rows are written at 0.
  Levels and pads are derived from the cells; the objects are written off them by that amount.

Fix: ONE function, `group_frame.family_offset`, read by both: `_shift` returns
`family_offset(map's family) − (in-map lift already applied)` instead of `w.zero − P_ref`, and
`flat_lifts` adds the same offset. Acceptance: for every family of every group,
|row origin − its map's zero| ≤ 0.01 m (a counter in `stats["frames"]`, `group_record.py:772-791`).
This lands FIRST and alone (S2 below), with offsets = today's flat frame, because it is a bug at any
architecture; its movers are reported by the 12-07d template.

**Consumer census (RULINGS 2026-08-30l) — the lane's step 0, one table before any edit.** Readers
found in this review: `group_record.build` (`lifts`, `refs`, `contacts`, `water`, `base`,
`over_pack`; lines 511-545), `underside_levels._shift` / `group_contacts` / `_water_cells`,
`unit_underside._framed_water`, `group_record._frames` (line 772), `author_ground` via
`reference_lift`, `placement_plan.py:1836-1840` (row write, `unbaked_zero_y`), the object stage's
plan reader. Not verified complete: grep keys `flat_lifts|reference_lift|pid_p|references\(|\.zero\b|P_ref`.

## 6. Bar (12-07d template; replay evidence, integration builds once per touched airport)

1. KPHX T4 (sites of `lkphxlvl/run.sh`: T4W, T4E, PIER, LAND, BRA, BRB, BRC): blocks = north
   concourse row, south concourse row, central (CenterEast/West + both Landside); the concourse
   ground line stands at the central block's second level (|Δ| ≤ 0.05 m in the frame, it is a snap);
   concourse ground line to drawn apron ≤ 0.05 m at airside contacts; central road level to drawn
   ground ≤ 0.5 m or cut within one storey and listed.
2. Frame agreement (§5): 0 families over 0.01 m, every airport of the round.
3. KATL #2436: the three step choices unchanged (15, 15, 0); wall and terminal E rows within 0.05 m
   of the control (`frames/lkphxlvl/rep/B_KATL`).
4. OMDB, LGAV, HECA, KMCI, CYYZ, KLAX, KSEA: scorecard per rigid group, none worse than control by
   more than the visibility bar; the count of families whose offset changed is REPORTED per airport
   with the evidence class that moved each (E2 / E4 / step). Controls: `lgroupcontact/rep/B_OMDB`
   (census airside 900 / groundside 5110), `lkphxlvl/rep/B_LGAV`. HECA has NO control on 0ca3852b0
   (replay crashes, `connected_pavement.py:244` KeyError 22833) — needs the fresh-capture fix first
   or a capture on the lane's base. KMCI, CYYZ, KLAX, KSEA have no capture in `lkphxlvl/cap`; use
   `tools/harness/frames.py list ICAO` or capture.
5. Airside movers ≤ 0.5 m (or the O2 allowance), no new airside violation, thresholds on pins;
   seat agreement patch vs object stage per group 0.05 m (airside contact) / 0.5 m; groundside rows
   in their own table; object-count counter (12-07b).
6. Unit tests: blocks are DEM-free (stubbed `p_of`); step with margin under the key → 0 and listed;
   KATL-shaped synthetic returns the old tie-break; a stacked-sheet pair returns "no reading".

## 7. Lane plan (one Opus lane, high effort; REUSE FIRST; no closing tile build)

| step | work | stop rule | wall clock |
|---|---|---|---|
| S0 | consumer census table (§5); promote the probes of §9 into ONE `tools/` probe with its INDEX row | — | 1.5 h |
| S1 | MEASURE ONLY: block map and step candidates/margins for KPHX g399, KATL g124446, and every several-family group of OMDB/LGAV; set the three law numbers from that table | KPHX does not give the three blocks, or the T4 step margin < 1.0 m, or KATL's choices change → STOP and report; do not tune | 2.5 h |
| S2 | §5 frame fix alone (offset = today's flat frame), test, replays KPHX/KATL/OMDB/LGAV in parallel | any group worse than control beyond the bar → report | 3 h |
| S3 | `blocks`, `G(block)`, step with margin, `family_offset` in the plan; tests of §6.6 | — | 4 h |
| S4 | replays at all captures in parallel (memory-admitted, up to 4), scorecards, mover tables, name `drawn_gate.py --site`s | — | 2 h |

About 13 h wall for one lane; S2 can land on its own after 4.5 h. Integration: one build each of
KPHX and KATL (+ any airport whose offsets changed). Estimated +450 / −80 lines; new public symbols
`group_frame.blocks`, `group_frame.family_offset` (extending the `[shared]` module; the refuted
`contact_offsets` of `lgroupcontact/s/refuted_contact_offsets.patch` is not revived). The seam
reader needs the per-cluster triangles `unit_underside._framed_water` already holds (`got`); whether
it is a new file in `airport/` is the master's call (RULINGS 2026-12-16d). Build-time impact: the
seam test is a KD-tree over horizontal-face samples of touching families only; the probe took
seconds for T4's 80 placements — to be stated against the 60 s per-airport budget from S1's clock.
Never raise the lane cap; delete scratch builds when reporting.

## 8. Owner calls (each with a recommendation)

- **O1 — what "locked" means where the files give no relative height.** The pack fixes relative
  heights only inside a block. Between blocks we choose a floor level once (ground decides which)
  and freeze it. *Recommend: yes.* The alternative (one flat datum, 12-13d (1)) is what buried the
  T4 concourses; per-family ground is what broke KATL's wall.
- **O2 — apron movement next to a rigid block.** KPHX north concourse row is flat in the pack and
  our apron rises 1.3 m along it: about ±0.66 m at the ends. (a) allow up to 1.0 m of apron
  movement next to a group pad when grade law holds and no new airside violation results; (b) keep
  0.5 m and split the block at a corridor joint, accepting a floor step of up to 0.5 m there.
  *Recommend (a)*: it matches 15:09Z and keeps floors continuous; (b) is the fallback when (a) would
  need more than 1.0 m.
- **O3 — a DEM that does not contain the step** (1″ SRTM at KPHX): the result is the flat frame.
  *Recommend: accept and list it in the build log*; the terrain built from that DEM has no trench
  either.
- **O4 — MSFS authored ground as a height hint.** *Recommend: stay disabled*; use only the MSL rows
  the converter already wrote. Revisit with the better export.
- **O5 — the draft ruling 2026-12-17a** says "the DEM once per group". This design reads the ground
  once per BLOCK to choose a level, and once for the group's displacement. *Recommend: amend the
  draft's wording before it lands* ("relative heights are model levels; the ground only chooses the
  level between blocks, with a margin, else flat").

## 9. Probes and sources

Probe scripts (session scratch, to be promoted in S0, not in the tree):
`/private/tmp/claude-501/s/184552221341/scratchpad/{reg.py,seam3d.py,floors.py,dem3.py,ag.py,plates2.py}`.
Earlier lanes' probes: `frames/lkphxlvl/s/` (`steps.txt`, `stability_kphx399.txt`, `bumpsrc.txt`,
`contact_kphx399.txt`, `famlevels_drawn.txt`), `frames/lgroupcontact/s/` (`seams_kphx.txt`,
`offsets_kphx_v1.txt`, `units_kphx.txt`, `refuted_contact_offsets.patch`).

Not verified in this review:
- The block decomposition of the whole of g399 (73 families) was not computed end to end; §2.2 is a
  pairwise table. S1 produces it.
- The south corridor row ↔ piers C/D seam: only CorridorAngle ↔ C2 interior was read (+0.00: 70 of
  170, four runner-ups at 46) — weaker than the north row.
- The underside reader's own value for the central second level (the brief says ≈ 6.5; pooled faces
  show slabs at 5.75 and 6.75) and whether central's levels pass the minimum floor area.
- E3 (`1302 flatten`) at KATL / KMCI / CYYZ / KLAX / KSEA: not counted.
- No capture of KMCI, CYYZ, KLAX, KSEA was opened; the X-Plane-pack claim rests on the DSF/OBJ
  semantics in §1, not on a measurement there.
- How an MSL row's `zero_y` enters `flat_lifts` (`group_frame.py:165-167`) was read, not traced to
  the row write; S0's census must confirm MSL rows of one group are exact to each other today.
- `tools/harness/frames.py` and `tools/docq.py` are not under `Ortho4XP/tools` in the worktree this
  scout ran in (`tools/docq.py` at the repo root was used); frames were read from `docs/frames.jsonl`
  diffs on the two lane branches.

## Addendum A — 2026-12-17, owner 16:16Z (RULINGS 2026-12-17a): the DEM-free chooser; S1 measured

O3 ("else flat") is REPLACED. There is no flat-frame fallback and no step 0 by default.

### A.1 The chooser (replaces the "otherwise step 0" branch of §4.3)

For child block B touching parent A, the candidates are unchanged: the models' own floor
levels. The choice is made by:
1. **The ground**, only on credible lidar (`law.inset_class.lidar_credible`) and only when the
   nearest candidate to `want = G(B) − G(A)` beats the runner-up by `step_margin_m` (1.0).
2. **Otherwise the FILES**, with no elevation read at all:
   - (a) where the blocks' floors meet or stack — one block's ground line edge to edge with the
     other's floor (the E4 EDGE reading with one dominant mode) — the step is that level;
   - (b) else by contact: an airside-contact block (most of its ground-line faces within 1 m of
     the routed airside pavement, `group_perimeter.airside_near`) stands its ground line on a
     landside block's MAIN UPPER floor. That is the level holding the most floor area a storey
     (`low_level_min_step_m`) or more above the landside block's ground line. Two blocks of one
     contact class are stepped 0 only by (a);
   - (c) the pads then shape the ground under every building to the chosen levels, coarse DEM or
     none.
3. The choice is made once and frozen (O1). Every pair that the files decided is listed in the
   build log with its rule ((a) or (b)).

### A.2 S1 measured (lane lgroupheights, `tools/group_blocks_probe.py`, frames `lgroupheights/s/`)

KPHX g399 (92 nodes, 71,698 parts). Forced blocks:
- central = T4CenterEast/West + T4LandsideTermNorth/South;
- north = TERMINALPIER_A*/B*;
- south = TERMINALPIER_C*/D*.

G = median DEM under the block's ground-line faces (|y| ≤ 0.6 m). This is NOT the airside
design surface of §4.2, which is not available before the solve.

| block | airside share | G prod | G 3DEP 1 m | G base .hgt | main upper floor |
|---|---|---|---|---|---|
| central | 0.002 | 341.15 | 340.90 | 342.00 | +6.75 |
| north | 0.945 | 345.40 | 345.53 | 342.58 | +14.25 |
| south | 0.883 | 343.97 | 344.03 | 342.00 | +9.75 |

Step against central, candidates {0, +6.75}:

| block | production | raw 3DEP | base .hgt (no lidar → files) | DEM withheld (files) |
|---|---|---|---|---|
| north | +6.75 (ground, margin 1.75) | +6.75 (ground, 2.51) | +6.75 (files (b)) | +6.75 (files (b)) |
| south | **0 (ground, margin 1.11)** | +6.75 (files: margin 0.49) | +6.75 (files (b)) | +6.75 (files (b)) |

- **Stop rule fired: the T4 margin is < 1.0 m.** On ground-line G, the south row's margin is
  0.49 on raw 3DEP. Production passes at 1.11 but picks the OTHER level (0). §3's +5.9 and
  "3 m of margin" were anchor reads, not ground-line reads.
- The file chooser alone gives the same two levels {0, +6.75} in all four columns. The ground
  chooser disagrees with it on the production DEM for the south row.

**Stop rule fired: KPHX does not give the three blocks.** Seam readings (E4) on the engine's
placed solid geometry, `--pairs`:
- Central internal pairs: CenterEast|LandsideTermNorth +0.25 dom 3.11; CenterWest|LTN +0.25
  dom 1.99; LandsideTermSouth|CenterEast +5.50 dom 1.41; LTS|CenterWest 0.00 dom 1.09. The
  central block does not form.
- False locks pass dominance:
  - T4_A1_interior|PIER_A1 −5.50 dom 2.73 (REG, vertex registration: +5.25 at 14 %, no
    dominant mode);
  - T4MainGarage|CenterWest 0.00 dom 5.33 on 58 samples.
- REG on engine solids registers only repeated copies of one model (corridors, bridge spans:
  0.00 at 54–100 %). Across distinct models it never exceeds 59 % (T4_C2_interior|PIER_C2 0.00).
- Draped geometry does not change any reading (all vs solid identical).

KATL g124446 was NOT re-measured under the generalised chooser: no S3 code landed, so production
choices are unchanged (15, 15, 0 per `lkphxlvl/s/steps.txt`). OMDB/LGAV several-family groups
were not tabulated.

**Next round (a spec decision, not a tuning):**
- Blocks need a reader other than E4 on engine geometry, or the owner's E3/E5 sources.
- The ground needs the design surface (§4.2) at airside contacts, not the DEM under ground-line
  faces, before its margin can be trusted.
- Until then the files' rule (b) alone meets the owner's "same two levels" bar at T4.
