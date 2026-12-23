# The slope and step rules, as a person would state them

Rows = how many individual checks each rule becomes at KMRY (solved set `v5/KMRY.solved.pkl`, 491,043 rows).
"Must" = the solver may not cross it unless two musts conflict. "Aim" = it is priced, and gives way.
Source: **O** owner ruling, **S** published standard, **M** neither: chosen by the program's authors (spawner / spec author / v1 census) and never put to you.
Numbers are the values at KMRY (FAA rules, code letter C and up). Values in `law/*.toml` are named; the rest is in code.

**491,043 rows are 60 rules.** Every row is counted once below (checked by `count.py`: the sections add up to 491,043).
The generator registry (`constraints/__init__.py`) lists 75 generators; the rest write nothing at KMRY (section J).

## A. Runways (4,919 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| A1 | A runway end stands at its published height | exact | fixed | the anchors of the whole solve | O (RULINGS :511-516); moved by the author's ground 12-20a | `constraints/runway_profile.py` | 4 |
| A2 | A runway climbs no more than its limit along its length | 1.5 % | must | aircraft performance | S FAA Table 3-2; `rulesets.faa.runway.longitudinal` | `runway_profile.py` | 180 |
| A3 | ... and between any two points of the same runway surface | 1.5 % | aim | same rule read edge to edge | S, same value | `runway_profile.py` (runway_within_shape) | 1,352 |
| A4 | First and last quarter (at most 762 m): flatter, and no change of grade | 0.8 %, 0 change | must at the ceiling, aim at 0.8 % | landing and rejected take-off | S AC 150/5300-13B 3.16.1; O 2026-07-08 (yields first) | `runway_profile.py` | 182 |
| A5 | Grade changes along a runway are gradual | 305 m per 1 % | must | no bumps at speed | S 3.16; O 09-06b | `runway_profile.py` | 508 |
| A6 | A runway falls sideways by at most | 1.5 % | must | drainage without rolling the aircraft | S; O 09-05o | `runway_profile.py` | 596 |
| A7 | A runway is crowned: the edges sit below the middle | 1.0 % | aim | drainage | O 08-05 | `runway_profile.py` | 596 |
| A8 | Each edge point hangs off the centre line straight across from it | 1.5 % | aim | A6 said again, over the perpendicular | M 09-05ac | `runway_profile.py` | 573 |
| A9 | No step between two faces of one runway | 1.5 % over the gap, less the rounding | must | no lip at a shoulder | O 09-15az | `runway_step.py` | 62 |
| A10 | A runway is solved first and then moves at most | 5 cm | must, first to give | taxiways must not bend runways | O 11-02a (4) | `solve/runway_first.py` (added in the solve) | (added later) |
| A11 | A runway a pad pulls on may give a fifth of the pull, else nothing | 20 % / 0 m | must | spreads a pull through the routes | O 09-30as | `no_step.py` (runway_flex) | 866 |
| A12 | Whole-runway average slope | 1 % (ICAO code 3-4) / 2 % | must | | S Annex 14 3.1.13; O 10-15l | `runway_mean_slope.py` | 0 (ICAO only) |

## B. Taxiways and junctions (23,100 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| B1 | A taxiway climbs no more than its limit along its centre line | 1.5 % | must (first to give) | | S; O 11-05a "1.5 % everywhere physically possible" (quoted in `emit.toml`; the entry is not in RULINGS.md under that id) | `taxi.py` | 577 |
| B2 | A taxiway edge point is within the sideways limit of the centre line beside it | 1.5 % | aim | | S 3.9.11; O 09-05aa | `taxi.py` | 1,471 |
| B3 | Two edge points less than 30 m apart: along-limit x distance along + side-limit x distance across | 1.5 % / 1.5 % | aim | catches steps between neighbours | M 09-06s | `taxi.py` | 6,205 |
| B4 | Each triangle of taxiway surface tilts no more than the limit | 1.5 % | aim (must on aprons) | | O 2026-07-05 | `taxi.py` | 2,016 |
| B5 | Each edge of a junction's surface is within the nearest taxiway's limit | 1.5 % | aim | | M 09-04y | `junction_mesh.py` | 4,870 |
| B6 | Each triangle of a junction likewise | 1.5 % / 1.5 % | aim | | M 09-06k | `junction_mesh.py` | 4,644 |
| B7 | A junction edge at a building pad takes the pad's limit | 1.5 % | aim | | O 09-01g | `junction_mesh.py` | 51 |
| B8 | Straight across a taxiway, apron or junction: edge to edge | 1.5 % | aim | | S; O 08-21 | `transverse.py` | 2,338 |
| B9 | ... and the same read point to point across a junction | 1.5 % | aim | B8 said again | M 09-15y | `transverse.py` | 873 |
| B10 | A runway crossing is within the runway's limit | 1.5 % | aim | | M 09-05z | `taxi.py` | 55 |

## C. Aprons (65,413 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| C1 | Neighbouring points on an apron's outline | 1.5 % | must | | O 08-21b, 09-06w, 09-30be | `apron.py` | 6,919 |
| C2 | From a building's edge to the parking and taxi lines (straight line inside the apron) | 1.5 % | must | aircraft pushed back and parked | O 08-21c | `apron.py` | 13,878 |
| C3 | Any two outline points up to 60 m apart, inside the apron | 1.5 % | aim, must if missed | no humps inside | O 08-24 | `apron.py` | 25,197 |
| C4 | Longer lines across the apron, at stations | 1.5 % | must | | O 09-10t (2) as the code cites it (the entry itself is the attribution of your SPJC read) | `apron.py` | 13,956 |
| C5 | Prefer 1 % wherever 1.5 % is not needed | 1.0 % | aim | | O 09-06w. **Off where the pack ships its own ground** (goal card 2026-12-21), so 52 rows here, about 60,000 at another airport this size | `apron.py`, `pads.py` | 52 |
| C6 | A junction or road running along an apron takes the apron's limit on that stretch | 1.5 % | must | | O 09-04t (2) | `apron.py` | 3,531 |
| C7 | An apron point is within the limit of the taxi line beside it | 1.5 % | aim | | O 09-05aa | `apron.py` | 1,765 |
| C8 | An apron's outer edge ramps to the ground beyond | 5 % | aim | | O 09-08d (4b); `terrace.groundside_ramp_max` | `groundside.py` | 115 |
| C9 | Helicopter apron 2 %, helipad one plane at most 1.5 % | 2 % / 1.5 % | must | | O 11-29a, 11-29c | `helipad_apron.py`, `helipad.py` | 0 |

## D. "No steps" across all aircraft pavement (59,180 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| D1 | Each point against its 16 nearest along the taxi routes, up to 150 m | the route's own limits added up | aim | no step anywhere an aircraft rolls | O 08-27, 09-04o | `no_step.py` | 47,448 |
| D2 | ... the same from a pad's contact points | same | aim | | M 09-04r | `no_step.py` | 2,074 |
| D3 | Grade changes along every pavement edge are gradual | 2 % per 30.5 m | aim | no kinks | O 08-27 (2); S | `no_step.py` | 7,669 |
| D4 | No point stands higher or lower than the routes from the runway ends allow | sums of B1, B2, C7 | aim | an envelope of the rules above | O 09-04o states the idea; the rows are M | `no_step.py` (reach) | 1,269 |
| D5 | Points of two surfaces within half a metre | the stricter limit | aim | | M (v1 census) 09-05ab | `proximity.py` | 573 |
| D6 | Two aircraft pavements within 1 m are one surface | no step | aim | | O 10-19an | `proximity.py` | 147 |

## E. The ceiling on all pavement (110,739 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| E1 | No pavement is steeper than (any two points up to 30 m apart that another rule already checks) | 5 %; 10 % on a road; 20 % on a road over steep ground | must | a backstop under the aims | O 09-09b (4), 10-07b, 11-17e | `ceiling.py` | 107,479 |
| E2 | ... and any neighbouring pair no other rule checks | 10 % | must | | O 09-29ac | `pavement_cap.py` | 3,260 |

## F. Building pads (21,070 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| F1 | A pad is flat | 0 | strong aim | the building stands on it | O 09-09c | `pads.py` | 8,555 |
| F2 | ... and never tilts more than | 1 % | must | | O 09-09c | `pads.py` | 9,964 |
| F3 | An apron meets a held pad at the pad's level | exact | must | no step at the wall | O 09-30y, 10-08c (4) | `platform.py` | 1,279 |
| F4 | A pad and an apron a sliver apart | 1.5 % | aim | | M 08-08 | `pads.py` | 52 |
| F5 | Hangar on a slope: one level; its door line keeps the apron's limit; the ground at the sides gives up to 0.5 m | 1.5 % / 0.5 m | must | aircraft roll in through the door | O 10-20, 10-19ac | `door_pad.py` | 240 |
| F6 | Aircraft pavement meets the author's ground where they touch | no step | must (under the apron limit) | | O 12-20 | `deck_anchor.py` | 980 |

## G. Roads, lots and other pavement for cars (189,144 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| G1 | A road, along its route (written for every pair of points on one road face) | 10 %; 20 % on steeper ground; a lot 5 % | aim | | O 10-07b, 10-07d, 11-14o, 11-17e | `roads.py` | 124,760 |
| G2 | A road is level side to side | 2 % | must | no tilting roads | O 08-25g, 09-13bb | `roads.py` | 7,581 |
| G3 | G1 and G2 where the road touches aircraft pavement: the road moves, not the aircraft pavement | same | aim, one way | airside is king | O 09-30aa | `roads.py` | 5,413 |
| G4 | A road leaves aircraft pavement on a 5 % ramp down (or up) to its own ground | 5 % | aim | | O 09-13j (5), 10-09c | `road_ramp.py` | 6,941 |
| G5 | ... and never stands more than half a metre over that ramp | 0.5 m | must | | O 09-13j (5) | `road_ramp.py` | 6,919 |
| G6 | A road ending within 15 m of aircraft pavement starts at its level | its own limit | aim, one way | | O 09-13cs (5) | `road_ramp.py` | 1,336 |
| G7 | A road leaving the patch takes the mapped road's height there | exact | fixed, may give | | O 09-13be | `road_ramp.py` | 64 |
| G8 | Unclear wide pavement is one sheet: every pair of points in it | 5 %, up to 10 % where needed | must (first to give) | no direction of travel to read | O 12-12o (4)-(6) | `pipeline/wide_place.py` | 35,716 |
| G9 | Connected car pavement meets across the gap between pieces | no step | must (first to give) | | O 12-12c | `gap_follow.py` | 414 |

## H. Ground beside runways and taxiways (2,547 rows)

| # | Rule | Limit | Strength | Why | Source | Written by | Rows |
|---|---|---|---|---|---|---|---|
| H1 | First 3 m falls away | 3-5 % (FAA taxiway 4.5-5.5 %) | aim, one way | drainage | O 08-01; `zones.toml` | `zones.py` | 1,596 |
| H2 | Graded strip beside a runway | falls 1.5-3 % (FAA); 2.5 % either way (ICAO) | aim, one way | an aircraft leaving the runway | S Table 3-6; O 09-06b | `zones.py` | 555 |
| H3 | Bank between two levels, or to a road leaving the band | 1 in 3 | aim, one way | | O 09-29x, 11-18b | `zones.py` | 32 |
| H4 | Along the strip | 1.5 % | aim | | S; reg-set 08-08 | `strips.py` | 116 |
| H5 | Strip grade changes are gradual | 2 % per 30.5 m | aim | | S 3.16.5 item 5 | `strips.py` | 145 |
| H6 | Beyond a runway end: down at most 3 % for 61 m, then 5 %, gradual, and at most 5 % sideways | see left | aim, one way | undershoot and overrun | S 3.16.5, Table 3-6; O 10-12q, 12-11b | `strips.py`, `resa_cross_fall.py` | 103 |
| H7 | A shelf 300 m before a precision runway | 2 % change per 30 m | aim | radio altimeter | S Annex 14 Att. A | `strips.py` (raoa) | 0 |

## I. Fixed heights and structures (14,931 rows; not slope limits)

| # | Rule | Source | Written by | Rows |
|---|---|---|---|---|
| I1 | Under a trench object the ground is at the object's own floor; inside the author's ground it is at the author's height | O 11-06, 12-20b | `object_floor.py` | 13,221 |
| I2 | The toe of a bank stands on the real ground | O 11-06a (2), 11-16l | `fill_bank.py` | 1,513 |
| I3 | A pit's or tunnel's rim is flush with the pavement round it | O 09-10an | `structures.py` | 197 |

## J. Rules with no rows at KMRY

Tile seam = real ground (O 09-13ah, `seams.py`); water stays at water level (O 09-09m, `water.py`); end-around taxiway a tail height below the departure surface (O 09-13j, `eat.py`); apron at a steep runway one terrace (O 10-26n, `steep_apron.py`); hard ground plane level (O 09-27a, `hard_plane.py`); flat-site level (09-05k, `flat_site.py`); bridge decks flush at both ends and with the pavement abeam (O 10-28d, 10-30a, `edge_deck.py`, `deck_stack.py`, `deck_anchor.py`); road clearance under a bridge (O 11-17, `road_bridge_ceiling.py`); ground never through a plate (O 10-27t, `walled_plate.py`); lot flat at a wall's foot (O 10-03c, `road_ramp.py`); ramp landings and run-outs (O 10-03e, 10-14c, `platform.py`, `ramp_runout.py`); lot meets the building at the kerb (O #2279, `kerb_frontage.py`); lot takes the pad's edge level (O 09-12r, `pad_frontage_gs.py`); feet on bare ground (O 09-11q, `foot_rows.py`); open channels (09-15i, `channel.py`); tunnel floors and wing cuts (`structures.py`, `wing_cut.py`); AGP plates (`agp_plate.py`); terrain-shaped decks (`terrain_shaped.py`); pads fronting across bare ground (`pad_fronting.py`); sunk terraces (`pad_sunk_level.py`); jetway strip level with the terminal (O 09-18t, applied after the solve).

## K. Rules you gave that are not written, or that collide

| What | Where |
|---|---|
| **Not written:** 5 % allowed at the back edge of an apron between two buildings (O 08-24, 09-06w (3)) | `rulesets.toml` `apron_fan_ramp_max` is read in `apron.py:239` and `verify/within.py:360` and applied to nothing: "v2 models no fan-ramp zone yet" (`apron.py:316-319`) |
| **Collide:** the author's height wins inside his ground (O 12-20b) and a road never stands more than 0.5 m over its ramp (G5) | G5 is still written on 788 points whose height the author's ground already fixes, and 471 of those miss it; in all 1,164 of 6,919 G5 rows are missed at KMRY, worst 6.62 m |
| **Collide:** unclear pavement is one sheet of 5-10 % (O 12-12o) and pads keep their seats (12-12o (7)) | 1,706 sheet pairs miss their limit by more than 2 cm at KMRY, worst 5.34 m; already reported in the log as "WIDE PLACE held by a pad seat" |
| **Superseded wording still in the code:** "roads 8 %" | `ceiling.py` docstring; the value is 10 % (10-07b) and 20 % on steep ground (11-17e) |
| **Superseded:** 08-27 "direct distance" for no-steps | replaced by the taxi route, 09-04o; the code follows 09-04o |

## L. What I would do with each rule

Keep all rules marked O or S. Written more cheaply: C2-C4 one "apron grade" rule, G1 + E1 one "road grade" rule, A8 into A6, B9 into B8, D2 and D4 into D1, B3 + B5 one "taxiway neighbours" rule. No M rule is dropped without your yes. See the report for counts and measured effect.
