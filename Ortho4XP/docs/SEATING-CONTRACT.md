# Seating contract (owner-approved 2026-12-18, RULINGS 2026-12-18r)

The ONE page every seating, grouping, pad, bridge, rail and groundside brief
cites. It states the owner's design and the checks that prove it. Mechanism
lives in specs; a spec that contradicts this page is wrong. Changing this
page is the owner's call only.

Retrospective that produced it: owner thread "Retrospective on object seating
and grouping", doc https://claude.ai/artifact/AaLQmFjZFUhCEWBwjQC1T7.

## The design (seven items)

1. **Order.** Form object groups first. Solve the airside so it serves every
   group's airside contacts (doors, stands, a group's second contact) within
   grade, treating one group's contacts as ONE rigid set; then hold it. Then
   seat the groups, cut their pads, grade roads, lots and rails to the pads
   and the airside, and shape the remaining terrain.
2. **A group** is whatever you can draw one continuous line around from
   above. Fences, walls, hedges and flat ground sheets never join buildings.
   One model's (one anchor's) connected pieces are never in two groups.
3. **Rigid.** A group keeps the pack's relative heights and moves by one
   offset. Nothing inside it is seated on its own, vehicles included; only
   item 6's exceptions keep their own rule.
4. **Seat.** A group whose floor touches apron sits at apron level. The
   airside moves as far as grade law allows to serve the whole group; grade
   law is the ONLY limit, with no fixed distance cap (owner 2026-12-18T14:26Z,
   retracting 12-17a (4)'s 1.0 m). Otherwise the group sits where its roads
   reach it within grade, else on its ground.
5. **Pads.** Each group gets a pad over its outline, cut into one piece per
   underside level (usually 1 or 2). A group with more than 5 levels is
   reported. Pads are set before any road is graded; roads weld to pad edges.
6. **Exceptions, each on its EXISTING code.** Bridges and tunnels: deck flush
   with what it carries, ends meeting the road or taxiway (bridge code).
   Rail and people-mover spans: tilted between stations, piers stretched to
   the ground (deck warp). Fences: skewed to the terrain. A retaining
   wall stands with its top at the ground it holds back; no group moves it.
   Trees and lone objects: on their own ground.
7. **Checked on every build, at every touched airport** (table below).

## The checks (the pass bar)

Absolute bars on the products, never "no worse than the control". A control
comparison is reported beside them, never the pass. Lanes run them on the
fast pad and seat check (`tools/v2_solve_replay.py --replay CAP --from
classify --judge`, 1-4 min) while iterating; full builds run once per touched
airport, in parallel, only before an app goes to the owner (RULINGS
2026-12-18b (5)).

| # | Invariant | Bar | Instrument |
|---|---|---|---|
| C1 | No group comes apart | 0 hard lines | `tools/harness/group_integrity.py` G0-G4, G8, G9; G10 for a pack that ships its own ground (his connections, RULINGS 2026-12-22b to 22f; on a replay too) |
| C2 | No piece more than one storey (3 m) from where the pack puts it without a second witness | 0 | `group_integrity.py` G5 |
| C3 | Floor contact on its pad or pavement | <= 0.05 m on pavement, <= 0.5 m on a pad or ground | observer / `drawn_gate.py` per group, every group (TO EXTEND: today named sites only) |
| C4 | Bridge, tunnel and rail ends meet their way | <= 0.05 m step at each end; a rigid bridge deck's corner <= 0.08 m where the read proves the way's own slope along that end is the cause (no height of the deck keeps the end within 0.05 m; RULINGS 2026-12-19b) | bridges: `drawn_gate.py` layer `bridge_ends` (`drawn_deck_trench.bridge_end_rows`); tunnel and rail ends TO BUILD |
| C5 | Airside grade | no new airside grade violation; runway thresholds on their pins | `check_grade.py` law-true, airside families |
| C6 | Pad levels per group | <= 5, else listed | pad read (`--pad-read`) |
| C7 | Used-to-work set | every row passes | the C1-C6 checks at the sites in `SEATING-REGRESSIONS.md` |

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
