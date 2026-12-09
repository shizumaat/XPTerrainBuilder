# learth1 resume (earthwork-pass prototype, R0+R1) — stopped 2026-12-09 for Mac sleep

Branch `claude/learth1` (off beta12-int 699561b88, navscore included). Design:
`scratch-learth/earthwork-prototype-20261209.md` (festive-lamport tree). Tool:
`Ortho4XP/tools/earthwork_proto/` (INDEX row), twin `Ortho4XP/tests/test_earthwork_proto.py` (5 pass).

## Done
- R0: CTL = two-pass replay of `lb12r1/cap/HECA.pkl` at c058933d2; its patch is BYTE-IDENTICAL to
  `frames/lhecabis/HECA_auto.patch.m46f.osm` (+ `.axes.json`): use that as CTL, no re-replay.
  Pickles registered: `frames/learth1/{base,late}.pkl`. CTL late_stage clock 183.5 s (cut 21.5,
  derive 149.4, solve 12.7; niced replay); ledger ref 186.41 s. HECA DEM class coarse (30 m) -> sigma 3 m.
- Sizing at 2 m: 456,024 free nodes, 1.82 km2, 177 domain faces, largest piece 355 k nodes / 1.44 M edges.
- Navscore CTL card (patch surface): 1710.9 (`frames/learth1/nav_ctl.json`).
- P0 first read (BEFORE the stand-off fix below, superseded): pass 137 s (QP 102 s); M3 0 of
  55,902 standing nodes moved; M5 open ground 0 over 1:3; T3 in-domain steps 38 / 98.5 m -> 47 / 207 m
  (MISS), gantry 5/8.53 -> 5/8.25, G4319 6/13.94 -> 7/15.53, AWN 16/55.43 -> 12/45.01; 214 generated
  walls (4.3 km, h x len 7,145 m2 vs CTL replaced knives 13,672 m2, step sum 357 m).
- Bug found and fixed (commit after 60dc1ec09): a rim grid node in a STAND-OFF GAP was ABSENT, so
  landings / pads behind a stand-off were never welded (T3 landing11: collar dropped to DEM, 8.8 m steps
  "unlisted"). Now it reads its nearest standing face at the edge (as `patch_faces.across_gap`).

## In flight (killed)
- P0 rerun with the fix (table had reached pass 9; no result).

## Next (exact commands, from Ortho4XP/ of a fresh `lane_worktree.sh up learth1 origin/claude/learth1`)
    cp /Users/noah/XPTerrainBuilderData/.harness/frames/lhecabis/HECA_auto.patch.m46f.osm tmp/learth/ctl/HECA_auto.patch.osm
    cp /Users/noah/XPTerrainBuilderData/.harness/frames/lhecabis/HECA_auto.patch.m46f.osm.axes.json tmp/learth/ctl/HECA_auto.patch.osm.axes.json
    venv/bin/python tools/earthwork_proto/run.py tmp/learth/ctl/HECA_auto.patch.osm --out tmp/learth/p0 \
      --site gantry=30.111544,31.39146,150 --site G4319=30.1116804,31.3928104,150 \
      --site AWN=30.1118429,31.3935263,150 --site T3=30.1116,31.3930,600      # ~8-10 min incl. measures
    venv/bin/python tools/harness/drawn_navscore.py --icao HECA --patch tmp/learth/p0/HECA_auto.patch.osm \
      --patch-surface --label P0 --json tmp/learth/nav_p0.json \
      --against /Users/noah/XPTerrainBuilderData/.harness/frames/learth1/nav_ctl.json   # row 5
    venv/bin/python tools/harness/drawn_gate.py HECA --predict tmp/learth/p0/HECA_auto.patch.osm --site ... (same 4)
    O4_DEV_NICE=0 venv/bin/python tools/earthwork_proto/run.py ... --no-measure   # x3 foreground, row 7
- Diagnostic arm (not the verdict): `--holes free` (patch-hole rims free instead of rank-1 DEM welds; first
  read T3 46/151 m, walls 83 / 2,491 m2, QP 267 s). Sensitivity `--sigma-scale 4` / `0.25` once each.
- Then report rows 1-7 for HECA P0; R2 (E1, LDSP/KEGE/BIKF) NOT started.
