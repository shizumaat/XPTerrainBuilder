# lrowscale - state at the pause (2026-12-19, work in progress, not for 1.0.630)

Goal: the solver reaches every airside limit it could have met. Base 2a066c759.
Two changes are on `claude/lrowscale`, and they are separate candidates:

1. THE SCALING FIX (26f96b394): every hard row is weighed in one metre scale.
2. THE LOOP (the WIP commit): `[design] polish_rounds_max` (2) is deleted; the
   multiplier rounds end by `solve/feasibility.HardRounds`.

The reporting (98232d656 and after: status `hard_unsettled`, tiers, bars) serves both.
Neither may merge alone yet. Rule from the master: if the loop alone does as well as
the loop plus the fix, the fix is dropped; the fix needs a gain on 2a066c759 to merge.

## Stop rule and judging order

Stop when every hard row is within `hard_tol_m` (0.02 m), or after
`polish_patience_rounds` rounds in a row without a better surface. The best surface
seen is returned. Runaway guard: `active_set_max_rounds` (200), printed and reported.
Rank, first difference decides: airside rows over 0.05 m; the worst of them; pad and
ground rows over 0.5 m; the worst miss; how many rows miss. A pad row with a point on
airside pavement counts as airside (`PAD_EDGE`).
`polish_patience_rounds = 3` is PROVISIONAL. OMDB's loop-only history improves after
gaps of 1-2 rounds (16, 17 flat, 18 better); the next gain, one row, took 12 more.
HECA must confirm or change the number; then write both histories beside it.

## OMDB, three arms, one saved stage 2 (`OMDB_ctl/stage2.pkl`)

Columns: rows missed / worst m / airside rows over 0.05 m.

| round | loop only | fix + loop |
|---|---|---|
| 0 | 589 / 0.532 / 35 | 643 / 0.532 / 37 |
| 1 | 165 / 0.243 / 4 | 178 / 0.244 / 6 |
| 2 | 92 / 0.200 / 0 (= control) | 103 / 0.199 / 4 |
| 3 | 53 / 0.152 / 0 | 58 / 0.153 / 3 |
| 4 | 36 / 0.140 / 0 | 39 / 0.141 / 0 |
| 10 | 8 / 0.054 / 0 | 7 / 0.054 / 0 |
| 15 | 4 / 0.024 / 0 | 5 / 0.025 / 0 |
| 18 | 3 / 0.024 / 0 | stopped at 16 |

Stage 1 holds in every arm (0 rows). So far the fix buys nothing at OMDB: the control
has no airside row over its bar, the fix with two rounds has 4 (all at
25.2296559,55.3952449), and the loop clears them by round 4.
The loop's surface move at OMDB, loop only, round 2 to last: median 0.000 m, p95
0.021 m, max 0.618 m on a service road at 25.229593,55.394699; mean |z - DEM| 0.3442 to
0.3409 m. The loop-only run was forced to 30 rounds, so "last" is past the stop rule.
The fix + loop column from round 5 on comes from the fix's own saved stage 2
(`hist/loop_OMDB.log`, earlier stop rule); the rerun on the control's state was stopped
at round 4 with the same numbers to there. Solve times: NOT MEASURED (loaded machine).

The fix's only proven gain: CYYZ `building33` 160.20 to 168.98 m, on lairgroup2
0c4e1ae63, not on this base.

## HECA still needs everything

* No capture exists on the pack installed 2026-12-18 17:31 ("HECA Cairo International
  Airport (Taimodels MSFS import)"). Every stored HECA capture I found is older;
  `lkphxlvl/cap/HECA.pkl` names a folder that is gone. Take one with
  `--capture HECA`, `O4_PACK_WRITES=measure_only`, then check the "without an
  outline" line.
* If planar crashes at `reach_under_covers.py:180`, use a56bef0e5 in a scratch tree
  for the measurement only.
* One control replay with `probe.py` saves stages 0-2; run the arms on the saved states.
* Per round: rows, worst, move (median, p95, max and its site), toward or away from the
  DEM and the pads. STOP if more rounds "cost surface" there as the old note said.
* THE FALL-RISE-FALL CHECK: the old note records 0.050, 0.039, 0.058, 0.040, 0.019 m on
  a fixture. Force about 30 rounds (last argument of `arm.sh`), find the longest gap
  followed by a real gain, and set the patience from it.

Then KATL, CYYZ (all three arms), KLAX, LGAV, SPJC, and KPHX last on
`frames/ldeckflush/kphx_jetbeam/KPHX.pkl` (check that its load stage fits this code).
Old-pack KPHX numbers are void. Still valid there: the tile seam at longitude -112 is
pinned to a DEM that climbs about 10 % at 33.4364,-111.99995 and 6 % at
33.4347,-111.99995, so the apron beside it cannot hold its limits. List such rows apart.

Also open: the RULINGS note ("MASTER'S APPLICATION") on the two-round limit; solve times
on a quiet machine; the solver tests on the loop (see the WIP commit message).

## Saved states, in /Users/noah/XPTerrainBuilderData/.harness/frames/lrowscale/

* `OMDB_ctl/`: stage0-2 and follow solve inputs with solutions, `r.json`, `z.npy`, log.
* `OMDB_fix/`: stage1-2 and report of the scaling fix with two rounds.
* `hist/`: round logs and per-round surfaces (`loop_*.pkl`).
* `CYYZ_lairgroup2_fix/`: the building33 evidence.
* `tools/`: `arm_ctl.patch` (control + reporting) and `arm_lc.patch` (loop only), both
  against 2a066c759; `probe.py` saves the states during a replay, `s2loop.py` /
  `arm.sh ICAO STAGE ARM [forced rounds]` run an arm on one. Their paths name a scratch
  folder (`S=`) holding the trees `ctl`, `lc`, `new`: set it first.

They are pickles of engine classes: they load only with code close to this base.

**Next week: take the loop alone and drop the scaling fix (the master's decision, from the OMDB result).**
