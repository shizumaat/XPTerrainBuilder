# Groundside network: architecture review after two misses (HECA prototype)

Scout lgfrarch (Fable), 2026-12-10. RULINGS 2026-12-07a (8): two misses on one objective,
so an architecture review and then the owner; no third spec. Read-only: nothing built,
replayed or implemented. One scratch read of registered frames (section 8). Objective:
RULINGS 2026-12-10c (owner). Code is `origin/claude/lgfr3` @ 006ad73a2 unless said.
`S/` = `Ortho4XP/src/auto_patch_v2/`, `T/` = `Ortho4XP/tools/`, `F3/` =
`/Users/noah/XPTerrainBuilderData/.harness/frames/lgfr3/`, "v1" =
`groundside-free-spec-20261210.md`, "v2" = `groundside-network-spec-v2-20261210.md`.
"Runs" are road runs over 0.5 m read by `T/harness/roadstep.py` on the matched control
patch inside the T3 600 m circle (39 runs, 100.39 m).

## 0. Verdict

1. ARCHITECTURE. The mechanism is right and stays: trace from witnessed kerbs, one
   closed-form profile from pins, levels handed on as constants. Its PLACE is wrong for
   anything past the prototype. It runs after stage 2, on a pipeline in which every
   standing level is a constant ("pieces follow, never lead",
   `S/pipeline/stage_one_map.py:108-118`), so 624 of its 1,150 pins (54 %) are levels of
   things 12-10c calls free (E4). The engine already has the solve the question
   describes: STAGE 2, whose hard set is the solved airside plus the rigid pads pinned
   between the stages (E8). The network belongs at stage 2's entry, as the runway stands
   before the airside (section 2.3). Not one big QP (P0 failed that way, v1 2.6).
2. THE ROUND DID NOT MISS ON ARCHITECTURE. It stopped on a count before any arm was
   measured, and the count includes runs the instrument itself marks as upper bounds
   (E2, E3). With those taken out the trace owns 28 of 34 runs and 68.78 of 78.20 m
   (82 % / 88 %; the rule asks 80 %): v2's own stop rule does not fire.
3. BAR 1 is not the right VERDICT for a prototype. Its 0.5 m threshold is the ground
   visibility bar already; its population and its instrument are wrong (section 3).
   Keep it as a report. Verdict: the named owner sites, read on the drawn mesh.
4. PATH. Measure the arm that already exists (2-3 lane-hours), finish the prototype in
   its present place, show the owner T3 in the sim. Move the network into stage 2 when
   the round after that builds what the present place cannot: the pull of pads and
   lots, wall and bank placement, lots (section 4).
5. ONE VISIBLE LEFTOVER NEEDS THE OWNER: way -1090, a ground road that runs in under
   T3's raised forecourt. It is the worst run at gantry and G4319 (3.19 m; drawn 3.06)
   and no network, in either place, removes it (section 2.4).

## 1. Evidence

| # | Fact | Numbers and source |
|---|---|---|
| E1 | S0 ownership as counted | 30 of 39 runs, 83.45 of 100.39 m owned; stop rule under 32 runs FIRES (`F3/HECA.s0_census.json`, registered at 006ad73a2; code c4cb02c10) |
| E2 | The instrument flags 5 of the 39 as face-edge upper bounds | -1390 7.49, -1146 7.18, -18779 4.57, -21233 2.27, -19318 0.68 = 22.19 m (`F3/rs_ctl.json`, key `face_edge`). `T/harness/roadstep.py:85-89`: "the patch reads a cliff at the face's edge where the mesh draws a ramp ... an UPPER BOUND on the drawn one (... HECA T3J 4.57, 0.42)". 22.19 m is more than bar 1's whole allowance (20.08 m) |
| E3 | Three of the five were drawn at integration | b12h (84676a12c), `frames/lbuild12h/gate_HECA.txt`: T3J PASS, max 0.42 m on -18779; AWN -1390 0.50 m at the same point as the patch's 7.49; -1146 drawn at most 0.54 m (at another point of the way; patch 7.18). Non-edge runs agree with the patch read within 0.2 m (-1090 3.06 / 3.19, -19779 2.96 / 3.06, -18868 3.41 / 3.40, -18869 3.39 / 3.35) |
| E4 | The profile is feasible, on pins that are mostly free things | 17,027 nodes, 85.1 km (corridor 61.9, ribbon 23.1, deck 0.1); 1,150 pins: bank 536, kerb 268, boundary 128, rigid 111, carried 77, airside 19, exit 11; 4 conflicts (all bank, 2.78-5.60 m), 0 edges over their rung, breaks 21 -> 5; edges by rung 5 % 16,132, 10 % 1,312, 20 % 163 (`F3/HECA.s0_census.json` `report`) |
| E5 | Where the 39 runs are, by S0 class | corridor (inside a gap piece) 21 / 68.84 m owned; ribbon 2 / 5.53 owned; AT A PIN, counted owned: bank 4 / 2.78, kerb 2 / 2.90, boundary 1 / 3.40 (-18868); unowned 9 / 16.94 |
| E6 | The 9 unowned, read on the patch (section 8) | 3 face-edge reads (7.52 m); 4 runs in ONE piece, `gap:5` (1.79, 0.77, 0.59, 0.53); -1090 3.19 on `building5/landing4#collar` (93.50..101.52) into `building5` (101.54); -1393 2.55 where ribbon `small_roads:-1393` (91.29..93.41) meets apron `pav1` (95.28..95.33) |
| E7 | Most network road has no face of its own | 61.9 km of mapped road lies inside 11 entered gap pieces with no base host. Cause (read from the mints' docstrings, not measured): ribbons are minted in the airside bands' envelope before the gap pieces and in the boundary reach only after them (`S/classify/ribbon_mint.py:479-508`, `:511-520`; `S/classify/gap_mint.py:5-12`), so a mapped road through a pack pavement page is the piece. The whole T3 circle holds 27.1 km of road (`F3/nav_ctl_t3.json` `metres`) |
| E8 | Stage 2 is the groundside solve with the hard set of 12-10c | Rigid pads are pinned between the stages and "Stage 2 then grades roads, lots and ground to the pads; the airside never moves" (`S/constraints/group_seat.py:5-10`); the hook is `S/pipeline/build.py:835-868` (`reach_seed_rewrite` :841, `group_seat_rewrite` :852, `stage2_fixed` :864, read by `S/solve/design.py:309-317`); a landing is held in stage 2 against its block's datum column, "a constant after stage 1" (`S/planar/landing.py:13-15`) |
| E9 | What the network changes today | Late only: `run_last_stages` traces on the solved base (`S/pipeline/late_stage.py:747-763`), `late_solve` fixes network vertices (`:430-441`), corridors are late cells (`S/pipeline/ground_network_stage.py:149-180`). Lots and free pads a road runs on are pins (`S/airport/ground_network.py:327-328`, `:509-511`) |
| E10 | The engine's own precedent | `S/pipeline/stage_one_map.py:17-22`: four rounds kept one map and vetoed the ribbons' effect per consumer, "every veto left a residue"; deriving stage 1 on its own map ended it |
| E11 | The owner sites if every free-class run goes (projection from E5, count / sum / max, not measured) | gantry 5 / 10.25 / 3.19 -> 3 / 5.30 / 3.19; G4319 6 / 12.59 / 3.19 -> 2 / 3.93 / 3.19; AWN 12 / 35.84 / 7.49 -> 5 / 9.16 / 3.40. The max stays -1090 at gantry and G4319, and -18868 then -1090 at AWN: v2 bar 2's "no run over one storey" is out of reach at all three while -1090 stands |
| E12 | Navscore inside the circle is mostly not steps | control 580.4: excess by kind cross_slope 154.2 m (123 rows), wall 78.0 (18), step 70.7 (141), grade 13.9 (23) (`F3/nav_ctl_t3.json`). The worst row is a 12.99 m cross-slope on -3982, the way whose 9.35 m step stands between `gap:1/s4` and `gap:1/s14` |

## 2. Is the architecture right? (question 1)

### 2.1 What is right, and stays

- NETWORK FIRST, CLOSED FORM. `S/airport/ground_profile.py:271-309` is the groundside's
  "runway first" (`S/solve/runway_first.py:1-21`): a small problem solved alone, feasible
  by construction, its conflicts published by rank (`:151-169`). E4 is the first
  evidence that it holds on a real airport: 85 km, 4 conflicts.
- CONSTANTS, NOT ROWS (v2 2.3). lgfr2's rows inside a foreign hard set were the first
  miss; nothing here argues for going back.
- THE WITNESSED KERB (v1 11.1). Still unjudged by a sim read (v2 section 7).

### 2.2 What is wrong: the place, and the fixed set

The network is an overlay on the last stages. Those were built for airside-first
terraces: the base is solved whole, then gap pieces, pad roads, car lots and group pads
each follow against constants (`S/pipeline/late_stage.py:709-740`). Three consequences,
each visible in the numbers:

1. THE FIXED SET IS THE OLD REGIME'S. 12-10c: "Only airside, rigid pads and structures
   are levels a road or lot is held to." In the S2 form 398 pins are that (kerb, rigid,
   airside), 128 are boundary, and 624 are levels stage 2 gave to free things: collar
   banks 536, lots and free pads 77, base ribbons 11 (E4). Stage 2 gave them under the
   opposite precedence: every pad and every lot is a road contact, at its pre-solve
   level (`S/law/tables.py:114-134`, `S/law/emit.toml:286`,
   `S/airport/road_ramp.py:433-457`; v1 section 0 (a)). The profile must EQUAL those levels
   (v2's invariant), so it can remove a step but cannot move what causes it.
2. THREE OF THE OWNER'S CLAUSES CANNOT BE BUILT THERE. "Pulls the elements along the
   way, like building pads", "place walls and banks at plausible places" and "the lot
   could be terraced if cut at the right spots" (12-10c, verbatim fragments) all need a
   free thing to move after the road is known. In the last stages
   it is already a constant; moving it means re-solving base faces in a late stage (v1
   Z4), i.e. solving them twice. v2 section 6 defers all three for this reason.
3. EVERY KIND OF GROUND NEEDS ITS OWN RETROFIT. A road is a face only where the base
   minted a ribbon (E7). Elsewhere it is "the piece" (corridor cut, built), "the collar"
   (v2 2.5: a late-only keep-out whose premise v2 section 9 lists as unread), "the lot"
   or "the pad" (pins), "the block" (v1 R4), a hole (pin at the DEM). v2 2.1 has ten
   classes; each one the overlay does not own is a place the old level stands. The nine
   unowned runs are that list, not noise. This is E10's pattern: a view plus one veto
   per consumer.

Two more defects of the present place, found in this read:
- A HOLE INSIDE THE NETWORK IS PINNED TO THE DEM. `ground_network.py:321-322` classes any
  host-less node outside a piece BOUNDARY. -18868 (3.40 m; drawn 3.41, AWN's worst) is
  such a node between two ribbon faces of one way (98.2-99.2 and 100.5-101.2) with
  `gap:1/s1` at 93.2 beside it. S0 counts it owned; a DEM pin there makes a dip, not a road.
  128 boundary pins; only this one was read.
- AN ENTERED PIECE IS ENTERED WHOLE (`ground_network.py:370-375`). A kerb at T3 makes
  61.9 km of corridor airport-wide, 2.3 times all the road in the T3 circle. Faces and
  clock were not measured (lgfr2, with corridors only inside its zone discs, read about
  +46 %: v2 section 1). v1 11.1 read the kerb-seeded network as 12.9 km.

### 2.3 The right place: stage 2, staged like the airside

"One solve whose hard set is airside-fixed levels plus held rigid pads, roads, lots and
pads free under grade caps": yes, and it exists. It is stage 2 (E8). What stage 2 lacks
is the network, not a new solver:

| | airside (as built) | groundside today | groundside, same shape |
|---|---|---|---|
| map | each stage derived on its own map (E10) | base and late maps joined by coordinate; network faces only in the late one | network roads are faces of the base map |
| order | runway alone, then held while the airside solves (`runway_first.py:1-21`) | base solved, then the network overrides some ribbons | network profile first, at the stage-2 rewrite; stage 2 takes it as constants |
| hard set | pins and runway-family law | every standing level | solved airside, rigid pads, structures, boundary DEM |
| the rest | conforms in the same solve | already solved, or pinned | lots, free pads, bands conform in stage 2 by rows that exist (pad frontage, lot rows) |
| conflict | ranked, published (`S/solve/feasibility.py`) | junior pin cut, published | the same (keep) |

Concretely, three moves, each reusing a site that exists:
- M1 MINT. A mapped road through a gap sheet, across a collar or across a hole in the
  network is a ribbon cell of the BASE map (the base already carries ribbons across
  ground with no face: the reach ribbons, `ribbon_mint.py:511-520`). Collars keep out
  of them at their own mint (`S/planar/landing.py:254`), not in a late re-derive.
  The mint order is a MEASURED constraint: with the reach minted before the gap
  pieces, LGAV's gap-apron parts were re-cut and 81 airside nodes moved, worst 0.26 m
  (`ribbon_mint.py:516-519`). M1 cuts a road only out of a GROUNDSIDE piece, never a
  gap-apron part, and is judged by 0 airside movers on the certified replays.
- M2 PROFILE AT THE REWRITE. `ground_profile.solve_profile` runs in `_stage2_rewrite`
  (`build.py:835`), where the airside is solved and the rigid seats are chosen; its
  levels go to stage 2 through `stage2_fixed`. The roads' own ramp rows on those
  vertices have no unknown left. One road-profile mechanism per road, not two
  (`road_ramp.py` in the base and `ground_profile.py` after it, as today).
- M3 THE REST CONFORMS. Lots and free pads are no longer contacts of a network road;
  they meet it in stage 2. The gap stage then runs unchanged: its stations are already
  at the network's levels.

This is v1 section 0's own reading ("applied to the wrong population and in the wrong
order") which both lanes built downstream of. It changes the base map wherever a seed
exists, so it is an expansion-round decision, not a prototype step (section 4).

### 2.4 The nine unowned runs, class by class

| class | runs | what it is (E6) | in the present place | in stage 2 | do |
|---|---|---|---|---|---|
| route under a rigid pad (v1 R4) | -1090, 3.19 m | a tertiary road crossing landing 4's collar into the held block at 101.54; pack page `dsf:pol10` at 93.1-93.3 three metres away | cannot own: beyond the collar is the block | not a solve question either: a free road against a rigid level with no run is a listed rigid conflict at the block's wall. Only the pad's derivation removes it: the corridor cut out where the group's underside clears the road (v1 2.1) | owner question 2. Prototype: listed, out of the verdict |
| piece reached only through pins | 4 runs, 3.68 m, all `gap:5` | one piece wedged against `building5/landing11`; three of the four are under 0.8 m | the walk enters a piece only through a free node | no "entering": every mapped road in a sheet has a face and a floor. -3994 ends at the block: listed, as R4 | prototype: list; or enter a piece on whose rim a seeded block stands (about 1 h) |
| off-patch boundary | -18779 4.57, -21233 2.27, -19318 0.68 | all three are face-edge reads (E2); -18779 drew 0.42 m (E3) and is a road on apron `pav1` (v2 1.2): its ribbon (95.72) and the apron (99.28-99.32) stand either side of an uncovered hole | BOUNDARY pin | the same; at -18779 the far side is the apron's level, airside, untouched | out of the verdict; confirm the other two on the drawn mesh. NO PATCH GROWTH: 0 of 128 boundary pins conflict (E4), v1 11.1 read 0. The near-fit stays named: `S/classify/pad_road_exit.py:128` |
| ribbon the walk never reaches | -1393, 2.55 m | a base ribbon 2.5 m under the apron at its own airside mouth | kerb-only seeds never reach it | an airside mouth is a rigid pin like any other; the ladder runs from it | not this objective's: a defect of the base ramp at a mouth (`road_ramp.py:11-17` says the road leaves at the airside's level). List it; one `v2_solve_replay.py --probe-site` read |

Count: of the nine, 3 are instrument, 3 are under 0.8 m, 1 is the base regime's, 1 is
R4, 1 is 1.79 m in the un-entered piece.

## 3. Is bar 1 the right bar? (question 2)

No, as a verdict. Four reasons, each from the frames:
1. INSTRUMENT. It is a patch-level prediction with a known upper-bound class (E2, E3).
   Excluding flagged runs: control 34 / 78.20 m, owned 28 / 68.78 m.
2. COUNT. A 0.53 m run weighs as much as a 9.35 m one, and the nine runs the mechanism
   cannot reach already exceed the seven the bar allows.
3. POPULATION. All roads within 600 m, including a road on the apron and an airside mouth
   that 12-10c's mechanism never touches, and classes v2 itself puts out of the round
   (R4: v2 section 4 row 4; growth: v2 2.2 (6)).
4. IT IS NOT WHAT THE OWNER SEES. Inside the circle the navscore is led by cross-slope
   and walls, not steps (E12).

12-07d (16): "a bar measures what the owner ruled"; its template: no line worse than
the control by more than the visibility bar, named witnesses improve, groundside rows
reported. Proposed PROTOTYPE BAR (replaces v2 section 4 rows 1 and 2 as verdict; rows
3, 5 (12-10f), 6, 8, 10 stand):

- V1 NAMED WITNESSES. Every control run over 0.5 m at gantry, G4319 and AWN on a road
  the network owns falls under 0.5 m or is a published conflict at a rigid wall.
- V2 NO WORSE. No run in the T3 circle worse than the control's by more than 0.5 m; no
  new run over 0.5 m on a network road (the invariant's own test).
- V3 LEFTOVERS PUBLISHED BY CLASS: face edge, R4, airside mouth, un-entered piece, bank.
  A run of an unlisted class is a miss.
- V4 REPORTED, NOT GATED: v2 bar 1's count and sum, with and without face-edge runs.
  Projection from E5: 16 / 26.02 m after S2 (-59 % / -74 %); 13 / 18.50 m without edge
  reads; 6 / 9.42 m (-82 % / -88 % of the control without edge reads) if the seven runs at
  pins go as well.
- V5 THE VERDICT IS READ ON THE DRAWN MESH at the one integration build (11-17r); the
  patch read is the lane's prediction. A face-edge run is never a verdict row.

Changing a bar's population is a rule change (owner 2026-11-20): owner question 1.

## 4. Path (question 3)

| option | work | lane-hours | decides |
|---|---|---|---|
| P1 measure | The lgfr3 arm AS BUILT (N0-N2 wired, twins green, never run): one base replay, ARM late replay, the control is registered. Read rows 3, 5, 6, 10, V1-V4, and four new lists: corridor cells and late clock by piece; pins by class; network nodes lifted more than the largest seed stand-off (S0: `lift_max_m` 19.72 against 13.81); boundary pins that are interior holes (a scratch read of the plan; no `src` edit) | 2-3 | master (a measurement; no spec) |
| P2 finish the prototype where it is | v2's T9 probe (synthetic, 1 h), then the collar yield (v2 2.5) if it passes; enter `gap:5`; a hole inside the network is corridor, not boundary (if P1 shows the dip of 2.2). If T9 refuses: collars keep out at the base mint (M1's first half, +3-4 h, two base replays as control) | 4-6 (7-10 with the fallback) | master; verdict needs owner question 1 |
| P3 integration | HECA built once on the merged code, drawn gate at the five sites, test app, the owner's sim read of T3 | 1.5-2.5 (master) | owner reads |
| B network into stage 2 | B0 read (levels known at the rewrite; where the mint decides the network's ways before any level: the held registry's `datum_pred`, or every mapped road through a sheet) 2-3; B1 mint M1 6-8; B2 profile at the rewrite, pulls M2-M3 6-8; B3 wall and bank placement (v1 2A G3) 5-6 | 19-25 | owner, after P3: it changes the base map at every airport with a seed |
| R4 road under a rigid pad | v1 2.1's cut at the pad's derivation; census of every capture first (08-30l) | 4-5 | owner question 2 |
| S stop | revert to the control | 0 | owner |

RECOMMENDED: P1, then P2, then P3. Reasons: the arm exists and has never been run; 69 %
of T3's step metres (68.84 of 100.39) are roads inside gap pieces, which the present
place owns outright; the owner asked for a prototype at one airport before expanding.
B is the architecture of the expansion round, not a third prototype round: nothing in
P1-P2 is thrown away by it (section 5).

STOP RULES FOR P1 (these, not a count, are an architecture miss): relaxed hard rows in
the last solves above the control's 574, or any relaxed row naming a network vertex
(v2 row 10); a new run over 0.5 m on a network road, or `pin_mismatch` above 0. Either
one: stop and report; the next step is B. The late clock is a tripwire, not a verdict:
over twice the control, clip the corridors to the seeds' reach before P2.

Not recommended: B before P1 (19-25 hours with no arm ever measured); S3 as a late-only
keep-out WITHOUT the T9 probe first (it is section 2.2's third consequence in one step).

## 5. Keep, move, drop

| code (lgfr3) | prototype (P1-P2) | stage-2 form (B) |
|---|---|---|
| `S/airport/ground_profile.py` | as is | as is; called from the stage-2 rewrite |
| `ground_network.py` classes, kerb witness, walk | as is; BOUNDARY narrowed to the patch outline and true holes | CARRIED and EXIT go (free things are not pins); BANK goes (collars keep out at the mint); "entered" goes |
| `ground_network_stage.corridor_split` | as is | the same body at the base mint |
| `network_levels`, `base_with_network` | as is | become one `stage2_fixed` write; the base view goes |
| `late_stage.py` hooks (`:430-441`, `:747-763`) | as is | deleted: the last stages read a base already at the network's levels |
| `--no-ground-network` arm | the matched control | stays as the measurement arm on a full replay |

## 6. Owner questions (plain; sites by landmark)

1. HOW DO WE JUDGE THE TERMINAL 3 PROTOTYPE? Today's test counts every road step over
   half a metre within 600 m of Terminal 3 on a computed surface. Five of the 39 are
   steps the sim does not draw, and several are on roads the prototype was never meant
   to touch. Recommended: judge it by what you can see in the sim on the roads in front
   of Terminal 3 (the road past the gantry, the forecourt roads, the corner we call
   AWN): each known step there gone or explained, nothing new, and a short written list
   of leftovers.
2. THE ROAD THAT GOES UNDER TERMINAL 3. About 90 m east of the gantry a ground-level
   road appears to run in under the terminal's raised forecourt and today meets a 3 m
   step at the forecourt's edge. The new road solve cannot fix this one: the raised ground is part
   of the terminal. (a) Leave it ending at the forecourt wall for the prototype, on the
   leftover list, and build an open cut under raised decks as its own job (about half a
   day) once you have seen the prototype; or (b) build the cut first. Recommended: (a).

## 7. Process

- The round ended on a stop rule read from an instrument whose own upper-bound flag the
  rule did not read. A stop rule should name the instrument's exclusions.
- Three scouts, two read lanes and two implementation lanes on this objective today; no
  v2 arm has been measured. The next step that costs least is a number, not a design.
- The lane's worktree and base pickle were deleted on report (as ruled); the base
  replay must be repeated. A base pickle a later round needs should be a registered
  frame.
- S0 counted a run "owned" when a node of an owned class lay within 12 m on its way;
  for 7 of the 30 the node at the step is itself a pin (bank 4, kerb 2, boundary 1).
  Owned should mean free at the step.
- `tools/docq.py ruling 2026-12-10c` misses on any branch but the lane's: 12-10c and
  12-10f were read from `origin/claude/lgfr3:Ortho4XP/docs/RULINGS.md` by line. This
  worktree has no `Ortho4XP/venv`; the main checkout's was used.

## 8. Verified, and not

Read here (no replay, no build): `F3/HECA.s0_census.json`, `F3/rs_ctl.json`,
`F3/nav_ctl_t3.json`, `frames/lbuild12h/gate_HECA.txt`; the code cited above. One
scratch read (not committed): `T/patch_faces.PatchAtlas.at` on `F3/HECA_auto.patch.osm`
at each run's worst step and on rings of 1.5, 3 and 6 m about it. It is a read by
distance, not a cause.

NOT verified:
- Any arm. Every "after S2 / S3" number is a projection from S0's classes.
- The three drawn readings in E3 are from b12h, another sha; -21233 and -19318 were
  never read on a drawn mesh.
- That -1393 is an airside-mouth step, and that -1090 is a road passing UNDER the
  forecourt in the real world: read from the faces beside them, not from imagery or
  `--why-hard`.
- That every level the profile needs is known inside `_stage2_rewrite` (landings: from
  `landing.py`'s header; seats: from `group_seat.py`'s header; the functions were not
  read), and that corridor cells in the base map leave stage 1 untouched
  (`stage_one_map.py:1-15` says a ribbon cannot reach a stage-1 row; not re-measured).
- How the mint would know the network's ways before any level is solved (B0), and
  that a road face cut through a groundside gap sheet at the base mint leaves every
  gap-apron part and airside node where it is (measured the other way at LGAV, 2.3 M1).
- Faces and clock of 61.9 km of corridor; the cause of `lift_max_m` 19.72; the 127
  boundary pins not read.
- lgfr2's numbers and P0's (quoted from v2 section 1 and v1 2.6).
- Lane-hour figures are estimates built on v1 section 5 and v2 section 5.
