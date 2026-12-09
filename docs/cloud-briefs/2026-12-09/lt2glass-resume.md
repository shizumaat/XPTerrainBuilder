# lt2glass resume (2026-12-09, paused for Mac sleep)

Branch `claude/lt2glass` from origin/claude/beta12-int (8421470a2).

## Done
- (1) `agp_floors.flush` now ASKS the armed shared-repo guard first
  (`elevation_access.downloads._write_refused_by_armed_guard`, the shared
  helper the insets/coastline writers use) and drops a refused write,
  instead of try/catch (the guard's `SharedRepoWriteBlocked` is a
  RuntimeError, and a swallowed refusal fails the run).
  Test: `tests/auto_patch_v2/test_agp_floors2090.py::test_an_armed_guard_refusal_is_asked_not_raised`
  (11 passed with test_agp_riders2420). Not yet verified red-without-fix.

## In flight
- Nothing running.

## Next (item 2: HECA T2_glass.obj unit:46 at 30.112118,31.412026, O6 -0.337 -> -7.71)
1. `cd Ortho4XP && venv/bin/python tools/harness/frames.py list HECA` (lbuild12b = 1.0.619 good, lbuild12f/12h bad).
2. Object-plan replay on this branch:
   `venv/bin/python tools/v2_rebake_replay.py plan ...` (see `--help`) at the site; record T2_glass unit:46 dy and posts g53916 / g46821.
3. Repeat with each suspect reverted (`git revert --no-commit`): lkdenfix c45a6d5c7
   (agp_riders, buried-gap veto in footprint_view, group_write._rider), lldspB
   (jetway_strip graded faces, walled), lunrouted, lphli. Find merge shas via
   `git log --merges af73ce9bd..origin/claude/beta12-int`.
4. Mechanism by intervention; fix if narrow, replay protected airports
   (KEGE BIKF OMDB LGAV KBIL PHLI KDEN) per RULINGS 12-07d template.
5. `tools/ratchets.py` before report.
