# GOAL CARD: the author's ground only, objects as delivered (KPHX, KMRY, KDFW)

Status: DRAFT 2026-12-21, from the owner's words of 22:40Z, 22:46Z and 22:48Z to the converter session (relayed).
Replaces the seating part of `author-heights-20261221.md` (rule 2 there); its sites stay the list to look at.

Outcome (owner's words): "take an msfs package with objects and terrain, and load it accurately in x-plane"; "all objects staying correct relative to each other"; "We just want to provide the author mesh patch for XPTerrainBuilder."

Rules:

1. Objects are as the pack delivers them. A row at a fixed height moves by the airport's one shift; a row on or over the ground is not touched. Nothing is seated, grouped or split.
2. Ground the author shaped is exact, at the one shift.
3. OPEN, asked 2026-12-21: his runway, taxiway and apron heights. Planned: a target, the legal slope wins; exact in the 5 m where pavement meets a wall or an object (owner 2026-12-21, 02:03Z and 02:18Z).
4. Where he shaped none, our ground goes to the objects: under a fixed row to its height less its stated height over the ground; elsewhere the survey.
5. Bridges and tunnels are found by our own code, as at any airport; the author's cut floors win where both have one.
6. The file comes before the CIFP heights; thresholds move by the least that gives a legal route.

Checks, on the built tiles, absolute: (a) every fixed row = delivered height + shift, every other row unchanged, no row lost; (b) the ground under fixed rows within 0.5 m of their stated height, the rest listed; (c) airside grade law; (d) the author's ground within 0.05 m.

Known losses this round, listed at handover: KDFW elevated roads and garage (rows 11 to 13 of the older card) have no limit on our ground over them.

Out of scope: a distant hangar on its own ground; splitting at other airports (#2467).
