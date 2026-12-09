# lrwyletter resume (stopped 2026-12-09 for owner sleep)

DONE (commit bbfee4451 on claude/lrwyletter, base origin/claude/beta12-int 84676a12c):
- `law/reference_code.runway_code_letter`: lift = min(ramp lift, width letter); comments in
  `approach.py`, `rulesets.toml` fixed; RULINGS 2026-12-09r OWNER appended (with census numbers).
- Tests: test_design_letter (new cap test + KBIL case), test_runway_witness fixture letter C->B; 16 + 103 pass.
- Census (Global, 11-07a vs 12-09r): 1,673/37,906 runways drop a letter at 1,301 airports
  (E->D 346, C->B 247, F->E 211, C->A 183, F->D 150, E->C 147, E->A 109, D->C 105, E->B 80, D->B 45,
  F->C 22, D->A 15, F->B 7, F->A 6); FAA zone 2 narrows on 231. Certified touched: KBIL 07/25 +
  10R/28L D->B, KMSO 8/26 D->B (zone2 76.2->22.9); KDEN/KATL/LGAV F->E (KATL 9L/27R F->D), LDSP 05/23 E->D.
- LPV finding: CIFP route type R/H -> `apv` -> status INSTRUMENT (non-precision columns). KBIL R07/R25
  are RNAV, so 07/25 reads 22.9 m / RSA 91.4 m, not the <3/4-mile 45.7/182.9 m. Owner question if it matters.
- Ratchets: dupes/near/unused/layers PASS; LINT ratchet REFUSED E501/I001 rise that is on the base
  branch (lane's changed files do not rise).

IN FLIGHT (stopped, scratch deleted): KBIL A/B replays emitted (ctl 593 ways, arm 604 ways); not yet diffed.

NEXT (from Ortho4XP/, worktree via `tools/harness/lane_worktree.sh up lrwyletter origin/claude/lrwyletter`):
  S=<scratch>; for each of KBIL KMSO LDSP KDEN LGAV KATL:
  git show HEAD~1:Ortho4XP/src/auto_patch_v2/law/reference_code.py > src/auto_patch_v2/law/reference_code.py
  venv/bin/python tools/v2_solve_replay.py --capture ICAO --out $S/ctl_ICAO.pkl
  git checkout HEAD -- src/auto_patch_v2/law/reference_code.py
  venv/bin/python tools/v2_solve_replay.py --capture ICAO --out $S/arm_ICAO.pkl
  venv/bin/python tools/v2_solve_replay.py --replay $S/{ctl,arm}_ICAO.pkl --emit $S/emit_{ctl,arm}_ICAO --rebake-plan
  venv/bin/python tools/airside_value_delta.py $S/emit_ctl_ICAO/ICAO_auto.patch.osm $S/emit_arm_ICAO/ICAO_auto.patch.osm --by-ref
  Report movers by RULINGS 12-07d template; KBIL --site list for the 25 end.
(HEAD~1 meaning: the commit before bbfee4451; adjust if more commits land.)
