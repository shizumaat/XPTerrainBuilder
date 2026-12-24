# A large complex keeps the author's heights (RULINGS 2026-12-24a)

Owner's words: RULINGS 2026-12-24a (branch claude/project-thread-zad9bu). Plan of record: docs/SEATING-CONTRACT.md. Airport: KPHX; KMRY is the reference.

## What is built (amended 07:05 and 14:56Z; this section states the code)
1. A COMPLEX is found by plain distance in plan, `[building_pad] complex_apart_m` (20 m; at 50 m four KMRY hangars that step down a slope 31 to 37 m apart became one, 0.8 m off the apron, and KPHX is one piece from 10 m up): his shapes,
   the file's outlines of his standing objects (`Ground.outlines`), and the plan of each model 15 m or
   larger that the pack places over the ground and that stands at a height of his. A fence and a free
   wall join nothing (SEATING-CONTRACT). A rail track joins what it connects, and nothing bends or
   tilts (owner 14:56Z). `airport/authored_links.py` `_numbered`, `_complexes`.
   WHY THE MODELS: the file alone parts KPHX's Terminals 3 and 4 and the east side (most piers stand
   50 to 140 m from anything the file outlines, and it states no height for them).
2. Every shape and every fixed-height row in a complex has that complex's number: one height change
   each, by the existing `_net` / `_lean` / `_pull`. Thresholds move last and least (2026-12-21b).
3. A fixed row: the complex nearest to its outline (else its lowest corner) within the distance, else
   it is alone and follows the ground at its place. What the file says nothing near, a fixed model or
   a chain of large models over the ground, is one only where it touches.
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
