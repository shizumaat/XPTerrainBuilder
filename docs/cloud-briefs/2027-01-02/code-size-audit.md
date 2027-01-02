# Code size and test audit, 2027-01-02, tree 986613092

Read only. Scripts and raw tables are beside this file. "Measured" = counted by a script on the pinned tree or git history. "Estimate" = my judgement, always a range.

## Verdict
Yes, it is bloated, but it is not half dead. The engine (Ortho4XP/src) is 599,173 lines of code files, 2.6 times the 232,892 left by the cut of 2026-10-04.
- Measured: about 18,000 lines cannot be reached from the app. Another 22,500 belong to the old object seating, which none of the recent runs I found used. Together about 40,000 lines, 7 %. A lower bound: module headers and constants are not in it.
- Estimate: 50,000 to 80,000 engine lines can go (8 to 13 %), with 35,000 to 60,000 test lines and 12,000 to 30,000 tool lines.
- The rest is live. It is large because rules, passes and special cases were added and few were merged. Only the rule census can shrink that part.
- Deleting dead code does not make builds faster: it does not run.

## 1. Size (measured)
| area | files | lines | code | data | docstrings | comments | blank |
|---|---|---|---|---|---|---|---|
| Ortho4XP/src | 1,709 | 599,173 | 356,916 | 8,615 | 128,874 | 49,809 | 54,959 |
| Ortho4XP/tests | 1,719 | 437,733 | 293,010 | 1,584 | 50,907 | 22,527 | 69,705 |
| Ortho4XP/tools | 261 | 125,780 | 82,818 | 589 | 21,673 | 10,408 | 10,292 |
| Swift Sources | 291 | 45,652 | 33,530 | 0 | 48 | 8,278 | 3,796 |
| Swift Tests | 122 | 10,221 | 8,474 | 0 | 0 | 897 | 850 |

The dispatch counts (604,398 and 126,017) included .md and .toml. Blank lines inside docstrings count as docstring.
Checks: `wc` agrees to one line. Re-emitting src from its syntax tree without comments or docstrings gives 309,686 lines and 299,560 statements (tests 271,036, tools 67,003).

| inside src | files | lines | code |
|---|---|---|---|
| auto_patch_v2/airport | 427 | 148,992 | 89,691 |
| auto_patch_v2/planar | 161 | 55,158 | 33,009 |
| auto_patch_v2/constraints | 112 | 43,280 | 25,731 |
| auto_patch_v2/pipeline | 47 | 19,342 | 10,187 (+3,524 data) |
| auto_patch_v2/classify | 52 | 16,115 | 9,330 |
| auto_patch_v2/geom | 76 | 12,521 | 7,096 |
| auto_patch_v2/model | 49 | 10,213 | 4,606 |
| auto_patch_v2/solve | 29 | 9,729 | 5,509 |
| auto_patch_v2/verify | 28 | 7,109 | 4,335 |
| auto_patch_v2/law | 28 | 6,834 | 3,064 |
| auto_patch_v2/emit | 15 | 6,063 | 4,051 |
| auto_patch_v2, all | 1,026 | 335,373 | 196,614 |
| O4_*.py | 245 | 111,212 | 67,551 |
| auto_patch (old) | 52 | 48,744 | 25,366 |
| o4_engine | 135 | 41,236 | 24,982 |
| O4_Qt_*.py | 122 | 33,638 | 23,444 |
| elevation_access | 84 | 21,491 | 14,164 |
| tile_bundle / patch_library | 36 | 6,673 | 4,124 |
| Unused (upstream leftovers) | 9 | 806 | 671 |

The O4_*.py core began as the vendored Ortho4XP and has been edited since; I did not separate original lines. Documents (docs + Ortho4XP/docs) are another 392,342 lines, all file types.

25 largest files (lines): tools/check_grade.py 14,412; tests/test_harness.py 12,482; O4_Airport_Elevation_Insets.py 11,517; tests/test_airport_elevation_insets.py 7,064; O4_Qt_GUI.py 6,876; auto_patch/config.py 6,668; auto_patch/object_terrain_features.py 6,512; tools/harness/build_airport.py 6,243; pipeline/stage_code.py 4,963; O4_Vector_Map.py 4,871; tools/v2_solve_replay.py 4,528; test_authored_ground.py 4,511; test_v2objsplit.py 4,395; auto_patch/post_mesh.py 4,089; BuildModel.swift 3,879; O4_Imagery_Utils.py 3,639; O4_Elevation_Level.py 3,590; auto_patch/object_anchor.py 3,585; o4_engine/session.py 3,525; o4_engine/parallel.py 3,392; O4_Mesh_Utils.py 3,114; O4_Vector_Utils.py 3,036; tools/harness/census.py 2,866; airport/road_ramp.py 2,863; scripts/check_frozen_tile.py 2,628.
Longest functions: planar/structures.py:211 build_structures 1,890; airport/placement_plan.py:233 build_splits 1,487; O4_DSF_Utils.py:971 _build_dsf_body 1,421.

## 2. Growth (measured, thousands of lines / code lines)
| date | auto_patch | auto_patch_v2 | all src | tools | tests | Swift Sources |
|---|---|---|---|---|---|---|
| 08-01 | 139 / 83 | 0 | 191 / 119 | 28 | 90 | 9 |
| 09-01 | 224 / 123 | 0 | 282 / 163 | 59 | 198 | 10 |
| 10-01 | 230 / 126 | 103 / 60 | 406 / 235 | 91 | 295 | 11 |
| 10-04, before the cut | 230 / 126 | 115 / 66 | 422 / 243 | 96 | 317 | 11 |
| 10-04, after the cut | 41 / 21 | 115 / 66 | 233 / 139 | 77 | 206 | 11 |
| 11-01 | 40 / 20 | 172 / 98 | 329 / 193 | 84 | 282 | 28 |
| 12-01 | 48 / 25 | 286 / 165 | 534 / 315 | 108 | 397 | 44 |
| 12-22 | 49 / 25 | 316 / 183 | 576 / 341 | 120 | 420 | 45 |
| now | 49 / 25 | 335 / 197 | 599 / 357 | 126 | 438 | 46 |

**What the owner remembers.** The cut landed 2026-10-04 (1199d413c, RULINGS 2026-10-04j), not 09-13, when v1 was ruled retired. auto_patch went from 229,735 lines to 40,938: the "over 200,000". The whole engine went from 421,700 to 232,900, minus 45 %: "in half". This match is my inference. I found no record of a doubled speed; that cut left every test patch byte-identical.

**Where it grew since the cut:** v2 airport +106,886 (3.5x), O4_*.py +48,624, v2 planar +36,186, o4_engine +35,525 (7.2x), Qt +25,378, v2 constraints +24,971, elevation_access +21,491 (partly moved code).
**Fastest weeks, src:** 11-09 to 11-16 +76,100; 11-16 to 11-23 +65,500; 11-30 to 12-07 +35,500.

**Since the rules of 2026-12-22** (base 11e13c269, net difference of files):
| | added | deleted | deleted per 100 added |
|---|---|---|---|
| src | 29,904 | 7,277 | 24 |
| tests | 18,785 | 2,341 | 12 |
| tools | 6,187 | 541 | 9 |
| src, the 11 days before | 42,706 | 15,865 | 37 |
| tests, the 11 days before | 22,310 | 8,001 | 36 |

Growth slowed, but the share deleted fell. The rule has not yet changed the direction.

## 3. Do the rules work?
They hold what they count, and the recorded counts never rose: identical copies 53 to 8, near copies 71 to 69, unused definitions 1,281 to 1,248. The count accepts 1,245 definitions (37,463 lines) as normal today. Most of those are used inside their own file, so that is not a dead-code figure. What slips through:

1. **Tools count as users.** The ratchet's USER_ROOTS include the tools, so retired code stays if one tool calls it. Example: v1 seating. `post_mesh.discover_and_rebake_airport` (auto_patch/post_mesh.py:3476) has one caller outside tests, tools/object_seating_report.py:99; object_stage.py:24 itself calls that phase retired. Held by it: 3,615 lines in post_mesh.py and 2,499 in object_anchor.py. The gate lists neither.
2. **Private functions are not read.** `_bind_plan_wide` (airport/footprint_unit.py:875, 202 lines) has no caller, only comments naming it; 473 lines of that file are reachable from nothing.
3. **Code behind a fixed switch.** `[placement] ground_from_models = true` (law/structures.toml:1044) sends every pack with OBJECT rows down the new path. pipeline/build.py `pack_stage` then returns before the partition. All 473 partition lines I found in recent logs say "none"; all 221 object plans in recent replays carry authored ground and no old unit. With its entry points removed, 22,541 more lines become unreachable, in 149 files. It still has two users: objects-only companion packs (airport/companion.py:276) and airports with generated decks but no pack objects.
4. **Settings nobody reads or sets.** 158 of 277 constants in auto_patch/config.py are not read by live engine code (2,326 lines with their comments; 47 are read by tools, 95 only by tests, 16 by nothing). Of 197 O4_/XPTB_ variables read in src, 91 are named by no other code and 43 only by tests. 40 law values have no reader in code.
5. **The allow-list grew** from 25 to 136 entries; 19 of them are unreachable. One is deliberate: the parked Library panel (O4_Qt_Library.py:143).
6. **Same job, different text** passes every gate. Five files keep hand-written lists of modules for cache keys (stage_code.py 4,963 lines, provenance_code.py 1,487, O4_Step_Code.py 1,452, O4_Object_Stage_Code.py 520, partition_code.py 431).
7. **Airport-specific code.** The test looks for airport codes in strings and law keys. It cannot see a rule that only ever acts at one airport. Comments "MEASURED <airport>" in src: KPHX 168, KDFW 46, KATL 43, HECA 38. A hint, not proof.

**For the release:** the lint gate FAILS at this commit: rule I001 is 1,686 against 1,685. One import block needs sorting.

**Method and its limits.** Reachability resolves names from the two launchers, the engine session and the Swift resources. Result: 11,623 lines used only by tools, 4,186 only by tests, 2,005 by nothing. I checked 40 at random: one false hit (`__getattr__` in O4_File_Names.py), so check each before deleting. Swift was not checked for dead code.

## 4. Tests
17,517 functions give 21,459 cases: 812 are parametrised; five files add about 1,100 cases. suite2.log: 20,494 passed, 960 skipped, 2 expected failures, 1 unexpected pass, 1 error.
**Skips:** 936 of the 960, and the error, are the Qt window tests. They refuse a parallel run and need their own `-n0` run. I found no log of that run for 1.0.656. The other 24 need packs, captures or modules not on this Mac.

| area (by imports) | functions | cases | lines |
|---|---|---|---|
| auto_patch_v2 | 7,469 | 8,698 | 188,366 |
| tools, harness, scripts, hooks | 3,060 | 4,117 | 79,563 |
| auto_patch (old) | 1,911 | 2,248 | 51,411 |
| elevation | 1,370 | 1,681 | 34,685 |
| o4_engine | 1,479 | 1,937 | 34,613 |
| other O4_* | 1,369 | 1,841 | 28,157 |
| Qt window | 859 | 937 | 20,938 |

**Whole suite by pattern (measured, overlapping):** call a private name 3,211 tests (50,915 lines); replace internals with a stand-in 2,386; read source text 408 (6,691 lines); assert something is absent 102; same body but for constants 50 removable (415 lines); name code the app cannot reach 717 (13,459 lines), or 1,565 (27,177 lines) once the old seating counts as dead.
**Random sample of 100, read by me (borderline calls mine, about plus or minus 9):** product behaviour 66; product behaviour tied to an internal helper 16; tools and harness 12; source text or absence 2; no product behaviour (dead code, or the test's own fixture) 4. About 7 of the product ones test the old seating.

**Time.** 22 min with 8 workers is about 10,700 worker-seconds, half a second a test. No per-test record existed locally, so I ran 60 random non-Qt files in one process (788 cases, 262 s, on the busy Mac). 20 cases took 69 % of the time; 74 % took under 0.05 s. Slowest: test_parplanar `test_the_replay_pins_the_pool_budget` 51 s, test_v2channel `test_a_hole_and_neck_states_one_channel_with_no_mouths` 41 s.

**Can go with no loss (estimate):** 35,000 to 60,000 lines, mostly with the code they test. Fairly sure of the lower end, not of the upper. Deleting saves only 1 to 3 minutes; speeding up the slowest hundred or so could save 5 to 10.
**Must stay:** grade-law and solver tests, pack write and restore, tile and DSF writing, elevation sources, the engine/app wire format, frozen-build and Windows parity, and every test for a place the owner named.

## 5. Where time goes (recorded, no new runs)
399 airport builds since 12-22, 104,518 s. Builds ran beside other work, so these are indications.
1. **Load, 17 %.** Mostly deriving the author's ground: 281 s of 2,014 at KPHX, 92 of 423 at KMRY, 337 s at KDFW in one log ("what is one complex" 121 s, "what stands by itself" 84 s).
2. **The front half runs twice.** pipeline/prefix.py runs planar to constraints on the build's classification and again on one without roads; 81 stages are keyed twice in every recent record. Planar alone is 14 %. Whether the second run can reuse more of the first is the best speed question here.
3. **Waiting, 23 %:** worker start, slots, and another tile building the same airport (KPHX 2,012 s). Scheduling, not code size.
4. **Emit, 6 %,** but 400 s of 3,911 at KDFW and 255 of 2,014 at KPHX.
5. **Verify, 3 %,** and classify's "evidence" section, 95 s in one KDFW replay. auto_patch_v2 has 1,118 `unary_union` and 536 `STRtree` call sites; whether they repeat the same geometry needs a profile, which I did not run.
Trend: 85 airports have uncached v2 records from before 12-01 and after 12-22. The later ones took 1.5 times as long (median of ratios; load on the Mac not matched).

## 6. Plan (nothing before 1.0.656 ships)
Deletion in place, not a rewrite: the biggest removable blocks already have a working replacement, and a rewrite would put airports that look right at risk. Lines are estimates.

| # | step | engine lines | tests / tools | risk to airports | proof |
|---|---|---|---|---|---|
| 1 | Delete v1 seating (post_mesh, object_anchor, clusters, frame, rebake parts) and the tools that hold it | 9-11k | 6-9k / 1-3k | none expected | same patch bytes on replays, one tile build |
| 2 | Delete unread config constants, never-set variables, unread law values; move what check_grade needs to tools | 2-3.5k | 2-4k | very low | same patch bytes |
| 3 | Small dead code: Unused, O4_Recut_Water, the footprint_unit chain; move census code to tools | 3-5k | 1-2k | none expected | suite, imports, frozen build |
| 4 | Fix the gates: reachability from the launchers, private names included, tools not counted as users; allow-list entries expire; report lines deleted per 100 added | +0.3k | - | none | must list the examples in section 3 |
| 5 | Rule census: at how many airports each grading rule acts. List to the owner before any removal | 0 | - | none | counters in replays at all test airports |
| 6 | Finish the one path: companion packs and generated decks onto it, then delete the old seating | 25-35k | 18-28k | medium | quick_compare everywhere, full solves and tile builds where companions or generated decks exist, contract checks |
| 7 | Merge or remove rules the census shows acting at one airport or none | 10-25k | 8-15k | highest | per rule: quick_compare, full solve where it acted |
| 8 | Retire one-off tools; speed up the slowest hundred tests | 0 | 10-20k tools | none | tool index, suite time |

- Step 6 needs the owner's go: RULINGS 2026-12-22h allows deleting the old path only after the test at KPHX and KMRY with their files hidden. I found no record that it passed.
- quick_compare does not see solved heights or the tile mesh, so it is not enough alone for 6 and 7.
- Step 5 is the promised rule census, and the only way into the live bulk: classify, planar and constraints are 114,553 lines. Do it after 1 to 4, so it counts only rules that can run.
- 142 tool files (48,942 lines) have not changed since 11-15: a list to check, not proof they are unused.

**Do not touch:** the solver and grade law, pack backup and restore, DSF and mesh writing, elevation sources, the event names shared with the Mac app, comments that explain rulings, and the parked Library panel without asking.

## Not verified
Dead code in Swift; whether the Qt tests ran for this release; per-test times for the whole suite (CI keeps them as artifacts, not downloaded); the "doubled performance" claim; companion packs in a real recent build (none in the plans I read).
