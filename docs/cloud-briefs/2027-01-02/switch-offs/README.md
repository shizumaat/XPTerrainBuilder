# Switch-offs: one patch per rule group, for comparison only

Plan approved by the owner 2027-01-02: switch a group off, compare all test airports, look at every
changed place, delete the group if nothing is visibly worse. These patches are never merged. Each makes
the group's entry functions return their neutral answer at once, so the group does nothing while the rest
of the engine is unchanged. The deletion is a separate commit, written once the comparison passes.

All apply to `c4e1a2681` (1.0.657 source, the unused code removed, the rule census added, three functions put back) on
`claude/project-thread-hlaqaf`. Each stands alone; they are not stacked.

## How to compare one

    git worktree add --detach ../sw-02 c4e1a2681
    git -C ../sw-02 apply docs/cloud-briefs/2027-01-02/switch-offs/02-open-channels.patch   # path from this branch
    venv/bin/python tools/harness/quick_compare.py --base c4e1a2681 --candidate ../sw-02 --top 12

The base side is computed once and reused by every group. "Solve" groups change nothing before the solve:
compare them with `tools/v2_solve_replay.py --replay CAP --from constraints --judge` on both trees.

SAME at an airport means the group does nothing there. For every CHANGED place: coordinates, both heights,
and whether a person looking at it in the sim would call it worse. KPHX is read first on every group.

## The groups, in the order proposed

"Lines" are source lines only this group keeps alive (a static count; tests, settings and docs come on top).
"Named" are the airports its own comments name most, so the places to look at first.

| # | Patch | What stops | Lines | Named | Ends up under | Compare |
|---|---|---|---|---|---|---|
| 1 | 02-open-channels | A road or rail in a long open cut under a crossing keeps its own floor | 1,730 | LGAV, KDFW, KPHX, HECA, LEMD | author's ground, else survey | quick |
| 2 | 06-extra-pavement-pieces | Strips and lots added along facades, fences and walls | 920 | KSFO, KCRW, KSDL, KBNA, HECA | survey | quick |
| 3 | 07-kerbs-and-frontages | Terminal kerb lines, forecourt roads, lots split off at a storey | 472 | KASE, LPHR, HECA, LDSP | building whole on its pavement | quick, then solve |
| 4 | 04-pad-shelves-and-terraces | A shelf under a building past its apron's edge; an apron split into terraces | 425 | KASE, HECA, KATL | building whole on its pavement | quick |
| 5 | 03-wall-made-ground | Slopes, kerbs and cuts made from a wall where the author has no ground | 400 | KATL, KBIL, KCLT | survey | quick, then solve |
| 6 | 01-old-survey-fill | Fill up to a runway where the survey is older than the airport | 379 | KATL | survey, runway law stays | quick, then solve |
| 7 | 15-viaduct-roads | A road under stacked viaducts is sunk a mouth's depth | 190 | LFPG | clear tunnels only | quick |
| 8 | 16-road-corrections | Five corrections to landside road heights after the airside is solved | 967 | HECA, KATL, KEGE | road at grade on the survey | solve |
| 9 | 14-pads-in-one-piece | A pad is cut into blocks, levels, landings and collars | 4,077 | HECA, KATL, LFLL, KMCI, PHLI | building whole on its pavement | quick, then solve |
| - | 13-levels-under-buildings | The part of 9 that gives a pad a lower level | 958 | PHLI, LFLL, KATL | (inside 9) | only if 9 is worse |
| - | 05-levels-over-covered-roads | The part of 13 for covered roads and stations | 38 | ENGM | (inside 9) | only if 13 is worse |
| 10 | 12-model-track-bends | Ground under a rail track that came down | 90 | KPHX | author's ground | quick |
| 11 | 08-model-columns | The pad beside a model on columns runs on under it | 104 | KPHX | building whole on its pavement | quick |
| 12 | 10-model-banks | A sloping solid in a model is a bank | 121 | KPHX | author's ground | quick |
| 13 | 11-model-ramps | Double ramps up to a garage shape the ground | 167 | KPHX, KMRY, KDFW | author's ground | quick |
| 14 | 09-model-sunken-floors | Ground between objects in a trench is the trench's floor | 220 | KPHX, KMRY | author's ground | quick |

All sixteen together: about 10,400 source lines.

## What to know before reading a result

- **Groups 10 to 14 were written for places the owner pointed at on KPHX.** They are last because KPHX must
  not lose ground, and are expected to stay unless KPHX reads the same without them.
- **Groups overlap.** 9 contains 13 and 05. 3 and 8 share the forecourt roads. 5 and 8 both act where a road
  meets a wall. When one is deleted, compare the next from the new base.
- **Group 6 guards a runway on fill.** Where the survey is newer it does nothing. Keep it if any airport's
  runway edge drops.
- **Group 1 may open a hole at a real road cut.** Look at each road under a taxiway bridge.

## Not offered for switch-off

- Runway, taxiway and apron grading, including what decides whether a page is apron: the owner calls it solid.
- Our own generated bridges (9,200 lines) and mapped tunnels (13,300): wanted features. Clear tunnels are one
  of the five rules; what can go is the handling of unclear ones, which needs the census first.
- The object partition, group seating, pits and basins read from pack objects (about 15,400 lines, static
  estimate): the old seating path. The owner kept it on 2026-12-22 and it needs the owner's own yes.
- The rest of the landside road code (about 9,500 lines): a road still needs one plain law, so this is a
  replacement and not a switch. It comes after 3, 5 and 8 show what is left.

## Checked in the cloud

Seven test files that build whole made-up airports (131 tests) ran on each patched tree. Nothing crashed. One
test differs with 14: a height 0.1 mm from its expected value, just over the limit. These airports have few
of the places the groups act on, so this shows that the switched tree builds, not that the group is unneeded.
Tests written for a group itself fail with that group off, by design.
