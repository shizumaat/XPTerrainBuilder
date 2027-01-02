# False pits and ditches: cloud outcome (2027-01-01)

Made-up models only; no airport has been replayed. One branch, `claude/project-thread-absbr2`,
one commit per task, so each can be picked or dropped alone.

1. LGAV false ditch: done on a model (`_sight`). A strip up to a wall, no wider than 4 cells, is
   dropped; strips between two floors of one level stay. The exact shape at LGAV was not seen: the
   model follows the brief (a platform's end, a bridge's two walls in line with it). If the strips
   at LGAV are 5 m wide or more, or end at the face of a wall, this does not cure them.
   `_sight` alone took 1.5 times as long on random sites.
2. Slope limit of the cellar rim rule: a model, no change of the rule. It fails with the limit
   taken out, and with the limit at a storey alone.
3. KRDU buried slab ends: TRIED, NOT APPLIED. The patch is `krdu-buried-ends.patch` beside this note.
   - Idea (not the skirt rule): a slab that goes down a storey into the ground at two opposite
     ends, with nothing of the model up to the ground round either end, is a bridge's.
   - On models it drops sloped, humped and level buried ends, and leaves a road down at one end, a
     dip, a rail floor and a light well as they were. All tests of the file pass with it.
   - Why it is not applied: a railway drawn in one file through TWO cuts, whose walls are in
     another file, has the same drawing, and both of its cuts were filled. `floors_of` sees one
     model at a time, so it cannot tell the two apart. LFLL and CYYZ are where the last try failed.
   - To tell them apart it needs to know whether ANOTHER model has walls round the low end. That is
     known where the models are placed (`authored_links.py`), not here.

## For the Mac
- LGAV 37.934747,23.942090: the two strips gone, the rest of the trench as it was.
- The must-pass trenches: KPHX (33.43554,-111.99810 and 33.434733,-112.007094), LFLL, KATL:
  compare the area `among the objects of a complex` in the log, before and after.
- KSEA 47.448439,-122.302288, CYYZ 43.687095,-79.614257, KATL 33.640984,-84.424890: no change is
  expected from this branch; its model only guards them.
- KRDU, only if wanted: `git apply docs/cloud-briefs/20270101/krdu-buried-ends.patch`, then the
  quick comparison at KRDU, CYYZ and LFLL. Any pad moved at the last two: drop it.
