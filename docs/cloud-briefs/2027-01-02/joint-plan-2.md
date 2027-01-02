# JOINT-PLAN-2: the in-app score that chooses

Replaces the "1 of 13" of FABLE-REVISION.md section 7 (two arms only). All numbers HINDSIGHT, saved products (`review/fable2/arm3`, `wall`).

## What the two trials showed
**Seats.** The recorded wrong seat, our fixed seat and the pack's own placement, on one ground, scored by outline kept. Of 13 known faults:
- the right one won 5 (KLAX, KBUR, LFPG, KATL wall, Terminal 4 blocks);
- the wrong one lost and the other two tied 2 (LSGG, KRDU);
- the pack's placement beat our fix 1 (LPPT Bridge_04; not callable);
- blind 1 (KPHX bridge ends); not run 4 (HECA twice, LSGL, T4 -1.8 m).

**It never chose the recorded wrong seat.** Caveat: the ground was shaped for the fix. The end gap was not run; the engine already chooses by it in one place (`geom/authored_ground.py:1173`).

**Ground at walls.** 20 KPHX places (every 5th slot and cliff row), 10 unlisted on the same steps; variants weld, cut, bank; scored by the handover check's step reading.
- Free choice: 9 mended, 9 partly, 2 blocked; bad metres 291 to 112. But 9 of 18 picks moved a road or lot (one raised 89 m2 of road 2.4 m under a bridge).
- Pavement may not move: 4 mended, 5 partly, 11 left; 291 to 202 (31 % fewer).
- Unlisted: 0 of 10 made worse.
- Six side cuts read: 2 right; 1 false alarm, rightly left; 1 under a bridge (the score cannot say which pier owns the step); 2 cliffs between two paved levels, nothing to choose.
- "Mended" is partly by construction: a variant is built to satisfy the reading.

## Does one three-term score hold?
(a) outline kept: yes, no naming. (b) end gap: it must know which edge of a deck is an end: a recogniser, the one behind the Terminal 4 blocks. (c) slot and cliff: a reading of our own ground with nine constants, blind to pavement. So one score with two rules: no change that makes another term worse within reach (this would have stopped the Terminal 4 blocks), and paved ground never moves.

## Steps
0. **Difference score on every engine change** (half a day; FABLE-REVISION section 5). Deletes seat_measure.py's absolute verdict.
1. **Seat chooser, one place** (one day). In `ground_fit` (geom/authored_ground.py:943) the first reader that answers wins (contact, wall, floor: line 1015); ends are compared apart (1173). Instead every reader returns its seat, the pack's placement is always one, and one comparison picks: gross, visible, earth moved, by (a) and (b). Deletes the order at 1015 and the special case at 1173; the one-storey bound (`constraints/authored_ground.py:559`) stays. Before the ground solve: no second solve (after it: one more; replay 1 to 4 minutes, untimed at KPHX).
   Limits: on replays of the seven pairs and ten unused airports no recorded or planted wrong seat is chosen (one is a stop); the fixed seat or a tie at 80 %; no passing regression row moves. Untested: scoring before the ground exists.
2. **Ground variants at wall lines, unpaved ground only** (one day) after `run_last_stages` (pipeline/build.py:1039); 31 places took 28 seconds. Limits: KPHX's 96 rows and the walls at KMSO, KBIL, KDFW: bad metres down 30 %, no pavement moved, no unlisted place worse, ten side cuts read. Under 15 % or any pavement moved: stop. Nothing is deleted before it passes.
3. **Choosing cannot mend**, listed for 1.0: cliffs between two paved levels, a rigid model on unlike ground (KRDU), decks on a crowned runway (LFPG), airside inputs (KDFW).

## Probability
Step 0: 75 %. Step 1: 55 %. Step 2 at 30 %: 50 %; at 60 %: 15 %.

## Noah decides
1. Where the score cannot tell our seat from the pack's: ours within a storey, the pack's beyond (today's rule), or always the pack's?
2. A slot behind a wall that closes only by raising a road: leave and list it (our advice), or move the road?
3. A cliff between two paved levels, no wall in the pack: a bank, a wall of ours, or leave and list?
4. The 1.0 bar: "no gross loss against the accepted build and the pack's placement"?
