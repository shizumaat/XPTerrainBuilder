# Guideway recognition: an elevated track is a link, never a building (2026-12-17)

Status: SPEC for one Opus lane. Author: Fable scout, one-miss review
(`TWO-ROUND-CAP-REVIEW`, failed round `claude/lguideway` f232aa72e, refuted
arm `claude/lguideway-wip` 8a832ed4a). Base read: `origin/claude/project-thread-bail0q`
0ca3852b0. Law: RULINGS 2026-12-13a (3), 12-14c, 12-14d, 12-15e, 12-04c,
11-17t, 11-18h (3), 12-07d. No code was changed; every number below is from a
read-only probe over existing captures (probe scripts and outputs are in the
scout's scratchpad, listed in §9; they are not project files).

Owner intent (2026-12-17): the rail "connects all the buildings, but we should
be seeing that and not allowing it to chain everything into one group, and if
needed slicing it at each station"; "they can only be elevated by a line of
piers, and their narrow width should be a strong clue"; the station stays with
its building, the rail between is tilted, piers skewed; after that "the rails
don't end up disconnected"; a general law for every airport.

## 1. Why KPHX was missed (measured)

Three separate faults, all in the general path, none specific to the airport.

1. `outline_decks.deck_nodes` admits only `deck_kind == "flag"`
   (`ATTR_hard_deck`). The KPHX capture has 0 flag members (OMDB 4, LGAV 11,
   HECA 1, KATL 0), so 12-14c never runs there. The owner is right that
   nothing drives on the rail: a hard-deck flag is the wrong witness. OMDB's
   rail is caught today only because its pack happens to carry the flag AND
   because its files read "carried" (item 2).
2. The link law's "elevated link is never a trench" guard
   (`outline_links._sunk` via `outline_support.lift`) reads raised/carried
   per BODY and per FILE. On an msfs2xp unit (one model = ~17 per-texture
   files at one anchor, pieces from -21 to +21 m in the unit frame) that
   reading fails. Share of link body read elevated by today's guard vs share
   that truly stands clear over the ground (per cell, per triangle, §2):

   | link (KPHX) | free gap | today's guard | clear over ground | underside | today |
   |---|---|---|---|---|---|
   | REG241 tracks_5 | 211 m | 0.22 | 0.95 | +13.1 m | SUNK, joined |
   | REG242 tracks_5 | 133 m | 0.14 | 0.97 | +12.9 m | joined (dz 2.49) |
   | REG350 tracks_2 | 54 m | 0.15 | 0.97 | +6.1 m | SUNK, joined |
   | REG612 tracks_7 | 496 m | 0.13 | 0.88 | +7.7 m | SUNK, joined (dz 32.79 m) |
   | REG370 tracks_3/2 | 427 m | 0.81 | 0.88 | +8.9 m | cut (the one that works) |
   | OMDB REG4/76/104/118 | 934/62/327/2702 m | 0.99-1.00 | 0.92-0.99 | +10.8..23.0 m | cut |

   Four of five true KPHX spans read as TRENCHES and are joined. At OMDB the
   same guard reads 0.99-1.00, which is why "it works at OMDB".
3. A wall that stands over the ground is read as a trench. `TaxiwayBridgeB`'s
   4 m wide wing wall (REG206, 84 m, top +6.7 m over the ground, 0.92 of its
   cells stand more than a storey high, dz of the two needs 6.57 m) reads
   SUNK and joins taxiway bridge B to Terminal 4's A1 pier. With REG219
   (Terminal 3 garage wall to bridge A, dz 0.27 m, a lawful join) and the
   4 m gap between bridges A and B this is the chain T3 - bridge A - bridge B
   - T4. The SkyTrain is not the only chain; fixing only the SkyTrain leaves
   T3 and T4 one group.

Result today: unsplit group 450,684 m2, 5984 x 1132 m; after the split
395,917 m2, 5341 x 1005 m, 17 of 22 building cores in one set.

Does the slicing/tilt path fire today? NO, at no airport, for a track.
- `deck_profile.warp_decks` (`placement_plan.py:1649`) takes (a) bodies whose
  reason starts `open_frame_seat.GROUP_REASON + " fu:"` (`deck_profile.py:198`),
  (b) overpasses, (c) `connector_warp.connector_groups` (footless connector or
  deck-class body touching two buildings).
- A cut link becomes group class `long_connector`; `_own_class`
  (`placement_plan.py:1306`) seats its bodies on their own before the group
  zero, so they never carry the 22o group reason: (a) cannot see them. They
  have feet and are no deck class: (c) cannot see them.
- Evidence: base plan replay KPHX (scratch `out/KPHX_touch.json`): 18
  `deck_warp` rows, all `connector:` groups (fire station, T3 garage), all
  refused (17 `grade`, 1 `no_track`), no SkyTrain row though g96007 is a cut
  `long_connector`. OMDB (`lguideway/rep/OMDB_touch.json`): 0 rows. Stored
  placement JSONs `lgroups/scratch/{HECA_arm5,HECA_ctl,OMDB_arm7,OMDB_ctl}`:
  0 warped bodies; 78/63/12/70 bodies "own seat: long_connector".
- It DID fire on 2026-11-17 (`lhecakey/.../scratch_l2144/heca_arm_touch.json`:
  group `unit:45|fu:45:4639` road_train, 8 bodies, grade 0.0207). The
  outline-group work (12-13a onward) routed tracks out of its reach. The
  owner's "we already have this working" (12-04c) was true then and is not
  true on current code. This is a regression to record, not new law.

## 2. The discriminator

Refuted candidates (do not retry):
- hard-deck flag (0 at KPHX); `deck_kind == "signature"` (cut KATL Terminal F);
- per-model "long plan + raised bodies + open under" (arm 8a832ed4a: KATL
  Delta hangar split, OMDB new spans, LGAV group grew);
- UNIT-level narrowness (share of the unit's plan that is thin > 0.5): passes
  tracks_4 (0.55) and tracks_3 (0.56) but FAILS tracks_5 (0.43), tracks_2
  (0.13), tracks_1 (0.15), tracks_6 (0.23), tracks_7 (0.08) because a unit
  carries its stations and yards; and it passes 175 of 692 non-track KPHX
  units (terminal glass, interiors, bridge parts). A unit is the wrong
  carrier for "narrow";
- "a core that stands clear is a deck, not a building" (taxiway bridges as
  non-buildings by clear share): KATL hangar cores read 0.96/0.97 clear,
  Terminal T 0.71; the rule shatters KATL, OMDB and KPHX (KPHX 3 -> 21 sets).

What works: read narrowness and the pier line on the LINK REGION the link
law already finds, not on a file, body or unit. The region is cut from the
1 m union raster of every part, so an msfs2xp per-texture split and an
X-Plane single-file model read the same.

GUIDEWAY SPAN (new verdict on an `outline_links` link region; all four hold):
1. NARROW: it is a thin region of the link law (not in the opening by
   `link_half_width_m` 6 m, i.e. narrower than 12 m between its edges) within
   `link_touch_m` of two cores. Existing law, no new number.
2. LONG: free gap > `link_min_gap_m` (30 m). Existing law.
3. ON A LINE OF PIERS: at least 2 separate ground-reaching supports along it
   (connected components of cells where a surface comes within a storey of
   the ground). Structural, no number.
4. OPEN UNDER: supports (ground-reaching cells plus cells they enclose)
   cover at most `[deck] deck_pier_footprint_max` (0.20) of the region's
   body cells; equivalently >= 0.80 stands clear. Existing law key, now
   read per cell on the region instead of per file (the file reading is
   what refused tracks_4 at 0.209).

The per-cell reading ("clear"): per 1 m cell, lowest and highest triangle of
any part over it in absolute height (row ground + lift + y), against the
ground at the cell; `reach` = lowest within a storey of the ground;
`enclosed` = inside a ring of reach cells; `clear` = has geometry, not reach,
not enclosed. Reuse `geom/underside_map.rasterise_layers` (already per cell,
per unit); `outline_nodes._FileShape` keeps plan triangles only, so the lane
must carry per-triangle y to the reader (the one real data-path change).

Measured (captures `lkphxlvl/cap/{KPHX,OMDB,KATL,LGAV,HECA}.pkl`):

| region | gap m | support share | supports (count, median m2) | verdict |
|---|---|---|---|---|
| KPHX REG241 / 242 / 350 / 370 / 612 (SkyTrain) | 211 / 133 / 54 / 427 / 496 | 0.05 / 0.03 / 0.03 / 0.12 / 0.12 | 18,9 / 5,8 / 3,8 / 24,9 / 23,9 | guideway |
| OMDB REG4 / 76 / 104 / 118 (people mover) | 934 / 62 / 327 / 2702 | 0.01 / 0.02 / 0.02 / 0.08 | 14,9 / 3,10 / 6,10 / 40,11 | guideway |
| KATL REG13 (HQ sky bridge, already cut) | 80 | 0.04 | 2,7 | guideway (no change: cut today) |
| KPHX REG212 (T4 sky bridge, already cut) | 90 | 0.37 | 13,13 | not (storey rule, as today) |
| KPHX REG240 / 303 (track at grade / low) | 850 / 501 | 0.84 / 0.61 | max support 8947 / 5060 m2 | not (see §3 rule B) |
| KPHX REG206 / 219 / 379 (bridge and garage walls) | 84 / 53 / 106 | 1.00 | 1 support = the whole region | not |
| OMDB REG26 (d_6 high link) | 50 | 0.00 | 0 supports | not (no pier line) |
| OMDB REG10, KATL REG42 / REG31 | 79 / 264 / 45 | 1.00 / 0.97 / 0.68 | 847 / 564 / 16 x 4 m2 | not |
| LGAV REG10 / 102 (trenches) | 86 / 86 | 1.00 | whole region | not; still a trench |

Margins: true spans 0.01-0.12, nearest negative over 30 m 0.37 (law 0.20).
Piers under true spans: median 8-11 m2, one per 11-48 m; this is reported
on every verdict but is not a gate (no tuned pier size). HECA capture
(current "HECA fork test" pack, 47 units): no group with two cores, no
guideway region; the Tai HECA pack of the 11-17 evidence is not installed.

A guideway is therefore identified by what the owner said: narrow, long,
on a line of piers, open underneath. No flag, no name, no unit shape.

## 3. Rules

A. GUIDEWAY SPANS ALWAYS CUT (12-14d "never joins two groups"). In
   `outline_links.split`, a guideway span is cut whatever the height
   difference of its two ends (today a storey or less joins: REG241 dz -0.77,
   REG242 dz 2.49). It is never read as a trench.
B. A LINK THAT STANDS IS NO TRENCH. `_sunk` additionally requires that the
   link does not stand over the ground: more than half its body cells have
   their top more than a storey above the ground at the cell -> not sunk,
   the storey rule decides. Replaces nothing; narrows the SUNK reading.
   Measured: LGAV trenches stand 0.00 (stay trenches); KPHX REG206 0.92,
   REG240 0.66, REG303 0.55 (become storey-rule cuts, dz 6.57 / -10.91 /
   -13.65 m). REG303 at 0.55 is the one thin margin; see owner call 3.
C. STATIONS STAY WITH THEIR BUILDING. Unchanged law: a link within
   `link_min_gap_m` joins; the cut is made at the core edge
   (`link_touch_m`), so platform, station hall and the track stub inside
   the station footprint keep the building's zero (flat at the station,
   14d). The "slice at each station" IS the existing cut; nothing new slices.
D. THE SPAN TILTS, THE PIERS STAY VERTICAL AND REACH THE GROUND. Re-arm
   `deck_profile.warp_decks` for guideway spans with a third group source
   beside `connector_groups`: one warp group per cut guideway span (keys =
   the `long_connector` group's bodies), NODES = `deck_profile._nodes` per
   end seat at the final zero of the group each end meets (the `Ends`
   `group_record` already records; today nothing reads them), plus any
   intermediate group it crosses. Profile and limits are the 17t ones,
   unchanged: `[tunnel] rail_ramp_max_grade` 0.035, `[deck]
   track_vertical_radius_m` 1000, `pier_foot_stretch_max_m` 3.0, flat over
   each contact stretch. This is 12-04c's standing exception, restored.
   Do not design the node heights: they are whatever zero the end groups
   end with (lane lgroupcontact owns that frame).
E. CONNECTED (owner 15:36Z). At every cut between a span and a station or
   the next span, the deck top on the two sides meets within the pavement
   visibility number 0.05 m (12-07d), and no pier foot is stretched past
   `pier_foot_stretch_max_m`. A span the 3.5 % cap cannot connect is
   REFUSED as today, keeps its own seat and is LISTED with its end steps
   (owner call 2).
F. WIDE DECKS (taxiway and road bridges) are not guideways: they fail
   NARROW. They stay building cores under the unchanged storey rule, with
   rule B stopping their walls from reading as trenches. Measured at KPHX:
   bridge A/B (11,118 / 10,371 m2) stay with Terminal 3 through the T3
   garage wall (dz 0.27 m: same level, harmless) and are cut from Terminal 4
   (dz 6.57 m). No "bridge deck is never a core" rule: it was measured and
   shatters KATL (§2). The owner's "clear gap either side" is honoured where
   there is a gap: a bridge joins only through a physical wall/abutment
   within a storey of level.
G. `outline_decks` (12-14c) is unchanged: flag decks keep their path (OMDB
   Ray_face, LGAV). No widening of `deck_nodes`.

Simulated outcome on the captures (rule A + B, same probe):
- KPHX big group: building sets 3 -> 9: {T4 piers, garage, centre, bridge C}
  | {T3, T3 station, bridges A, B} | {rental car centre} | {east economy
  garage + its station} | fire station | three track islands | west pair.
  T3 and T4 separate. 7 links change (REG206, 240, 241, 242, 303, 350, 612).
- OMDB, KATL, LGAV: 0 links change, building sets identical (OMDB 5/2/1/2,
  KATL Delta hangar set of 8 cores intact, LGAV 2). OMDB's four mover spans
  gain the guideway verdict (they are cut today; D/E then tilt them).
Known remainder, not solved here: a track stretch wider than 12 m (double
track with crossover, KPHX cores 15/16/34, ~2,000 m2 each, clear 0.96-0.97)
reads as a small building core and seats flat on its own between spans.
Acceptable under E (spans meet it); listed, not ruled.

## 4. Consumer census (RULINGS 2026-08-30l): who reads the new verdict

| pass | reads | change |
|---|---|---|
| `outline_links.split` | guideway flag, stand share | rules A, B |
| `outline_support.reader` | per-cell low/top | new per-cell reading; body/file reading stays for `outline_decks` |
| `outline_groups.split_links` -> `ConnectorVerdict` | flag carried on the verdict | one field |
| `group_record` (`long_connector`, `Ends`) | unchanged; `Ends` now consumed | none |
| `placement_plan._own_class` | unchanged (own seat first, then warp) | none |
| `deck_profile.warp_decks` | guideway groups | rule D, one source |
| `group_write._CHAIN_CLASSES`, `one_zero` | unchanged | none |
| pads / masks (`outline_pads`) | cut link has no mask or pad (today) | none; check heightfield emits nothing under a span |
| harness (`check_grade` LAW_FAMILIES, drawn gate) | connectivity row (E) | one registered check |

## 5. Bar (12-07d template; replay evidence, integration builds once)

1. Scorecard per rigid group at KPHX, OMDB, KATL, LGAV: no group worse than
   control by more than 0.5 m; named witnesses improve: KPHX T3 and T4 are
   separate groups; SkyTrain spans REG241/242/350/370/612 carry the guideway
   verdict.
2. Airside movers <= 0.5 m, no new airside violation, thresholds on pins.
3. Seat agreement per group 0.05 m (airside contact) / 0.5 m (other).
4. Own table, reported not gated: every guideway span with gap, support
   share, pier count/median, end groups, warp grade, end mismatch, refused
   reason.
5. Unchanged-population checks (a changed population is a rule change):
   KATL Terminal F and the Delta hangar group (33.64217,-84.41662) identical
   membership; OMDB cut links exactly the four of today, people-mover spans
   kept, Ray_face kept; LGAV group sizes identical (796 x 987 m); the five
   link-law twins the failed round broke pass (the scout could not recover
   their names from the lane frames; the candidates in
   `tests/auto_patch_v2/test_outline_groups.py` are
   `test_a_people_mover_deck_does_not_join_two_buildings`,
   `test_a_deck_meeting_one_building_rides_it`,
   `test_a_platform_between_two_buildings_joins_them`,
   `test_a_deck_between_two_small_groups_joins_them`,
   `test_a_span_keeps_its_supports`; the whole file must be green).
6. CONNECTED (rule E): every span-station and span-span cut meets within
   0.05 m or the span is listed as refused; 0 unlisted gaps.
7. Recognition fixtures (owner list): KPHX, OMDB measured here. KSEA, KLAX,
   KDFW, CYVR are installed but could NOT be measured: their old captures
   hold no pack objects and a load refuses with `PackDumpStale` (no current
   DSF text dump). HECA: the pack with the rail is not installed. KMCI and
   CYYZ captures exist (`lb12base/cap/KMCI.pkl`, `lb12r1/cap/CYYZ.pkl`) and
   were not probed. The lane captures them
   (`build_airport.py --refresh-data airport_mod_cache`, then
   `tools/v2_solve_replay.py --capture ICAO`, in parallel by memory
   headroom) and reports per airport: guideway spans found (expect >= 1 at
   KSEA, KLAX, KDFW, CYVR; the owner names the rail by landmark if 0), and
   every link whose join/cut changed. KMCI/CYYZ: no change expected; any
   changed link is reported before landing. Per 12-07d (19) the rule is
   PROVISIONAL until those captures are read.

## 6. Lane plan (Opus, effort high; REUSE FIRST; no new module without the master)

1. Twins first (`tests/auto_patch_v2/test_outline_groups.py`): an msfs-style
   unit (track split over several files at one anchor, pieces far below the
   unit zero) on piers between two stations a metre apart -> cut, guideway;
   same track at grade -> not guideway; a standing wall between two cores a
   storey apart -> cut, not trench; a trench (LGAV shape) -> still joined;
   a pier-less high link (OMDB REG26 shape) -> storey rule; a 13 m wide sky
   bridge -> storey rule; a wide bridge deck with wing walls -> a core.
2. `outline_nodes` / `outline_support`: carry per-triangle y; per-cell
   low/top reader through `geom/underside_map.rasterise_layers`
   (`tools/blast.py` both files first).
3. `outline_links`: guideway verdict (§2), rules A and B, fields on `_Link`
   and the `ConnectorVerdict`. Law: no new key; `law_of` reads
   `deck_pier_footprint_max` from `[deck]`.
4. Replay KPHX, OMDB, KATL, LGAV (parallel): link tables must match §3's
   simulation; stop and report any other changed link.
5. `deck_profile.warp_decks`: guideway group source (rule D) beside
   `connector_groups`, extending `connector_warp` (same node builder); twin
   in `test_deck_warp2144.py`: two stations 2 m apart in zero, 200 m span ->
   ends meet within 0.05 m, grade <= 0.035, piers vertical, feet on ground;
   over the cap -> refused and listed.
6. Connectivity check registered in `LAW_FAMILIES` (rule E), reported row.
7. Captures + recognition table for KSEA, KLAX, KDFW, CYVR, KMCI, CYYZ (§5.7).
8. Stop at replay evidence (17r). Sites for the integration drawn gate:
   KPHX T3/T4 (Terminal 3 SkyTrain station; Terminal 4 station; taxiway
   bridges A/B over Sky Harbor Blvd), OMDB mover between T1 and concourse D,
   KATL Terminal F and Delta TechOps hangar, LGAV main terminal.

Estimate: steps 1-4 about 4 h wall, 5-6 about 3 h, 7 about 2 h (six
captures in parallel), report 1 h: one working day, one round. Expected
size: +350/-40 lines, no new module, no new law key, one new check.

## 7. Owner calls (recommendations)

1. A guideway span is cut even when its two stations are within a storey
   (today such a link joins). RECOMMEND yes: it is 12-14d as written, and it
   is what stops the chain at KPHX west (dz 0.77 and 2.49 m).
2. Connected vs grade: when the rail cap (3.5 %) cannot join two station
   levels, today's law refuses the warp and the span keeps its own seat
   (a visible step at one station). RECOMMEND keep the cap, list the span
   as a scorecard failure with its step, and decide from the list after the
   first replay (none expected at OMDB: 1.4 / 2.1 / 0.4 % by end needs).
3. Track running at grade or on embankment (KPHX west of the T3 station,
   REG240/303) is not a guideway; rule B makes it a storey-rule cut. The
   thin margin (0.55 vs 0.5) is here. RECOMMEND accept; alternative is to
   leave rule B off for links with any at-grade stretch, which re-joins the
   rental car centre side to T3.
4. Taxiway bridges stay with a building they physically abut at the same
   level (KPHX bridges A/B with T3, 0.27 m). RECOMMEND accept; lgroupcontact
   decides their height frame.
5. Record (text ruling): "the track warp has not fired since the outline
   groups landed; restored by this spec" so 12-04c's "already working" is
   not relied on again.

## 8. Not verified

- KSEA, KLAX, KDFW, CYVR, HECA (original pack), KMCI, CYYZ: no measurement
  (reasons in §5.7). The discriminator is measured on two track airports
  (one msfs2xp, one X-Plane-authored) and two negatives only.
- KATL Terminal F: not in any multi-core group of the capture, so no link
  touches it under this spec; its "unchanged" is by construction, not by a
  replay of the new code.
- The names of the five failed twins (§5.5); the HECA control replay crash
  (`connected_pavement.join_pavement:244`, KeyError 22833) was not
  reproduced; `lkphxobj` frames were not read.
- Whether `deck_profile`'s grade cap applies to the added warp or the total
  track grade for the new source (the 11-17 HECA row reports 0.0207); the
  lane confirms in step 5. KPHX end-need differences are 4.8 % (REG370) and
  6.6 % (REG612) of the gap, so if it is the total, both are refused
  (owner call 2 then matters at KPHX).
- The probe's simulated gate was "clear > 0.5 and gap >= 85.7 m"; the §2 gate
  (support share <= 0.20, >= 2 supports, gap > 30 m) was applied to the same
  printed table by hand. Every link over 30 m resolves the same under both;
  "support share" in the tables is 1 - clear share of body cells.
- The simulation applies rules A/B to today's regions; it does not re-run
  grouping after the cut, and warp results (rule D/E) are design, not
  measured: they need the lane's step 5 replay.

## 9. Evidence

Captures `/Users/noah/XPTerrainBuilderData/.harness/frames/lkphxlvl/cap/`;
lane frames `.../frames/lguideway/`; 11-17 warp row
`.../frames/lhecakey/tree_38ea/Ortho4XP/scratch_l2144/heca_arm_touch.json`.
Scout probes (scratch, not kept): `probe/gw4.py` (per-cell reading, link
table, rule simulation), outputs `out/{KPHX,OMDB,KATL,LGAV}_gw4.txt`,
`out/HECA_gw2.txt`, `out/KPHX_touch.json`. The lane re-derives the tables
with step 4 rather than trusting them.
