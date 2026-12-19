# Frame deck rows over a pack cut (l2432b, #2432 follow-up), 2026-12-11

Status: implemented on `claude/l2432b`. Evidence is replay only (RULINGS 2026-11-17r), from LGAV capture 1381c585b.
Sites: TrenchFloor=37.9317,23.9394,150; TrenchNE=37.93647,23.944188,150; TrenchSW=37.9264,23.9351,150.

## 1. What the brief asked, and what the evidence shows

The brief said: "the channel cut follows the deck-seated liner's floor". The evidence refutes the premise. Nothing in the channel changes.

* `Trench_01` (obj613) has **no floor plate**. None of its faces looks up near-horizontally below y −8. All 204 of its triangles are HARD_DECK deck, abutment or wall. Its lowest geometry (y −12.67…−11) is the bottoms of its walls and abutments.
  * The "2.5–2.8 m under the channel floor" is those wall bottoms, buried. A buried foot passes (owner Q4, `drawn_members.BURIED_FOOT_PASSES`).
  * With the instrument fixed (§3), the FEET row reads obj613 at p95 −1.64. Before the fix it read 9.84 m low.
* The channel floor at the crossing, 66.11–66.12 (stations s 1450–1610), is the **highest floor foot** per station (owner Q2, `channel_depth.FLOOR_AT_HIGHEST_FOOT`). Those feet are `Trench_07`'s (obj617) left-edge wall feet at the frame zero.
  * At the frame zero, `Trench_01`'s feet sit at 64.68–65.89, the vegetation at 65.17, and the hidden shell floor at 65.18. So `Trench_01` stood 0.2–1.3 m buried before its deck seat, and the seat's −1.39 adds the rest.
  * Lowering the cut to `Trench_01` would float `Trench_07`'s and the vegetation's feet, which Q2 forbids. The cut already follows the rigid frame's feet; there is no liner floor for it to follow.
* `Trench_02` at −1.3 m at TrenchNE/TrenchSW is the same Q2 reading. Its own feet span 68.92–70.28 across the corridor; the profile reads 69.53/70.28. The deck seat is not the cause.

### Consumer census: the channel floor (RULINGS 08-30l)

No reader changes. These modules read the channel floor:
`planar/channel`, `planar/channel_geometry`, `planar/channel_ramp`, `planar/channel_witness`, `planar/object_floor_cells`, `constraints/channel`, `geom/channel_declared`, `model/structures`, `pipeline/publication`, `verify/channel`, `verify/census`, `tools/check_grade`.

## 2. The defect: a frame deck row with no parts kept at the frame zero

`Trench_00` (obj611) is made only of deck slabs: three plates over two taxiway crossings 1.5 km apart. A slab is not a genuine solid component, so its unit member holds **no parts**. The plan therefore forms no body, and the row was KEPT (`no_bodies`) and written whole at the frame zero 77.352.

* Crossing 1: its slab tops stood at 77.41–77.65 over a taxiway at 76.06–76.71. That is +0.65…+1.57 m, and 1.39 m over `Trench_01`'s flush deck. The bridge fences ride the deck piece seat 76.25/76.26, so they stood 0.95 m inside it.
* Crossing 2: its top was 77.34 under a taxiway at 79.39 (−2.05 m), while its riders there stood at 79.43.

**Rule** (`airport/frame_deck_rows`). A `FRAME_SEAT` row has no trench bands, its unit member holds no parts, and the plan has not written it. Such a row is seated by the reading its riders already ride: `cut_deck_seat.cut_seats`, each deck piece over the pack's cut at that piece's zero.

* Pieces whose zeros agree within `[placement] split_tol_m` form one seat.
* One seat makes a plain row seat.
* Several seats make bands of the row along the line through their centres, cut at the middle of each gap (`trench_rows.write_bands`, shared with #2396). Each band's body is written `OBJECT_MSL` at the row's own point and heading, so nothing moves horizontally (12-08c/e).
* If the bands overlap, or no piece is seated, the row keeps the frame zero. These cases are counted as `frame_decks_refused` and `frame_decks_unseated`.

Airside: no change. The rule is object-stage only, and the patch is byte-identical (the emit is reused).

## 3. Instrument fix: `tools/drawn_members.written_zeros`

The FEET row read a body file at its row's base. It ignored the body's re-origin, the authored offset `drawn_check.body_offsets_y`, and the fact that one row is cut into several bodies. It now:

* takes the lifts;
* reads the body whose drawn vertices come nearest the foot, among the rows sharing an anchor within `ANCHOR_TIE_M` = 0.5 m;
* returns that body's base minus its lift.

## 4. Not done

* **`constraints/group_seat._door_seat`** can take an airside face that passes OVER a piece as its door line. This is not in this path. The trench groups' patch-half seats carry **no pads**: g13999 (z0 88.25, door y −12.571) and g14004 (z0 87.608, door y −11.237). They pin nothing and feed only the scorecard (O5 +11.64/+9.57).
  * Candidate guard, left for its own round: refuse an airside face standing more than a storey over `frame_z + door.y` (the shape of 12-10g).
* **Pre-existing failures this lane did not cause:**
  * FEET `channel:0`: 28 ledge/end feet of `Trench_07`/`Trench_08` float, worst +7.55 at 37.927254,23.936271.
  * TrenchFloor roads: 8.83 m on motorway −4014 / −2912 over the channel.
  * TrenchNE roads: 4.23 m on service −2143.
