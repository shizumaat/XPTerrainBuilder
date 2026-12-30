# Seating contract (owner-approved 2026-12-18, RULINGS 2026-12-18r; design replaced 2026-12-23, RULINGS 2026-12-23h)

The ONE page every seating, grouping, pad, bridge, rail and groundside brief
cites. It states the owner's design and the checks that prove it. Mechanism
lives in specs; a spec that contradicts this page is wrong. Changing this
page is the owner's call only.

Retrospective that produced it: owner thread "Retrospective on object seating
and grouping", doc https://claude.ai/artifact/AaLQmFjZFUhCEWBwjQC1T7.

## The design (owner-approved 2026-12-23T13:56Z, RULINGS 2026-12-23h)

### The order, the same for every pack

1. **Read the levels.** Find what is connected and which levels each building, bridge, tunnel and wall needs. An author's height map is a shortcut to this. It gives the levels and the differences between them, never an elevation. Without one, the levels come from the underside map of the models. (Dec 21, 22, 23)
2. **Set the heights.** The taxi routes from the runway thresholds give the range of legal heights at every point that touches the airside. That sets the objects and the whole complex, as one piece at one level. (Sep 4, Dec 20, 23)
3. **Solve the airside once**, between the thresholds and those points. Grade law is the only limit, and every touch point is smooth. (Dec 18, 21, 23)
4. **Lock it:** pavement, bridge ends, objects and complexes. Pavement may still give up to 0.5 m where that solves something else, every grade stays legal, and what touches it moves with it; each move is named in the log. (Oct 19, Dec 23)
5. **Then only carve** covered ground down to the levels, pads first, then roads, rails and lots, then the open terrain. (Nov 19, Dec 4, 15, 23) Our own cut never raises a pad of ours and lowers one by at most 0.5 m; further apart, the pad stands with a wall beside the cut. (Dec 23)

The anchors are the edges of every model that touches the airside: walls, bridges and buildings. The carving has four parts (Dec 23, 13:54Z): the underside map; a bridge with supports is cut from its supports; a bridge that is only a deck is cut down from each end with an embankment and cleared across, by the code we have; roads and rails are graded through.

### When it doesn't fit

- It always can fit. A point that can't be reached means one of the anchors is wrong: find it and correct it. Never drop it or put a wall there. (Dec 23)
- Choosing the level of a complex: first one that leaves the thresholds alone, then one that is legal, then the one nearest the real ground. (Dec 20, 22, 23)
- Thresholds move last and by the least amount, at every airport, and each move is named in the log. (Dec 20, 21, 23)
- Tile edges come before everything else. (Nov 3) Except where a structure's own level runs on across the edge: its cut, its floors and pads, and a road or lot it holds at one level on both sides cross at their own level, and both tiles take the same points and heights. Everywhere else the edge stays on the survey. (Dec 11, 23)

### Buildings and pads

- A group is whatever you can draw one line around from above. Its parts never come apart. (Dec 13)
- Fences, walls and rail never join two buildings into one group. Ramps and retaining walls connect ground levels. (Dec 18, 19, 22)
- One pad per group, cut into the fewest pieces, one for each level. Columns stand on a level and never make one. (Dec 5, 15)
- Pads carry the roads inside a group. Pads that touch the airside meet it smoothly. (Dec 14)
- No object is ever buried. (Dec 21)

### Bridges, cuts and walls

- A pack's bridge is kept. Its deck is flush with the taxiway and its ends are anchors, within 5 cm. Bridges are not part of the buildings' group. (Nov 3, 20, Dec 18, 19)
- A bridge we build ourselves follows the finished airside and never moves it. (Nov 19)
- Depth of a cut: the author's level or the bridge's own supports first. With neither, the deeper of the survey and the clearance, which is 5.0 m, or 4.2 m over small roads. (Nov 17, 19, Dec 18)
- The cut is as wide as the whole bridge. Bridges too close for a ramp between them share one cut at full depth. (Nov 19)
- At an edge: a bank where it fits, a wall where it doesn't or where the pack has one. Ground that meets at the same level just joins. (Nov 16, 17, Dec 23)
- A wall never stands across a place where aircraft cross. (Dec 23)
- Walls: his eight rules of Dec 29 and 30 are RULINGS 2026-12-29a/30a.

### Roads and rails

- No step anywhere along a road or rail, including where it meets a pad or a level. (Dec 11, 12, 23)
- Roads: 5 %, up to 10 % when needed, up to 20 % where the terrain demands it. A ramp can be as long as it needs. (Nov 18, 19)
- Rail is solved as one whole track with its stations: 1.25 % where possible, never over 3.5 %. (Nov 14, Dec 18)

### Kept from the 2026-12-18 page

- One model's (one anchor's) connected pieces are never in two groups. A group keeps the pack's relative heights and moves by one offset; nothing inside it is seated on its own, vehicles included.
- A group that touches no airside sits where its roads reach it within grade, else on its ground.
- A group with more than 5 levels is reported.
- Rail and people-mover spans tilt between stations, piers stretched to the ground (packs without a height map; a rigid complex is 2026-12-23a). Fences are skewed to the terrain. A retaining wall stands with its top at the ground it holds back; no group moves it. Trees and lone objects stand on their own ground.
- Checked on every build, at every touched airport (table below).

## The checks (the pass bar)

Absolute bars on the products, never "no worse than the control". A control
comparison is reported beside them, never the pass. Lanes run them on the
fast pad and seat check (`tools/v2_solve_replay.py --replay CAP --from
classify --judge`, 1-4 min) while iterating; full builds run once per touched
airport, in parallel, only before an app goes to the owner (RULINGS
2026-12-18b (5)).

| # | Invariant | Bar | Instrument |
|---|---|---|---|
| C1 | No group comes apart | 0 hard lines | `tools/harness/group_integrity.py` G0-G4, G8, G9; G10 for a pack that ships its own ground (every model of a complex moves by the complex's one height change, RULINGS 2026-12-24a; on a replay too) |
| C2 | No piece more than one storey (3 m) from where the pack puts it without a second witness | 0 | `group_integrity.py` G5 |
| C3 | Floor contact on its pad or pavement | <= 0.05 m on pavement, <= 0.5 m on a pad or ground | observer / `drawn_gate.py` per group, every group (TO EXTEND: today named sites only) |
| C4 | Bridge, tunnel and rail ends meet their way | <= 0.05 m step at each end; a rigid bridge deck's corner <= 0.08 m where the read proves the way's own slope along that end is the cause (no height of the deck keeps the end within 0.05 m; RULINGS 2026-12-19b) | bridges: `drawn_gate.py` layer `bridge_ends` (`drawn_deck_trench.bridge_end_rows`); tunnel and rail ends TO BUILD |
| C5 | Airside grade | no new airside grade violation; runway thresholds on their pins, or moved last and least and named in the log | `check_grade.py` law-true, airside families |
| C6 | Pad levels per group | <= 5, else listed | pad read (`--pad-read`) |
| C7 | Used-to-work set | every row passes | the C1-C6 checks at the sites in `SEATING-REGRESSIONS.md` |
| C8 | Every airside touch point is smooth | <= 0.05 m | TO EXTEND from C4's reader and the replay's anchor record |
| C9 | No step along a road or rail | 0 | TO EXTEND from the road families of `check_grade.py` |
| C10 | Real walls, bridges, tunnels and cuts | right / wrong height / missing / false, listed | truth lists (KPHX, KDFW 2026-12-23) |

Any fallback that changes grouping or seating (a skipped row, an unread
model, a class defaulted) is a logged warning with a count, and fails the
integration build.

## How work on this contract runs

- Every new objective starts with a goal card the owner approves
  (`docs/GOAL-CARD.md`).
- Misses count against ONE product goal: "groups stay whole and sit on their
  ground". After two misses on it, the review must REMOVE code or rules
  before it adds any (a new mechanism only when nothing can be removed).
- A replacement mechanism deletes the path it replaces in the same round.
  Every lane report gives net lines.
