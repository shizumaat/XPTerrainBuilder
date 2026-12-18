# Goal card and how questions are asked (owner-approved 2026-12-18, RULINGS 2026-12-18r)

Every new objective starts with a goal card that the owner approves before
any spec, lane or code. The master writes it from the owner's own words and
shows a plan or section picture at two airports with it.

```
GOAL CARD: <name>
Outcome (owner's words): <one sentence>
The owner will see in the sim: <3-6 observable results, each with airport + lat, lon>
Must not change: <working behaviour this touches (see SEATING-REGRESSIONS.md)>
Checks: <the absolute check for each result, run on products at every test airport>
Out of scope: <what waits>
Open questions: <each with a picture, a recommended answer, and its effect elsewhere>
```

## Asking the owner

1. **Restate before building.** Goal card plus a picture before any code.
2. **Ask about intent, never mechanism.** "Should the KPHX T4 concourses sit
   on the apron, level with the central building's second floor?" with a
   picture, not "should the files or the ground decide?". Engineering
   choices are the agents' job, judged by the checks.
3. **Test a rule everywhere before asking.** A rule drawn from one airport is
   run on all test airports first; the question reports what it changes
   elsewhere.
4. **Every question carries** a picture, a recommended answer and its effect
   at other airports. Locations and numbers are checked before they are sent.
5. **Record the owner's words, not an expansion.** A RULINGS entry is the
   owner's quote plus one plain rule. More than two sentences of mechanism
   belongs in the spec, not in RULINGS.
6. **One status page per goal**: the goal card, the pass/fail table per
   airport per check, and the open questions, updated each round.

## Handover

No app without one build per touched airport on the exact merged code and
the contract checks on its products (RULINGS 2026-12-18b (5)). When the owner
asks for a build sooner, the handover gives it with one line naming what is
unverified.
