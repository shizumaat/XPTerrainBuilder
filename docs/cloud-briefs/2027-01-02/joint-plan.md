# Joint plan: the master and the Fable reviewer, 2027-01-02

**What is wrong.** Runway, taxiway and apron grading is solved and stays. The trouble is one sub-problem: guessing what a pack's author meant, and letting each guess set heights directly, with no limit on how far a wrong guess reaches. Nothing measures an airport as a pilot sees it (the engine's own gate passes every airport), and every airport we test on is one we tuned on.

**The idea.** Rules stop setting heights. They propose; one measurement decides; and "leave the model as the simulator would place it" is always a proposal, so no guess can leave an airport worse than the untouched pack.

**The measurement** (one, the same for every pack, nothing to recognise). In the pack as shipped each model stands on a known ground: the flat plane through its own origin, or the author's height file. Where his model touched, covered or stood clear of his ground is a fact. We measure how much of that is lost on ours: floats, is buried, or a door, road or bridge end now steps. Bars Noah already set: 0.05 m on pavement, 0.5 m on ground, a storey (3 m) for a gross fault. Beside it one second number: how far our ground left the survey, so terracing everything cannot win. No weights. Known limit: without a height file it cannot see a lower storey the author showed by his own terrain; such places are counted as "cannot see", not as good.

**The rules. An earlier rule wins where two meet.**
1. Tile edges, water and runway thresholds are fixed.
2. Runways, taxiways and aprons: one smooth, legal surface from thresholds and survey. No pack moves a runway or taxiway. An apron may give up to 0.5 m beside a building on it.
3. Models that touch move as one piece, by one height change: the proposal that loses least (compared in order: gross faults, visible faults, earth moved).
4. Ground is shaped to a piece (pad, cut, wall or bank) only where rule 3 leaves a fault and the measurement improves. Unsure: leave it.
5. Roads and rail are continuous within grade between fixed ends; they bend to pieces.
6. Everything else follows the survey.

**Steps.**
- **0. Now.** Finish 1.0.656 as it is; no cutting back without a measurement. No new rule written for one site.
- **1. One day, no engine change.** Build the measurement as a test tool on results we already have. Calibrate on seven faults fixed this week, before and after (KLAX, KBUR lowered twice; Geneva +44 m; Raleigh +9 m; Lisbon +14 m; Paris bridges; Phoenix bridge ends), Phoenix and Monterey as good controls, bars fixed beforehand. The picture critic grades the same pairs blind. *Pass:* six of seven flagged before and clear after. *Stop:* four or fewer; the critic becomes the judge if it gets six, and the safety net below is dropped.
- **2. Two to three days: the first true score.** All 46 airports plus a hold-out nobody studies: about 30 packs already on this Mac (1,157 airport packs and the simulator's own airports, picked mechanically) and 8 of the 17 height-file packs held back. Two columns: our result; the untouched pack on our graded ground. From solve results; tile builds for about ten.
- **3. Decide.** Table meets the bar: Noah flies a sample, 1.0 ships. If not: the safety net (per piece, keep the simulator's placement where ours is worse by a gross fault; about 1,000 lines), landed with deletions of code proven unused (14-19k lines, identical results). *Pass:* no airport's score falls, nothing visible moves at Phoenix or Monterey. *Stop:* Phoenix moves, or under half the failing airports improve: ship with a named list instead.
- **4. After 1.0.** Remove rule families by the number (switch off, re-run all airports, delete if the worst airport holds). Recognisers become proposers; native packs use the same chooser and the old seating path goes; roads leave the large solve. Each pack's result becomes its own shareable ground file; corrections are edits to it by us or the author, never by the buyer.

**Phoenix is held** by the accepted build as a reference, a check listing anything moved beyond the visible bars, its 69 recorded places, and its score.

**Noah decides** (our recommendation: yes to each).
1. The 1.0 bar: 95 % of airports keep 90 % of the author's fit with no gross fault; no airport has a gross fault the untouched pack would not have. Confirm after the table.
2. Where our guess measures worse than the simulator's placement we leave the model alone, even at places we worked on.
3. Hold-out airports are scored, not investigated, before 1.0.
4. If the table already meets the bar, ship and simplify afterwards.

**Where we still differ.** (a) The safety net itself replaces only about 100 lines; the shrinking comes from unrelated unused code. Fable wants that said plainly. (b) Fable would use the picture critic on day one as a second judge, not only as a fall-back. (c) Fable puts the chance that the measurement passes day one at about 65 %.
