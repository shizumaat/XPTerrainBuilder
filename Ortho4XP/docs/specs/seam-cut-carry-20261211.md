# Seam cut carry — a structure cut crosses the tile-seam band (2026-12-11)

Owner RULINGS 2026-12-11 (amends §38 (1)/(4), 09-13ah/am/as). Lane `lseamcut`.

## Problem (lane lkphxseam's diagnosis)

KPHX primary way −24057 leaves tunnel −1661 (the SkyTrain / T4 road tunnel's
west portal) in a trench that crosses the +33−112 / +33−113 seam at lon −112.0.
§38 cuts a ±`half_width_m` (5 m) band out of the map, drapes the DEM in it and
pins every band-edge vertex to its tile's edge line. The trench floor stands at
334.39 m; the band-edge pins at 340.37 (east) / 341.47 (west): a 6–7 m dam
across the road, 10 m thick (patch `frames/l2415fix/KPHX_on`, ways −10996 and
−11184).

## The rule

1. **CARRIED FACES.** A face whose claiming region is a *structure cut* — a
   value role that is a structure (`precedence.toml` `value = true,
   structure = true`: `tunnel_ramp`, `door_ramp`, `wall_corridor_ramp`,
   `garage_ramp`; `planar/seam_carry.carry_roles`) — is kept inside the band
   (`planar/ribbons._faces_of`); every other band face is dropped as before.
2. **SPLIT AT THE LINE.** The graticule line, clipped to the structure cuts
   inside the band, is a noding line of the arrangement
   (`seam_carry.centre_lines`), so a carried face never straddles the tile line:
   each piece's faces end on the line.
3. **FREE, NOT PINNED.** A vertex of a carried face is not a seam pin
   (`planar/build._seam_vertices`): the structure's own law grades it, in the
   one solve. Every other band-edge vertex stays a DEM `Pin` (§38 (1)).
4. **EXACT ON THE LINE.** A carried face's vertex within the identity grid of
   the graticule line takes the line's exact value as its identity key, and
   one within the grid of a mesh edge station (`k / edge_segments` degrees,
   `O4_Vector_Map.GLUE_SEGMENTS`) takes the station's exact value
   (`seam_carry.exact_keys`) — 2048 stations per degree are exact at the 11-dp
   identity.
5. **EVERY EDGE STATION IS A PATCH VERTEX.** At emit, each face edge lying on
   the graticule line gains a vertex at every edge station strictly inside it,
   valued linearly on that edge (`emit/seam_stations.with_edge_stations`),
   ONCE on the whole surface before the tile split, so both pieces carry the
   same ids, the same lat/lon text and the same `alt_abs`. The mesh's gluing
   network then finds an existing node at every station of the span (the first
   producer keeps its z, `O4_Vector_Utils.insert_node`) instead of inserting a
   DEM node into the patch edge.

The band beside the cut stays draped DEM; the cut's lateral edge inside the
band meets the drape as the trench wall meets the ground outside it.

## Why the two edges match (the past failure)

Each tile meshes its own piece. Every vertex on the shared tile edge is either
a glue station at the tile DEM (unchanged, §38) or a patch vertex that both
pieces carry with the same text. Inside a carried span there is no glue node
at the DEM (5), and no Steiner point on the outer border (`Triangle4XP -Y`),
so both tiles' edge polylines are the same vertex list at the same heights.
HARD TWIN: `tests/auto_patch_v2/test_seam_cut_carry.py` renders the pieces of
a two-face surface across a meridian and asserts (a) the two pieces' nodes on
the line are identical, station for station, (b) every station in the span is
one of them, and (c) each tile's `Vector_Map` (piece + gluing network, with
DIFFERENT DEMs on the two sides) builds the same edge vertices at
bit-identical z.

## Consumer census (RULINGS 2026-08-30l) — every reader of the band

| Reader | file | reads | ruling |
|---|---|---|---|
| band derivation | `planar/overlay.py seam_bands` | graticule ± half width | unchanged (graticule point helper moved to `seam_carry.graticule_xy`) |
| noding lines | `planar/overlay.py build_arrangement` | band boundaries | **+ centre lines** clipped to the structure cuts (2) |
| face drop | `planar/ribbons._faces_of` | band contains rep point → drop | **CHANGED (1)**: a carry-role face is kept |
| band vertices | `planar/build._seam_vertices` | vertices on band boundary | **CHANGED (3)**: carried-face vertices excluded |
| identity keys | `planar/build` vertex loop | `round(to_ll, dp)` | **CHANGED (4)**: exact line / station value for carried vertices |
| seam `Pin` | `constraints/seams.py` | `seam_vertices` | unchanged (reads the smaller set) |
| pair exemption, runway knots, zone yield, threshold yield, deck anchor, runway profile/yield | `constraints/*` | `seam_vertices` | unchanged (a structure cut has no runway role) |
| bridge / clearance ground | `planar/build` → `airport/bridge_ground`, `road_bridge_ground` | `_seam_vertices` (kept) | unchanged (reads the smaller set) |
| sidecar | `pipeline/publication` `seam_pins`, `seam_half_width_m` | pins | unchanged (carried vertices are not pins) |
| `seam_band_rings` | `model/planar.py` | written only (the bank pass is retired) | unchanged |
| tile pieces | `emit/osm_adapter.render_tile_pieces` | face mean → tile; breakline vertex in band refused | **CHANGED (5)**: stations inserted before the split; breakline refusal unchanged |
| census `seam_residual` | `tools/check_grade.py` | sidecar pins | unchanged |
| census `bank_across_seam` | `tools/check_grade.py` | bank foot within half width | unchanged |
| census 400 m seam zone | `check_grade._seam_nids` | only with no pins | unchanged |
| mesh glue | `O4_Vector_Map` `GLUE_SEGMENTS` | DEM at every edge station | unchanged — meets the patch's station vertices (first producer wins) |
| mesh border | `Triangle4XP -Y`, `O4_Mesh_Utils` patch-valued vertices | no Steiner on the border; ring vertices Dirichlet | unchanged |

## Bars (replay; the integration builds +33−112 and +33−113 once)

- KPHX: the trench floor runs through the band (the dam 334.39 → 340.37 /
  341.47 gone); seam pins elsewhere unchanged.
- Both pieces carry identical nodes on lon −112.0 inside the crossing; every
  edge station inside it present.
- Drawn gate at `kphx_seam_e=33.43495,-111.99992,30` and
  `kphx_seam_w=33.43495,-112.00025,30` on both tiles (integration).
- Single-tile airports: nothing changes (no band).

## Airside pavement and the pads it holds (#1645, lanes `lseamair`, `lseamair2`, 2026-12-19)

Owner, 2026-12-19T04:12:08Z, told that KPHX's apron cannot be legal where lon
-112 crosses it and that the fix would carry the graded apron across the line
"as allowed for tunnel ramps", verbatim: "We previous did allow trenches at the
tile edge and had success at matching them so should be on". READ AS yes to the
same treatment for apron and taxiways (the master told him so; he may correct
it). It reverses, for that pavement only, "tile seams stay locked to the DEM
(no seam-strip grading)" of the 2026-11 #1645 answer.

PROBLEM. The DEM along lon -112 climbs 1.27 m in 13 m (33.43637 to 33.43648,
-111.99995) and 0.82 m in 13 m (33.43461 to 33.43472). Beside pins on that
ground no apron or taxi limit can be met with any scenery pack.

RULE. `carry_roles` is the structure cuts AND the pavement aircraft roll on
(`law.tables.rolled_on_roles`: apron and the taxi family) BUT THE RUNWAY
FAMILY. Rules (1)-(5) above then hold for it word for word. Two additions:

6. THE RUNWAY STAYS PINNED. Its law reads the pins: the chord takes them as
   knots, a CIFP threshold yields to them (RULINGS 2026-10-26b). Its band
   faces are dropped as before, and a vertex a runway face shares with carried
   pavement stays a pin (`carried_vertices`).
7. NO SLIVER MERGE ACROSS THE LINE. Pavement grazing the line leaves slivers;
   `overlay.merge_slivers` refuses a neighbour whose shared run lies on the
   line, so no face straddles two tiles.

8. A BUILDING THE AIRSIDE HOLDS IS CARRIED WHOLE (`seam_carry.carries`). Every
   pad part (a rigid role: blocks, strips, collars, lower levels, ramp
   landings) of a building with a pad in `Registries.held`. A held block is one
   flat level set by its apron frontage, and its other parts are stated from
   that level; a band pin on any of them is a second level. KPHX Terminal 4: 38
   pins on its pad held the terminal 2.4 m low. The pad is split at the line in
   the pads' own pass (a pad moves no airside node) and
   `merge_platform_faces` keeps one face per side.

Pads no airside holds, strips, roads, lots and clearances are not carried:
their band is the DEM's and their band-edge vertices are pins, but for (9).

9. A ROAD OR A LOT ONE STRUCTURE HOLDS ON BOTH SIDES IS CARRIED
   (`seam_carry.held_ways`, lane `lrank`, 2026-12-23).  The pack's authored ground
   is carried already, so the pavement between two of its floors was pinned at the
   survey.  MEASURED KPHX: the central road (33.435149, -112.000076), pins 340.3 to
   341.3 with 337.5 on both sides; the lots on Terminal 4's upper level
   (33.434787, -112.000045), pins 342.0 to 342.3 with 343.3 on both sides.  A mapped
   road at grade (`object_floor_cells.low_roads`) or a lot (`LOT_ROLES`) is carried
   where, on BOTH sides of the line, it or pavement it runs into comes onto ground
   (his, or a pad of ours) of ONE structure at ONE level (within
   `shell_rim_ground_m`), nearer than its steepest grade (`road_max_grade`,
   `pavement_max_grade`) needs to reach the survey, and within one segment of the
   tile's edge.  Held on one side, or at two levels, it keeps its pins.

BOTH TILES, ONE EDGE. Every tile with a runway threshold builds the airport
(`driver._one_flight_build`, one at a time); a tile without one is given its
piece (`engine_v2._install_neighbour_pieces`). The second build takes the
first's solve from the stage records (`pipeline/solve_record`), in the app and
the harness alike, WHEN the solve's inputs are the same bytes. They need not
be: each build hands in its own tile's raster and composes the neighbour's
from disk, and a tile rebuilt later, or by another version, has other inputs.
So after placing its patch each build compares it with the neighbour's
installed one on the line (`emit/seam_stations.line_gap`) and WARNS with the
largest gap and its place. Nothing reuses a piece across inputs.

OPEN (a miss of the equal-edges bar, KPHX, 33.435102,-112). One solve, yet the
two pieces differ by up to 0.91 m over 2 m of the line, inside Terminal 4's
footprint. A road that passes under the held building cuts the building's
collar, and the road itself is not carried: its band face is dropped, so one
side of the line has a collar face where the other drapes the DEM, and a line
vertex of one piece is in no ring of the other. `line_gap` names it at the
build. LFPG's lat 49 shows the small form: hairline faces ending on the line leave
seven vertices in one piece only (0.11 m at most). (9) carries a road under Terminal 4 that is held on both sides; still open: a
road at another level that cuts a CARRIED pad's collar inside the band.

WHERE THE CARRIED EDGE MEETS PINNED GROUND. Inside the band the pavement's
lateral edge stands at the solved level and the ground beside it is the tile's
drape, so the difference (solved level less DEM) is taken by the mesh between
that edge and its next ground vertex. No face stands there, so no census row
prices it; the visibility bar for ground (0.5 m, RULINGS 2026-09-12y) is the
bar it is read against, in the drawn gate. At the band's edge the strip face's
next vertex is a pin, and the zone band between it and the pavement yields to
the pin (`constraints.seam_exempt`, section 38 (2)), named in the design report.

### Consumer census of the carried pavement

| Reader | today | after |
|---|---|---|
| `planar/overlay.seam_bands` | +-5 m band cut | unchanged |
| `planar/seam_carry.centre_lines` (noding) | clipped to structure cuts | clipped to structure cuts and pavement; held pads in their own pass |
| `planar/ribbons._faces_of` (band drop) | keeps structure cuts | keeps pavement and held buildings too, and a road or lot held on both sides (9); runway, other pads, zones, other roads dropped |
| `planar/overlay.merge_slivers` | merges across the line | refuses across the line (7) |
| `planar/platform.merge_platform_faces` | one pad, one face | one face per side of the line (8) |
| `seam_carry.carried_vertices` | faces whose point is in the band | faces REACHING into it (a merged pad runs on past it) |
| pad flat, weld and hold rows (`constraints/platform`, `pads`, `pad_relief`, `group_seat`) | the pad's band vertices are pins beside its datum | free: one datum by ref, both sides |
| `constraints/object_floor`, `edge_deck`, `door_pad`, `riser` | never read the band | unchanged |
| ribbon clip (`_ribbons_pass_c`) | band is no airside: a road may claim it, then is dropped | the carried airside clips the road there, as anywhere |
| `planar/build._seam_vertices` | pins of every band edge but a structure cut's | also not the pavement's, unless a runway holds the vertex (6) |
| `planar/build` identity keys | structure cuts exact on the line | pavement too |
| `constraints/seams` pins; `assembly.seam_exempt` | every band vertex | the smaller set |
| `runway_chord`, `runway_yield`, `threshold_seam`, `runway_profile` | runway pins | unchanged (6) |
| `deck_anchor`, `viaduct_floor`, `airport/bridge_ground`, `road_bridge_ground` | `seam_vertices` | the smaller set; pavement vertices are airside's own there already |
| no-step, apron, taxi and shape rows | two bodies 10 m apart | one body: the rows run across the line |
| `emit/seam_stations`, `render_tile_pieces` | stations in structure cuts | in every carried face; breaklines still cut at the band |
| sidecar `seam_pins`, census `seam_residual` | every pin | the smaller set |
| census `bank_across_seam` (bank feet in the band) | none | unchanged |
| mesh glue (`GLUE_SEGMENTS`), `-Y` border | DEM at every station | meets the patch's station vertices (first producer wins) |
| object stage | objects in the band sit on the drape | on the carried pavement |
