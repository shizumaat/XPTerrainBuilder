# YBBN pack-deck tunnel (#2396): one-miss review and round-2 spec (2026-12-08)

TWO-ROUND-CAP-REVIEW of lane l2396c (`claude/l2396c` @ 975b3051f; prior l2396b @ 61b86d01d).
Read-only review; nothing here was built or replayed. Law: `docs/RULINGS.md` 2026-12-08v/u/x,
2026-10-27c, 10-30a/b/g, 11-18i (5)-(7), 11-04a (16), 12-08n, 12-07d (bar template), 08-30l.
Owner 2026-12-08T22:06Z (relayed by the coordinator): "There should be a louvered/vented roof
over the gaps that sits nearly level with the deck".

## 0. Verdict

The cut l2396c built is close to right. The round missed on the DECK side and on the
instruments:

1. The pack's deck is authored on a 2.62 % plane (0.97 m across its 37 m). l2396c seated it
   rigidly with its HIGH side on the ground and held the pavement at that one number on both
   sides, so every plate's east edge stands 0.97 m under the taxiway / road it carries. Law
   already says what to do (10-30a flush within 0.04 m on both sides; 11-18i (7) the span
   warps to the pavement's grade); the lane built a private seat instead of the existing
   deck-over-a-pack-cut path (`planar/floor_decks`, `constraints/edge_deck`,
   `airport/deck_plates`, `obj8_warp`). No gate reads this today.
2. `YBBN_Tunnel_002a.obj` IS the louvred roof (plus kerbs and ramp fences). It has no floor
   and no wall that reaches one. It rides with the deck. The gate's "feet float +5.0..6.3 m"
   is the instrument judging a roof by the FOOT bar; "bottom-floor +4.9..6.0 m" is the CUT bar
   applied to a deck with a published clearance of 0.
3. Ways `-2340` and `-1` are the OSM airside perimeter service roads crossing the tunnel ON
   the two 13 m end plates. The 5.4 / 5.9 m "steps" are the mesh under a hard deck. But the
   road DOES step 0.67-0.97 m onto each end plate (item 1), which the road layer cannot see.
4. Not seen by any instrument: the pack's 8 crash barriers on the deck edges
   (`tunnel_barrier_1/2.obj`) were converted to on-ground rows and now lie on the trench
   floor; the north ramp starts 12.6 m under the north plate (clearance 3.7 m, law 5.0).
5. The road failure was visible before the tile build: `tools/harness/roadstep.py` on the
   lane's own `--emit` patch prints the same two FAILs in 2.6 s. It is not part of
   `--verify` and was not run.

## 1. Evidence (all measured here; paths absolute)

Products read: gate log `/private/tmp/claude-501/s/969169017360/scratchpad/t2396/ybbn2396.gate.log`,
`…/t2396/ybbn2396.drawn.json`, pack copy `…/t2396/Orbx_A_YBBNv2_Brisbane` (written DSF and its
pristine `-28+153.dsf.anchor_bak`, both dumped with DSFTool into private scratch), plans
`/Users/noah/XPTerrainBuilder/.claude/worktrees/l2396c/Ortho4XP/Patches/-30+150/-28+153/o4_v2_placement_YBBN.json`
and `o4_v2_rebake_YBBN.json`, replay patch and sidecar
`/Users/noah/XPTerrainBuilderData/.harness/frames/l2396c/YBBN_auto.patch.osm(.axes.json)`,
pre-trench patch `/Users/noah/XPTerrainBuilderData/Patches/-30+150/-28+153/YBBN_auto.patch.osm`
(2026-12-06), OSM feed `airport_small_roads`.

Tunnel frame used below: origin 153.119860094, -27.375268463, heading 207.24; `z` along the
bores (+z = north-north-east), `x` across (+x = west-north-west). Plates x -5.8..31.2.

### 1.1 The two objects (OBJ8, vertex normals)

| | `YBBN_Tunnel_001a.obj` | `YBBN_Tunnel_002a.obj` |
|---|---|---|
| size | 120 vertices, 72 triangles, all `ATTR_hard_deck` | 6542 vertices, 2690 triangles, none hard |
| extent | x -6.19..31.33, z -137.13..102.09, y 0.49..2.47 | x -30.94..31.73, z -197.89..153.74, y -1.17..2.15 |
| what | 4 slabs, each: top (normal up), 2 side faces, 2 end faces, NO bottom face | louvre slats in the 3 gaps; a kerb on the east side of each gap; fences along the ramps |
| plane | top y 1.50 at x -5.8 rising to 2.47 at x 31.2: 0.97 m in 37.0 m = 2.62 %; slab 1.0 m thick (side face y 0.50..1.50 east) | slats follow the same plane: y -1.09..-0.23 at x -5.7, -0.14..0.74 at x 31.3 |

- Slats: each a thin two-sided box 37 m long across the tunnel, pitched 45° (normals
  (0, ±0.71, ±0.71)), 0.85 m in z, one every 1.7 m: about half the plan is open.
- Pristine rows (`.anchor_bak`): `OBJECT_MSL` 2.600 (001a) and 4.200 (002a). So slat top =
  4.2 - 0.23 = 3.97 against deck top 2.6 + 1.50 = 4.10 (east): the roof stands 0.13 m under
  the deck top; slat bottom 3.11 against slab underside 3.10. The louvres fill the slab's
  own thickness. This is the owner's "louvered/vented roof ... nearly level with the deck".
- 002a's lowest geometry (y -1.17; the gate's "bottom -0.98") is the slat bottoms and the
  kerb base at the slab's underside level. There is no road floor and no tunnel wall in
  either file. (RULINGS 12-08v's "road floor x 6..19" is not in the file; its "MSL 0.906 /
  2.5" are not the pristine rows, see §8.)
- Gap kerb: at x -5.7 a face y -1.16..1.17 with a 2.5 m sloped top (y 0.20..1.17 at
  x -8..-5): it rises 1.26 m over the deck's east edge. Ramp fences: 1.0-1.4 m tall, out to
  z -198 (south) and +154 (north, fanning to x -31), bases on the same 2.62 % plane.
- Eight more rows nobody claimed: `Objects/Buildings/Misc/tunnel_barrier_1.obj` (rows
  13656-13659) and `tunnel_barrier_2.obj` (13660-13663), pristine `OBJECT_MSL` 4.49987. Each
  is a crash barrier 36.7 m long across the tunnel, 0.08 m thick, y -0.47..0.86 (0.39 m tall
  on the same 0.95 m tilt). Anchors at x 11.8..13.9 and z -136.1, -125.2 (south plate),
  -94.8, -37.7 (plate 2), 2.6, 60.2 (plate 3), 90.3, 100.9 (north plate): one along each
  plate's two gap-facing edges, 1-2.5 m inside it. Authored zero 4.50 against the plate top
  under the anchor 4.59: they stand on the deck.

### 1.2 What l2396c wrote

| item | value | source |
|---|---|---|
| frame seat | 001a `OBJECT_MSL` -1.40625, 002a 0.1875 (plan -1.401 / 0.199, `why: object_floor`) | written DSF; `o4_v2_placement_YBBN.json` `msl_seats` |
| lift | -4.00 m (deck top max 5.07 -> ground 1.07) | `pack_deck_trench.py:334` |
| deck top as seated | east edge 0.10, west edge 1.07 | zero + 1.50 / 2.47 |
| floor | -5.912 = lowest underside -0.91 less `[tunnel] clearance_m` 5.0 | `pack_deck_trench.py:130,335`; sidecar `floor_m` |
| published clearance | 0.0 | `pack_deck_trench.py:376`; sidecar `clearance_m` |
| rim beside the plates | one number, the deck's highest top | `pack_deck_trench.py:261-275` |
| barriers 13656-13663 | `conversions`: `OBJECT_MSL` -> plain `OBJECT` (drawn on the mesh under the anchor = the trench floor) | `o4_v2_placement_YBBN.json`; written DSF |
| `deck_anchors` for the plates | none | sidecar |

Patch surface across the tunnel (replay patch; patch->drawn PASS 0 of 63387, so the tile
draws the same):

| section | east rim (x -7) | deck east edge | deck west edge | west rim (x 32.5) | step east / west |
|---|---|---|---|---|---|
| plate 2, taxiway (z -66) | 1.07 `cross_connector` | 0.10 | 1.07 | 1.07 | 0.97 / 0.00 |
| plate 3, taxiway (z 31) | 1.08 | 0.10 | 1.07 | 1.07 | 0.98 / 0.00 |
| south plate, road `-1` (z -130.5) | 1.07 `service_road` | 0.10 | 1.07 | 0.21 | 0.97 / 0.86 |
| north plate, road `-2340` (z 95.5) | 0.77-0.81 | 0.10 | 1.07 | 0.16-0.19 | 0.67-0.71 / 0.88-0.91 |

(At the end plates the rim is a road-family vertex and keeps its road's profile,
`constraints/object_floor._KEEP_ROLES`, `object_floor.py:40,77`; the pre-trench patch had
that road at 1.12-1.80.)

Along the axis: floor -5.91 from z -137 to z 89; then the NORTH ramp is already climbing
under the north plate (z 89.1..102.0): -5.31 at z 95, -4.62 at z 102. The ramp is a plane
`lip - grade x distance from the far line` (`airport/walled_trench.py:201-208`), lip 0.55,
grade capped at 0.10 (`pack_deck_trench.py:347`), far line 52 m past the plate: it reaches
the floor 64.6 m in, 12.6 m under the plate. Clearance at the plate's north edge: 3.71 m
(east) to 4.68 m (west); law 5.0 (`[tunnel] clearance_m`), `[bridge] clearance_minimum_m`
4.2. South ramp: 5.0 %, from the plate's edge, 141 m: lawful.

### 1.3 Ways `-2340` and `-1`

Both OSM (`airport_small_roads` feed; negative ids are the extract's), `highway=service`,
no bridge or tunnel tag: the airside perimeter road. `-2340` crosses the tunnel at
z 93..96 (x 298 -> -85), on the north end plate (z 89.1..102.0). `-1` crosses at z -130
(x -14 -> 45 and on), on the south end plate (z -137.1..-124.1). The gate's two points are
the plate edges: -27.374374, 153.120017 = (x 31.6, z 95.2) and -27.37634, 153.119314 =
(x -6.6, z -130.8). They run AT GRADE ON THE DECK; they do not ramp down. The bores are
`-883` (`unclassified`, tunnel, x ~20.5) and `-881` (`service`, tunnel, x ~6.5).

### 1.4 The instrument run that would have shown it

`venv/bin/python tools/harness/roadstep.py <replay patch> N883=-27.374374,153.120017 S883=-27.37634,153.119314`
(2.6 s) prints `FAIL N883 ... max step 5.42 m @-27.374374,153.120017 way -28+153:-2340` and
`FAIL S883 ... 5.95 m @-27.37634,153.119314 way -28+153:-1`: the drawn gate's rows (5.42 /
5.87) from the patch alone.

## 2. Root causes

- **R1 (the miss). The plates were given a private rigid seat.** `pack_deck_trench` seats
  the whole frame by one lift and writes one rim number. The existing law for a pack hard
  deck over the pack's own cut is `planar/floor_decks` (#1883 B2, RULINGS 11-04a (16)): each
  piece is a `FloorDeck` with its own end lines, the solve holds the pavement flush at both
  (`constraints/edge_deck._floor_deck_rows`, `deck_flush_m` 0.04), the object stage seats the
  piece there (`airport/cut_deck_seat`), and frame parts standing on a piece ride it
  (`floor_decks._deck_riders`). `floor_decks.py:66` admits only `kind == SHELL`, so the new
  `deck_trench` kind skipped all of it. For a deck whose authored tops differ between its
  end lines by more than the carried pavement may climb, 11-18i (7) rules that the span
  warps (`deck_plates._span_grade`, `obj8_warp` Track). Authored 2.62 % against a taxiway.
- **R2. Riders were not read.** The 8 barrier rows are separate placements (not
  `co_placed`), pack-local, so neither the trench frame (`pack_deck_trench.py:308`) nor
  `placement_write.deck_riders_of_pack` (stock rows only, `placement_write.py:567`) carries
  them. 12-08n: supported pieces move with their support.
- **R3. The ramp plane is not clamped to the plate's outer edge** (§1.2).
- **R4. Gate roles.** (a) the sidecar publishes the trench as a plain object floor with
  `clearance_m` 0, so `drawn_check.read_claims` (`tools/drawn_check.py:303-309,327`) makes
  001a an `object_floor` (CUT bar: bottom on the floor) and 002a a `frame_member` (FOOT
  bar). Only a deck STACK's decks get the DECK bar (`:305`). (b) `drawn_roads.road_layer`
  samples the mesh under a hard deck unless the way is tagged a bridge.
- **R5. Replay `--verify` was vacuous here.** Its deck family (`verify/deck_flush.py`)
  reads the sidecar `deck_anchors`; the plates published none. The object bars need a
  written pack; `drawn_check --predict` covers stacks and `--plan` copies only. `roadstep.py`
  is separate. No instrument anywhere reads a rider that fell with its ground.
- **R6. Not a cause, a correction:** the cut does not have to meet 002a. 002a has no wall
  or floor to meet.

## 3. Answers to the launch questions

1. *Why did replay verify miss it?* R5. Fix: Stage G below.
2. *Lower 002a to the floor, or is it the tunnel's own walls?* Neither. It is the roof,
   kerbs and fences (12-08x (2): seated by the deck). It stays one frame with 001a.
3. *Ways -2340 / -1?* §1.3: OSM perimeter service roads on the end plates, at grade on the
   deck. Each end plate is a road-carrying deck and must be flush with its road.
4. *Is 5.91 m right against the pack's interior?* The interior states no floor, so the
   floor is law: 10-30g, `clearance_m` 5.0 under the deck. -5.91 is 5.0 under the LOWEST
   point of a tilted slab; with the deck level (R1) the floor is about -4.9 (6.0 m under the
   pavement). The -0.97 figure is the roof's underside, not a floor.
5. *Roof over the gaps (owner 22:06Z)?* Trench below, roof above; no pavement is held over
   the gaps (§4.2 E5).

## 4. Design

General rules only; no ICAO, pack name, coordinate or tuned threshold (05e/05g). Every
number is an existing law key.

### 4.1 Stage G: instruments (tools only; lands first, own PR; effort medium)

The lane first shows RED on l2396c's own artefacts (the replay patch, and the pack copy +
tile in `…/scratchpad/t2396` if the master has kept them), then GREEN after Stage E. A gate
that passes l2396c's build is wrong.

- **G1 `drawn_gate.py ICAO --predict PATCH --site NAME=LAT,LON[,R] [--plan PLAN]`**: the
  gate's layers on the patch surface, a PREDICTION, never a pass. Roads = `roadstep.site_row`
  (reuse; `roadstep.py` stays as its library/CLI). Objects = `drawn_check.run_predict`
  (`tools/drawn_check.py:1298`), extended from stacks to every `object_floors` record that
  publishes `decks` (G2): members from `--plan` (a written copy) else the sidecar's frame, as
  the stack rows already do. `v2_solve_replay.py --replay … --emit DIR --verify --site …`
  runs it after the verify families and prints its lines; without `--site` it prints one
  line naming the command. Index row in `tools/INDEX.md` (extend the drawn-gate row).
- **G2 roles, from the record, never from a name.** The sidecar `object_floors` record of a
  floor with decks gains `decks` (per piece: object, piece id, `ring_ll`, the two end
  lines' `stations` + `station_tops`, `family`), `roof` (frame members with no part within
  `shell_floor_min_m` of the floor: they hang with the deck) and `riders` (E2). In
  `read_claims`: a `decks` object is `DECK_ANCHOR` (as a stack's), a `roof` object takes
  the deck bar too and the T1 row, never FOOT. A member with feet at the floor stays
  `frame_member`. Twin in `tests/test_drawn_check.py`.
- **G3 the deck-trench rows** (new library `tools/drawn_deck_trench.py` beside
  `drawn_members.py`, called from `member_rows`; drawn and `--predict` alike; twin
  `tests/test_drawn_deck_trench.py`, synthetic DSFTool text):
  - T1 ONE FRAME: each roof member's written zero less its plate band's written zero =
    the authored difference, bar 0.05 m.
  - T2 CLEARANCE: under every plate on a 2 m grid, underside as written less the mesh
    >= `[tunnel] clearance_m` - 0.3; and the mesh never over a plate's or roof member's
    underside (stack D4, -0.05).
  - T3 END LINES: every station of both end lines of every plate: the plate top as drawn
    (the written file, warp included: `drawn_site`'s OBJ-as-drawn reader) against the mesh
    one `[bridge] abutment_sample_step_m` outside: bar 0.05 m where the patch face there is
    an airside pavement role, 0.3 m on a road face, 0.5 m else (stack D3r / D3g precedent).
    Predicted form: the station's patch level against the patch surface outside, and the
    `deck_end_flush` rows.
  - T5 RIDERS: every PRISTINE `OBJECT_MSL` row standing on a plate of the record
    (`frame_riders._stands_on`'s witness on the authored rows) is written at the plate
    band's displacement, bar 0.05 m; a rider written as a plain `OBJECT` over the cut FAILs
    "fell into the cut".
- **G4 roads under a deck.** `drawn_roads.road_layer` takes the claimed deck rings
  (`decks[].ring_ll`); a sample inside one reads nan, as under a mapped bridge
  (`_under_bridge`, `drawn_roads.py:246`), and only where the record carries a T3 row for
  that ring, so nothing becomes unjudged: the crossing is judged at the ring by T3.

Expected RED on l2396c's products: T3 FAIL on every plate's east end line (0.97-0.98;
south plate west 0.86; north plate 0.67-0.71 east, 0.88-0.91 west), T2 FAIL under the north
plate (3.71 m), T5 FAIL 8 of 8, T1 PASS, roads PASS at the two deck crossings.

### 4.2 Stage E: engine (effort high; one lane; replay on `frames/l2396c/YBBN_base.pkl --from planar`)

Keep from l2396c: the witness, the footprint, the open ends, end-witness 8
(`planar/end_witness.py`), the `field_region_for(trenches=…)` wiring, the south run-on.
Delete from `planar/pack_deck_trench.py`: the frame lift and the whole-frame `seats`
(`:334`, `:369`), `_rim_tops`' deck number (`:261-275`; the rim law keeps only the ramps'
ground rim), `clearance_m=0.0` (`:376`).

- **E1 The plates are floor decks.** `planar/floor_decks.floor_decks` admits
  `kind == DECK_TRENCH` beside `SHELL` (`floor_decks.py:66`). Where
  `facing_contacts(every=True)` finds no pair because pavement rings the piece
  (`airside_deck_seat.py`, "a ring wholly surrounded by pavement … are not": true only
  when nothing passes under it), a deck-trench piece's end lines are its two sides ALONG
  the floor's bores: the ring stations (every `abutment_sample_step_m`) whose outward
  normal lies across the bore direction. One helper beside `facing_contacts`; `_end_pair`
  unchanged. Tops per station (`_top_at`). Family from the carried route
  (`deck_bridge._routes_across`): `taxi` on the two 61.5 m plates, `road` on the end plates
  (the pavement predicate's `carried=ROAD_ROLES` arm already exists, `floor_decks.py:93`).
  `_spans` passes as is (tops within `shell_flat_m` 1.0: 0.97; 5 m over the floor).
- **E1b Graded, not rigid (11-18i (5)-(7), general rule).** `FloorDeck` gains
  `grade_cap: float | None = None` (None = today's rigid rows; LGAV unchanged). It is set,
  to the carried family's longitudinal cap, when the piece's authored `|top_b - top_a|`
  over the run between its end lines exceeds that cap (2.62 % against the taxiway cap; the
  end plates against the service-road cap: set only if over it). `_floor_deck_rows`
  (`edge_deck.py:254`) then emits `_graded_rows(pid, ends, lines, cap)` (`edge_deck.py:713`)
  in place of `_rigid_rows`: each end line flush across itself at the level the airside
  solve builds, the pavement's rise between them within the cap. On flat ground both
  end lines land on the taxiway's own level: the deck is level and the taxiway is not bent
  (airside is king).
- **E2 Object stage: bands, warp, riders.** The frame (001a + 002a) is cut by
  `airport/deck_plates` as a deck authored in disjoint plates (4 plates in order on one
  axis, gaps 27.5 / 35.8 / 27.0 m wider than `[placement] rigid_reach_m`): one band per
  plate, band lines at the gap middles, every member cut with it (the louvres of a gap
  split at its middle; the ramp fences go with the end bands). Each band is seated by its
  own end-line stations and, where `grade_cap` is set, warped straight between its two end
  lines by `_span_grade` (`deck_plates.py:377`; `obj8_warp` Track: x and z never move). The
  inputs `deck_plates` needs (`plate_stations`, station tops, `grade_cap`) are published
  for a `FloorDeck` exactly as a span-cut `DeckBridge` publishes them
  (`airport/object_floor.seat_records`, `pipeline/rebake_inputs`); `cut_deck_seat`'s
  `end_ground` must read the same end lines (it re-derives them with `facing_contacts`
  today). RIDERS: `floor_decks._deck_riders` covers frame members; add the separate
  placements: an `OBJECT_MSL` row, stock OR pack-local, whose anchor stands over a deck
  piece of the floor and whose authored elevation is the piece's authored top there within
  the deck-rider contact (`frame_riders._stands_on`; the tolerance `deck_riders_of_pack`
  already takes, `placement_write.py:506`) joins that piece's band: moved and warped with
  it, written `OBJECT_MSL`, never converted. Published in the sidecar `riders` (G2). The
  lane report lists each band's bend off its authored deck (11-18i (7); expected 0.97 m in
  37.0 m).
- **E3 Floor and section.** Floor flat at `min over plates (end-line ground) - slab
  thickness - [tunnel] clearance_m` (10-30g; thickness = plate top less its lowest
  hard-deck vertex at the same plan point, 1.0 m): about -4.9 here. Under every plate and
  every gap the floor is level: no ramp plane enters the plates' extent (E4). Walls: see
  owner question Q1; until answered, vertical, `[tunnel] wall_gap_m` (0.6 m) inside the
  plates' side lines so slab and slat ends rest on the rim (10-30b's "the deck still rests
  on ground at its edges").
- **E4 Ramps.** The ramp's toe is the outermost plate's outer edge (fix R3: clamp the
  plane, or build it from the toe). Grade: `ramp_grade` 0.05 as built today; steeper only
  where the roads' own run cannot hold it, never over `ramp_max_grade` (10-08c/d). Where
  the pack interior's fence run is shorter than the climb needs, each mapped road leaving
  the far line runs out along ITS OWN line, straight or curved, in its own width
  (`geom/ramp_profile.runout_profile`, the strip `airport/deck_stack._runout` already
  builds): this replaces `_run_on`'s straight-only test (`pack_deck_trench.py:184-224`) and
  gives the north end its two ramps (`-884` straight, `-2338` curving west; owner 12-08u).
  With the E3 floor the north needs 5.48 m: 110 m at 5 %. The far-line residual (0.32 m on
  `dsf:pol130` / `dsf:pol2834`) goes with the fan lip; bar 0.5 m ground there.
- **E5 The gaps.** The pack lays a 37 m pavement strip along the whole tunnel
  (`dsf:pol3223` / `dsf:pol3226`, classified `junction` / `cross_connector`), over the gaps
  too. Inside the trench footprint, between two plates, under a co-placed roof member
  (`_gaps_spanned`, `pack_deck_trench.py:105`), and crossed by no apt.dat runway or taxi
  route (`_routes_across`), that strip is the tunnel's roof cover, not airside pavement:
  no cell, no deck row, no rim held at deck level beside it; the ground beside a gap keeps
  its own level. A gap a taxi route DOES cross refuses the trench there and is named
  (airside is king). The mesh under a gap is the trench floor.
- **E6 Records.** The floor's sidecar record carries `decks` / `roof` / `riders` (G2) and
  the real clearance; each plate also publishes its `deck_anchors` end lines, so
  `verify/deck_flush` and the `deck_end_flush` census read it (R5).

### 4.3 Consumer census first (RULINGS 08-30l)

`deck_trench` is a new region kind and `grade_cap` a new field. Before code, ONE table of
every pass reading `ObjectFloor.kind / .decks / .riders / .seats / .rim_tops / .open_ends`
and `FloorDeck`, with what each does for a deck trench. Known rows:
`planar/object_floor_cells` (`:97` faces by kind, `:217` the stage), `planar/floor_decks:66`,
`planar/structures` (`:367` trenches, `:417` open ends), `planar/end_witness:106,141`,
`planar/structure_approach:457`, `constraints/object_floor` (rim law, `_KEEP_ROLES`),
`constraints/edge_deck:254`, `constraints/deck_lines:128`, `airport/object_floor.seat_records`
-> `pipeline/rebake_inputs` -> `airport/cut_deck_seat`, `airport/deck_plates`,
`emit/wall_weld`, the sidecar writer, `verify/deck_flush`, `tools/drawn_check.read_claims`,
`tools/harness/drawn_roads.floor_rings`. Check heightfield emittability of the banded,
warped frame (vertical faces stay vertical under the Track).

## 5. Acceptance

Sites: the lane's five (`N883`, `N881`, `S883`, `S881` = the bores' mapped ends, about
-27.374367, 153.120144 / -27.374425, 153.120269 / -27.376280, 153.119046 / -27.376338,
153.119172; `TRENCH` = mid tunnel, about -27.375356, 153.119665), R 150 m.

Replay (the lane stops here, 11-17r), on `frames/l2396c/YBBN_base.pkl --from planar`:

1. `--verify`: every family zero, and `deck_end_flush` now READS 8 end lines (4 plates x 2):
   0 stations over 0.04 m.
2. `drawn_gate.py YBBN --predict <emit patch> --site …` (G1): roads PASS at the 5 sites;
   T1, T2, T3, T5 PASS (T5: 8 of 8 riders; T2: >= 4.7 m under every plate).
3. 12-07d template: airside movers <= 0.5 m against the l2396c capture's control, no new
   airside violation, thresholds on pins; seat agreement patch vs object-stage per band
   within 0.05 m (`tools/v2_rebake_replay.py plan` on the replay's graded output);
   groundside rows listed, not gated.
4. Ramps: toe at the plates' outer edges, grades <= 0.10, the grade and length of each
   named; north far line within 0.5 m of its ground.
5. Twins: `test_pack_deck_trench2396.py` (deck pieces, graded rows, clamp, per-road
   run-out, gap cover, riders); LGAV `Trench_00` rows byte-identical with `grade_cap` None.

Integration (once, merged code): `build_airport.py YBBN --tile -28 153 --pack-copy`, then
`drawn_gate.py YBBN --tag T --site N883=… N881=… S883=… S881=… TRENCH=… --against <ybbnctl>.json`:
PASS, no MOVED. Then the owner's sim read.

Build-time: planar + a few deck pieces; solve + rows on 8 end lines; object stage cuts two
files (2,762 triangles) into 4 bands and 8 riders. No budget crossing expected; ledger
tripwire only. Report net lines and new public symbols (expected: `FloorDeck.grade_cap`,
one end-line helper, `tools/drawn_deck_trench.py`).

## 6. Owner questions (intent), with recommendations

- **Q1 Walls or banks?** 10-30b says a hard-deck bridge with no pack walls gets the road
  width and sloping banks; 12-08v says a trench. The pack models no tunnel walls. l2396c cut
  vertical faces the full 37 m width. Recommend: vertical faces, set 0.6 m inside the roof's
  edges (so the slabs and louvres rest on ground), for the first sim read; banks would show
  as slopes through the louvres and on the open ramps between the pack's fences.
- **Q2 The pavement strip in the gaps.** X-Plane drapes the pack's own pavement polygon on
  whatever ground is there, so in the three gaps it will lie on the trench floor and walls,
  seen through the louvres (about half open). Recommend: accept for the first read (it is a
  road down there); if it reads badly, a follow-up clips that polygon out of the gaps in the
  pack copy (the engine already cuts pack pavement out for generated decks).
- **Q3 Ramp length.** The pack's ramp fences end 61 m (south) and 52 m (north) past the
  portals, which fits a 10 % ramp. Standing law builds road ramps at 5 % where the road has
  the run: 141 m south (as built), about 110 m north, the outer half unfenced. Recommend:
  keep the law's 5 %.

Not questions (existing law applied): the deck is levelled to the taxiway by warping the
copy (11-18i (7)); the crash barriers ride the deck (12-08n); the louvre roof rides the
deck (12-08x).

## 7. Constraints for the lane

Never raise the lane cap; delete scratch builds on report. `tools/blast.py` before each
edit; `ratchets.py` dupes/unused/layers may not rise. CI registry gates named in the brief
(`windows_text_io`, `patch_env_classification`, `tile_failures`, console). `stage_code.py`
`CODE_MODULES` for any module newly read by a stage. At most 2 fix iterations per target.

## 8. Not verified here

- No replay or build was run: whether `floor_decks` + graded rows + `deck_plates` compose on
  a `deck_trench` floor as E1-E2 say is read from the code, not measured. First lane step:
  `tools/v2_solve_replay.py --replay frames/l2396c/YBBN_base.pkl --from planar --emit … --verify`.
- The capture pickle was not loaded: "no taxi route crosses a gap" (E5) and the plates'
  families are read from the patches and the 12-08v text, not from apt.dat row 1202.
- Whether the placement plan would already carry the pack-local barriers once the plates
  are planned deck bodies (E2 asks for the explicit rider rule either way; T5 decides).
- `dsf:pol3223` / `dsf:pol3226`: their DSF definition (which `.pol`) was not resolved; the
  engine's `dsf:polN` numbering is not the plain `BEGIN_POLYGON` count.
- RULINGS 12-08v quotes `OBJECT_MSL` 0.906 / 2.5 and "deck top 3.5 m"; the pristine
  `.anchor_bak` in the built copy reads 2.600 / 4.200 (deck top 4.10..5.07). The ruling's
  figures were probably read off an already re-seated install. The ruling's sense is
  unaffected; the record should be corrected by the master.
- The control `ybbnctl` JSON path and the lane's exact `--site` coordinates were not found;
  §5's coordinates are the bores' mapped ends computed from the feed.
- Drawn values at the plate edges are the replay patch's (patch->drawn 0 of 63387 over the
  bars); the tile mesh was not sampled separately.
