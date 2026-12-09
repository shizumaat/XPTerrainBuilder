# HECA west service road step (way -3979): one-miss review and spec

Scout lhecarev, 2026-12-09. `TWO-ROUND-CAP-REVIEW` of lane lheca3979
(`origin/claude/lheca3979` ba03bcf18, code commit ea911f468). Read-only; evidence is
replay patches only (no tile build). Capture:
`/Users/noah/XPTerrainBuilderData/.harness/frames/lb12r1/cap/HECA.pkl`; instrument
`Ortho4XP/tools/harness/roadstep.py` (bar `ROAD_STEP_M = 0.5` between 1.0 m samples,
`Ortho4XP/tools/harness/drawn_roads.py:59`).

## 0. Verdict (short)

1. The lane's diagnosis of the 4.45 m step is right and its fix is correct, general and
   should be KEPT.
2. The 1.9 m rest on -3979 and the 3.06 m on -19779 are a second, separate mechanism
   (mitre spikes on landing collars). Confirmed by intervention. Fix is one line. LAND.
3. The 3.2 m step on -1090 at the platform rim is a third mechanism (a lot pocket the
   landing cut severs holds the bank down by hard lot rows). Confirmed by intervention.
   The lane's "new grouping reshapes the landings" is the trigger, not the mechanism.
4. None of 1-3 meets the objective "sites at or below control". Across five arms the
   number of road steps within 600 m of the terminal is conserved (32-41 over the bar,
   sum 74-85 m); each fix moves knives to other roads. The carrier is structural: the
   terminal block stands about 10 m above the landside DEM on the model alone and the
   gap-terrace cut places its declared steps (knives) without reading the mapped roads
   drawn over the gap piece. That is an architecture item plus an owner question
   (section 8). Do not launch a third collar-level round against the site gate.

## 1. Setting (measured)

- DEM landside of T3 is 88-92 m; block `building5` is flat at 101.48 (control) /
  101.54 (b12), 182,100 m2 -> 189,702 m2 with the beta-12 grouping. Its landside rim
  is a 10 m plateau edge. HECA's relief is real; this edge is model-made.
- Way -3979 is a loop road lying only on `gap:1` parts (no ribbon: roads inside a lot
  are the lot, `Ortho4XP/src/auto_patch_v2/classify/lot_roads.py:1-16`). Every step
  on it is a terrace knife between gap parts
  (`classify/gap_terrace.py:273` `terrace_cut`, `:205` `_knife`).
- Step population at T3 (roadstep `T3=30.1116,31.3930,600`):

  | patch | > 0.5 m | >= 1 m | >= 2 m | sum m |
  |---|---|---|---|---|
  | control (main 34e776966) | 41 | 23 | 9 | 76.1 |
  | b12 (af73ce9bd) | 36 | 26 | 15 | 80.3 |
  | lane arm (ea911f468), my replay | 36 | 26 | 15 | 79.8 |
  | arm + round collars | 39 | 27 | 16 | 85.0 |
  | arm + round + block-rim rows | 32 | 22 | 16 | 74.1 |

  (the pocket arm was not counted at 600 m.)

  Faces meeting at the steps (control / arm): inside gap pieces 21 / 15; collar|gap
  4 / 6; block|collar 4 / 3; collar only 4 / 2; other 8 / 10.

## 2. Site numbers (roadstep, R 150)

Sites: gantry 30.111544,31.39146; G4319 30.1116804,31.3928104; AWN 30.1118429,31.3935263.

| arm | gantry max | G4319 max | AWN max | -3979 | -1090 | -19779 | AWN -18868 / -3994 |
|---|---|---|---|---|---|---|---|
| control | 1.6 (-1148) | 2.06 (-3977) | 3.89 (-1390) | 1.03 | pass | pass | - / - |
| b12 | 4.45 | 4.45 | 4.45 | 4.45 | pass | 3.06 | 3.4 / - |
| lane arm | 3.19 | 3.19 | 3.4 | 1.89, 1.06 | 3.19 | 3.06 | 3.4 / 0.77 |
| arm + round | 3.19 | 3.19 | 4.46 | pass | 3.19 | 0.73 | 3.72 / 4.46 |
| arm + block-rim rows | 5.05 (-3977) | 5.05 | 5.05 | 1.9, 1.06 | 3.19 | 3.06 | n/r |
| arm + round + block | 4.29 (-3977) | 4.29 | 4.46 | pass | 3.18 | 0.73 | 3.41 / 4.46 |
| arm + round + block + pocket | 4.29 (-3977) | 4.29 | 4.46 | pass | pass | 0.73 | 3.41 / 4.46 |

My replay of the lane arm reproduces the lane's registered patch exactly at these
sites (3.19 / 3.06 / 1.89), so the two-pass recipe is a matched reference.

## 3. Mechanisms

### M1: 4.45 m on -3979 (b12). Lane's diagnosis CONFIRMED.
A pad fill reaches lot `dsf:pol10`; `landing_regions` barred the WHOLE reached lot
from collars (`reached.extend(mine)`), so `runout:building5/landing4#collar` fell
3,159 -> 4 m2; the lot stood at 100 beside the gap part; `gap:1/s14` took 96-99
against `gap:1/s0` 94.9 and the knife fell on the road. The lane's `_reached_part`
(`planar/landing.py:169`, used at `:450`) bars only the part within
`fill_road_reach_m` (100 m). With it the profile s=35-90 m returns to control within
0.03 m (91.06-93.61 vs 91.06-93.59). Intervention = the lane's own arm.

### M2: 1.89 m on -3979 and 3.06 m on -19779. NEW, confirmed by intervention.
`planar/landing.py:477` builds the collar as `Lu.buffer(collar_m, join_style=2)`
(mitre, default limit 5). A thin or acute landing throws spikes far past the 15 m
bank: arm `building5/landing10` (262 m2) has a collar vertex 39.9 m from the landing
at z 90.36 (raw DEM) and 560 m2 beyond a round 15 m buffer. A collar ring is a PAD
station of the late stage (`pipeline/late_stage.py:80`, `:127`); toes spanning
90.4-96 are not `consistent` (`classify/gap_terrace.py:93`), the level groups split
and knives land on the roads (`gap:1/s18` 90.4-90.8 against `landing4#collar` 95.7;
ribbon `small_roads:-19779#2` 90.97 against collar 94.39).
Intervention (`LHECAREV_ROUND`: `C = C.intersection(Lu.buffer(collar_m + grid))`):
landing10's collar minimum rises 90.36 -> 95.61, no vertex below 93; -3979 passes at
all three sites; -19779 3.06 -> 0.73. Base-stage movers arm -> round: airside
pavement 0 over 0.05 m (max 0.010 m, n 24,394); runway 0.000; pads/landings 15 over
0.5 m (max 3.37, a block|collar corner); groundside 47 over 0.5 m (max 1.62).
The spikes pre-exist: control has 9,260 m2 of 91,645 m2 collar beyond round, arm
15,064 of 133,602, farthest 169 m (`runout:building5/landing3`, `planar/landing.py:507`
has the same mitre join).

### M3: 3.19 m on -1090 at the platform rim (arm only). NEW, confirmed by intervention.
`landing_cut` (`planar/overlay.py:594`) leaves a 209 m2 island of lot `dsf:pol10`
pinched between landing4's collar, the run-out bank, the block rim and the patch
edge. In control the island was welded to the block (shared vertex at 101.48) and to
two fills' collars, so it stood at 100.05-101.48 and the road rode a 30 % bank
(passes the bar). With the b12 outline the weld and the fills are gone; the island is
free at 91.55-93.33 and its HARD 5 % lot rows hold the collar vertices it shares.
Row-level read (`S/run/arm/base.pkl`): v22694 (collar ∩ island, z 93.33) sits 1.0 m
from v7245 (block ∩ collar, 101.54): 8.21 m in 1 m. Its only bank rows go to three
landing4 vertices 14.8-18.8 m away, violated by 3.17 m (priced, `_K = 3`,
`constraints/platform.py:76`, `_bank_rows` `:213`).
- Intervention A, priced bank rows from the block's rim (`LHECAREV_BLOCK`, twin of
  `_sibling_strips` `constraints/platform.py:172`): REFUTED. The island vertices stay
  at 93.1-93.3, -1090 stays 3.18-3.19, and the raised toes split `gap:5` into s0/s1,
  putting a new 4.29-5.05 m knife on -3977. Do not build this.
- Intervention B, the severed pocket becomes the bank's own ground
  (`LHECAREV_POCKET`, with A and round): the same vertices rise to 99.4-100.4
  (rim difference 8.2 -> 1.1 m) and -1090 and -1148 PASS at all three sites. The
  4.29 m on -3977 in that row comes from intervention A, which rode along (the
  block-only and round+block arms show it without the pocket); pocket WITHOUT A was
  not run, so -3977 under R-pocket alone is unmeasured (expected 1.98 as in round).
  The scratch selector was too loose (it also folded an 11,613 m2 lot piece into
  `runout:building5/landing3#collar`); a real rule needs the width bound in 4.3.

### M4: why the lane's fix "exposed" another step (the general carrier)
Table 1: the steps do not go away, they move. A road drawn over a gap piece has no
ribbon and no rows; `terrace_cut` partitions the piece by standing-ring levels alone
and `gap_follow` (`constraints/gap_follow.py:52`, `:125`) lets a part follow only its
own group. Any change of one ring's level (a collar toe, a fill) regroups the
stations and moves the knives under different roads. With a 10 m platform edge
inside 15 m banks (15 m x 0.33 = 4.95 m of bank against 10 m of height) there is
always at least 5 m to declare somewhere.

## 4. Rules

### 4.1 KEEP: lheca3979 ea911f468 (`_reached_part` + its test). No revert.

### 4.2 LAND (R-round): a bank is never wider than its law.
"No point of a landing collar or run-out bank lies farther than
`platform_collar_max_m` (+ one grid cell) from the landing / strip it banks."
Implement at the derivation site: `planar/landing.py:477` and `:507` (round join, or
intersect with the round buffer); same read in `planar/apron_shelf.py:320,333` and
`planar/fill_road.py:77` only if their census rows below agree (they use the same
mitre buffer; not measured here). About 5 lines, no new public symbol, no new table.
Mitre was presumably chosen to keep collar corners on grid; the intersect form keeps
that. Expected HECA: -3979 passes at gantry/G4319/AWN; -19779 0.73.
It does NOT pass the site gate alone: AWN max becomes 4.46 (-3994), section 2.

### 4.3 DESIGN, not yet a lane (R-pocket): the landing cut leaves no orphan.
"A piece `landing_cut` severs from its lot that touches no other base region and is
narrower than twice the bank width is the bank's ground (minted with the bank's ref),
never a free lot." Mechanism confirmed; number in section 2; needs the width bound
and a census pass before a brief. Hold until 4.4 is ruled, since it moves knives too.

### 4.4 ARCHITECTURE (R-roadknife), the actual fix of the objective.
"A declared gap-terrace step never crosses a mapped road's drawn line: where a road
crosses between two level groups its corridor (lane width) is a part of its own that
ramps between the groups at the road ramp cap." This is RULINGS 2026-10-14c(5)/#669
("continue road grade until we get back to raw dem so we don't have a sharp cliff")
applied to gap pieces. It is a new cross-cutting part class in `terrace_cut` /
`gap_follow` / late stations: needs its own spec and consumer census. NOT intervened
here (too large for a scratch gate); it is a prediction from M4, not a measurement.

## 5. Consumer census: `#collar` / bank region (every pass reading it)

| pass (file:line) | reads | effect of R-round | effect of R-pocket |
|---|---|---|---|
| `planar/landing.py` mint :477 / :507, `landing_cut` | shape | shape shrinks at spikes | gains pocket faces |
| `planar/overlay.py:594` | cut of lots under landings+collars | less lot cut at spikes | pocket leaves base regions |
| `planar/platform.py:247,260,336` | collar refs of a unit | none | none |
| `planar/foot_kerb.py:66`, `planar/apron_shelf.py:320,333`, `planar/fill_road.py:77` | own mitre buffers / cannot_bank | none unless extended | none |
| `constraints/platform.py` collar_faces, `_with_runouts` :142, `_bank_rows` :213 (:376,:387), contacts :695 | bank rows | fewer outer vertices | pocket vertices become outer (priced rows replace hard lot rows) |
| `constraints/pads.py:685,750,1195` | per-face skip, platformed, frontage outer rim | rim shorter | rim longer |
| `constraints/cluster_pad.py:453`, `pavement_cap.py:118`, `pad_frontage_gs.py:183`, `apron_shelf.py:44` | skip / outline | none | none |
| `constraints/ramp_runout.py:70,243,405`, `classify/ramp_runout.py:471,490` | run-out banks | spike of landing3's bank goes (169 m) | none |
| `solve/design_ground.py:284-288` | coverage-edge collar vertices | fewer | more |
| `pipeline/late_stage.py:80,127,662` + `classify/gap_terrace.py` + `constraints/gap_follow.py` | collar ring = PAD station | toe stations consistent; knives move (M2) | knives move |
| `verify/pads.py:149,190`, `verify/within.py:397-400`, `tools/check_grade.py:7772`, `tools/pad_edge_read.py` | checks | fewer faces checked | pocket checked as bank, no longer as lot (5 %) |
| `airport/placement_read.py:138-177` `_banks_as_platform` :177 | seats bodies over a collar at the landing's level | an object 15-40 m out on a spike is no longer seated at platform level: SEATING MOVER RISK, report by the 12-07d template | object on a pocket seats as on a bank |
| `airport/pad_block_seat.py`, `road_ramp.py:2302`, `foot_lot.py:80`, `model/platform.py:207`, `pipeline/stage_one_map.py:143` | ref tests | none expected | none expected |

Heightfield emittability: both rules only re-label or shrink faces on the planar map;
no new vertex class. R-round with the intersect form adds arc vertices off-grid
unless snapped: the lane must check `test_landing_collar_valid2051.py`.

## 6. Synthetic tests (extend, no new file family)

- T1 `tests/auto_patch_v2/test_landing_collar_valid2051.py`: a thin landing with a
  20 degree corner: no collar point farther than `collar_m + grid` from the landing;
  twin for a run-out strip bank. Fails on ba03bcf18 (spike about 5 x collar_m).
- T2 `tests/auto_patch_v2/test_pad_fill.py`: keep the lane's
  `test_a_fill_bars_collars_only_on_the_lot_it_reaches_within_its_road_reach`.
- T3 (only with R-pocket) `test_collarseam711.py`: a lot cut by a landing leaving a
  5 m sliver against the block rim: no free lot face narrower than 2 x collar_m
  bounded only by bank, block and patch edge.

## 7. Gate, predictions, movers

- `--site gantry=30.111544,31.39146,150 --site G4319=30.1116804,31.3928104,150
  --site AWN=30.1118429,31.3935263,150`, `--against` the b12 integration control
  `/Users/noah/XPTerrainBuilderData/.harness/frames/lbuild12b/b12b_HECA.sites.json`.
- Predicted with 4.1 + 4.2 (replay): gantry 3.19, G4319 3.19, AWN 4.46; -3979 passes.
  The gate will NOT read PASS against control (1.49 / 2.03 / 3.89 drawn). State that
  in the brief; the bar for 4.2 is "-3979 passes at the three sites, airside pavement
  0 movers over 0.05 m", not the site maxima.
- Protected airports: latest patch frames hold zero landing collars at KEGE, BIKF,
  OMDB, PHLI, KDEN, so neither rule can move them. LGAV has one
  (`building29/landing0`, 427 m2 of 58,196 m2 beyond round): replay it and report by
  the 12-07d template. KBIL: no patch frame, only a capture
  (`.harness/frames/lshoulder/KBIL_base.pkl`); UNVERIFIED, replay it. Others with
  spikes: KATL 263/823 m2, EGLL 1,008/6,068, CYYZ 906/8,821.
- Build time: none expected (one buffer op per landing).

## 8. Owner question (needed)

Yes, one, with two parts; mechanisms are measured, this is intent:
1. The T3 block stands about 10 m above the landside ground on the model alone.
   RULINGS 2026-12-07d principle 10 lets ground follow a pack on the model alone up
   to one storey (3.0 m), beyond only with an independent witness. Is the landside
   ground at HECA T3 meant to rise to the kerb level (viaduct-level forecourt), or to
   stay at DEM with the platform edge as a wall?
2. Until then roads at the platform's foot will carry declared steps; should the road
   gate count a declared gap-terrace knife as a road step (it does today), and should
   roads be given the ramp of 4.4?
Per RULINGS 2026-12-07a (8) this objective has one miss; a second collar-level round
would be the second. Recommend: land 4.1 + 4.2, ask the owner, then spec 4.4.

## 9. Not verified

- The lane's own report and scratch (worktree removed; no PR on the branch).
- A main-code control replay: only the registered control patch was read.
- The lane's "500 m east fill" claim (taken from the commit message).
- KBIL (no patch frame). LGAV/KATL/EGLL/CYYZ effect of R-round (collar areas only).
- R-roadknife (4.4): no intervention. `apron_shelf` / `fill_road` mitre buffers: read,
  not measured.
- Drawn-gate numbers: all mine are patch-level roadstep reads on replays; the drawn
  gate needs the integration tile build (`build_airport.py HECA --pack-copy`, then
  `drawn_gate.py HECA --tag T` with the sites above).
- Interventions were env-gated edits in scratch trees outside the repo; nothing in
  the repo was changed.

## 10. Lane lhecakerb: the forecourt (R-forecourt, 12-09o) and R-roadknife (12-09p)

Owner 2026-12-09: Q1 (18:39Z) "Raise to kerb level, we're having to alter terrain
quite a bit to adapt this airport that was designed for a flat surface to work with
real airside pavement the best we can."; Q2 (18:42Z) "yes" (a road crossing a declared
gap-terrace step ramps between the level groups; the road gate counts gap-terrace knives
as road steps). Recorded as RULINGS 2026-12-09o / 12-09p. Lands with R-round (§4.2,
lane lhecaround 8466006db) on one branch.

### 10.1 Rules (general; no airport, pack or coordinate in code)

R-forecourt (12-09o). Inside a gap piece (the last stage): a PAD station (a rigid pad's
ring) that a mapped road's drawn line comes within its ribbon half-width of is a REACH.
The reach is a RAISED platform's when the ground of another level group comes within the
forecourt depth of it lower by more than one storey (`[building_pad]
low_level_min_step_m`, 3.0 m; that group's level: its station nearest the reach). The
FORECOURT is the piece within the depth of the platform ring's stations that stand
within the depth of a raised reach; depth = two bank widths (`2 x [building_pad]
platform_collar_max_m` = 30 m: R-pocket's width bound, §4.3, folded here). It joins the
platform's level group (the knife to the lower ground moves to its far edge) and the part
holding it is held at the kerb level flat across: every unknown vertex within the depth
of its kerb rings is bound to the nearest kerb ring's level within the piece role's
transverse cap times its distance, and that level is its target (the lot law of
06d read from the kerb instead of a road). Beyond, the ground keeps its group; a road
crossing the far knife is R-roadknife's.

R-roadknife (12-09p). Where a mapped road's drawn line crosses a knife between two level
groups, its corridor (ribbon half-width each side) is a RAMP part: from half a knife plus
two grid cells inside the upper part, over the knife, along the road into the lower part
for `|dz| / cap + lane` (`cap` the piece's longitudinal cap = the road cap 10 %; `dz` the
two groups' levels at the crossing, each its nearest station's). The ramp is welded to
the parts at both ends (the knife lines less the ends' weld zones) and knifed along its
sides; it belongs to no group (every station is its own, so it follows whichever ring it
meets at the piece rim); the pavement ceiling between last-stage unknowns grades it.

Where: `classify/gap_forecourt.py` (new), `classify/gap_road_ramp.py` (new),
`classify/gap_terrace.terrace_cut` (`roads=`, `Part.kerb`), `pipeline/late_stage`
(`mapped_roads`, `cut_classification(roads=)`, ramp parts own every station),
`constraints/gap_follow` (`PartStations.kerb`, `_kerb_rows`, `KERB_RULING`),
`law/emit.toml` (the kerb row's hard ruling head, beside the lot row's).

### 10.2 Consumer census: the gap-part regions the two rules change

| pass (file) | reads | R-forecourt | R-roadknife |
|---|---|---|---|
| `classify/gap_terrace.terrace_cut` | stations, groups, Voronoi cands, knives | forecourt joins the platform group; `Part.kerb` | ramp cands carved before the knife; welds |
| `pipeline/late_stage.late_stations` | standing rings of the base | none | none |
| `pipeline/late_stage.cut_classification` | parts -> cells, `PartStations` | kerb rings carried | ramp: `own` = every station |
| `constraints/gap_follow.gap_follow_rows` | own-group follow rows | unchanged for kerb parts | ramp vertices follow any ring in reach |
| `constraints/gap_follow._lot_rows` / `_kerb_rows` | lot law | kerb rows (`max_d` = depth) + targets | none (ramp is no lot) |
| `pipeline/stage_one_map.late_constraints` | ceiling between last-stage unknowns | none | grades the ramp at cap + floor/d |
| `model/planar.gap_part_kind` / `gap_step_part` | ref grammar | kind `step` | `…/s<k>/ramp`: kind `ramp`, its own step part |
| `model/planar.gap_parts_across_knife` -> `constraints/pavement_cap`, `tools/check_grade` | pairs across a knife | none | ramp-part pairs read as across a knife (welded ends share vertices: the ceiling inside each face binds) |
| `planar/shapes` + `planar/shape_parts.label_gap_parts` | one shape per step part | none | ramp is its own step part; welded rims keep the first label |
| emit sidecar gap joints / `drawn_roads` road layer | knives as declared steps | the far knife moves | ramp sides are knives; the road line crosses none |
| object stage (`airport/placement_read`, seats over gap parts) | ground under bodies | forecourt bodies seat on kerb-level ground: MOVER RISK, reported by the 12-07d template | ramp ground under a body changes: reported |

Heightfield emittability: both rules only re-cut gap pieces into polygons on the snap grid
(set_precision); no new vertex class, no new face role. The ramp's flat ends add two
vertices per end.

### 10.3 Bar and evidence

Bar (master brief): at gantry/G4319/AWN (R 150) the count and the sum of road steps over
0.5 m both FALL vs control beta12-int (46fbb8560), -3979 passes; 0 airside pavement
movers > 0.05 m; census of the airports the rules fire at, replay of the protected ones
by the 12-07d template. Evidence: two-pass replays (`--gap-free` base, `--late-from`)
of `lb12r1/cap/HECA.pkl`; no tile build (17r). Numbers: lane report.

### 10.4 Outcome (lane lhecakerb, two attempts; BAR MISSED, effort cap reached)

Roadstep counts / sums over 0.5 m (R 150; T3 R 600), two-pass replays of
`lb12r1/cap/HECA.pkl`; ctl = beta12-int 46fbb8560; rr = ctl + R-round (fdec4030b);
a1/a2 = rr + this section (a2: one ramp per chain of crossings, forecourt level = kerb).

| site   | 1.0.619 build (lbuild12b) | ctl        | rr         | a1         | a2         |
|--------|---------------------------|------------|------------|------------|------------|
| gantry | 4 / 9.52                  | 4 / 7.16   | 2 / 3.05   | 8 / 19.77  | 7 / 10.54  |
| G4319  | 6 / 13.23                 | 6 / 13.94  | 5 / 9.94   | 10 / 24.83 | 11 / 14.46 |
| AWN    | 11 / 23.45                | 16 / 55.43 | 15 / 59.02 | 17 / 62.89 | 18 / 50.55 |
| T3     | 36 / 80.34                | 41 / 114.6 | 42 / 122.8 | 38 / 97.5  | 38 / 83.9  |

Mechanism of the miss: (1) the forecourt zone (30 m) and each ramp's SIDE knives are
new declared steps inside a lot the control held at ONE level (gap:1/s0, 90-91 m north
of the -3979 collar); the dense forecourt road net crosses them (-18845 3.1 m, -19319
2.1 m, -19551 1.1 m, -3979 0.76 m) -- R-roadknife ramps only the crossings of the
road it follows, and a ramp's side is crossed by the neighbouring roads. (2) AWN's
largest steps (-18868 8.8, -19778 6.9, -1390 6.2, -1146 4.7, -3994 4.5, -18869 3.9)
are roads drawn over `building5/p2#sheet` / `#strip` pad faces (105 m) that 1.0.619
does not have -- the beta12-int regression, outside the gap cut; neither rule
reaches a fixed pad face. Airside: a2 vs rr moves nothing (all frames 0 > 0.05 m).
