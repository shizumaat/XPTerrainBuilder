# GOAL CARD: the author's airport as one fixed unit (KPHX, KMRY, KDFW)

Approved by the owner 2026-12-21T14:58Z ("That all sounds good, should we stop
having the converter guessing at elevations? That seems like a bad idea? I'm
also collecting KDFW feedback which you should review before proceeding");
KDFW rows are the owner's notes of 15:08Z, "probably best to correct all the
known problems before enumerating more".

Outcome (owner's words): "one fixed unit retaining the author's placements".

The owner will see in the sim:

| # | Airport | Site | Now | Wanted |
|---|---|---|---|---|
| 1 | KPHX | 33.4348,-112.0096 | T3 connector 11-13 m high | on its terminal |
| 2 | KPHX | 33.4355,-111.9980 | T4 garage cars and lamps ~5 m off | on the deck |
| 3 | KPHX | 33.4355,-111.9984 | T4 north and south halves 1.2 m apart | level |
| 4 | KPHX | 33.4352,-112.0129; 33.4348,-111.9942 | Sky Train steps between sections | continuous track |
| 5 | KPHX | 33.4349,-111.9925 | 3.4 m hump and a spike under the taxiway bridge | road clear |
| 6 | KMRY | 36.5822,-121.8339; 36.5832,-121.8313 | cliff between the two retaining-wall sets | natural slope from elevation data |
| 7 | KMRY | 36.5874,-121.8506 | our flat pad (57.55, survey 55.39) buries the terminal | not buried |
| 8 | KMRY | 36.5878,-121.8515; 36.5875,-121.8522 | apron ~3 m over the survey beside the lots | ground slopes to the lots |
| 9 | KDFW | 32.908711,-97.040756 | people mover rail too high, cut incomplete under the bridge | rail passes under |
| 10 | KDFW | 32.906394,-97.042922; 32.903286,-97.037542 | garage cars sunken / floating | on the deck |
| 11 | KDFW | 32.903504,-97.039363 | terrain buries an elevated road | road clear |
| 12 | KDFW | 32.901234,-97.040296 | retaining walls buried, grass texture stretched in stripes | walls stand, grass undistorted |
| 13 | KDFW | 32.896319,-97.038971 | roads and a parking garage buried | clear |

Rules:

1. The converter writes only what the author's files say. It never reads
   installed terrain and never guesses an elevation; unknown ground is
   written as unknown, and anything derived is marked derived.
2. Each connected structure keeps the author's relative heights and is seated
   as one piece on the finished terrain.
3. Between the author's areas the ground follows the survey and slopes to the
   author's edges and wall feet; roads carry through under bridges; our own
   flat pads do not override it.

Must not change: the 554 of 605 KDFW floor objects already right, the ground
the author shaped, one shift per airport.

Checks, at KPHX, KMRY and KDFW, on products, before any handover: objects the
author stood on a floor within 15 cm of it; connected structures on one base;
roads continuous under each deck; every place our fill is over 1 m off the
survey listed with its reason; same conversion whatever terrain is installed.

Out of scope: the KPHX vehicle in the sky unless a check catches it;
vegetation on the KMRY slope.
