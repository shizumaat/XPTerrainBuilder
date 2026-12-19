# Bridges keep the bridge code inside the outline groups: restore the row authority the object grouping bypassed (Fable scout lbridgegroup-spec, 2026-12-18)

Design only; nothing built. Read on `origin/claude/project-thread-bail0q` 0eb798fe5 (app 1.0.629).
Law: RULINGS 2026-12-04a (5)/(6), 12-04c, 09-13cn, 12-13a/d/f, 12-14c/d, 12-15e, 12-17a (7), 12-17b,
11-27a/b, 11-30h, 12-12c/e/j/k, 12-07d (bar template). Issues #2445 (SPJC), #2446 (CYYZ), lane
lkatlbridge (KATL g2). Paths under `Ortho4XP/src/auto_patch_v2/` unless said. Owner 2026-12-18T06:18Z:
"We had bridges working pretty well before the change to object grouping ... why we appear to no
longer be recognizing them as bridges". This spec answers that and RESTORES the earlier behaviour; it
adds no recognition rule and no threshold.

## 0. Findings (measured; every plan named is a registered or lane frame, read-only)

F1 THE BRIDGES ARE STILL RECOGNISED. The bridge readers are unchanged and still admit them: KATL
   control log (`frames/lkatlbridge/rep/B_KATL/log.txt:68-87`) reads 5 kept decks (Bridge4, Bridge1_001,
   Bridge6 x2, Bridge12), Bridge1 "kept, predicted seat 308.691", end b "graded: gap 6.92 m over 143 m
   at 5.00%"; CYYZ's 12 rows carry `plate_kind "deck"` and a published zero (`anchor_zero`) in the plan
   (`frames/lcyyztun2/rep/A_CYYZ/o4_v2_rebake_CYYZ.json`). What is lost is the SEAT: the object stage
   writes the row at its group's zero instead.
F2 WHAT THE GROUPING CHANGE BYPASSED. The only thing that sends a row to the bridge code at the object
   stage is the CLASS OF THE GROUP its parts sit in: `airport/group_write.py:98` `_CHAIN_CLASSES`,
   `:414-431` `_route` ("chain_excepted" if ANY part's group is long_connector/bridge/pit/shell; else
   "rigid" if any part's group is building/isolated). `_route` is byte-for-byte the same before and
   after the outline groups (1aabe5045^ vs HEAD). The class is one per group with ALL-MEMBER tests
   (`airport/group_record.py:248-278`: a free bridge's member, or every member in an all-deck frame,
   or every member `elevated_deck`). Under the 3D touching groups (12-08l) a deck's own parts stood in
   groups of their own, so the row reached the chain:
   - KATL 12-09 (`XPTerrainBuilderFrames/lportalroad/o4_v2_rebake_KATL.arm.json`): `Katl970_Bridge1_001`
     in g124389 `soft` (no group zero; kept zero 308.6913), `katl414_road_bridge1_*` in g124422 `pit`
     with its portal, `Katl977_Bridge4` g124387 `bridge`.
   - CYYZ 12-08 (`frames/lb12g3c/rebake_lb12g3c_CYYZ.json`): `Bridge_Taxiway_T` had parts in g13940 and
     g13943, both `bridge`, so the row was `chain_excepted`.
   The outline groups (RULINGS 12-13a; 1aabe5045 12-12, 1e40c797e 12-14) draw ONE group round
   everything that overlaps in plan: the deck, its wing walls, its piers and any ramp touching it. One
   non-deck row makes the all-member tests fail, the group is `building`, and G4 writes every row
   rigid at `z0 + offset`. Nobody decided this; 13a never said a bridge becomes a building.
F3 SIZES (G4 written origin `z0 + Member.offset_m` against the structure's own published zero):
   | airport (plan) | group | rows | G4 − structure zero |
   |---|---|---|---|
   | CYYZ A_CYYZ 0eb798fe5 | g13933 (43.66993,-79.62610) | Bridge_Taxiway_T; De_Ice_tx_T, _b, _c | +7.04; +14.56 x3 |
   | CYYZ | g13953 (43.66694,-79.62464 = #2446's site) | Bridge_Taxiway_M; De_Ice_tx_M_b, _d | +7.04; +7.09 x2 |
   | CYYZ | g13952 (43.67864,-79.63874) | Ponte_FA; Bridge_Infield_b | +5.08 x2 |
   | CYYZ | g13955; g13958 | De_Ice_tx_M_a; M_c | +2.34; -0.01 |
   | KATL B_KATL 0eb798fe5 | g2 (33.63710,-84.45767) | Katl970_Bridge1_001 (kept 308.6913) | -4.89 |
   All five CYYZ groups hold ONLY structure rows (no building). The same numbers stand on ce074b046
   (1.0.628; `rep/C_CYYZ`) and on lsweepA's 12-16 replay: #2446 is not a 1.0.629 regression; it dates
   from the outline groups. Lane lcyyztun is bisecting the sim-visible date; this table does not
   replace that.
F4 KATL g2 on the lane's own measurement (`frames/lkatlbridge/s/meas.py`, re-run by this scout):
   control Bridge1 ends -1.69 / -4.83 m against the drawn ground; with the kept seat (reverted arm
   A1_KATL) -0.04 / +0.07. The group also minted 47 pad rows (`building23`, `building124*`, y -2.305)
   under the viaduct (ground 308.50 flat at end a against 311.74 without them): a pad under a bridge.
   `Katl971_Bridge2_001` (candidate deck, "no spanning evidence") and `_000` are the group's other
   two rows; its frame's anchor differs from Bridge1's by AGL 7.0 m (`offset_m` -7.0), the lane
   reports the decks meet flush at that relation (not re-measured here).
F5 `deck_kind` IS NOT A BRIDGE TEST. `signature` + "road_bridge" evidence marks 64 of 71 rows of KATL
   g124446 (terminal F), KPHX g51051 (T4, 37 rows) and g5761 (30 rows incl. skytrain tracks); and
   `elevated_deck` is true on most terminals. Both reverted fixes of lkatlbridge used such a wide
   key. The only safe key is a row a bridge READER admitted with a seat (F1).
F6 STRUCTURE ROWS IN MIXED GROUPS that are attached to their building and are right today: KLAX g6642
   `Road_Bridge_2` (overpass plate; its own seat would be 34.210 "on the road beneath", the group
   writes 36.352; both its ends are stubs 6.76 / 10.05 m over the ground, `end_beyond_reach`: it is the
   terminal's upper roadway), `Tracks`, g684 `Metro_Station_2`. 09-13cn's SPJC viaduct is the same
   kind. A blanket "structure seat wins" would drop Road_Bridge_2 by 2.14 m off the terminal.
F7 NOT BRIDGES BY THE WITNESS (13r: stay on today's path; listed, not changed): KPHX `BridgeEast8`
   (W2 cover 0.50 < 0.60), CYVR `BS1`/`BS3`/`BS1A` (W7 joint, run-on 120 m), LGAV `Bridges1_00` (W2
   0.32; it carries an overpass plate and its parts sit in 21+ building groups, cut per group).
F8 One site already keeps this law for the ground: `airport/unit_perimeter.py:181-205` leaves a map
   holding a row "seated elsewhere" without a grade interval, fed by `pipeline/rebake_inputs.py:633`
   `_elsewhere` (plates, free decks, authored seats; #2363). G4 and the group seat never got the
   same reading. Lane lcyyztun's unpushed d5f40803d (`claude/lcyyztun2`) applies it to a group made
   ONLY of such rows; this spec is the general form and should absorb that commit, not compete.

## 1. Rules (one authority per row; "B" = bridge rule)

B1 STRUCTURE ROW. A placement row is a structure row when a structure reader ADMITTED it with a seat:
   it carries a published plate of a bridge kind (`deck`, `overpass`, `edge`, `free`, `cut_bridge`),
   or a kept record (`_kept_published`, `rebake_inputs.py:124`), or it is a member of the frame of
   such a row that the chain already seats with it (deck riders, wing walls and De-Ice walls riding
   a deck plate, the `one_zero` own-class tags `bridge` / `long_connector` / `pit` of
   `placement_plan.py:1316-1330`). Tunnel shells, portals and entrances are the `pit` half of the same
   set. ONE derivation: `_elsewhere` split by kind (`bridge` / `pit`), read by every consumer of §3.
   Never `deck_kind`, never `elevated_deck`, never a name. A deck no reader admitted (F7) is not a
   structure row.
B2 A GROUP OF STRUCTURE ROWS ONLY is no building group: class `bridge` (any bridge-kind row) or `pit`,
   no group zero, no pad, no door line, no level; the chain seats each row by its reader (taxiway
   bridge: roof flush with the route, 11-27b; kept / free road bridge: its kept or land-end zero and
   graded ends, #2065 A3; cut bridge and portal: the cut's frame, 12-04a (6)). This is F3's whole
   table and KATL g124442. CYYZ's bridges are linked to no building, as the owner says: B2 alone
   restores them.
B3 A STRUCTURE ROW IN A GROUP WITH A BUILDING is FREE-STANDING or ATTACHED, by its ends, which the
   bridge code already reads (`airport/bridge_end_state.py`, witness W7):
   - ATTACHED: an end that is not a land end -- a W7 joint, a `held: end_at_pack_solid`, or a stub end
     listed `end_beyond_reach` -- lies within `[placement] footprint_touch_m` (0.5) of the plan of a
     NON-structure row of the same group. The deck continues into the building.
   - FREE-STANDING: every end is a land end (flush, graded, governing), or its non-land ends meet only
     other structure rows.
   A taxiway bridge (plate `deck`) is always free-standing: airside is king, its roof is the route's.
B4 FREE-STANDING: the bridge code seats it (B2's seats) although the outline joins it to the group; the
   group keeps every other row. If the row's structure seat and `z0 + offset` differ by more than the
   bar (0.05 m both paved, else 0.5 m) the pair is LISTED (`bridge_parts_from_group`), never averaged.
B5 ATTACHED: the row stays rigid with its group at the author's relative height (13d, 12-15e (3),
   09-13cn (1)): G4 writes it as today. But it is a follower: it is never the group's root (12-17a
   (7) already says so for "any other member standing on piers"), never a level or door-line
   witness, and its plan past the abutment is never padded (B8). Its LAND ends are group contacts at
   a fixed authored height (12-04a (4), "bridge deck-end style"): the ground and the road come up to
   the deck end (B7). This is #2445's law: the road deck stays on the terminal.
B6 CHAINED RAMP (KATL Bridge2), no new threshold: a row with a deck plate of its own (`deck_top_y`
   set) that no reader admitted joins an admitted FREE-STANDING bridge as one bridge (22o) when
   (a) its ring is within `footprint_touch_m` of the admitted deck's ring, (b) their driven surfaces
   meet within `[bridge] deck_flush_m` (0.04) at the shared edge at the pack's own relative height
   (same anchor, or the rows' AGL relation), and (c) a mapped way the admitted deck carries runs on
   across that edge. It is the existing stub join (`bridge_witness` `joined`, spec 2065 A1) allowed
   across frames. Its zero is the host's plus that relation; its other ends take end states like any
   kept deck. A guideway member (`airport/pier_line.guideway_members`, 12-17b) is never a ramp, and
   with no admitted host there is no chain (KPHX has 0 kept and 0 free decks: the skytrain cannot
   join anything).
B7 ENDS.
   | end | weld |
   |---|---|
   | land end, free-standing road bridge | existing #2065 A3 rows: ground held in [zero + top - flush, zero + top] on the end line and slab, road vertices on the end line weld (11-27a (5)), the carried road ramps at `ramp_grade` 5 % (rail 1.25 %); a gap the road cannot close is LISTED, never a step (12-12e) |
   | land end, attached bridge | the same rows with zero = the group's seat + the row's offset (group seats precede roads, 12-12k; weld unconditional, 12-12j) |
   | joint onto its building | nothing to weld: rigid, exact |
   | joint between two groups at different displacements | the existing long-connector cut and warp (12-04c, `connector_warp`); 09-13cn (1) |
   | taxiway bridge | 11-27a (ring, end strip, apron, weld full width) and 11-27b (flush past the end lines); unchanged |
   | tunnel mouth / shell | 11-30h (ground welds to the mouth's back); in a group with a building it stays a rigid member (12-14c), alone it is `pit` (B2) |
B8 PADS. No pad piece under a free-standing bridge (its plan leaves the group's pad outline through
   `geom/cluster_outline.pad_shade_extra`, the one union 12-15e/f already use). Under an attached
   bridge 12-15e stands as ruled (hole only where a road or rail passes under); widening that is
   owner call O2.
B9 PIERS. Unchanged: a warped deck's floating foot stretches at most `[deck] pier_foot_stretch_max_m`
   3.0 (#2144 P2), a guideway's however far (12-17b ADDED (b)); a rigid bridge's piers are met by the
   ground under them (kept stack shadow), a foot left more than 0.5 m off is listed.
B10 OUT OF SCOPE, boundary only: guideways and line nodes (12-17b, lanes lguideway*); a row both a
   guideway member and a structure row goes to the guideway.

## 2. 09-13cn and 12-04a (5), reconciled

Two different questions. 12-04a (5) says who SEATS a long deck on piers and that it does not make a
building group (no root, no pad, no level): B2, B4, B5's follower clause. 09-13cn (1) says when its
HEIGHT is tied to a building: "a body whose every contact chains into one unit is that unit's member
however long", cut only when its ends touch two different units. "Joins a building group only as a
connector where it touches it" is the attached end of B3. So: free-standing -> bridge code alone;
attached to one group -> held at that group's height, ground brought to its land ends (09-13cn's
"+1.56 m fill at the abutment" is exactly a graded end); between two groups at different heights ->
cut and warped (12-04c). SPJC's access-road viaduct stays the terminal's; KATL Bridge1 and CYYZ's
taxiway bridges, which touch no building, go back to the bridge code. 09-13cn's "one unit and open
ground = connector" survives only as the fallback when no legal grade reaches the land end (O3).

## 3. Consumer census (RULINGS 08-30l): every pass reading group class / kept_bridges / the structure set

| # | reader | reads | today | change |
|---|---|---|---|---|
| 1 | `airport/group_record.py:248` `_classes` | free_bridges members, all-deck frames, `elevated_deck` | per group, all-member | B2: + a group of kept-bridge rows only (pack stage knows kept/free) |
| 2 | `airport/group_record.py:936` `with_planar` | planar adapted parts, `EXCEPTED` | drops excepted groups' maps | B2 for planar-read plates (deck, overpass, cut_bridge, edge); B4/B5: structure rows' maps leave the group's `under_keys` |
| 3 | `airport/group_routing.py:66-102` `_excluded_members` / `_adapted_pids` | structures, basins, object floors, terrain-shaped | parts left out of contacts and seat | + bridge-kind structure rows (the hook that already exists for "another rule seats it") |
| 4 | `constraints/group_seat.py:536-545` | records, `isolated` | seats building groups | no code; reads 2-3. The seat must not read a deck's walls as standing on the route it carries (lcyyztun d5f40803d's finding) |
| 5 | `airport/group_frame.py` root choice | `pier_line.guideway_members` | guideway never root | + attached and free-standing structure rows never root (12-17a (7)) |
| 6 | `airport/group_write.py:414` `_route` | part's group class | class only | B4: a free-standing structure row -> `chain_structure`; B5 attached -> `rigid` as today |
| 7 | `pipeline/rebake_inputs.py:124` `_kept_published`, `:149` | `Airport.kept_bridges` | publishes kept zero | unchanged; its zero is now the seat again |
| 8 | `pipeline/rebake_inputs.py:633` `_elsewhere`, `:812` | plates, free decks, authored | perimeters only | THE derivation site: split by kind, + kept; returned to 2, 3, 6, 9 |
| 9 | `pipeline/rebake_inputs.py:808` published records | record `cls` | pack-stage class | publish the B2 class (lcyyztun d5f40803d does this for all-row groups) |
| 10 | `airport/unit_perimeter.py:181-205` | `taken`, `elsewhere` | no interval for such maps | unchanged (reference behaviour) |
| 11 | `planar/free_bridge.py:196-254`, `:393` | witness, all-deck frames | kept / free read | B6: stub join across frames |
| 12 | `airport/bridge_stack.py:423` | free, kept | mints stacks with a graded end | B7: attached bridge's land ends (zero from the group seat) |
| 13 | `model/outline_pad.py:76-111` (`excepted`), `geom/outline_pads.py` | plurality class per view group | excepted group gets no pad | B2 follows from 1/2; B8 for a free-standing row in a building group |
| 14 | `classify/pad_span_cut.py`, `geom/cluster_outline.py:183` `pad_shade_extra` | spans with a way under | pad hole at spans | B8: + free-standing bridge plan |
| 15 | `classify/level_pieces.py:100`, `classify/pad_stamp.py:42`, `planar/low_slices.py:320-338`, `planar/basin_level.py:35`, `airport/walled_apron.py:58`, `airport/group_floor.py:25` | `cls == "building"` / `excepted` | per group | no code; follow 1/2. Verify none indexes a structure row's parts |
| 16 | `airport/placement_plan.py:1296-1330` (`_gate`, `_own_class`), `airport/one_zero.py:73-75`, `airport/object_defs.py:50,93` | chain's own classes | seats bridge / airside deck / pit bodies | unchanged: this is the code that worked; rows must reach it |
| 17 | `airport/rebake_plan.py:527` `with_kept`, `:583` `with_free`; `anchor_rule.datum_of`; `free_bridge_seat`, `airside_deck_seat`, `cut_deck_seat`, `overpass` plates | member plate / kept fields | the seats | unchanged |
| 18 | `deck_kind` readers (45 files; `deck_signature`, `placement_family.frame_is_bridge:397`, `member_is_bridge_deck:410`, `outline_decks`, `deck_riders`, ...) | deck evidence | feed the readers | unchanged; NOT a key for this law (F5) |
| 19 | instruments: `tools/harness/drawn_observer.py:321`, `record_card.py:213-222`, `tools/seat_feet_census.py:922,1052`, `tools/underside_frame.py:85,137`, `tools/bridge_census.py`, `tools/outline_census.py` | `cls`, `EXCEPTED` | skip excepted groups | must count a free-standing row in a building group as class `bridge`, not as a rigid row off its zero (12-07d principle 18) |
Heightfield emittability: no new region; B8 only removes pad area, B7 reuses stack-ground pieces.

## 4. Bars (RULINGS 2026-12-07d template; replay evidence, one integration build per touched airport)

Common: (1) scorecard, no rigid group worse than control by more than 0.5 m (0.05 m paved); (2)
airside movers <= 0.5 m, no new airside violation, thresholds on pins; (3) seat agreement patch vs
object stage per group 0.05 / 0.5 m; (4) groundside rows, connectors and structure rows reported in
their own table; (5) object count unchanged (12-07b). Structure-row bar: written origin = its
reader's published zero within 0.05 m.

| site | control (measured) | bar |
|---|---|---|
| KATL g2 33.63710,-84.45767 | Bridge1 ends -1.69 / -4.83; 47 pad rows under it | Bridge1 at 308.69 +-0.05; both land ends within +-0.30 of drawn ground (A3's bar; A1 arm read -0.04 / +0.07); 0 pad rows under the viaduct; Bridge2 by B6: joint with Bridge1 <= 0.04, its other ends each flush / graded / attached / LISTED with the gap |
| KATL g124442 33.62233,-84.42682 | building, z0 298.291, G4 293.719 | class pit/bridge; rows at the portal cut's frame as on 12-09 (g124422 `pit`); road under clear |
| KATL other kept (Bridge4, Bridge6 x2, Bridge12) | bridge groups | unchanged (0 movers > 0.05) |
| CYYZ g13933, g13953 (#2446 43.666851,-79.624777), g13952, g13955 | +7.04 ... +14.56, +7.04/+7.09, +5.08, +2.34 | every row at its plate zero +-0.05; roof flush with the taxiway (11-27b: FA weld not worse than 11/156); wing-wall bottoms meet the cut within 0.5 m; `deck_floor_pinch` 0; airside unchanged |
| KLAX g6642 Road_Bridge_2, Tracks; g684; kept Road_Bridge, Road_Bridges, Bridge_T1 | attached, 36.352; kept 33.127 / 37.192 / 32.447 | 0 movers > 0.05 (ATTACHED must read true for Road_Bridge_2: pre-registered); g6642 z0 unchanged within 0.05 |
| KPHX g96003 BridgeEast8; skytrain | not a bridge (W2 0.50); guideway | 0 rows change route; listed |
| LGAV Bridges1_00 (21+ groups), terminal decks 37.934321,23.942290 / 37.940491,23.948212 | not a bridge (W2 0.32); 12-15e spans | 0 rows change route; 12-15e bar unchanged (pad edge at abutments, group z0 unchanged); 12-15d: taxiway bridges smooth |
| CYVR BS1 / BS3 / BS1A | not a bridge (W7) | 0 rows change route; listed |
| SPJC -12.030507,-77.115369 (#2445) | no capture yet (lane lspjc waiting on memory) | the road deck's row reads ATTACHED and stands at the terminal's z0 + offset within 0.05 (rigid); joint step to the terminal <= 0.05; its land end(s) graded or LISTED; terminal z0 not moved by the deck (follower) |
S0's census is the pre-registration: a named row whose verdict differs from this table is a STOP.

## 5. Lane plan: ONE Opus lane `lbridgegroup` (effort high), base = integration with lcyyztun2 merged

Never raise the lane cap; delete your scratch builds when you report. `tools/blast.py` on every
file of §3 before editing. No airport, pack or resource named in code.

S0 CENSUS, no behaviour change. Extend `tools/bridge_census.py` (INDEX row) with `--groups`: per
   rebake plan every structure row (B1), its group, class, rows, FREE-STANDING / ATTACHED with the
   end that decided it, G4 origin vs structure zero. Run on KATL, CYYZ, KLAX, KPHX, LGAV, CYVR (plans
   of §0) and SPJC once lspjc's capture exists. STOP if (a) any §4 row reads differently, (b) more
   than the F3 rows + KATL g2 / g124442 would change route, (c) an airport outside §4 in the
   registered captures shows a mixed-group row changing by > 0.5 m (report the list).
S1 ROW AUTHORITY (B1, B2, B4; census rows 1-3, 6, 8, 9, 13, 19). Absorb d5f40803d. Tests:
   `test_group_write.py` (free-standing structure row in a building group -> chain; attached ->
   rigid; all-structure group -> bridge/pit), `test_group_record.py`, lcyyztun's
   `test_structure_groups2446.py`. Evidence: replays CYYZ and KATL from classify; §4 CYYZ and KATL
   g2 Bridge1 / g124442 bars. STOP if a group's z0 moves > 0.5 m at any §4 airport other than the
   named groups (the deck was acting as a root or witness: report, do not tune).
S2 PADS AND FOLLOWERS (B5 follower clause, B8; rows 5, 14, 15). Bar: 0 pad rows under KATL Bridge1;
   LGAV 12-15e bar unchanged. STOP if any airside vertex moves > 0.5 m.
S3 CHAINED RAMP (B6; row 11). Bar: KATL Bridge2 row of §4; census shows 0 other joins except those
   listed for the master. STOP if any guideway or any KPHX row joins, or more than Bridge2's frame.
S4 ATTACHED LAND ENDS (B7 row 2; row 12), only if SPJC's capture exists and S0 read the deck
   ATTACHED. STOP and report if #2445's deck reads free-standing or is cut by the guideway rule
   (then it is lguideway's boundary, B10, and an owner call).
Stop after each stage's replay evidence (11-17r); one miss on any stage ends the lane (one-miss
cap, per objective). Sites for the integration drawn gate: KATL `BR1E=33.63575,-84.45390,80`
`BR1W=33.63995,-84.46150,80` `BR2N=33.63700,-84.45480,80`; CYYZ `TWYBR=43.666851,-79.624777,120`
`FA=43.679196,-79.639652,80` `TNW=43.66996,-79.62652,80`; KLAX `T7=33.94356,-118.40479,150`;
SPJC `SPJC_DECK=-12.030507,-77.115369,150`. Build time: one set lookup per row at G4 and one end
read per mixed-group structure row at the planar stage (well under 1 % of 60 s; report measured).

## 6. Owner calls (each with a recommendation)

O1 A bridge that touches a building: stay rigid with the building when its deck runs into it
   (ATTACHED), go back to the bridge code when it only touches or passes it (FREE-STANDING)?
   Recommend YES: it is 12-15e (3) + 09-13cn for the first and 12-04a (5) for the second, and it keeps
   KLAX's upper roadway and SPJC's deck on their terminals.
O2 Under an ATTACHED viaduct with nothing mapped passing under it, pad (12-15e (5) as ruled) or leave
   the ground and let piers reach it (12-04a (5))? Recommend: no pad past the first abutment; needs
   the owner because it widens 12-15e's exception.
O3 An ATTACHED bridge whose far land end no legal road grade can reach: LIST it and keep it rigid
   (recommended; 12-04a (4) "reports it, never bends the group"), or cut and tilt it like a rail?
O4 A taxiway bridge that abuts a building at the same level (12-17b (4)): airside seat wins and a
   difference over 0.05 m is listed (recommended), or the building holds it?
O5 KPHX BridgeEast8, CYVR BS1 / BS3 / BS1A and LGAV Bridges1_00 fail the bridge witness and stay as
   they are in this round (recommended; 13r). If the owner sees them wrong in the sim, that is a
   witness question (W2 cover 0.60, W7 run-on 20 m), a separate round.

## 7. Not verified

- Whether G4 actually WROTE each F3 row rigid in a tile build (read from plans: class building, seat
  z0, relation rigid; lcyyztun's commit message says CYYZ's were "written 7 m over the route").
- SPJC: no capture, no plan; #2445's mechanism is unread. `origin/claude/lspjc` does not exist;
  `origin/claude/lcyyztun` holds only November commits; lcyyztun's d5f40803d is local to its worktree.
- Bridge2's true ends (the lane's `ends3.json` chords for it are rectangle sides 130 m long, not
  route ends) and the "decks meet flush" reading; the lane's "ends off by 1.7-14 m" upper figure.
- The first sim-visible date of #2446 (lcyyztun's bisect); plans show the class already `building`
  on 12-08 for the wing-wall rows, with the deck row then saved by its `bridge` parts.
- B3's ATTACHED reading at every mixed-group row (S0 measures it; KLAX Road_Bridge_2 is the
  pre-registered positive, KATL Bridge1 the negative).
- `tools/harness/frames.py` lives under the repo-root `tools/`, not `Ortho4XP/tools/`; `docq.py` too.
