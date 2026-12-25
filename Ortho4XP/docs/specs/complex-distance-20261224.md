# A large complex keeps the author's heights (RULINGS 2026-12-24a)

Owner's words: RULINGS 2026-12-24a (branch claude/project-thread-zad9bu). Plan of record: docs/SEATING-CONTRACT.md. Airport: KPHX; KMRY is the reference.

## What is built (amended 07:05, 14:56Z and by RULINGS 2026-12-24c; this section states the code)
1. ONLY MODELS JOIN MODELS (24c); a sheet of his ground joins nothing. A model that is no loose item,
   no fence, no free wall and no pavement furniture stands by itself: a fixed one by its outlines in
   the file, one placed over the ground (15 m or larger, at a height of his) by its plan. Two are one
   COMPLEX when they lie nearer than `[building_pad] complex_apart_m` (20 m). Measured by the models
   alone at KPHX: the terminals, garages, control tower and track are one piece from 10 m up; 20 m adds
   one industrial building beside the west freeway bridge (19.9 m). At KMRY the walls and the kerb
   building of the front road stand 18.9 m from the terminal: at 10 m they rose 1.5 m over it (solved);
   its hangars, 31 to 37 m apart on a slope, stay apart. A rail track joins what it connects, and
   nothing bends or tilts (owner 14:56Z), but, since RULINGS 2026-12-25b, a long rail track that
   alone joins two complexes: it tilts between them (`Ground.tracks`, `authored_links._tracks`).
   Cars, fences and free walls join by TOUCH only: one that touches a complex, itself or through
   others of its kind, goes with it (cars in a garage, KMRY's hill walls); the rest join nothing, hold
   none of his ground, and follow ours. `airport/authored_links.py` `_standing`, `_numbered`.
1b. HIS GROUND goes with the complex whose models hold most of it, that is the 5 m round its models
   and the ramps, roads and banks that meet it, not the sheet; what no model holds goes with the
   nearest within 20 m, itself or by others (the approaches of a bridge, 14 m apart at KPHX). The rest
   of the sheet is ours, and so is a ramp near no complex (KMRY 36.58474,-121.84763 on its own stood
   1.7 m over the survey).
   WHY THE MODELS PLACED OVER THE GROUND TOO: the file alone parts KPHX's Terminals 3 and 4 and the
   east side (most piers stand 50 to 140 m from anything the file outlines).
2. Every shape and every fixed-height row in a complex has that complex's number: one height change
   each, by the existing `_net` / `_lean` / `_pull`. Thresholds move last and least (2026-12-21b).
3. Any other fixed row: the complex whose model or ground its lowest corner stands on, else it is alone
   and keeps its height over the terrain at its place, then follows the solved ground there. A chain of
   large models over the ground that reaches no fixed model is one only where it touches.
4. A model over the ground that belongs to a complex keeps the author's height (`joined`) and moves
   with it; one that is loose (cart, lamp, car), a fence, or with nothing else near stays on the
   ground. Its height is found by `_Heights` as before. MEASURED: one zero per complex would match at
   most 106 of KPHX's 173 such models within 0.1 m (39 with the fixed rows' zero, none with the
   airport's reference elevation): the terminals stand on two levels, 337.5 and 343.2 m.
5. A pad of ours has the number of the model or ground it is under, which is its complex's.

## What is deleted
`_touch`, islands, `_stands`, `_gather`, `_long`, `_between`, `_one_level`, `_lying`, `on_our_pads`;
`Ground.ties / unknown / low / lying / links`, `Tie`, `Bend`, `seat_rows(... lying)`, `bent_splits`, the
"grid" warp of `airport/obj8_warp.py`, their sidecar records and their tests. Kept, and why: `_Pack`,
`_Parts`, `_joint_votes`, `_Heights` (point 4), `_stood_walls` (`Ground.stood`, read by
`planar/author_pads.py`).

## Pass bar (KPHX replay, capture lbend tmp/m640/KPHX.pkl, baseline tmp/m640/KPHX.log)
- C2: every fixed-height row of a complex moves by one number: 0 rows off it by more than 0.01 m.
- The airside is legal: no slack left, or the thresholds moved and named.
- C1, C3 to C9 on the products: counted before and after at every KPHX row of
  docs/SEATING-REGRESSIONS.md, any row worse than the baseline named with its cause.
- The ground meets the complex: list where it is raised or cut by more than 2 m, with sites.
- Load: number of model files opened, and the clock of the authored-ground step, before and after.
- KMRY replay on the same code: reported against handoff_1224/kmry_good, and legal.
Stop and report if a complex cannot reach the runways legally: that is the owner's question.
