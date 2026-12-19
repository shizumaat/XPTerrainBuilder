# YBBN deck trench (#2396): why the predicted seat and the built pack differ — review and spec, 2026-12-09

TWO-ROUND-CAP-REVIEW (RULINGS 2026-11-11c, 12-07a (8)). Objective: the drawn gate's
`deck_trench` row PASS at YBBN (owner RULINGS 2026-12-08v/x/y). Round 1 = lane l2396c
(one whole-frame lift), round 2 = lane lybbne (`claude/lybbne` b0c4e3e72, merged into
`claude/beta12-int`), which missed in the tile build (lane lbuild12). This review reads the
kept pack, the gate JSONs and three replays; it builds no tile. It follows
`docs/specs/ybbn-trench-review-20261208.md` (Stage G instruments, Stage E engine) and
replaces that spec's acceptance item 5.3.

Read at `claude/beta12-int` 6631548c4 (worktree `lybbrev`). Paths are under `Ortho4XP/`.

## 0. Verdict

1. **The object stage never plans the trench's frame.** All ten rows of the frame (the deck,
   the roof, eight barriers) are `OBJECT_MSL` rows built around their origin
   (`obj8.PlacedObject.origin_built`). The LOAD partition skips such rows
   (`src/auto_patch_v2/airport/pack_partition.py:749-755`, owner Q54 #1102: "kept on-ground
   whole"), so they are members of no rebake unit. The band cut lybbne wrote
   (`airport/trench_bands.floor_frame_plates`) has ONE caller, the unit loop of
   `airport/placement_plan.py` (1194-1198, used at 1455 / 1530 / 1574), and never sees them.
   Their only writer is `airport/terrain_shaped.row_seats` (381-424), which writes each
   `FRAME_SEAT` record whole at its `elevation` — and lybbne's patch half set that elevation
   to each row's own AUTHORED zero ("no lift", `planar/pack_deck_trench.py` module doc;
   `airport/object_floor.seat_records` 805-858). The frame is written exactly where the
   pack authored it, 3.0-4.4 m over the ground the solve built.
2. **The prediction never ran the object stage.** `drawn_gate.py --predict PATCH` without
   `--plan` reads T3 from the sidecar's `zero_m + station_tops`
   (`tools/drawn_deck_trench.py:522`), which `pipeline/trench_publication._tops` (64-99)
   derives from the solved surface ON THE ASSUMPTION that the object stage bands and seats
   the frame. It is the patch half predicting itself. T1 / T2 / T5 were unmeasured
   (`tools/drawn_check.py:1386`), and the 12-08 spec's acceptance item 5.3 ("seat agreement
   patch vs object stage per band within 0.05 m, `tools/v2_rebake_replay.py plan`",
   `docs/specs/ybbn-trench-review-20261208.md:331-332`) was not run. Run here, it shows the
   miss in 142 s without a build (section 1.3).
3. **Four more defects stand behind the first** and each alone fails the gate once the frame
   is seated; all four are measured below in replay. D1: the deck row's record carries no
   bands. D4: the object stage grades every band at the frame's largest cap, the patch
   half publishes the road plates rigid (parity 0.19-0.22 m at four end lines). T2's rest
   band is read off the wrong lines and its bar fails at the two road plates (4.26 / 4.54
   against 4.7). T3 already FAILED in lybbne's own prediction at three end lines (-0.39
   road, -0.07 / -0.07 pavement).
4. The next round is one lane, three stages, replay evidence in the PLAN form only
   (section 4). Stage 3 changes one sentence of the 12-08y mechanism (which plates are
   graded); the master records it or declines it before launch (section 3.3).

## 1. Evidence

### 1.1 The built pack (lbuild12, engine 1.50.1911)

`/Users/noah/XPTerrainBuilderData/.harness/frames/lbuild12/packs/YBBN/Orbx_A_YBBNv2_Brisbane/Earth nav data/-30+150/o4_placement_provenance.json`:
`msl_seats` for rows 13664 (deck `YBBN_Tunnel_001a.obj`) elevation 2.6, 13665 (roof
`YBBN_Tunnel_002a.obj`) 4.2, 13656-13663 (barriers) 4.5, every one `why:
object_floor_frame`. `Objects/Buildings/tunnel/` holds the two pristine files and no band
file (`*__b*`). These are the pristine `.anchor_bak` values (12-08y CORRECTION: 2.600 /
4.200).

`/Users/noah/XPTerrainBuilderData/.harness/frames/lbuild12/b12_YBBN.sites.json` (drawn,
FAIL). The deck's authored tops are +1.50 (SE side) and +2.47 (NW side) over its zero, so at
zero 2.6 they stand at 4.10 / 5.07 MSL; less the built end-line ground this is the gate's
T3 at all eight lines:

| plate (gate, 1-based) | end | built ground at the line | authored top | 4.10 or 5.07 less ground | gate T3 worst (drawn) |
|---|---|---|---|---|---|
| 1 (road) | SE | 0.39..0.60 | 4.10 | 3.50..3.71 | 3.63 |
| 1 (road) | NW | 0.94..1.21 | 5.07 | 3.86..4.13 | 3.91 |
| 2 (taxi) | SE | 1.04..1.11 | 4.10 | 2.99..3.06 | 3.22 |
| 2 (taxi) | NW | 1.07..1.12 | 5.07 | 3.95..4.00 | 4.01 |
| 3 (taxi) | SE | 0.77..1.04 | 4.10 | 3.06..3.33 | 3.33 |
| 3 (taxi) | NW | 1.02..1.09 | 5.06 | 3.97..4.04 | 4.05 |
| 4 (road) | SE | -0.25..0.04 | 4.09 | 4.05..4.34 | 4.37 |
| 4 (road) | NW | 1.01..1.18 | 5.06 | 3.88..4.05 | 4.05 |

(ground: the replay patch of section 1.3 at the published stations; the build's
`patch_to_drawn` is 64,127 nodes, 0 over bar, so the patch is the built ground.) The
"3.2-4.4 m" of the miss is the authored height, to the decimetre. T2's "2.0-3.0 m": the
authored underside (3.10 SE) less the LEDGE ground beside the end line (1.06) = 2.04; the
gate's least 2.76 / 2.04 / 2.10 / 3.01 are ledge points, not the floor (over the floor,
-5.18, the unseated slab clears 8.3 m). See 2.5.

### 1.2 The prediction lybbne quoted

`/Users/noah/XPTerrainBuilderData/.harness/frames/lybbne/ybbn_pred.json`: mode PREDICTED,
`pack_root "(sidecar frame)"`, `measured {T1: false, T2: false, T3: true, T5: false}`,
verdict FAIL with three T3 lines over bar (plate 1 SE -0.39 road bar 0.3; plate 2 SE -0.07
and plate 3 NW -0.07, pavement bar 0.05). So the prediction was a T3-only read of the
patch's own publication, and it was not a pass.

### 1.3 Replays run for this review (no build)

Capture `/Users/noah/XPTerrainBuilderData/.harness/frames/l2396c/YBBN_base.pkl`, src
6631548c4.

(a) `tools/v2_solve_replay.py --replay PKL --from planar --emit DIR --rebake-plan --verify
--site N883=-27.374364,153.120143,150 --site N881=-27.374418,153.120265,150 --site
S883=-27.376281,153.119041,150 --site S881=-27.376336,153.119172,150 --site
TRENCH=-27.375818,153.119416,150` reproduces lybbne's prediction number for number (T3
plate 1 SE -0.39..-0.16, NW +0.09..+0.11; plate 2 SE -0.07..+0.02, NW -0.05..+0.02; plate 3
SE -0.03..+0.03, NW -0.07..+0.02; plate 4 SE -0.12..+0.29, NW -0.26..-0.03; roads PASS at
the five sites, max step 0.17 / 0.08). The emitted `o4_v2_rebake_YBBN.json` shows: counts
`msl: 10`; `skipped` names `YBBN_Tunnel_001a.obj`, `YBBN_Tunnel_002a.obj`,
`tunnel_barrier_1.obj`, `tunnel_barrier_2.obj`, each "OBJECT_MSL built around its origin
(geometry below it): kept on-ground whole"; none of `dsf:obj13656`..`13665` is a member of
any of the 351 units (587 members); `authored_seats` holds the ten `FRAME_SEAT` records at
2.6 / 4.2 / 4.5, and `deck_bands` (4 pieces, zero 2.6) on the roof and the eight barriers
but NOT on the deck row `dsf:obj13664` (defect D1).

(b) THE OBJECT STAGE ON THAT PLAN: `tools/v2_rebake_replay.py plan
DIR/o4_v2_rebake_YBBN.json <tile .mesh> --graded DIR/YBBN.graded.json --tile -28 153 --runs
1 --plan-out OUT` (142 s). `OUT` holds the ten rows as `msl_seats`, elevations 2.6 / 4.2 /
4.5, `why: object_floor_frame`, and no split among them — the built pack's provenance,
row for row. The miss was visible in replay.

(c) Scratch probes on (a)'s products (read-only; `trench_bands._bands` +
`deck_plates._band_seats` fed the roof record's bands in the deck's frame, the surface the
emitted patch's faces through `tools/patch_faces.PatchAtlas`): what the object stage WOULD
seat if it planned the rows, against the published tops.

| plate | cap published | end | ground at the stations | published top | object-stage top today | parity |
|---|---|---|---|---|---|---|
| 1 | none (rigid) | SE | 0.385..0.604 | 0.290 | 0.510 | +0.220 |
| 1 | none (rigid) | NW | 0.941..1.210 | 1.257 | 1.064 | -0.193 |
| 2 | 0.015 | SE | 1.044..1.114 | 1.082 | 1.083 | +0.001 |
| 2 | 0.015 | NW | 1.073..1.124 | 1.089 | 1.110 | +0.021 |
| 3 | 0.015 | SE | 0.767..1.040 | 1.010 | 0.996 | -0.014 |
| 3 | 0.015 | NW | 1.021..1.090 | 1.024 | 1.058 | +0.034 |
| 4 | none (rigid) | SE | -0.254..0.037 | 0.010 | 0.214 | +0.204 |
| 4 | none (rigid) | NW | 1.007..1.175 | 0.977 | 0.768 | -0.209 |

Band zeros today -1.199 / -0.888 / -0.951 / -1.482 (off the deck's 2.6: -3.80 / -3.49 /
-3.55 / -4.08); counts `deck_span_graded 4`, `deck_span_over_cap 2`. The two taxi plates
agree with the publication within 0.034 m; the two road plates do not (defect D4).

The same probe on the replay tool's `--sampler graded` surface (a Delaunay over the graded
VERTICES, `tools/v2_rebake_replay.py:541-547`) reads the stations at -4.69..+1.12 and the
taxi bands' zeros at -4.50 / -4.81: it triangulates rim to floor across the wall. That
sampler cannot judge a seat at a cut's rim (section 3.2 P3).

## 2. Mechanism, defect by defect

### 2.1 M0 — the frame's rows are in no unit (the miss)

`pack_partition.py:749-755` drops every `origin_built` row at LOAD, before any planar
product exists; `part.deferred` (791) holds multi-anchor drops only, so
`extend_partition` (1055) cannot bring them back. The 12-08y mechanism ("the object stage
cuts the deck's frame and every row riding it into one band per plate") was implemented
only in the unit loop. `terrain_shaped.py:95` documents the gap in so many words: "A deck
the plan does NOT split ... is written WHOLE as OBJECT_MSL at that zero (row_seats)". Round
1's whole-frame lift worked on these same rows because it was a whole-row seat; round 2
moved the seat into a pass that does not see them and set the row seat to "authored".

### 2.2 D1 — the deck row's record has no bands

`planar/floor_decks._trench_decks` removes the decked placement from the floor's seats
(`floor_decks.py:288-294`: `seats = tuple(s for s in f.seats if s[0] not in decked) + ...`),
and `object_floor.seat_records` hands out `BANDS_KEY` by iterating `f.seats`
(`object_floor.py:828-831`). The deck keeps its `FRAME_SEAT` record (elevation 2.6) with no
`deck_bands`. `tests/auto_patch_v2/test_trench_bands2396.py` writes its records by hand
with bands on the deck, so no test crosses patch half -> record -> object stage.

### 2.3 D4 — one cap for the whole frame

`trench_bands._bands` builds the frame with `grade_cap=max(caps)` over the pieces
(`trench_bands.py:52-54`) and `deck_plates._span_grade` (389-431) grades every band at
`fp.grade_cap`. The patch half publishes the road plates rigid (`cap: None`,
`floor_decks.py:275`: graded only where the authored tilt exceeds the family's cap over
the run; the road's cap is 0.1, the tilt 0.967 m over 36.96 m = 2.6 %) and the solve gives
them rigid rows (`constraints/edge_deck.py:284-287`). The object stage would warp them to
their ground held to the TAXI cap (0.015 x 36.96 = 0.554 m rise): tops 0.510 / 1.064 and
0.214 / 0.768 against the published 0.290 / 1.257 and 0.010 / 0.977.

### 2.4 Latent on the member path (not exercised at YBBN; reasoned from code, not run)

- D2: `placement_plan` reads the 14g (3) "lands on its authored seat" verdict
  (`_lifted` / `_lands`) BEFORE `_drawn(...)` cuts the bands, and
  `placement_file._cut_and_file` keeps a `landed` row whole (`authored_seat_lands`). A
  trench row that IS a member, its pre-band record at the authored zero, would be kept
  whole the same way.
- D3: `_drawn(record, m, _plates or _trench_bands(m))` lets #2112's `frame_plates`
  (relative seat, `zero_ref None`) shadow the trench's absolute bands for a flag deck that
  also carries `deck_end_stations`.

### 2.5 The gate's T2 on a seated frame (measured on replay (a), published tops)

- Rest band. `trench_row` passes `wall_gap_m` (0.6) as `rest_m` (`drawn_deck_trench.py:741`)
  and `_under` (555-577) measures the distance to the stations' polylines, which stop one
  station short of the plate's corners. But the cut stands `wall_gap_m + half
  wall_face_max_thickness_m` = 1.6 m inside the plates' sides
  (`planar/pack_deck_trench.py:424-427`) and the wall band runs to 2.6 m. Grid points on the
  ledge count as "off the rest band": least -1.03 / -0.99 / -1.05 / -1.06 at 0.7-1.3 m
  from the line (the ground stands one slab thickness, 1.0 m, over the underside where
  the plate rests on it, which is the law: 12-08y (1) "the plates rest on their end-line
  ground"). The "through" check (`THROUGH_M` 0.05) has no rest exemption at all and fails
  on the same points (3 / 16 / 20 / 3 grid points).
- Over the cut, at 2.6 m or more from the sides: least 4.54 / 5.26 / 5.19 / 4.26 (the
  sidecar publishes `clearance_m` 4.471 / 5.263 / 5.191 / 4.191). The bar is 4.7
  (`clearance_m` 5.0 less `T2_SLACK_M` 0.3). The two road plates fail it: the floor is
  sized from the lowest end-line DEM ground (0.819, `pack_deck_trench.py:411-416`, floor
  -5.181), but the solve drew plate 4's SE line at -0.25..0.04 and plate 1's at
  0.39..0.60 to honour the rigid tilt on flat ground.

### 2.6 T3 residuals that are the surface's, not the seat's

Prediction and replay (a) agree: plate 1 SE -0.39 (road bar 0.3), plate 2 SE -0.07 and
plate 3 NW -0.07 (pavement bar 0.05). The road line's ground runs 0.385..0.604 along
5 m under a rigid top at 0.290 whose mean misfit is -0.17. At the pavement lines the patch
AT the stations is within -0.044..+0.039 of the published top (one station of plate 3 SE
reads 0.767, +0.229, in the probe and not in the gate); the gate's -0.07 is its at-line
read, extrapolated from 5 m and 10 m outside over a pavement that eases from 1.6 % to
0.6 % there (1.11 at the line, 1.19 at 5 m, 1.22 at 10 m -> 1.16 extrapolated).

## 3. The spec (one Opus lane, effort high; three stages in this order)

General rules only (RULINGS 05e/05g): nothing below names an airport, a pack, a resource or
a coordinate; every number is a law value already in the tables.

### 3.1 Stage 1 — the object stage seats every published band row

Consumer census first (RULINGS 2026-08-30l), ONE table in the PR body: every reader of
`FRAME_SEAT` records, `BANDS_KEY` and `origin_built` rows — at least
`terrain_shaped.row_seats` / `frame_zeros`, `placement_plan._floor_zero` / `_cut_decks` /
`_trench_bands`, `placement_write.dump_rows` / `_deck_ends_seated`, `gantry_seat`,
`facade seats`, `pipeline/rebake_inputs`, `pipeline/trench_publication`,
`tools/drawn_deck_trench.py` — and what each does with a row that is in no unit.

**1a. Records (D1).** `object_floor.seat_records`: every placement of a DECK_TRENCH floor
that owns a `FloorDeck` (`g.object_id for g in f.decks`) gets `BANDS_KEY` exactly like the
rows riding it; its `zero` is the bands' own `zero`. Bands are assigned from the floor's
deck ids and `f.seats` together, never from `f.seats` alone.

**1b. Per-band caps (D4).** `deck_plates._FramePlates` gains `band_caps: tuple = ()` (per
band, `None` = rigid; `()` = today's frame-wide `grade_cap`, #2112 / 18i unchanged).
`_span_grade` reads the band's own cap; a band whose cap is `None` takes no warp and its
zero is the mean over ALL its stations of ground less top (what `_band_seats` already
computes as `mean_k`). `trench_bands._bands` passes `band_caps=tuple(p.get("cap") for p in
pieces)` and drops `max(caps)`.

**1c. The writer (M0).** A write-stage pass in `placement_write.build_plan`, beside
`gantry_seats` (292-294) and before `dump_rows` (367), housed with the trench's object
half (`airport/trench_bands.py`, or a new module in `airport/` if `tools/blast.py --find`
says so). Contract:

- Input: the DSF dump, the rebake plan's `authored_seats`, the surface, the pack root,
  the set of rows the plan already wrote.
- For every record with `seat == FRAME_SEAT` that carries `BANDS_KEY` and whose row the
  plan did not cut: build the bands in the ROW's own frame (`trench_bands._bands(rec,
  (row.lat, row.lon), row.heading_deg, reach, counts)`), seat them
  (`deck_plates._band_seats`), and write the row as one body per band that holds any of
  its geometry: the authored file cut to the band with the band's warp
  (`obj8_split.split_obj8(pristine, [BodyCut(k, comps, offset, tris, None, band, warp)],
  resource, allow_single=True)`, the file-path form `group_write._cut` already uses,
  `group_write.py:245-262`), each band row `OBJECT_MSL` at the placement's own point and
  heading (12-08c/e: nothing moves horizontally) at elevation `record.elevation + dk_k`
  (`dk_k` off the bands' `zero`: the row's authored zero rides the deck's, as
  `deck_plates.split_record` does for members). A row lying in one band with no warp is a
  plain row seat at that elevation, no file. Emit `Split` / `MslSeat` records and
  provenance the way `group_write._write_row` does (372-395), `why` naming the band seat
  (never `object_floor_frame`).
- The rows it writes are added to the set `row_seats` skips. `row_seats` itself never
  writes a `FRAME_SEAT` record that carries `BANDS_KEY`.
- Refusals are seated, counted and named, never left authored: bands that do not band,
  a cut `split_obj8` refuses, or a band with no stations on ground -> the row is written
  whole at `record.elevation + (mean over every station of ground less top) - zero`
  (the frame's one zero; count `trench_rows_whole`). Only a frame none of whose stations
  reads ground stays authored (count `trench_rows_unseated`, and a note on the plan).
- The member path keeps `_trench_bands` for rows that are members. Add one synthetic
  test per latent defect (D2: a member whose record is at its authored zero and carries
  bands must be cut, not `authored_seat_lands`; D3: trench bands win over `frame_plates`
  when the record carries `BANDS_KEY`); fix each only if its test fails.

New modules are keyed in `pipeline/stage_code.CODE_MODULES`, `O4_Step_Code`,
`O4_Object_Stage_Code` (where `trench_bands` already is: `stage_code.py:197/525/1070`,
`O4_Step_Code.py:640`, `O4_Object_Stage_Code.py:385`), `provenance_code` and
`partition_code` as their twins demand.

**Synthetic twin (required, new `tests/auto_patch_v2/test_trench_rows2396.py`).** One
frame of `OBJECT_MSL` origin-built rows — a hard-deck file of four plates tilted across
the cut, a roof file over the gaps, two riders each inside one band, each row with its
own heading — over a synthetic ground with two graded and two rigid plates. It runs the
REAL chain end to end: `floor_decks._trench_decks` -> `object_floor.seat_records` ->
`rebake_inputs` -> `placement_write.build_plan` with cuts written to a tmp pack. Asserts:
(i) every row of the frame is in no unit (the fixture reproduces the partition skip);
(ii) the deck's record carries `BANDS_KEY`; (iii) no row of the frame is written with
`object_floor_frame` or at its authored elevation; (iv) per plate and end line, the
written band's top (row elevation + authored top + warp there) equals
`zero_m + station_tops` of `trench_publication.floor_keys` within 0.05 m; (v) a rigid
band's file is unwarped and a graded band's is; (vi) each rider's row stands on its
band's zero; (vii) a refused cut is written whole at the frame's one zero and counted.
The existing `test_trench_bands2396.py` keeps its hand-written records for the member
path.

### 3.2 Stage 2 — the parity instruments (what prevents "replay says pass, build fails")

The class: a prediction that reads the PATCH half's publication of what the object stage
will do, instead of what the object stage did. The rule for every seat the patch half
publishes: a prediction is only a prediction once the object stage has been replayed on
the emitted plan and its WRITTEN rows are read.

- **P1. A sidecar-only deck-trench row has no verdict.** `drawn_gate.py --predict` without
  `--plan` on a patch that publishes a deck trench prints the published T3 as "published,
  not written", sets the row's verdict to `INCOMPLETE` and the gate's to FAIL-closed
  (non-zero exit) with the three commands of section 4. `tools/drawn_check.run_predict`
  (1346-1406), `tools/drawn_deck_trench.trench_row` (733-755). A lane report may not
  quote a sidecar-only T3.
- **P2. Seat parity, a new T-row of `deck_trench` (drawn and `--plan` modes).** Per plate
  and end line: the written top (the written band rows' geometry, `_written_tops`) less
  the published top (`zero_m + station_tops`), bar 0.05 m (`authored_keep_tol_m`); and
  FAIL, named "frame row written unseated", for any row among the record's deck / roof
  / riders whose written row is its pristine row (same resource, same elevation) while
  the published tops are over the bar off its authored ones. On the lbuild12 pack this
  row reads +2.8..+4.1 at all eight lines and names ten rows. It rides the existing
  `deck_trench` registration in `check_grade.LAW_FAMILIES` (`tests/test_harness.py`).
- **P3. `tools/v2_rebake_replay.py plan --sampler patch`**: the emitted patch's faces
  (`tools/patch_faces.PatchAtlas`, the surface `drawn_gate --predict` reads), with the
  existing `--mesh-also` fallbacks off the patch. `--sampler graded` stays for timing; its
  help says it is not a seat instrument at a cut (section 1.3 (c): stations read
  -4.69..+1.12 against the faces' 1.02..1.12).
- **P4. T2's rest band is the law's.** `_under`: a grid point is ON the rest band when it
  lies within `wall_gap_m + wall_face_max_thickness_m` of the plate's SIDES that carry
  the end lines (the ring's own edges, full length — not the stations' polyline). Both
  the clearance bar and the through bar are judged off the rest band only; on it the
  ground may stand up to the slab's thickness over the underside and never over the
  top (that is T3's).
- **P5. T3's at-line read.** Where the mesh sampled AT the station lies on a face of the
  plate's own family, T3 judges that sample; the two-step extrapolation from outside is
  kept where it does not (a wall, a trench face, no face). Print both.
- **P6. T1 and T5 band for band.** After a cut a frame row is several written rows at
  one point; `_written_row` (218-228) picks the last of them. T1 compares the roof's band
  k with the deck's band k for every k; T5 reads a rider against the band it stands in.
  Run on the written copy of section 4 before reporting; fix what it shows.
- **P7.** The twin test of 3.1 is the code-level half of the same rule.

### 3.3 Stage 3 — every plate rests on its two end lines (RULE CHANGE; the master records it first)

Measured need. With Stages 1 and 2 alone the gate still fails on the surface the base
solves: T3 plate 1 SE -0.39 (road bar 0.3), T2 over the cut 4.54 (plate 1) and 4.26
(plate 4) against 4.7. All three are the RIGID road plates: `floor_decks.py:275` grades
a plate only where its authored tilt exceeds its family's cap over the run, so a road
plate keeps the pack's 2.6 % tilt on ground that is flat, and the solve half-honours it
(mean misfit -0.17 / +0.14 at plate 1's lines) by digging the road at one side.

**3a. The rule.** Replace, in 12-08y's MECHANISM, "GRADED where its authored tops differ
between the lines by more than that family's longitudinal cap over the run" by: every
plate of a pack-deck trench is seated by its two end lines, each on its own ground, the
grade between them held to its family's longitudinal cap (`FloorDeck.grade_cap` = the
family's cap, always); a plate whose two lines read one zero within the weld stays
unwarped (`deck_plates._GRADE_MIN_M`, already so). Owner 12-08y (1) says the same thing
in the owner's words: "the plates rest on their end-line ground". Change:
`floor_decks.py:275` `graded = cap`; `test_pack_deck_trench2396.py` follows. Each
plate's bend off its authored deck is listed in the report (18i (7)).

Measured on a scratch copy of the src with that one line (replay (a)'s command; nothing
committed): T3 published, plate 1 SE -0.14..-0.07, NW -0.15..-0.11; plate 4 SE
-0.12..+0.01, NW -0.03..+0.17 (road bar 0.3: four lines pass); plates 2 and 3 unchanged
(-0.07..+0.02, -0.05..+0.02, -0.03..+0.03, -0.07..+0.02). Roads PASS at the five sites
(max step 0.17 / 0.17 / 0.05 / 0.05 / 0.05; base 0.17 / 0.17 / 0.08 / 0.08 / 0.08). Hard-set
feasibility, first pass: 27 rows relaxed, all groundside (base: 41 = 35 groundside + 6
TAXI; the rigid road plates cost the airside six relaxed rows); second pass 2
groundside in both. Object-stage parity at the eight lines (probe as 1.3 (c)): +0.035 / +0.012 /
+0.001 / +0.021 / -0.014 / +0.034 / +0.010 / -0.034. Bends: plate 1 +-0.43 m, plates 2
and 3 +-0.47 / +-0.45 m (as today), plate 4 -+0.27 m over 37 m. T2 over the cut: 4.90 /
5.26 / 5.19 / **3.94** — plate 4's SE line solves at -0.35..-0.30 (base -0.25..+0.04),
1.1 m under the 0.819 the floor was sized from. NOT DIAGNOSED here: what draws that line
down (it is the outer road plate's side, beside the north ramp's open end).

**3b. The clearance is a row, not a hope.** The floor is sized at planar time from the
DEM (`pack_deck_trench.py:411-416`); nothing holds the solved end lines to it. Add to
`constraints/edge_deck` beside the trench decks' rows (268-293): for every end line of a
floor deck, one one-sided row, mean z over the line's stations >= floor z + the deck's
slab thickness + `[tunnel] clearance_m` - `deck_flush_m` (the ground the floor was sized
for). With 3a every plate's underside at a line is that line's ground less the slab, so
this row IS the clearance law. It is slack by 0.22-0.33 m on the taxi plates today and
binds on the outer road plate's low side. NOT MEASURED here. If the hard set relaxes it
or a road site moves over its bar, the lane stops and reports the relaxed head and the
blocking rows by name (`hard_feasibility.by_head`); it does not tune.

If the master declines 3a: the lane still ships Stages 1 and 2, and the report states
that the gate's T3 (plate 1 SE) and T2 (plates 1 and 4) fail in replay, by these numbers,
before any build.

## 4. Replay acceptance (the PLAN form; no tile build, RULINGS 2026-11-17r)

From `Ortho4XP/`, on the capture `frames/l2396c/YBBN_base.pkl` (or a fresh one):

    venv/bin/python tools/v2_solve_replay.py --replay PKL --from planar --emit DIR --rebake-plan --verify --site <the five sites of 1.3 (a)>
    venv/bin/python tools/v2_rebake_replay.py plan DIR/o4_v2_rebake_YBBN.json <tile .mesh> --graded DIR/YBBN.graded.json --tile -28 153 --runs 1 --sampler patch --write-pack COPY --plan-out DIR/o4_v2_placement_YBBN.json
    venv/bin/python tools/harness/drawn_gate.py YBBN --predict DIR/YBBN_auto.patch.osm --plan DIR/o4_v2_placement_YBBN.json --custom-scenery <dir holding COPY> --site <the five sites>

`COPY` is a lane-local clone of the pack (`cp -c`), deleted at report.

0. **Control, before any change** (the instrument must show the miss or the lane
   stops): the plan holds the ten frame rows as `msl_seats`, `why object_floor_frame`,
   2.6 / 4.2 / 4.5 (measured here, 142 s); the gate with `--plan` reads T3 about +3.2..+4.4
   at all eight end lines (expected: the built pack's 3.22..4.37; not run here).
1. **Seat (Stages 1, 2).** No frame row `object_floor_frame`; the deck and the roof
   written as four band rows each, the riders on their bands; P2 parity within 0.05 m
   at all eight lines (expected from the probes: within 0.035); T1 within 0.01 band for
   band; T5 eight riders ON; counts `trench_rows_whole 0`, `trench_rows_unseated 0`,
   `trench_bands_refused 0`.
2. **T3 at the eight end lines (with 3a).** Road lines (plate 1 SE / NW, plate 4 SE /
   NW) within the 0.3 bar: published -0.14..-0.07, -0.15..-0.11, -0.12..+0.01,
   -0.03..+0.17, the written tops within 0.05 of these. Pavement lines (plates 2 and 3)
   within the 0.05 bar by P5's read: published at the stations -0.031..+0.039,
   -0.014..+0.037, -0.044..+0.229 (the one station of plate 3 SE named with its
   coordinates and its face's role), -0.032..+0.037. A pavement station still over 0.05
   is reported with its coordinates, not tuned.
3. **T2 underside (with P4, 3a, 3b).** Off the rest band, least clearance >= 4.7 at all
   four plates: plates 2 and 3 at 5.26 / 5.19 (measured), plate 1 at 4.90 (measured,
   3a), plate 4 >= 4.7 (3b; 3.94 without it). No ground through an underside off the
   rest band; on it, never over the top.
4. **Unchanged.** Roads PASS at the five sites (max step <= 0.17); trench floor -5.18;
   airside thresholds and pins as 12-08 spec 5.1; the other units' plan diff empty
   (`v2_rebake_replay.py plan --plan-out` against the control's: only the ten rows
   differ) — object seating elsewhere reported by the 12-07d bar template if any row
   moves.

The integration then builds the tile once and runs the drawn gate at the same sites
(17r); the drawn `deck_trench` row now carries P2, so a pack whose frame is unseated
cannot pass T3 by accident or fail it without naming why.

## 5. Constraints for the lane

- `tools/blast.py <file>` before each edit; `tools/blast.py --find` before new code;
  ratchets (dupes, unused, layers) may not rise; no airport-specific code
  (`tests/test_no_airport_specific_code.py`); CI registry gates (windows_text_io,
  patch_env_classification, tile_failures, console); step / stage / provenance /
  partition code twins for every touched or new module.
- At most two fix iterations per target; replay evidence only, no closing tile build;
  never raise the lane cap; delete scratch builds and the pack clone at report.
- Files: `airport/object_floor.py` (1a), `airport/deck_plates.py`,
  `airport/trench_bands.py` (1b, 1c), `airport/placement_write.py`,
  `airport/terrain_shaped.py` (1c), `planar/floor_decks.py` (3a),
  `constraints/edge_deck.py` (3b), `tools/drawn_deck_trench.py`, `tools/drawn_check.py`,
  `tools/v2_rebake_replay.py` (Stage 2), tests as named. `airport/pack_partition.py` is
  NOT changed: the Q54 skip stays (an origin-built row has no feet to seat by), and the
  load partition cannot know a planar product.
- Report: the consumer census table, the control numbers of 4.0, the eight-line table
  of 4.1-4.2 (published / written / parity / T3), T2 per plate, each plate's bend, net
  lines, new public symbols, a Process line.

## 6. Not verified here

- No tile build. Every "after" number is a replay or a probe on replay products; the
  written band files were never produced (no `--write-pack` run), so `split_obj8` on
  these two files with a band and a warp, T1 / T5 on band rows (P6) and the gate's
  `--plan` path on a banded trench are untested.
- lbuild12's worktree and plans are gone; its pack and gate JSONs were read. lybbne's
  replay scratch is gone; its prediction was reproduced from the l2396c capture.
- Replay (b) ran with `--sampler mesh` on the data repo's 12-06 tile mesh (pre-trench
  ground); it shows which rows are planned, not band seats.
- D2 and D3 are read from code, not run. 3b is not run. Why plate 4's SE line solves
  1.1 m under the DEM is not diagnosed. The one low station of plate 3 SE (0.767) was
  not located.
- Whether a deck top flush with the ground over the 0.6 m ledge z-fights in the sim is
  the owner's read (12-08y (2) already leaves the gap strip to it).
