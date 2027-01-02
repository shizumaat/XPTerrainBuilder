# 1.0.656: state while the Mac sleeps (2027-01-01, 11:15 PST)

- VERIFIED BASE: `1a9179483`. Full macOS suite passed on its parent (two register fixes after it); compared with 1.0.655 at 46 airports. Issue work starts from this commit.
- UNVERIFIED TIP of this branch: the base plus two unfinished lanes, merged without conflicts. 459 tests of the touched files and all ratchets pass; the full suite has not run on it. Do not build an app from it.

## Lane 1, road bridges meet the ground (43db5cffd, 1cd9bbb7a, 2fb677471, eaf655cdb)
KPHX replay: ends more than 0.3 m off went from 35 of 54 to 8. Left: BridgeEast11 S is a measuring error; BridgeEast12 NW is the pack's fault (its ends disagree by 10 m); BridgeEast3 S and the two BridgeEast1 ramp feet lie on or under the author's own ground; BridgeEast5 NW, BridgeEast12 SE and the Terminal 3 link road S are open.
Cloud can do, with made-up models:
1. Stale deck. A bridge's deck as the height file reads it (`derived`, structure -1) stays at the file's height when `authored_ground.bridged` seats the bridge, so `_over_a_road` leaves the pad beside it at the survey (BridgeEast5). Plan: in `bridged`, drop a deck where over half its area is under a model with how == "its ends".
2. Terminal 3 link road S (33.434808,-112.007966): a roadway attached to a building gets no end from `road_ends`; the ground beside it is a dip 3 to 5 m wide, 1.4 m deep. Owner, RULINGS 2027-01-01a: the ground comes to the end.

## Lane 2, pads off their ground (fa1661e62, 86bfd2738, `airport/underside_grid.py`)
Cured before the solve: CYYZ 43.686323,-79.613164, three KMCI places, KSEA Concourse N.
Cloud can do, with made-up models:
3. LGAV 37.934747,23.942090: a false ditch; `_sight` draws two rays from a platform's narrow end to the walls of a bridge.
4. The rim rule's slope limit has no made-up model.
5. KRDU 35.879746,-78.788710: a bridge's slab ends drawn 4 to 6 m into level ground count as ground. Extending the skirt rule cured it but moved CYYZ and LFLL pads 2 to 9 m down, so it was taken out. Only with another idea; one try.
OPEN, needs the Mac: fa1661e62 moves many LFPG pads 1.2 to 2.5 m down (49.013597,2.544319: 108.07 to 105.54 m, survey 107.8). The lane may not ship before this is explained.

## Also useful in the cloud
6. The full suite on Linux on the tip, each failure with its cause.

## Rules for the cloud
- Own branch per task, started from the tip (issue work: from the base). No push to this branch, no merge, no pull request to main, no app, no release, no closing of issues.
- Existing passes first (`tools/blast.py --find`), delete what you replace, no airport-specific code or tuned numbers, a made-up model that fails before and passes after. One round each, then stop and report.
- Results are unproved until the Mac has replayed them. Never claim a cure at an airport.

## Only the Mac, in this order
1. Merge the cloud results that are wanted, then explain the LFPG pads (comparison sides are stored).
2. KPHX capture and replay (about 35 min), bridge ends measured again, pictures of what is left; 80 apron samples moved up to 0.17 m, find why.
3. Quick comparison at all airports; look at KLAX, LFPG, LFLL, LGAV.
4. Replays KDFW, CYYZ, LFPG; group integrity; full suite.
5. One full KPHX solve, then the app.
